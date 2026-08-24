---
name: review-plan
description: Use when you want a council (panel) of specialist agents to review a PLAN DOCUMENT — a feature plan, refactor plan, RFC or design doc — before implementation starts. Triggers include "review this plan", "convene the council", "council review of the plan", "run a panel review on docs/plans/…", "get a go/no-go on this plan", "critique this feature/refactor plan", "red-team this design". Resolves review lenses against whatever agents the current repo actually has, runs them in parallel, and consolidates their findings into a prioritized go/no-go review. NOT for reviewing already-written code or a git diff — for that use /code-review.
---

# Convening a Plan-Review Council

Use this skill to get a plan critiqued by a panel of specialists **before** it is built. It
runs several agents over the *same* plan, each through a different lens, then merges their
findings into one prioritized review with an explicit go/no-go verdict.

This skill is **project-agnostic**. It carries no assumptions about language, stack, or
which agents exist. Everything project-specific — the conventions to check, the agents to
convene, where plans and output live — is discovered from the repo in §1–§2, at review time.

> **Scope:** the council is **read-only on code**. Lenses read the plan and the code it
> references, but modify **no** source — they write only markdown under the review output
> directory. Read-only git (`status`, `diff`, `log`) is fine; never commit. This reviews
> **plans** (intent, before implementation); to review written code or a diff, use
> `/code-review`.

Shared vocabulary: findings use the ladder `BLOCKING` / `WARNING` / `NITPICK` (§4). The
verdict is `Go` / `Go-with-conditions` / `No-Go` (§5) — a plan gets a decision to proceed,
not a diff review's approve/request-changes.

---

## 1. Resolve the plan, the output directory, and the plan type

**Find the plan.** Accept, in priority order:

1. An explicit path argument — a `.md` file or a plan folder.
2. "The current / most-recent plan" — one produced earlier in this conversation.
3. The most recently edited file under whichever of these exist:
   `docs/plans/` · `docs/rfcs/` · `docs/design/` · `plans/` · `.claude/plans/` ·
   `~/.claude/plans/` (the harness plan-mode directory)
4. Pasted path or pasted plan text.

If the target is ambiguous or missing, **ask** before spending agents.

**Derive the slug and output directory.** `{slug}` = the plan's filename stem or folder
name. Output goes to `docs/plan-review/{slug}/` when the repo has a `docs/` directory,
otherwise `.claude/plan-review/{slug}/`. If the repo has an obvious existing convention for
review docs, follow it instead — match the repo, don't impose a layout.

**Detect the plan type** — it selects the panel:
- **Feature plan** — new capability; user stories, acceptance criteria, new surfaces/entities.
- **Refactor/migration plan** — changes existing code; blast radius, regressions, behavior
  preservation, rollout and rollback.

**Read the plan end-to-end and scope it.** Before convening anyone, note what it actually
touches — this sizes the panel and gives each lens a concrete target list:
modules/packages · data & persistence · public API or wire contracts · user-facing surface ·
dependency-injection or composition root · build/CI/release · security & auth boundaries ·
anything the plan says is out of scope.

---

## 2. Build the project brief (this is what replaces hardcoded rules)

Spend one pass gathering the facts every lens will need, and **pass this brief verbatim to
every agent** so no lens has to re-derive it — and so they all review against the same
understanding of the project.

Read, whichever exist:

- **`CLAUDE.md`** (root and nested), `AGENTS.md`, `.cursorrules`, `CONTRIBUTING.md` —
  the repo's *stated* rules. Every hard rule here becomes a checklist item.
- **The dependency manifest** — `gradle/libs.versions.toml`, `package.json`, `pyproject.toml`,
  `Cargo.toml`, `go.mod`, `*.csproj` + any lockfile. This is ground truth for what the
  project actually uses and at what version.
- **Repo shape** — top-level layout, module/package boundaries, test directories.
- **Existing ADRs / design docs** the plan builds on.

From that, write a short brief containing:

```
Stack:          <languages, frameworks, versions that matter to this plan>
Layout:         <modules/packages the plan touches, and their boundaries>
Hard rules:     <each non-negotiable from CLAUDE.md/AGENTS.md, as a checkable statement>
Test posture:   <test framework, where tests live, and whether the repo MANDATES
                 tests-before-code (TDD) or merely requires coverage>
Review target:  <plan path> · <slug> · <output dir> · <feature|refactor>
```

**Trust source over prose.** Where a rules doc and the actual code/manifest disagree, the
code and manifest win, and *the doc being stale is itself a finding* — reported against the
doc, not against the plan. This matters: role docs and CLAUDE.md commonly lag a migration
that has already landed, and a lens that trusts stale prose will reject a correct plan.

---

## 3. Resolve lenses to agents, then pick the panel

**First inventory what this repo actually has.** Agent availability is the single biggest
thing that varies between projects, and getting it wrong is silent — a bad `subagent_type`
either errors or gives you a generic reviewer wearing a specialist's name.

Three tiers, in order:

1. **Registered subagents** — the agent types available to the `Agent` tool in this session
   (built-ins plus any `.claude/agents/*.md` and `~/.claude/agents/*.md` that carry YAML
   frontmatter with a `name:`). These can be used directly as `subagent_type`.
2. **Prose role docs** — files in `.claude/agents/` with **no frontmatter**. These are *not*
   registered subagents; they are written charters the repo uses as guidance. Do **not** pass
   them as `subagent_type` — spawn `general-purpose` and tell it to **read that doc first
   and review strictly through that role**. This is the common case in repos that use
   agent files as documentation.
3. **Nothing matching** — spawn `general-purpose` with the written charter from the table
   below.

Match agents to lenses by reading their descriptions, not their names. Then state the
resolved panel to the user in one line before spawning (e.g.
`ARCH → general-purpose + .claude/agents/kmp-developer.md`), so a wrong mapping is visible
early rather than after six agents have run.

### The lenses

**Required for every review: ARCH, QUAL, TEST, FEAS, CONTRA.** The rest are conditional on
plan type and what the plan touches.

| Lens | Charter | Resolve to an agent about… | Feature | Refactor |
|---|---|---|:---:|:---:|
| `ARCH` | Architecture, module boundaries, layering, dependency direction, the shape of the abstraction, tradeoffs | architecture, orchestration, system design, the platform's core layer | ✔ | ✔ (core) |
| `QUAL` | Conventions, idiom, lint/static-analysis risk, adherence to the repo's hard rules | code quality, review, standards, linting | ✔ | ✔ |
| `TEST` | Testability, coverage gaps, what tests the plan must include, test sequencing, fakes vs mocks | testing, QA, test standards | ✔ | ✔ |
| `FEAS` | Feasibility from the implementer's seat — missing steps, hidden dependencies, "is this buildable as written" | **the agent that owns the surface the plan touches** | ✔ | ✔ |
| `DATA` | Data model, persistence, schema/migrations, serialization, query cost | data layer, database, storage, models | cond. | cond. |
| `INFRA` | Composition root / DI wiring, build, CI, config, deploy, rollout | infrastructure, build, devops, platform | cond. | cond. |
| `UI` | User-facing surface, design-system fit, accessibility, states (loading/empty/error) | UI, design, frontend, components | cond. | cond. |
| `SEC` | Security & privacy — authn/authz, secrets, PII, input trust boundaries | security, auth | cond. | cond. |
| `DOC` | Requirements completeness — user stories, acceptance criteria, edge cases, is "done" testable | docs, requirements (usually **none** → `general-purpose` + brief) | ✔ | — |
| `CONTRA` | **Red team** — the strongest case *against* the plan (see below) | **always `general-purpose`** | ✔ | ✔ |

**Choosing FEAS:** pick the agent that owns the surface the plan actually touches — in most
repos the domain agents *are* the implementers. If the plan is purely data, infra, or UI,
that lens doubles as FEAS; don't convene the same agent twice.

**Convene `DATA`/`INFRA`/`UI`/`SEC` only when the plan touches that surface.** Skip `DOC`
for refactor plans. A copy tweak in one component does not need a data lens.

