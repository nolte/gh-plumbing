---
id: F-9
title: Corpus generators for the known `nested_walk` misreads
status: draft
roadmap_item: R-6
sprint: null
created: 2026-12-30
ended: null
verifies_sprint_value: null
consistency_check:
  performed_at: 2026-12-30
  agent_version: feature-consistency-reviewer@4495adf
  findings:
    - kind: overlap
      target: F-8
      resolution: proceed
      evidence: "masking-lexer-plan-gaps.md:72 and :81 (F-8 acceptance-4: `ends` over the five P1 seeds, table in the plan) against acceptance-2 and acceptance-3 here; plan:162-175"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "masking_corpus.py:242-249 and :435-442 (one random stream per seed) against plan:128, :162-175, :181-187 and test_masking_differential.py:296-301: a new generator changes every body of every seed"
    - kind: drift
      target: scripts/tests/masking_corpus.py
      resolution: proceed
      evidence: "masking_corpus.py:22-29 and :71-83 (a Gap is a false accept named `#<issue>-` or `doc-`, with no reason field); test_workflow_command_masking_bash.py:106-129"
    - kind: prior-art
      target: scripts/tests/test_workflow_command_masking_bash.py
      resolution: proceed
      evidence: "test_workflow_command_masking_bash.py:38-39 (seed 548, 2000 bodies), :61-66 (no unexplained false accept), :19-20 (30 s ceiling)"
    - kind: drift
      target: scripts/tests/masking_corpus.py
      resolution: proceed
      evidence: "masking_corpus.py:192-195, :259-262, :277-279 (today's grammar can draw `> f case` and `in esac)` as arguments inside a substitution); plan:177 (the walk reads those correctly)"
    - kind: prior-art
      target: scripts/tests/test_masking_differential.py
      resolution: proceed
      evidence: "test_masking_differential.py:304-320 (the five forms and the corpus class pinned as literal texts), :296-299 and :307 (comments that describe the corpus before this feature), :3-9 (module run time)"
    - kind: drift
      target: scripts/tests/masking_differential.py
      resolution: proceed
      evidence: "masking_differential.py:648-651 and :795 (`ends` reports four classes, none per form)"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "plan:35, :189, :201, :210-215, :294-297, :319, :479, :484 (question 4 named as open in eight places); roadmap.md:143 and :147-161 (no entry for this feature)"
    - kind: drift
      target: scripts/workflow_command_masking.py
      resolution: proceed
      evidence: "`git diff 455d96c 4495adf -- scripts/workflow_command_masking.py`: 20 added lines, all in `ALLOWED` (`ACTIONLINT_FINDINGS` and its entry), from aec67eb (#665); plan:11 and :31 name 455d96c as the baseline"
    - kind: drift
      target: spec/project/feature/en.md
      resolution: proceed
      evidence: "feature/en.md:64 (atomic criteria) against acceptance-6 (three statements in one read of the plan); :66 (user-visible) against acceptance-5"
---

## Description

