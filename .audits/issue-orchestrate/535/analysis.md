---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "535"
classification: "bug"
secondary-classes: []
route: "direct"
status: approved
created: "2026-12-11"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #535 — fix(release-cd-refresh-master): remedy texts and ADR-001 claim an App permission the App does not have
- **URL**: https://github.com/nolte/gh-plumbing/issues/535
- **Labels**: bug, cicd, documentation
- **Linked items**: group `2026-12-11-refresh-master-truthful-messages` (#534, #535)
- **Prior art checked**: `closedByPullRequestsReferences` empty; no open pull request; no `project/requirements/` entry for the refresh workflow
- **Working copy**: `~/repos/.worktrees/gh-plumbing/refresh-master-truthful-messages` (the group's integration branch, Mode A); fallback `git worktree add -b`; ignore check on this path: ignored=1
- **Group delegation**: `authorised_by: 2026-12-11-refresh-master-truthful-messages/plan-approval`, resolved against the group artifact on this branch, which carries the approval and lists #535. No pull request, no push, no issue comment.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: none
- **Rationale**: a message of the workflow states something untrue; covered by the group's plan approval.
- **Asserted cause verified**: confirmed by reading at `222df12`: `grep -n 'portfolio App token'` → workflow `:511`, `:598`, `:602`, `:647`, `:653`; ADR-001 en `:179`; against `docs/en/portfolio-app/setup.md:70` (`Administration: No access`). No live run; the claim contradicts the repository's own setup record.
- **Requirements gate**: operator decisions at the partition and plan gates (2026-12-11) stand in for elicitation; the issue's acceptance criteria were approved as the matrix row.

## Scope

- **In scope**: the five remedy texts, ADR-001 en + de, the tests that pin them, and a guard test against the old claim. Remedy named instead (operator, 2026-12-11): move the target's protection into a ruleset, which the workflow reads with `contents: read`, or bring the target back onto the release history.
- **Out of scope**: granting the App `administration: read`; recommending an administration-scoped token; `setup.md`, which already states the truth.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one strand inside the group's bundle.

## Work packages

### P1

- **Acceptance criteria**: (1) no text in the workflow or ADR-001 says the App token can read branch protection: `git grep -n -i 'can read the branch protection'` and the German equivalent return nothing across `.github/`, `docs/`, `README.md`; (2) each of the five texts says that neither `GITHUB_TOKEN` nor the portfolio App token can read classic branch protection and names the ruleset remedy, keeping the fast-forward remedy and the `contents: read` hint for the rulesets endpoint where they were; (3) ADR-001 en and de state the same and agree with `setup.md:70`; (4) pinned tests updated, plus a guard test that fails when the workflow or either ADR-001 file contains the old claim; (5) the remedy is true for the strategy step: a branch with no classic protection reports `protected: false` or is read through rulesets — verified against `:150-260` and recorded; (6) masking guard green; `vale --minAlertLevel=error` clean on added English lines.
- **Touched files / artifacts**: `.github/workflows/reusable-release-cd-refresh-master.yml`, `docs/en/decisions/adr-001-presentation-branch-reset.md`, `docs/de/decisions/adr-001-presentation-branch-reset.md`, `scripts/tests/test_refresh_master_strategy.py`
- **Specialist**: `nolte-engineering:fullstack-developer` (workflow shell literals with pinned tests; resolved from the session's agent catalog)
- **Depends on**: none

## Existing installations / upgrade / rollback

P1: texts only; a consumer that passes `app-id` keeps working; health gate: none (reusable workflow consumed by ref); rollback restores the untrue advice; check: as for #534.

## Dependency ordering

P1.

## Risks

- The ruleset remedy could itself be untrue for the strategy step. Mitigation: acceptance criterion 5.

## Open questions

none

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