**CONTRA is required and is different in kind.** Every other lens assumes the plan should
happen and critiques its execution; CONTRA attacks the **premise** — should this be built at
all, is there a materially better approach, which single assumption sinks it if wrong. Use
`general-purpose`, never the architecture owner: no one should design and red-team the same
plan. Give it a senior brief and ask for the strongest *good-faith* case against proceeding.

**Make CONTRA end on a falsifiable test, not a vibe.** Its *Killer assumption* must name the
single **cheapest experiment — ideally zero-code** (a one-hour spike, an existing metric, a
throwaway prototype) that would confirm or kill the plan's core justification *before* anyone
writes code. When a plan's rationale rests on an **unmeasured quantity** — user demand, blast
radius, a performance or hardware assumption — naming that measurement as a mandatory
pre-build step is the entire point of the seat.

> **Escalation:** for a very large plan, a single fan-out may not hold. Only then consider
> the `Workflow` tool for deterministic fan-out + consolidation — and that needs the user's
> explicit opt-in. **Default is plain parallel `Agent` fan-out.**

---

## 4. Convene the council (parallel fan-out)

Spawn all chosen lenses **in one message, as multiple `Agent` calls**, so they run
concurrently. Give every agent the same contract:

1. **Here is the project brief** (§2) — paste it. Then: read the plan at `{path}`.
2. **Verify the plan's load-bearing claims against the actual source** — do the cited files,
   symbols and signatures exist? Do cited dependency versions match the manifest? Are
   library API shapes verified against current docs (Context7) rather than assumed? Stale or
   wrong references are themselves findings, and this grounding is what makes the review
   credible rather than a vibe check.
3. **Review only through your lens.** Do not fix code. Do not duplicate other lenses'
   concerns. Do a **single inline review yourself — do not spawn sub-agents.**
4. **Write findings** to `{output}/review_<lens>.md` (one file per lens).
5. **Return only a short summary** — counts by severity plus the top 2–3 items. Detail lives
   in the file; keep the orchestrator's context small.

**Per-lens file format:**

```markdown
# {Lens} Review — {plan name}
Date: {date} · Plan: {path} · Type: {feature|refactor}

## Findings
### ARCH-1 BLOCKING — {one-line title}
- **Where:** {plan section / file:line the finding concerns}
- **Problem:** {what is wrong or risky about the plan}
- **Recommendation:** {concrete change to the plan}

### ARCH-2 WARNING — {title}
...

## Rollup
BLOCKING: n · WARNING: n · NITPICK: n
```

**Severity ladder:** `BLOCKING` = must resolve before implementation starts ·
`WARNING` = should resolve, not blocking · `NITPICK` = opportunistic.

**CONTRA writes a different shape** — three named sections before its findings:

```markdown
# Contrarian Review — {plan name}

## Strongest case against
The best good-faith argument that this plan should not be built as written.

## Best alternative
A materially different approach worth considering instead, and why.

## Killer assumption
The one assumption that sinks the plan if wrong — and the cheapest experiment that
would test it *now*, before building.

## Findings
### CONTRA-1 BLOCKING — {title}   (BLOCKING if the killer assumption is untested)
```

### What every lens checks, in any project

Beyond its own charter, each lens applies these — they hold regardless of stack:

- **Hard rules from the brief** — every non-negotiable in `CLAUDE.md`/`AGENTS.md` the plan
  would violate is at minimum a `WARNING`, and `BLOCKING` if the doc states it absolutely.
- **Dependency direction** — the plan must not invert the repo's layering (e.g. domain
  depending on UI or on a framework the layer is supposed to be free of).
- **Grounding** — cited files, symbols, versions and API shapes must actually exist as
  described. Unverified library API usage is a finding.
- **Reversibility** — any destructive or one-way step (schema/data migration, wire-format or
  public-API change, deleting persisted state) must name its verification and rollback.
- **Secrets & data handling** — no credentials in source or config; sensitive data hashed or
  encrypted rather than stored raw; the plan says which store holds what.
- **Smallest viable change** — no abstraction with a single caller, no interface with one
  implementation, no speculative config knob, no compatibility shim without a *named*
  consumer. Plan review is the cheapest moment to push back.
- **Lint/analysis baselines** — the plan should fix issues, not add suppressions or baseline
  entries, unless it says specifically why.
