---
number: 3
status: active
started: 2026-12-24
ended: null
value_statement: The maintainer can show for any change to the masking guard that no verdict got weaker against a pinned baseline, and starts the lexer migration from a plan without open gaps.
artifact_ref: null
last_commit: bf16b8292e1c00cd10613cbe60f84704d35ce9d4
roadmap_items: [R-6]
features: [F-7, F-8]
---

## Goal

A maintainer who changes `scripts/workflow_command_masking.py` runs one tool
against a baseline pinned by commit and reads from its result whether any body
the old guard refused is now accepted although bash prints the value. The
sprint delivers step 0 of roadmap item R-6 from issue #641, the step that comes
before any reader of the guard moves to the shared lexer. The guard itself
doesn't change in this sprint.

- F-7 adds `scripts/tests/masking_differential.py`. It runs the proofs P1 to P4
  of `project/plans/masking-guard-shared-lexer.md` for two guards side by side.
- F-8 closes the gaps of that plan: a step or a reason to stay for every
  reader, the baseline commit, the recorded decisions, and how far
  `nested_walk` is from bash.

Order inside the sprint: F-7 lands first. F-8 adds its check against bash as a
command to the tool of F-7.

F-7 `acceptance-4` verifies the sprint value: P2 runs bash on every body that
only the old guard refuses and lists apart the bodies where bash prints the
value.

## Features

- [F-7](../features/masking-differential-harness.md): Differential harness for the masking-guard lexer migration, status: done
- [F-8](../features/masking-lexer-plan-gaps.md): Plan gaps closed before the lexer core of the masking guard, status: in_progress

## Out of scope

- Steps 1 to 11 of R-6, the migration of the readers themselves. No feature
  files exist for them yet.
- The exact spellings of the last two rows of the plan's forms table, its open
  question 2. They matter for the fourth acceptance criterion of #641, not for
  step 1.
- The Python and Node readers of the guard. Criterion 2 of #641 covers the
  shell readers only.

## Review notes

_Populated by `sprint-review` at closure._
