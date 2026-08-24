#!/usr/bin/env python3
"""Price a read before you make it.

Answers "what will it cost me to read these files, and should I delegate this
to a subagent instead?" Files and directories both work.

Usage:
    python3 budget.py src/auth/ src/models/user.py [--window 200000]
"""

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import list_files, read_text, lang_of, est_tokens, human  # noqa: E402


def collect(target):
    if os.path.isfile(target):
        return [target]
    if os.path.isdir(target):
        return [os.path.join(target, f) for f in list_files(target)]
    return []


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--window", type=int, default=200_000,
                    help="your context window size (default 200000)")
    ap.add_argument("--top", type=int, default=12)
    args = ap.parse_args()

    rows = []
    missing = []
    for target in args.paths:
        found = collect(target)
        if not found:
            missing.append(target)
        for path in found:
            src = read_text(path)
            if src is None:
                continue
            rows.append((path, lang_of(path), src.count("\n") + 1, est_tokens(len(src))))

    if missing:
        print(f"not found: {', '.join(missing)}")
    if not rows:
        print("Nothing readable at those paths.")
        return 1

    total = sum(r[3] for r in rows)
    pct = 100 * total / args.window

    print(f"{len(rows)} files, {human(sum(r[2] for r in rows))} lines, "
          f"~{human(total)} tokens = {pct:.1f}% of a {human(args.window)} window\n")

    for path, lang, n_lines, tok in sorted(rows, key=lambda r: -r[3])[: args.top]:
        bar = "#" * max(1, round(30 * tok / max(r[3] for r in rows)))
        print(f"  {human(tok):>7}  {n_lines:>6}L  {bar:<30} {path}")
    if len(rows) > args.top:
        rest = sum(r[3] for r in sorted(rows, key=lambda r: -r[3])[args.top:])
        print(f"  {human(rest):>7}         {'':<30} ...{len(rows)-args.top} more files")

    print()
    if pct < 5:
        print("VERDICT: cheap. Read directly.")
    elif pct < 15:
        print("VERDICT: moderate. Read the ones you need; outline.py the rest.")
    else:
        print("VERDICT: expensive. Delegate to a subagent so only its summary "
              "returns to this context, or outline.py first and read line ranges.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
