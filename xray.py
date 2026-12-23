#!/usr/bin/env python3
"""Repo X-Ray - scan any project folder and see what's really inside.

Zero dependencies, Python 3.9+ standard library only.

Usage:
    python3 xray.py <project-folder>
    python3 xray.py <project-folder> --html report.html
    python3 xray.py <project-folder> --json
"""

from __future__ import annotations

import argparse
import ast
import html
import json
import math
import os
import re
import sys
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path

VERSION = "1.0.0"

IGNORE_DIRS = {
    ".git", "__pycache__", "node_modules", ".venv", "venv", "env",
    ".idea", ".vscode", "dist", "build", ".next", "target", ".tox",
    ".mypy_cache", ".pytest_cache", "coverage", ".eggs",
}

LANGUAGES = {
    ".py": "Python", ".js": "JavaScript", ".mjs": "JavaScript",
    ".ts": "TypeScript", ".tsx": "TypeScript", ".jsx": "JavaScript",
    ".html": "HTML", ".htm": "HTML", ".css": "CSS", ".scss": "CSS",
    ".java": "Java", ".c": "C", ".h": "C", ".cpp": "C++", ".cc": "C++",
    ".cs": "C#", ".go": "Go", ".rs": "Rust", ".rb": "Ruby",
    ".php": "PHP", ".swift": "Swift", ".kt": "Kotlin", ".sh": "Shell",
    ".bash": "Shell", ".md": "Markdown", ".rst": "Markdown",
    ".json": "JSON", ".yml": "YAML", ".yaml": "YAML", ".toml": "TOML",
    ".sql": "SQL", ".r": "R", ".lua": "Lua", ".pl": "Perl",
    ".txt": "Text", ".xml": "XML", ".svg": "SVG",
}

LANG_COLORS = {
    "Python": "#4f8cff", "JavaScript": "#f7df1e", "TypeScript": "#3178c6",
    "HTML": "#e34c26", "CSS": "#a074c4", "Java": "#b07219", "C": "#8b9bb4",
    "C++": "#f34b7d", "C#": "#178600", "Go": "#00add8", "Rust": "#dea584",
    "Ruby": "#cc342d", "PHP": "#4f5d95", "Swift": "#f05138",
    "Kotlin": "#a97bff", "Shell": "#89e051", "Markdown": "#58c4dc",
    "JSON": "#cbcb41", "YAML": "#cb171e", "TOML": "#9c4221",
    "SQL": "#e38c00", "R": "#198ce7", "Lua": "#000080", "Perl": "#0298c3",
    "Text": "#9aa4b2", "XML": "#0060ac", "SVG": "#ffb13b", "Other": "#6e7681",
}

COMMENT_PREFIXES = ("#", "//", "/*", "*", "<!--", "--", ";", "%")
TODO_RE = re.compile(r"\b(TODO|FIXME|HACK|XXX)\b[:\s]*(.*)", re.IGNORECASE)
MAX_FILE_BYTES = 1_000_000
MAX_FILES = 5_000


@dataclass
class Todo:
    path: str
    line: int
    kind: str
    text: str


@dataclass
class FunctionInfo:
    path: str
    name: str
    line: int
    length: int
    branches: int


@dataclass
class FileInfo:
    path: str
    language: str
    size: int
    lines: int
    code_lines: int
    blank_lines: int
    comment_lines: int


@dataclass
class Report:
    root_name: str
    total_files: int = 0
    total_lines: int = 0
    code_lines: int = 0
    blank_lines: int = 0
    comment_lines: int = 0
    total_size: int = 0
    skipped_binary: int = 0
    skipped_large: int = 0
    languages: dict = field(default_factory=dict)  # name -> {files, lines, code}
    files: list = field(default_factory=list)
    todos: list = field(default_factory=list)
    functions: list = field(default_factory=list)
    health_score: int = 0
    health_checks: list = field(default_factory=list)  # {label, passed, points, max}


def language_of(path: Path) -> str:
    if path.name in ("Dockerfile", "Makefile"):
        return "Other"
    return LANGUAGES.get(path.suffix.lower(), "Other")


