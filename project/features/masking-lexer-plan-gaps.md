---
id: F-8
title: Plan gaps closed before the lexer core of the masking guard
status: done
roadmap_item: R-6
sprint: 3
created: 2026-12-24
ended: 2026-12-25
verifies_sprint_value: null
consistency_check:
  performed_at: 2026-12-24
  agent_version: feature-consistency-reviewer@8074950
  findings:
    - kind: drift
      target: F-7
      resolution: proceed
      evidence: "the reviewed draft said the bash check 'uses the tool of F-7', while F-7 names only P1 to P4; plan:381"
    - kind: drift
      target: scripts/tests/masking_corpus.py
      resolution: proceed
      evidence: "masking_corpus.py:22-29 (a gap is a false accept); test_workflow_command_masking_bash.py:106-110 (a gap must print in bash and be accepted); plan:136, :354"
    - kind: drift
      target: spec/project/feature/en.md
      resolution: proceed
      evidence: "feature/en.md:64 (atomic criteria); acceptance-2 holds three decisions, acceptance-3 a commit and its anchors"
    - kind: prior-art
      target: project/requirements/masking-guard-reads-as-bash.md
      resolution: proceed
      evidence: "masking-guard-reads-as-bash.md:20 (one shell lexer out of scope there), :36 (R5, the hand-run differential)"
    - kind: prior-art
      target: scripts/tests/masking_differential.py
      resolution: proceed
      evidence: "re-run of 2026-12-24, feature-consistency-reviewer@bf16b82: masking_differential.py:23-25 and :709 (`order` takes one guard and no --old); :336-340 (texts_of); :197-205 (nested_walk returns stacks, not span ends); masking_corpus.py:11-12 (the oracle only tells whether the value is printed)"
    - kind: drift
      target: scripts/tests/masking_differential.py
      resolution: proceed
      evidence: "re-run of 2026-12-24, feature-consistency-reviewer@bf16b82: masking_differential.py:356-365 (P1 compares one reader across two guards); plan:136 (the `case` text is nested_walk against substitutions inside one guard), so the search of acceptance-5 needs the command of acceptance-4"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "re-run of 2026-12-24, feature-consistency-reviewer@bf16b82: masking_differential.py:35-38 and :675-677 (a guard that imports a module beside it is refused); plan:150 and :234 (step 1 doesn't say which file holds `lex`)"
    - kind: prior-art
      target: .github/workflows/reusable-python-coverage.yaml
      resolution: proceed
      evidence: "re-run of 2026-12-24, feature-consistency-reviewer@bf16b82: reusable-python-coverage.yaml:39-45 (fail-under defaults to 0, which disables the gate); build-static-tests.yaml:199-205 (the caller sets none); plan:384 (open question 7 assumes a threshold)"
    - kind: drift
      target: spec/project/feature/en.md
      resolution: proceed
      evidence: "re-run of 2026-12-24, feature-consistency-reviewer@bf16b82: feature/en.md:64 (atomic criteria) against acceptance-2 (three decisions) and acceptance-5 (an either/or); feature/en.md:57 (hook format) against the colon and semicolon form used here"
---

## Description

The migration plan `project/plans/masking-guard-shared-lexer.md` leaves gaps
that block its step 1, the lexer core. This feature closes them, so the
maintainer starts step 1 from a plan that names every reader's fate, the
baseline every step compares against, and how far `nested_walk` is from bash
before it becomes the lexer.

