# Issue Orchestration — Pre-analysis: #586

> Run-scoped artifact of the group `2026-12-14-masking-print-sinks`; removed by the
> group before the bundle merges.

## Issue metadata

- Issue: nolte/gh-plumbing#586. The guard trusts a name as a constant, or as a file
  target, wherever an assignment to it stands anywhere in the body. An earlier step's
  `$GITHUB_ENV` line can set the name for this step (`x=<secret>`, `f=/dev/stderr`),
  so a use above the assignment, or one the assignment doesn't reach, prints that
  value. The issue's forms:
  - `echo "$VALUE" > "$f"`, then `f=g`
  - `echo "v=$x"`, then `x=a`
  - text in quotes or a comment read as an assignment (`echo "; f=a"`,
    `echo a # ; f=a`)

  Author nolte (owner), trusted.
- Base: integration tip f8852ff (develop aa9ea55 + #582 + #581 + #585). Branch
  `fix/2026-12-14-masking-print-sinks--586`.

## Classification and authorisation

- Class: `security`, approved at the group plan gate.
- `authorised_by: 2026-12-14-masking-print-sinks/plan-approval`, resolved: the group
  artifact carries the approval and lists #586.
- Decomposition stays inside #586's matrix row:
  - in `scripts/workflow_command_masking.py`: `assignments`, the constant rules in
    `Checker` (`clean_shell`, `constant_shell`, `clean_summary`), `_mask_statement`,
    `file_target_names` and the docstring;
  - the tests in `test_workflow_command_masking.py`;
  - no `GAPS` entry exists for these forms.

## Asserted causes verified (before the first tracked change)

Measured with `scratchpad/586/h.py`:

- guards: the develop copy aa9ea55, the base f8852ff, and head before the change;
- bash oracle `scratchpad/586/oracle.py`, one fixed directory per worker thread;
- names preset as an earlier step's `$GITHUB_ENV` would set them (`f`, `g` =
  `/dev/stderr`, `d=/dev`, `x`, `y` = marker).

| Form | dev / base findings | without the assignment | bash | Measured cause |
|---|---|---|---|---|
| `echo "$VALUE" > "$f"`, `f=g` | 0 / 0 | 3 / 3 | prints | `file_target_names` trusts a name with a literal assignment anywhere, without position |
| `echo "v=$x"`, `x=a` | 0 / 0 | 1 / 1 | prints | `Checker.clean_shell` / `constant_shell` / `clean_summary`: `everywhere` (every assignment literal) with no position |
| `echo "; f=a"`, `echo "$VALUE" > "$f"` | 0 / 0 | 3 / 3 | prints | `assignments()` matches `ASSIGNMENT` on raw text: `[('f', 'a"')]` |
| `echo a # ; x=a`, `echo "v=$x"` | 0 / 0 | 1 / 1 | prints | the same, in a comment |

## Fix (root, in the responsible readers)

- **`assignments()`** reads an assignment only where bash reads a word: the name must
  stand outside quotes, `$(...)` and comments (by `unquoted(code_of(text))`).
  - Text shaped like an assignment elsewhere is kept as an assignment of unknown value
    (rhs `None`), not dropped.
  - So a quote the guard misreads fails closed: it neither yields a literal nor
    loses one (review 1).
