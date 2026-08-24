#!/usr/bin/env bash
# checkpoint driver — context gauge + session-ledger plumbing.
# Deliberately does no summarizing: the agent writes prose, this script only
# supplies facts the agent cannot cheaply observe (token usage, git state).
set -euo pipefail

# Project root comes from the INVOCATION, not the script location. Deriving it
# from ${BASH_SOURCE[0]}/../../.. only holds for a project-local install; a copy
# at ~/.claude/skills/checkpoint resolves that to /Users and every lookup then
# misses silently. CLAUDE_PROJECT_DIR is set for hooks; git/pwd covers CLI use.
REPO_ROOT="${CLAUDE_PROJECT_DIR:-$(git rev-parse --show-toplevel 2>/dev/null || pwd)}"
SESSIONS_DIR="$REPO_ROOT/.claude/sessions"
PROJECT_KEY="$(printf '%s' "$REPO_ROOT" | sed 's|[/.]|-|g')"
TRANSCRIPTS="$HOME/.claude/projects/$PROJECT_KEY"

# Bands are ABSOLUTE token counts, not percentages: the pain threshold is a
# fixed amount of context, and autoCompactWindow can be retuned at any time.
T_YELLOW="${CHECKPOINT_YELLOW:-90000}"
T_ORANGE="${CHECKPOINT_ORANGE:-130000}"
T_RED="${CHECKPOINT_RED:-160000}"

usage() {
  cat <<'USAGE'
checkpoint driver

  status [--json]   live context tokens, band verdict, % of window
  facts             git branch/HEAD/dirty files/recent commits for the ledger
  list              existing ledgers: slug, status, updated, open-item count
  latest            path of the most recently updated ledger
  path <slug>       absolute path for a slug (does not create)
  init <slug>       create ledger from TEMPLATE.md if absent, print path

Env: CHECKPOINT_YELLOW/ORANGE/RED (token thresholds), CHECKPOINT_WINDOW
     (display denominator; defaults to autoCompactWindow), CHECKPOINT_SESSION
USAGE
}

resolve_window() {
  if [ -n "${CHECKPOINT_WINDOW:-}" ]; then printf '%s' "$CHECKPOINT_WINDOW"; return; fi
  python3 - <<'PY'
import json, os
w = None
try:
    w = json.load(open(os.path.expanduser("~/.claude/settings.json"))).get("autoCompactWindow")
except Exception:
    pass
print(int(w) if w else 200000)
PY
}

context_json() {
  python3 - "$TRANSCRIPTS" "$(resolve_window)" "${CHECKPOINT_SESSION:-}" \
            "$T_YELLOW" "$T_ORANGE" "$T_RED" <<'PY'
import json, glob, os, sys

tdir, window, forced = sys.argv[1], int(sys.argv[2]), sys.argv[3]
t_yellow, t_orange, t_red = (int(a) for a in sys.argv[4:7])

if not os.path.isdir(tdir):
    print(json.dumps({"error": "no transcript dir", "dir": tdir})); raise SystemExit(0)

newest = sorted(glob.glob(tdir + "/*.jsonl"), key=os.path.getmtime, reverse=True)
path, fallback = (os.path.join(tdir, forced + ".jsonl") if forced else ""), False
if not path or not os.path.exists(path):
    # Never go silent on an unresolvable session id — a gauge read from the
    # newest transcript beats no gauge, but say so in the output.
    fallback = bool(forced)
    if not newest:
        print(json.dumps({"error": "no transcript found", "dir": tdir})); raise SystemExit(0)
    path = newest[0]
size = os.path.getsize(path)

def last_usage(nbytes):
    with open(path, "rb") as fh:
        if size > nbytes:
            fh.seek(size - nbytes)
            lines = fh.read().split(b"\n")[1:]   # first line is probably truncated
        else:
            lines = fh.read().split(b"\n")
    for ln in reversed(lines):
        if b'"usage"' not in ln:
            continue
        try:
            e = json.loads(ln)
        except Exception:
            continue
        # sidechain entries are subagent turns; their usage is a different window
        if e.get("isSidechain") or e.get("type") != "assistant":
            continue
        u = (e.get("message") or {}).get("usage")
        if u:
            return u, e.get("timestamp")
    return None, None

u = ts = None
for probe in (4_000_000, 32_000_000, size + 1):
    u, ts = last_usage(probe)
    if u or probe > size:
        break

if not u:
    print(json.dumps({"error": "no usage entries yet", "transcript": os.path.basename(path)}))
    raise SystemExit(0)

ctx = (u.get("input_tokens", 0)
       + u.get("cache_creation_input_tokens", 0)
       + u.get("cache_read_input_tokens", 0))

if   ctx >= t_red:    band = "RED"
elif ctx >= t_orange: band = "ORANGE"
elif ctx >= t_yellow: band = "YELLOW"
else:                 band = "GREEN"

verdict = {
    "GREEN":  "Keep working.",
    "YELLOW": "Keep working, but make sure the ledger is current.",
    "ORANGE": "Checkpoint now. Finish the task in flight, then end the session.",
    "RED":    "Checkpoint immediately. Do not start new work in this session.",
}[band]

print(json.dumps({
    "session": os.path.basename(path)[:-6], "session_fallback": fallback,
    "transcript_bytes": size,
    "context_tokens": ctx, "window": window,
    "pct": round(100.0 * ctx / window, 1),
    "band": band, "verdict": verdict,
    "thresholds": {"yellow": t_yellow, "orange": t_orange, "red": t_red},
    "as_of": ts,
}, indent=2))
PY
}

