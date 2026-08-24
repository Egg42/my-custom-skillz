#!/usr/bin/env python3
"""Print a file's structure (symbols + line ranges) without loading its contents.

Lets you see what is in a 2,000-line file for the cost of a 40-line outline,
then Read only the line range you actually need.

Usage:
    python3 outline.py <file> [<file> ...] [--max-symbols N] [--private]
"""

import argparse
import ast
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import read_text, lang_of, est_tokens  # noqa: E402

# Declaration patterns per language. Each entry: (kind, compiled regex with a
# `name` group). Deliberately conservative - a missed symbol costs a grep, a
# false symbol costs a wasted Read.
PATTERNS = {
    "javascript": [
        ("class", r"^\s*(?:export\s+)?(?:default\s+)?class\s+(?P<name>\w+)"),
        ("func", r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*(?P<name>\w+)"),
        ("const", r"^\s*(?:export\s+)?(?:const|let|var)\s+(?P<name>\w+)\s*=\s*(?:async\s*)?(?:\([^)]*\)|\w+)\s*=>"),
        ("method", r"^\s{2,}(?:public\s+|private\s+|protected\s+|async\s+|static\s+|get\s+|set\s+)*"
                   r"(?P<name>\w+)\s*\([^)]*\)\s*(?::\s*[\w<>\[\]\|,\. ]+)?\s*\{"),
    ],
    "go": [
        ("func", r"^func\s+(?:\([^)]*\)\s*)?(?P<name>\w+)"),
        ("type", r"^type\s+(?P<name>\w+)"),
    ],
    "rust": [
        ("fn", r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?fn\s+(?P<name>\w+)"),
        ("struct", r"^\s*(?:pub(?:\([^)]*\))?\s+)?struct\s+(?P<name>\w+)"),
        ("enum", r"^\s*(?:pub(?:\([^)]*\))?\s+)?enum\s+(?P<name>\w+)"),
        ("trait", r"^\s*(?:pub(?:\([^)]*\))?\s+)?trait\s+(?P<name>\w+)"),
        ("impl", r"^\s*impl(?:<[^>]*>)?\s+(?P<name>[\w:<>, ]+)"),
    ],
    "ruby": [
        ("class", r"^\s*class\s+(?P<name>\w+)"),
        ("module", r"^\s*module\s+(?P<name>\w+)"),
        ("def", r"^\s*def\s+(?P<name>[\w.?!=]+)"),
    ],
    "java": [
        ("class", r"^\s*(?:public\s+|private\s+|protected\s+|abstract\s+|final\s+|static\s+)*class\s+(?P<name>\w+)"),
        ("interface", r"^\s*(?:public\s+)?interface\s+(?P<name>\w+)"),
        ("method", r"^\s+(?:public|private|protected)\s+(?:static\s+)?(?:final\s+)?[\w<>\[\],\s]+\s+(?P<name>\w+)\s*\("),
    ],
    "c": [
        ("func", r"^[\w][\w\s\*]*\s+\*?(?P<name>\w+)\s*\([^;]*\)\s*\{"),
        ("struct", r"^\s*(?:typedef\s+)?struct\s+(?P<name>\w+)"),
    ],
    "php": [
        ("interface", r"^\s*interface\s+(?P<name>\w+)"),
        ("trait", r"^\s*trait\s+(?P<name>\w+)"),
        ("class", r"^\s*(?:abstract\s+|final\s+)?class\s+(?P<name>\w+)"),
        ("func", r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|abstract\s+|final\s+)*function\s+(?P<name>\w+)"),
    ],
    "shell": [
        ("func", r"^\s*(?:function\s+)?(?P<name>[\w-]+)\s*\(\)\s*\{"),
    ],
    "sql": [
        ("obj", r"^\s*CREATE\s+(?:OR\s+REPLACE\s+)?(?:TABLE|VIEW|FUNCTION|PROCEDURE|INDEX)\s+(?:IF\s+NOT\s+EXISTS\s+)?(?P<name>[\w.\"]+)"),
    ],
}
PATTERNS["typescript"] = PATTERNS["javascript"] + [
    ("interface", r"^\s*(?:export\s+)?interface\s+(?P<name>\w+)"),
    ("type", r"^\s*(?:export\s+)?type\s+(?P<name>\w+)"),
    ("enum", r"^\s*(?:export\s+)?(?:const\s+)?enum\s+(?P<name>\w+)"),
]
PATTERNS["vue"] = PATTERNS["javascript"]
PATTERNS["svelte"] = PATTERNS["javascript"]
PATTERNS["cpp"] = PATTERNS["c"] + [("class", r"^\s*class\s+(?P<name>\w+)")]
PATTERNS["csharp"] = PATTERNS["java"]
_KT_MOD = (r"(?:public\s+|private\s+|protected\s+|internal\s+|expect\s+|actual\s+|"
           r"abstract\s+|open\s+|final\s+|sealed\s+|data\s+|value\s+|inner\s+|"
           r"annotation\s+|enum\s+|external\s+|companion\s+)*")
_KT_FUNMOD = (r"(?:public\s+|private\s+|protected\s+|internal\s+|expect\s+|actual\s+|"
              r"suspend\s+|override\s+|operator\s+|infix\s+|inline\s+|tailrec\s+|"
              r"external\s+)*")
# Order matters: outline_regex breaks on first match, so "fun interface" must be
# tried before the plain "fun" rule or it would capture the name "interface".
PATTERNS["kotlin"] = [
    ("interface", r"^\s*" + _KT_MOD + r"(?:fun\s+)?interface\s+(?P<name>\w+)"),
    ("object", r"^\s*" + _KT_MOD + r"object\s+(?P<name>\w+)"),
    ("class", r"^\s*" + _KT_MOD + r"class\s+(?P<name>\w+)"),
    ("fun", r"^\s*" + _KT_FUNMOD + r"fun\s+(?:<[^>]*>\s*)?(?:\w+(?:<[^>]*>)?\.)?(?P<name>\w+)\s*\("),
]
PATTERNS["swift"] = [
    ("class", r"^\s*(?:public\s+|private\s+|final\s+)*(?:class|struct|enum|protocol)\s+(?P<name>\w+)"),
    ("func", r"^\s*(?:public\s+|private\s+|static\s+|override\s+)*func\s+(?P<name>\w+)"),
]
PATTERNS["elixir"] = [
    ("module", r"^\s*defmodule\s+(?P<name>[\w.]+)"),
    ("def", r"^\s*defp?\s+(?P<name>[\w?!]+)"),
]
PATTERNS["scala"] = [
    ("obj", r"^\s*(?:case\s+)?(?:class|object|trait)\s+(?P<name>\w+)"),
    ("def", r"^\s*def\s+(?P<name>\w+)"),
]
PATTERNS["lua"] = [("func", r"^\s*(?:local\s+)?function\s+(?P<name>[\w.:]+)")]
PATTERNS["r"] = [("func", r"^\s*(?P<name>[\w.]+)\s*(?:<-|=)\s*function")]


def outline_python(src):
    """Exact structure via the ast module - no regex guessing."""
    try:
        tree = ast.parse(src)
    except SyntaxError as exc:
        return None, f"syntax error at line {exc.lineno}"

    rows = []

    def sig(node):
        args = [a.arg for a in node.args.args]
        if node.args.vararg:
            args.append("*" + node.args.vararg.arg)
        if node.args.kwarg:
            args.append("**" + node.args.kwarg.arg)
        shown = ", ".join(args[:5]) + (", ..." if len(args) > 5 else "")
        return f"({shown})"

    def walk(node, depth):
        for child in getattr(node, "body", []):
            if isinstance(child, ast.ClassDef):
                rows.append((child.lineno, getattr(child, "end_lineno", child.lineno),
                             depth, "class", child.name, ""))
                walk(child, depth + 1)
            elif isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                kind = "async def" if isinstance(child, ast.AsyncFunctionDef) else "def"
                rows.append((child.lineno, getattr(child, "end_lineno", child.lineno),
                             depth, kind, child.name, sig(child)))
                walk(child, depth + 1)
            elif depth == 0 and isinstance(child, ast.Assign):
                for tgt in child.targets:
                    if isinstance(tgt, ast.Name) and tgt.id.isupper():
                        rows.append((child.lineno, child.lineno, 0, "const", tgt.id, ""))
    walk(tree, 0)
    rows.sort(key=lambda r: r[0])
    return rows, None


def outline_regex(src, lang):
    pats = PATTERNS.get(lang)
    if not pats:
        return None, f"no outline patterns for '{lang}'"
    compiled = [(kind, re.compile(rx)) for kind, rx in pats]
    rows = []
    seen = set()
    for i, line in enumerate(src.splitlines(), 1):
        if len(line) > 400:
            continue
        for kind, rx in compiled:
            m = rx.match(line)
            if m:
                name = m.group("name").strip()
                if (i, name) in seen:
                    continue
                seen.add((i, name))
                depth = 1 if line[:1].isspace() else 0
                rows.append((i, i, depth, kind, name, ""))
                break
    return rows, None


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("files", nargs="+")
    ap.add_argument("--max-symbols", type=int, default=80,
                    help="cap symbols printed per file (default 80)")
    ap.add_argument("--private", action="store_true",
                    help="include _underscore-prefixed symbols (hidden by default)")
    args = ap.parse_args()

    for path in args.files:
        src = read_text(path)
        if src is None:
            print(f"{path}: unreadable or binary\n")
            continue

        n_lines = src.count("\n") + 1
        full_cost = est_tokens(len(src))
        lang = lang_of(path)

        rows, err = (outline_python(src) if lang == "python" else outline_regex(src, lang))

        print(f"=== {path}  [{lang}, {n_lines} lines, ~{full_cost} tokens if read whole] ===")
        if err or rows is None:
            print(f"  ! {err}. Fall back to Grep, or Read with offset/limit.\n")
            continue
        if not args.private:
            rows = [r for r in rows if not r[4].startswith("_") or r[4].startswith("__")]
        if not rows:
            print("  (no top-level symbols found - likely a config, data, or script file)\n")
            continue

        shown = rows[: args.max_symbols]
        for start, end, depth, kind, name, signature in shown:
            span = f"{start}-{end}" if end > start else f"{start}"
            print(f"  {span:>12}  {'  ' * depth}{kind} {name}{signature}")
        if len(rows) > len(shown):
            print(f"  ... {len(rows) - len(shown)} more symbols (raise --max-symbols to see them)")
        print(f"  -> Read the range you need, e.g. Read({path}, offset=<start>, limit=<end-start>)\n")


if __name__ == "__main__":
    main()
