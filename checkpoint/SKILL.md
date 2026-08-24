---
name: checkpoint
description: Save a long conversation as a compact, resumable session ledger — the task list with DONE/WIP/OPEN/BLOCKED statuses, decisions, files touched, verification state and the next action — so the session can be ended before autocompact and picked up cleanly in a fresh one. Use when the user says "checkpoint", "save this session", "save the chat", "context is getting full", "we're about to compact", "wrap this up before it gets too big", "how much context is left", or "resume where we left off" / "load the last session". Also use proactively when context passes ~65% of the window. NOT for writing feature plans (see .claude/plans/) or release notes.
---

# Session checkpointing

A long thread degrades twice over: autocompact throws away the reasoning behind decisions, and each summary-of-a-summary lets the work drift off the original ask. This skill ends the thread **on purpose**, before that happens, by writing one small durable ledger per work thread — and rehydrating a fresh session from it in ~1–2k tokens instead of 150k.

The ledger is **one living file per work thread**, not one file per session. Re-checkpointing the same thread updates that file. Ledgers live in `.claude/sessions/<slug>.md`.

Driver: `.claude/skills/checkpoint/driver.sh` (context gauge + git facts + file plumbing — it never writes prose; you do).

---

## Modes

| User says | Mode |
|---|---|
| "how much context", "are we close to compacting" | **status** |
| "checkpoint", "save the session", "wrap up" | **save** |
| "resume", "load the last session", "continue <slug>" | **resume** |
| "what sessions do we have" | `driver.sh list` |

---

## Mode: status

```bash
.claude/skills/checkpoint/driver.sh status
```

Reads the live session transcript and reports real context usage. Bands:

| Band | Context | Do |
|---|---|---|
| GREEN | < 90k | keep working |
| YELLOW | 90k–130k | keep working; make sure a ledger exists and is current |
| ORANGE | 130k–160k | **checkpoint now** — finish the task in flight, then stop |
| RED | > 160k | checkpoint immediately; start no new work |

Bands are **absolute token counts**, not percentages of the window. The pain threshold is a fixed amount of context, and `autoCompactWindow` is retunable — at a 300k window, "65%" is 195k, well past the point where a session stops being pleasant to work in. Override with `CHECKPOINT_YELLOW` / `CHECKPOINT_ORANGE` / `CHECKPOINT_RED`.

The percentage in `status` is display-only, computed against `autoCompactWindow` from `~/.claude/settings.json` (fallback 200k, override `CHECKPOINT_WINDOW`).

Checkpoint at ORANGE, not RED. A checkpoint written at 175k is itself produced by a degraded context — it will be vaguer and less accurate than one written at 140k.

`CHECKPOINT_SESSION=<id>` picks a specific transcript when several sessions are open on this repo. An id that resolves to no transcript falls back to the newest one and sets `session_fallback: true` — going silent would be the worse failure.

### The Stop hook

`stop-hook.sh` is wired into `.claude/settings.local.json` on the `Stop` event, so the gauge runs after every turn without being asked. It is silent below ORANGE, warns **once** on entry into ORANGE, and warns on **every** stop while RED. Dropping back to GREEN/YELLOW resets the once-per-session latch, so a post-compact climb warns again. State lives in `~/.claude/checkpoint-state/<session-id>.band` and is pruned after 14 days.

When that warning fires, act on it — finish the task in flight and run this skill in **save** mode. The warning exists because by the time context *feels* full, the checkpoint you write is already degraded.

---

## Mode: save

### 1. Resolve the ledger

```bash
.claude/skills/checkpoint/driver.sh list
```

Continuing existing work → reuse that slug. New thread → pick a short kebab slug naming the *objective*, not the session (`wear-tile-complications`, not `aug-21-work`), then:

```bash
.claude/skills/checkpoint/driver.sh init <slug>   # creates from TEMPLATE.md, prints path
```

### 2. Gather facts you cannot recall reliably

```bash
.claude/skills/checkpoint/driver.sh facts
.claude/skills/checkpoint/driver.sh status --json
```