The plan was written at `471c3d3`. The guard has changed once since, in
`455d96c` (#648), so the plan's line anchors move to the baseline commit. The
check against bash is a command this feature adds to the tool of F-7,
`scripts/tests/masking_differential.py`; its result is a section in the plan.
The plan's sentence that step 0 assigns the readers "in that pull request"
changes with it, because step 0 is now two features.

## Acceptance criteria

- [x] **acceptance-1** The plan gives every reader listed under "Not yet assigned to a step" either a step or a reason to stay as it is.
- [x] **acceptance-2** The plan states as decided: a body refused before, accepted now and silent in bash fails a step unless its class is accepted in that step's pull request; criterion 2 of #641 covers shell readers only; the differential is run by hand against a pinned baseline, with no result baseline in CI.
- [x] **acceptance-3** The plan names the baseline commit that every step compares against, and its line anchors hold at that commit.
- [x] **acceptance-4** For every corpus text of the P1 seeds, the plan's result section lists the substitutions that `nested_walk` and bash end at different offsets, with the probe that made bash's end observable.
- [x] **acceptance-5** The text on which `nested_walk` takes an argument `case` after `\>` for a compound is pinned as a test text, or the plan records that seeds 548, 1, 2 and 3 at 2000 bodies each, the seeds of its own measurement, were searched without finding it.
- [x] **acceptance-6** The plan states the coverage threshold that applies to new code in `scripts/`, closing its open question 7.

## Test hooks

- **acceptance-1**: manual read of the plan's inventory against its steps, the section "Readers the steps didn't name" gives each of the 22 readers a step or a reason, as proposals; passing
- **acceptance-2**: manual read of the plan's "Open questions" section against nolte/gh-plumbing#641, comment of 2026-12-24, open questions 1, 3 and 5 are marked decided; passing
- **acceptance-3**: `git show <baseline>:scripts/workflow_command_masking.py` at a sample of the plan's anchors, baseline `455d96c`; eight anchors sampled on 2026-12-25, all hold; passing
- **acceptance-4**: hand run of the span-end command this feature adds to `scripts/tests/masking_differential.py`, result table in the plan, `ends` over the five P1 seeds at 20000 bodies, 141457 substitutions, 5 differ; table and probe under "Substitution ends against bash"; passing
- **acceptance-5**: the pinned text in `scripts/tests/test_masking_differential.py`, or the plan's record of the search, found in seed 548 and pinned; passing
- **acceptance-6**: manual read of the plan against `fail-under` in `.github/workflows/reusable-python-coverage.yaml` and its caller in `build-static-tests.yaml`, open question 7 is closed with no threshold in force; passing

## Consistency notes

Reviewed on 2026-12-24 as the second half of a split of step 0. No overlap and
no duplication with F-1 to F-7.

**Drift: the bash check had no owner.** Established: the reviewed draft said
the check "uses the tool of F-7" and F-7's criteria name only P1 to P4, so F-7
could finish without the command. Changed after the review: the description and
the hook for acceptance-4 now say this feature adds the command. That wording
wasn't reviewed again. Resolution: proceed.

**Drift: the lost text isn't a corpus gap.** Established: a gap entry in
`masking_corpus.py` must be a body bash prints and the guard accepts
(22–29; `test_workflow_command_masking_bash.py:106-110`), and the `case` text is
a difference between two readers. Changed after the review: acceptance-5 and its
hook now ask for a pinned test text, not a gap entry. That wording wasn't
reviewed again. Resolution: proceed.

**Drift: two criteria hold more than one check.** Established: acceptance-2
holds the three decisions and acceptance-3 the commit and its anchors. They stay
together because each is one read of the plan. Resolution: proceed.

**Prior art: the requirement file of #640.** Established:
`project/requirements/masking-guard-reads-as-bash.md:20` puts the shared lexer
out of its scope, and R5 (36) is the hand-run differential that acceptance-2
keeps as the practice. Resolution: proceed.

Established with git, not by the reviewer: between `471c3d3` and `8074950`, only
`455d96c` touched `scripts/workflow_command_masking.py` or
`scripts/tests/masking_corpus.py`.

**2026-12-24, re-run of the check (`feature-consistency-reviewer@bf16b82`).**
The wordings that the notes above mark as not reviewed again are now reviewed,
against the tool of F-7 as it landed in #656. No overlap and no duplication
with F-1 to F-7.

**Prior art: the tool fits the new command.** Established: `order` already
takes one guard and no `--old` (`masking_differential.py:23-25`, 709), and
`texts_of` (336–340) yields every corpus text. New code all the same: a probe
that makes bash's end of a substitution observable, and the end offsets of
`nested_walk`, which returns stacks and counts (197–205). The command has to
leave out this repository's bodies, which never go to bash. Resolution: proceed.

**Drift: acceptance-5 depends on acceptance-4.** Established: P1 compares one
reader across two guards (356–365), and the `case` text is a difference between
`nested_walk` and `substitutions` inside one guard (plan, line 136). No command
of the tool as built can search for it; the search uses the span-end command of
acceptance-4. Resolution: proceed, with that order.

**Drift: the lexer has to stay in the guard's file.** Established: the tool
refuses a guard that imports a module beside it (35–38, 675–677), and the plan
doesn't say which file holds `lex` (lines 150 and 234). The plan gets that
sentence under step 1 as part of acceptance-1. Resolution: proceed.

**Prior art: no coverage threshold is in force.** Established:
`reusable-python-coverage.yaml:39-45` defaults `fail-under` to 0, which turns
the gate off, and `build-static-tests.yaml:199-205` sets none. The plan's open
question 7 assumes a threshold; acceptance-6 corrects that premise. Resolution:
proceed.

**Drift: grouped criteria and hook format.** Established: same as the first
run; acceptance-5 is an either/or and stays one check. Resolution: proceed.

Established with git, not by the reviewer:
`git diff 455d96c bf16b82 -- scripts/workflow_command_masking.py` is empty, so
the guard still equals `455d96c`; #656 changed `scripts/tests/masking_corpus.py`
by 14 lines.

## Risks

- The bash check runs bash once per substitution over five seeds of 20000 bodies
  each. The plan doesn't size that run; it may need a sample.
- Bash doesn't report where a substitution ends, so acceptance-4 depends on a
  probe that makes the end observable. No such probe exists yet.
- The check against bash may show `nested_walk` wrong often enough that
  promoting it isn't the right base. That reopens the plan's first design
  decision before step 1.
- The `case` text was seen once in 16429 texts and wasn't kept; the search may
  not find it again. It came from seeds 548, 1, 2 and 3, of which only 548 is
  among the P1 seeds.
- The exact spellings of the last two rows of the plan's forms table (its open
  question 2) stay open. No criterion here covers them; they matter for the
  fourth acceptance criterion of #641, not for step 1.

## References

- `project/plans/masking-guard-shared-lexer.md`, "Not yet assigned to a step" and "Open questions"
- nolte/gh-plumbing#641, comment of 2026-12-24 with the operator's decisions
