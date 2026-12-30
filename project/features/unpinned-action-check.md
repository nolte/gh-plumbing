---
id: F-3
title: Refuse non-digest-pinned actions in the shared `actionlint` check
status: done
roadmap_item: R-4
sprint: 4
created: 2026-11-15
ended: 2026-12-30
verifies_sprint_value: acceptance-1
consistency_check:
  performed_at: 2026-11-15
  agent_version: feature-consistency-reviewer@3845114
  findings:
    - kind: drift
      target: F-1
      resolution: proceed
      evidence: "reusable-workflow-adoption.md:43-44 ('Consumers pin to tags, not to @develop'); workflow-health/en.md:134 accepts a digest whose trailing comment names the release tag"
    - kind: drift
      target: spec/project/github-actions-best-practices/en.md §A, spec/project/release-automation/en.md, spec/project/project-structure/en.md, spec/project/branching-model/en.md
      resolution: split-out F-6
      evidence: "github-actions-best-practices/en.md:45, :48, Open Questions :191, :194; release-automation/en.md:40, :149; project-structure/en.md:143; branching-model/en.md:70"
    - kind: prior-art
      target: renovate-configs/common.json
      resolution: proceed
      evidence: "renovate-configs/common.json:18-22 (pinDigests), :23-28 (digests group); github-actions-best-practices/en.md:42, :46"
    - kind: prior-art
      target: .github/workflows/
      resolution: proceed
      evidence: "every external uses: in reusable-*.y{a}ml is a 40-char SHA with a version comment (e.g. reusable-actionlint.yaml:46, :49); wrappers call ./.github/workflows/..."
    - kind: prior-art
      target: .github/workflows/reusable-actionlint.yaml
      resolution: proceed
      evidence: "reusable-actionlint.yaml:16-23 (fail_level input for staged adoption), :24-31 (actionlint_flags)"
    - kind: drift
      target: docs/en/workflows/index.md
      resolution: proceed
      evidence: "docs/en/workflows/index.md:9-13 teaches @<tag>; @<tag> examples in 12 docs/en files (release.md:24, :58, :102; container.md:27; static-tests.md:18, :42)"
    - kind: prior-art
      target: GitHub repository setting sha_pinning_required
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: reusable-pre-commit.yaml:128-135 (the setting refuses a tag two levels down); it covers gh-plumbing's own runs only, no consumer"
    - kind: prior-art
      target: .github/workflows/reusable-actionlint.yaml
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: reusable-actionlint.yaml:46, :51 (both external uses: digest-pinned, the second moved from :49); no zizmor step in :44-67; no external uses: under .github/ with a ref shorter than 40 characters"
    - kind: prior-art
      target: renovate-configs/common.json
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: common.json:18-22 (pinDigests), :23-29 (digests group), :87-93 (nolte/gh-plumbing updates leave every group and automerge), so the conflict tracked in #447 is resolved"
    - kind: drift
      target: spec/project/release-automation/en.md, spec/project/github-actions-best-practices/en.md §A, spec/project/project-structure/en.md, spec/project/branching-model/en.md, spec/project/workflow-health/en.md
      resolution: split-out F-6
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: release-automation/en.md:40, :148, :149 (tag only); github-actions-best-practices/en.md:45, :48, :146, Open Questions now :203, :206; project-structure/en.md:53, :150; branching-model/en.md:70, :80; workflow-health/en.md:74, :137 (three specs now accept a digest with a tag comment, every site still admits a bare tag)"
    - kind: drift
      target: docs/ (EN and DE) and CLAUDE.md
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: 53 matching lines in 27 files (26 under docs/, CLAUDE.md); docs/en/getting-started/index.md:54-57 and docs/de/getting-started/index.md:55 recommend @develop; CLAUDE.md:9, :16"
    - kind: drift
      target: F-3 test hook acceptance-5
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: unpinned-action-check.md:68; the pattern matches a digest that starts with a digit (reusable-actionlint.yaml:46) and misses the @develop notes without a nolte/gh-plumbing/ path (docs/en/getting-started/index.md:55, CLAUDE.md:16)"
---

## Description

The shared `reusable-actionlint.yaml` gains a `zizmor` step running the
`unpinned-uses` audit. Every external `uses:` reference not pinned to a
40-character commit digest fails the check, with no exemption: `nolte/*`,
`actions/*`, and `github/*` references included. Local `./` references aren't
external and pass. The check fails from the release that ships it, with no
warn-only phase.

A consumer maintainer sees the offending file and line in the check output and
fixes it by pinning the digest with a trailing comment naming the tag, which
the updated workflow documentation shows.

## Acceptance criteria

