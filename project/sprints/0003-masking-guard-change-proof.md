---
number: 3
status: closed
started: 2026-12-24
ended: 2026-12-26
value_statement: The maintainer can show for any change to the masking guard that no verdict got weaker against a pinned baseline, and starts the lexer migration from a plan without open gaps.
artifact_ref: v3.1.0
last_commit: cd034d92e4cf9534f782892a595a5362d22699c5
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
- [F-8](../features/masking-lexer-plan-gaps.md): Plan gaps closed before the lexer core of the masking guard, status: done

## Out of scope

- Steps 1 to 11 of R-6, the migration of the readers themselves. No feature
  files exist for them yet.
- The exact spellings of the last two rows of the plan's forms table, its open
  question 2. They matter for the fourth acceptance criterion of #641, not for
  step 1.
- The Python and Node readers of the guard. Criterion 2 of #641 covers the
  shell readers only.

## Review notes

Closed on 2026-12-26.

**Value delivered.** `features/masking-differential-harness.md` (F-7)
`acceptance-4` verifies the value statement and is checked. Its hook,
`test_p2_tells_what_bash_prints_of_what_only_the_old_guard_refuses` in
`scripts/tests/test_masking_differential.py`, passed on 2026-12-26 at
`32b92a0`. The second half of the value statement rests on F-8: the plan
`project/plans/masking-guard-shared-lexer.md` gives every reader a step or a
reason to stay and names the baseline `455d96c`.

**Artefact.** `artifact_ref: v3.1.0`, the gh-plumbing release that carries
`scripts/tests/masking_differential.py` and the plan.

- `git rev-parse v3.1.0^{commit}`: `32b92a0aee7e4cb3da152e496bacb95402f911d7`, exit 0.
- `gh release view v3.1.0`: published on 2026-12-26 at 12:14:32Z, not a draft.
- `git merge-base --is-ancestor <last_commit> v3.1.0`: exit 0, so the artefact
  contains `last_commit` (`cd034d9`).

The tag sits two commits after `last_commit`. Both are planning commits under
`project/` (#661, #662) and change nothing the sprint delivered.

**Roadmap.** R-6 stays `active`. F-7 and F-8 are step 0 of twelve; steps 1 to
11 have no feature files yet, so the item's outcome isn't delivered. Its
`target_sprint` still names this sprint and needs a new target from
`sprint-plan`.

**Carry-overs.** None. No feature left the sprint.

**Release chain.** Chained: release-notes-curate (project-context block
written to the `v3.1.0` draft on 2026-12-25; the re-run of 2026-12-26 found no
difference), release-publish-trigger (run 51946140458, success). The run
`release-cd-refresh-master.yml` 51946184067 then merged the tag into `master`.

**Blog triggers.** No unconsumed blog-trigger deferrals: `project/blog-triggers/`
doesn't exist.
