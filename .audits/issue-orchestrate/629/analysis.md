---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "#629"
classification: "refactor"
secondary-classes: [docs]
route: "direct"
status: approved
created: "2026-12-30"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #629 — Converge on one release-drafter commons file once every consumer runs release-drafter v8
- **URL**: https://github.com/nolte/gh-plumbing/issues/629
- **Labels**: enhancement, cicd
- **Linked items**: #625, #627; 23 consumer pull requests, all ticked in the issue
- **Prior art checked**: roadmap R-5 (`proposed`, `coarse`, `target_sprint: null`, no feature); partition 2026-12-23 (blocked on kamerplanter-appliance); no open pull request
- **Working copy**: `~/repos/.worktrees/gh-plumbing/release-drafter-one-file`; detect=1; created via fallback `git worktree add -b`; ignored=1

## Classification

- **Primary class**: refactor
- **Secondary class(es)**: docs
- **Rationale**: two shared files become one and deprecated keys move to their successors; the release notes and versions a consumer gets must not change.
- **Asserted cause verified**: confirmed. The precondition was re-measured on 2026-12-30 (below); the seven deprecation warnings appear in run 52739716428 (kamerplanter-appliance).

## Measurements (2026-12-30)

- **Established**: all 23 listed repositories pin `reusable-release-drafter.yml` at `v3.0.0`, `4dcb96b` or `v3.1.0`. 22 point at `commons-release-drafter-v8.yml`; claude-goose has its own configuration. (Contents API, default branch, all 44 non-archived repositories.)
- **Established**: the latest default-branch Release Drafter run of each of the 23 is `success` and ran `release-drafter@219950e` (`v8.0.0`). Acceptance criterion 1 is met.
- **Established**: two repositories outside the list name the v6 file. `helm-charts-repo` has the pointer but no workflow that calls release-drafter. `pixoo-rest`, a fork last pushed on 2022-05-07, calls the v1.0.9 workflow and has no run on record.
- **Established**: no consumer overrides a key; the 22 pointers contain only `_extends`.
- **Established** (source at `219950e` and `a8c0645`): both v8.0.0 and v8.1.0 read `when`, `semver-increment`, `type: pre-exclude` and `type: version-resolver`.
- **Established** (P1): the migrated file gives the same result as the pair on v8.0.0 and v8.1.0 for all 4096 label subsets and 20000 pairs of changes; deprecation warnings 7 before, 0 after; four altered files were reported as different.

## Scope

- **In scope**: steps 2 to 4 of the issue: one file, successor keys, guard, docs; roadmap R-5.
- **Out of scope**: pointer changes in consumers (none needed when the `-v8` name survives); the deprecated keys in claude-goose's own configuration; pixoo-rest.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one pull request, no new or retargeted roadmap item. The consumer moves that made this a pipeline case are finished.

## Work packages

### P1 — One file with successor keys, and the guard

- **Problem statement**: `commons-release-drafter-v8.yml` inherits everything but `change-template` from `commons-release-drafter.yml`, whose keys v8 deprecates.
- **Acceptance criteria**:
  1. `commons-release-drafter-v8.yml` carries the whole configuration without `_extends`; `commons-release-drafter.yml` is gone.
  2. Parsing it with the v8.0.0 and the v8.1.0 code logs no deprecation warning.
  3. For every subset of the labels the configuration names plus one unknown label, both versions give the same categories, exclusion and resolved increment as the present pair of files.
  4. The guard refuses an area label in any `when` condition, refuses the deprecated keys, and refuses a second `commons-release-drafter*.yml`; tests show each refusal and the pass.
- **Touched files / artifacts**: `.github/commons-release-drafter.yml`, `.github/commons-release-drafter-v8.yml`, `.github/release-drafter.yml`, `.github/scripts/check-release-category-labels.py`, `scripts/tests/`, `.pre-commit-config.yaml`; comments in `.github/commons-boring-cyborg.yml`, `.github/settings.yml`, `reusable-release-drafter-autolabel.yml`
- **Specialist**: nolte-engineering:fullstack-developer
- **Depends on**: none

### P2 — Docs for the single file

- **Problem statement**: the docs describe two files, a pin-to-pointer table and expected warnings.
- **Acceptance criteria**: `docs/{en,de}/workflows/release.md` and `CLAUDE.md` describe one file, tell a caller still on v6 what to change, include no removed file; `mkdocs build --strict` and Vale at error level pass.
- **Touched files / artifacts**: `docs/en/workflows/release.md`, `docs/de/workflows/release.md`, `CLAUDE.md`
- **Specialist**: nolte-shared:audience-doc-author
- **Depends on**: P1

### P3 — Roadmap R-5

- **Problem statement**: R-5 has no feature and no sprint, so the roadmap spec has no path to `done` for it.
- **Acceptance criteria**: R-5 is `cancelled`, and its text says that #629 delivered the outcome directly.
- **Touched files / artifacts**: `project/roadmap.md`
- **Specialist**: no matching specialised agent — generalist remediation (operator decision at the gate)
- **Depends on**: P1

## Existing installations / upgrade / rollback

| Package | Upgraded state | Update health gate | What a rollback restores and what it can't | Proving check |
|---|---|---|---|---|
| P1 | 22 consumers read the changed file on their next run, without a pin bump | none (shared configuration read live); surface: the `_extends` target name and its keys | a revert on `develop` restores both files; a draft written meanwhile is rewritten by the next run | the label-subset comparison; after the merge, this repository's own run and one consumer run |

## Dependency ordering

P1 → P2, P3

## Risks

- The change reaches every consumer on merge. Mitigation: the comparison over both pinned versions, and a check of this repository's run right after the merge.
- A caller still on v6 loses its target. Only pixoo-rest matches. What v6 does with a missing target is unestablished: no v6 source or run was read.
- Removing a public file is breaking: the pull request gets the `breaking-change` label. The open draft is already `v4.0.0`.
- `nolte/claude-shared` names the removed file in specs and docs. Follow-up issue there.

## Open questions

- none. Operator, 2026-12-30: the `-v8` name survives; plan approved; requirements gate overridden.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| Duplicate and `<<` keys pass the guard | diff review @ 960869b | fixed directly | `categories: []` before `branches:`: guard exit 0, both bundles exit 1 | |
| Keys v8.0.0 drops widen a condition to every pull request | diff review @ 960869b | fixed directly | `exclude-labels` for `labels` in pre-exclude: `* No changes` | |
| Guard prints file text unmasked | security review @ 960869b | fixed directly | label with a newline | |
| Three nits (top-level keys, one message, two untested keys) | diff review @ 1723df9 | dismissed | no effect on a valid file; the docstring states the limit | |

## Dispatch log
2026-12-30 P1 dispatched to nolte-engineering:fullstack-developer — done, `68f0f5e`
2026-12-30 P2 dispatched to nolte-shared:audience-doc-author — done
2026-12-30 P3 no matching specialised agent — generalist remediation, `a6f7349`
