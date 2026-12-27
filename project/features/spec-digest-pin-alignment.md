---
id: F-6
title: Align the spec corpus on digest pins for portfolio workflow references
status: done
roadmap_item: R-4
sprint: 4
created: 2026-11-15
ended: 2026-12-27
verifies_sprint_value: null
consistency_check:
  performed_at: 2026-11-15
  agent_version: feature-consistency-reviewer@3845114
  findings:
    - kind: overlap
      target: F-1
      resolution: proceed
      evidence: "reusable-workflow-adoption.md:39-44 (acceptance-1 '...@<tag>', acceptance-2 'Consumers pin to tags, not to @develop')"
    - kind: overlap
      target: F-3
      resolution: proceed
      evidence: "github-actions-best-practices/en.md:194 (OQ: no linter enforces the criteria; scanner adoption unresolved); F-3 adopts zizmor for unpinned-uses only"
    - kind: overlap
      target: F-4
      resolution: proceed
      evidence: "F-4 and F-6 both edit claude-shared spec/project/github-actions-best-practices/{en,de}.md; F-4 adds a post-publish rule, F-6 edits §A and the Open Questions"
    - kind: drift
      target: claude-shared spec/project/workflow-health/en.md:72
      resolution: proceed
      evidence: "workflow-health/en.md:72 (MUST keep gh-plumbing references pinned to a release tag); wording companions :13, :37, :87, :89, :90, :120, :136"
    - kind: drift
      target: claude-shared spec/project/project-structure/en.md:52
      resolution: proceed
      evidence: "project-structure/en.md:52 (SHOULD pin every reusable-workflow reference to a tag, e.g. @v1.1.12)"
    - kind: drift
      target: claude-shared spec/project/release-automation/en.md:148
      resolution: proceed
      evidence: "release-automation/en.md:148 (AC: uses: ...reusable-release-publish.yml@<tag>)"
    - kind: drift
      target: claude-shared spec/project/github-actions-best-practices/en.md:42
      resolution: proceed
      evidence: "en.md:42 and AC :145 scope digest pins to third-party actions; AC :146 accepts any immutable reference, which with :45 still admits a tag"
    - kind: drift
      target: claude-shared spec/project/branching-model/en.md:71
      resolution: proceed
      evidence: "branching-model/en.md:71 (bump cadence for the pinned tag; each repository pins the latest validated tag)"
    - kind: drift
      target: F-6 acceptance-1 scope
      resolution: proceed
      evidence: "project-structure/en.md:137 (Renovate preset #<tag>); taskfile/en.md:43; portfolio-inherited-spec-layer/en.md:179; release-automation/en.md:113 are non-uses: own-org pins outside F-3's audit"
    - kind: drift
      target: claude-shared skills/project-structure-apply/references/operations.md:74
      resolution: proceed
      evidence: "operations.md:74-79 scaffolds callers at @<tag> with an @develop fallback; examples/02-claude-plugin-github-config.md:48-53"
    - kind: drift
      target: claude-shared skills/workflow-health-triage/SKILL.md:76
      resolution: proceed
      evidence: "SKILL.md:76, :132, :145 define and remediate stale pins tag-to-tag; examples/02-stale-pin-portfolio-gap.md:14, :46"
    - kind: drift
      target: claude-shared agents/cicd-pipeline-reviewer.md:89
      resolution: proceed
      evidence: "cicd-pipeline-reviewer.md:89 flags only third-party tags and branch-pinned reusables; skills/cicd-pipeline-design/SKILL.md:84, :132"
    - kind: drift
      target: gh-plumbing docs/en/getting-started/index.md:47
      resolution: proceed
      evidence: "docs/en/getting-started/index.md:47-52 recommends @develop and @vX.Y.Z; 24 docs files match; owned by F-3 acceptance-5"
    - kind: drift
      target: project/roadmap.md (R-4)
      resolution: proceed
      evidence: "R-4 listed four features and requirements R1-R8 at review time; fixed by the fifth R-4 checklist bullet and R9"
    - kind: prior-art
      target: claude-shared spec/project/workflow-health/en.md:134
      resolution: proceed
      evidence: "workflow-health/en.md:134 accepts a digest whose trailing comment names the release tag; github-actions-best-practices/en.md:42-43 digest plus version comment"
    - kind: drift
      target: claude-shared spec/project/dockerfile-best-practices/en.md:46
      resolution: proceed
      evidence: "dockerfile-best-practices/en.md:46, :58 tag-pinned third-party actions; tracked in nolte/claude-shared#743, outside F-6"
    - kind: prior-art
      target: claude-shared spec/claude/skill-agent-catalog/en.md:120
      resolution: proceed
      evidence: "skill-agent-catalog/en.md:120 cites reusable-mkdocs.yaml@v1.1.19 descriptively, not as a pin rule"
    - kind: overlap
      target: F-3
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: unpinned-action-check.md:4 (ready); no zizmor match in .github/workflows or in claude-shared at dc53bab, so acceptance-3 states an enforcement that F-3 has yet to ship"
    - kind: overlap
      target: F-4
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: post-publish-metadata-rule.md:4 (ready); both edit github-actions-best-practices/{en,de}.md, Open Questions now at en.md:201-207; no shared criterion"
    - kind: drift
      target: F-6 site list and acceptance-3 line anchors
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: Open Questions at github-actions-best-practices/en.md:203, :206 (cited as :191, :194); workflow-health/en.md:74, :137 (cited :72, :134); project-structure/en.md:53, :150 (cited :52, :143); operations.md:88-93 (cited :74-79); workflow-health-triage/SKILL.md:78, :135, :148 (cited :76, :132, :145)"
    - kind: drift
      target: claude-shared spec/project/workflow-health/en.md:74
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: workflow-health/en.md:74, :137; project-structure/en.md:53, :150; branching-model/en.md:70, :80 now accept a release tag or a digest whose trailing comment names the tag"
    - kind: drift
      target: claude-shared spec/project/branching-model/en.md:80
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: branching-model/en.md:80 (criterion accepts a tag); workflow-health/en.md:72, :90, :92; none listed in F-6"
    - kind: drift
      target: claude-shared skills/project-structure-apply/examples/01-fresh-python-app-scaffolding.md:62
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: examples/01-fresh-python-app-scaffolding.md:62 (callers pinned to a tag); references/operations.md:96; workflow-health-triage/examples/02-stale-pin-portfolio-gap.md:3, :34, :38, :44"
    - kind: drift
      target: F-6 test hook acceptance-1
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: the pattern misses release-automation/en.md:40, project-structure/en.md:53, :150, workflow-health/en.md:74, :137, branching-model/en.md:70"
    - kind: prior-art
      target: claude-shared spec/project/dockerfile-best-practices/en.md:46
      resolution: proceed
      evidence: "re-run of 2026-12-25, feature-consistency-reviewer@1b18acc: dockerfile-best-practices/en.md:46, :58 (both workflow examples digest-pinned)"
