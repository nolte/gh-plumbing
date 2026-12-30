---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "686"
classification: "bug"
secondary-classes: [security]
route: "direct"
status: approved
created: "2026-12-30"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #686 — reusable-trivy: the scan misses a top-level trivy/ directory of the caller
- **URL**: https://github.com/nolte/gh-plumbing/issues/686
- **Labels**: bug, security, cicd
- **Linked items**: #682, #685 (merged as cd6b3c2)
- **Prior art checked**: no feature, roadmap item, requirement or open pull request
- **Working copy**: `~/repos/.worktrees/gh-plumbing/686-trivy-dir`; fallback `git worktree add -b`; ignored=1

## Classification

- **Primary class**: bug
- **Secondary class(es)**: security
- **Rationale**: the scan silently skips caller files it promises to scan.
- **Asserted cause verified**: confirmed by source. `setup-trivy` v0.2.6 (`3fb12ec1`) checks aquasecurity/trivy out with `path: trivy` and ends with `rm -rf ./trivy`; `trivy-action` runs it after the caller's checkout. Not observed in a workflow run yet; P2 settles that.

## Measurements

Established on 2026-12-30:

- `setup-trivy` v0.3.1 (`81e51434`) still does both, so a bump alone doesn't fix it.
- `trivy-action` offers `skip-setup-trivy: true`, and `setup-trivy` puts the binary into `$HOME/.local/bin/trivy-bin`, outside the workspace, and on `GITHUB_PATH`.
- `setup-trivy` defaults to `version: latest`; `trivy-action` hands it `v0.70.0`. The new step has to name the version.
- Renovate's github-actions manager knows `aquasecurity/setup-trivy` and reads its `version` input itself; a `renovate:` comment would manage it twice.
- `actions/checkout` in a non-empty, non-git workspace empties it first. The nested checkout's post step returns when `trivy/.git/config` doesn't exist.
- None of the eight known consumers, nor this repository, has a top-level `trivy/` directory (contents API: 404 for all).
- Class sweep over the 15 third-party actions outside `actions/`, `docker/` and `github/` used in this repository: only `trivy-action` deletes files of the caller.

## Scope

- **In scope**: `setup-trivy` as the first step, before the checkout; `skip-setup-trivy: true`; a guard test over all workflows; comments that explain the restore in the last step.
- **Out of scope**: a newer Trivy version (0.77.0 exists, today's 0.70.0 stays); the restore in the last step, still needed for a symlink at the report path.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one pull request, no roadmap item.

## Work packages

### P1 — Install Trivy before the checkout, with a guard

- **Problem statement**: the setup runs after the caller's checkout and deletes `trivy/`.
- **Acceptance criteria**: `setup-trivy`, pinned by digest and with `version: v0.70.0`, runs before the checkout; `trivy-action` skips its own setup; every other setting stays; a test over every workflow fails when a `trivy-action` step lacks `skip-setup-trivy: true` or a `setup-trivy` step follows a checkout; `builtin_action_cache.py` refuses `cache` on `setup-trivy`; no comment or test still claims the setup deletes files between checkout and scan.
- **Touched files / artifacts**: `.github/workflows/reusable-trivy.yaml`, `scripts/tests/test_reusable_trivy.py`, `scripts/builtin_action_cache.py`, `scripts/tests/test_builtin_action_cache.py`
- **Specialist**: nolte-engineering:fullstack-developer
- **Depends on**: none

### P2 — Proof on GitHub

- **Problem statement**: neither the defect nor the fix was seen in a workflow run.
- **Acceptance criteria**: one temporary commit on the draft pull request adds `trivy/package-lock.json` with a known critical CVE and a job that calls the workflow at cd6b3c2. The first scan of the old workflow reports 0 language files, the new one reports 1. A follow-up commit removes both before the pull request becomes ready.
- **Touched files / artifacts**: temporary only
- **Specialist**: orchestrator (observation, no lasting change)
- **Depends on**: P1

## Existing installations / upgrade / rollback

not applicable — the repository ships no deployable artefact (configuration and documentation only). Consumers get the fix with the next release they pin.

## Dependency ordering

P1 → P2

## Risks

- A second pin to maintain (`setup-trivy` and the Trivy version). Renovate reads both.
- Consumers with an allow list of actions must allow `aquasecurity/setup-trivy`; `trivy-action` already used it, in the same pinned form.
- The temporary commit turns checks red and shows a finding on the pull request until it is removed.
- Security-sensitive path (workflow): security-briefed review before the pull request.

## Open questions

- none. Requirements: operator override at the gate on 2026-12-30; the issue carries acceptance criteria.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log
