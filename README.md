# 🩻 Repo X-Ray

**Scan any project folder and see what's really inside** — languages, lines of
code, biggest files, open TODOs, complex functions, and a transparent
0–100 health score. One Python file, zero dependencies, everything runs
locally on your machine.

![Python](https://img.shields.io/badge/Python-3.9%2B-blue)
![Dependencies](https://img.shields.io/badge/dependencies-zero-brightgreen)
![Licence](https://img.shields.io/badge/licence-MIT-green)

## Why?

Before uploading a project, sharing it, or picking up an old folder after
months, you want quick answers: How big is it? What languages? Where are the
unfinished TODOs? Which functions got complicated? Is there a README, a
licence, tests? Repo X-Ray answers all of that in one command — and can turn
the answer into a beautiful, self-contained HTML dashboard you can open in
any browser or share as a single file.

## Quick start

No installation, no packages to download. You only need Python 3.9 or newer.

```bash
git clone https://github.com/landgeom158-svg/repo-xray.git
cd repo-xray

# Scan any project folder
python3 xray.py ~/my-project

# Also write a shareable HTML report
python3 xray.py ~/my-project --html report.html

# Machine-readable output for scripts
python3 xray.py ~/my-project --json
```

Example output:

```text
🩻 Repo X-Ray — kana-quest
────────────────────────────────────────────────────
Files 9 · Lines 579 · Code 469 · Size 22.9 KB
Blank 63 · Comments 47 · Skipped 0 binary, 0 large

Languages (by code lines)
  JavaScript     █████████████████░░░░░░░░░░░  59.7%  280 lines · 3 files
  CSS            ████░░░░░░░░░░░░░░░░░░░░░░░░  13.9%  65 lines · 1 files
  HTML           ████░░░░░░░░░░░░░░░░░░░░░░░░  13.0%  61 lines · 1 files

Health score: 100/100  ████████████████████████████
  ✓ Has a README  (20/20)
  ✓ Has tests  (20/20)
  ...
```

## What it reports

| Section | What you learn |
| --- | --- |
| Overview | Files scanned, total/code/blank/comment lines, project size |
| Languages | Share by code lines, with a donut chart in the HTML report |
| Biggest files | The files most likely to need splitting |
| Complex functions | Python functions ranked by length + branch count (via `ast`) |
| Open markers | Every `TODO`, `FIXME`, `HACK` and `XXX`, with file and line |
| Health score | 0–100, with every point explained (README, licence, tests, `.gitignore`, SECURITY file, TODO density, giant files, documentation) |

## Options

```text
python3 xray.py [path] [--html FILE] [--json] [--top N] [--version]
```

- `path` — folder to scan (default: current folder)
- `--html FILE` — also write a self-contained HTML dashboard (no internet needed to view it)
- `--json` — print the full report as JSON instead of text
- `--top N` — rows per list (default: 8)

## How it stays safe and fast

- Ignores `.git`, `node_modules`, virtualenvs, build folders and other noise
- Never follows symlinks
- Skips binary files and files over 1 MB; caps the scan at 5,000 files
- Reads only — it never modifies the folder it scans
- Escapes all file content in the HTML report, so scanned text cannot inject markup
- No network access, no telemetry, nothing leaves your machine

## Run the tests

```bash
python3 -m unittest discover -s tests -v
```

## Honest limits

- Comment counting is a line-prefix heuristic (`#`, `//`, `/*`, …), not a full
  parser for every language, so block comments can be slightly miscounted.
- Function complexity is Python-only (it uses the standard `ast` module) and
  the branch count is a simple hint, not a formal cyclomatic complexity score.
- The health score is a friendly checklist, not a quality guarantee — a
  project can score 100 and still have bugs.
- Language detection is by file extension; extensionless scripts count as "Other".

## Roadmap

- [ ] Compare two scans (before/after) to show growth
- [ ] Per-folder breakdown for monorepos
- [ ] Optional git history stats (commits, contributors) when `.git` exists

## Licence

MIT — see [LICENSE](LICENSE). Built by Om as part of a daily
interesting-project series.