- **New class `Holding`**: an assignment holds for a use only where it always runs
  before it.
  - **What counts as running always.** In `assigning`, the statement is assignment
    words alone, in the same shell.
    - It is not after `&&`/`||`, in a pipeline, in the background, a command prefix
      or in a backtick.
    - It is not `local` outside a function.
    - It is not a declaration with an option other than plain attributes
      (`declare -p`, `export -f`, `-n`, `-i`).
    - It is not an append or an element (`x+=a`, `x[1]=a`, `x[1+a[0]]=b`).
  - **Dominance** (`held`, `dominated`). The assignment stands before the use in
    blocks that all enclose it.
    - Or an `if` with an `else`, or a `case` with a `*` arm, sets the name in every
      branch or leaves (`sets`).
    - Leaving means `exit`, or `return` in a function body, and only where the body
      doesn't rebind exit/return: `LEAVE_REBIND` covers `exit()`, `function exit`,
      `enable`, aliases.
    - A `case` pattern counts as `*` only if it is written exactly `*` (raw text):
      a quote, escape or expansion means no `*`.
    - A compound that is a function's body (`f() if ...`) holds nothing.
  - **Locals.** A function's `local`/`declare`/`typeset` (without `-g`) doesn't hold
    in a function defined in it (`scoped`, `nested`), nor for a trap's or `eval`'s
    text (`deferred`).
  - **Blocks** come from `blocks_of`.
    - Where they can't be attributed, a `$(` or quote over lines is joined into one
      line (`joined_runs`).
    - A use on a run's later line needs every statement from the run's start held.
    - Otherwise nothing holds.
  - **Misread quote.** A body with a `'` that bash opens in a double-quoted `${...}`
    and the guard doesn't (`quote_in_expansion_pattern`) holds nothing.
    - The check is the OR of a nested reading and three flat readings: the line
      counts if any of them finds such a quote.
    - The nested reading tracks `"`, `${`, `$(` and backtick frames, and reads
      `$'` as ANSI-C per place, only after an odd run of unescaped `$`.
  - **Cost.** Events are cached per name, and the divergence block is read by
    bisection, so the cost is linear. Depth is bounded by `HOLDING_DEPTH` = 100
    (deeper refuses).
- **Users of `Holding`:**
  - `Checker`: `clean_shell`, `constant_shell` and `clean_summary` refuse a name where
    `holding.held(name, k)` fails;
  - `_mask_statement` reads `assigning` (`single`);
  - `file_target_names` drops a name one use of which isn't held.
- **Docstring:**
  - constant rule, with the loop and function reading (R7);
  - file-target paragraph and summary bullet;
  - "Not covered": which branch runs, and the harmless refusals;
  - EXIT trap/eval;
  - `BASH_ENV`/`BASH_FUNC_exit%%`.

## Loops and functions (R7, as the docstring states it)

- **Loops.** A loop body's assignment holds for its lines below it, not for those
  above it. The first pass reads the value from before.
- **Functions.** A function body is read where it stands.
  - An assignment before the definition, in blocks around it, holds for the body.
  - One after the definition doesn't hold, even where every call follows it: calls
    aren't followed, so this fails closed.
  - One inside the body doesn't hold for a use outside it.
  - A function's local doesn't hold in a function defined inside it.

## Requirement coverage

`project/requirements/masking-guard-reads-as-bash.md`, `U_gate` 0.85 ≥ τ_high: covered.

| Id | Coverage |
|---|---|
| R1 | Every form refused (`ISSUE_586_REFUSED`, parametrised) or named under "Not covered" |
| R2 | n/a |
| R3 | Red on develop and base (below) |
| R4 | No `GAPS` entry for these forms |
| R5 | Differential below |
| R6 | Harmless refusals documented and pinned (`test_issue_586_a_harmless_use_is_refused`) |
| R7 | Docstring constant rule and `Holding.held` (section above) |

## Existing installations / upgrade / rollback

Not applicable: the guard runs only in this repository's CI.

## Results

Commits on f8852ff, all checks below on the final head **44cde41**:

| Commit | Content |
|---|---|
| 1033234 | fix |
| 81b3d44 | return/local, linear Holding |
| 8680e6e | exit/return rebind |
| ca394b8 | review 1 |
| 946dfb5 | review 2 |
| 285ef5c | review 3 |
| c8ae374 | review 4 |
| 31d90c8 | review 5 |
| d68b0db | review 6 |
| 44cde41 | review 7 |

The bash oracle runs in one fixed directory per worker (`scratchpad/586/oracle.py`);
there is no per-case temp dir.