---

## Description

In `nolte/claude-shared`, the spec corpus today requires or allows a bare tag for
`nolte/gh-plumbing` and own-organization `uses:` references, while F-3 makes
every such reference fail CI. F-6 changes each of those rules to one pin shape:
a full-length commit digest with a trailing comment naming the release tag. It
drops the own-org tag exemption in `github-actions-best-practices` §A, and
narrows the Open Question about workflow-scanning tools to the criteria that
stay unenforced.

The skills and agents that encode the old rule follow the spec: a repository
scaffolded or reviewed by them gets digest-pinned callers. A workflow author
reading any of these specs finds one consistent answer, and that answer passes
the shared `actionlint` check.

Known sites, re-read on 2026-11-15:

- `github-actions-best-practices/en.md`: `:42`, `:45`, `:48`, AC `:145`, `:146`, Open Questions `:191`, `:194`
- `release-automation/en.md`: `:40`, AC `:148`, `:149`
- `project-structure/en.md`: `:52`, AC `:143`
- `branching-model/en.md`: `:70`, `:71`
- `workflow-health/en.md`: `:72`, AC `:134` (drop the bare-tag alternative), wording `:13`, `:37`, `:87`, `:89`, `:90`, `:120`, `:136`
- `skills/project-structure-apply/references/operations.md:74-79` and `examples/02-claude-plugin-github-config.md:48-53`
- `skills/workflow-health-triage/SKILL.md:76`, `:132`, `:145` and `examples/02-stale-pin-portfolio-gap.md:14`, `:46`
- `agents/cicd-pipeline-reviewer.md:89`, `skills/cicd-pipeline-design/SKILL.md:84`, `:132`

## Acceptance criteria

