#!/usr/bin/env python3
"""Find where a symbol is DEFINED, separately from where it is merely mentioned.

Plain grep for a common name returns hundreds of hits - comments, strings,
imports, unrelated symbols - and you burn context opening files to work out
which one matters. This separates definition-shaped matches from the rest and
caps output, so the answer arrives as coordinates rather than as file contents.

Usage:
    python3 findsym.py <symbol> [--root .] [--refs] [--lang python] [--max 25]
"""

import argparse
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import list_files, read_text, lang_of, have, is_code  # noqa: E402

# Definition-shaped prefixes by language. {S} is replaced with the escaped symbol.
DEF_PATTERNS = {
    "python": [r"^\s*(?:async\s+)?def\s+{S}\b", r"^\s*class\s+{S}\b", r"^{S}\s*[:=][^=]"],
    "javascript": [r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*{S}\b",
                   r"^\s*(?:export\s+)?class\s+{S}\b",
                   r"^\s*(?:export\s+)?(?:const|let|var)\s+{S}\s*=",
                   r"^\s*{S}\s*\([^)]*\)\s*\{{"],
    "typescript": [r"^\s*(?:export\s+)?(?:default\s+)?(?:async\s+)?function\s*\*?\s*{S}\b",
                   r"^\s*(?:export\s+)?(?:abstract\s+)?class\s+{S}\b",
                   r"^\s*(?:export\s+)?(?:interface|type|enum)\s+{S}\b",
                   r"^\s*(?:export\s+)?(?:const|let|var)\s+{S}\s*[:=]",
                   r"^\s*(?:public|private|protected|readonly|static|async)?\s*{S}\s*[(<]"],
    "go": [r"^func\s+(?:\([^)]*\)\s*)?{S}\b", r"^type\s+{S}\b", r"^(?:var|const)\s+{S}\b"],
    "rust": [r"^\s*(?:pub\s*(?:\([^)]*\))?\s*)?(?:async\s+)?fn\s+{S}\b",
             r"^\s*(?:pub\s*(?:\([^)]*\))?\s*)?(?:struct|enum|trait|type|const|static)\s+{S}\b"],
    "ruby": [r"^\s*def\s+(?:self\.)?{S}\b", r"^\s*(?:class|module)\s+{S}\b"],
    "java": [r"^\s*(?:public|private|protected|abstract|final|static|\s)*(?:class|interface|enum)\s+{S}\b",
             r"^\s*(?:public|private|protected|static|final|\s)+[\w<>\[\],\s]+\s+{S}\s*\("],
    "php": [r"^\s*(?:abstract\s+|final\s+)?class\s+{S}\b",
            r"^\s*interface\s+{S}\b", r"^\s*trait\s+{S}\b",
            r"^\s*(?:public\s+|private\s+|protected\s+|static\s+|abstract\s+|final\s+)*function\s+{S}\b"],
    "c": [r"^[\w][\w\s\*]*\s+\*?{S}\s*\(", r"^\s*(?:typedef\s+)?struct\s+{S}\b",
          r"^\s*#define\s+{S}\b"],
    "shell": [r"^\s*(?:function\s+)?{S}\s*\(\)", r"^\s*{S}="],
    "sql": [r"^\s*CREATE\s+.*\b{S}\b"],
}
for _alias, _base in [("cpp", "c"), ("csharp", "java"), ("kotlin", "java"),
                      ("swift", "java"), ("scala", "java"), ("vue", "javascript"),
                      ("svelte", "javascript"), ("elixir", "ruby"), ("lua", "shell"),
                      ("r", "shell"), ("objc", "c")]:
    DEF_PATTERNS.setdefault(_alias, DEF_PATTERNS[_base])

COMMENT_PREFIX = re.compile(r"^\s*(#|//|/\*|\*|--|<!--|\"\"\"|''')")


def rg_search(symbol, root):
    """Use ripgrep when present - much faster on big repos."""
    cmd = ["rg", "--line-number", "--no-heading", "--color", "never",
           "--max-columns", "300", "--word-regexp", "--fixed-strings", symbol, root]
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    except Exception:
        return None
    if out.returncode not in (0, 1):
        return None
    hits = []
    for line in out.stdout.splitlines():
        parts = line.split(":", 2)
        if len(parts) == 3 and parts[1].isdigit():
            hits.append((os.path.relpath(parts[0], root), int(parts[1]), parts[2]))
    return hits


def py_search(symbol, root, lang_filter):
    word = re.compile(r"\b" + re.escape(symbol) + r"\b")
    hits = []
    for rel in list_files(root):
        if lang_filter and lang_of(rel) != lang_filter:
            continue
        src = read_text(os.path.join(root, rel))
        if src is None or symbol not in src:
            continue
        for i, line in enumerate(src.splitlines(), 1):
            if len(line) < 500 and word.search(line):
                hits.append((rel, i, line))
    return hits


def classify(hits, symbol, lang_filter):
    esc = re.escape(symbol)
    cache = {}
    defs, refs = [], []
    for rel, lineno, text in hits:
        lang = lang_of(rel)
        if lang_filter and lang != lang_filter:
            continue
        if lang not in cache:
            cache[lang] = [re.compile(p.replace("{S}", esc))
                           for p in DEF_PATTERNS.get(lang, [])]
        if any(rx.search(text) for rx in cache[lang]):
            defs.append((rel, lineno, text.strip()))
        elif not COMMENT_PREFIX.match(text):
            refs.append((rel, lineno, text.strip()))
    return defs, refs


def show(title, rows, cap):
    print(f"\n{title} ({len(rows)})")
    if not rows:
        print("  none")
        return
    for rel, lineno, text in rows[:cap]:
        snippet = text if len(text) <= 110 else text[:107] + "..."
        print(f"  {rel}:{lineno}: {snippet}")
    if len(rows) > cap:
        print(f"  ... {len(rows) - cap} more suppressed. Narrow with --lang, "
              f"--root <subdir>, or raise --max.")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("symbol")
    ap.add_argument("--root", default=".")
    ap.add_argument("--refs", action="store_true", help="also list non-definition uses")
    ap.add_argument("--lang", default=None, help="restrict to one language, e.g. python")
    ap.add_argument("--max", type=int, default=25, help="cap rows per section (default 25)")
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    hits = rg_search(args.symbol, root) if have("rg") else None
    engine = "ripgrep"
    if hits is None:
        hits = py_search(args.symbol, root, args.lang)
        engine = "python fallback (install ripgrep for speed)"

    hits = [h for h in hits if is_code(h[0]) or lang_of(h[0]) in ("config", "markdown")]
    defs, refs = classify(hits, args.symbol, args.lang)

    print(f"symbol: {args.symbol}   root: {args.root}   engine: {engine}")
    print(f"raw matches: {len(hits)}  ->  {len(defs)} definition-shaped, {len(refs)} other uses")
    show("DEFINITIONS", defs, args.max)
    if args.refs:
        show("REFERENCES", refs, args.max)
    else:
        print(f"\n(--refs to list the {len(refs)} non-definition uses)")

    if defs:
        rel, lineno, _ = defs[0]
        print(f"\nNext: python3 outline.py {rel}   # structure before reading")
    elif refs:
        print("\nNo definition found. It may be dynamically generated, imported from a "
              "dependency, or defined in a language without patterns here.")


if __name__ == "__main__":
    main()
