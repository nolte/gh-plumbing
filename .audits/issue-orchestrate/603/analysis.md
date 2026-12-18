---
artifact-type: issue-orchestration-analysis
repo: nolte/gh-plumbing
issue: "603"
classification: feature-request
secondary-classes: [docs]
route: direct
status: approved
created: 2026-12-18
---

# Issue Orchestration — Pre-analysis #603

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #603 — Renovate preset: group action and Python tooling updates in renovate-configs/common.json
- **URL**: https://github.com/nolte/gh-plumbing/issues/603
- **Labels**: enhancement, dependencies
- **Linked items**: #604 (merged 8384594: the same groups repository-local, `Refs #603`), #605 (merged: hassfest digest via `renovate/digests`), #20 dashboard, #439, #467, #365, #600
- **Prior art checked**: open PRs (only #601, masking, unrelated); `renovate.json` on origin/develop carries the four groups, the vale group and a rule disabling both git-refs managers, each saying "local until the preset ..."; no feature/roadmap item.
- **Working copy**: /home/nolte/repos/.worktrees/gh-plumbing/renovate-preset-groups; detect=no worktree task in `task -l`; created via fallback `git worktree add -b feat/603-renovate-preset-groups` off origin/develop 524b6cb; `git check-ignore -q` exit 1 (not ignored).
- **Author trust**: issue and comment by `nolte` (owner) — trusted.

## Classification

- **Primary class**: feature-request
- **Secondary class(es)**: docs
- **Rationale**: changes the published preset's default behaviour for every consumer; no defect.
- **Asserted cause verified**: "the github-actions manager resolves a `@<sha> # <branch>` pin itself, so the git-refs managers duplicate it" — confirmed for hassfest: #605 landed the hassfest digest on `renovate/digests`, a group whose rule matches only `matchManagers: [github-actions]` (`renovate-configs/common.json` digests rule). hacs/action: same pin form in the same file; dashboard #20 lists `hacs/action main@1ebf01c…` under that file; the github-digest resolution rests on the operator's 45.43.0 lookup dry-run (issue comment), not re-run here — unestablished by this run, no update exists today to observe.

## Scope

- **In scope**: in `renovate-configs/common.json` the four groups of the issue (github-actions non-major, actions majors, docker majors, PyPI tooling non-major), the revised `digests` rationale, removal of both git-refs custom managers, `nolte/gh-plumbing` rule kept last; removal of the now-duplicated local copies in `renovate.json` (four groups + git-refs disable rule; vale group stays); docs EN/DE getting-started "Pull request volume" and "Inline pip pins" sections; the stale git-refs comment in `reusable-hacs-validate.yaml:91-98`.
- **Out of scope**: vale grouping (stays local, tied to `.vale-version`); runner labels; automerge changes; other consumer repos (they inherit via the preset).

## Route

- **Decision**: direct
- **Rationale**: one outcome (preset groups), one PR strand, no roadmap item.

## Work packages

### P1 — Preset groups and manager removal

- **Problem statement**: move the generic groups into the preset and drop the duplicate git-refs managers.
- **Acceptance criteria**: preset JSON parses and validates (`npx renovate-config-validator renovate-configs/common.json renovate.json`, exit 0); `nolte/gh-plumbing` rule is the last `packageRules` entry that sets `groupName`; no `git-refs` custom manager left; `renovate.json` keeps only repository-specific rules (terraform/annotation/runner managers, shellcheck, vale group); `scripts/tests/test_vale_version.py` passes; local lookup dry-run (`renovate --platform=local --dry-run=lookup`) shows the same branch set as today's dashboard (`renovate/github-actions-non-major`, `renovate/major-actions`, `renovate/major-docker-actions`, `renovate/python-tooling-non-major`, `renovate/vale`) and no `renovate/*-digest` git-refs branch.
- **Touched files**: `renovate-configs/common.json`, `renovate.json`
- **Specialist**: nolte-shared:renovate-config-author
- **Depends on**: none

### P2 — Consumer-facing docs and the hacs workflow comment

- **Problem statement**: the docs describe only `digests` grouping and say every inline pip pin bump is its own PR; the hacs workflow comment names the git-refs manager.
- **Acceptance criteria**: EN and DE "Pull request volume" list the new groups and the per-group opt-out; "Inline pip pins" states minor/patch join `python tooling (non-major)`; `reusable-hacs-validate.yaml` comment says the github-actions manager ages the pin via github-digest; `vale --minAlertLevel=error` on the changed lines clean; `mkdocs build --strict` (or `task mkdocs` equivalent) passes.
- **Touched files**: `docs/en/getting-started/index.md`, `docs/de/getting-started/index.md`, `.github/workflows/reusable-hacs-validate.yaml`
- **Specialist**: nolte-shared:renovate-config-author (returns the consumer-impact text) for the content; prose check via nolte-shared:prose-vale-curator
- **Depends on**: P1

## Existing installations / upgrade / rollback

Consumers extend `github>nolte/gh-plumbing//renovate-configs/common` (default branch develop, unless pinned `#vX.Y.Z`): health gate: none (shared Renovate preset). State surfaces: consumer configuration keys (`groupName`/`groupSlug` of their own `packageRules`), Renovate branch names. After the merge, the next Renovate run in an unpinned consumer closes single-update PRs as superseded and opens group branches; a consumer whose own rules group the same updates keeps its rules (consumer rules win). The removed git-refs managers matched only `reusable-hacs-validate.yaml`, a file consumers call via `uses:` and don't carry, so only gh-plumbing itself loses the duplicate `renovate/*-digest` branch (corrected after the diff review, N3). Rollback: reverting the preset re-splits the groups on the next run; nothing persistent. Check: local lookup dry-run (P1) before/after.

## Risks

- A breaking `actions/*` major holds its whole group (stated in the issue; per-group opt-out documented).
- hacs/action github-digest resolution not observed by this run (see Classification).
- Unpinned consumers get the change on merge, before a release.

## Decisions (single gate, 2026-12-18)

- Plan approved as standing authorisation: implementation, draft PR after #601, merge via pull-request-merge, closing #603.
- Requirements gate: operator override — requirements taken from the issue body and its comment, no `requirements-elicit` run.
- `digests` vs GitHub-Actions minor/patch: sibling group (`github-actions (non-major)`), not merged.
- Scope extension (operator, after the issue comment of 2026-12-18 16:02): points 5 (pre-commit hook repositories, one group, majors included) and 6 (npm minor/patch) join this PR. Lookup dry-run on gh-plumbing can't observe them: no npm manifest, the one hook (`pre-commit/pre-commit-hooks` v6.0.0) has no update; finding: the pre-commit manager reads `additional_dependencies` (pyyaml, pypi) too, which join the hook group as the later rule.
- Scope extension 2 (operator, after #607's docs build failed on 2026-12-18: mkdocs-material 9.8.3, a minor in the PyPI group, requires pymdown-extensions >= 11, a major held on its own branch): one `mkdocs` group for every MkDocs-relevant PyPI dependency, majors included (`separateMajorMinor: false`): mkdocs, mkdocs-*, mkdocstrings*, pymdown-extensions, Markdown, Pygments. Lookup dry-run on origin/develop with the inlined preset: `renovate/mkdocs` = mkdocs-include-markdown-plugin:minor, mkdocs-material:minor; `renovate/python-tooling-non-major` = PyYAML:patch, pytest:minor.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| common.json PyPI group: no matchManagers, docs said requirements + inline pins only | diff review @ 8d3eca9 (N1) | fixed directly: scope kept as approved (issue point 3), description and docs EN/DE name every PyPI manager | read of rule: `matchDatasources: [pypi]` without `matchManagers` | — |
| "(major)" rationale imprecise: Renovate appends it only where the title names no single version | diff review @ 8d3eca9 (N2) | fixed directly: description reworded | renovate `lib/workers/repository/updates/generate.ts:157-165` (reviewer); dashboard #20 shows "(major) (major)" | — |
| analysis said consumers lose the git-refs branch | diff review @ 8d3eca9 (N3) | fixed directly | managerFilePatterns `reusable-hacs-validate.yaml` only | — |
| validator/dry-run not run by reviewer | diff review @ 8d3eca9 (N4) | no change: validator run by orchestrator (`Config validated successfully`), lookup dry-run by renovate-config-author | — | — |