- **No commits** — a plan step that commits or pushes is out of scope for a read-only council.

---

## 5. Consolidate → `{output}/summary.md`

When the lenses return, merge their files. For 2–4 lenses do it inline; for a large panel,
delegate to one more agent that reads every `review_*.md` and writes `summary.md`.

```markdown
# Plan Review — {plan name}
Date: {date} · Plan: {path} · Type: {feature|refactor} · Panel: {lenses convened}

## Consensus blockers
Issues ≥2 lenses independently raised — highest confidence, resolve first.

## Prioritized findings
Merged & deduped, ordered BLOCKING → WARNING → NITPICK. Each keeps its `PREFIX-n`
id and points back to its per-lens file.

## Open questions & disagreements
Where lenses conflicted, or a decision needs the author's call.

## Go / No-Go verdict
```

### Verdict rubric

Apply these gates **mechanically** to the merged findings. This is a firm gate, not advice:
No-Go means "do not begin implementation until the must-resolve list is cleared."

**Hard No-Go gates — if ANY fails, the verdict is `No-Go`:**

1. **Blocking / hard rules** — any unresolved `BLOCKING`, **or** the plan violates a
   non-negotiable from the project brief (§2). *(ARCH + QUAL.)*
2. **Test strategy** — the plan adds or changes behavior but names **no** test plan (what is
   tested, at what level, where the tests live). If the brief says the repo mandates
   tests-before-code, a plan that sequences implementation first also fails this gate. *(TEST.)*
3. **Contrarian** — the premise was never challenged, **or** CONTRA's strongest counter-argument
   has no documented response, **or** the killer assumption names a cheap pre-build test the
   plan has not run. An unanswered *or untested* red-team challenge → No-Go. *(CONTRA.)*
4. **Irreversibility** — a destructive or one-way change with no verification and no rollback:
   data/schema migration, wire-format or public-API break, deleting persisted state. *(DATA + ARCH.)*
5. **Over-engineering** — an abstraction with a single caller, an interface with one
   implementation, speculative config, or a shim with no named consumer. *(ARCH + QUAL.)*

**If no hard gate fails, grade what remains:**

- **Go** — no unresolved `BLOCKING` or `WARNING`; only `NITPICK`s.
- **Go-with-conditions** — no gate fails, no open `BLOCKING`, but `WARNING`s remain. Each
  needs a named owner and a "fix in this phase" note; list them as the conditions.
- **No-Go** — any hard gate fails.

**Must-resolve-before-proceeding list** = every failed gate + every unresolved `BLOCKING` +
every `WARNING` without an owner. The author clears it and re-runs `/review-plan` to confirm.

---

## 6. Report inline

After `summary.md` is written, print ~20–40 lines: verdict first, then the resolved panel and
per-lens counts, consensus blockers, and the must-resolve list. End with the path.

```
Plan review complete → docs/plan-review/{slug}/summary.md
Verdict: NO-GO   (do not begin implementation until the list below is cleared)

Panel (6): ARCH 6 · QUAL 9 · TEST 4 · FEAS 3 · UI 2 · CONTRA 3
Consolidated: 21 unique findings (4 BLOCKING, 6 WARNING) after dedup.
Gates:  Hard rules ✗   Test strategy ✓   Contrarian ✗   Irreversibility ✓   Over-eng ✓

Must resolve before proceeding:
1. [gate: contrarian] CONTRA-1 — no answer to the "sync latency is acceptable offline" assumption
2. [ARCH-1 BLOCKING] …
3. [QUAL-2 WARNING] … (needs owner)
```

---

## Guardrails

- **Read-only council** — lenses write only `{output}/*.md`; never edit source, never commit.
- **Resolve agents before spawning** — a `subagent_type` that doesn't exist in this repo is a
  silent failure. Prose role docs are briefs for `general-purpose`, not agent types (§3).
- **Trust source over prose** — stale rules docs are a finding against the doc (§2).
- **One finding format** across all lenses (§4).
- **Small main context** — lenses return summaries; detail stays in files.
- **Don't over-convene** — match the panel to what the plan actually touches.
- **This is plan review, not code review** — for a diff or committed code, hand off to
  `/code-review`.
