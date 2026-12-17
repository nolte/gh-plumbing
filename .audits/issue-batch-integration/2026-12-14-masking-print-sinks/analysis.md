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
| #582 | no matching specialised agent — lane agent implemented inline (masking guard has no named specialist) | cause measured before edit (6 forms, per `.audits/issue-orchestrate/582/analysis.md`) | (1) continues_line True vs read_apart False; (2) process_substitutions ends at 14 not 23; (3) SHELL_REF stops at `'}'`; (4) heredoc continuation ends at `E`; (5) sink_units read lines singly; (6) backtick `\$` gives [] |
| #582 | — | red on develop copy aa9ea55 | `21 failed, 12 passed` (b2c7758 tests); d26c146 tests: `10 failed, 10 passed` vs develop, `13 failed, 7 passed` vs b2c7758 |
| #582 | — | full suite, integration tip ea3ed9a + Not-covered doc | `5939 passed in 280.39s (0:04:40)` |
| #582 | — | corpus differential seeds 548/5501/5502/5731/5901, 20000 each (verifier diff.py, d26c146 vs aa9ea55) | interpreter diffs 0/0/0/0/0; head-only accepts bash prints 3/4/1/5/2, all 15 excused by existing GAPS after removing the #582 confounder (#581-fd-variable-redirect 7, doc-group-process-substitution 2, doc-inner-shell, doc-environment, doc-select-menu, doc-file-read-back, doc-trap, doc-other-here-string 1 each); develop-only accepts bash prints 63/64/69/58/66 |
| #582 | — | guard over `.github/workflows/`, integration tip | `Every log line, env-file and step-summary write in . prints only masked or constrained values.` exit 0 (develop identical) |
| #582 | — | GAPS | six `#582-…` entries and `doc-quoted-paren-in-substitution` removed; all their forms refused (verifier round 2) |
| #581 | no matching specialised agent — lane agent implemented inline (masking guard has no named specialist) | cause measured before edit (8 form families, per `.audits/issue-orchestrate/581/analysis.md`) | 0 findings on base 16eb088 for each family; bash logs the value |
| #581 | — | red/green `-k issue_581` (321 cases), code 3fa0297 | develop aa9ea55 `142 failed, 179 passed`; base 16eb088 `142 failed, 179 passed`; head `321 passed`; verifier: head tests vs bf967db guard `154 failed, 182 passed` (exactly the delta tests) |
| #581 | — | full suite on member head 3fa0297 (verifier) | `6263 passed in 517.79s (0:08:37)` |
| #581 | — | full suite, integration tip 10e0a89 (merge of 2797a96) | `6263 passed in 340.74s (0:05:40)`; guard over `.github/workflows/` on the tip: `Every log line, env-file and step-summary write in . prints only masked or constrained values.` exit 0 |
| #581 | — | corpus differential seeds 548/5501/5502/5731/5901, 20000 each (verifier, head vs 16eb088) | interpreter diffs 0/0/0/0/0; head-only accepts 4/3/6/6/6, bash prints 1/0/0/0/0 (the 1 excused by `doc-listing`); head-only refusals 226/216/192/214/237, bash prints 67/71/71/68/78; oracle errors 0; corpus script EXIT 0 all seeds, no FALSE ACCEPT, no timeout |
| #581 | — | guard over `.github/workflows/`, member worktree | `Every log line, env-file and step-summary write in … prints only masked or constrained values.` exit 0 |
| #581 | — | GAPS | `#581-fd-variable-redirect`, `#581-redirect-first-in-group`, `#581-inner-group-to-stderr`, `#581-pipe-into-group-to-file` removed; `doc-file-read-back` widened to the read forms the #517 Not-covered entry names (`cat`, `head`, `tail`, `cp`, `<`, `$(<`) with `rereads=False` |
| #581 | — | attack set (verifier, bash oracle) | 1747 generated N2-prefix × pipe-head cases: head accepts 70, bash prints 25, none an N2 prefix form; 23 base-identical (#517 "stream written by a command"), 2 head-only excused (`\| dd of=/dev/stderr`, #517); gen.py seeds 21–24 ≈4900 each: head-accept+bash-prints with base refusing 0; probe sets d1–d7/c1–c3 replayed: only documented forms remain; runtime linear (1.0–1.4× base) |
| #585 | no matching specialised agent — lane agent implemented inline (masking guard has no named specialist) | cause measured before edit (4 forms incl. the one handed over from #581, per `.audits/issue-orchestrate/585/analysis.md`) | develop and base aed6cf9: 0 findings on each form; bash logs the value; owners `printed_segment` (form 1), `to_std_stream`/`unquoted` + `deeper` (form 2), `close()` own-statement check (form 3), `<(` branch without log (form 4) |
| #585 | — | red/green `-k issue_585` (359 cases), code 7bfb2c6 | develop aa9ea55 `157 failed, 202 passed`; base aed6cf9 `158 failed, 201 passed`; head `359 passed`; prior head 42018a9 `37 failed, 321 passed` (BLOCKING-1 tests); `-k "issue_581 or issue_582"` on head `374 passed` |
| #585 | — | full suite on member head 7bfb2c6 (verifier) | `6622 passed in 438.63s (0:07:18)` |
| #585 | — | full suite, integration tip (merge c784bad + Not-covered wording 99ae486) | `6622 passed in 337.99s (0:05:37)`; guard over `.github/workflows/` on the tip: `Every log line, env-file and step-summary write in . prints only masked or constrained values.` exit 0 |
| #585 | — | corpus differential seeds 548/5501/5502/5731/5901, 20000 each (verifier, head vs aed6cf9) | interpreter diffs 0/0/0/0/0; head-only accepts 0/0/0/0/0; head-only refusals 2/3/1/3/5, bash prints 0/0/0/0/1 (the 1 is a gain: `…; { cat; } <<< "$VALUE"`, base excused it via `doc-group-here-string`); corpus script EXIT 0 all seeds, 0 FALSE ACCEPT, 0 timeouts |
| #585 | — | BLOCKING-1 family replay (verifier, findings compared message by message) | 6120 multi-line fed-closer cases (12 openers incl. `$GITHUB_ENV`/`$GITHUB_STEP_SUMMARY`/`$GITHUB_OUTPUT` × 4 feeds × 5 redirects × 23 later stages) + 600 wrapped: cases missing a base finding 42018a9 2968, 7bfb2c6 0; head accepts + bash prints 0; 33 targeted attacks on the two-head path: 0 |
| #585 | — | guard over `.github/workflows/`, member worktree | `Every log line, env-file and step-summary write in . prints only masked or constrained values.` exit 0 |
| #585 | — | runtime | linear to n=1600 on the two-head path (5.55 s vs base 5.43 s); nested `cat <(` quadratic as on base (≈2× base, documented); RecursionError depth same as or later than base, fail-closed via CLI |
| #586 | no matching specialised agent — lane agent implemented inline (masking guard has no named specialist) | cause measured before edit (4 forms, per `.audits/issue-orchestrate/586/analysis.md`) | develop and base f8852ff: 0 findings on each form, without the assignment 3 resp. 1; bash prints; owners `file_target_names` (form 1), `clean_shell`/`constant_shell`/`clean_summary` position-blind (form 2), `assignments()` raw-text match `[('f','a"')]` (forms 3, 4) |
| #586 | — | red/green `-k issue_586` (202 cases), code 44cde41 | develop `143 failed, 59 passed`; base f8852ff `143 failed, 59 passed`; head `202 passed` (verifier rerun `202 passed in 5.34s`); `-k "issue_581 or issue_582 or issue_585"` on head `733 passed` |
| #586 | — | full suite on member head (verifier) | `6821 passed in 332.58s` |
| #586 | — | full suite, integration tip (merge dc646dc) | `6821 passed in 320.52s (0:05:20)`; guard exit 0, same line |
| #586 | — | corpus differential seeds 548/5501/5502/5731/5901, 20000 each (implementer, head vs f8852ff); seed 548 re-run by verifier | interpreter diffs 0/0/0/0/0; head-only accepts 0/0/0/0/0; head-only refusals 39/32/39/30/34, bash prints 0/1/0/0/1 (gains); corpus EXIT 0 all seeds, 0 FALSE ACCEPT, 0 timeouts; verifier seed 548: head accepted 6680 (385 printing, all excused, same buckets as base), base 6719 |
| #586 | — | targeted attacks (verifier, ≈200 bodies, names preset as a prior step's `$GITHUB_ENV` could) | issue forms head 3/1/3/1, base 0 each, bash prints; branch/dominance, fake leaves, `exit` rebinding, reserved words as text, heredocs, scoping, quoting: head accepts where base refused 0; no crash; orchestrator reproduced the four forms via CLI (head refuses, base 0, bash prints) |
| #586 | — | guard over `.github/workflows/`, member worktree (verifier) | `Every log line, env-file and step-summary write in . prints only masked or constrained values.` exit 0 |
| #586 | — | runtime | `Holding` linear (pinned `test_issue_586_holding_is_read_in_linear_time`); full audit ≈1.2–1.5× base where both are quadratic (pre-existing `clean_shell` → `in_subshell`); nested ifs faster than base (n=800: base 64.66 s, head 3.04 s) |

