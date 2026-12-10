---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "523"
classification: "security"
secondary-classes: []
route: "direct"
status: draft
created: "2026-12-10"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #523 — fix(ci): close the masking-guard variants left open by #522
- **URL**: https://github.com/nolte/gh-plumbing/issues/523
- **Labels**: cicd, security
- **Linked items**: follow-up to #520 / #522 (merged). No open PR.
- **Prior art checked**: #513, #518, #521, #522 closed earlier forms; several of those rounds regressed interpreter detection. Hand-off record from `issue-backlog-partition` run `2026-12-09-gh-plumbing` re-checked by measurement (below); its ordering edge "after #525" is satisfied (#527 merged as ed27f4b).
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/523-masking-guard-variants`, branch `fix/523-masking-guard-variants` off `origin/develop` @ c3a5ff4; detect=200; created via fallback `git worktree add -b`; ignore check: ignored=1
- **Lane**: `lane: true` — stops at `committed-locally`.
- **Requirements gate**: the issue's acceptance list is the requirement; the per-item choice "refuse" vs "stays under Not covered" is the operator decision this artifact asks for.

## Classification

- **Primary class**: security
- **Rationale**: the guard accepts `run:` bodies that print an unmasked value to the log or the step summary.
- **Asserted cause verified**: confirmed and widened by measurement on c3a5ff4 (read-only harness: guard `audit()` on a one-step fixture vs `bash -e` with `VALUE=$'Z\n::error::Q'`, bash 5.3.9; ubuntu-latest has 5.2, not measured). A form is a live bypass when the guard reports 0 findings and bash leaks.

| Item | Guard findings | bash leak | Verdict |
|---|---|---|---|
| F1 `((` open after `<<` on the line (3 bodies) | 0 | stdout / summary | live |
| F2 quote inside a backtick around `<<` (2) | 0 | stdout | live |
| F3 `((` left open by the previous line (2) | 0 | stdout | live |
| F4a `$[ 1<<true ]` | 0 | stdout | live |
| F4b array subscript (3) | 0 | stdout | live |
| F4c `\<<true` (with `\|\| :` or a file `true`) | 0 | stdout | live |
| F4d one-line backtick around `<<` | 0 | stdout | live |
| F5 run-time command word + open backtick / `${` (2) | 0 | summary | live |
| B3, B6, B7, alias in ANSI-C, `source /dev/stdin <<<`, masked name rebound, `case` in `$(` (one form) | 0 | yes | live, documented under "Not covered" (:747–802) |
| `env` / `printenv` as prints | 0 | stdout | live, **not** in the docstring |
| N2 (3 forms) | 1 | summary | refused |
| N4 | — | — | not measured (needs the setup-vale action as fixture) |
| N5 depth 4–32 | — | — | 0.02–0.18 s, harmless |

Runtime (measured, `audit_body`): one line with n quoted `<<`: 8.0 s at n = 2000 (issue: 19.8 s), quadratic, in `real_heredoc` :2749–2756 → `stray_at` :2460 / `open_contexts`. Summary: **2000 plain lines `echo a >> "$GITHUB_STEP_SUMMARY"` take 115 s**; n groups take 73 s at n = 500. Cause: `Checker.summary_shell` :5535 calls `redirected_groups(self.units)` once per summary unit.

Test state: no differential or fuzz corpus is in the repository; `test_workflow_command_masking.py` (3190 tests, 91 s) holds static expectations, including `ISSUE_513_INTERPRETER_BLOCKERS` (34 forms).

## Scope

- **In scope**: refuse F1–F5 fail-closed; bound both quadratic paths; bring the docstring in line with what is and isn't refused.
- **Recommended for "Not covered" (operator decision)**: B3, B6, B7, alias names in ANSI-C quoting, `source /dev/stdin <<<`, a masked name rebound at run time, `case` inside `$(`, `env`/`printenv`, N4. Each needs the guard to follow run-time state (what a string becomes when bash evaluates it), which a static reader can only refuse by banning the construct outright. They stay listed with that reason; `env`/`printenv` is added to the list.
- **Out of scope**: a tokenizer rewrite; changing the `HEREDOC` regex or `logical_lines`' match choice (interpreter detection lives there); the `ALLOWED` table.

## Route

- **Decision**: direct — one outcome, one PR strand.

## Work packages

All packages: `scripts/workflow_command_masking.py`, `scripts/tests/test_workflow_command_masking.py`. Common criteria: each new refusal has a test that fails on c3a5ff4; `ISSUE_513_INTERPRETER_BLOCKERS` and the whole suite stay green; self-audit of the repository reports 0 findings; no existing test expectation is changed.

### P1 — Local refusals, no reading changed (F1, F3, F4a, F4c, F5)

- **Acceptance criteria**:
  1. F1/F3: a line that leaves `((` (or `$((`) open at its end, counted quote-aware across lines, is refused as an open context. The repository's own jq line in `reusable-shellcheck.yaml` (`select(($rank[.level] // 3) …` inside a multi-line quote) stays accepted.
  2. F4a: `$[ … ]` around a `<<` counts as arithmetic in `stray_at`.
  3. F4c: an odd number of backslashes before `<<` makes it stray, in `stray_at`; the `HEREDOC` regex is untouched.
  4. F5: in `Checker.code_summary` (:5580–5587) a run-time command word is checked before the open-context exception.
  5. The measured bodies of F1a–c, F3a–b, F4a, F4c, F5a–b are tests; the measured controls keep their result.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: none

### P2 — Additive second reading (F2, F4d, F4b)

- **Acceptance criteria**:
  1. A `<<` inside a backtick substitution that closes on the same line is read as stray in an additional reading; findings are the union, the first reading is unchanged. A backtick left open across lines keeps today's reading.
  2. F4b: a `<<` after an unclosed `[` in the same word is read as stray in the additional reading; `cat<<EOF` and `${a[1<<true]}` keep their results.
  3. The measured bodies of F2, F2b, F4b (3), F4d are tests.
  4. If the additive reading can't be made without changing a first-reading result, the package stops and reports instead of widening.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P1

### P3 — Runtime bounds

- **Acceptance criteria**:
  1. `redirected_groups` is computed once per `Checker` (as `self.envfile_groups` :4971 does); 2000 summary lines and 500 summary groups each finish under 5 s, with a test using the existing time-bound pattern (:4508).
  2. `real_heredoc` carries the context along the line; a line with 2000 quoted `<<` finishes under 2 s, with a test. Findings are identical before and after on the whole suite and on the differential below.
  3. If (2) can't be shown identical, it is dropped and the bound is recorded as not met.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P2

### P4 — Docstring

- **Acceptance criteria**: "Not covered" no longer lists F1–F5; lists `env`/`printenv`; every remaining item states why it can't be refused statically. N2 is described as refused.
- **Specialist**: `nolte-engineering:fullstack-developer` (same dispatch as P3)
- **Depends on**: P1–P3

## Verification beyond the suite

The independent review regenerates a differential corpus (generated bodies run through develop's and the head's guard, with bash as oracle on a sample) and reports per form: no body gets fewer findings on the head; interpreter detection (`lang` per body) unchanged. Measured per form, as in the #513 rounds.

## Existing installations / upgrade / rollback

health gate: none. No package touches persisted state, a consumer configuration key, an invocation name or an artifact path. The guard gets stricter: a consumer body of one of the newly refused shapes fails the hook until rewritten. Rollback: revert.

## Dependency ordering

P1 → P2 → P3 → P4, one specialist dispatch per step for P1 and P2, one for P3+P4.

## Risks

- **Interpreter-detection regression** (4 of 6 #513 rounds): P1 adds predicates only; P2 is additive and stops if it isn't; P3(2) touches `real_heredoc`, which feeds the match for `lang` — guarded by the identity criterion and the drop rule.
- **False refusals** on real workflows: probe on the repository's 70 bodies found one naive hit for the `((` rule, covered by criterion P1.1.
- **Seven live bypasses stay open** by decision and remain documented.

## Open questions

- Operator: are the items under "Recommended for Not covered" accepted as not refused, or should some be banned by construct (`mapfile -C`, `source` from stdin, `select`, bare `env`/`printenv`)?

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