The migration of the masking guard onto one shell lexer (R-6, nolte/gh-plumbing#641)
promotes `nested_walk` to that lexer. A check against bash found forms that
`nested_walk` ends at another offset than bash does, and the differential corpus
generates none of them where the walk misreads them: `case` as the first word of
a command after an assignment or a redirect, an `esac` right after the `in` of a
`case`, and `\"` inside a double-quoted backtick. P1 and P2 of the migration run
over that corpus, so until it generates these forms, a step shows what it does
to them only on the texts pinned in `scripts/tests/test_masking_differential.py`.

This feature adds the generators to `scripts/tests/masking_corpus.py` before the
lexer core is written. From step 1 on, P1 and P2 then cover these forms, and
`ends` lists the known misreads from generated texts. The new generators change
the bodies of every seed, so the counts the plan recorded on 2026-12-25 stay as
the record of the corpus before this feature. The guard's readers don't change,
and the misreads themselves are fixed in step 3 of the plan, as before.

It also brings the plan up to date in two points. The operator decided on
2026-12-30 that `nested_walk` stays the base of the lexer, with the generators
moved before step 1. And the guard no longer equals the plan's baseline
`455d96c`: `aec67eb` (#665) added an `ALLOWED` entry, so the plan names the
commit every later step compares against anew.

## Acceptance criteria

- [ ] **acceptance-1** For each of the five P1 seeds (548, 5501, 5502, 5731, 5901) at 20000 bodies, the corpus contains at least one substitution of each of five forms: `case` as its first command after an assignment, with an `esac` behind it; the same without an `esac`; `case` as its first command after a redirect; a `case` whose `in` is followed directly by `esac)`; and a double-quoted backtick with `\"` inside.
- [ ] **acceptance-2** `python3 scripts/tests/masking_differential.py ends` over the five P1 seeds lists at least one generated text of each of the five forms among its differing ends.
- [ ] **acceptance-3** The plan's table under "Substitution ends against bash" carries the counts of that run (bodies, unique texts, substitutions, differing ends per class) in a column of its own, as the reference for steps 1 to 11, beside the counts of 2026-12-25, which stay.
- [ ] **acceptance-4** The corpus run reports no accepted body that prints the value without a known gap and no body without an end, for seed 548 at 2000 bodies and for each of the five P1 seeds at 20000. A false accept the new forms uncover has an entry in `GAPS` named for its issue.
- [ ] **acceptance-5** No function of `scripts/workflow_command_masking.py` differs from its text at the baseline commit the plan names.
- [ ] **acceptance-6** The plan states question 4 as decided in each of five sections (Can an existing reader be promoted?; Substitution ends against bash; Step 0; Step 3; Open questions): `nested_walk` stays the base of the lexer, the generators for the known misreads come before step 1, and their fix stays in step 3, not before step 2.
- [ ] **acceptance-7** The plan names as its baseline a commit at which the guard equals the guard on `develop` when this feature starts, and states what changed in the guard between `455d96c` and that commit.

## Test hooks

- **acceptance-1**: a test that searches `corpus.corpus(seed, 20000)` of each P1 seed for each form, anchored at the substitution's opener, beside the other corpus properties in `scripts/tests/test_workflow_command_masking_bash.py` or in `scripts/tests/test_masking_differential.py`, with its measured run time in the module docstring; pending
- **acceptance-2**: hand run of `python3 scripts/tests/masking_differential.py ends` over the five P1 seeds, the listed texts read against the five forms; pending
- **acceptance-3**: manual read of the plan's table under "Substitution ends against bash" against the output of that run; pending
- **acceptance-4**: `scripts/tests/test_workflow_command_masking_bash.py` (seed 548, 2000 bodies) and a hand run of `python3 scripts/tests/masking_corpus.py --seed <n> --count 20000` for each P1 seed, exit status 0; pending
- **acceptance-5**: `git diff <baseline> -- scripts/workflow_command_masking.py` prints nothing, with the baseline of acceptance-7; pending
- **acceptance-6**: manual read of the plan at the five named sections against the decision of 2026-12-30 recorded below; pending
- **acceptance-7**: `git diff <baseline> origin/develop -- scripts/workflow_command_masking.py` prints nothing; manual read of the plan's baseline paragraph against `git log 455d96c..<baseline> -- scripts/workflow_command_masking.py`; pending

## Consistency notes

Reviewed on 2026-12-30 (`feature-consistency-reviewer@4495adf`) as the first of
two features that follow step 0 of the plan. No duplication, and no overlap
with the sibling draft F-10. The reviewer read a draft with five criteria; the
wording above follows its findings and wasn't reviewed again.

**The decision this feature records.** Decided by the operator on 2026-12-30, in
the session that decomposed this feature: `nested_walk` stays the base of the
lexer; the corpus generators for the known misreads move before step 1; the fix
of the misreads stays in step 3. Unestablished: that the decision is posted on
nolte/gh-plumbing#641; no comment was posted when this file was written, and
reading the issue's comments settles it.

**Overlap: F-8 measured the same thing.** Established: F-8 acceptance-4 and its
hook (`masking-lexer-plan-gaps.md:72`, `:81`) run the same command over the same
seeds into the same table (plan, lines 162–175). It isn't redundant. F-8
measured the corpus as it stood on 2026-12-25, which generates none of the
hand-found forms, and its result (141457 substitutions, 5 differing) stays in
the plan as that dated record. This feature changes the corpus and measures
again, in a column of its own, and that column is the reference for steps 1 to
11. F-8 is done and none of its criteria is reopened. Resolution: proceed.

**Drift: the recorded counts stop being reproducible.** Established:
`Grammar` draws everything from one `random.Random(seed)`
(`masking_corpus.py:237-249`, `:435-442`), so a new branch or a longer tuple
changes every body of every seed. The plan's counts (lines 128, 162–175,
181–185), its search command (line 187) and the comment at
`test_masking_differential.py:296-299` then describe the corpus before this
feature. The description and acceptance-3 now say the old counts stay as a
record. Resolution: proceed.

**Drift: a gap has no reason field.** Established: a `Gap` is a known false
accept with `name`, `example`, `pattern`, `neutral`, `after` and `prints`
(`masking_corpus.py:71-83`), named `#<issue>-` or `doc-` (22–24). A `doc-` gap
needs an entry in the guard's docstring, which acceptance-5 rules out, so
acceptance-4 asks for a gap named for its issue. Resolution: proceed.

**Prior art: the corpus test holds the invariant already.** Established:
`test_no_generated_body_prints_a_value_the_guard_accepts`
(`test_workflow_command_masking_bash.py:61-66`) covers seed 548 at 2000 bodies
(38–39). A rare generator may not occur there, so the hook of acceptance-4 adds
a hand run per P1 seed. Resolution: proceed.

**Drift: the forms have to be named by position.** Established: today's grammar
mixes words and redirects in any order (`masking_corpus.py:259-262`) inside
`x=$(…)` and `: $(…)` (277–279), so it can already draw `> f case` or `in esac)`
as arguments, where the walk reads correctly (plan, line 177). A search by text
would pass without a new generator; acceptance-1 now names the position.
Unestablished: that today's corpus contains none of the five forms at those
positions. That was read from the grammar, not measured; a search anchored at
the opener over the five seeds settles it. Resolution: proceed.

**Prior art: the pinned misread tests.** Established:
`test_ends_reports_the_known_misreads` (`test_masking_differential.py:304-320`)
pins the five forms and the corpus class as literal texts, doesn't read the
corpus and stays green with new generators. The comments at 296–299 and 307
say the corpus doesn't generate these forms and need rewording with this
feature. Resolution: proceed.

**Drift: `ends` reports no class per form.** Established: its table has four
classes (`masking_differential.py:648-651`); three of the forms share the
class where bash ends earlier. acceptance-2 therefore asks for listed texts, not classes.
Resolution: proceed.

**Drift: question 4 stands in eight places of the plan.** Established: lines
35, 189, 201, 210–215, 294–297, 319, 479 and 484. acceptance-6 and its hook
name the five sections. The feature list of R-6 in the roadmap
(`roadmap.md:147-161`) has no entry for this feature and line 143 says "twelve
steps"; that belongs to the roadmap skills, not to this file. Resolution:
proceed.

**Drift: the guard no longer equals the baseline.** Established with git, not
by the reviewer: `git diff 455d96c 4495adf -- scripts/workflow_command_masking.py`
shows 20 added lines, `ACTIONLINT_FINDINGS` and its `ALLOWED` entry for
`reusable-actionlint.yaml`, from `aec67eb` (#665); `git log 455d96c..4495adf`
names no other commit on that file. No reader changed. The draft's criterion
"equals its content at `455d96c`" would have failed on the day it was written,
and P3 against `455d96c` audits with the old guard's own `ALLOWED`
(`masking_differential.py:510`). acceptance-7 was added and acceptance-5
reworded for it. Resolution: proceed.

**Drift: grouped criteria.** Established: acceptance-6 holds three statements
in one read of the plan, as F-8 acceptance-2 did, and acceptance-5 is a scope
boundary, not a behaviour. Resolution: proceed.

## Risks

- A generator may uncover a body that bash prints and the guard accepts. The
  guard's readers can't change in this feature, so that needs an issue and a
  `GAPS` entry, or it stops the feature.
- The hand-found forms as written are syntax errors as whole bodies
  (`$(x=1 case y in a) :;; esac)`), so bash prints nothing from them; `ends`
  still reads them through its probe. Only forms such as
  `: $(y=1 case z in a); echo "$VALUE"` reach the oracle.
- The run time of a search over 100000 generated bodies in CI isn't measured;
  the corpus test module has a 30 s ceiling.
- More misread classes may exist. Nobody has searched for them systematically,
  and a corpus can't count a form it doesn't generate.
- Moving the baseline changes what every later step compares against. If
  another commit touches the guard before the lexer core starts, the baseline
  moves again.

## References

- `project/plans/masking-guard-shared-lexer.md`, sections Substitution ends against bash, Step 3 and Open questions
- nolte/gh-plumbing#641
- F-8, `project/features/masking-lexer-plan-gaps.md`
