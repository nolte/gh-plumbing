---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "690"
classification: "docs"
secondary-classes: []
route: "direct"
status: approved
created: "2027-01-02"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #690 — Add an MIT license file
- **URL**: https://github.com/nolte/gh-plumbing/issues/690
- **Labels**: none
- **Linked items**: nolte/claude-shared#972 (origin of the finding)
- **Prior art checked**: no pull request with "license" in its title; no entry under `project/` mentions a license
- **Working copy**: `~/repos/.worktrees/gh-plumbing/690-mit-license`; detect=1; created via fallback `git worktree add -b docs/690-mit-license`; ignored=1

## Classification

- **Primary class**: docs
- **Secondary class(es)**: none
- **Rationale**: adds a legal notice and its README section; no workflow or configuration changes.
- **Asserted cause verified**: confirmed: `git ls-tree origin/develop` lists no license file and `gh api repos/nolte/gh-plumbing` returns `license: null`.

## Scope

- **In scope**: root `LICENSE` (MIT), README `## License` section (required by `readme-structure` once a `LICENSE` exists).
- **Out of scope**: the red Renovate PR #689; pin bumps in consuming repositories; SPDX headers per file.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one pull request, no roadmap item.

## Work packages

### P1 — MIT license and README section

- **Problem statement**: consumers resolve this repository's license to `NOASSERTION`.
- **Acceptance criteria**:
  - `LICENSE` equals the MIT text in `nolte/claude-shared` except for the copyright line `Copyright (c) 2020-2027 nolte`; GitHub detects `MIT` on `develop` after the merge.
  - README ends with `## License`, linking `[MIT](LICENSE)` and naming the holder; `mkdocs build --strict` passes.
- **Touched files / artifacts**: `LICENSE`, `README.md`
- **Specialist**: nolte-shared:audience-doc-author
- **Depends on**: none

### P2 — License in the next release tag

- **Problem statement**: consumers pin tags, so the file counts only once a tag contains it.
- **Acceptance criteria**: the next published tag contains `LICENSE`, and `gh api "repos/nolte/gh-plumbing/license?ref=<tag>"` reports `MIT`.
- **Touched files / artifacts**: none; the v4.1.0 draft targets `develop`
- **Specialist**: nolte-shared:release-publish-trigger (ordered by the operator)
- **Depends on**: P1

## Existing installations / upgrade / rollback

P1: not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path.

## Dependency ordering

P1 → P2

## Risks

- External contribution: five lines from #461 (four comment lines and `change-title-escapes`) survive in `.github/commons-release-drafter-v8.yml` (established by exact-line search for the added lines of 97f6c730). The contributor published them before any license existed. Whether that needs consent is a legal judgement and unestablished here; the amount is small.
- Open-PR slot: Renovate PR #689 is open and red against `develop`.

## Open questions

none: slot override for #689 granted; v4.1.0 is published after the merge (operator, 2027-01-02).

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log
- 2027-01-02 P1 dispatched to nolte-shared:audience-doc-author — LICENSE and README section written; includes unaffected, strict docs build green
