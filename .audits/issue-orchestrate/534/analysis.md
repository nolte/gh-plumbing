---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "534"
classification: "bug"
secondary-classes: []
route: "direct"
status: approved
created: "2026-12-11"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #534 — fix(release-cd-refresh-master): summary says NOT refreshed where the write may have landed
- **URL**: https://github.com/nolte/gh-plumbing/issues/534
- **Labels**: bug, cicd
- **Linked items**: group `2026-12-11-refresh-master-truthful-messages` (#534, #535)
- **Prior art checked**: `closedByPullRequestsReferences` empty; no open pull request; no `project/requirements/` entry for the refresh workflow
- **Working copy**: `~/repos/.worktrees/gh-plumbing/refresh-master-truthful-messages` (the group's integration branch, Mode A); fallback `git worktree add -b`; ignore check on this path: ignored=1
- **Group delegation**: `authorised_by: 2026-12-11-refresh-master-truthful-messages/plan-approval`, resolved against the group artifact on this branch, which carries the approval and lists #534. No pull request, no push, no issue comment.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: none
- **Rationale**: a message of the workflow states something untrue; covered by the group's plan approval.
- **Asserted cause verified**: confirmed by reading at `222df12`: `.github/workflows/reusable-release-cd-refresh-master.yml:564` runs the step for `refused` and `rejected`; `:680` prints the heading unconditionally; `:613-614`, `:626` say the write may have landed. A failing test is P1's first step.
- **Requirements gate**: operator decisions at the partition and plan gates (2026-12-11) stand in for elicitation; the issue's acceptance criteria were approved as the matrix row.

## Scope

- **In scope**: the summary heading and the opening of the message when `REJECTED` is set; tests for both headings.
- **Out of scope**: what the step does, its exit code, every other literal; the App-token texts (#535, next on this branch).

## Route

- **Decision**: direct
- **Rationale**: one outcome, one strand inside the group's bundle.

## Work packages

### P1

- **Acceptance criteria**: (1) with a rejected write the summary is headed `### Presentation branch refresh not confirmed` and the `::error::` line and the summary sentence both open with `Could not confirm the refresh of`; (2) with no write attempted the heading stays `### Presentation branch NOT refreshed` and both open with `Cannot refresh`; (3) a test asserts the `::error::` line and the summary sentence open alike in both paths; (4) existing tests pass with only the pinned texts updated; (5) the workflow-command masking guard stays green.
- **Touched files / artifacts**: `.github/workflows/reusable-release-cd-refresh-master.yml`, `scripts/tests/test_refresh_master_strategy.py`
- **Specialist**: `nolte-engineering:fullstack-developer` (workflow shell literals with pinned tests; resolved from the session's agent catalog)
- **Depends on**: none

## Existing installations / upgrade / rollback

P1: texts only; no input, secret, output, exit code or artifact path changes; health gate: none (reusable workflow consumed by ref); rollback restores the old texts; check: the diff of the workflow touches only string literals of the refuse step.

## Dependency ordering

P1.

## Risks

- A new variable inside the literals would pass caller text around `shown()`/`md_enc`. Mitigation: the opening is chosen by a fixed-literal `if` on `REJECTED`; the masking guard test runs.

## Open questions

none

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

