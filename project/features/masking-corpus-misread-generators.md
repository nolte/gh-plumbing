---
id: F-9
title: Corpus generators for the known `nested_walk` misreads
status: ready
roadmap_item: R-6
sprint: 5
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
      evidence: "plan:35, :189, :201, :210-215, :294-297, :319, :479, :484 (eight places that name question 4 as open or need an edit once it is decided); roadmap.md:143 and :147-161 (no entry for this feature)"
    - kind: drift
      target: scripts/workflow_command_masking.py
      resolution: proceed
      evidence: "`git diff 455d96c 4495adf -- scripts/workflow_command_masking.py`: 20 added lines, the constant `ACTIONLINT_FINDINGS` and its `ALLOWED` entry, from aec67eb (#665); plan:11 and :31 name 455d96c as the baseline"
    - kind: drift
      target: spec/project/feature/en.md
      resolution: proceed
      evidence: "feature/en.md:64 (atomic criteria) against acceptance-6 (three statements in one read of the plan); :66 (user-visible) against acceptance-5"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "re-run of 2026-12-30, feature-consistency-reviewer@41d43b6: acceptance-3 ('the reference for steps 1 to 11') against plan:455 (each step adds the forms it reads differently to the corpus) and masking_corpus.py:435-442 (one random stream per seed)"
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

- [ ] **acceptance-1** For each of the five P1 seeds (548, 5501, 5502, 5731, 5901) at 20000 bodies, the corpus contains at least one substitution of each of five forms: `case` as its first command after an assignment, with an `esac` behind it; the same without an `esac`; `case` as its first command after a redirect; `case` as its first command whose `in` is followed directly by `esac)`; and a double-quoted backtick with `\"` inside.
- [ ] **acceptance-2** `python3 scripts/tests/masking_differential.py ends` over the five P1 seeds lists at least one generated text of each of the five forms among its differing ends.
- [ ] **acceptance-3** The plan's table under "Substitution ends against bash" carries the counts of that run (bodies, unique texts, substitutions, differing ends per class) in a column of its own, as the reference for step 1 and for every later step until one changes the corpus, beside the counts of 2026-12-25, which stay.
- [ ] **acceptance-4** The corpus run reports no accepted body that prints the value without a known gap and no body without an end, for seed 548 at 2000 bodies and for each of the five P1 seeds at 20000. A false accept the new forms uncover has an entry in `GAPS` named for its issue.
- [ ] **acceptance-5** `scripts/workflow_command_masking.py` equals its content at the comparison baseline the plan names (acceptance-7).
- [ ] **acceptance-6** The plan states question 4 as decided in each of five sections (Can an existing reader be promoted?; Substitution ends against bash; Step 0; Step 3; Open questions): `nested_walk` stays the base of the lexer, the generators for the known misreads come before step 1, and their fix stays in step 3, not before step 2. No sentence of the plan still says that the corpus generates none of these forms.
- [ ] **acceptance-7** The plan names as its comparison baseline a commit at which the guard equals the guard on `develop` when this feature is done, uses it in every instruction to compare against the baseline, and states what changed in the guard between `455d96c` and that commit. It keeps `455d96c`, named apart from the comparison baseline, as the commit its line numbers refer to.

## Test hooks

- **acceptance-1**: a test that searches the generated corpus for each form, anchored at the substitution's opener, in `scripts/tests/test_masking_differential.py` for a corpus size CI has time for, and a hand run of the same search over the five P1 seeds at 20000 bodies, result in the pull request; pending
- **acceptance-2**: hand run of `python3 scripts/tests/masking_differential.py ends` over the five P1 seeds, the listed texts read against the five forms; pending
- **acceptance-3**: manual read of the plan's table under "Substitution ends against bash" against the output of that run; pending
- **acceptance-4**: `scripts/tests/test_workflow_command_masking_bash.py` (seed 548, 2000 bodies) and a hand run of `python3 scripts/tests/masking_corpus.py --seed <n> --count 20000` for each P1 seed, exit status 0; pending
- **acceptance-5**: `git diff <baseline> -- scripts/workflow_command_masking.py` prints nothing, with the baseline of acceptance-7; pending
- **acceptance-6**: manual read of the plan at the five named sections against the decision of 2026-12-30 on nolte/gh-plumbing#641, and a search of the plan for the old statement; pending
- **acceptance-7**: `git diff <baseline> origin/develop -- scripts/workflow_command_masking.py` prints nothing; manual read of the plan's baseline paragraph, and of every other place that names `455d96c`, against `git log 455d96c..<baseline> -- scripts/workflow_command_masking.py`; pending

