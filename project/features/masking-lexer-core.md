---
id: F-10
title: Lexer core of the masking guard
status: ready
roadmap_item: R-6
sprint: 5
created: 2026-12-30
ended: null
verifies_sprint_value: acceptance-3
consistency_check:
  performed_at: 2026-12-30
  agent_version: feature-consistency-reviewer@4495adf
  findings:
    - kind: drift
      target: scripts/workflow_command_masking.py
      resolution: revisit-after F-9 acceptance-7
      evidence: "`git diff 455d96c 4495adf -- scripts/workflow_command_masking.py`: 20 added lines, the constant `ACTIONLINT_FINDINGS` and its `ALLOWED` entry, from aec67eb (#665); masking_differential.py:510 (P3 audits with each guard's own `ALLOWED`); plan:11 and :31"
    - kind: drift
      target: scripts/tests/masking_differential.py
      resolution: proceed
      evidence: "masking_differential.py:256-329 (`READERS` has no `ansi_quotes_marked`), :197 (`STACKS` has no `HEREDOC_CONTEXT`) against guard:5140 and :5277; :270-271, :219-221; :34-36 (a step adds the calls its readers need)"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "plan:49, :258, :306 (the two `escaped` readings and the stop condition) against guard:4680-4685; plan:255 (`((` re-read as a subshell pinned by a test); plan:266 (look-aheads tested explicitly); plan:268 (wall-clock tests as a second line); plan:473, :475 (stop conditions)"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "the draft's acceptance-6 against plan:303 ('No other consumer'); guard:4544-4545 (`escaped` and `spaces` are list parameters of `nested_walk`); guard:4895 (`ansi_quotes_marked` returns a text)"
    - kind: drift
      target: scripts/tests/masking_differential.py
      resolution: proceed
      evidence: "masking_differential.py:883-886 (commands p1, p2, p3, p4, order, ends; none times anything); plan:287 (P5); the `_linear_time` tests in test_workflow_command_masking.py assert absolute bounds on one guard"
    - kind: drift
      target: F-9
      resolution: proceed
      evidence: "plan:484 (question 4 still listed as open) against this description; F-9 acceptance-6 (records the decision) and acceptance-7 (re-pins the baseline)"
    - kind: prior-art
      target: F-7
      resolution: proceed
      evidence: "masking_differential.py:883-900 (p1 to p4 take `--old`; p1 and p2 default to the five seeds at 20000, :82-83; p1 adds the repository's bodies, :923-925); :836-857 (one file per guard)"
    - kind: prior-art
      target: scripts/workflow_command_masking.py
      resolution: proceed
      evidence: "guard:4541 (`nested_walk`), :4820-4824 and :4827-4831 (two one-line calls of it), :4895-4909 (`ansi_quotes_marked` calls it with `escaped`); no `lex` or `Lexed` in the file"
    - kind: drift
      target: spec/project/feature/en.md
      resolution: proceed
      evidence: "feature/en.md:64 (atomic criteria) against acceptance-3 (P2, P3, P4), acceptance-4 (two invariants), acceptance-5 (two bounds), acceptance-6 (two checks)"
    - kind: drift
      target: scripts/workflow_command_masking.py
      resolution: proceed
      evidence: "re-run of 2026-12-30, feature-consistency-reviewer@41d43b6: acceptance-4 against acceptance-2 and guard:4718-4731 (`$((` is read as arithmetic and becomes `(` at its single `)`); plan:51, :255, :267"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "re-run of 2026-12-30, feature-consistency-reviewer@41d43b6: plan:255 (a `((` that turns out to be a subshell gets the kind it ends with) against the prefix invariant of acceptance-4 and guard:4718-4727"
    - kind: drift
      target: scripts/tests/masking_corpus.py
      resolution: proceed
      evidence: "re-run of 2026-12-30, feature-consistency-reviewer@41d43b6: acceptance-2 (both readings of `$$'`) against plan:455 (`$$'` isn't generated) and masking_corpus.py:192-235 (no `$$` in the grammar)"
    - kind: drift
      target: scripts/tests/masking_differential.py
      resolution: proceed
      evidence: "re-run of 2026-12-30, feature-consistency-reviewer@41d43b6: masking_differential.py:679-702 (`Trace` needs a checkpoint saved by `nested_walk` at every step); test_masking_differential.py:351-352; guard:4664-4666"
