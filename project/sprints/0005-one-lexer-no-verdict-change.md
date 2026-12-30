---
number: 5
status: planned
started: null
ended: null
value_statement: The maintainer can move the masking guard's readers onto one shell lexer step by step, because a comparison with the previous guard shows that the lexer changed no verdict.
artifact_ref: null
last_commit: null
roadmap_items: [R-6]
features: [F-9, F-10]
---

## Goal

A maintainer who moves a reader of `scripts/workflow_command_masking.py` finds
one lexer to move it onto: `lex` and its result `Lexed`, which hold the quote,
comment and substitution boundaries of a text, here-document text included. The
other readers still decide their own boundaries until steps 2 to 11. The tables
in the pull request show that the guard refuses and accepts what it did before,
on every body of the corpus and of this repository. The sprint delivers
step 1 of roadmap item R-6 from issue #641 and the corpus change that comes
before it.

- F-9 adds generators for the known misreads of `nested_walk` to the corpus,
  and updates `project/plans/masking-guard-shared-lexer.md`: the decision on
  its open question 4, and a new comparison baseline. The guard doesn't change.
- F-10 adds the lexer core. The four functions of the `nested_walk` family
  become views of it, and no other reader moves.

Order inside the sprint: F-9 lands first. The proofs of F-10 run over the
corpus with F-9's generators, against the baseline F-9 names in the plan.

F-10 `acceptance-3` verifies the sprint value: the verdict differential, the
audit of this repository and the interpreter-detection grid show no difference
from the guard at the baseline. That the lexer exists and that the `nested_walk`
family reads from it rests on F-10 `acceptance-1`, `acceptance-2` and
`acceptance-6`.

## Features

- [F-9](../features/masking-corpus-misread-generators.md): Corpus generators for the known `nested_walk` misreads, status: ready
- [F-10](../features/masking-lexer-core.md): Lexer core of the masking guard, status: ready

## Out of scope

- Steps 2 to 11 of R-6, the migration of the remaining readers. No feature
  files exist for them yet.
- The fix of the known misreads. It belongs to step 3 of the plan; until then
  the lexer keeps them, as `nested_walk` does today.
- The Python and Node readers of the guard. Criterion 2 of #641 covers the
  shell readers only.
- Roadmap item R-4. This sprint starts after sprint 4 closes.

## Risks

- F-10 stops if the two readings `nested_walk` has of `$$'` can't both be views
  of one `Lexed`. The choice then goes to the operator, and the value statement
  may no longer hold.
- F-9 stops if a new generator uncovers a body that bash prints and the guard
  accepts, unless an issue and a gap entry cover it. F-10 waits for F-9.

## Review notes

_Populated by `sprint-review` at closure._