Use these for sections 4, 5 and 9, and for the `head:` frontmatter. Do not reconstruct git state from memory — that is exactly what a long context gets wrong.

### 3. Write the ledger

Fill the template. The rules that matter:

- **Section 1 is frozen.** On the first checkpoint, paste the user's original request verbatim. On every later checkpoint, leave it byte-identical. Do not "tidy" it. This is the single anchor that survives N sessions, and rewriting it is precisely how a 5-session thread ends up building something the user never asked for.
- **Every `DONE` carries evidence** — `Repository.kt:88`, a test name, a green build command. A `DONE` with no evidence is a claim, and by session three nobody can tell claims from facts.
- **Every `DROPPED` carries a reason.** Deleting a row instead is how scope silently shrinks between sessions.
- **Sections 3 and 9 are append-only.** Never edit a prior decision row; add a new one that supersedes it, and say so.
- **`WIP` gets a resumption note** — which file, which function, what was half-done. "WIP" alone is worth nothing to the next session.
- **Section 8 is one action and one command**, so the next session can start working within a turn or two.
- Update frontmatter: `updated`, `head`, `checkpoints` (+1), and `status` (`in-progress` / `blocked` / `done`).
- Append one row to section 9 with the context number from `status --json`.

### 4. Promote durable gotchas

Anything in section 7 that will still be true next month belongs in
`~/.claude/projects/<project-key>/memory/` — the memory directory Claude Code reports for the current project — with a pointer line added to `MEMORY.md`. The ledger is per-thread and dies with the thread; memory is cross-project. Check for an existing memory file first and update it rather than duplicating.

### 5. Report and stop

Tell the user the ledger path, the counts (`N done / M open / K blocked`), the next action, and that they can `/clear` and run `/checkpoint resume <slug>`. Then **stop** — do not start the next task in a session you just declared full.

---

## The summarization contract

The ledger's value is that it is *small*. Target **under 400 lines / ~2k tokens**. If it grows past that, the thread is doing too much — split the objective.

**Include:** the frozen objective; task statuses with evidence; decisions with their *why*; file paths with one-line descriptions; last-known build/test results; open questions; non-obvious gotchas; the next action.

**Exclude:** file contents (name the path — the next session can read it); tool output dumps; full diffs (`diff --stat` only); narration of what you tried and abandoned unless a decision came out of it; anything already recorded in git history, CLAUDE.md, or an existing memory file.

The test: could a competent engineer who has never seen this thread pick it up from the ledger plus the repo alone? If yes it is complete. If it merely reads like a nice summary of the conversation, it is not a handoff.

---

## Mode: resume

Run in a **fresh** session — the whole point is a clean window.

```bash
.claude/skills/checkpoint/driver.sh latest        # or: path <slug>
```

Then:

1. **Read the ledger.** Nothing else yet.
2. **Check staleness.** Compare frontmatter `head:` against `git rev-parse --short HEAD`. If they differ, someone committed since — `git log --oneline <head>..HEAD` and reconcile section 2 before trusting any status.
3. **Read only what section 8 needs.** Do not re-explore the repo to "get oriented"; re-orienting is what refilled the last window. The ledger's file list is the reading list.
4. **Restate section 1 back to the user** in one line with the open-item count, and confirm the next action is still what they want. This is the drift check — it is cheap and it catches a stale objective before you spend a session on it.
5. Work. Update the ledger as statuses change, not only at the next checkpoint.

---

## Project rules that apply here

- **Never commit.** CLAUDE.md is absolute on this: the user handles all git. Write the ledger, mention it, stop.
- Check whether `.claude/sessions/` is gitignored in this repo before assuming ledgers are shared. In `connect-kmp` it is ignored deliberately (2026-08-24) — ledgers are working notes, not repo history. A project that wants them shared just removes the ignore.
- Do not read sibling repos to fill a ledger, and respect whatever filesystem boundaries the project's CLAUDE.md sets. If a fact lives in another repo, record it as an open question in section 6.
- A ledger is not a plan. Feature/refactor plans belong in `.claude/plans/` or `docs/plans/`; a ledger *points at* the plan and tracks execution against it.
