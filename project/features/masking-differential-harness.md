---
id: F-7
title: Differential harness for the masking-guard lexer migration
status: done
roadmap_item: R-6
sprint: 3
created: 2026-12-24
ended: 2026-12-24
verifies_sprint_value: acceptance-4
consistency_check:
  performed_at: 2026-12-24
  agent_version: feature-consistency-reviewer@8074950
  findings:
    - kind: prior-art
      target: scripts/tests/masking_corpus.py
      resolution: proceed
      evidence: "masking_corpus.py:435-452 (corpus, load_guard under one sys.modules name), :455-475 (bash oracle), :488-575 (Comparison), :582 (--guard takes one guard)"
    - kind: prior-art
      target: scripts/tests/test_workflow_command_masking_bash.py
      resolution: proceed
      evidence: "test_workflow_command_masking_bash.py:165-173 (stub guard as a seeded difference), :176-182 (missing bash fails), :19-20 (run-time budget of the module)"
    - kind: drift
      target: project/plans/masking-guard-shared-lexer.md
      resolution: proceed
      evidence: "plan:211 (lines, units of every reading, substitution bodies of every level), :217 (under every reading), :230 (about 400 lines of tests)"
    - kind: drift
      target: spec/project/feature/en.md
      resolution: proceed
      evidence: "feature/en.md:64 (atomic criteria); acceptance-3, acceptance-5, acceptance-6 and acceptance-7 each hold two or three checks"
    - kind: drift
      target: .github/workflows/reusable-python-coverage.yaml
      resolution: proceed
      evidence: "reusable-python-coverage.yaml:58 (checkout without fetch-depth); build-static-tests.yaml:196-201 (the job the new test joins)"
---

## Description

Before any reader of `scripts/workflow_command_masking.py` moves to the shared
lexer, the maintainer gets a tool that compares versions of the guard:
`scripts/tests/masking_differential.py --old <git ref or path>`. It runs the
proofs P1 to P4 of `project/plans/masking-guard-shared-lexer.md` as separate
commands. P1 compares reader with reader over the corpus texts of seeds 548,
5501, 5502, 5731 and 5901 at 20000 bodies each, plus this repository's bodies.
P2 compares verdict with verdict and lets bash judge every body that only the
old guard refuses. P3 audits this repository's own `run:` bodies. P4 compares
what `logical_lines` reports for a grid of here-document openers. The guard
itself doesn't change.

The tool reuses the corpus, the bash oracle and the comparison of
`scripts/tests/masking_corpus.py`. New is the run of two guards side by side,
each loaded under a module name of its own. The grid of openers is generated
deterministically by committed code. No result baseline is committed: every
later migration step runs the tool by hand against a baseline pinned by commit
and puts the result table in its pull request. CI runs only the tool's
self-test.

## Acceptance criteria

- [x] **acceptance-1** A guard compared with itself reports zero differences from each of the four commands P1, P2, P3 and P4.
- [x] **acceptance-2** P1 reports a guard with one changed reader and names the texts on which that reader differs.
- [x] **acceptance-3** P2 reports a guard with one changed verdict, with each differing finding's path, line and message and the `ALLOWED` entries used, compared with and without the `after` entry; a guard that raises on a body counts as a difference.
- [x] **acceptance-4** P2 runs bash on every body that only the old guard refuses and lists two classes apart: bodies where bash prints the value, and bodies where bash prints nothing.
- [x] **acceptance-5** P3 reports a guard under which one repository body uses a different set of `ALLOWED` entries, and P4 reports a guard that changes one of `lang`, `dest`, `origin`, `expands`, `piped`, `fd_logged` or `summary` for one opener of a grid of at least 9360 forms.
- [x] **acceptance-6** A run that audits the bodies in shuffled order in one process reports a guard whose verdict depends on the order of reads, and reports nothing for a guard whose verdicts don't.
- [x] **acceptance-7** `--old` takes a git ref or a path and may be given twice, so one run compares the head with the baseline and with the previous step's guard.

## Test hooks