- [x] **acceptance-1** No spec rule or acceptance criterion under `spec/project/` in `nolte/claude-shared` accepts a bare tag or a branch for a workflow `uses:` reference to `nolte/gh-plumbing` or another own-organization action or reusable workflow.
- [x] **acceptance-2** Every amended site requires a full-length commit digest with a trailing comment naming the release tag for those `uses:` references.
- [x] **acceptance-3** The own-org tag exemption in `github-actions-best-practices` §A is gone, Open Question `:191` is closed, and Open Question `:194` states that pinning is enforced by `zizmor` in the shared `actionlint` reusable while the other criteria stay unenforced.
- [x] **acceptance-4** The DE translation of every amended spec is structurally in sync with the EN source.
- [x] **acceptance-5** No skill or agent in `nolte/claude-shared` scaffolds, recommends, or accepts a bare-tag or branch `uses:` reference to `nolte/*`; `project-structure-apply` no longer falls back to `@develop`.

## Test hooks

- **acceptance-1**: in `nolte/claude-shared` at `e3a0643`, `git grep -nE "nolte/[A-Za-z0-9._-]+(/[^ @]*)?@" -- spec/project` and `git grep -nE "@(<tag>|v[0-9]|develop|main|master)\b|pinned to a (release )?tag|release tag or|bare tag" -- 'spec/project/*/en.md'`, every hit reviewed as a digest form, a prohibition, or a reference outside workflow `uses:`; passing
- **acceptance-2**: manual review of the amended rules and criteria in `branching-model`, `github-actions-best-practices`, `project-structure`, `release-automation`, and `workflow-health`, each reads "a full-length commit digest with a trailing comment naming the release tag"; passing
- **acceptance-3**: manual review of `github-actions-best-practices/en.md` §A and its Open Questions at `e3a0643`; passing
- **acceptance-4**: `tests/test_spec_translation_parity.py` in the `test` job of `nolte/claude-shared`, green on `e3a0643` in run 52104724718; passing
- **acceptance-5**: `git grep -nohE "nolte/gh-plumbing/[^ ]+@.*" -- skills agents plugins` at `e3a0643` shows digest forms only, plus a dry run of the release-workflow step of `project-structure-apply` on a scratch repository, checked with `zizmor` 1.33.1 under the flags of `reusable-actionlint.yaml`; passing

## Consistency notes

**Overlap with F-1, proceed.** Established:
`project/features/reusable-workflow-adoption.md:39-44` states the adoption
contract as a tag pin, and F-6 replaces the tag pin in the spec. F-1 is `done`
and anchors the mission's `verifies_via`, so superseding it would break the
mission and sprint 1 traceability, and merging into a terminal feature isn't
possible. Its contract survives in substance: a digest whose trailing comment
names the release tag still resolves to that published tag, which
`workflow-health/en.md:134` already accepts. F-1's wording stays as the
historical record of the contract at the time it was verified.

**Overlap with F-3, proceed.** Established:
`github-actions-best-practices/en.md:194` asks whether to adopt a
workflow-scanning tool for all of the spec's criteria. F-3, now on disk, adopts
`zizmor` for `unpinned-uses` only, so F-6 narrows that question to the
unenforced criteria rather than closing it (acceptance-3). The two features
live in different repositories and share no acceptance criterion; F-6 governs
the rule, F-3 its enforcement. The reviewer proposed `revisit-after` because
F-3 wasn't on disk yet; that condition has been met.

**Overlap with F-4, proceed.** Established: both edit
`github-actions-best-practices/{en,de}.md` in `nolte/claude-shared`. F-4 adds a
post-publish metadata rule; F-6 edits §A, the acceptance criteria `:145` and
`:146`, and the Open Questions. They share no acceptance-criterion subject.
Merging them would tie F-4, which the requirements mark as independent, to the
F-3 release schedule, so they stay separate and only their PR order needs
coordinating.

