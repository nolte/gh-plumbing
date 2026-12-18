# Pre-analysis: #599 — make the runner OS matrix of reusable-tf-lint configurable

> Transient artifact. Removed fix-forward (`git rm`) before the branch is handed back.

- **Issue:** https://github.com/nolte/gh-plumbing/issues/599 (author `nolte`, trusted; no comments, no linked PR)
- **Run:** `2026-12-18-599`, lane of backlog partition `2026-12-18-gh-plumbing` (`lane: true` → stops at `committed-locally`)
- **Worktree:** `/home/nolte/repos/.worktrees/gh-plumbing/599-tf-lint-os`, branch `feat/599-tf-lint-os-input` off `origin/develop` `d9945e2` (`git worktree add -b`)
- **Verification mode:** `local`
- **Requirements gate:** no artefact under `project/requirements/`; the issue states the input, its default semantics and a consumer example. Operator override granted at the single gate (2026-12-18); design as recommended.

## Classification

`feature-request` — a new optional `workflow_call` input whose default keeps today's behaviour.

## Verified state (re-measured on `d9945e2`)

| Claim | Evidence |
|---|---|
| No input controls the matrix | `.github/workflows/reusable-tf-lint.yaml:6` `tflint_version`, `:12` `config_path`; `:44-45` `os: [ubuntu-26.04, macos-26, windows-2025]` |
| The issue's snippet is stale | it quotes `*-latest` labels; #600 pinned them (`git show 1d1aa03 --stat`) |
| Check names are kept stable by the job name | `:40` maps `ubuntu-*`/`macos-*` to `ubuntu-latest`/`macos-latest`, everything else to `windows-latest`; pinned by `scripts/tests/test_renovate_annotations.py::test_the_tflint_legs_keep_their_check_names` |
| Renovate ages the labels only from a literal `os: [ … ]` list | `renovate.json` customManager `github-runner-matrix`, first matchString `\n[ \t]*os:[ \t]*\[[^\]\n]*\]`; pinned by `test_the_runner_matrix_labels_are_read` |

The issue's proposal (`os: ${{ fromJSON(inputs.os) }}` with the list as a string default) would move the labels out of the manager's reach: they would stop aging, silently. That is the design point of this run.

## Design (recommended)

- New input `os`: "JSON array of runner labels for the lint matrix", `type: string`, default `'["ubuntu-26.04", "macos-26", "windows-2025"]'`; matrix `os: ${{ fromJSON(inputs.os) }}`.
- `renovate.json` `github-runner-matrix`: the first matchString also takes the input default (`default: '[ … ]'` of a JSON label list), so the labels keep aging on the same branch as before. The description says so.
- Job name mapping unchanged. Docs say: legs are named by OS family, so two labels of one family collide as one check name; a consumer whose branch protection requires the macOS/Windows contexts must keep those labels.
- Alternative considered: keep the literal list and filter by an `os_families` input — rejected: the filter can only skip steps, not the job, so the macOS runner is still requested, which is the issue's failure.

## Work packages

| Id | Problem | Acceptance | Files | Specialist | Depends |
|---|---|---|---|---|---|
| WP1 | matrix fixed | input `os` with the pinned default; no change for a consumer that sets nothing (same legs, same check names); invalid JSON fails the run at matrix expansion, documented | `.github/workflows/reusable-tf-lint.yaml` | `nolte-shared:renovate-config-author` for WP2; WP1 workflow YAML: resolved at dispatch | — |
| WP2 | Renovate would stop reading the labels | `github-runner-matrix` reads the default; `renovate-config-validator --strict` passes; `test_the_runner_matrix_labels_are_read` updated to the new place and still finds the three labels | `renovate.json`, `scripts/tests/test_renovate_annotations.py` | `nolte-shared:renovate-config-author` | WP1 |
| WP3 | consumers need to know | README row / docs page names the input, default and the check-name rule (en + de); Vale clean on added lines | `README.md`, `docs/en/…`, `docs/de/…` (page to be resolved) | `nolte-shared:audience-doc-author` or generalist | WP1 |

Verification: actionlint on the workflow, `scripts/tests/test_renovate_annotations.py` (minus the known pre-existing `test_every_annotated_pin_is_read` failure from #610), Renovate validator, Vale on changed docs.

## Risks

- `fromJSON` on a malformed consumer value fails the workflow at start — loud, documented.
- A consumer passing two labels of one family (`ubuntu-24.04` and `ubuntu-26.04`) gets duplicate check names; documented, not guarded.

## Findings

| Source | Head SHA | Finding | Triage |
|---|---|---|---|
| nolte-shared:renovate-config-author | e5836df | design held; validator `Config validated successfully`, extract dry-run finds the three labels at the input default (line 34), lookup with older labels proposes `renovate/<os>-<ver>.x` | — |
| review lane (general-purpose, read-only) | 79fffdf | docs hard-code the default labels and the example label; Renovate's manager reads only `.github/workflows/`, so they go stale | reproduced (`grep` found 4 lines) → fixed in lane (1579b16) |
| review lane | 79fffdf | "named after the OS family" true only for `ubuntu-*`/`macos-*`; any other label falls through to `tflint (windows-latest)` | confirmed by reading the name expression → documented (1579b16) |
| review lane | 79fffdf | empty array `'[]'` not covered by the docs | documented as "leaves no leg to run" (1579b16); GitHub's exact error not asserted (unestablished) |
| review lane | 79fffdf | regex boundaries only pinned on the real file (blank line in the description, double-quoted default) | accepted: the test fails on any break of the real file; YAML comment warns |
| confirm review | 1579b16 | findings closed; nits: "leaves no leg to run" may read as a pass, "therefore" reads awkwardly | accepted: wording, behaviour unverified without a GitHub run |

**Checks on 1579b16:** `actionlint .github/workflows/reusable-tf-lint.yaml` exit 0; `test_renovate_annotations.py` + `test_required_check_triggers.py` + `test_docs_freshness.py` → 1 failed (pre-existing `test_every_annotated_pin_is_read`, python 3.14 vs 3.15 since #610), 111 passed; non-masking `scripts/tests` 1097 passed (on e5836df); `required_check_triggers.py` → `No findings`; masking guard clean; `mkdocs build --strict` exit 0; Vale EN 0 errors.