- **acceptance-1**: `scripts/tests/test_masking_differential.py`, `test_a_guard_differs_in_nothing_from_itself` for `p1` to `p4`; passing
- **acceptance-2**: `scripts/tests/test_masking_differential.py`, `test_p1_names_the_texts_a_changed_reader_differs_on`; passing
- **acceptance-3**: `scripts/tests/test_masking_differential.py`, `test_p2_shows_a_changed_finding_and_nothing_of_other_bodies`, `test_p2_compares_with_and_without_the_after_entry` and `test_p2_reports_a_reader_that_raises`; passing
- **acceptance-4**: `scripts/tests/test_masking_differential.py`, `test_p2_tells_what_bash_prints_of_what_only_the_old_guard_refuses`; passing
- **acceptance-5**: `scripts/tests/test_masking_differential.py`, `test_p3_reports_a_body_that_uses_other_entries`, `test_p4_reports_one_changed_field_of_one_opener` and `test_the_grid_holds_enough_openers_and_the_same_ones_each_time` (14976 openers); passing
- **acceptance-6**: `scripts/tests/test_masking_differential.py`, `test_order_reports_a_memo_that_leaks_between_bodies` and `test_order_reports_nothing_for_the_guard`; passing
- **acceptance-7**: `scripts/tests/test_masking_differential.py`, `test_old_takes_a_ref_and_a_path_in_one_run` in a repository built in `tmp_path`; passing

## Consistency notes

Two runs of the reviewer on 2026-12-24: one on a single-feature draft, one on
the split into F-7 and F-8. No overlap and no duplication with F-1 to F-6 or
between F-7 and F-8.

**Prior art: the corpus tool.** Established: `scripts/tests/masking_corpus.py`
already holds the corpus generator (435), the bash oracle (455–475) and a
comparison of one guard with bash (488–575); `--guard` (582) takes one guard and
`load_guard` (445–452) registers every source under one module name. F-7 reuses
the first three and adds the run of two guards. Resolution: proceed.

**Prior art: the self-test pattern.** Established:
`test_workflow_command_masking_bash.py:165-173` proves a comparison with a stub
guard, and lines 19–20 give the module 17 to 21 seconds with a ceiling of 30.
The new test file joins the same job, which sets no time limit of its own.
Resolution: proceed.

**Drift: the plan's P1 and P4 scope is wider than the criteria say.**
Established: the plan asks for lines, units of every reading and substitution
bodies of every level (211) and for P4 under every reading (217). The
description names the seeds and sizes; the text kinds and "every reading" are
taken from the plan, not restated as criteria. The same holds for P3's "0
findings and 0 stale entries" (216), which is what the command prints for this
repository, and for the plan's "committed grid" (217), which here is committed
code that generates the grid. Resolution: proceed.

**Drift: some criteria hold more than one check.** Established:
acceptance-3, acceptance-5, acceptance-6 and acceptance-7 each carry two or three checks. Splitting them
passes the seven criteria the feature spec aims for, so they stay grouped by
command. Resolution: proceed.

**Drift: CI clones one commit.** Established:
`reusable-python-coverage.yaml:58` checks out without `fetch-depth`, so a pinned
baseline commit doesn't resolve in CI. The hook for acceptance-7 builds its own
repository in `tmp_path`. Resolution: proceed.

Established with git, not by the reviewer: `git diff 455d96c 8074950 -- scripts/`
is empty, so the guard at the tip of `develop` equals `455d96c`.

**2026-12-24, delivery.** Established: #656 (merge commit `bf16b82`) added the
tool and its self-test; the guard didn't change, and the self-test runs in the
`required-check-triggers-tests` job, green on that pull request. The tool gained
a fifth command, `order`, for acceptance-6. An independent review found three
ways the tool could miss a difference; the same pull request fixes them. One fix
is a limit for later steps: the tool refuses a guard that imports a module
beside it, because `--old <ref>` loads one file per version.

## Risks

- The plan sizes step 0 at about 400 lines of tests (230). Seven criteria with
  stub guards and a grid generator are likely more; the plan's stop condition of
  about 800 changed lines counts the module, which this feature doesn't touch.
- The self-test can't be deselected in CI: `scripts/tests/test_ci_wiring.py`
  refuses filter options, so it has to stay inside the job's time on a reduced
  corpus.
- P4 compares the seven fields the plan names. `Logical` also carries `long`
  (`scripts/workflow_command_masking.py:2708`), which P4 wouldn't see change.
- A grid generator that differs from the 9360 forms of #640's review would
  compare other openers than that review did; those forms were never committed.

## References

- `project/plans/masking-guard-shared-lexer.md`, "Standard proof" and "Step 0. Harness"
- nolte/gh-plumbing#641
