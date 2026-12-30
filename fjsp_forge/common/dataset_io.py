"""Strict text and solver-turn JSONL, staged publication and append safeguards."""

import json
import math
import re
import shutil
import uuid
from collections import Counter
from pathlib import Path

from .splitting import SPLITS, digest
from .training import LANGUAGES, TASKS, compact
from ..loader import FAMILIES


def _unique(pairs):
    data = {}
    for key, value in pairs:
        if key in data:
            raise ValueError(f"Duplicate JSON key: {key}")
        data[key] = value
    return data


def _invalid(value):
    raise ValueError(f"Nonfinite JSON number: {value}")


def parse_json(text):
    def finite(token):
        value = float(token)
        return value if math.isfinite(value) else _invalid(token)
    return json.loads(text, object_pairs_hook=_unique, parse_constant=_invalid, parse_float=finite)


def check_messages(row):
    if not isinstance(row, dict) or set(row) - {"id", "messages"}:
        raise ValueError("Expected only id and messages")
    messages = row.get("messages")
    if not isinstance(messages, list) or len(messages) not in (2, 4):
        raise ValueError("Expected a text pair or one complete solver exchange")
    for turn, role in zip(messages, ("user", "assistant", "tool", "assistant")):
        if (not isinstance(turn, dict) or set(turn) != {"role", "content"} or turn["role"] != role
                or not isinstance(turn["content"], str) or not turn["content"].strip()):
            raise ValueError(f"Expected non-empty {role} text")