cmd_status() {
  local j; j="$(context_json)"
  if [ "${1:-}" = "--json" ]; then printf '%s\n' "$j"; return; fi
  printf '%s' "$j" | python3 -c '
import json, sys
d = json.load(sys.stdin)
if "error" in d:
    print("context: unavailable (%s)" % d["error"]); raise SystemExit(0)
t, bar_w = d["thresholds"], 40
scale = max(d["context_tokens"], t["red"])
mark = lambda n: min(bar_w, int(bar_w * n / scale))
row = ["."] * bar_w
for n in (t["yellow"], t["orange"], t["red"]):
    i = mark(n)
    if i < bar_w: row[i] = "|"
for i in range(mark(d["context_tokens"])):
    if row[i] == ".": row[i] = "#"
print("session   %s" % d["session"])
print("context   {:,} tokens  ({}% of the {:,} window)".format(d["context_tokens"], d["pct"], d["window"]))
print("          [%s] %s" % ("".join(row), d["band"]))
print("bands     yellow {:,}  orange {:,}  red {:,}".format(t["yellow"], t["orange"], t["red"]))
print("verdict   %s" % d["verdict"])
'
}

cmd_facts() {
  cd "$REPO_ROOT"
  echo "branch:   $(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo '(no git)')"
  echo "head:     $(git rev-parse --short HEAD 2>/dev/null || echo '-')"
  echo "dirty:    $(git status --porcelain 2>/dev/null | wc -l | tr -d ' ') file(s)"
  echo "--- modified ---"
  git status --short 2>/dev/null | head -40
  echo "--- diff stat (unstaged+staged vs HEAD) ---"
  git diff HEAD --stat 2>/dev/null | tail -25
  echo "--- recent commits ---"
  git log --oneline -5 2>/dev/null
}

cmd_list() {
  mkdir -p "$SESSIONS_DIR"
  shopt -s nullglob
  local files=("$SESSIONS_DIR"/*.md)
  if [ ${#files[@]} -eq 0 ]; then echo "no ledgers in $SESSIONS_DIR"; return; fi
  printf '%-34s %-13s %-18s %s\n' SLUG STATUS UPDATED OPEN
  for f in "${files[@]}"; do
    local slug status updated open
    slug="$(basename "$f" .md)"
    status="$(grep -m1 '^status:'  "$f" | sed 's/^status:[[:space:]]*//' || true)"
    updated="$(grep -m1 '^updated:' "$f" | sed 's/^updated:[[:space:]]*//' || true)"
    open="$(grep -cE '\|[[:space:]]*(OPEN|WIP|BLOCKED)[[:space:]]*\|' "$f" || true)"
    printf '%-34s %-13s %-18s %s\n' "$slug" "${status:--}" "${updated:--}" "$open"
  done
}

cmd_latest() {
  shopt -s nullglob
  local files=("$SESSIONS_DIR"/*.md)
  [ ${#files[@]} -eq 0 ] && { echo "no ledgers in $SESSIONS_DIR" >&2; exit 1; }
  ls -t "$SESSIONS_DIR"/*.md | head -1
}

# BSD sed has no \+ in BRE — -E is required or macOS silently leaves spaces in slugs.
slugify() { printf '%s' "$1" | tr '[:upper:]' '[:lower:]' | sed -E 's/[^a-z0-9]+/-/g; s/^-+//; s/-+$//'; }

cmd_path() { [ $# -ge 1 ] || { echo "path needs a slug" >&2; exit 2; }; echo "$SESSIONS_DIR/$(slugify "$1").md"; }

cmd_init() {
  [ $# -ge 1 ] || { echo "init needs a slug" >&2; exit 2; }
  mkdir -p "$SESSIONS_DIR"
  local slug dest today
  slug="$(slugify "$1")"; dest="$SESSIONS_DIR/$slug.md"; today="$(date +%Y-%m-%d)"
  if [ -f "$dest" ]; then echo "$dest"; echo "(exists — update it, do not overwrite section 1)" >&2; return; fi
  sed -e "s/{{SLUG}}/$slug/g" -e "s/{{DATE}}/$today/g" \
      -e "s/{{HEAD}}/$(git -C "$REPO_ROOT" rev-parse --short HEAD 2>/dev/null || echo '-')/g" \
      "$(dirname "${BASH_SOURCE[0]}")/TEMPLATE.md" > "$dest"
  echo "$dest"
}

case "${1:-}" in
  status) shift; cmd_status "$@" ;;
  facts)  cmd_facts ;;
  list)   cmd_list ;;
  latest) cmd_latest ;;
  path)   shift; cmd_path "$@" ;;
  init)   shift; cmd_init "$@" ;;
  -h|--help|help|"") usage ;;
  *) echo "unknown command: $1" >&2; usage; exit 2 ;;
esac
