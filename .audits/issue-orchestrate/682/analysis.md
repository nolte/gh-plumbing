---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "682"
classification: "feature-request"
secondary-classes: [security]
route: "direct"
status: approved
created: "2026-12-30"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #682 — reusable-trivy: let consumers fail the job on critical findings
- **URL**: https://github.com/nolte/gh-plumbing/issues/682
- **Labels**: enhancement, security
- **Linked items**: nolte/vale-style#50 (merged), #504 (closed by #528)
- **Prior art checked**: no feature, roadmap item, requirement or open pull request on Trivy
- **Working copy**: `~/repos/.worktrees/gh-plumbing/682-trivy-fail`; fallback `git worktree add -b`; ignored=1

## Classification

- **Primary class**: feature-request
- **Secondary class(es)**: security
- **Rationale**: a new opt-in input; nothing that worked is broken.
- **Asserted cause verified**: confirmed: `reusable-trivy.yaml` passes no `exit-code`, so findings never fail the job.

## Measurements

All established on 2026-12-30 with `trivy-action` at the pinned `ed142fd0` and its default Trivy 0.70.0.

- `entrypoint.sh` unsets `TRIVY_SEVERITY` for `format: sarif` unless `limit-severities-for-sarif` is `true`. `severity: 'CRITICAL'` has no effect on today's scan; the Security tab gets every severity.
- `exit-code: 1` on that scan would fail on any severity: the SARIF form exits 1 for `semver@7.3.0`, which has no critical finding.
- `--format table --severity CRITICAL --ignore-unfixed --exit-code 1`: 1 for `minimist@1.2.5` (fixable critical), 0 for `semver@7.3.0`, 0 for a clean tree, 0 with the CVE in `.trivyignore`. The finding is printed.
- Trivy's default scanners include secrets. A critical secret such as an AWS key counts as a finding.
- This repository has no critical finding (exit 0).

## Scope

- **In scope**: input `fail-on-findings` (boolean, default `false`), a separate step after the upload, tests, EN and DE docs, opt-in of this repository's own caller.
- **Out of scope**: turning it on in the nine consumers; a configurable severity; reducing the severities in the SARIF upload, which would change today's behaviour.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one pull request, no roadmap item.

## Work packages

### P1 — Input, failing step and tests

- **Problem statement**: with `fail-on-findings: true`, a `run:` step after the upload calls the already installed Trivy again on the cached database, table format, severity `CRITICAL`, fixable only, with an exit code that tells findings from a failed scan. Its output passes the repository's filter for workflow commands.
- **Acceptance criteria**: without the input the steps and their settings are unchanged and the new step is skipped; a fixable critical finding fails the job, a high one, a clean tree and an ignored CVE pass; a Trivy failure fails with another message; the upload comes first and isn't affected; the finding is in the log. The step's shipped `run:` body is tested.
- **Touched files / artifacts**: `.github/workflows/reusable-trivy.yaml`, `.github/workflows/build-static-tests.yaml` (own caller opts in, test wiring), `scripts/tests/test_reusable_trivy.py`
- **Specialist**: nolte-engineering:fullstack-developer
- **Depends on**: none

### P2 — Consumer docs

- **Problem statement**: consumers need the input, what counts as a finding, the fork behaviour and the exception path through `.trivyignore`.
- **Acceptance criteria**: EN and DE describe all four; Vale clean at error level on added lines; `mkdocs build --strict` passes.
- **Touched files / artifacts**: `docs/{en,de}/workflows/static-tests.md`, `README.md`
- **Specialist**: nolte-shared:audience-doc-author
- **Depends on**: P1

## Existing installations / upgrade / rollback

not applicable — the repository ships no deployable artefact (configuration and documentation only). Consumers pin the reusable by commit; the default keeps their behaviour.

## Dependency ordering

P1 → P2

## Risks

- New CVEs turn a required check red without a code change. Mitigation: opt-in, documented exception path.
- A pull request can add its own `.trivyignore` entry. Mitigation: documented; the entry is visible in review.
- Security-sensitive path (workflow): the diff gets a security-briefed review before the pull request.

## Open questions

- none. Requirements: operator override at the gate on 2026-12-30; the issue carries acceptance criteria.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| top-level `trivy/` missing from the scan | security-briefed diff review | fixed | reviewer, real Trivy or mutation | #682 |
| symlink at the SARIF path hides a lockfile | security-briefed diff review | fixed | reviewer, real Trivy or mutation | #682 |
| `trivy.yaml` drops scanners or package types | security-briefed diff review | fixed; other narrowing documented | reviewer, real Trivy or mutation | #682 |
| committed Trivy database accepted | security-briefed diff review | fixed | reviewer, real Trivy or mutation | #682 |
| job `if` and workflow `defaults` untested | security-briefed diff review | fixed | reviewer, real Trivy or mutation | #682 |
| report from before the scan accepted | security-briefed diff review | fixed | reviewer, real Trivy or mutation | #682 |
| LFS guard untested | security-briefed diff review | fixed | reviewer, real Trivy or mutation | #682 |

## Dispatch log

- P1: nolte-engineering:fullstack-developer, done. P2: nolte-shared:audience-doc-author, done.
- Review: independent agent at 192578f and 4ad9205, no blocking finding; the last two fixes are in 02e4de7, checked by mutation.