def read_rows(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        for i, line in enumerate(stream, 1):
            try:
                row = parse_json(line)
                check_messages(row)
            except ValueError as exc:
                raise ValueError(f"{path}:{i}: {exc}") from exc
            yield row


def record(family, group, key, task, lang, variant, prompt, answer, *, messages=None, level=None):
    if messages is None:
        messages = [{"role": "user", "content": prompt}, {"role": "assistant", "content": answer}]
    # IDs carry lineage, not seeds, numerical answers or fault labels.
    row = {"id": f"{family}.{group}.{key}.{task}.{lang}.{variant}.{digest(messages)}", "messages": messages}
    if level is not None:
        if level not in ("basic", "intermediate", "advanced"):
            raise ValueError("Unknown difficulty")
        row["id"] += "." + level
    check_messages(row)
    return row


def unpack_id(row, family, task, lang):
    if not isinstance(row.get("id"), str):
        raise ValueError("Missing string record ID")
    parts = row.get("id", "").split(".")
    if (len(parts) not in (7, 8) or parts[0] != family or parts[3:5] != [task, lang]
            or len(parts) == 8 and parts[7] not in ("basic", "intermediate", "advanced")
            or not all(re.fullmatch(r"[a-f0-9]{24}", s) for s in parts[1:3])
            or parts[6] != digest(row["messages"]) or parts[5] not in {"main", "full", "local"}):
        raise ValueError(f"Invalid or modified {family}/{task}/{lang} record: {row.get('id')}")
    return parts[1], parts[2], parts[5]


def inventory(folder):
    """Read the training bank only. Never take ownership of unrelated files."""
    for path in sorted(folder.rglob("*")):
        if path.is_symlink() or path.resolve() != path.absolute():
            raise ValueError(f"Refusing redirected path: {path}")
        parts = path.relative_to(folder).parts
        if path.is_dir():
            if ((parts[0] not in TASKS and not (folder.name == "YarnFlow" and parts[0] == "benchmark"))
                    or len(parts) > 2 or len(parts) == 2 and parts[1] not in LANGUAGES):
                raise ValueError(f"Unexpected directory: {path}")
            continue
        if parts[0] == "benchmark" and folder.name == "YarnFlow":
            if len(parts) == 3 and parts[1] in LANGUAGES and parts[2] == "test.jsonl":
                continue
        if (len(parts) != 3 or parts[0] not in TASKS or parts[1] not in LANGUAGES
                or path.stem not in SPLITS or path.suffix != ".jsonl"):
            raise ValueError(f"Unexpected file in generated family, refusing to replace it: {path}")
        yield path, parts[0], parts[1], path.stem


def audit_family(folder, *, verify=False, replay=False):
    """Check group isolation, per-row integrity and paired language coverage."""
    groups, keys, pairs, counts = {}, set(), {}, Counter()
    seen_prompts, problem_groups = {}, {}
    for path, task, lang, split in inventory(folder):
        if not path.stat().st_size:
            raise ValueError(f"Empty data file: {path}")
        for row in read_rows(path):
            group, key, variant = unpack_id(row, folder.name, task, lang)
            if problem_groups.setdefault(key, group) != group:
                raise ValueError("One physical problem cannot belong to multiple groups")
            if groups.setdefault(group, split) != split:
                raise ValueError(f"Source crosses splits: {group}")
            views = pairs.setdefault((group, key, task, variant), set())
            if lang in views:
                raise ValueError(f"Duplicate example: {row['id']}")
            views.add(lang)
            prompt = digest(row["messages"][0])
            if seen_prompts.setdefault(prompt, split) != split:
                raise ValueError(f"Prompt repeated across splits: {row['id']}")
            keys.add(key)
            counts[split] += 1
    if any(views != set(LANGUAGES) for views in pairs.values()):
        raise ValueError("A source task is missing its bilingual partner")
    if verify:
        from .validation import validate_content
        validate_content(folder, replay=replay)
    return groups, keys, counts


class Publication:
    """Write a new bank next to the destination, then swap just one family."""

    def __init__(self, root: Path, family: str, mode: str):
        if family not in FAMILIES or mode not in ("new", "overwrite", "append"):
            raise ValueError("Invalid family or write mode")
        self.root = root.resolve()
        self.family, self.mode = family, mode
        self.target = self.root / family
        if self.target.is_symlink() or self.target.resolve() != self.target:
            raise ValueError("Refusing a redirected output directory")
        self.groups, self.keys = {}, set()
        self.snapshot = None
        if self.target.exists():
            if not self.target.is_dir():
                raise FileExistsError(self.target)
            files = list(inventory(self.target))
            if files and mode == "new":
                raise FileExistsError(f"{self.target} exists; choose --write-mode append or overwrite explicitly")
            existing, keys, _ = audit_family(self.target)
            if mode == "append":
                if any(len(row["id"].split(".")) != 8 for p, *_ in files for row in read_rows(p)):
                    raise ValueError("Legacy bank: choose a fresh --output-dir; do not mix solver protocols")
                self.groups, self.keys = existing, keys
            self.snapshot = self._snapshot()
        self.stage = self.root / f".forge-{uuid.uuid4().hex}"
        self.folder = self.stage / family

    def _snapshot(self):
        return {p.relative_to(self.target): (p.stat().st_size, p.stat().st_mtime_ns)
                for p in self.target.rglob("*") if p.is_file()}

    def __enter__(self):
        self.folder.mkdir(parents=True)
        try:
            if self.target.exists():
                if self.mode == "append":
                    shutil.copytree(self.target, self.folder, dirs_exist_ok=True)
                elif (self.target / "benchmark").is_dir():
                    shutil.copytree(self.target / "benchmark", self.folder / "benchmark")
        except Exception:
            self.__exit__(None, None, None)
            raise
        return self

    def add(self, task, lang, split, row):
        if task not in TASKS or lang not in LANGUAGES or split not in SPLITS:
            raise ValueError("Invalid dataset location")
        path = self.folder / task / lang / f"{split}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8", newline="\n") as stream:
            stream.write(compact(row) + "\n")

    def commit(self):
        _, _, counts = audit_family(self.folder, verify=True)
        if not counts:
            raise ValueError("No records; existing output is untouched")
        backup = self.stage / "previous"
        if self.snapshot is not None:
            list(inventory(self.target))  # Recheck for unexpected files and redirects before the swap.
            if self._snapshot() != self.snapshot:
                raise RuntimeError("Dataset changed while generating; refusing to overwrite")
            self.target.rename(backup)
        elif self.target.exists():
            raise FileExistsError(self.target)
        try:
            self.folder.rename(self.target)
        except BaseException:
            if backup.exists():
                backup.rename(self.target)
            raise
        if backup.exists():
            shutil.rmtree(backup)
        return counts

    def __exit__(self, *_):
        if not (self.stage / "previous").exists() and self.stage.resolve().parent == self.root:
            shutil.rmtree(self.stage, ignore_errors=True)
