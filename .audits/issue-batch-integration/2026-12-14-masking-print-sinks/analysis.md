# Group pre-analysis: 2026-12-14-masking-print-sinks

> Run-scoped artifact. Committed on the integration branch, removed with a fix-forward
> `git rm` before the bundle merges. It must never reach the default branch, and it must
> never be hidden behind a `.gitignore` entry.

## Scope of this analysis

**Research question:** Do #581, #582, #585 and #586 still reproduce on `develop` @ `aa9ea55`, which guard functions own each misreading, do the members share a cause, and in which order can they land on one branch without masking each other's forms?

**The group's single logical change, in one sentence:** `scripts/workflow_command_masking.py` refuses every print that bash sends to the log in the forms of #581, #582, #585 and #586, where it reads a redirect, a quote/comment/heredoc end, a fed group or an assignment differently from bash today, or names the form under "Not covered" with its reason.

**Out of scope:** #588 (Node/Python stream aliases, separate lane at operator's choice 2026-12-14); #594, #597 (run time, other defect class); replacing the ~12 independent shell readers with one tokenizer (the structural cause below, filed as its own issue, not done here); #578, #487, #446.

**Tier:** 2 — one repository, the guard is consumed only by this repository's `build-static-tests.yaml`, no published contract.

## Members

| Issue | Class | Admitting predicate | Evidence |
|---|---|---|---|
| #582 | security | thematic coupling + shared touch surface | 6 forms + 2 `after=` forms reproduce, 0 findings, bash logs the value; owners `continues_line` wcm:4392-4418, `logical_lines` wcm:4584/4596, `process_substitutions` wcm:5483-5533, `SHELL_REF` wcm:1849, `shell_refs` wcm:6950-6998 |
| #581 | security | thematic coupling + shared touch surface | 8 form families reproduce, 0 findings, bash logs the value; owners `_logged_prints.close` wcm:5774-5785, `segment_role` wcm:5314-5336, `STDOUT_REDIRECT`/`destination` wcm:2510/2608-2676, `pipes_to_log` wcm:2712-2732 |
| #585 | security | thematic coupling + shared touch surface | 3 forms reproduce, 0 findings (each alone: 1-2); owners `Checker.printed_segment` wcm:8799ff, `_read_substituted_log_prints` wcm:5677-5692, `close()` and the `<(` branch wcm:5847-5872 (shared with #581) |
| #586 | security | thematic coupling + shared touch surface | 4 forms reproduce, 0 findings (without the assignment: 1-3); owners `clean_shell` wcm:8323-8348, `constant_shell` wcm:8350-8370 (use `everywhere` not `before`), `file_target_names` wcm:10010-10048, `assignments` wcm:4763-4842 (`ASSIGNMENT` on raw text: `echo "; f=a"` → `[('f','a"')]`) |

Reproduction: `/tmp/claude-1000/s/679368365907/scratchpad/repro.py`, `audit_body(...)` against `bash --noprofile --norc -eo pipefail` with `VALUE` exported; every form 0 findings and the value on stdout or stderr. No form is already fixed.

**Dependency ordering:** #582 → #581 → #585 → #586.
- #582 first: it changes inputs every other member reads (`process_substitutions`, `shell_refs`, `logical_lines`); landing it later would shift the corpus results the others are measured against.
- #581 before #585: both change `close()` and the `<(` branch of `_logged_prints`; #585 form 1 reads `segment_role` through `ClosedGroups`/`sunk_whole`, which #581 changes.
- #586 last: most independent, but reads `shell_refs` (#582) and `assignments` (changed by #567 at eed812f).

