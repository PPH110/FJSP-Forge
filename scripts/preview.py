#!/usr/bin/env python3
"""Export selected text turns as Markdown or an offline, script-free HTML preview."""

from __future__ import annotations

import argparse
from html import escape
from itertools import islice
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.common.dataset_io import read_rows
from fjsp_forge.common.lengths import jsonl_files
from fjsp_forge.common.visuals import write_artifact


# Only the math vocabulary used by the project's two renderers is supported.
# Unlike loading a CDN script, native MathML keeps all production data local.
_OPERATORS = {
    "sum": "∑", "prod": "∏", "in": "∈", "notin": "∉", "ge": "≥", "le": "≤", "geq": "≥", "leq": "≤",
    "ne": "≠", "neq": "≠", "subseteq": "⊆", "cap": "∩", "cup": "∪", "varnothing": "∅", "emptyset": "∅",
    "forall": "∀", "exists": "∃", "mid": "∣", "Rightarrow": "⇒", "implies": "⇒", "to": "→", "rightarrow": "→",
    "setminus": "∖",
    "cdot": "·", "times": "×", "ldots": "…", "dots": "…", "cdots": "⋯", "infty": "∞", "Delta": "Δ",
    "alpha": "α", "beta": "β", "tau": "τ", "delta": "δ", "ell": "ℓ", "lceil": "⌈", "rceil": "⌉",
    "lfloor": "⌊", "rfloor": "⌋", "land": "∧", "lor": "∨", "{": "{", "}": "}", "%": "%", "_": "_",
}
_SPACE = {"quad": "1em", "qquad": "2em", ",": ".17em", ";": ".28em", " ": ".33em", "!": "0em"}


def _expression(tex: str, display: bool) -> str:
    tokens = re.findall(r"\\text\{[^{}]*\}|\\(?:[a-zA-Z]+|.)|[0-9]+(?:\.[0-9]+)?|\S", tex)
    tokens.reverse()

    def atom():
        if not tokens:
            raise ValueError("Incomplete formula")
        token = tokens.pop()
        if token == "{":
            group = expression()
            if not tokens or tokens.pop() != "}":
                raise ValueError("Unclosed formula group")
            return group
        if token == "}":
            raise ValueError("Unexpected formula group end")
        if token.startswith(r"\text{"):
            return f"<mtext>{escape(token[6:-1])}</mtext>"
        if token.startswith("\\"):
            name = token[1:]
            if name in ("left", "right", "displaystyle", "limits"):
                return atom()
            if name in _SPACE:
                return f'<mspace width="{_SPACE[name]}"/>'
            if name in ("frac", "dfrac", "tfrac"):
                return f"<mfrac>{atom()}{atom()}</mfrac>"
            if name == "sqrt":
                return f"<msqrt>{atom()}</msqrt>"
            if name in ("mathbb", "mathbf", "mathrm", "operatorname", "mathcal"):
                if not tokens or tokens.pop() != "{":
                    raise ValueError(f"Expected group after {token}")
                body = []
                while tokens and tokens[-1] != "}":
                    body.append(tokens.pop())
                if not tokens:
                    raise ValueError(f"Unclosed group after {token}")
                tokens.pop()
                text = "".join(body)
                if name == "mathbb":
                    text = {"Z": "ℤ", "N": "ℕ", "R": "ℝ", "1": "𝟙"}.get(text, text)
                if name == "mathbf" and text == "1":
                    text = "𝟏"
                return f"<mtext>{escape(text)}</mtext>"
            if name in ("min", "max", "log", "sin", "cos"):
                return f'<mo movablelimits="true">{name}</mo>'
            if name not in _OPERATORS:
                raise ValueError(f"Unsupported HTML formula macro {token}; use .md for custom LaTeX")
            token = _OPERATORS[name]
        kind = "mn" if token[0].isdigit() else "mi" if token.isalpha() else "mo"
        return f"<{kind}>{escape(token)}</{kind}>"

    def expression():
        items = []
        while tokens and tokens[-1] != "}":
            base, scripts = atom(), {}
            while tokens and tokens[-1] in ("_", "^"):
                marker = tokens.pop()
                scripts[marker] = atom()
            if scripts:
                limits = display and base in ("<mo>∑</mo>", "<mo>∏</mo>")
                kind = "m" + (("under" if limits else "sub") if "_" in scripts else "")
                kind += ("over" if limits else "sup") if "^" in scripts else ""
                base = f"<{kind}>{base}{scripts.get('_', '')}{scripts.get('^', '')}</{kind}>"
            items.append(base)
        return "<mrow>" + "".join(items) + "</mrow>"

    result = expression()
    if tokens:
        raise ValueError("Unbalanced formula")
    return result


