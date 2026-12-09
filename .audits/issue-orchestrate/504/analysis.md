---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "504"
classification: "security"
secondary-classes: []
route: "direct"
status: draft
created: "2026-12-09"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #504 — reusable-trivy: trivy-action saves its database cache through a combined actions/cache step
- **URL**: https://github.com/nolte/gh-plumbing/issues/504
- **Labels**: cicd, security
- **Linked items**: found by the class sweep of #494 (#500, merged); class of #472, #476, #494. No comment, no closing PR.
- **Prior art checked**: no open PR (`gh pr list --state open` → 0); no requirement artefact; nothing landed on the two files since #480 / #500. Hand-off record from `issue-backlog-partition` run `2026-12-09-gh-plumbing` re-checked: holds.
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/504-trivy-cache-off`, branch `fix/504-trivy-action-cache-off` off `origin/develop` @ b70a4a6; detect=200; created via fallback `git worktree add -b`; ignore check: ignored=1
- **Lane**: `lane: true` — stops at `committed-locally`.
- **Requirements gate**: the issue's "Decide" section is the open requirement; the operator decided `cache: false` on 2026-11-21 and confirmed it on 2026-12-09 in session.

## Classification

- **Primary class**: security
- **Secondary class(es)**: none
- **Rationale**: a cache save after foreign content was processed, into the default-branch cache scope (class #472/#476/#494).
- **Asserted cause verified**: confirmed.
  - `.github/workflows/reusable-trivy.yaml:22` uses `aquasecurity/trivy-action@ed142fd0673e97e23eac54620cfb913e5ce36c25 # v0.36.0`; its `with:` (`:23-33`) has no `cache`.
  - Upstream `action.yaml` at that commit (`gh api "repos/aquasecurity/trivy-action/contents/action.yaml?ref=ed142fd…"`): `cache` `default: 'true'` (`:102-105`); combined `actions/cache@27d5ce7f… # v5.0.5` on `inputs.cache-dir`, key `cache-trivy-<date>` (`:142-146`).
  - `scripts/builtin_action_cache.py:45-47` names trivy-action as "a known open one"; `RULES` (`:75-79`) has no entry for it.
  - Unestablished, as the issue says: that anything can actually rewrite the cached database. Not needed for the decision.

## Scope

- **In scope**: set `cache: false` on the trivy step; a guard rule for `aquasecurity/trivy-action` with tests; the guard docstring no longer lists it as open; record the decision in the issue (at promotion, with the PR).
- **Out of scope**: rebuilding the cache as restore/save split (option not chosen); other third-party actions with caches of their own.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one PR strand, no roadmap item.

## Work packages

### P1 — Turn the trivy-action cache off and make the guard refuse its default

- **Problem statement**: as verified above.
- **Acceptance criteria**:
  1. `.github/workflows/reusable-trivy.yaml` passes `cache: false` to the trivy step, with a comment naming #504 and the cost (the database is downloaded on every run).
  2. `scripts/builtin_action_cache.py` `RULES` has an entry for `aquasecurity/trivy-action` requiring `cache` to be explicitly `false`; the "Not covered" docstring no longer names it as open.
  3. Tests in `scripts/tests/test_builtin_action_cache.py`: a trivy step without `cache`, with `cache: true`, and with `cache: 'true'` is a finding; `cache: false` passes. They fail before the rule exists.
  4. `python3 scripts/builtin_action_cache.py` over the repository's workflows exits 0 after the change and non-zero when run on the b70a4a6 `reusable-trivy.yaml` with the new rule (that is the proof the guard would have caught it).
  5. No other workflow in the repository uses `aquasecurity/trivy-action` without `cache: false` (`git grep -n 'aquasecurity/trivy-action'`).
  6. Any docs page that describes the trivy workflow's cache or run time is aligned (EN and DE); none known.
- **Touched files / artifacts**: `.github/workflows/reusable-trivy.yaml`, `scripts/builtin_action_cache.py`, `scripts/tests/test_builtin_action_cache.py`
- **Specialist**: `nolte-engineering:fullstack-developer` (security chain: fix by the implementer, then a security-briefed read-only diff review)
- **Depends on**: none

## Existing installations / upgrade / rollback

health gate: none (reusable workflow consumed by ref). Surfaces: `workflow_call` interface (no inputs, unchanged), job name (unchanged).

| Package | Upgraded state | Update health gate | What a rollback restores and what it can't | Proving check |
|---|---|---|---|---|
| P1 | Consumers' trivy job downloads the vulnerability database on every run; it stops saving a `cache-trivy-*` entry. Existing cache entries age out. | none (reusable workflow) | Reverting restores the cache; nothing else to restore. | `git diff origin/develop -- .github/workflows/reusable-trivy.yaml` shows only the added input |

## Dependency ordering

P1.

## Risks

- **Rate limits / flakiness of the database download** on every run (the reason #500 didn't change it). Accepted by the operator's decision; named in the PR's rollout notes.
- **Guard rule semantics**: the rule must use the existing `"false"` requirement kind, not a new mechanism.
- Security-sensitive path: security-briefed read-only diff review before `committed-locally`.

## Open questions

none.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

