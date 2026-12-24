---
id: F-8
title: Plan gaps closed before the lexer core of the masking guard
status: draft
roadmap_item: R-6
sprint: null
created: 2026-12-24
ended: null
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

- [ ] **acceptance-1** The plan gives every reader listed under "Not yet assigned to a step" either a step or a reason to stay as it is.
- [ ] **acceptance-2** The plan states as decided: a body refused before, accepted now and silent in bash fails a step unless its class is accepted in that step's pull request; criterion 2 of #641 covers shell readers only; the differential is run by hand against a pinned baseline, with no result baseline in CI.
- [ ] **acceptance-3** The plan names the baseline commit that every step compares against, and its line anchors hold at that commit.
- [ ] **acceptance-4** For every corpus text of the P1 seeds, the plan's result section lists the substitutions that `nested_walk` and bash end at different offsets, with the probe that made bash's end observable.
- [ ] **acceptance-5** The text on which `nested_walk` takes an argument `case` after `\>` for a compound is pinned as a test text, or the plan records that seeds 548, 1, 2 and 3 at 2000 bodies each, the seeds of its own measurement, were searched without finding it.
- [ ] **acceptance-6** The plan states the coverage threshold that applies to new code in `scripts/`, closing its open question 7.

## Test hooks

- **acceptance-1**: manual read of the plan's inventory against its steps; pending
- **acceptance-2**: manual read of the plan's "Open questions" section against nolte/gh-plumbing#641, comment of 2026-12-24; pending
- **acceptance-3**: `git show <baseline>:scripts/workflow_command_masking.py` at a sample of the plan's anchors; pending
- **acceptance-4**: hand run of the span-end command this feature adds to `scripts/tests/masking_differential.py`, result table in the plan; pending
- **acceptance-5**: the pinned text in `scripts/tests/test_masking_differential.py`, or the plan's record of the search; pending
- **acceptance-6**: manual read of the plan against `fail-under` in `.github/workflows/reusable-python-coverage.yaml` and its caller in `build-static-tests.yaml`; pending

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
