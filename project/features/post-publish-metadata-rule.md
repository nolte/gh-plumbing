---
id: F-4
title: Best-practices rule against post-publish release rewrites
status: done
roadmap_item: R-4
sprint: 4
created: 2026-11-15
ended: 2026-12-30
verifies_sprint_value: null
consistency_check:
  performed_at: 2026-11-15
  agent_version: feature-consistency-reviewer@3845114
  findings:
    - kind: prior-art
      target: spec/project/release-automation/en.md
      resolution: proceed
      evidence: "release-automation/en.md:49 (MUST NOT alter the release body inside the publish workflow); continuous-delivery/en.md:54-55; no clobber/allowUpdates/omitBody/ncipollo/post-publish rule elsewhere in spec/"
    - kind: drift
      target: spec/project/github-actions-best-practices/en.md §J
      resolution: proceed
      evidence: "github-actions-best-practices/en.md:34 (draft-to-published owned by release-automation), :114 (MUST NOT restate rules owned by continuous-delivery/release-automation)"
    - kind: drift
      target: claude-shared spec/project/continuous-delivery/en.md §B
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: continuous-delivery/en.md:54-55 (same bytes under a version reference, no overwrite in place) names artifact bytes, not body, name, or flags; release-automation/en.md:49 is the nearest rule for those; github-actions-best-practices/en.md:114"
    - kind: prior-art
      target: claude-shared spec/project/project-structure/en.md:52
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: project-structure/en.md:52 (MAY: packaging workflow on release published that uploads via gh release upload); branching-model/en.md:66 (SHOULD: such a workflow)"
    - kind: drift
      target: claude-shared spec/project/github-actions-best-practices/en.md:169
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: github-actions-best-practices/en.md:169 (a load-bearing rule rests on three independent sources or carries an Unverified marker); spec/claude/research-triangulate/en.md:72, :112"
---

## Description

In `nolte/claude-shared`, `spec/project/github-actions-best-practices/` gains a
platform rule: a step that runs after a release is published MUST NOT rewrite
the release's metadata. `gh release upload` without `--clobber` is the safe
primitive, and `ncipollo/release-action` with `allowUpdates` MUST set
`omitBodyDuringUpdate` and its sibling options, because an update otherwise
empties the body, renames the release to the tag, and clears the draft and
prerelease flags.

A workflow author reading the spec learns why the rule exists: it wiped the
drafted release notes of nolte/vale-style v0.1.14 to v0.1.17.

## Acceptance criteria

- [x] **acceptance-1** The canonical EN spec states the rule as a MUST, phrased as the platform binding of the `continuous-delivery` §B invariant that it references rather than restates.
- [x] **acceptance-2** The rule names `gh release upload` without `--clobber` as the safe primitive and the `ncipollo/release-action` `allowUpdates` options that must be set.
- [x] **acceptance-3** The DE translation is structurally in sync.
- [x] **acceptance-4** The rationale cites the nolte/vale-style v0.1.14 to v0.1.17 release bodies.

## Test hooks

- **acceptance-1**: manual review of `github-actions-best-practices/en.md` §M in `nolte/claude-shared` at `5b4b681`, plus the `spec-readiness-reviewer` agent on pull request 932; passing
- **acceptance-2**: manual review of `github-actions-best-practices/en.md:148` and `:149` at `5b4b681`; passing
- **acceptance-3**: `tests/test_spec_translation_parity.py` in `nolte/claude-shared`, in the `test` job of run 52383600462 on `5b4b681`; passing
- **acceptance-4**: manual review of `github-actions-best-practices/en.md:144` at `5b4b681`; passing

## Consistency notes

**Prior art: release-automation forbids body edits in the publish workflow.**
Established: `release-automation/en.md:49` forbids altering the release body
inside the publish workflow, and `continuous-delivery/en.md:54-55` forbids
republishing under an existing version. A grep over `spec/` for `clobber`,
`allowUpdates`, `omitBody`, `ncipollo`, and `post-publish` finds nothing else,
so F-4 duplicates nothing; it extends the rule to every post-publish step and
must reference these sources. Resolution: proceed.

