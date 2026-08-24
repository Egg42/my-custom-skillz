#!/usr/bin/env bash
# Stop hook: warn when this session's context crosses a checkpoint threshold.
# Silent below ORANGE. ORANGE warns once per session (on entry); RED warns every
# stop, because by then every extra turn makes the eventual checkpoint worse.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
STATE_DIR="$HOME/.claude/checkpoint-state"

payload="$(cat 2>/dev/null || true)"
sid="$(printf '%s' "$payload" | python3 -c 'import sys,json
try: print(json.load(sys.stdin).get("session_id") or "")
except Exception: print("")' 2>/dev/null || true)"

# Empty CHECKPOINT_SESSION falls back to the newest transcript, which is this one.
status="$(CHECKPOINT_SESSION="$sid" "$HERE/driver.sh" status --json 2>/dev/null || true)"
[ -n "$status" ] || exit 0

mkdir -p "$STATE_DIR"
find "$STATE_DIR" -type f -mtime +14 -delete 2>/dev/null || true

# The status JSON goes in argv, not stdin: `python3 -` reads its program from
# stdin, so a heredoc here would clobber anything piped in.
python3 - "$STATE_DIR/${sid:-unknown}.band" "$status" <<'PY'
import json, os, sys

state_path = sys.argv[1]
try:
    d = json.loads(sys.argv[2])
except Exception:
    raise SystemExit(0)
if "error" in d:
    raise SystemExit(0)

band = d["band"]
if band in ("GREEN", "YELLOW"):
    # Reset so a later climb back into ORANGE warns again (e.g. after a compact).
    try: os.path.exists(state_path) and os.remove(state_path)
    except OSError: pass
    raise SystemExit(0)

try:
    previous = open(state_path).read().strip()
except OSError:
    previous = ""

# ORANGE nags once; RED nags every stop.
if band == "ORANGE" and previous in ("ORANGE", "RED"):
    raise SystemExit(0)

try:
    open(state_path, "w").write(band)
except OSError:
    pass

ctx = "{:,}".format(d["context_tokens"])
if band == "ORANGE":
    msg = (f"Context {ctx} tokens — ORANGE. Wrap up the task in flight, then run "
           f"/checkpoint and start a fresh session. Checkpointing now produces a "
           f"better ledger than checkpointing at RED.")
else:
    msg = (f"Context {ctx} tokens — RED. Run /checkpoint now and /clear; "
           f"don't start new work in this session.")

print(json.dumps({"systemMessage": msg, "suppressOutput": True}))
PY