def is_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


def count_lines(text: str) -> tuple[int, int, int, int]:
    """Return (total, code, blank, comment)."""
    total = code = blank = comment = 0
    for raw in text.splitlines():
        total += 1
        stripped = raw.strip()
        if not stripped:
            blank += 1
        elif stripped.startswith(COMMENT_PREFIXES):
            comment += 1
        else:
            code += 1
    return total, code, blank, comment


def find_todos(rel_path: str, text: str) -> list[Todo]:
    """Find markers inside comments only, so string literals that merely
    mention a marker word are not counted as open work."""
    found = []
    for number, raw in enumerate(text.splitlines(), start=1):
        match = TODO_RE.search(raw)
        if match and any(prefix in raw[:match.start()]
                         for prefix in ("#", "//", "/*", "<!--", "--")):
            found.append(Todo(
                path=rel_path, line=number,
                kind=match.group(1).upper(),
                text=match.group(2).strip()[:120],
            ))
    return found


_BRANCH_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.Try,
                 ast.With, ast.AsyncWith, ast.BoolOp, ast.IfExp,
                 ast.comprehension)


def python_functions(rel_path: str, text: str) -> list[FunctionInfo]:
    """List functions with length and a simple branch-count complexity hint."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return []
    results = []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            end = getattr(node, "end_lineno", node.lineno)
            branches = sum(
                1 for child in ast.walk(node)
                if isinstance(child, _BRANCH_NODES)
            )
            results.append(FunctionInfo(
                path=rel_path, name=node.name, line=node.lineno,
                length=max(1, end - node.lineno + 1), branches=branches,
            ))
    return results


def iter_files(root: Path):
    """Yield files under root, skipping ignored dirs and symlinks."""
    count = 0
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in IGNORE_DIRS and not d.startswith(".")
        )
        for name in sorted(filenames):
            path = Path(dirpath) / name
            if path.is_symlink():
                continue
            count += 1
            if count > MAX_FILES:
                return
            yield path


def health(report: Report, root: Path) -> tuple[int, list]:
    """Transparent 0-100 score. Every point is explained."""
    names = {Path(f.path).name.lower() for f in report.files}
    paths = [f.path.lower() for f in report.files]
    checks = []

    def add(label, passed, points):
        checks.append({"label": label, "passed": bool(passed),
                       "points": points if passed else 0, "max": points})

    add("Has a README", any(n.startswith("readme") for n in names), 20)
    add("Has a licence (LICENSE)", any(n.startswith("license") or
                                       n.startswith("licence") for n in names), 15)
    add("Has tests", any("test" in p for p in paths), 20)
    add("Has a .gitignore", (root / ".gitignore").exists(), 10)
    add("Has a SECURITY file", any(n.startswith("security") for n in names), 10)
    todo_density = len(report.todos) / max(1, report.code_lines) * 1000
    add("Few open TODO/FIXME markers (< 5 per 1k code lines)",
        todo_density < 5, 10)
    big = [f for f in report.files if f.lines > 800]
    add("No giant files (all under 800 lines)", not big, 10)
    add("Some documentation or comments",
        report.comment_lines > 0 or "Markdown" in report.languages, 5)
    return sum(c["points"] for c in checks), checks


def scan(root: Path) -> Report:
    root = root.resolve()
    if not root.is_dir():
        raise NotADirectoryError(f"Not a folder: {root}")
    report = Report(root_name=root.name)
    lang_counter: dict[str, dict] = {}

    for path in iter_files(root):
        rel = str(path.relative_to(root))
        try:
            size = path.stat().st_size
        except OSError:
            continue
        if size > MAX_FILE_BYTES:
            report.skipped_large += 1
            continue
        try:
            data = path.read_bytes()
        except OSError:
            continue
        if is_binary(data):
            report.skipped_binary += 1
            continue
        text = data.decode("utf-8", errors="replace")
        total, code, blank, comment = count_lines(text)
        language = language_of(path)
        info = FileInfo(path=rel, language=language, size=size, lines=total,
                        code_lines=code, blank_lines=blank,
                        comment_lines=comment)
        report.files.append(info)
        report.total_files += 1
        report.total_lines += total
        report.code_lines += code
        report.blank_lines += blank
        report.comment_lines += comment
        report.total_size += size
        bucket = lang_counter.setdefault(
            language, {"files": 0, "lines": 0, "code": 0})
        bucket["files"] += 1
        bucket["lines"] += total
        bucket["code"] += code
        report.todos.extend(find_todos(rel, text))
        if path.suffix.lower() == ".py":
            report.functions.extend(python_functions(rel, text))

    report.languages = dict(sorted(
        lang_counter.items(), key=lambda item: -item[1]["code"]))
    report.files.sort(key=lambda f: -f.lines)
    report.functions.sort(key=lambda fn: -(fn.length + fn.branches * 3))
    report.health_score, report.health_checks = health(report, root)
    return report


def human_size(size: int) -> str:
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.0f} {unit}" if unit == "B" else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def bar(fraction: float, width: int = 28) -> str:
    filled = round(max(0.0, min(1.0, fraction)) * width)
    return "█" * filled + "░" * (width - filled)


def render_terminal(report: Report, top: int = 8) -> str:
    lines = []
    lines.append(f"🩻 Repo X-Ray — {report.root_name}")
    lines.append("─" * 52)
    lines.append(
        f"Files {report.total_files} · Lines {report.total_lines:,} · "
        f"Code {report.code_lines:,} · Size {human_size(report.total_size)}")
    lines.append(
        f"Blank {report.blank_lines:,} · Comments {report.comment_lines:,} · "
        f"Skipped {report.skipped_binary} binary, {report.skipped_large} large")
    lines.append("")
    lines.append("Languages (by code lines)")
    total_code = max(1, report.code_lines)
    for name, stats in list(report.languages.items())[:top]:
        share = stats["code"] / total_code
        lines.append(
            f"  {name:<14} {bar(share)} {share * 100:5.1f}%  "
            f"{stats['code']:,} lines · {stats['files']} files")
    lines.append("")
    lines.append(f"Biggest files (top {min(top, len(report.files))})")
    for info in report.files[:top]:
        lines.append(
            f"  {info.lines:>6,} lines  {human_size(info.size):>9}  {info.path}")
    if report.functions:
        lines.append("")
        lines.append("Most complex Python functions (length + branches)")
        for fn in report.functions[:top]:
            lines.append(
                f"  {fn.name}()  {fn.length} lines · {fn.branches} branches  "
                f"{fn.path}:{fn.line}")
    lines.append("")
    kinds = Counter(t.kind for t in report.todos)
    summary = ", ".join(f"{k} {v}" for k, v in sorted(kinds.items())) or "none"
    lines.append(f"Open markers: {len(report.todos)} ({summary})")
    for todo in report.todos[:top]:
        lines.append(f"  {todo.kind} {todo.path}:{todo.line} {todo.text}")
    lines.append("")
    lines.append(f"Health score: {report.health_score}/100  "
                 f"{bar(report.health_score / 100)}")
    for check in report.health_checks:
        mark = "✓" if check["passed"] else "✗"
        lines.append(f"  {mark} {check['label']}  "
                     f"({check['points']}/{check['max']})")
    return "\n".join(lines)


def donut_svg(report: Report, size: int = 190) -> str:
    """SVG donut of language share by code lines."""
    total = max(1, report.code_lines)
    radius, stroke = 74, 30
    circumference = 2 * math.pi * radius
    offset = 0.0
    segments = []
    for name, stats in report.languages.items():
        share = stats["code"] / total
        if share <= 0:
            continue
        length = share * circumference
        color = LANG_COLORS.get(name, LANG_COLORS["Other"])
        segments.append(
            f'<circle cx="95" cy="95" r="{radius}" fill="none" '
            f'stroke="{color}" stroke-width="{stroke}" '
            f'stroke-dasharray="{length:.2f} {circumference - length:.2f}" '
            f'stroke-dashoffset="{-offset:.2f}" '
            f'transform="rotate(-90 95 95)"><title>'
            f'{html.escape(name)} {share * 100:.1f}%</title></circle>')
        offset += length
    centre = (f'<text x="95" y="90" text-anchor="middle" class="donut-num">'
              f'{report.code_lines:,}</text>'
              f'<text x="95" y="112" text-anchor="middle" class="donut-sub">'
              f'code lines</text>')
    return (f'<svg viewBox="0 0 190 190" width="{size}" height="{size}" '
            f'role="img" aria-label="Language breakdown">'
            + "".join(segments) + centre + "</svg>")


def render_html(report: Report, top: int = 10) -> str:
    esc = html.escape
    total_code = max(1, report.code_lines)
    lang_rows = "".join(
        f'<div class="lang"><span class="dot" style="background:'
        f'{LANG_COLORS.get(name, LANG_COLORS["Other"])}"></span>'
        f'<span class="lang-name">{esc(name)}</span>'
        f'<span class="track"><span class="fill" style="width:'
        f'{stats["code"] / total_code * 100:.1f}%;background:'
        f'{LANG_COLORS.get(name, LANG_COLORS["Other"])}"></span></span>'
        f'<span class="lang-num">{stats["code"] / total_code * 100:.1f}% · '
        f'{stats["code"]:,} lines · {stats["files"]} files</span></div>'
        for name, stats in report.languages.items()
    )
    file_rows = "".join(
        f"<tr><td>{esc(f.path)}</td><td>{esc(f.language)}</td>"
        f"<td class='num'>{f.lines:,}</td><td class='num'>{f.code_lines:,}</td>"
        f"<td class='num'>{human_size(f.size)}</td></tr>"
        for f in report.files[:top]
    )
    fn_rows = "".join(
        f"<tr><td>{esc(fn.name)}()</td><td>{esc(fn.path)}:{fn.line}</td>"
        f"<td class='num'>{fn.length}</td><td class='num'>{fn.branches}</td></tr>"
        for fn in report.functions[:top]
    ) or "<tr><td colspan='4'>No Python functions found.</td></tr>"
    todo_rows = "".join(
        f"<tr><td><span class='tag'>{esc(t.kind)}</span></td>"
        f"<td>{esc(t.path)}:{t.line}</td><td>{esc(t.text)}</td></tr>"
        for t in report.todos[:25]
    ) or "<tr><td colspan='3'>No open markers. Clean.</td></tr>"
    check_rows = "".join(
        f"<li class='{'ok' if c['passed'] else 'miss'}'>"
        f"{'✓' if c['passed'] else '✗'} {esc(c['label'])} "
        f"<span>{c['points']}/{c['max']}</span></li>"
        for c in report.health_checks
    )
    score = report.health_score
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Repo X-Ray — {esc(report.root_name)}</title>
<style>
*{{box-sizing:border-box}}body{{margin:0;font-family:system-ui,-apple-system,
'Segoe UI',sans-serif;background:#0b1020;color:#e6eaf2;padding:32px 18px}}
.wrap{{max-width:980px;margin:auto}}h1{{font-size:2rem;margin:0 0 4px}}
.sub{{color:#93a0b8;margin-bottom:24px}}
.grid{{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));
gap:14px;margin-bottom:14px}}
.card{{background:linear-gradient(160deg,#151c33,#10162a);border:1px solid
#24304f;border-radius:16px;padding:18px;margin-bottom:14px}}
.stat b{{font-size:1.7rem;display:block}}
.stat span{{color:#93a0b8;font-size:.85rem}}
h2{{font-size:1.05rem;margin:0 0 14px}}
.flex{{display:flex;gap:26px;flex-wrap:wrap;align-items:center}}
.langs{{flex:1;min-width:280px}}
.lang{{display:flex;align-items:center;gap:10px;margin:9px 0;font-size:.92rem}}
.dot{{width:11px;height:11px;border-radius:50%;flex:none}}
.lang-name{{width:110px;flex:none}}
.track{{flex:1;height:9px;background:#1d2745;border-radius:99px;overflow:hidden}}
.fill{{display:block;height:100%;border-radius:99px}}
.lang-num{{color:#93a0b8;min-width:170px;text-align:right}}
table{{width:100%;border-collapse:collapse;font-size:.92rem}}
td,th{{padding:8px 6px;border-bottom:1px solid #1d2745;text-align:left}}
.num{{text-align:right;font-variant-numeric:tabular-nums}}
.tag{{background:#3a2b12;color:#ffb13b;padding:2px 8px;border-radius:99px;
font-size:.78rem;font-weight:700}}
.score{{font-size:3rem;font-weight:800}}
.gauge{{height:12px;background:#1d2745;border-radius:99px;overflow:hidden;
margin:10px 0 16px}}.gauge i{{display:block;height:100%;width:{score}%;
background:linear-gradient(90deg,#4f8cff,#37d99a)}}
ul{{list-style:none;padding:0;margin:0}}li{{padding:6px 0;font-size:.94rem}}
li span{{float:right;color:#93a0b8}}li.ok{{color:#b7f0d4}}li.miss{{color:#f2b8b5}}
.donut-num{{fill:#e6eaf2;font-size:24px;font-weight:800}}
.donut-sub{{fill:#93a0b8;font-size:12px}}
footer{{color:#5f6d88;font-size:.85rem;text-align:center;margin-top:8px}}
</style></head><body><div class="wrap">
<h1>🩻 Repo X-Ray — {esc(report.root_name)}</h1>
<p class="sub">Generated locally by Repo X-Ray v{VERSION}. No data left this machine.</p>
<div class="grid">
<div class="card stat"><b>{report.total_files}</b><span>files scanned</span></div>
<div class="card stat"><b>{report.total_lines:,}</b><span>total lines</span></div>
<div class="card stat"><b>{report.code_lines:,}</b><span>code lines</span></div>
<div class="card stat"><b>{human_size(report.total_size)}</b><span>project size</span></div>
<div class="card stat"><b>{len(report.todos)}</b><span>open markers</span></div>
</div>
<div class="card"><h2>Languages</h2><div class="flex">{donut_svg(report)}
<div class="langs">{lang_rows}</div></div></div>
<div class="card"><h2>Health score</h2>
<div class="score">{score}<small>/100</small></div>
<div class="gauge"><i></i></div><ul>{check_rows}</ul></div>
<div class="card"><h2>Biggest files</h2><table>
<tr><th>File</th><th>Language</th><th class="num">Lines</th>
<th class="num">Code</th><th class="num">Size</th></tr>{file_rows}</table></div>
<div class="card"><h2>Most complex Python functions</h2><table>
<tr><th>Function</th><th>Where</th><th class="num">Lines</th>
<th class="num">Branches</th></tr>{fn_rows}</table></div>
<div class="card"><h2>Open markers</h2><table>
<tr><th>Kind</th><th>Where</th><th>Note</th></tr>{todo_rows}</table></div>
<footer>Repo X-Ray · zero dependencies · scan any folder with
<code>python3 xray.py &lt;folder&gt; --html report.html</code></footer>
</div></body></html>"""


def report_as_dict(report: Report) -> dict:
    data = asdict(report)
    return data


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="xray", description="Scan a project folder and report what's inside.")
    parser.add_argument("path", nargs="?", default=".",
                        help="project folder to scan (default: current folder)")
    parser.add_argument("--html", metavar="FILE",
                        help="also write a self-contained HTML report")
    parser.add_argument("--json", action="store_true",
                        help="print the full report as JSON instead of text")
    parser.add_argument("--top", type=int, default=8,
                        help="rows to show in each list (default: 8)")
    parser.add_argument("--version", action="version",
                        version=f"repo-xray {VERSION}")
    args = parser.parse_args(argv)

    try:
        report = scan(Path(args.path))
    except NotADirectoryError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    if args.json:
        print(json.dumps(report_as_dict(report), indent=2))
    else:
        print(render_terminal(report, top=max(1, args.top)))
    if args.html:
        Path(args.html).write_text(render_html(report), encoding="utf-8")
        print(f"\nHTML report written to {args.html}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
