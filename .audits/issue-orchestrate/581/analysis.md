# Issue Orchestration — Pre-analysis: #581

> Run-scoped artifact of the group `2026-12-14-masking-print-sinks`; removed by the
> group before the bundle merges.

## Issue metadata

- Issue: nolte/gh-plumbing#581 — "fix(workflow-command-masking): a group or descriptor
  redirect is read as taking a print off the log that still reaches it"
- Labels: bug, cicd, security. Author: nolte (owner). Body: 4 form families; comments:
  4 more (seeds 5731/5501/5502, 5901).
- Base: integration tip 16eb088 (develop aa9ea55 + #582).

## Classification

`security` — approved at the group plan gate (`2026-12-14-masking-print-sinks/plan-approval`).

**Asserted cause verified** (harness `scratchpad/581/repro581.py`, base 16eb088 and
develop aa9ea55 identical: all 18 listed forms 0 findings, bash prints the value):

| Form | Measured cause | Owner fixed |
|---|---|---|
| `{ >&2 echo "$V"; } > f` (+ `( )`, `if`, `> /dev/stderr`, `> >(cat >&2)`) | `close()` reads the print's own redirects from the print word on: `text[i:end]` misses `>&2` before it | `_logged_prints`: `command_start`, `commands` map, used in `close()` and the not-logs branch |
| `{ { echo "$V"; } >&2; } > f` (+ `\| cat >&2`, `\| tee /dev/stderr`, `while/until/if … done >&2`) | inner close extends the outer list; the outer `> f` close pops every id again | `close()`: `streamed` set via `closer_streams` (module-level); over lines: `redirected_groups` `streamed` spans |
| `{ echo "$V"; true \| { cat; } > f; }` (+ if/for/case) | `segment_role(' true \| { cat')` = (0,0): opener after the pipe unread, `} > f` pops the outer group | `piped_openers` + `holder` in `_logged_prints` (prints before the opener stay with the enclosing group); over lines `piped_braces` in `redirected_groups` net |
| `echo "$V" {n}> f` | `STDOUT_REDIRECT` matches `}>` | `destination`: `fd_variables_blanked` (word-start `{name}` only) |
| comment 7 `(echo "$V") >&2 \| > f cat` | **partly refuted**: not the redirect before `cat` — `(…) >&2 \| grep -v q > f` hides it too (measured 0 findings, bash prints). Real cause: subshell closer's first stage `>&2` unread | `closer_streams` (first stage) |
| comment 8 `cat >&2 <(printf … "$V") \| > f cat` | `pipes_to_log` reads words[0] = `>`; the `\| grep -v q > f` variant hides it too (cause: `<(` branch ignores cat's own `>&2` when the pipeline doesn't log) | `pipes_to_log` via `command_word` (literal form); the grep variant handed to #585 (its row owns the `<(` branch / cat's own `>&2`) |
| side form `echo "$V" \| > f tee /dev/stderr` | same `pipes_to_log` misread | `command_word` |

Multi-line variants measured on base: `{`/`true | {`/`cat`/`} > f`/`}` accepted (net counted
only `{`-alone lines); `{`/`{`/`echo`/`} >&2`/`} > f` accepted (pre-existing, same class
as the inner-group form). Both fixed in `redirected_groups`.

## Scope

In: the forms above, their owning readers in `scripts/workflow_command_masking.py`,
regression tests, `GAPS` `#581-*`, module docstring. Out: shared lexer; `ambiguous_heredoc_opener`
(same `segment_role` pipeline reading, not a print reader, left as is); `cat >&2 <(…) | grep q > f`
(→ #585); #582/#585/#586.

## Route

Implement directly in the lane (no specialist names the masking guard).

## Requirement coverage

`project/requirements/masking-guard-reads-as-bash.md`, U_gate 0.85 ≥ τ_high: covered.
R1 every #581 form refused (32 parametrised bodies), R2 n/a to #581, R3 all 32 red on
develop and base, R4 four `GAPS` removed, R5 differential below, R6 harmless refusals
documented ("Refused although harmless … #515" list) and pinned, R7 belongs to #586.

## Existing installations / upgrade / rollback

Not applicable: the guard runs only in this repository's CI.

## Results

Final state: commits fccbec3, 09c09cf, e05cfa0, 4621699, a4f1010, 645a911, d1e8d5d on
16eb088. All checks below on **d1e8d5d** (bash oracle in one fixed directory per worker;
the earlier per-case temp dirs exhausted /tmp's inodes and were left in place).

- Red runs of the final tests (`-k issue_581`, 162 cases): develop aa9ea55
  `62 failed, 100 passed`; base 16eb088 `62 failed, 100 passed`; head `162 passed`.
  All 32 issue-form bodies and all review-found bodies are red on both.
- Full suite: on a4f1010 `6051 passed in 496.83s`. On d1e8d5d under load average ~20
  (corpus + differential + review fuzz running): `8 failed, 6081 passed in 1375.37s`;
  the 8 are `test_issue_560_many_shifts_whose_words_run_on_are_read_in_linear_time`
  timing bounds (30 s); alone under the same load base 16eb088 fails 5 and head 3 of
  those 9, i.e. load, not the change. Quiet rerun on d1e8d5d (load ~1.6):
  `6089 passed in 537.13s`, exit 0.
- Corpus (`masking_corpus.main`, 20000 each): seeds 548, 5501, 5502, 5731, 5901 all
  exit 0, no FALSE ACCEPT, no timeout.
- Differential d1e8d5d vs 16eb088 (20000 each): interpreter diffs 0/0/0/0/0; head-only
  accepts 4/3/6/8/6, of which bash prints 1/0/0/0/0 -- the one excused `doc-listing`
  (`declare -p VALUE |& case …`, base refused it for `$x`, which bash writes into `f`);
  head-only refusals 180/171/149/169/175 (bash prints in 66/70/68/66/75); 0 timeouts.
- Guard over `.github/workflows/`: base 16eb088 and head d1e8d5d both exit 0, "Every log
  line, env-file and step-summary write in … prints only masked or constrained values."
- Replay of every review probe (reviews 1-6, own probes; 9685 bodies) with the bash
  oracle: 0 BLOCKING, 0 exceptions, 0 slow, 14 accepted by base and head alike
  (pre-existing, below). Review-7 files: only the file read-back bodies (below).
- `GAPS`: removed `#581-fd-variable-redirect`, `#581-redirect-first-in-group`,
  `#581-inner-group-to-stderr`, `#581-pipe-into-group-to-file`; none renamed.

## Deviations

| Kind | What |
|---|---|
| local adaptation | inline implementation, no specialist dispatch |
| local adaptation | `segment_role` left unchanged; a sibling `piped_openers` reads later pipeline stages, because `segment_role`'s other pipeline caller (`ambiguous_heredoc_opener`) is no print reader and an opener attached to the wrong stage would hand stage-0 prints to the inner group (measured: `echo "$V" \| { x=$(cat); echo "$x" >&2; } > f` must stay refused) |
| local adaptation | comment 7's cause is the closer's own `>&2`, fixed in `close()`; `pipes_to_log` fixed as well (literal form 8, `\| > f tee /dev/stderr`) |
| local adaptation | multi-line `redirected_groups` fixed too (same misread, other reader); needed `streamed` there, else the net fix opened `{`/`true \| {`/`echo`/`} >&2`/`} > f` |
| hand-off (not a structural regression) | `cat >&2 <(printf "$V") \| grep -v q > f` stays accepted (develop identical): `<(` branch, #585's row |
| local adaptation | a closer piping into a compound (`} \| { : > h; cat; }`) keeps the group's prints on the log, on one line (`close()`) and over lines (`redirected_groups`); also closes the base-identical `{ echo "$V"; } \| { : > h; cat; }`; new harmless refusal `{ echo "$V"; } \| { cat > h; }`, documented and pinned |
| documented gap (not a regression) | `true \| { echo "$V"; } > h; cat h` (base 2, head 0, bash prints): a file written and read back, already "Not covered" (`echo "$V" > f; cat f`), base accepts every unpiped form of it |

## Findings

| Finding | Source (head) | Outcome |
|---|---|---|
| BLOCKING: `{`/`echo a`/`}`/`echo "$VALUE"`/`true \| {`/`cat`/`} > f` accepted (piped `{` lowered `net`, closer paired with a closed group) | review 1, fccbec3 | 09c09cf (phantom opener) |
| NON-BLOCKING: quadratic `holder`/`command_start` | review 1, fccbec3 | 09c09cf |
| BLOCKING: phantom consumed when the piped `{` closes inside a line (`cat; }`, `}; }`) | review 2, 09c09cf | e05cfa0: base pairing restored; a pair around a line with a piped `{` covers nothing (refuses ≥ base) |
| pre-existing (base identical): `{`/`true \|`/`{`/`cat; }`/`}`/`echo "$V"`/`g() {`/`true`/`} > f` | review 2 | named under "Not covered" |
| BLOCKING: `{ echo "$VALUE" \| { cat; } >&2; } > f` class (print feeding a piped group) | review 3, e05cfa0 (since fccbec3) | 4621699 (`feeds` on closer_streams) |
| NON-BLOCKING: `redirected_groups` quadratic on `} \| } \| … cat >&2` (bash syntax error only) | review 3 | open, not fixed |
| BLOCKING: `{ echo "$VALUE" \| { true; cat >&2; }; } > f` class (fed group's statements print to stderr) | review 4, 4621699 (since fccbec3) | a4f1010: every print feeding a group opened after a pipe stays on the log (as 16eb088 read it) |
| pre-existing (base identical): `{ echo "$V" \| ( cat >&2 ); } > f`, pipe at line end then group, `cat >&2 <(…) \| grep -v q > f` | reviews 3/4, own probes | the last handed to #585; others carried to the structural-lexer issue |
| BLOCKING: closer pipes into a compound whose first statement writes a file (`true \| { echo "$VALUE"; } \| { : > h; cat; }`, 13 bodies; the closer's statement ends at the compound's `;`) | review 5, a4f1010 | 645a911 (`pipes_into_compound` in `close()`) |
| BLOCKING: same with a pipe in the compound's first statement (`… \| { true \| : > h; cat; }`, 13 bodies) | review 6, 645a911 | d1e8d5d (every stage after the closer; also `redirected_groups` over lines) |
| no BLOCKING (1853 bodies) | review 7, d1e8d5d | -- |
| NON-BLOCKING: file read-back `true \| { echo "$V"; } > h; cat h` | review 7 | documented gap, see Deviations |
| pre-existing (base 0, head 0): `{ >&"2" echo "$V"; } > f`, `echo "$V" {a[0]}> f`, `\| x=1 tee /dev/stderr > f`, `\| command tee /dev/stderr > f`, `cat <<< "$V" \| if : > h; then cat; fi`, pipe at line end then `{ cat; } >&2` inside `} > f`, `{` left open after `&&` over lines, inner group over lines piping into a compound with `cat >&2` inside an outer `} > f` | reviews 5-7, replay | carried to the structural-lexer issue |