## Consistency notes

Reviewed on 2026-12-30 (`feature-consistency-reviewer@4495adf`) as the first of
two features that follow step 0 of the plan. No duplication, and no overlap
with the sibling draft F-10. The reviewer read a draft with five criteria; the
wording above follows its findings and those of an independent review of the
pull request at `46a28c7`. The result wasn't reviewed again.

**The decision this feature records.** Decided by the operator on 2026-12-30, in
the session that decomposed this feature: `nested_walk` stays the base of the
lexer; the corpus generators for the known misreads move before step 1; the fix
of the misreads stays in step 3. Established: the decision is posted on
nolte/gh-plumbing#641 (issuecomment-8216477720, 2026-12-30).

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
Established: today's corpus contains none of the five forms at those positions.
The review of the pull request searched the five P1 seeds at 20000 bodies and
found none, and `ends` over the same bodies reports 5 differing ends, all of
the known class of an argument `case` after a reserved word. Resolution:
proceed.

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

**Drift: the decision touches eight places of the plan.** Established: lines
35, 210–215 and 484 leave question 4 open; lines 189, 201, 294–297, 319 and 479
need an edit because of the decision or the new generators. acceptance-6 and its hook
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
reworded for it. The added lines also shift every line number of the plan after
line 2450 (`nested_walk` is 4521 there and 4541 now), so acceptance-7 keeps
`455d96c` as the commit the line numbers refer to instead of moving them all.
Resolution: proceed.

**Drift: grouped criteria.** Established: acceptance-6 holds three statements
in one read of the plan, as F-8 acceptance-2 did, and acceptance-5 is a scope
boundary, not a behaviour. The hooks use a colon and a semicolon where the spec
shows em dashes, as F-7 and F-8 do, because Vale refuses the dashes.
Resolution: proceed.

**2026-12-30, re-run of the check (`feature-consistency-reviewer@41d43b6`).** The
feature moves into sprint 5, and the wording that the notes above mark as not
reviewed again is now reviewed. No new overlap or duplication. The roadmap has
an entry for this feature since the same change, so the note above that says it
has none describes the state before.

**Drift: the new counts don't last until step 11.** Established: each step of
the plan adds the forms it reads differently to the corpus (plan, line 455),
and a new generator changes every body of every seed
(`masking_corpus.py:435-442`). acceptance-3 now calls the column the reference
for step 1 and for later steps until one changes the corpus. Resolution:
proceed.

## Risks

- A generator may uncover a body that bash prints and the guard accepts. The
  guard's readers can't change in this feature, so that needs an issue and a
  `GAPS` entry, or it stops the feature.
- Three of the five forms as written (`$(x=1 case y in a) :;; esac)`, the
  redirect form and `$(case x in esac) echo;; esac)`) are syntax errors in
  bash, which prints nothing from them; `ends` still reads them through its
  probe. The form without `esac`, the backtick form and a bare
  `$(case x in esac)` run and can print, so they can trigger the first risk.
- Generating and searching the 100000 bodies of the five P1 seeds took about
  40 s in the review, more than the corpus test module's 30 s ceiling. CI
  therefore searches a smaller corpus, in which a rare form may not occur.
- The hand run of acceptance-4 is slow: five seeds in parallel at 20000 bodies
  didn't finish within 550 s in the review. Whether the criterion holds on
  today's corpus isn't measured.
- More misread classes may exist. Nobody has searched for them systematically,
  and a corpus can't count a form it doesn't generate.
- Moving the baseline changes what every later step compares against. If
  another commit touches the guard before the lexer core starts, the baseline
  moves again.

## References

- `project/plans/masking-guard-shared-lexer.md`, sections Substitution ends against bash, Step 3 and Open questions
- nolte/gh-plumbing#641
- F-8, `project/features/masking-lexer-plan-gaps.md`