### Red/green `-k issue_586` (final tests, 202 cases)

| Guard | Result |
|---|---|
| develop aa9ea55 | `143 failed, 59 passed, 5419 deselected in 335.47s (0:05:35)` |
| base f8852ff | `143 failed, 59 passed, 5419 deselected in 188.14s (0:03:08)` |
| head | `202 passed, 6619 deselected in 29.70s` |

The 59 passes on develop and base are:
- the "holds" list (bodies that must pass);
- the `assignments` reader cases base already reads alike;
- the timing test.

### The other members and the full suite

- `-k "issue_581 or issue_582 or issue_585"` on head: `733 passed, 6088 deselected in 88.47s (0:01:28)`.
- Full suite (`PYTHONDONTWRITEBYTECODE=1 PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests -q -p no:cacheprovider`): `6821 passed in 1336.08s (0:22:16)`.
  - The run time is long because the review agent and the corpus ran in parallel.
  - Earlier full runs: ca394b8 `6785 passed in 315.44s`; 81b3d44 `1 failed, 6757 passed` (the #576 `step` fixture, fixed in 8680e6e).

### Corpus (`masking_corpus.main`, 20000 each, head)

| Seed | Accepted / refused |
|---|---|
| 548 | `6680 / 13320` |
| 5501 | `6723 / 13277` |
| 5502 | `6681 / 13319` |
| 5731 | `6641 / 13359` |
| 5901 | `6604 / 13396` |

All five runs ended with `EXIT 0`, 0 FALSE ACCEPT and 0 timeouts.

### Differential head 44cde41 vs base f8852ff (`scratchpad/586/corpus/diff.py`, 20000 each)

For a head-only refusal the oracle runs a second time, with the names preset as an earlier step's `$GITHUB_ENV` would set them (`x`, `y` = marker; `f`, `g`, `h` = `/dev/stderr`).

| Seed | Interpreter diffs | Head-only accepts (bash prints) | Head-only refusals | Bash prints | Prints with names preset |
|---|---|---|---|---|---|
| 548 | 0 | 0 (0) | 39 | 0 | 24 |
| 5501 | 0 | 0 (0) | 32 | 1 | 19 |
| 5502 | 0 | 0 (0) | 39 | 0 | 29 |
| 5731 | 0 | 0 (0) | 30 | 0 | 18 |
| 5901 | 0 | 0 (0) | 34 | 1 | 20 |

- No finding was lost, and interpreter detection is unchanged.
- **Gains, 112 bodies:**
  - 110 are the #586 class: bash prints the preset value. They come from a use above the assignment, a pipeline assignment (`x=a | ...`), a function body, a loop body below the use, an append, or an element.
  - 2 bodies print even without the preset names. Base refused nothing in them; head now refuses `x` there.
- **Quiet refusals, 62 bodies.** The name is no longer held, and bash keeps the print off the log, because the print goes to a file or its branch doesn't run. Base refuses the same print route for a name that isn't constant. These are the harmless refusals listed below.

### Guard and runtime

- Guard over the repository (`python3 scripts/workflow_command_masking.py --root .`): `Every log line, env-file and step-summary write in . prints only masked or constrained values.`, exit 0.
- **`Holding` alone** (`scratchpad/586/perf2.py`, n = 1000 / 2000 / 4000, ca394b8) is linear. It is pinned by `test_issue_586_holding_is_read_in_linear_time`.

  | Shape | n = 1000 | n = 2000 | n = 4000 |
  |---|---|---|---|
  | uses | 0.05 | 0.10 | 0.19 |
  | case | 0.18 | 0.32 | 0.65 |
  | elif | 0.19 | 0.32 | 0.69 |
  | branches | 0.19 | 0.32 | 0.65 |
  | runs | 0.15 | 0.29 | 0.54 |
  | nested40 | 0.16 | 0.33 | 0.63 |
  | interleaved | 0.25 | 0.51 | 0.91 |

- **Full audit**, base / head in seconds (`perf.py`, ca394b8; later commits change only the per-line scanner):

  | Shape | n = 100 | n = 800 |
  |---|---|---|
  | straight | 0.10 / 0.12 | 0.82 / 0.97 |
  | file targets | 0.05 / 0.06 | 0.42 / 0.52 |
  | joined runs | 0.34 / 0.36 | 2.50 / 2.89 |
  | branch assigns then uses (quadratic on base too) | 0.66 / 0.71 | 37.58 / 44.51 |
  | case arms | 0.48 / 0.57 | 23.27 / 34.27 |
  | nested ifs | 0.76 / 0.26 | 64.66 / 3.04 |

  Head costs about 1.2× base where both are quadratic. The quadratic part (`clean_shell` → `in_subshell`) predates #586. On nested ifs head is faster than base.
- **Inodes:** `df -i /tmp` showed `tmpfs 1048576 744089 304487 71%` at the start and `tmpfs 1048576 755056 293520 73%` at the end, after deleting `slots/`, `corpus/run1` and the old suite logs. The rest belongs to other processes.

## Harmless refusals added (documented, pinned)

Pinned in `test_issue_586_a_harmless_use_is_refused`, named in the docstring's
"Not covered" entry (which branch runs). Each refuses a body bash keeps off the log:

- constant conditions: `if true; then x=a; fi`;
- an `if`'s condition list: `if ! x=a; then x=b; fi`;
- an assignment in a group or a branch's group;
- patterns the guard can't read: `a|*)`, `(*)`, `"a")`, `$(...)`, `"a"|*)`;
- a compound in a list: `true && if ...`;
- a function defined before the assignment, or a function body that assigns;
- `coproc` and `time` groups, and `then` right after `]]`;
- `$(x=a; echo "v=$x")`;
- a name a test on a print's line reads;
- a file target used before its assignment;
- nesting deeper than HOLDING_DEPTH;
- `local` outside a function, `declare -p`/`export -n`/`declare -i`;
- `x=a x+=b`, and `x[0]=a`;
- any body with an unclosed `'` in a double-quoted `${...}` pattern.

## Not covered (docstring)

- **EXIT trap or `eval` text.** The guard doesn't read prints there at all; base is
  identical (`trap 'echo "$VALUE"' EXIT`: 0 on dev, base and head). So a function's
  local gone by the time the trap runs (review 2) is covered by that entry.
- **`exit` redefined from outside the body.** `BASH_ENV` or `BASH_FUNC_exit%%` set
  through `$GITHUB_ENV` (review 2, N3).

## Deviations

| Kind | What |
|---|---|
| local adaptation | inline implementation, no specialist dispatch (no agent names the masking guard) |
| local adaptation | existing tests adjusted to the position rule (`z=`/`d=` before a loop; #566 constant test given `x=c` first; three #566 forms moved to #586's harmless pins; the #576 `step` fixture kept, since its quoted awk `x=` is read as unknown, as before) |
| none | no `GAPS` change |

## Reviews

| Round | On | Outcome |
|---|---|---|
| 1 | 81b3d44 | BLOCKING 5. (1) regression: `assignments()` dropped an assignment after a quote `unquoted` misreads (`q="\`echo '"'\`"; x=$y`), now kept as unknown. (2) unreadable case pattern skipped, now must set. (3) `f() if ...` body. (4) outer function's local held in a nested function. (5) `declare -p`/`export -f` counted as assigning. All fixed in ca394b8. Non-blocking: runtime super-linear as in base (`clean_shell`→`in_subshell`) |
| 2 | ca394b8 | BLOCKING 3, none a regression. (1) `*"x")`/`*\x)` read as `*`. (2) local and EXIT trap/eval (cause: trap/eval prints unread, pre-existing, documented). (3) `'` in `"${u#'}"` opens a quote to bash. N1 joined-run later line mapped to the run's start; N2 `held` O(uses × non-dominating events), head still faster than base end to end; N3 BASH_ENV. Fixed in 946dfb5 (N1 too, N3 documented) |
| 3 | 946dfb5 | BLOCKING: `'a\|*'`/`\|*`/quoted subject `in` split into `*`; `${u#"${v#'}"}` unquoted outer; `x+=a`, `x[1]=a` read as always assigning (base too). Fixed in 285ef5c. Note: the reviewer deleted oracle slot dirs while my corpus run used them, so that corpus run was discarded and rerun |
| 4 | 285ef5c | BLOCKING 1: `x[1+a[0]]=b` (subscript with `[`). N1: `$'\''` before the pattern quote (flagged elsewhere). No loosening vs 946dfb5/base over 4000 fuzz + 227 bodies. Fixed in c8ae374 |
| 5 | c8ae374 | BLOCKING 1 (loosening vs 285ef5c): `\$'\'` / `$$'\'` before the pattern quote read as ANSI-C. Fixed in 31d90c8 (both readings) |
| 6 | 31d90c8 | BLOCKING 2: a global ANSI mode misreads `$$'\'; : "${u#$'\'"}"` (loosening vs 285ef5c); a `$(...)` in double quotes doesn't start quoting anew (not a regression). Fixed in d68b0db (per-place ANSI, `$(` frames) |
| 7 | d68b0db | BLOCKING 3: `$$${u#'}` (run of `$` swallowed the `${`), a quote inside a backtick substitution ran past it (both loosening vs 31d90c8), a backtick inside the pattern (pre-existing in the scanner). Fixed in 44cde41: the nested reader is corrected, and the flat readings of 285ef5c/c8ae374/31d90c8 are ORed in, so the scanner is no looser than any earlier head |
| 8 | 44cde41 | **no BLOCKING**. Exhaustive check of all 11.1M strings up to length 7 over `' " $ { } ( ) \` \\ a`: head never False where 285ef5c/c8ae374/31d90c8 is True; against d68b0db only the intended backtick change (40 strings, caught elsewhere at body level). 3000 + 180 + 4000 bodies: no loosening, no evasion, no exception. One pre-existing evasion outside holding: a backtick substitution over a line break (`: \``, then `'\`''\ `, then `echo "$VALUE"`), 0 on develop, base and head (structural, below) |

## Findings for the structural-cause issue (one shared shell lexer)

- **`unquoted` and `bash` disagree on single quotes in double-quoted `${...}`
  patterns.**
  - Seen in `: "${u#'"'}"; echo "$VALUE" # '`. That print is not read; base is
    identical (review 2).
  - #586 only fails `Holding` closed there.
- **`assignments`, `statements_of`, `blocks_of`, `Holding.pattern` and
  `quote_in_expansion_pattern` each read quoting on their own.**
  - A misread in one blinds the others (review 1 NIT).
  - `blocks_of` can't attribute `coproc`/`time` groups, `]] then`, or a multi-line
    `$(` (joined here only for holding).
  - `statements_of` splits case patterns at `|`/`(`.
- **`names_on` reads every name of a print's line**, so a test on the line counts.
- **Prints in trap and `eval` text aren't read** (documented).
- **`clean_shell`/`in_subshell` cost is quadratic per use**, as in base: N
  constant prints take base/head 71/87 s at N=1000 (review 1).
- **A backtick substitution over a line break** isn't carried by the logical-line
  joiner. `: \``, then `'\`''\ `, then `echo "$VALUE"`: bash prints, and develop,
  base and head all report 0 (review 8).
- **`quote_in_expansion_pattern` duplicates a lexer.** It is a fail-closed stopgap,
  ORing four readings, until one shared shell lexer reads quotes and substitutions
  for every reader.
- **`Holding.held` is O(uses × non-dominating events)** for N branches without a
  dominating assignment (review 2: 36 s at N=2000 for `held` alone; the full guard
  is still faster than base there).
