---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "525"
classification: "bug"
secondary-classes: []
route: "direct"
status: draft
created: "2026-12-09"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #525 — refresh-master: remaining strategy gaps found in the #524 review
- **URL**: https://github.com/nolte/gh-plumbing/issues/525
- **Labels**: cicd
- **Linked items**: #524 (origin, closed by #526, merged b70a4a6); #526 lists these four gaps as known. No comment, no closing PR reference (`gh issue view 525 --json comments,closedByPullRequestsReferences` → 0, `[]`).
- **Prior art checked**: no open PR (`gh pr list --state open` → `[]`); no `project/requirements/` entry; no roadmap item. Hand-off record from `issue-backlog-partition` run `2026-12-09-gh-plumbing` re-checked against the live issue and the code: holds, with one sharpening (below, CI wiring confirmed).
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/525-refresh-master-gaps`, branch `fix/525-refresh-master-strategy-gaps` off `origin/develop` @ b70a4a6; detect=200; created via fallback `git worktree add -b`; ignore check `git check-ignore -q` on this path: ignored=1
- **Lane**: `lane: true` — the run stops at `committed-locally` (no push, no PR).
- **Requirements gate**: operator override, 2026-12-09, in session: the issue text plus the three decisions under "Scope" are the requirement; no `requirements-elicit` run.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: none
- **Rationale**: four misbehaviours in the strategy and write logic of a shipped reusable workflow.
- **Asserted cause verified**: confirmed by reading `.github/workflows/reusable-release-cd-refresh-master.yml` at b70a4a6 (not run against a live ruleset):
  - G1 — `:193` `blocks_direct = any(.type == "pull_request")`, `:232-235` → `mode=blocked`, and `:304` skips the refresh step on `blocked`; nothing reads bypass information. The refusal's default remedy `:487` recommends "Grant the release App a bypass actor", which can't lift the refusal.
  - G2 — `:181` `gh api "repos/…/rules/branches/${TARGET}"` without `--paginate`.
  - G3 — `:358-371`: `ancestry=1` only says the target is not an ancestor of the release commit; `:413-419` then resets whenever `MODE=reset`, also when the release commit is an ancestor of the target. In `merge` mode the same case calls `/merges` (`:396`), which has nothing to merge, and the summary still reports `merge (merged)` (`:411-412`). The second half is this run's reading, not in the issue.
  - G4 — classic protection is read only for `allow_force_pushes` (`:199`) and `required_linear_history` (`:202`); `required_pull_request_reviews` appears nowhere (`grep -c` → 0). The fast-forward push `:389` then fails raw.

## Scope

Operator decisions, 2026-12-09, in session:

1. **G1 + G4: attempt, then diagnose.** A `pull_request` rule or classic required reviews no longer skip the write. The step attempts it; when GitHub rejects it, the refusal step reports the cause instead of a raw git error.
2. **G3: write nothing, stay green, say so.** A target that already contains the release commit isn't moved in any mode.
3. **G2: close** with a paginated read.

- **In scope**: the three behaviour changes above in `reusable-release-cd-refresh-master.yml`, their tests, the docs that describe the strategy (ADR-001 and `workflows/release.md`, EN and DE), and wiring the two suites #526 added into CI.
- **Out of scope**: reading bypass actors ahead of the write (option not chosen); the "portfolio App token … (administration: read)" wording at `:405`, `:479`, `:483`, which #490 owns; any parser change in `scripts/workflow_command_masking.py` (#523 follows this lane — ALLOWED-table entries only, if the guard demands them).

## Route

- **Decision**: direct
- **Rationale**: one coherent outcome (the refresh strategy handles the four cases), a single PR strand, no roadmap item.

## Work packages

### P1 — Attempt the write under a pull-request requirement, never move the target backwards, paginate the rules read

- **Problem statement**: G1–G4 as verified above.
- **Acceptance criteria** (each as a test in `scripts/tests/test_refresh_master_strategy.py` that fails on b70a4a6, driving the steps' real `run:` bodies as the existing tests do):
  1. Ruleset `pull_request` rule, target an ancestor, push accepted (the bypass case) → the target is fast-forwarded, the job is green.
  2. Ruleset `pull_request` rule, push rejected → nothing is written, the job fails through the refusal step, and its message names the `pull_request` rule and a remedy that is true (bypass actor, relax the rule, or stop refreshing). No raw git failure ends the run.
  3. Classic `required_pull_request_reviews` readable, push rejected → same, naming the classic review requirement.
  4. A rejected fast-forward with no pull-request requirement known (classic protection unreadable) → the job fails with a diagnosis that carries git's masked rejection text and says the unreadable protection may be the cause.
  5. Diverged target under a pull-request requirement → the fallback (merge or reset) is chosen from the other rules exactly as today and attempted; a rejection is reported as in 2.
  6. Release commit is an ancestor of the target, for `MODE` merge, reset and refuse alike → no push, no `/merges` call, the target ref is unchanged, the job is green, log and step summary say the target already contains the release.
  7. Rules on a second page are seen: a stub answering two pages with `required_linear_history` on the second yields a strategy that treats merges as forbidden; a page that isn't an array still counts as unreadable.
  8. The existing suite stays green except the one test whose expectation the decision reverses (`test_a_pull_request_rule_blocks_even_the_fast_forward`), which is rewritten to 2. `test_workflow_command_masking.py` and `test_workflow_command_injection.py` stay green: every caller- or API-derived value newly printed goes through `shown()` / `md_code()`.
- **Touched files / artifacts**: `.github/workflows/reusable-release-cd-refresh-master.yml`, `scripts/tests/test_refresh_master_strategy.py`; `scripts/workflow_command_masking.py` (ALLOWED table only, if required).
- **Specialist**: `nolte-engineering:fullstack-developer` — no specialist names GitHub Actions workflow shell; the implementer for runnable code plus tests is the closest responsibility.
- **Depends on**: none

### P2 — Run the refresh-master suites in CI

- **Problem statement**: `scripts/tests/test_refresh_master_strategy.py` and `scripts/tests/test_gh_api_error_capture.py` are run by no job: `build-static-tests.yaml` names its files explicitly (`:112`, `:122`, `:167`) and neither appears (`grep -c "test_refresh_master_strategy\|test_gh_api_error_capture" .github/workflows/build-static-tests.yaml` → 0). Both pass locally on b70a4a6 (85 passed). #526's body says the guard "runs in the Python test lane"; it doesn't.
- **Acceptance criteria**: both files are in a `pytest-args` list of a job in `build-static-tests.yaml`; the job's comment names them; the same command line run locally from `scripts/` passes.
- **Touched files / artifacts**: `.github/workflows/build-static-tests.yaml`
- **Specialist**: `nolte-engineering:fullstack-developer` (same dispatch as P1)
- **Depends on**: P1

### P3 — Bring ADR-001 and the release page in line

- **Problem statement**: ADR-001 and `workflows/release.md` state that a `pull_request` rule blocks every direct write and that a diverged target is reset or merged; after P1 both are wrong, and the issue's closing condition is "closed or recorded in ADR-001".
- **Acceptance criteria**: `docs/en/decisions/adr-001-presentation-branch-reset.md` carries a dated #525 revision note and a Decision/Consequences text matching P1 (attempt under a pull-request requirement, no backwards move, paginated read); `docs/en/workflows/release.md:8` and `:161` match; `docs/de/` counterparts say the same; the workflow's own header comment (`:103-108`, `:143-162`) matches; `grep -rn "blocks every direct write\|blocks it, as it blocks" docs .github/workflows` leaves no stale statement; `vale --minAlertLevel=error` on the added EN lines is clean; `mkdocs build --strict` passes.
- **Touched files / artifacts**: `docs/en/decisions/adr-001-presentation-branch-reset.md`, `docs/de/decisions/adr-001-presentation-branch-reset.md`, `docs/en/workflows/release.md`, `docs/de/workflows/release.md`
- **Specialist**: `nolte-shared:prose-vale-curator` for the Vale pass; the revision text itself by `nolte-engineering:fullstack-developer` in the P1 dispatch (it has to match the code it writes; `audience-doc-author` needs an audience artefact this repository doesn't carry for ADRs).
- **Depends on**: P1

## Existing installations / upgrade / rollback

health gate: none (reusable workflow consumed by ref). Surfaces the consumer reads: the `workflow_call` inputs and secrets (unchanged), the job name (unchanged), the step outputs (internal).

| Package | Upgraded state | Update health gate | What a rollback restores and what it can't | Proving check |
|---|---|---|---|---|
| P1 | A consumer whose target carries a `pull_request` rule without a bypass now sees one rejected push attempt before the same red refusal; with a bypass the branch moves. A re-run of an older tag no longer rewinds the target. | none (reusable workflow) + inputs/secrets | Reverting the ref restores the old strategy; a branch already moved forward stays moved, which is the intended state. | `git diff origin/develop -- .github/workflows/reusable-release-cd-refresh-master.yml` shows no change under `on:`; the suite of P1 |
| P2, P3 | not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path | | | |

## Dependency ordering

P1 → P2 ; P1 → P3.

## Risks

- **Security-sensitive path**: the job holds `contents: write` and an App token. The diff gets a security-briefed read-only review before `committed-locally` (output masking of git's rejection text is the injection surface: it is remote-controlled text printed into the log and the summary).
- **Attempting under a pull-request rule writes where the old code refused**: only where GitHub itself permits the push, which is the bypass the operator configured. Mitigation: criteria 1–2 pin both sides.
- **Reset under a pull-request rule with a bypass**: the reset path becomes reachable there. It still needs both protections read and force pushes permitted, as today.
- **Detecting "rejected" from git's stderr**: a network failure looks like a rejection. Mitigation: the diagnosis quotes git's text and names the requirement as the likely cause, not the certain one, unless a pull-request requirement was read.
- **#523 follows on `scripts/workflow_command_masking.py`**: keep any ALLOWED edit to the lines the guard demands.

## Open questions

none — the three decisions above settle the issue's per-gap choice.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| #526's suites aren't run in CI | partition survey, re-checked in acquire | fixed directly (P2) | `grep -c` → 0; job list of run 48390466978 | — |
| `merge` mode reports `merged` when the target is ahead | acquire, code reading `:396`, `:411` | fixed directly (P1, criterion 6) | by test in P1 | — |
| Remedy text assumes the App can read protection (administration: read) | partition survey | out of scope — #490 owns it | `docs/en/portfolio-app/setup.md:70` | #490 |

## Dispatch log

