---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "490"
classification: "bug"
secondary-classes: []
route: "direct"
status: draft
created: "2026-12-09"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #490 — Portfolio branch-protection audit is disabled: it can't read classic protection with the portfolio App
- **URL**: https://github.com/nolte/gh-plumbing/issues/490
- **Labels**: cicd
- **Linked items**: #387 (cited in the docs warning), #421 (the audit's unknown-is-not-permissive rule). No comment, no closing PR.
- **Prior art checked**: no open PR; no requirement artefact; nothing landed on the script or the workflows since #508 / #482 (unrelated). Hand-off record from `issue-backlog-partition` run `2026-12-09-gh-plumbing` re-checked: holds.
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/490-audit-unreadable`, branch `fix/490-audit-unreadable-not-failure` off `origin/develop` @ b70a4a6; detect=200; created via fallback `git worktree add -b`; ignore check: ignored=1
- **Lane**: `lane: true` — stops at `committed-locally`.
- **Requirements gate**: the issue's three checkboxes are the open requirement; the operator chose option (b) "stop treating `unreadable` as a failure" on 2026-11-21 and confirmed it on 2026-12-09 in session.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: none
- **Rationale**: the audit is red on every run because its failure rule contradicts how the App is provisioned.
- **Asserted cause verified**: confirmed by reading at b70a4a6; the 403 itself was not re-triggered and the 18 runs were not recounted.
  - `scripts/branch_protection_audit.py:498-506`: `unreadable` is in the set that makes the run exit 1; `:398-402` counts it into the summary's headline.
  - `unreadable` has three sources: the repository's contents can't be read (`:227-230`); classic protection refused and a declared context isn't covered by a ruleset (`:296-298`); both reads refused.
  - `docs/en/portfolio-app/setup.md:70` `Administration | No access`; `docs/en/workflows/branch-protection-audit.md:70` warning "The App token needs `administration: read`".
  - `gh workflow list --all` → `portfolio-branch-protection-audit.yml disabled_manually`.

## Scope

- **In scope**: option (b) in the script, its tests, the EN/DE workflow page, comments in the two audit workflows that state the old rule; the unpaginated ruleset read at `scripts/branch_protection_audit.py:249` (class-sweep remainder of #525, same file).
- **Out of scope**: granting the App `Administration: read`; retiring the audit; `gh workflow enable` (an operator action on the repository after the merge); the "portfolio App token … (administration: read)" wording in `reusable-release-cd-refresh-master.yml` remedies (see Open questions).

## Route

- **Decision**: direct
- **Rationale**: one outcome, one PR strand, no roadmap item.

## Work packages

### P1 — `unreadable` is reported, not failed

- **Problem statement**: as verified above.
- **Acceptance criteria**:
  1. A run whose worst status is `unreadable` exits 0. `drift` and `unprotected` still exit 1, also when `unreadable` repositories are present beside them.
  2. `unreadable` stays visible: the summary headline separates "do not enforce what they declare" from "could not be read", each with its own count, and the run prints a `::warning::` naming the unreadable count. Repository names in it go through the script's existing encoders.
  3. Fail-closed floor: when **no** surveyed repository's `.github/settings.yml` could be read (every result came from the `:227-230` path), the run exits 1 with an error saying the token reads nothing. A token that sees nothing must not produce a green audit. A 401 keeps failing as today.
  4. The per-repository statuses, their order and their detail lines are unchanged; `--exit-zero` keeps its meaning.
  5. Tests in `scripts/tests/test_branch_protection_audit.py` for 1–3, failing before the change.
- **Touched files / artifacts**: `scripts/branch_protection_audit.py`, `scripts/tests/test_branch_protection_audit.py`
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: none

### P2 — Read the ruleset rules across all pages

- **Problem statement**: `:249` reads `rules/branches/{branch}` through `api()` (`:100-119`), a single GET without pagination; rules beyond the first page are missed, so a `required_status_checks` rule there is under-reported as missing enforcement. Same class as #525 gap 2.
- **Acceptance criteria**: the rules read follows pagination (`per_page=100` and the `Link: rel="next"` header, or a page loop like `:476`); a test with a `required_status_checks` rule on the second page counts its contexts as enforced and fails before the change; a 403 on any page keeps the existing "may not read rulesets" note.
- **Touched files / artifacts**: `scripts/branch_protection_audit.py`, `scripts/tests/test_branch_protection_audit.py`
- **Specialist**: `nolte-engineering:fullstack-developer` (same dispatch)
- **Depends on**: P1 (same file)

### P3 — Docs and workflow comments say what the audit does

- **Problem statement**: the workflow page's warning demands a permission the App is provisioned without, and nothing says that `unreadable` no longer fails.
- **Acceptance criteria**: `docs/en/workflows/branch-protection-audit.md` and `docs/de/…`: the status table and the warning say that the portfolio App holds no `administration` permission on purpose (link `portfolio-app/setup.md`), that the classic half then stays unknown, that `unreadable` is reported with a warning and doesn't fail the run, and when the run still fails (drift, unprotected, nothing readable). Comments in `.github/workflows/portfolio-branch-protection-audit.yml` (`:44`) and `.github/workflows/reusable-branch-protection-audit.yaml` (`:71`) match. `docs/en/portfolio-app/setup.md` stays as provisioned. `vale --minAlertLevel=error` clean on added EN lines; no stale "needs `administration: read`" statement about this audit remains (`git grep -n 'administration: read' docs .github/workflows`, each hit judged).
- **Touched files / artifacts**: `docs/en/workflows/branch-protection-audit.md`, `docs/de/workflows/branch-protection-audit.md`, `.github/workflows/portfolio-branch-protection-audit.yml`, `.github/workflows/reusable-branch-protection-audit.yaml`
- **Specialist**: `nolte-engineering:fullstack-developer` (same dispatch; the text has to match the code it writes)
- **Depends on**: P1

## Existing installations / upgrade / rollback

health gate: none (reusable workflow + script consumed by ref). Surfaces: `reusable-branch-protection-audit.yaml` inputs and secrets (unchanged), the script's CLI flags (unchanged), exit status (changed, below).

| Package | Upgraded state | Update health gate | What a rollback restores and what it can't | Proving check |
|---|---|---|---|---|
| P1 | A consumer of the reusable audit whose token can't read classic protection gets a green run with a warning where it got a red one. Drift and unprotected stay red. | none (reusable workflow) | Reverting restores the red run. | tests of P1 |
| P2, P3 | not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path | | | |

## Dependency ordering

P1 → P2 ; P1 → P3.

## Risks

- **A green audit that knows half**: the point of option (b), and the reason for criteria 2 and 3. The summary must not read as "all enforced".
- **Security-sensitive path**: the audit's verdicts are a control; security-briefed read-only diff review before `committed-locally`, including the summary/annotation encoding of repository names.
- **Re-enabling** the scheduled workflow is not part of the PR; the PR notes name `gh workflow enable portfolio-branch-protection-audit.yml` as the operator's step after the merge.

## Open questions

- `reusable-release-cd-refresh-master.yml` tells consumers to pass the App token "which can read the branch protection (administration: read)". As provisioned the portfolio App can't. That file is carried by the unmerged #525 branch, so changing it here would collide; proposal: a follow-up after #525 merged, not in this lane.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| unpaginated ruleset read at `scripts/branch_protection_audit.py:249` | class sweep of #525 | fixed directly (P2) | `:100-119` single GET; by test in P2 | — |

## Dispatch log