- [x] **acceptance-1** A `uses:` pinned to a tag or branch turns the check red and names the file and line.
- [x] **acceptance-2** Digest-pinned references and local `./` references pass.
- [x] **acceptance-3** gh-plumbing's own workflows pass the check.
- [x] **acceptance-4** The `zizmor` step fails regardless of the `fail_level` and `actionlint_flags` inputs.
- [x] **acceptance-5** Every `nolte/gh-plumbing` usage example under `docs/` (EN and DE) and in this repository's `CLAUDE.md` shows a digest pin with a trailing tag comment; none recommends `@develop` or a bare tag.
- [x] **acceptance-6** The change ships in a new major release whose release notes announce the breaking change for consumers.

## Test hooks

- **acceptance-1**: `scripts/tests/test_reusable_actionlint.py::test_a_tag_branch_or_short_digest_fails_with_file_and_line` runs the shipped step against a fixture with a tag-pinned `uses:` and expects exit 1 with file and line; passing
- **acceptance-2**: `scripts/tests/test_reusable_actionlint.py::test_digest_pins_and_local_references_pass` runs the shipped step against a fixture with a digest pin and a `./` reference and expects exit 0; passing
- **acceptance-3**: `actionlint` job on gh-plumbing's own pull request #665 green, run 51965819178; passing
- **acceptance-4**: `scripts/tests/test_reusable_actionlint.py::test_the_check_does_not_depend_on_the_inputs` reads the shipped workflow: neither input reaches the job's environment or the two steps, both steps run when `actionlint` failed, and nothing carries `continue-on-error`; passing
- **acceptance-5**: `grep -rnE 'nolte/gh-plumbing/[^ ]+@' docs CLAUDE.md | grep -vE '@<full-commit-sha> # <release-tag>'` returns nothing, and every line that `grep -rnE '@(develop|master|v?[0-9X]+\.)' docs CLAUDE.md` prints warns against the form; passing
- **acceptance-6**: manual review of the `v4.0.0` tag and its release notes; passing

## Consistency notes

**Drift: F-1 acceptance-2 expects tag pins.** Established:
`project/features/reusable-workflow-adoption.md:43-44` says "Consumers pin to
tags, not to `@develop`". Its core intent is to avoid a moving branch, and
`workflow-health/en.md:134` already counts a digest whose trailing comment names
the release tag as resolving to a release. F-3 refines F-1 acceptance-2 rather
than superseding F-1; acceptance-1 and acceptance-3 of F-1 stay valid, and
acceptance-6 here honours F-1 acceptance-3 (breaking changes ship behind a new
tag). Resolution: proceed.

**Drift: the spec corpus requires tags for gh-plumbing references.**
Established, re-read at the cited lines: `release-automation/en.md:40` is a MUST
to pin any `nolte/gh-plumbing` reference to a release tag, `:149` and
`project-structure/en.md:143` carry matching acceptance criteria, and
`github-actions-best-practices/en.md:45` and `:48` accept tags for gh-plumbing
and own-org references. A spec-conformant consumer turns red under F-3.
Resolution: split-out F-6, which aligns the spec on digest plus tag comment and
lands no later than the gh-plumbing release that ships F-3.

**Prior art: digest pinning policy and Renovate.** Established:
`renovate-configs/common.json:18-22` sets `pinDigests` for GitHub Actions, and
`github-actions-best-practices/en.md:42` mandates digests for third-party
actions. F-3 adds enforcement and extends it to `nolte/*`. Renovate's shared
`digests` group (`:23-28`) conflicts with the single-PR rule for gh-plumbing
bumps in `workflow-health`; #447 tracks that, not F-3.
Resolution: proceed.

**Prior art: gh-plumbing already complies.** Established: every external
`uses:` in `.github/workflows/reusable-*.y{a}ml` is a 40-character digest with a
version comment, and the wrappers call `./.github/workflows/...`. Acceptance-3
holds today. Resolution: proceed.

**Prior art: `fail_level` allows staged adoption.** Established:
`reusable-actionlint.yaml:16-23` documents `fail_level` as a way to stage an
adoption. Requirement R6 rules out a warn-only phase, so acceptance-4 keeps the
`zizmor` step independent of it. Resolution: proceed.

**Drift: published docs teach tag pins.** Established:
`docs/en/workflows/index.md:9-13` tells consumers to replace `<tag>` with a
release tag, and 12 pages under `docs/en/` repeat `@<tag>`. The F-6 review
widened this: `docs/en/getting-started/index.md:47-52` recommends `@develop`,
and a grep for `nolte/gh-plumbing/...@(tag|develop)` matches 24 files under
`docs/` in EN and DE; this repository's `CLAUDE.md` also still claims the
wrappers reference `@develop`, while they call `./`. Acceptance-5 covers all of
them. Resolution: proceed.

**Re-run of 2026-12-25 (the feature moves into sprint 4).** The reviewer tried
to refute the findings of 2026-11-15 against `1b18acc` and against
`nolte/claude-shared` at `dc53bab`. None fell; no finding is an overlap or a
duplication. What changed since:

- **Prior art: `sha_pinning_required`.** Established:
  `reusable-pre-commit.yaml:128-135` records that the repository setting refuses
  a tag-pinned reference, nested ones included. It covers this repository's own
  runs and no consumer, so it doesn't duplicate F-3. The new `zizmor` step has to
  arrive digest-pinned with no tag-pinned nested reference, or the job fails here
  before `zizmor` runs. Unestablished: whether `zizmor` checks nested references
  as the setting does; reading the audit's documentation for the pinned version
  would settle it, and nobody did. Resolution: proceed.
- **Prior art: the reusable and this repository's compliance.** Established: no
  external `uses:` under `.github/` carries a ref shorter than 40 characters;
  `reusable-actionlint.yaml` has no `zizmor` step and no pin check (`:44-67`). The
  second `uses:` moved from `:49` to `:51`. Resolution: proceed.
- **Prior art: the Renovate preset.** Established: `common.json:87-93` takes
  every `nolte/gh-plumbing` update out of every group and off automerge. The
  conflict with the single-PR rule that the note of 2026-11-15 assigns to #447 is
  resolved. Resolution: proceed.
- **Drift: the specification corpus.** Established at the cited lines: three
  specifications now accept a digest with a tag comment beside the bare tag, and
  `release-automation/en.md:40` still requires the tag. A consumer that follows
  the corpus with a bare tag still turns red, so the split-out to F-6 stands. The
  Open Questions cited as `:191` and `:194` are now at `:203` and `:206`.
- **Drift: docs and `CLAUDE.md`.** Established: 26 files under `docs/` match
  now, not 24, and the `@develop` recommendation moved to
  `docs/en/getting-started/index.md:54-57`. `acceptance-5` covers all of it.
  Resolution: proceed.
- **Drift: the test hook of `acceptance-5`.** Established: the pattern matches a
  digest pin whose first character is a digit and misses the `@develop` notes
  that carry no `nolte/gh-plumbing/` path on their line. An empty result is
  neither needed nor enough for the criterion. Resolution: proceed; the hook gets
  a pattern that excludes 40-character digests and a second search for
  `@develop` when the feature starts. The criterion keeps its wording.

**Note of 2026-12-26 (the check and the examples landed).** #665 shipped the
check and #666 the examples. Established on `fdcd0af`:

- The hooks of `acceptance-1` and `acceptance-2` now name the tests that run the
  shipped `run:` bodies against real `zizmor` on a fixture. The hook of
  `acceptance-4` names a test that reads the shipped workflow and runs nothing:
  no input reaches the two steps. The 53 tests of that file pass. No run of the
  reusable itself is known to have gone red on a tag pin: this repository's
  `sha_pinning_required` setting is on, and
  `reusable-pre-commit.yaml:128-135` records that it refuses such a workflow.
- The hook of `acceptance-5` has the pattern the re-run of 2026-12-25 asked for.
  It returns nothing, and the nine lines of the second search were read one by
  one: each warns against a branch or a bare tag. The criterion kept its wording.
- The re-run of 2026-12-25 cites this file's hook at `:68`. That holds at
  `1b18acc`, the commit it names; the re-run's own frontmatter entries moved the
  hook to `:92`. Its example `reusable-actionlint.yaml:46` shows a digest that
  starts with a digit, on a line the old pattern didn't search.
- The open point of that re-run is settled: `zizmor` 1.33.1 checks job-level
  reusable workflows and composite `action.yml` files in the repository. It runs
  with `--offline`, so it doesn't fetch third-party actions; no test covers that.

**Note of 2026-12-30 (the release that carries the check).** Established:
`v4.0.0` was published on 2026-12-30 at 13:40:39Z from `94c5df1`, which contains
#665 and #666. The previous release is `v3.1.0`, so it's a new major. Its notes
name the break under "Consumer actions": a tag or a branch pin turns
`reusable-actionlint.yaml` red, and no input relaxes it. The release ships
`zizmor` 1.34.0 (#678), not the 1.33.1 that the notes of 2026-12-26 measured; the
tests of `scripts/tests/test_reusable_actionlint.py` pass at the tag. The
corpus change of F-6 shipped first, in `nolte/claude-shared` `v1.0.0`.

## Risks

- Accepted in requirements round 7: every consumer that bumps to the release
  goes red until its `nolte/*` references are digest-pinned; where `actionlint`
  is required, the Renovate bump PR itself is blocked.
- nolte/vale-style extends the Renovate preset at `#v1.1.12`, without
  `pinDigests`, so it gets no automated re-pinning.
- Settled on 2026-12-26: the step ran `zizmor` 1.33.1 on that day with `--no-config`, so the
  default `unpinned-uses` policy applies; measured, it refuses a tag, a branch, a
  short digest and a 41-character ref. A digest after a second `@` passes, a known gap
  the workflow page documents.

## References

- `project/requirements/release-archive-provenance.md` R5–R6, AC3
- nolte/gh-plumbing#446