def mathml(tex: str, display: bool = False) -> str:
    """Render the controlled formulas; reject unknown macros instead of silently changing meaning."""
    aligned = re.fullmatch(r"\\begin\{aligned\}(.*?)\\end\{aligned\}", tex.strip(), re.DOTALL)
    if aligned:
        rows = []
        for line in aligned[1].split(r"\\"):
            cells = []
            for i, cell in enumerate(line.split("&")):
                align = "left" if i % 2 else "right"
                cells.append(f'<mtd style="text-align:{align}">{_expression(cell, display)}</mtd>')
            rows.append("<mtr>" + "".join(cells) + "</mtr>")
        result = "<mtable>" + "".join(rows) + "</mtable>"
    else:
        result = _expression(tex, display)
    mode = "block" if display else "inline"
    return f'<math xmlns="http://www.w3.org/1998/Math/MathML" display="{mode}">{result}</math>'


def _json_block(value: str) -> str | None:
    if not value.lstrip().startswith(("{", "[")):
        return None
    try:
        obj = json.loads(value)
    except ValueError:
        return None
    return json.dumps(obj, indent=2, ensure_ascii=False) if isinstance(obj, (dict, list)) else None


def _blocks(content: str):
    """Separate code from prose before touching any math; preserve Python verbatim."""
    standalone = _json_block(content)
    if standalone is not None:
        yield "json", standalone
        return
    fence, block = None, []
    for line in content.splitlines():
        if fence is not None:
            if line.strip() == "```":
                body = "\n".join(block)
                yield fence, (_json_block(body) or body) if fence == "json" else body
                fence, block = None, []
            else:
                block.append(line)
        elif match := re.fullmatch(r"```([\w+-]*)", line.strip()):
            fence = match[1] or "text"
        elif (pretty := _json_block(line)) is not None:
            yield "json", pretty
        else:
            yield None, re.sub(r"`[^`]*`|\\[()\[\]]", lambda m: m[0] if m[0][0] == "`" else
                               ("$$" if m[0][1] in "[]" else "$"), line)
    if fence is not None:
        raise ValueError("Incomplete code block in the selected sample")


def _inline(value: str) -> str:
    result, position = [], 0
    for match in re.finditer(r"`([^`]+)`|\$([^$]+)\$|\*\*(.+?)\*\*", value):
        result.append(escape(value[position:match.start()]))
        code, formula, bold = match.groups()
        if code:
            result.append(f"<code>{escape(code)}</code>")
        elif formula:
            result.append(mathml(formula))
        else:
            result.append(f"<strong>{escape(bold)}</strong>")
        position = match.end()
    return "".join([*result, escape(value[position:])])


def _body(content: str, html: bool) -> str:
    output, formula, table = [], None, False
    for language, value in _blocks(content):
        if not html:
            output.append(f"\n```{language}\n{value}\n```\n" if language else value)
            continue
        line = value.strip()
        if table and not (line.startswith("|") and line.endswith("|")):
            output.append("</table>")
            table = False
        if language:
            output.append(f'<pre><code class="{escape(language)}">{escape(value)}</code></pre>')
        elif formula is not None:
            if line.endswith("$$"):
                output.append(mathml(" ".join([*formula, line[:-2]]), True))
                formula = None
            else:
                formula.append(line)
        elif line.startswith("$$"):
            if len(line) > 3 and line.endswith("$$"):
                output.append(mathml(line[2:-2], True))
            else:
                formula = [line[2:]]
        elif line.startswith("|") and line.endswith("|"):
            if re.fullmatch(r"[| :\-]+", line):
                continue
            tag = "td" if table else "th"
            if not table:
                output.append("<table>")
                table = True
            output.append("<tr>" + "".join(f"<{tag}>{_inline(s.strip())}</{tag}>" for s in line[1:-1].split("|")) + "</tr>")
        elif heading := re.match(r"(#{1,6}) (.*)", line):
            n = min(6, len(heading[1]) + 2)
            output.append(f"<h{n}>{_inline(heading[2])}</h{n}>")
        elif line:
            output.append(f"<p>{_inline(line)}</p>")
    if table:
        output.append("</table>")
    if formula is not None:
        raise ValueError("Incomplete block formula in the selected sample")
    return "\n".join(output)