**Drift: placement in github-actions-best-practices.** Established:
`github-actions-best-practices/en.md:34` leaves the draft-to-published
transition to `release-automation`, and `:114` forbids restating rules owned by
`continuous-delivery` or `release-automation`. The placement is sound only when
the rule is phrased as a platform binding, which acceptance-1 requires.
`release-automation` was rejected as a home because its Non-Goal (`:24`)
excludes post-publish packaging; `continuous-delivery` was rejected because it
is tool-independent. Resolution: proceed.

**Re-run of 2026-12-25 (the feature moves into sprint 4).** Read against
`nolte/claude-shared` at `dc53bab`. Both findings of 2026-11-15 stand and their
anchors still point at what they claim. No finding is an overlap or a
duplication. Three findings are new:

- **Drift: `continuous-delivery` §B covers bytes, not metadata.** Established:
  `continuous-delivery/en.md:54-55` says a version reference resolves to the same
  bytes and a version isn't overwritten in place. Replacing an asset with
  `--clobber` falls under it. The release body, the name, and the draft and
  prerelease flags don't; the nearest rule for those is
  `release-automation/en.md:49`, scoped to the publish workflow. The reading that
  the body isn't content under a version reference is the reviewer's, not the
  specification's wording. Resolution: proceed; the specification change says
  which half of the rule binds §B and which half binds `release-automation`.
  `acceptance-1` keeps its wording.
- **Prior art: the corpus already allows the upload after publish.**
  Established: `project-structure/en.md:52` and `branching-model/en.md:66` name a
  packaging workflow on a published release that uploads through
  `gh release upload`. Neither mentions `--clobber` or metadata. The search of
  2026-11-15 missed them. Resolution: proceed; the new rule references both.
- **Drift: the sourcing rule of the target specification.** Established:
  `github-actions-best-practices/en.md:169` asks for three independent sources
  or an explicit marker on a load-bearing rule. `acceptance-4` asks for one
  origin, the vale-style releases. Unestablished: which step emptied the bodies
  of v0.1.14 to v0.1.17; reading the vale-style workflow history at those tags
  would settle it, and this run didn't. Resolution: proceed; the specification
  change brings the sources or the marker.

**Delivery check of 2026-12-30.** The rule merged in `nolte/claude-shared` as
pull request 932, commit `5b4b681`, and shipped in its release `v1.0.0`. The
line numbers below are those of `github-actions-best-practices/en.md` at that
commit, section M.

- **`acceptance-1`.** Established: `:146` and `:147` are MUST NOT rules. `:147`
  covers attached assets and names itself the platform binding of
  `continuous-delivery` §B. `:146` covers the body, the name, and the two flags;
  it extends `release-automation` §Operational contract, because §B speaks of
  bytes and not of metadata. That's the split the re-run of 2026-12-25 asked
  for. Neither rule restates its source.
- **`acceptance-2`.** Established: `:148` names `gh release upload` without
  `--clobber`. `:149` lists the four `omit*DuringUpdate` options,
  `replacesArtifacts`, `artifactErrorsFailBuild`, and `removeArtifacts`.
- **`acceptance-3`.** Established: the hook's run is green, and the test passes
  locally on the current `develop`. The German §M was read by hand.
- **`acceptance-4`.** Established: `:144` cites v0.1.14 to v0.1.17 and says the
  step ran for each release from v0.1.12 on. That identifies the step by
  correlation, the point the re-run of 2026-12-25 left open. What the bodies held
  before the step ran isn't established, as pull request 932 records.
- **Accepted deviation.** The two tool rules rest on two independent origins
  each, below the three that the specification asks for. It marks both
  `unverified`; pull request 932 records that the operator accepted this on
  2026-12-28.

## Risks

- Lands in another repository (`nolte/claude-shared`); its own PR and release
  cadence apply.

## References

- `project/requirements/release-archive-provenance.md` R7
- nolte/gh-plumbing#446