## Deviations

| Member | Kind | What changed |
|---|---|---|
| #582 | local adaptation | inline implementation, no specialist dispatch; `_unquoted` fix also closes the #520 gap `doc-quoted-paren-in-substitution` (same class, same reader); `left_open` removed, heredoc `$(` runs read via `context_scan` with fail-closed to heredoc end on `case` / > JOINED_LINES; harmless refusal pinned (stderr redirect of a heredoc opener, `case` run) |
| #581 | local adaptation | inline implementation, no specialist dispatch; eleven independent review rounds (1–7 on d1e8d5d, 8–11 on the N2 delta), each blocking finding fixed; N2 closed structurally: a group opened after a pipe whose closer pipes on keeps its prints on the log (`piped_groups`/`piped_prints`, as base read it), `command_word` skips the assignments and wrappers bash skips and fails closed where it can't decide; **accept regression vs base, documented (N1):** a file written by a group after a pipe and read back (`true \| { echo "$V"; } > h; cat h`): base 2 findings, head 0, bash prints — covered by the #517 Not-covered entry, which now names the pipe form; harmless refusals pinned: `\| grep -v cat > f`, `\| "$GREP" q > f`, `\| exec -a n …`, `\| builtin tee`, `true \| { echo "$V"; } \| sed p > f`; `{a[0]}>` added under Not covered; handed to #585: `cat >&2 <(…) \| grep -v q > f` |
| #585 | local adaptation | inline implementation, no specialist dispatch; implementer review rounds R1–R4 without blocking, independent verifier found BLOCKING-1 on 42018a9 (fixed in 7bfb2c6 with `fed_heads`: base's head and the extended one, OR-ed in all four callers) and none on b9ee265; fixes beyond the issue: the #581 base regression `true \| { cat <(echo "$VALUE") >&2; } > f` (dev 2, base 0, head 2); harmless refusals pinned (10, each named in the docstring), e.g. `mapfile -t a < <(echo "$V"; echo b >&2)`, `cat <(echo "$V") >&"$fd" \| grep q > f`; new Not-covered entries (base identical, verified accurate): `{ ( cat ) <<< "$V"; } >&2`, `cat <( ( cat ) <<< "$V" ) >&2`, a pipe or later group continuing on the next line, `{ x=$(cat >&2); } <<< "$V" > f`, a leading dup to a quoted/escaped stderr target (wording narrowed to the leading redirect by the orchestrator in 99ae486) |
| #586 | local adaptation | inline implementation, no specialist dispatch; implementer review rounds 1–7 found blocking forms fixed in ca394b8…44cde41 (44cde41 also OR-s every earlier flat reading, never looser than a prior state), round 8 and the independent verifier found none; harmless refusals pinned in `test_issue_586_a_harmless_use_is_refused` and named in the docstring (e.g. `if true; then x=a; fi`, `true && x=a`, `local` outside a function, `declare -i`, `x[0]=a`, function defined before the assignment, nesting deeper than HOLDING_DEPTH 100); existing tests moved assignments before their use; new Not-covered entries (base identical): prints in EXIT-trap and `eval` text, `exit` redefined via `BASH_ENV`/`BASH_FUNC_exit%%`; no `GAPS` change |

