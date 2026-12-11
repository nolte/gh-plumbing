---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "536"
classification: "bug"
secondary-classes: []
route: "direct"
status: approved
created: "2026-12-11"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #536 — fix(branch-protection-audit): cap the pages of a list read
- **URL**: https://github.com/nolte/gh-plumbing/issues/536
- **Labels**: bug, cicd
- **Linked items**: #490, #529 (origin); group member with #537
- **Prior art checked**: `closedByPullRequestsReferences` empty; no open pull request; no `project/requirements/` or `project/features/` entry for the audit script
- **Working copy**: `~/repos/.worktrees/gh-plumbing/audit-read-robustness` (the group's integration branch, Mode A, on top of #537's commit `08df964`); ignore check on this path: ignored=1
- **Group delegation**: `authorised_by: 2026-12-11-audit-read-robustness/plan-approval`; resolved against the group artifact (commit `e0594e8`), which carries the approval and lists #536. No pull request, no push, no issue comment from this run.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: none
- **Rationale**: an unbounded loop in existing code; confirmed by the group's plan approval.
- **Asserted cause verified**: confirmed by reading at `08df964`: `api_list` and the repository listing in `main()` are `while True` with no page bound. Correction to the issue text: the `main()` loop ends only on an empty page, not on a short one. Reproduction by a test that fails on the unchanged script is P1's first step; the test must bound its own stub so it fails instead of hanging.
- **Requirements gate**: operator decision at the group's plan gate (2026-12-11): the issue's two acceptance criteria approved as the matrix row, cap fixed at 100 pages.

## Scope

- **In scope**: one constant `MAX_PAGES = 100`; both loops end the run with a fixed `::error::` when a page beyond the cap would be read; the partial list is never returned or used; tests for both loops; one clause in the docs en + de.
- **Out of scope**: `timeout-minutes` on the workflows; merging the two loops into one helper; the read faults recorded in #537's findings.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one strand inside the group's bundle.

## Work packages

### P1 — Cap both pagination loops

- **Problem statement**: an endpoint that keeps returning full pages keeps the audit running until the job timeout, and no report is written.
- **Acceptance criteria**: (1) `api_list` fed full pages without end raises `SystemExit` with a fixed `::error::` text after exactly `MAX_PAGES` page reads; (2) the same for the repository listing in `main()`; (3) a list that ends within the cap, including one whose last page is page `MAX_PAGES`, is returned complete as before; (4) the message carries no path, repository or owner text; (5) reaching the cap never returns the partial list; (6) the existing `paged` tests stay green; (7) docs en + de name the cap among what fails the run.
- **Touched files / artifacts**: `scripts/branch_protection_audit.py`, `scripts/tests/test_branch_protection_audit.py`, `docs/en/workflows/branch-protection-audit.md`, `docs/de/workflows/branch-protection-audit.md`
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: none (rebased by construction on #537's commit)

## Existing installations / upgrade / rollback

P1: not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path. A list longer than 10,000 items would now fail the run; the largest real one is the owner's repository list.

## Dependency ordering

P1.

## Risks

- An off-by-one at the cap either rejects a list of exactly `MAX_PAGES` pages or reads one page too many. Mitigation: acceptance criteria 1 and 3 pin both sides.

## Open questions

none

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

