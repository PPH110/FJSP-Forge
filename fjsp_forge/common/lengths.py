"""Offline chat-template measurements and assistant-only masks for text SFT."""

from __future__ import annotations

import math
from pathlib import Path
from statistics import fmean

from .dataset_io import read_rows


def jsonl_files(source: Path) -> list[Path]:
    """Enumerate a single file or a dataset subtree in a stable order."""
    if source.is_file() and source.suffix.lower() == ".jsonl":
        return [source]
    if source.is_dir():
        paths = sorted(p for p in source.rglob("*.jsonl") if p.is_file())
        if paths:
            return paths
    raise ValueError(f"Expected a JSONL file or a directory containing JSONL files: {source}")


def load_local_tokenizer(path: Path):
    """Load only a user-supplied local tokenizer, without remote model code."""
    if not path.is_dir():
        raise ValueError("--tokenizer-local must be an existing local tokenizer directory")
    try:
        from transformers import AutoTokenizer
    except ImportError as exc:
        raise ValueError("Token measurement requires the optional transformers package") from exc
    tokenizer = AutoTokenizer.from_pretrained(
        str(path.resolve()), local_files_only=True, trust_remote_code=False, use_fast=True,
    )
    if not tokenizer.chat_template:
        raise ValueError("No chat template in the supplied tokenizer; supply the model's complete tokenizer")
    return tokenizer


def _render_spans(tokenizer, messages):
    """Locate each generated answer and end marker, never a repeated tool value."""
    if not isinstance(messages, list) or not messages or len(messages) % 2:
        raise ValueError("Expected complete user/assistant or user/assistant/tool/assistant turns")
    for i, message in enumerate(messages):
        roles = ('assistant',) if i % 2 else (('user',) if not i else ('tool', 'user'))
        if (not isinstance(message, dict) or message.get('role') not in roles or
                not isinstance(message.get('content'), str) or not message['content'].strip()):
            raise ValueError(f"Invalid message at position {i}; expected non-empty {roles} text")

    def render(turns):
        return tokenizer.apply_chat_template(
            turns, tokenize=False, add_generation_prompt=False, enable_thinking=False,
        )

    full = render(messages)
    spans = []
    marker = "__FJSP_FORGE_ASSISTANT_BODY__"
    while marker in full:
        marker += "_"
    for i, message in enumerate(messages):
        if message["role"] == "tool":
            # A tokenizer that silently drops solver receipts would train the
            # final schedule without the solver context that justified it.
            changed = render([*messages[:i], {"role": "tool", "content": marker}, *messages[i + 1:]])
            left, sep, right = changed.partition(marker)
            if not sep or full != left + message["content"].strip() + right:
                raise ValueError("Chat template drops or changes the tool response")
    for i in range(1, len(messages), 2):
        # Probe the training template itself, not an inference prefix. Their
        # thinking delimiters can differ. Answer text may occur in the tool too.
        part = render(messages[:i + 1]) if i + 1 < len(messages) else full
        probe = render([*messages[:i], {"role": "assistant", "content": marker}])
        prefix, sep, suffix = probe.partition(marker)
        if (not sep or marker in suffix or not full.startswith(part) or not part.startswith(prefix)
                or not part.endswith(suffix) or len(prefix) + len(suffix) >= len(part)
                or not prefix or (spans and len(prefix) <= spans[-1][1])):
            raise ValueError("Cannot isolate each assistant turn; check the tokenizer's tool chat template")
        spans.append((len(prefix), len(part)))
    return full, spans