**Shared touch surface:** `scripts/workflow_command_masking.py` (all four; `close()`/`<(` branch: #581+#585; `shell_refs`: #582, #585, #586; `logical_lines`: #582, #586), `scripts/tests/test_workflow_command_masking.py` (all four), `scripts/tests/masking_corpus.py` `GAPS` (#581: lines 181/183/185/190; #582: 182/187/189/192/194/196).

## Mode decision

**Mode:** B — sub-branch per member, created serially off the integration tip, each merged back before the next is created.

**Reason:** all four are `security` and the guard's history shows review rounds rejecting changes (4 of 6 #513 rounds regressed interpreter detection; the operator kept masking changes in separate PRs until now for this reason). A member that fails its differential must be droppable by dropping one merge. Serial creation off the tip avoids the conflicts overlapping files would otherwise cause.

**Working copy:** `/home/nolte/repos/.worktrees/gh-plumbing/masking-print-sinks`; detect=no `worktree:add` task in `task -l`; created via the `git worktree add -b` fallback off `origin/develop` @ `aa9ea55`.

## Structural finding

**Cluster shape:** class cluster.

**Root cause or defect class:** the guard has no single shell lexer. At least 12 independent readers decide where a quote, substitution or comment ends (`_unquoted` 2441, `delimiter_faults` 2823, `open_at_end` 3652, `context_walk` 3702, `nested_walk` 4016, `ansi_escapes_blanked` 4309, `process_substitutions` 5483, `substitutions` 5594, `shell_refs` 6950, `_outside_single_quotes` 8683, `_skip_balanced` 9011, `_backtick_end` 9046), at least 5 read the command word and at least 4 the redirect target. Strongest single datum: for `cat <(echo "a ) $VALUE")` `process_substitutions` ends at (6,14), `substitutions` at (6,23). #586 cause 1 (assignment after use) is a separate flow/position defect inside the same class "guard's reading of a construct differs from bash's".

**Process finding:** each fix so far corrected one reader; the next corpus seed finds the same misreading in another reader. The docstring itself records it (wcm:1023-1029 "without reading its quotes as bash does").

**Preventive change:** one shared lexer (quote/comment/substitution/heredoc boundaries, command word, redirect list) that all readers consume, with the differential corpus as its acceptance oracle. Filed as a new issue at operation 6, not implemented here.

**Recurrence fed to the portfolio loop:** class "guard reader diverges from interpreter", ≥ 20 masking issues since #513 (e.g. #542, #543, #553, #556, #564–#576, #581–#588).

## Plan approval

**Authorised by:** `2026-12-14-masking-print-sinks/plan-approval`, covering the members, mode, and order above. Revoked for undispatched members by any structural regression until re-approved.

**Group requirement artifact (class cluster only):** the four issues carry one shared acceptance set (each form refused or named under "Not covered" with its reason; a regression test per form that fails on `develop`; its `GAPS` entry removed or renamed `doc-…`; differential `develop` vs head with bash as oracle: no lost finding, interpreter detection unchanged, new harmless refusals documented and pinned). `project/requirements/masking-guard-reads-as-bash.md`, `U_gate` 0.85, written from the shared acceptance set without an interview (operator decision at the plan gate).

## Completeness matrix

Columns derived from the repository: source (`scripts/*.py`), tests (`scripts/tests/`), docs (`docs/` — no page names the guard), config/workflows (`build-static-tests.yaml` runs the suite). No `spec/` tree, no generated index.

| Member | Source | Tests | Docs | Config / workflows |
|---|---|---|---|---|
| #582 | wcm `continues_line`, `logical_lines` (comment `\`, heredoc `\` continuation, `$(` over heredoc lines), `process_substitutions` + `SHELL_REF`/`shell_refs` quote-aware, backtick `\$`; docstring "Not covered" wcm:1023-1029/785-788 updated; check: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests -q -p no:cacheprovider` | regression test per form incl. both `after=` forms; `GAPS` 182/187/189/192/194/196 removed or `doc-…`; check: same pytest + `python3 scripts/tests/masking_corpus.py --seed N --count 20000 --guard <develop copy>` for seeds 548, 5501, 5502, 5731, 5901 | not applicable — no page under `docs/` describes the guard; its contract is the module docstring (in Source) | not applicable — `build-static-tests.yaml` already runs `scripts/tests`; no new test file |
| #581 | wcm `_logged_prints.close` (redirect before the command / on an inner group or loop), `segment_role` (opener after a pipe), `STDOUT_REDIRECT` (`{n}>`), `pipes_to_log` (redirect before `cat`); check: pytest as above | regression test per form incl. comment forms (seeds 5731/5501/5502/5901); `GAPS` 181/183/185/190 removed or `doc-…`; check: pytest + corpus differential as above | not applicable — as #582 | not applicable — as #582 |
| #585 | wcm `printed_segment` fed-group fallback beside another print, `_read_substituted_log_prints` `deeper` reads `<(`, `close()`/`<(` branch counts cat's own `>&2`; docstring group-here-string / group-process-substitution entries updated; check: pytest | 3 new regression tests (no `GAPS` entry exists), each fails on `develop`; check: pytest + corpus differential | not applicable — as #582 | not applicable — as #582 |
| #586 | wcm `clean_shell`/`constant_shell` use the position-aware set (`before`), `file_target_names` positional, `assignments` not on quoted text; loop/function reading stated in the docstring (wcm:235-237, 808); check: pytest | 4 regression tests with a name set from outside `env:`; corpus cannot generate it, so pinned in `test_workflow_command_masking.py`; check: pytest | not applicable — as #582 | not applicable — as #582 |

Existing installations / upgrade / rollback: not applicable — the repository ships no deployable artefact for this change (the guard runs only in this repository's own CI; no reusable workflow calls it).

## Risks

- Refusal widening: quote-aware readers and position-aware trust refuse step bodies in this repository's own workflows that pass today. Cost: a red `static` check on the integration tip; each new refusal is either a real print (fix the workflow) or documented and pinned. Check: guard over `.github/workflows/` before/after per member.
- Interpreter detection regression (the #513 history). Check: differential per member records interpreter-detection results unchanged.
- Run time: quote-aware scanning in hot readers can worsen #594-class cost. Check: suite time recorded per member against the 263.5 s baseline.
- Scope creep into the single-lexer refactor. Mitigation: per-member fixes stay in the owning reader; the lexer is filed, not built.

## Open questions for the operator

None. Answered at the plan gate 2026-12-14: requirement artifact written from the shared acceptance set; bundle opened as draft, merged via `pull-request-merge`, members closed with PR, merge SHA and group id.

## Member results

| Member | Specialist | Check | Actual output |
|---|---|---|---|

## Deviations

| Member | Kind | What changed |
|---|---|---|

## Requirement coverage

| Member | Covered or fallback | Coverage check or the requirement it added |
|---|---|---|

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