## Requirement coverage

| Member | Covered or fallback | Coverage check or the requirement it added |
|---|---|---|
| #582 | covered | R1–R6 via `issue_582` tests (refusals, after= tests, reader tests, harmless pins); R1 remainder N1 listed under Not covered; R7 belongs to #586 |
| #581 | covered | R1–R6 for the #581 form families via `issue_581` tests (321: refusals per family incl. comment forms and N2 prefix/wrapper forms, `command_word` reader tests, read-back excuse per form, harmless pins); read-back remainder (N1) and `{a[0]}>` listed under Not covered |
| #585 | covered | R1–R6 for the four forms and their families via `issue_585` tests (359: 146 refusals incl. the 32 BLOCKING-1 forms, two-head and sink tests, harmless pins, linear-time test); remainder listed under Not covered |
| #586 | covered | the four forms and their families (position, quoted/commented assignment text, branches, loops, functions, `&&`/`||`, declaration builtins) via `issue_586` tests (202 incl. harmless pins and linear-time test); loops and functions documented per R7 in the docstring; remainder under Not covered |

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| #582 V1 BLOCKING (b2c7758): `x=; echo "a ${x:-'}$VALUE'}"` accepted on head, refused on develop, bash prints `a '}SECRETX'` | member-slice verifier r1 | fixed in d26c146 (`DEFAULT_WORD` in `shell_refs`); verifier r2: all 33 bash-printing operator cells refused | reproduced by orchestrator via CLI on scratch wfrepo: head exit 0 → after fix exit 1, develop exit 1 | — |
| #582 V2 (R4): heredoc `$(` run with `# )`, `$(echo a # )`, `case`, > 50 lines accepted after GAPS entry removal | member-slice verifier r1 | fixed in d26c146; verifier r2: all refused | verifier probes u1–u4 | — |
| #582 N1 non-blocking, pre-existing (develop identical): heredoc `$(` run ends early on nested heredoc, `${x:-)}`, `$'\')'`; code context refuses the same forms | member-slice verifier r2 | documented under Not covered (#582 bullet); evidence for the structural-cause issue (one shared lexer) | reproduced by orchestrator: `cat > f <<EOF\n$(cat <<X\n)\nX\necho "$VALUE" >&2)\nEOF` head exit 0, develop exit 0, bash prints SECRETX | structural-cause issue (bundle step) |
| #582 notes, pre-existing (develop identical): `"a $(echo "${x:-'$V'}")"`, `${x[0]:-'$V'}`, `: "${x:?$V}"` on stderr, `tee >(cat >&2) <<< "$V"`, `diff <(echo a) <(echo "$V")`, `{ echo "$V"; } >&2 \| > f cat` | member-slice verifier r1/r2 | out of #582 scope; carried into the structural-cause issue | verifier probes t*.txt, u*.txt | structural-cause issue (bundle step) |
| #581 N2 BLOCKING (bf967db): `true \| { echo "$VALUE"; } \| x=1 tee /dev/stderr > f` accepted on head, refused on base, bash prints | member-slice verifier (bf967db) | fixed in 0082291 → 3c5145a/d112933 (structural); delta verifier on 2797a96: 2/2/2 (head/base/develop) | reproduced by orchestrator before fix: head 0, base 1, bash prints SECRETX | — |
| #581 reviews 8–10 BLOCKING (0082291, 1187c77, 3c5145a): wrapper/`time`/`nice`/`sh -c`/`dd`/`sed w`/`awk`/`perl` stages and prints moved to an enclosing group accepted | member's independent review agent | fixed in 1187c77, 3c5145a, d112933; review 11: no blocking | reviewer probes, replayed (126 files, ≈11300 bodies): 0 exceptions | — |
| #581 N1 accept regression, documented: read-back of a file written by a group after a pipe (`cat h`, `tee < h`, `head h`, `cp h /dev/stderr`, `cat h >&2`) | member-slice verifier (bf967db) | accepted: covered by the #517 Not-covered entry (now names the pipe form); recorded under Deviations | reproduced by verifier: head 0, base 2 findings, bash prints | structural-cause issue (bundle step) |
| #581 NB-1 non-blocking, pre-existing (develop identical): pipe stage's command word built by glob, brace or backslash-newline (`\| t{e,}e /dev/stderr > f`, `\| /usr/bin/te? /dev/stderr > f`, `\| t\\⏎ee …`) | delta verifier (2797a96) | out of #581 scope, not covered by any Not-covered text; carried into the structural-cause issue | reproduced by orchestrator via CLI: head 0, base 0, develop 0, bash stderr `SECRETX` for both forms | structural-cause issue (bundle step) |
| #581 NB-2 non-blocking, corpus soundness (new in the delta): `doc-file-read-back` also excuses a print that doesn't go through the file when a test compares the file with the value (`echo "$VALUE" > h; if [ "$(cat h)" = "$VALUE" ]; then echo "$VALUE" \| t{e,}e /dev/stderr > f; fi`) | delta verifier (2797a96) | accepted for this bundle: no effect on the five seeds (non-exact read-back accepts that print: 0 per seed; the grammar makes no value-dependent tests); carried into the structural-cause issue as a corpus requirement | reproduced by orchestrator via `Comparison.excuse`: `excuse=doc-file-read-back`; without the comparison `excuse=None` | structural-cause issue (bundle step) |
| #581 NITs: `piped_groups` keys on `id()` of lists freed after `pop` (reuse can only mark a group piped: fail-closed); `echo "echo $VALUE" > h; bash < h` excused as `doc-file-read-back` instead of "what another command prints" (documented either way) | delta verifier (2797a96) | accepted, no accept path | verifier reasoning / excuse() run | — |
| #581 notes, pre-existing (base identical): stage writing its stdin to stderr behind a group without a prior pipe, a subshell after a pipe, or a multi-line `{` group; `{ >&"2" echo }`; `cat <<< "$V" \| if : > h; then cat; fi`; `redirected_groups` quadratic on `} \| } \| …` (bash syntax error only) | member's review agents | out of #581 scope; carried into the structural-cause issue | reviewer probes | structural-cause issue (bundle step) |
| #585 BLOCKING-1 (42018a9): group opened on an earlier line, fed on its closer, with a later pipe stage opening a group closed on the next line (`{⏎cat >&2⏎} <<< "$VALUE" > f \| { cat⏎}`, also `(`, `if`, env-file and step-summary sinks) accepted on head, refused on base/develop, bash prints | member-slice verifier r1 | fixed in 7bfb2c6 (`fed_heads`, OR over base's and the extended head); verifier r2: 0 of 6120 replayed cases miss a base finding | reproduced by orchestrator via CLI: head 0, base 1, develop 1, bash stderr `SECRETX`; after fix head 1 | — |
| #585 NB, pre-existing (base and develop identical): a leading dup to a quoted/escaped stderr target (`x=$(>&"2" echo "$VALUE")`, `{ >&"2" echo "$VALUE"; } > f`, `>&'2'`, `>&\\2`, `1>&"2"`) | member-slice verifier r1 | documented under Not covered; carried into the structural-cause issue | verifier probes (head/base/develop 0, bash prints) | structural-cause issue (bundle step) |
| #585 NIT: the quoted-dup Not-covered entry claimed every position; the same dup after the command word is read | member-slice verifier r2 | fixed by orchestrator in 99ae486 (entry narrowed to the leading redirect) | verifier: `echo "$VALUE" >&"2"` head = base = develop = 2 | — |
| #585 notes, pre-existing (base identical): `closer_fed` reads a function definition's `()` as a subshell closer; `group_reads`/`to_std_stream` read no stderr redirect in substitutions; `substitutions` closes `$(…)`/`<(…)` at a `case` pattern's `)`; escaped backticks in `<(…)` inside backticks unread; RecursionError at ≈250 nested substitutions; six readers each needed their own way into a process substitution because `unquoted` blanks it | member's review agents | out of #585 scope; carried into the structural-cause issue | reviewer probes | structural-cause issue (bundle step) |
| #586 NB, pre-existing (base identical): a function's `local x` re-assigned plainly (`x=a`) still holds for a nested function run after the outer returns (`h() { local x=b; x=a; g() { echo "v=$x"; }; }` / `h` / `g`) | member-slice verifier | `Holding.scoped` checks only the event statement; probably excused by the Not-covered function entry; carried into the structural-cause issue | reproduced by orchestrator via CLI: head 0, base 0, bash prints the preset `v=12345` | structural-cause issue (bundle step) |
| #586 NB, pre-existing (base identical): bare names in arithmetic (`echo "v=$((x))"`, `$[x]`) are never read as references | member-slice verifier | no Not-covered entry; carried into the structural-cause issue | reproduced by orchestrator via CLI: head 0, base 0, bash prints `v=12345` | structural-cause issue (bundle step) |
| #586 NB, pre-existing (base identical): `exit` rebound by sourcing a file the body writes (`printf 'ex%st() { :; }' i > x.sh; . ./x.sh`); EXIT-trap text read before the assignment (excused); `${!z}` (excused); `. /dev/stdin <<< 'x=$VALUE'` (probably `doc-source-stdin`) | member-slice verifier | carried into the structural-cause issue | verifier probes (head 0, base 0, bash prints) | structural-cause issue (bundle step) |
| #586 notes, pre-existing (base identical): `unquoted` and bash read `'` in a quoted `${…#…}` differently (`: "${u#'"'}"; echo "$VALUE" # '` unread on all states); a backtick substitution spanning a newline is not joined (dev/base/head 0, bash prints); `assignments`, `statements_of`, `blocks_of`, `Holding.pattern`, `quote_in_expansion_pattern` each read quoting themselves; `blocks_of` misattributes `coproc`/`time`, `]] then`, multi-line `$(`; `statements_of` splits case patterns at `\|`/`(`; `names_on` reads every name on the print line | member's review agents | carried into the structural-cause issue | reviewer probes | structural-cause issue (bundle step) |