**Drift: further spec sites.** Established, re-read at the cited lines:
`workflow-health/en.md:72` (MUST pin to a release tag), `project-structure/en.md:52`
(SHOULD pin to a tag), `release-automation/en.md:148` (AC with `@<tag>`),
`github-actions-best-practices/en.md:146`, and `branching-model/en.md:71` were
missing from the first site list. They're in the list above. The reviewer
reports that DE line numbers mirror the EN ones for these files (unestablished
by this author; acceptance-4's drift check settles it). Resolution: proceed.

**Drift: scope of acceptance-1.** Reported by the reviewer:
`project-structure/en.md:137` (Renovate preset `#<tag>`), `taskfile/en.md:43`,
`portfolio-inherited-spec-layer/en.md:179`, and `release-automation/en.md:113`
pin own-org artefacts outside workflow `uses:`. F-3's audit doesn't check them,
so acceptance-1 and acceptance-2 are limited to workflow `uses:` references.
Resolution: proceed.

**Drift: skills and agents.** Established for
`skills/project-structure-apply/references/operations.md:74-79`, which scaffolds
callers at `@<tag>` and falls back to `@develop`. Reported by the reviewer for
`workflow-health-triage` (stale pin defined tag-to-tag) and for
`cicd-pipeline-reviewer` and `cicd-pipeline-design` (flag only third-party tags
and branch-pinned reusable workflows). Freshly scaffolded repositories would fail F-3's
check, so acceptance-5 covers them in this feature rather than a separate one.
Resolution: proceed.

**Drift: gh-plumbing consumer docs.** Established: a grep for
`nolte/gh-plumbing/...@(tag|develop)` matches 24 files under gh-plumbing's
`docs/`, including `docs/en/getting-started/index.md:47-52`, which recommends
`@develop`. That's gh-plumbing content, owned by F-3 acceptance-5. Resolution:
proceed.

**Drift: roadmap and requirements trace.** Established at review time: R-4
listed four features and the requirements stopped at R8. R-4 now carries a fifth
checklist bullet and the requirements carry strand E with R9. Resolution:
proceed.

**Prior art: the target pin shape exists.** Established:
`workflow-health/en.md:134` already accepts a digest whose trailing comment
names the release tag, and `github-actions-best-practices/en.md:42-43` asks for
digest plus version comment for third-party actions. F-6 extends that rule
rather than inventing one. Resolution: proceed.

**Side finding: tag-pinned examples in `dockerfile-best-practices`.**
Established: `dockerfile-best-practices/en.md:46` and `:58` reference
`docker/metadata-action@v6` and `docker/build-push-action@v7`. That already
violates §A for third-party actions and is outside F-6's own-org scope; tracked
in `nolte/claude-shared`#743. Resolution: proceed.

**Prior art: descriptive version citation.** Reported by the reviewer:
`spec/claude/skill-agent-catalog/en.md:120` cites `reusable-mkdocs.yaml@v1.1.19`
as a description, not a pin rule. No change needed. Resolution: proceed.

**Re-run of 2026-12-25 (the feature moves into sprint 4).** Every listed site
was re-read in `nolte/claude-shared` at `dc53bab`. No site is fixed, none is gone,
and none moved under `plugins/`. No specification mentions `zizmor`.

- **Overlap: F-3.** Established: F-3 and F-6 share no criterion, and no
  `zizmor` step exists yet in `reusable-actionlint.yaml`. `acceptance-3` has the
  Open Question state that `zizmor` enforces pinning. Resolution: proceed, on
  this rationale: inside sprint 4 the check of F-3 reaches `develop` before the
  specification change of F-6 merges, so the sentence is true when it lands, and
  both ship no later than the release that carries F-3. The paragraph of
  2026-11-15 on the ordering risk stands.
- **Overlap: F-4.** Established: both features edit
  `github-actions-best-practices/{en,de}.md` and share no criterion subject.
  Resolution: proceed, on the rationale of 2026-11-15; the two changes merge one
  after the other.
- **Drift: stale anchors.** Established: the Open Questions cited as `:191` and
  `:194` are at `:203` and `:206`; `workflow-health` moved to `:74` and `:137`,
  `project-structure` to `:53` and `:150`, `operations.md` to `:88-93`, and
  `workflow-health-triage/SKILL.md` to `:78`, `:135`, `:148`. `acceptance-3`
  names the two Open Questions by line; read it as the question on the own-org
  tag exemption and the question on scanner adoption. Resolution: proceed; the
  criterion keeps its wording.
- **Drift: the sites now accept a tag or a digest.** Established:
  `workflow-health/en.md:74`, `project-structure/en.md:53`, and
  `branching-model/en.md:70` accept a release tag or a digest whose comment names
  the tag. The notes of 2026-11-15 describe the older wording. A bare tag still
  passes, so the feature still applies; it removes the tag alternative instead of
  introducing the digest form. `release-automation/en.md:40` is tag-only.
- **Drift: sites the list doesn't name.** Established:
  `branching-model/en.md:80`, `workflow-health/en.md:72`, `:90`, `:92`,
  `project-structure-apply/examples/01-fresh-python-app-scaffolding.md:62`,
  `references/operations.md:96`, and
  `workflow-health-triage/examples/02-stale-pin-portfolio-gap.md:3`, `:34`,
  `:38`, `:44`. `acceptance-1` and `acceptance-5` cover them. Resolution:
  proceed.
- **Drift: the test hook of `acceptance-1`.** Established: its pattern was
  written for the older wording and misses six rules that still accept a tag.
  Resolution: proceed; the hook gets a wider pattern, reviewed by hand, when the
  feature starts.
- **Prior art: `dockerfile-best-practices`.** Established: both workflow
  examples at `:46` and `:58` are digest-pinned now, so the side finding of
  2026-11-15 is closed.
- Not checked in this run: the German mirror of
  `github-actions-best-practices`.

**Delivery check of 2026-12-27.** The change merged in `nolte/claude-shared` as
pull request 931, commit `e3a0643`. The statements about `nolte/claude-shared`
below were measured against that commit. The dry run used the skill text
exported from it and ran against `nolte/gh-plumbing` `v3.1.0` on a scratch
repository.

- **`acceptance-1` and `acceptance-2`.** Established: the first grep of the
  hook returns two lines, the criterion at `release-automation/{en,de}.md:148`
  in the digest form. The second returns 17 lines. Of those, the rules and
  criteria at `branching-model/en.md:70`, `:80`,
  `github-actions-best-practices/en.md:45`, `:145`, `project-structure/en.md:53`,
  `:150`, `release-automation/en.md:149`, and `workflow-health/en.md:74`, `:137`
  require the digest with the tag comment, and `workflow-health/en.md:72`
  forbids a branch. `release-automation/en.md:40`, read by hand, requires the
  same form. The other seven hits aren't own-organization workflow references:
  the Renovate preset at `project-structure/en.md:30`, `:144`, two third-party
  actions that `backstage-catalog-generation/en.md:182` and
  `dockerfile-best-practices/en.md:41` describe, and the words "release tag or"
  in `dependency-audit/en.md:33`, `error-tracking/en.md:49`, and
  `link-validation/en.md:72`. The pattern the hook carried until today returns
  only the two Renovate lines.
- **`acceptance-3`.** Established: `github-actions-best-practices/en.md` has no
  match for an exemption, the Open Question on the own-organization tag is gone,
  and the Open Question on scanners says `zizmor` enforces pinning from the
  release that ships the check, and that no linter enforces the other criteria.
- **`acceptance-4`.** Established: the `ci` run 52104724718 on `e3a0643` is
  green, and `tests/test_spec_translation_parity.py`,
  `tests/test_bundled_spec_copies.py`, and `tests/test_spec_action_pins.py` pass
  locally with 211 tests. The German rules were read by hand at the same lines
  as the English ones.
- **`acceptance-5`.** Established: every `nolte/gh-plumbing` workflow reference
  under `skills/`, `agents/`, and `plugins/` ends in a digest placeholder with a
  tag comment. In the dry run, the step resolved `v3.1.0` to
  `32b92a0aee7e4cb3da152e496bacb95402f911d7` and wrote four callers.
  `zizmor --offline --no-config --no-ignores --strict-collection` reports no
  `unpinned-uses` finding on them and one after a caller is changed to
  `@v3.1.0`. The skill names no branch fallback for these callers.
- **Outside this feature, found in the dry run.** The four reusable workflows
  declare a required `token` secret at `v3.1.0`, and the skill text names no
  secret, so the scaffolded callers don't start. The task collection step of the
  same skill still falls back to a commit of the `develop` branch of
  `nolte/taskfiles`; that reference isn't a workflow `uses:`.
- **Still open.** The ordering risk below holds until `nolte/claude-shared`
  publishes a release that contains `e3a0643`.

## Risks

- **Ordering.** F-6 has to be released in `nolte/claude-shared` no later than the
  gh-plumbing release that ships F-3; otherwise spec-conformant consumers and
  freshly scaffolded repositories fail CI with no spec to point them at.
- F-4 and F-6 edit the same spec files; their PRs must land in sequence to
  avoid conflicting Open Questions edits.
- The `workflow-health` wording sites talk about "tag bumps" throughout; leaving
  any of them unchanged reads as tag-pin doctrine even after the MUSTs move.

## References

- `project/requirements/release-archive-provenance.md` R9
- nolte/gh-plumbing#446, `nolte/claude-shared`#743