def _encode(tokenizer, messages):
    """Return token IDs and per-answer loss intervals in the untruncated chat."""
    full, spans = _render_spans(tokenizer, messages)
    if tokenizer.is_fast:
        encoded = tokenizer(full, add_special_tokens=False, truncation=False, return_offsets_mapping=True)
        ids = encoded["input_ids"]
        offsets = encoded["offset_mapping"]
        if len(offsets) != len(ids) or any(b <= a for a, b in offsets):
            raise ValueError("Cannot isolate answer tokens with missing or empty offsets")

        def interval(left, right):
            # A token crossing into a user/tool message is not a safe label.
            start = next((i for i, (a, _) in enumerate(offsets) if a >= left), len(ids))
            end = next((i for i in range(start, len(ids)) if offsets[i][1] > right), len(ids))
            return start, end
    else:
        ids = tokenizer.encode(full, add_special_tokens=False, truncation=False)

        def boundary(stop):
            prefix = tokenizer.encode(full[:stop], add_special_tokens=False, truncation=False)
            if ids[:len(prefix)] != prefix:
                raise ValueError("A fast tokenizer is required for this template's token boundary")
            return len(prefix)

        def interval(left, right):
            return boundary(left), boundary(right)

    intervals = [interval(*span) for span in spans]
    if any(not 0 < start < end <= len(ids) for start, end in intervals):
        raise ValueError("Tokenizer did not yield a nonempty sequence for every assistant turn")
    return ids, intervals


def assistant_mask(tokenizer, messages: list[dict]) -> list[bool]:
    """Mask role headers, user prompts and tool results. Keep assistant end markers."""
    ids, intervals = _encode(tokenizer, messages)
    mask = [False] * len(ids)
    for start, end in intervals:
        mask[start:end] = [True] * (end - start)
    return mask


def encode_for_sft(tokenizer, messages: list[dict]) -> dict:
    """Build unpadded causal-LM examples with user and solver tokens ignored."""
    ids, intervals = _encode(tokenizer, messages)
    labels = [-100] * len(ids)
    for start, end in intervals:
        labels[start:end] = ids[start:end]
    return {"input_ids": ids, "labels": labels}


def chat_lengths(tokenizer, messages: list[dict]) -> tuple[int, int, int]:
    """Count masked context, supervised assistant tokens and complete sequence."""
    ids, intervals = _encode(tokenizer, messages)
    supervised = sum(end - start for start, end in intervals)
    return len(ids) - supervised, supervised, len(ids)


def _summary(values, limit: int) -> dict:
    """Use nearest-rank quantiles; truncation assumes right-side cropping."""
    n = len(values)
    truncated = sum(total > limit for _, _, total, _ in values)
    report = {
        "count": n,
        "truncated": truncated,
        "truncation_rate": truncated / n if n else 0.0,
        "answer_fully_truncated": sum(spans[0][0] >= limit for *_, spans in values),
        "last_answer_fully_truncated": sum(spans[-1][0] >= limit for *_, spans in values),
        "assistant_turns": sum(len(spans) for *_, spans in values),
        "assistant_tokens": sum(answer for _, answer, _, _ in values),
        "assistant_tokens_truncated": sum(max(0, end - max(limit, start))
                                           for *_, spans in values for start, end in spans),
    }
    for key, column in zip(("prompt", "answer", "total"), zip(*values)):
        lengths = sorted(column)
        report[key] = {
            "min": lengths[0], "max": lengths[-1], "mean": round(fmean(lengths), 2),
            **{f"p{p}": lengths[math.ceil(n * p / 100) - 1] for p in (50, 90, 95, 99)},
        }
    return report


def measure(source: Path, tokenizer, max_length: int = 8192) -> dict:
    """Return per-file and combined statistics without retaining sample text."""
    if type(max_length) is not int or max_length < 1:
        raise ValueError("--max-length must be positive")
    counts, files = [], {}
    for path in jsonl_files(source):
        start = len(counts)
        for index, row in enumerate(read_rows(path), 1):
            try:
                ids, spans = _encode(tokenizer, row["messages"])
                answer = sum(end - start for start, end in spans)
                counts.append((len(ids) - answer, answer, len(ids), spans))
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"{path}:{index}: {exc}") from exc
        name = path.relative_to(source).as_posix() if source.is_dir() else path.name
        files[name] = _summary(counts[start:], max_length)
    if not counts:
        raise ValueError("No conversations to measure")
    return {
        "max_length": max_length, "enable_thinking": False, "truncation_side": "right",
        "loss_roles": ["assistant"], "prompt_includes_tool_and_template": True,
        "quantile_method": "nearest_rank", "overall": _summary(counts, max_length), "files": files,
    }
