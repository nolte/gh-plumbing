# Issue Orchestration — Pre-analysis: #585

> Run-scoped artifact of the group `2026-12-14-masking-print-sinks`; removed by the
> group before the bundle merges.

## Issue metadata

- Issue: nolte/gh-plumbing#585 — the guard misses three forms in which bash prints the
  value: `( cat >&2 ) <<< "$VALUE" > f; echo a`, `y=$(cat <(echo "$VALUE" >&2))`,
  `{ cat <(echo "$VALUE") >&2; } > f`. Author nolte (owner), trusted. Plus the form
  handed over from #581: `cat >&2 <(…) | grep -v q > f`.
- Base: integration tip aed6cf9 (develop aa9ea55 + #582 + #581). Branch
  `fix/2026-12-14-masking-print-sinks--585`.

## Classification and authorisation

`security`, approved at the group plan gate: `authorised_by:
2026-12-14-masking-print-sinks/plan-approval` (resolved: the group artifact carries the
approval and lists #585). Decomposition stays inside #585's matrix row (wcm
`printed_segment`/fed group, `_read_substituted_log_prints`, `close()`/`<(` branch,
docstring entries; tests in `test_workflow_command_masking.py`; no `GAPS` entry
exists).

## Asserted causes verified (before the first tracked change)

Measured with `scratchpad/585/probe.py` (guards: develop copy aa9ea55, base aed6cf9, bash
`--noprofile --norc -eo pipefail` in one fixed dir per thread):

| Form | dev / base findings | bash | Measured cause | Owner fixed |
|---|---|---|---|---|
| `( cat >&2 ) <<< "$VALUE" > f; echo a` | 0 / 0 (alone: 1 / 1) | prints | `sink_units` marks the line (`closer_fed` + `group_reads`), but `Checker.printed_segment(unit, grouped=True)` counts the line whole only where neither reading finds a print; `echo a` narrows it to that statement | `Checker.fed_sink`: such a line counts whole, whatever print it holds |
| `y=$(cat <(echo "$VALUE" >&2))` | 0 / 0 (`cat <(…)` alone: 2 / 2) | prints | `_read_substituted_log_prints`: `to_std_stream(body)` reads `unquoted(body)`, which blanks the `<(…)` with its `>&2`; `deeper` reads only `$(`/backticks | `captured_to_std_stream` (body or a nested process substitution) |
| `{ cat <(echo "$VALUE") >&2; } > f` | 0 / 0 (`cat <(…) >&2` alone: 2 / 2) | prints | `close()` keeps a held print only by its own statement (`echo "$VALUE"` inside the `<(`), not by the `cat` that prints it | `readers` map (cat's stage to pipeline end) read in `close()` besides the print's own statement |
| `cat >&2 <(printf … "$VALUE") \| grep -v q > f` (from #581) | 0 / 0 | prints | the `<(` branch reads a `<(` only where the pipeline logs; cat's own `>&2` before the pipe unread (a print's is read, #517) | `<(` branch: cat's stage before a pipe read for stderr |

## Fix (root, in the responsible readers)

- `Checker.fed_sink` / `names_on`: a line feeding an input to a group on its closer whose
  commands print to stderr (or write an env file / the summary) counts whole.
- `fed_inside_substitution`: the same group inside a `$(…)`, backtick or `<(…)` (base
  read none: `x=$( ( cat >&2 ) <<< "$V")`); used by `sink_units` and `fed_sink`.
- `fed_statement_end`: the fed group is read to its statement's end, through groups,
  compounds and subshells later stages open (`( cat ) <<< "$V" >&2`, `| { cat; } >&2`;
  base read only up to the input).
- `captured_to_std_stream`: a `$(…)`/backtick body, and now a `<(…)` no `cat` reads,
  count every print where the body or a nested process substitution sends anything to
  stderr (union with the old per-print reading); such prints are `streamed`, so a
  group's file redirect around the statement doesn't drop them.
- `processed_log_prints`: a print a `$(…)` inside a `<(…)`/`>(…)` sends to stderr, at
  any depth, counts in the enclosing `$(…)` and the `<(` branch.
- `_logged_prints`: `readers` (cat's stage to its pipeline's end) kept in `close()`
  besides the print's own statement; in the not-logging case cat's stage before a pipe
  is read for stderr (on the last stage the redirect order decides, as for a print).
- Docstring: module "prints to the log" list (process substitution, fed closer),
  substitution paragraph, "Not covered" fed-group entry, "Refused although harmless"
  entries (#585 examples).

## Requirement coverage

`project/requirements/masking-guard-reads-as-bash.md`, `U_gate` 0.85 ≥ τ_high: covered.
R1 every form refused (114 parametrised bodies) or named under "Not covered"; R2 n/a;
R3 red on develop and base (below); R4 no `GAPS` entry for these forms (none added,
none removed); R5 differential below; R6 harmless refusals documented and pinned; R7
belongs to #586.

## Existing installations / upgrade / rollback

Not applicable: the guard runs only in this repository's CI.

## Results

Commits on aed6cf9: ff76340 (fix), d92d5e7 (review 1), a8cfaa4 (review 2), 42018a9
(review 3), 7bfb2c6 (independent verification, blocking). Red/green, suite, corpus,
differential and guard below on the final head **7bfb2c6** (identical corpus and
differential counts on a8cfaa4 and 42018a9); runtime on a8cfaa4 and in review 4. bash oracle in one fixed directory per worker
(`scratchpad/585/oracle.py`, `run_corpus.py` patches `masking_corpus.output`); no
per-case temp dir.

- Red/green `-k issue_585` (359 cases, final tests): develop aa9ea55 `157 failed, 202
  passed`; base aed6cf9 `158 failed, 201 passed`; head `359 passed`. Every one of the
  114 refusal bodies of the issue's family fails on base; on develop 113 (`true | { cat <(echo "$VALUE") >&2;
  } > f` is refused on develop, lost on base by #581, refused again). The passes on
  develop/base are the "without a value" pins, the bodies bash keeps off the
  log, and the 32 verification bodies (fed closer on an earlier line beside a later
  stage's group closed on the next line), which base and develop refuse and 42018a9
  lost: on 42018a9 the new tests give `37 failed, 321 passed`.
- `-k "issue_581 or issue_582"`: `374 passed, 5048 deselected in 10.64s`.
- Full suite (`PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m
  pytest scripts/tests -q -p no:cacheprovider`): `6622 passed in 644.18s (0:10:44)`.
  (Earlier: 42018a9 `6552 passed in 481.49s`, a8cfaa4 `6541 passed in 448.80s`, ff76340 `6453 passed in 487.30s`, d92d5e7 `6499 passed in 582.45s`.)
- Corpus (`masking_corpus.main`, 20000 each, head): 548 `6719 accepted / 13281
  refused`, 5501 `6755 / 13245`, 5502 `6720 / 13280`, 5731 `6671 / 13329`, 5901 `6638
  / 13362`; all `EXIT 0`, 0 FALSE ACCEPT, 0 timeouts.
- Differential head 7bfb2c6 vs base aed6cf9 (`scratchpad/585/diff.py`, 20000 each):

  | seed | interpreter diffs | head-only accepts (bash prints) | head-only refusals (bash prints) |
  |---|---|---|---|
  | 548 | 0 | 0 (0) | 2 (0) |
  | 5501 | 0 | 0 (0) | 3 (0) |
  | 5502 | 0 | 0 (0) | 1 (0) |
  | 5731 | 0 | 0 (0) | 3 (0) |
  | 5901 | 0 | 0 (0) | 5 (1) |

  No lost finding, interpreter detection unchanged. The one head-only refusal bash
  prints from is a gain (`echo "a $x" >&2; { cat; } <<< "$VALUE"`: base charged only
  `echo`'s statement). The 13 quiet head-only refusals: 3 the captured `<(...)` rule
  (`<(>&1 echo …)`, `<(> >(cat) echo …)`: a body sending anything to a stream, as `$(echo
  "$V" >&1)` is refused already), 9 the fed-closer whole-line reading (a closer's tail
  `| tee >(cat …)` read by `group_reads`; several via `f1 () {`, whose `)` `closer_fed`
  reads as a subshell's -- pre-existing misread), 1 cat's own `> f >&2` behind a
  statement `-e` never reaches.
- Guard over `.github/workflows/` (`python3 scripts/workflow_command_masking.py --root
  .`): `Every log line, env-file and step-summary write in . prints only masked or
  constrained values.` exit 0 (base identical).
- Runtime (seconds, base / head, sizes 500 / 1000 / 2000): group of `cat <(…) >&2`
  0.30/0.38, 0.60/0.76, 1.20/1.51; `cat >&2 <(…) | grep` per statement 1.03/0.95,
  1.54/1.84, 2.93/3.92; fed lines with a print 0.71/0.64, 1.42/1.28, 2.86/2.61; `$(` of
  `<(…)` 0.42/0.58, 0.83/1.17, 1.66/2.30; fed closer with N later groups 0.24/0.27,
  0.48/0.54, 0.97/1.07; review 2's pipeline in `$(…<(x=$(…` 0.30/0.39, 0.60/0.78,
  1.17/1.56. Linear; pinned by `test_issue_585_long_lines_are_read_in_linear_time`.
  Nesting `$(cat <(` 20/40/60/80 deep: base 0.07/0.25/0.45/0.67, head 0.09/0.30/0.65/0.95
  (quadratic in depth on both); about 125+ levels of `$(cat <(` (≈250 nested
  substitutions) raise RecursionError on base and head alike (pre-existing).

## Harmless refusals added (documented, pinned)

`test_issue_585_a_print_bash_keeps_off_the_log_is_refused_although_harmless`:
`mapfile -t a < <(echo "$V"; echo b >&2)`, `y=$(cat <(echo "$V"; echo b >&2))`, `cat
<(echo "$V"; echo b >&2) | grep q > f`, `{ cat <(echo "$V"; echo b >&2); } > f`,
`x=$(true <( ( cat >&2 ) <<< a)); echo "$V" > f`, `y=$(cat <(echo "$V" 2>&1 >&2))`, `{
cat <(echo "$V") 2>&1 >&2; } > f`, `cat <(echo "$V") 2>&1 >&2 | grep q > f`, `{ cat
<(echo "$V") >&2; } > f 2>&1`, `cat <(echo "$V") >&"$fd" | grep q > f`. Each mirrors a
form already refused for a print or a `$(...)`; docstring "Refused although harmless"
entries (#515 substitution list, #517 stage list, #520 whole-line list, group `2>&1`
list) name them.

## Not covered (added to the docstring, base identical)

A duplication to stderr whose target is quoted or escaped (`>&"2" echo "$V"`, `>&'2'`,
`>&\2`, `1>&"2"`, in `x=$(...)` or a group too; independent verification).

A group fed on its closer whose output an enclosing group sends to stderr (`{ ( cat )
<<< "$V"; } >&2`) or a `cat` prints from a `<(...)` (`cat <( ( cat ) <<< "$V" ) >&2`),
whose closer's pipe or a later stage's group goes on on the next line (`( cat ) <<< "$V"
|`, then `cat >&2`; `| { cat`, then `} >&2`), or which prints to stderr only from a substitution in it (`{ x=$(cat
>&2); } <<< "$V" > f`). `grep . <(echo "$V") >&2 | grep q > f` stays under the existing
"`<(...)` read by a command other than `cat`" entry.

## Deviations

| Kind | What |
|---|---|
| local adaptation | inline implementation, no specialist dispatch (no agent names the masking guard) |
| local adaptation | family generalisation beyond the three literal forms, same readers: fed group inside a substitution (`fed_inside_substitution`), closer tail after the input (`fed_statement_end`), `<(…)` no `cat` reads read as a `$(…)` (body-wide stderr, `streamed`), `$(…)` in `<(…)` at any depth (`processed_log_prints`) |
| local adaptation | `group_reads` not widened to substitutions inside a group body: it also feeds the heredoc reading in `logical_lines` (interpreter detection), so the form is named under "Not covered" instead |
| none | no `GAPS` change (no entry existed for these forms) |

## Reviews

| Round | On | Outcome |
|---|---|---|
| 1 | ff76340 | no BLOCKING (780 combinatorial + ~230 single forms; interpreter identical; linear). Non-blocking, base identical: captured `<(` prints dropped by a group's file redirect; `$(` in `<(` in `$(`; fed closer's own `>&2`/pipe after the input; new undocumented harmless refusals (`cat >&2 <(…) > f`). All fixed in d92d5e7 (`streamed`, closer tail, cat stage only before a pipe) |
| 2 | d92d5e7 | no BLOCKING (4500 redirect bodies, 1086-body sweep, interpreter identical). Non-blocking: new quadratic path in the per-print read of `_read_substituted_log_prints` (fixed in a8cfaa4 by `processed_log_prints`, which replaces it); `fed_statement_end` stopping at a later stage's `(`/`;` (fixed: depth walk); `$(…)` in `<(…)` with prefix/group/compound redirect (fixed: `processed_log_prints`); enclosing group, next-line pipe, substitution in group body (named under "Not covered") |
| 3 | a8cfaa4 | no BLOCKING (2342 + 27171 earlier bodies, 2983 fuzz, 1252 targeted on the removed per-print read and `fed_statement_end`; 0 cases head 0 where d92d5e7 or base refused; interpreter identical; `fed_statement_end` and `processed_log_prints` linear). Non-blocking, base identical: a `case` pattern's `)` in a later stage ended the fed closer's statement (fixed in 42018a9: a `)` no `(` after the input opened ends nothing); `cat <( ( cat ) <<< "$V" ) >&2` and a later stage's group continued on the next line (named under "Not covered" in 42018a9); nit: escaped backticks in `<(...)` in backticks (pre-existing, below) |

| verification | 42018a9 | BLOCKING-1 (independent verifier): a group opened on an earlier line and fed on its closer, beside a later stage's group that closes on the next line (`{`, `cat >&2`, `} <<< "$VALUE" > f \| { cat`, `}`; also `(`, `if`, `< <(...)`, env-file and summary sinks): head 0, base/develop 1, bash prints. Cause: `fed_statement_end` returned `len(text)`, the extra `{` in the head balanced the closer in `ClosedGroups.group_reads`, the walk back to the opener stopped. Fixed in 7bfb2c6: `fed_heads` gives every reader (`fed_inside_substitution`, `fed_logs`, `sink_units`, `fed_sink`) base's head and the extended one, ORed: monotone over base |
| 4 | 7bfb2c6 | no BLOCKING (44 targeted, ~5000 fuzz bodies over 3 seeds: 0 head < base/dev, 0 head < 42018a9; `group_reads` uncached per head; runtime as base). Non-blocking: a missing line break in the test list (fixed); the quoted-dup Not-covered entry |

## Findings for the structural-cause issue (one shared shell lexer)

- `closer_fed` reads a function definition's `()` as a subshell's closer (`f1 () {
  cat <(…) … }`): its inputs are taken as fed to a closer (pre-existing; now visible as
  harmless refusals through the closer-tail reading).
- `group_reads`/`to_std_stream` don't read stderr redirects inside a substitution of
  the text (`{ x=$(cat >&2); } <<< "$V" > f`), and the closer reading stops at its line
  (`|` then `cat >&2` on the next line) and doesn't see enclosing groups.
- `substitutions`/`_skip_balanced` close a `$(...)`/`<(...)` at a `case` pattern's `)`
  (`x=$({ cat; } <<< "$V" | ( case x in x) cat;; esac ) >&2)` and the same in a
  `<(...)` stay unread, base identical; `(x)` patterns are read).
- A dup target that is quoted or escaped (`>&"2"`, `>&'2'`, `>&\2`) is read as written,
  not after quote removal (base identical).
- Escaped backticks in a `<(...)` inside backticks (``y=`cat <(x=\`echo "$V" >&2\`)` ``)
  are not read as a substitution (base identical, review 3 nit).
- RecursionError at about 250 nested substitutions in `substitutions`/`_skip_balanced`
  (base identical; a crash, not a silent accept).
- Pre-existing quadratic per-print `to_std_stream` in the `<(` branch's not-read path
  (`true <(x=$(echo … | echo … >&2))`, review 2: base 11.2 s at n=2000).
- Six readers again disagree on one construct here: `unquoted` blanks `<(…)`, so
  `to_std_stream`, `group_reads`, the substituted reader and `close()` each needed their
  own way into the process substitution.