---

## Description

Step 1 of the migration of the masking guard onto one shell lexer (R-6,
nolte/gh-plumbing#641; `project/plans/masking-guard-shared-lexer.md`, "Step 1.
Lexer core"). `scripts/workflow_command_masking.py` gains `lex(text, entry)` and
its result `Lexed`, which hold the quote, comment and substitution boundaries of
a text once, here-document text included. `nested_walk`,
`nested_arithmetic_walk`, `nested_quote_walk` and `ansi_quotes_marked` become
views of that result, and so do the `escaped` and `spaces` lists that
`nested_walk` fills.

For the maintainer nothing changes in what the guard refuses: this step moves
no other reader and is meant to change no verdict. That holds only if both
readings `nested_walk` has of `$$'` today, with and without `escaped`, can be
views of one `Lexed`; if they can't, the step stops and the choice goes to the
operator. What the step delivers is the base that steps 2 to 11 move the
remaining readers onto, with the proof that it reads every text exactly as
`nested_walk` did at the plan's baseline commit, its known misreads included.
Those are fixed in step 3.

The lexer stays in the guard's own file, because the differential tool loads
one file per guard version. The feature comes after F-9: its proofs run over
the corpus with F-9's generators, against the comparison baseline F-9 names in
the plan, called the plan's baseline commit here.

## Acceptance criteria

- [ ] **acceptance-1** `lex(text, entry)` returns a `Lexed` for every string, its runs cover the text exactly once and its spans nest properly, over a fuzz of a shell alphabet, over every prefix of every corpus text of seed 548 at 2000 bodies, and over every whole text of the five P1 seeds at 20000 bodies.
- [ ] **acceptance-2** For every unique text of the five P1 seeds at 20000 bodies and of this repository's bodies, and for a fixed list of texts with `$$'` (`$$'a\'b'` among them), `nested_walk`, `nested_arithmetic_walk`, `nested_quote_walk` and `ansi_quotes_marked` return exactly what they return at the plan's baseline commit, in each call form the guard uses: with a carried stack, the heredoc entry included, with `mark`, with `counted`, with `checkpoint` and `upto` through `walk_prefix`, and with `escaped` and `spaces`, both readings of `$$'` among them.
- [ ] **acceptance-3** Against the guard at the plan's baseline commit, the verdict differential shows no differing finding and no differing used `ALLOWED` entry on the P1 seeds, with and without the `after` entry; the audit of this repository reports 0 findings and 0 stale entries and each body uses the same entries; and the interpreter-detection grid shows no difference.
- [ ] **acceptance-4** The prefix invariant (`lex(text[:i], entry).exit` equals `lex(text, entry).stack_at(i)` at every token boundary, with `stack_at(i)` giving the contexts as read up to `i`) and the text-only invariant (the same result under every combination of the reading flags, and a substitution body read alone equals the parent's spans inside it where no backtick is on its stack and its own opener isn't a `$((`) each hold and are each pinned by a test; the look-aheads of the steps of several characters and the comment in a backtick are tested by name, and a test pins what the content of a `((` re-read as a subshell was read as. The plan states both invariants in this form.
- [ ] **acceptance-5** The step counter of `lex` stays within a constant times the length of the text on the adversarial families of the module docstring at two sizes, wall-clock tests in the style of the existing `_linear_time` tests hold the same families, and none of the docstring's time-bound examples runs more than 1.5 times slower than at the plan's baseline commit.
- [ ] **acceptance-6** `lex` and `Lexed` are used only by `nested_walk`, `nested_arithmetic_walk`, `nested_quote_walk` and `ansi_quotes_marked`; no other function of the guard differs from its text at the plan's baseline commit.

## Test hooks

- **acceptance-1**: fuzz and partition tests for `lex` in `scripts/tests/`, prefixes of seed 548 included; a hand run of the partition check over the five P1 seeds, result in the pull request; pending
- **acceptance-2**: hand run of `python3 scripts/tests/masking_differential.py p1 --old <baseline>`, after `READERS` gained `ansi_quotes_marked` and `STACKS` the heredoc entry, result table in the pull request; a test in `scripts/tests/` that holds what the four functions return for the `$$'` texts, its expected values taken from the baseline guard; pending
- **acceptance-3**: hand runs of `masking_differential.py p2`, `p3` and `p4` with `--old <baseline>`, result tables in the pull request; pending
- **acceptance-4**: prefix, text-only, look-ahead and `((` tests for `lex` in `scripts/tests/`; manual read of the plan's invariants 3 and 4 against this criterion; pending
- **acceptance-5**: step-counter and `_linear_time` tests for `lex` in `scripts/tests/`; a hand run that loads the guard at the baseline and at head and times each time-bound example of the docstring on both, table in the pull request; pending
- **acceptance-6**: a test in `scripts/tests/` that reads the guard's syntax tree for uses of `lex` and `Lexed`; `git diff <baseline> -- scripts/workflow_command_masking.py` read by hand for the second half; pending

## Consistency notes

Reviewed on 2026-12-30 (`feature-consistency-reviewer@4495adf`). No overlap and
no duplication with F-1 to F-8 or with the sibling draft F-9. The wording of
the description, of acceptance-2 to acceptance-6 and of their hooks follows the
findings; acceptance-1 and the risks follow an independent review of the pull
request at `46a28c7`. The result wasn't reviewed again.

**Drift: the guard no longer equals `455d96c`.** Established with git, not by
the reviewer, who inferred it from line anchors:
`git diff 455d96c 4495adf -- scripts/workflow_command_masking.py` shows 20 added
lines, `ACTIONLINT_FINDINGS` and its `ALLOWED` entry, from `aec67eb` (#665). No
reader changed. P3 audits with each guard's own `ALLOWED`
(`masking_differential.py:510`), so `p3 --old 455d96c` would report a body of
`reusable-actionlint.yaml` as refused only by the old guard, with no lexer
involved. The criteria and hooks therefore name the baseline commit of the plan,
which F-9 acceptance-7 re-pins. Resolution: revisit after F-9 acceptance-7; a
change of the baseline's value needs no new wording here.

**Drift: `p1` as built can't show acceptance-2.** Established: `READERS` has no
`ansi_quotes_marked` (`masking_differential.py:256-329`), `STACKS` has no heredoc
entry (197) although the guard uses one (guard, lines 5140 and 5277), and the
tool's docstring leaves such additions to the step (34–36). The hook names
them. The plan asks for exact identity of `nested_walk` only (line 306); this
feature extends it to the three functions that call it. Resolution: proceed.

**Drift: four requirements of step 1 were missing.** Established: the stop
condition on the two `escaped` readings (plan, lines 49, 258, 306; guard,
4680–4685), the pinned reading of a `((` re-read as a subshell (255), the
look-aheads tested explicitly (266) and the wall-clock tests as a second line
(268). The description, acceptance-4 and acceptance-5 now carry them. P5's
"full suite green" is a workflow gate and stays out of the criteria.
Resolution: proceed.

**Drift: acceptance-6 wasn't checkable.** Established: `escaped` and `spaces`
are list parameters of `nested_walk` and call nothing (guard, 4544–4545), and
"every other reader" named no set. The criterion now names the four functions,
and a test holds its first half. Resolution: proceed.

**Drift: no tool times old against new.** Established: the differential tool
has no timing command (`masking_differential.py:883-886`), and the
`_linear_time` tests assert absolute bounds on one guard. The hook of
acceptance-5 names a hand run. Resolution: proceed.

**Drift: this feature presumes F-9.** Established: the plan still lists
question 4 as open (line 484); F-9 acceptance-6 records it as decided and F-9
acceptance-7 names the baseline. No criterion is shared, so this is an order,
not an overlap: F-9 is done first. Resolution: proceed.

**Prior art: the tool and the existing views.** Established: `p1` to `p4` take
`--old` and default to the five seeds at 20000
(`masking_differential.py:82-83`, 883–900); three of the four functions already
call `nested_walk` (guard, 4820–4831, 4895–4909). The new work is `lex`,
`Lexed` and `nested_walk` as a view. Resolution: proceed.

**Drift: grouped criteria.** Established: four criteria hold two or three
checks each; splitting them would pass seven. They stay grouped as in F-7 and
F-8, and the hooks use the punctuation of those files. Resolution: proceed.

**2026-12-30, re-run of the check (`feature-consistency-reviewer@41d43b6`).** The
feature moves into sprint 5, and the wording that the notes above mark as not
reviewed again is now reviewed. No new overlap or duplication.

**Drift: the text-only invariant fails on a re-read `$((`.** Established by a run
of `nested_walk` at `4495adf` over every prefix: in `$((echo a[1]) )` it opens a
subscript at `a[`, because it reads `$((` as arithmetic until the single `)`
(guard, 4718–4731). In the body `(echo a[1])` alone it opens none. No backtick is
involved, so acceptance-4 as reviewed contradicted acceptance-2, which keeps
today's reading. In true arithmetic the walk also differs: `$((a[` opens an
arithmetic subscript, `a[` alone an array subscript. acceptance-4 now excepts
every `$((` opener, and the plan's invariant
4 (line 267) needs the same exception. Resolution: proceed.

**Drift: the prefix invariant and the final kind of a `((`.** Established: the
plan gives such a span the kind it ends with (line 255), while the prefix
`$((echo a` ends in `((`. acceptance-4 now says that `stack_at(i)` gives the
contexts as read up to `i`. Resolution: proceed.

**Drift: no proof text contains `$$'`.** Established by a search: none of the
100000 bodies of the five P1 seeds and none of this repository's workflows and
actions contains `$$`. P1 would pass without a text on which the two readings
of `$$'` differ, the feature's own stop condition. acceptance-2 now adds a fixed
list of such texts, held by a test and not by a generator, because a generator
would make F-9's counts stale. Resolution: proceed.

**Drift: the `ends` command reads the walk's checkpoints.** Established:
`Trace` raises an error if `nested_walk` doesn't save a checkpoint at every step
(`masking_differential.py:679-702`). It's a risk below, not a criterion.
Resolution: proceed.

## Risks

- The two readings of `$$'` may not both be views of one `Lexed`. Then the step
  stops, and the operator chooses with bash's output for each differing text.
- The plan's other stop conditions apply: a needed dialect flag, about 800
  changed lines, or a third round of fixes. Its size estimate is +450 / −300.
- The run time of acceptance-1 over every prefix of the texts of seed 548 at
  2000 bodies isn't measured. If CI has no time for it, the prefixes move to a
  hand run.
- `ends` and its tests need a checkpoint from `nested_walk` at every step. Either
  the view keeps saving them, or the tool changes and still reads the baseline
  guard, which has no `lex`.
- The plan gives `lex` a memo. Order-dependent errors from it show only in the
  `order` command, which isn't part of P1 to P6.
- If a commit touches the guard between F-9 and this feature, the baseline
  moves again and the proofs compare against the new one.

## References

- `project/plans/masking-guard-shared-lexer.md`, sections Lexer interface; Invariants, each pinned by a test in step 1; Standard proof; and Step 1. Lexer core
- nolte/gh-plumbing#641
- F-9, `project/features/masking-corpus-misread-generators.md`