_HTML = """<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>FJSP-Forge · Training preview</title><style>
body{font:16px/1.7 system-ui,sans-serif;color:#172d44;background:#eff5f8;max-width:960px;margin:auto;padding:1.4rem}
article{background:white;border-radius:1rem;padding:1rem 2rem;margin-bottom:1.5rem;overflow-wrap:anywhere}
h2{border-bottom:1px solid #c9d7de;color:#126d6b}h3{color:#245ca3}h4,h5{font-size:1.05em}p{margin:.4rem 0}
pre{background:#132d47;color:#e2f3fa;border-radius:.6rem;max-height:32rem;overflow:auto;padding:1rem;line-height:1.45}
math[display=block]{font-size:1.12rem;padding:.8rem;overflow:auto;background:#f5fafb}
table{border-collapse:collapse;margin:.8rem 0}th,td{border:1px solid #c6dae0;padding:.4rem .8rem}th{background:#e7f2f4}
</style><h1>FJSP-Forge</h1>"""


def _sample_title(row, count, language):
    """Use short human labels rather than the internal lineage ID."""
    names = {
        "modeling": "完整排产", "physical_ir": "参数提取", "schedule": "排产方案",
        "code_repair": "程序纠错", "data_repair": "参数纠错", "schedule_repair": "方案纠错",
        "infeasibility": "可行性诊断", "clarification": "需求澄清",
    }
    key = str(row.get("id", "")).split(".")
    label = f"样例 {count:02d}" if language == "zh" else f"Example {count:02d}"
    if len(key) in (7, 8) and key[3] in names:
        family = {"FJSP": "柔性作业车间", "YarnFlow": "连续纱线物料流", "YarnNetwork": "多订单纱线网络"}.get(key[0], key[0])
        if language == "zh":
            return f"{label} · {family} · {names[key[3]]}"
        return f"{label} · {key[0]} · {key[3].replace('_', ' ').title()}"
    return label


def preview(source: Path, output: Path, limit: int = 3, lang: str | None = None) -> None:
    """Render at most limit rows across files; do not modify the training data."""
    if limit < 1:
        raise ValueError("--limit must be positive")
    html = output.suffix.lower() == ".html"
    parts = [_HTML if html else "# FJSP-Forge"]
    count = 0
    for path in jsonl_files(source):
        folder = path.parent.name if path.parent.name in ("zh", "en") else None
        if lang and folder and folder != lang:
            continue
        for row in islice(read_rows(path), limit - count):
            count += 1
            messages = row["messages"]
            language = lang or folder or ("zh" if re.search(r"[\u4e00-\u9fff]", messages[0]["content"]) else "en")
            labels = ("输入问题", "参考答案") if language == "zh" else ("Prompt", "Reference answer")
            if len(messages) == 4:
                labels = (("输入问题", "模型提交", "CP-SAT 回传", "模型答复") if language == "zh" else
                          ("Prompt", "Model submission", "CP-SAT response", "Model answer"))
            record = _sample_title(row, count, language)
            parts.append(f'<article lang="{language}"><h2>{escape(record)}</h2>' if html else f"## {record}")
            for label, turn in zip(labels, messages):
                parts.extend([f"<h3>{label}</h3>" if html else f"### {label}", _body(turn["content"], html)])
            parts.append("</article>" if html else "---")
        if count >= limit:
            break
    if not count:
        raise ValueError("No matching conversations to preview")
    write_artifact(output, "\n\n".join(parts), (".md", ".html"))


def main(argv=None) -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, required=True, help="A JSONL file or dataset directory")
    parser.add_argument("--output", type=Path, required=True, help="New .md or .html outside generated_data")
    parser.add_argument("--limit", type=int, default=3, help="Maximum total examples (default: 3)")
    parser.add_argument("--lang", choices=("zh", "en"), help="Filter zh/en folders and set heading language")
    args = parser.parse_args(argv)
    try:
        preview(args.input, args.output, args.limit, args.lang)
    except (ValueError, TypeError, KeyError, OSError) as exc:
        parser.error(str(exc))
    print(args.output)


if __name__ == "__main__":
    main()
