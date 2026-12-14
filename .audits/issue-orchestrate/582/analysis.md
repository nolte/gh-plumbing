# Issue Orchestration — Pre-analysis: #582

> Run-scoped artifact of the group `2026-12-14-masking-print-sinks`; removed by the
> group before the bundle merges.

## Issue metadata

- Issue: nolte/gh-plumbing#582 — "fix(workflow-command-masking): a comment, quote,
  substitution or heredoc that ends elsewhere than in bash hides a print"
- Labels: bug, cicd, security. Author: nolte (owner, trusted).
- Base: integration tip 5bf08d7 (develop aa9ea55 + group plan).

## Classification

`security` — approved at the group plan gate (`2026-12-14-masking-print-sinks/plan-approval`).

## Scope

In: the six body forms and the two `after=` forms of the comment; the owning readers;
regression tests; `GAPS` entries of #582; module docstring. Out: a shared lexer
(filed separately), `$(...)` quoted-paren entry (#520, stays under "Not covered"),
#581/#585/#586.

## Route

Implement directly (one outcome, one PR strand inside the group bundle).

## Work packages

Cause of each form, established on the develop copy `wcm_develop_aa9ea55.py`
(`scratchpad/582/causes.py`, `repro582.py`):

| Form | Measured cause | Owner fixed |
|---|---|---|
| comment `\` | `continues_line('echo a > f # b \\')` = True, `read_apart` = False, unit `echo a > f # b  echo "$VALUE"` | `continues_line` (comment via `context_scan`), `read_apart` shortcut |
| `<(echo "a ) $V")` | `process_substitutions` → (6,14), `substitutions` → (6,23) | `process_substitutions` reuses `substitutions` |
| `${x:-'}'}` | `SHELL_REF` matches `${x:-'}`, `shell_refs` → `[x]` only | `shell_refs` ends `${` via `_skip_balanced` |
| heredoc `a \`, `E` | units: `E` ends heredoc, `$VALUE` read as `sh` | `logical_lines` heredoc end joins continuations (unquoted delimiter) |
| `$(` over heredoc lines | units read one by one, `sink_units` = ∅ | `sink_units` + `heredoc_substitution_runs` |
| `` `echo "\$V" >&2` `` | `shell_refs` = [], print found | `printed_segment` unescapes backtick bodies; `shell_refs` reads `\$` in a backtick |
| after= `x \`, `E` | same as heredoc form | `logical_lines` (same fix) |
| after= `<\`, `<E` | `_read_checks` units join with a space: no heredoc, check counts | `Checks(..., opaque)` when `split_heredoc_openers` |

Specialist: no dispatch — lane agent implemented inline (local adaptation, see report).

## Existing installations / upgrade / rollback

Not applicable: the guard runs only in this repository's CI.

## Risks

Refusal widening in `.github/workflows/` (measured: none); run time (suite timed).

## Open questions

None.

## Findings

Independent read-only review (general-purpose agent, security brief) of the uncommitted
diff on 5bf08d7:

| Finding | Outcome |
|---|---|
| HIGH: `<<-` tabs stripped before the join, not after (`\`, then tab+`E`): lost finding vs develop | fixed (strip after join), pinned |
| MEDIUM (pre-existing): nested backticks unescape once per level | "Not covered" entry added (needs substitution readers to unescape bodies) |
| LOW: `_skip_balanced` nests plain `{`; quadratic + RecursionError on `${x:-'}' `×1000 | replaced by `_brace_end` (bash P_FIRSTCLOSE reading, one pass per line), linear test added |
| Corpus seed 5501 on 5a133fd: `cat <(echo "a ) b"); echo "$V"` still accepted -- `_unquoted` (the line reading) counted quoted parens inside `$(`/`<(` | fixed in `_unquoted` (inner quotes tracked); closes `doc-quoted-paren-in-substitution` too, entry and helpers removed |
| Corpus seed 5731 on 4b4d1eb: `x=$(echo "$(echo ")")" "$V" >&2)` still accepted -- `_skip_balanced` and `_unquoted` read a `$(` inside a substitution's double quotes as text | both keep one quote state per open substitution, a `$(` in double quotes opens its own; pinned |
| Corpus differential on a4efbde: `$(x=$'a\'b' ...)` -- the new per-substitution quote state read `$'...'` as a plain `'...'`, so `\'` closed it | `_unquoted` and `_skip_balanced` read a `$'...'` with backslash escapes (`ansi_c_opens`); pinned |
| Side (pre-existing, out of scope): `> f "$VALUE"` (command-not-found), `diff <(echo a) <(echo "$VALUE")` | reported to the group, not fixed here |
