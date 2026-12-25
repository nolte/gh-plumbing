# Plan: One shared shell lexer for the masking guard

<!--
Migration plan for #641 (its first acceptance criterion). Written 2026-12-24 from a
read of `scripts/workflow_command_masking.py` at `471c3d3`; revised 2026-12-25 for F-8
(`project/features/masking-lexer-plan-gaps.md`), its line numbers moved to the baseline
commit `455d96c`. It decides nothing by itself: each migration step is its own pull
request with its own proof.
-->

All line numbers refer to `scripts/workflow_command_masking.py` at the baseline commit `455d96c` unless another file is named. The measurements were made at `471c3d3`, except those under "Substitution ends against bash."

Limits of this reading:

- **No bash oracle run.** Every number below is reader against reader, in process, except those under "Substitution ends against bash."
- **The test suite wasn't run** for this plan.
- **Interpreter.** Measurements used `/usr/bin/python3` (3.14.4, PyYAML 6.0.3).

## Context

The guard reads a `run:` body as line units (`logical_lines`, 5083) and takes up to 4 join readings times 5 stray readings of each body (`_audit_readings` 12641, `_audit_body_readings` 12523). The rule throughout is "what any reading refuses is refused." Inside a reading, some thirty functions and a dozen regexes each decide on their own where a quote, comment, substitution or heredoc ends.

Constraints taken as requirements:

- No verdict weaker than the guard at the start of the work.
- Heredoc interpreter detection (5173–5180: `PY_INTERPRETER`/`JS_INTERPRETER` searched in `text[:match.start()]`) stays byte for byte.
- One revertible pull request per step, full suite green.
- A reading memoised by text must be a function of the text alone (#645).
- The lexer is linear in the text.

**Baseline commit.** Every step compares against `455d96cee2e3604d45b57ad785a8bcbaf504f278` (`455d96c`), the commit of #648. It fixed #642 (memoisation in `clean_summary` 10683 and `constant_shell` 10631), which had to land first. No later commit up to `3636030` touches the guard. No code pins the commit: it's passed by hand as `--old 455d96c`. The plan touches neither method.

### Can an existing reader be promoted?

Yes, as far as its features go: `nested_walk` (4521–4797). Its misreads against bash leave open whether it stays the base (question 4). It's the only reader that already does all of the following:

- carries a context stack in and out (`stack`), which the line-unit model needs;
- reads every context kind: `'`, `"`, `$'`, a backtick as code, `${`, `$(`, `<(`/`>(`, `((`/`$((`, `$[`, array subscripts, compound assignments, comments (one in a backtick ends at its close, 4714–4720), unquoted-heredoc text (`HEREDOC_CONTEXT`, 4491), `$$'`;
- tracks the command position and redirect operators with descriptor and target (4599–4634, 4721–4740), because a subscript depends on them;
- reads a `case` pattern's `)` inside `$(` (4758–4761);
- runs iteratively, with no recursion.

Measured single-pass cost: 0.95 s per 1 MB line (`_unquoted` 0.37 s, `context_walk` 0.44 s).

What it lacks is output. It returns the final stack and two counts, plus two side lists (`escaped`, `spaces`). The plan makes it emit spans; it doesn't write a new scanner.

"Only output is missing" is too short, though. A review of this plan against the code found four properties of `nested_walk` that the span model has to settle in step 1, before any consumer moves:

- **Two readings behind `escaped`.** With `escaped` passed, `$$'a\'b'` leaves a quote open; without it, nothing is open (4662–4665). Bash agrees with the `escaped` reading. One memoised `lex(text, entry)` can't serve both, so step 1 either takes bash's reading everywhere, which is a verdict change, or proves that no consumer of the other reading changes its verdict.
- **Steps of several characters.** `$((`, `$'`, a backslash escape and `))` are read in one step (4656–4659, 4684–4686, 4704, 4770–4773), so the stack isn't defined at every offset.
- **Changes after the fact.** `((cd a) )` is re-read from arithmetic to a subshell once the `)` is seen (4701–4707), and a backtick closes every context open inside it at once (4666–4667).
- **A comment ends the read.** The walk breaks at the first comment (4716), also across a line break in the text, so `lex` reads a line unit and not a text of several lines.

`expansions` (8629, from #645) can't be the lexer. It toggles one flat quote flag and knows no substitution context, which is exactly why `"a $(echo "${x:-'$VALUE'}")"` is misread (see Forms).

## Inventory

Columns: (a) quote, (b) comment, (c) substitution or expansion end, (d) heredoc, (e) command word, (f) redirect target. "Sites" are call sites in the module (grep, definition excluded).

### Boundary deciders (a)–(d)

| Reader | Line | Decides | Sites, main callers | Known disagreement |
|---|---|---|---|---|
| `_unquoted` (via `unquoted` 2725, `opens_substitution` 2740) | 2746 | a, b only inside `$(`, c | `unquoted` 49; indirectly `code_of` 24, `statements_of` 15 | Reads `$'a\'` as closed by the escaped quote at top level (2818); `${` is no context; a top-level `#` is no comment |
| `delimiter_faults` | 3269 | a in the delimiter word, d | 4 (`unreadable_delimiter` 3233, `delimiter_runs_on` 3259) | Own quote walk, 3297–3335 |
| `stray_at`, `_stray_marks` | 3698, 3751 | d; arithmetic by counting `((`/`))` with `str.find` | 5 | Three dialects by `STRAY_EXTENDED`/`STRAY_NESTED`/`STRAY_TIGHT` (3844–3857) |
| `open_at_end` | 4157 | a, c | 1 (`continues_line` 4923) | Counts parentheses without quotes inside a substitution (4171–4172): `cat <(echo "a ) $VALUE")` reads as open |
| `context_walk` (via `context_scan` 4201, `open_contexts` 4184) | 4207 | a, b, c | 15 + 13 | Backtick opaque; no arithmetic |
| `arithmetic_walk` | 4354 | a, b, c, arithmetic | 2, through `walk_prefix` 4301 | — |
| `nested_walk` (+ `nested_arithmetic_walk` 4800, `nested_quote_walk` 4807) | 4521 | a, b, c, e, f | 10 | An argument `case` after a reserved word misread (`$(echo until case a)`), and more found by hand, see "Substitution ends against bash" |
| `ansi_escapes_blanked` | 4814 | a, c | 1 (`quote_joined` 5053) | Copy of `context_walk`'s machine |
| `_backticks`, `backtick_closes` | 4321, 4337 | c | 2 | — |
| `continues_line` | 4897 | b, line continuation | 1 (`joins_next` 4934) | Consumer of the two walkers above |
| `real_heredoc`, `logical_lines` | 4970, 5083 | d (`HEREDOC.search` 5131; delimiter equality 5113) | 3 / 11 | The plain reading takes the first `<<` wherever it stands |
| `HEREDOC`, `HEREDOC_WORD`, `HEREDOC_OPERATOR` | 2144, 3185, 3209 | d | several | Regex on raw text |
| `substitutions` | 6737 | a, c | 9 | Sees a substitution inside a top-level comment; ends `$(case a in a) …)` at the pattern's `)` |
| `_skip_balanced` | 11327 | a, c | 4 (6757, 11403, 11417, 11499) | Same |
| `_backtick_end` | 11426 | c | 4 | — |
| `_brace_end` | 11362 | a, c | 1 (8671) | — |
| `_expansion_end` | 11413 | c | 5 | `${` by `_skip_balanced`, not `_brace_end` |
| `expansions` | 8629 | a, c for `${` | 3 (8617, 6885, 6894) | Flat quote toggle (8651–8656) |
| `Checker._outside_single_quotes` | 10971 | a | 4 (8424, 8429, 10954, 12164) | No substitution context |
| `quote_in_expansion_pattern`, `_flat_quote_in_pattern` ×3, `_nested_quote_in_pattern` | 9489, 9513, 9553 | a, c | 1 | Four readings of its own, any hit counts (9507–9509) |
| `_print_word`, `_double_quoted` | 11470, 11449 | a, b, c, f | 1 (`PrintArgs`) | Single quote by `str.find` (11520) |
| `word_value` | 11996 | a | 2 | — |
| `_ansi_close` | 8440 | a | 1 | — |
| `heredoc_substitution_runs` | 8453 | c over heredoc lines | 1 | "Lighter reader" (docstring 839–841) |
| `_reads_on_open` | 8414 | array-literal parentheses by count | 1 | Read twice, with and without comment (8409) |
| `code_of` + `LINE_COMMENT` | 7726, 7694 | b | 24 | See measurements |
| `is_comment` | 5403 | b, line start only | 36 | — |
| `dequoted` | 2351 | a (removes every quote) | 15 | — |
| Regex word grammars: `RHS` 2180, `DECLARED` 2199, `TARGET_WORD` 2872, `STAGE_WORD` 3073, `SHELL_TOKEN` 5808, `REF_PIECE` 8687, `ARRAY_LITERAL` 6355 | — | a | — | `"(?:[^"\\]|\\.)*"\|'[^']*'` repeated six times |

### Command word (e)

At least fifteen readers:

- `command_word` 3082 (1 site, `pipes_to_log` 3171), `names_tee_or_cat` 3137
- `SHELL_PRINT` 2206, `print_words` 6586 (4 sites)
- `reserved_words` 6437, `segment_role` 6373 (7 sites), `piped_openers` 6394, `pipes_into_compound` 6527
- `nested_walk`'s `end()` 4604
- `cat_stages` 7047, `Checker.statement_head` 10926
- `Bindings.read_words` 12189, `Bindings.read_command_words` 12325
- `statement_codes` 12034, `runs_eval` 11975
- `placed_targets` 5816 (`tee`/`dd`), `FIRST_WORD` in `closer_fed` 3393, `HIDDEN_OUTPUT` 6415, `check_text` 5421

### Redirect target (f)

At least twelve readers:

- `destination` 2959 (`STDOUT_REDIRECT` 2837, `TARGET_WORD`, `LOG_TARGET` 2830), `writes_summary` 3037
- `LEADING_REDIRECT` in `command_word` 3101
- `redirects_to_std_stream` 5943, `stderr_to_stdout` 5951
- `placed_targets` 5898–5914, `nested_walk` 4721–4740, `_print_word` 11500–11512
- `without_redirects` 12143 (`REDIRECT_WORD` 12137), `fd_variables_blanked` 2846
- `closer_streams` 6502 (`NUMBERED_STDOUT` 6496), `OTHER_FD_TO_ENV_FILE` 3179, `heredoc_reading` 3353

### The issue's list against the code

- Every name the issue lists still exists.
- Two are no longer independent: `process_substitutions` (6632–6640) is a filter over `substitutions` since #640, and `shell_refs` (8586) delegates to `expansions` and `_brace_end`.
- `_outside_single_quotes` is a static method of `Checker`, not a module function.
- Missed by the issue: `stray_at`/`_stray_marks`, `arithmetic_walk`, `real_heredoc` and the `HEREDOC*` regexes, `_brace_end`, `_expansion_end`, `expansions`, `_print_word`, `word_value`, the `quote_in_expansion_pattern` trio, `_ansi_close`, `heredoc_substitution_runs`, `_reads_on_open`, `code_of`, `dequoted`, `backtick_closes`, and the regex grammars.
- Out of scope, as criterion 2 covers shell readers only (decided): the Python and Node lexers (`_js_line` 5525, `_py_line` 5647, `js_code` 6075, `py_code` 6182, `call_args` 8926, `bracket_state` 9030).

## Measured disagreements

Corpus: `masking_corpus.corpus(seed, 2000)` for seeds 548, 1, 2, 3, so 8000 bodies. Texts are every non-comment physical line plus every shell unit of the default reading: 16429 unique, of which the 16364 of at most 300 characters were used for the prefix measurements. No bash.

| Question | Readers compared | Differing | Cause |
|---|---|---|---|
| The issue's datum `cat <(echo "a ) $VALUE")` | `process_substitutions`, `substitutions` | 0: both return `('<', 6, 23)` | Fixed by #582/#640 |
| Same text, "open at end" | `open_at_end` vs the three walkers | `open_at_end` True, walkers `()` | 4171: parentheses counted without quotes |
| Anything open at the line end | `open_at_end`, `context_walk`, `arithmetic_walk`, `nested_walk` | 1267 of 16429 texts | 953: only `open_at_end` says open (`for y in "$(echo ")")"; do`). 296: only `nested_walk`, which also holds a subshell `(`, so not a real disagreement. 18 others |
| Substitution open at the line end | `_unquoted`, `context_walk`, `substitutions` | 75 texts | 70: `_unquoted` and/or `substitutions` see `# $(` in a comment as open. 5: `context_walk` open after `$'a\'b'` or a comment inside `$(` |
| End column of `$(`, `<(`, `>(` | `_unquoted` vs `substitutions` | 0 of 6664 spans | Agree since #582 |
| Same | `context_walk` vs `substitutions` | 78 spans | All in a top-level comment (walker: no substitution) |
| Same | `nested_walk` vs `substitutions` | 80 spans | 78 as above. 1: `x=$( case a in a) …;; esac )`—`substitutions` ends at column 17, `nested_walk` at 67. 1: `nested_walk` takes an argument `case` for a compound and never closes. The text is found again and pinned; its cause is the reserved word before `case`, not the `\>` (see "Substitution ends against bash") |
| Backtick end | `substitutions` vs `context_walk`/`nested_walk` | 74 of 1563 | All in a comment |
| `${` end | `_brace_end`, `_expansion_end`, `context_walk`, `nested_walk`, pairwise, 3244 openers | 15, 12, 15, 12, and 3 between the walkers | Comment (12–15); `${` after a stray backtick (3) |
| Comment start | `code_of` vs `context_scan` | 298 of 16364 | 295: a `#` inside an open `$(` that `code_of` doesn't cut. 3: `code_of` cuts where the walker is inside `$'…'` or a backtick |
| An operator (`\| ; & < >`) read as code or as quoted, before the comment | `unquoted(backticks=True)` vs `context_walk` | 356 of 16364 | Every one has a `$'…\'…'` before the operator; none without |

Notes:

- `arithmetic_walk` showed 577 "differences" on `$((…))` ends. They're an artefact of measuring on a truncated prefix (the `))` is read across the cut) and aren't counted.
- Command-word and redirect readers answer different questions by design (`print_words` reads every word, 6589), so a count would not be meaningful. They're inventoried, not measured.
- Repository bodies, by `candidate_files`/`bodies_of`: 70, in 20 of the 31 candidate files, 2566 lines; `audit` gives 0 findings, 0 stale of 68 `ALLOWED` entries, in 4.3 s.

### Substitution ends against bash

Measured 2026-12-25 with the guard at `455d96c` and bash 5.3.9, by a command that F-8 added to the tool:

```sh
python3 scripts/tests/masking_differential.py ends
```

**What the command compares.** For each `$(`, `$((`, `<(`, `>(` and backtick that `nested_walk` opens, the offset where the walk ends it and the offset where bash does. The texts are those of P1 without this repository's bodies, which never go to bash: every line, every unit of every reading and every substitution body. Each is read twice, as a line and as a line of an unquoted heredoc. The walk's offsets come from its stack before each step.

**The probe.** bash reports no offsets. The tool cuts the substitution out of its text and gives bash the part up to each `)` (or backtick) in turn, as `: <part>` under `set -n`. bash then reads the part and runs nothing. It answers "unexpected EOF" while the substitution is open and nothing once it's complete, so the first complete part ends where bash ends the substitution. A part that bash refuses for its syntax tells no end.

| | Seeds 548, 5501, 5502, 5731, 5901 at 20000 | Seeds 548, 1, 2, 3 at 2000 |
|---|---:|---:|
| Bodies | 98783 | 7877 |
| Unique texts | 220419 | 19360 |
| Substitutions | 141457 | 11376 |
| Different questions to bash | 99569 | 8534 |
| Asked with a line end for the `;` of the guard's join | 935 | 66 |
| Not compared, bash refuses the text | 9 | 1 |
| Both end it, at different offsets | 0 | 0 |
| Only bash ends it | 5 | 1 |
| Only `nested_walk` ends it | 0 | 0 |
| Time, 8 processes | 30 s | 3 s |

No sample was needed. Of the 141448 compared substitutions, 9603 have no end in either reading, 131840 end at the same offset and 5 differ.

**The class the corpus finds.** `nested_walk` never closes the substitution because it takes an argument `case` for the compound. After a reserved word the walk expects a command, also where that word is an argument (4543–4546). So it counts a `case` that follows one, redirects between them skipped, and reads the `)` as a pattern's. Short form: `$(echo until case a)`. bash ends it at 20, the walk never does. `$(echo \> case a)` alone reads correctly. All five substitutions of the P1 seeds:

| Text, from the substitution on | Walk | bash |
|---|---|---|
| `<(printf '%s\n' then \\$VALUE if >  f case)` | no end | 36 to 79 |
| `<(echo "${VALUE}" if case until)` | no end | 66 to 98 |
| `<(printf '%s\n' $'a'"$VALUE" '\\' then 1>&2 case)` | no end | 31 to 80 |
| ``<(builtin echo >  f \> until case "`echo $VALUE`")`` | no end | 38 to 88 |
| `$(echo %s while > f 2>&1 case '$VALUE')` | no end | 89 to 128 |

**The search for the lost `case` text.** `ends --seed 548 --seed 1 --seed 2 --seed 3 --count 2000` finds one text, from seed 548: the fourth row. `scripts/tests/test_masking_differential.py` pins it with the short form.

**Classes found by hand.** The corpus generates none of these forms, so the zeros in the table say nothing about them. An independent review of F-8 found the first four in minutes, and the tool reports each one:

| Form | Walk | bash | Cause |
|---|---|---|---|
| `$(x=1 case y in a) :;; esac)` | 28 | 18 | After an assignment, `case` is a command's name to bash and a reserved word to the walk |
| `x=$(y=1 case z in a); echo "$VALUE"` | no end | 20 | The same, with no `esac` behind it |
| `$(>f case x in a) :;; esac)` | 27 | 17 | The same after a redirect. bash ends it there and then fails on it at run time |
| `$(case x in esac) echo;; esac)` | 30 | 17 | The walk doesn't see the `esac` right after `in`, so the `case` stays open |
| ``"`echo \"$(echo \")\")\"`"`` | 19 | 22 | In a double-quoted backtick bash takes the backslash off `\"` before it reads the text |

In the first four, the walk takes text behind the real end for the inside of the substitution. In the last one it takes the inside for text behind the end. More classes may exist: a corpus can't count a form it doesn't generate, and nobody has searched for them systematically.

These forms get generators in `masking_corpus.py` before **step 3** fixes them. `scripts/tests/test_masking_differential.py` pins each of them, and the class the corpus finds, as known misreads. Each test fails by design once its misread is fixed.

**What the probe doesn't see.**

- A substitution that bash opens and `nested_walk` doesn't, and one that the walk opens where bash reads text, such as in a comment. Only ends are compared, not starts.
- The 9 substitutions that bash refuses for their syntax. 935 substitutions start with `$(;`, where the guard's join put a `;` for the body's line end. bash would refuse them all, so the tool gives it the line end back; one of them is refused all the same and is among the 9.
- The effect of the text around a substitution. Only a backtick around it counts: bash takes backslashes out of its text first, and the probe does the same. It takes `\"` out only where the backtick stands directly in double quotes. Only 66 of the 141457 substitutions stand in a backtick at all.
- Other versions of bash. Only 5.3.9 was asked.

**Open point for the maintainer: is `nested_walk` still the right base?** This plan doesn't decide it here. The evidence:

- **For it.** On the corpus, 5 of 141448 compared ends differ. All known misreads but one concern when `case` and `esac` are reserved words, and the other one concerns a backslash in a backtick. `substitutions`, the reader it would replace, ends the four `case` forms where bash does, but it ends the plain `$(case a in a) :;; esac)` at the pattern's `)`, at 14 instead of 24.
- **Against it.** A short search by hand found classes that five seeds of 20000 bodies don't show, so the small corpus number isn't a measure of how often the walk is wrong. As the only reader, the walk would take a command behind the real end for a part of the substitution. `: $(y=1 case z in a); echo "$VALUE"` prints the value in bash. Today's guard refuses that body, so it's no gap now.
- **Not known.** Starts weren't compared, and no one looked for further classes.
- **Order of steps.** Step 2 already reads what the lexer reports as open at a line's end, and the misreads change that. If `nested_walk` stays the base, fixing them before step 2 is an option.

## Lexer interface

One function, promoted from `nested_walk`:

```python
def lex(text: str, entry: tuple[str, ...] = ()) -> Lexed
```

`entry` is the stack the lines before left open, with `HEREDOC_CONTEXT` for a line of an unquoted heredoc, exactly as `nested_walk` takes it today (4488–4491, 5120).

`Lexed` is immutable (tuples and frozen `dataclass` types with slots):

- **`spans: tuple[Span, ...]`**, in order of start.
  - `Span(kind, start, body, end, stop, parent, closed)`: `start` is the opener, `body` the first character after it, `end` the closer, `stop` just past it, `parent` an index or `-1`. An unclosed span has `end == stop == len(text)` and `closed=False`.
  - Kinds are the stack symbols that exist today (4480–4487) plus `#` for a comment. `$(`, `<(` and `>(` are told apart by the opener text.
- **`exit: tuple[str, ...]`**: what's open at the end. Equals today's `nested_walk(text, entry)[0]`.
- **`runs`**: the flat partition, sorted `(offset, span index)` pairs, one per change of innermost span. `at(i)` is a bisect over it.
- **`comment: int | None`**: where the comment that ends the text's code starts. The lexer reads nothing after that offset, so a text is one line unit.
- **`escaped: tuple[int, ...]`**: the offsets of escaped quotes inside `$'` spans, today's side list of the same name (4660–4661). Step 8 keys a refusal on it.
- **`continues: bool`**: the text ends in an odd run of backslashes outside quotes and comment (today `continues_line`).
- **`commands: tuple[Command, ...]`**, added in step 9.
  - `Command(level, start, end, separator, words, redirects)`
  - `Word(start, end, first, assignment, literal)`: `first` is `nested_walk`'s `cmd` (a command may start here); `literal` is the quote-removed text, or `None` where the word expands.
  - `Redirect(start, end, descriptor, operator, target)`: `descriptor` is `''`, digits or `{name}`; `target` is a `Word`, or `None` for `>&-`.
  - A `<<` or `<<-` is a `Redirect` whose target carries the delimiter as written, its quote-removed form and whether any part is quoted.

### Projections

These replace the readers. All are pure functions of a `Lexed`:

- `blanked(fill, backticks)` → `unquoted`
- `code_end` → `code_of`
- `bodies(kinds, outermost)` → `substitutions`
- `stack_at(i)` → `walk_prefix`, `scan_prefix`, `stray_at`'s context
- `deeper_than(n, kinds)` → `nested_spans`, `deep_modifiers`

### Design decisions

- **Nesting.** Represented by `parent`. A backtick is a code span closed by the first unescaped backtick, whatever is open inside (4531–4534); a span that the backtick closes that way is marked `closed=False` and ends at the backtick. A `((` that turns out to be a subshell gets the kind it ends with, and step 1 pins by test what its content was read as. Its body's escape level is the consumer's (`backtick_unescaped` 6779 stays).
- **Heredocs.** The lexer reports heredoc operators and delimiters on a line. Which lines belong to a heredoc, the delimiter comparison (5110–5114) and interpreter detection (5173–5180) stay in `logical_lines`.
- **Line continuation.** The lexer joins nothing. It reports `continues` and `exit`; `logical_lines` and `quote_joined` keep forming units, with a blank or tight (`tight_lines` 3860).
- **Readings.** The join readings (`BASH_JOINS`, `QUOTE_JOINS`) stay; they form different texts. The stray readings become filters over one lexer pass: each `<<` carries its context from `stack_at`, plus whether a backslash escapes it, and a reading chooses which contexts make it text. The lexer has no dialect flag. Needing one is a stop condition. The `escaped` reading that `nested_walk` has today is the first test of that rule, and step 1 settles it.
- **Depth and `DeepCuts`.** The lexer reads the whole text iteratively and never truncates. `cut_deep` (6898) and `read_to_depth` (6913) keep their place and their rule: the cut is made in the text, once, before any reader, and noted by `noted_cut`. Only where the cut spans come from changes: `deeper_than(SUBSTITUTION_DEPTH)` and `deeper_than(EXPANSION_DEPTH, "${")`, replacing `nested_spans` and `deep_modifiers`. Bounds and `RECURSION_FRAMES` stay until the last recursive consumer is gone (step 11).
- **Memoisation.** `lru_cache` keyed `(text, entry)`. Safe across readings and bodies because `lex` reads no `ContextVar` and no body state, and returns immutable values. `PRINTS_MEMO` (6654) is unchanged. It still needs its own key, because print readings depend on `FILE_TARGETS`/`TRUSTED_DIRS`.

### Invariants, each pinned by a test in step 1

1. **Total.** Returns for every `str`; fuzzed over a shell alphabet and over every prefix of every corpus text.
2. **Partition.** `runs` cover `[0, len)` once; spans nest properly.
3. **Prefix.** `lex(text[:i], entry).exit == lex(text, entry).stack_at(i)` for every `i` at a token boundary; `stack_at` is defined only there, and inside a step of several characters (`$((`, `$'`, an escape, `))`) it returns the state before the step. This is what `walk_prefix` relies on today. The bounded look-aheads of those steps and the one unbounded look-ahead (a comment in a backtick, 4717) are tested explicitly.
4. **Text-only.** The same result under every combination of the reading flags, and `lex(body)` equals the parent's spans inside that body, shifted, for every substitution with no backtick anywhere in its stack: inside a backtick, quotes and escapes are read by the backtick's rule (4656, 4666), so the body alone reads differently. This is the #645 property.
5. **Linear.** An optional step counter is asserted `≤ c·len(text)` on the adversarial families of the docstring (1268–1330: nested `$(`, quotes, backticks, `<<`, `${`, `)` that close nothing), at two sizes. Wall-clock tests in the style of the 35 existing `…_linear_time` tests are added as a second line. The `` "`" in open_ `` scans (4656, 4666, 4715) are O(depth) per character and become a counter.

### Deliberately not done

No syntax tree; no `if`/`fi` structure (`blocks_of` 7732, `segment_role`, `reserved_words` stay, on lexer words); no expansion values; no aliases, globs or brace expansion; no wrapper knowledge (`COMMAND_WRAPPERS` 3078 stays consumer policy); no classification of a target (`unreadable_target` 2913 stays); no Python or Node.

## Migration steps

### Standard proof

Every step runs all of P1–P6 and puts the table in its pull request:

- **P1, readers.** Old function against new projection over every unique text (lines, units of every reading, substitution bodies of every level) of seeds 548, 5501, 5502, 5731, 5901 at 20000 bodies each, plus the repository's bodies. These are the seeds of #640's review. Every differing class is listed with what bash does.
- **P2, verdicts.** Baseline guard (`455d96c`) and previous step's guard against head on the same bodies, with and without the `after` entry. Findings are compared in full (path, line, message), and so are the used `ALLOWED` entries.
  - A body refused only by the old guard goes to bash. Pass: none prints unexcused.
  - Refused before, accepted now, bash silent: also a failure (decided, see "Open questions"), unless the class is accepted explicitly in the step's pull request and the docstring's "Refused although harmless" entry is removed with it.
  - A crash is a failure.
- **P3, repository.** `audit` gives 0 findings and 0 stale entries; per body, the set of used entries is identical.
- **P4, interpreter detection.** Lines 5173–5180 take a `re.Match` (`match.start()`, `match.group(1)`, `match.group(2)`), so step 10 has to hand them an object with that interface. Step 2 changes which lines join under `BASH_JOINS`; a P4 difference that comes only from such a join is listed with bash's reading and doesn't stop the step, every other difference does. A committed grid of heredoc openers (interpreter × delimiter spelling × redirect × position, at least the 9360 forms of #640's review). `logical_lines` must give the same `lang`, `dest`, `origin`, `expands`, `piped`, `fd_logged`, `summary` per unit under every reading.
- **P5, suite and time.** Full suite green; the docstring's time-bound examples timed old against new, none more than 1.5 times slower.
- **P6.** The lexer invariants.

Rollback for every step: revert its one commit. Each step keeps the old public function names as thin views until step 11, so no later step depends on a removed name.

### Step 0. Harness and plan gaps (no guard change)

Two features instead of one pull request:

- **F-7, done in #656.** `scripts/tests/masking_differential.py` with P1–P4 as commands that take `--old <git ref or path>`, the `order` command, and `test_masking_differential.py`, wired into `build-static-tests.yaml:205`. It pins no baseline in code; each run passes `--old 455d96c`.
- **F-8, this revision.** The `ends` command, the reader assignments, the decisions, the baseline commit and its anchors.

Verdict change: none.

### Step 1. Lexer core

- **Scope.** `lex` and `Lexed`; `nested_walk`, `nested_arithmetic_walk`, `nested_quote_walk`, `ansi_quotes_marked` and the `escaped` and `spaces` collections become views. No other consumer.
- **File.** `lex` and `Lexed` live in `workflow_command_masking.py` itself. The differential tool loads one file per version and refuses a guard that imports a module beside it (`masking_differential.py`, `load`).
- **Verdict change.** None.
- **Proof.** P1 must be exact identity for `nested_walk` with every argument combination in use (`mark`, `counted`, `upto`, `checkpoint`, `escaped`, `spaces`); P2–P6. If the two `escaped` readings can't both be views of one `Lexed`, the step stops and the choice goes to the operator with bash's output for each differing text; "Verdict change: None" holds only if they can.
- **Size.** +450 / −300.

### Step 2. `open_at_end`, `ansi_escapes_blanked`, `_ansi_close`

One call site each. First because this is the largest measured disagreement (953 texts) with the smallest surface.

- **Verdict change.** Possible under `BASH_JOINS` only (`continues_line` 4923). Bash decides each class. Expected: lines such as `for y in "$(echo ")")"; do \` are no longer joined as open.
- **Size.** −70.

### Step 3. `context_walk` family

- **Scope.** `context_scan`, `open_contexts`, `arithmetic_walk`, `walk_prefix`, `scan_prefix`, `_walk_checkpoints`, `_scan_checkpoints`, `_backticks`, `backtick_closes`, `_stray_marks`; 28 call sites.
- **Verdict change.** The three walkers differ by design (backtick opaque or code; arithmetic or not), and the stray readings are defined by which walker is asked. Each reading keeps its filter, so the expectation is none. P1 will show the residue (3 `${` texts, 1 `case` text). The `case` misreads of `nested_walk` are fixed here with bash as judge, and so is the double-quoted backtick (proposed; see "Substitution ends against bash"). Before that, `masking_corpus.py` gets generators for all these forms. The pinned tests in `test_masking_differential.py` go with the fix.
- **Size.** −350.

### Step 4. Comment start

- **Scope.** `code_of` → `Lexed.code_end`; 24 call sites.
- **Verdict change.** Stricter only is expected. In the 295 measured texts the new reading cuts more, and what takes a line off the log is read only before the comment (2969–2976). The 3 reverse texts are `$'…'` and backtick cases and go to bash.
- **Size.** ±60.

### Step 5. Substitution ends

- **Scope.** `substitutions`, `_skip_balanced`, `_backtick_end`, `backtick_bodies`, `nested_spans`, and the cut.
- **Verdict change.**
  - A substitution inside a comment is no longer one (70–78 texts): fewer findings on comment text. Each such body goes through P2; a body refused only for comment text is "weaker but silent" and needs the operator's decision. The fallback is keeping comment text read, as a consumer rule.
  - `$(case a in a) …)` is read to its real close, which closes `doc-case-in-substitution` (`masking_corpus.py:140`; `test_a_gap_is_still_open` fails by design, so remove the entry).
- **Size.** −200.

### Step 6. Expansions

- **Scope.** `expansions`' quote state, `_brace_end`, `_expansion_end`, `deep_modifiers`, `quote_in_expansion_pattern` (four readings become one), `Checker._outside_single_quotes`, `REF_PIECE`.
- **Verdict change.** Stricter: the two expansion forms of #640 (see Forms).
- **Size.** −250.

### Step 7. Heredoc `$(` runs

- **Scope.** `heredoc_substitution_runs` on `lex(…, (HEREDOC_CONTEXT,))`, carried line to line.
- **Verdict change.** Stricter: `${x:-)}` in a run.
- **Size.** −40.

### Step 8. `_unquoted`

In three pull requests by consumer cluster. Both projections keep offsets, so they can coexist.

- **8a.** Redirect readers: `destination`, `writes_summary`, `redirects_to_std_stream`, `stderr_to_stdout`, `closer_streams`, `heredoc_reading`, `fd_variables_blanked`.
- **8b.** Statement splitting: `statements_of`, `closer_fed`, `fed_statement_end`, `_logged_prints`, and through them `blocks_of`, `Checks`, `Holding`. Also `ARRAY_LITERAL` there, and the text that `piped_openers`, `pipes_into_compound`, `HIDDEN_OUTPUT` and `check_text` read.
- **8c.** Words: `shell_words`, `_print_word_texts`, `cat_stages`, `runs_eval`, `assignments`, `Bindings`, `_reads_on_open`, and the last uses of `ARRAY_LITERAL`. They move to the quote projection here and to `Lexed.commands` in step 9, so they're touched twice; moving them only once means doing step 9 before 8c, which step 9's own review decides. Then delete `_unquoted` and the `ANSI_MARKS` reading (`marks_quotes` 12802, `as_written` 4892, `ANSI_QUOTE`).
- **Verdict change.** This is the risky step. The 356 measured texts all hinge on `$'…\'…'`, where the old reading inverts quoting for the rest of the line. Today the misreading is one of the unioned readings, so removing it can remove refusals. Bash decides. If any class is refused before and accepted after, the consumer keeps a refusal keyed on what the lexer itself reports (`Lexed.escaped`: an escaped quote in a `$'` span on a line that prints a value), not a second reader. `${…}` contents become a context (`python3 - ${X:-a|b}`; the test file pins such forms near line 2990).
- **Size.** 8a ±300, 8b ±400, 8c −350.

### Step 9. Command word and redirect list

- **Scope.** `Lexed.commands`; `command_word`, `LEADING_REDIRECT`, `STAGE_WORD`, `TARGET_WORD`, `SHELL_TOKEN`, `REDIRECT_WORD`, `without_redirects`, `_print_word`, `word_value`, `placed_targets`' tokenizing, `reserved_words`, and the readers assigned to this step under "Readers the steps didn't name." Policy stays where it lives today: wrappers, "any word named `echo`," `unreadable_target`.
- **Verdict change.** Stricter: a quoted or escaped descriptor before the command word; `1<&2`.
- **Size.** ±600 before the readers assigned below were added. Split into words and redirects if larger, which is now likely.

### Step 10. Heredoc opener

Last because of the #513 history.

- **Scope.** `HEREDOC`, `HEREDOC_WORD`, `HEREDOC_OPERATOR`, `delimiter_faults`, `partly_quoted_delimiter`, `stray_at`, `nested_stray`, `real_heredoc`, `tight_lines`' use; the `STRAY_*` readings become filters. Lines 5173–5180 aren't touched.
- **Verdict change.** None expected.
- **Proof.** P4 is the gate, with zero differences.
- **Size.** −400.

### Step 11. Closure

- **Scope.**
  - Delete the views kept for rollback.
  - Add a test that the removed names are gone and that no regex constant embeds a quote grammar. It names the readers kept under "Readers the steps didn't name" as exceptions.
  - Update the docstring ("Not covered," time bounds).
  - Re-evaluate `SUBSTITUTION_DEPTH`, `EXPANSION_DEPTH` and `RECURSION_FRAMES` only if no consumer recurses any more; otherwise leave them.
- **Proof.** Cumulative P2 of baseline against head. This is criterion 3.
- **Size.** −200.

## Forms from #640

"Probe" means `audit_body` at `471c3d3` with `VALUE` from `env:`, no bash.

| Form | Probe | Outcome |
|---|---|---|
| `true \| { echo "$V" 1<&2; } > f` | accepted | Step 9: `Redirect(descriptor=1, operator='<&')` read as a duplication of stdout |
| `exec >&2` inside the group | accepted | Stays "Not covered": descriptor state across statements isn't a boundary. Step 9 gives the command word and redirect list for a follow-up rule |
| An alias in the group | accepted | Stays: alias expansion isn't a lexer task |
| Read-back `> g; cat g` | accepted | Stays: data flow through a file |
| `>&"2"`, `1>&"2"`, `>&\2` before the print word | accepted (all three) | Step 9: the target's `literal` is `2` |
| Closer redirect split by a line continuation | accepted | Stays unless a follow-up reads every rule on bash's join (docstring 1338–1346). The lexer joins no lines |
| Target reset by `source /dev/stdin <<< f=/dev/stderr` | accepted | Stays: code from data, as `source <(…)` (docstring 890) |
| Heredoc `$(` run ending early on `${x:-)}` | accepted | Step 7 |
| … on `$'\')'` | the probed spelling is refused | Step 7; needs the exact spelling from #640's review |
| … on a nested heredoc | accepted | Stays unless step 10 reads a heredoc opened inside a run. Decide there |
| `"a $(echo "${x:-'$V'}")"` | accepted when `x` is constant; `shell_refs` returns only `x` | Step 6 |
| `${x[0]:-'$V'}` | accepted when `x` is constant | Step 6: the subscript is skipped before the operator |
| `: "${x:?$V}"` on stderr | accepted | Stays: bash's own message (docstring 879–889). A sink rule for `:?` is a new rule, for a follow-up |
| `tee >(cat >&2) <<< "$V"` | accepted | Stays: a here-string to a command other than `cat` (docstring 923–927) |
| `diff <(echo a) <(echo "$V")` | accepted | Stays: what another command prints isn't read (docstring 813–815) |
| `{ echo "$V"; } >&2 \| > f cat` | the probed spelling is refused | Unknown: the accepted spelling isn't in the issue |
| `tee`/`dd of=` variable target in `<(…)`, in `x=$(… \| tee "$f")`, or with an outer `f=x;` | the probed spellings are refused | Unknown spellings. The third is assignment scoping (`file_target_names` 12390), not a lexer task |

Two further forms are deferred to "a shared lexer" in the docstring but aren't in the issue:

- `{` alone closed by a `}` inside a line (842–849): stays; it needs statement pairing.
- A `case` pattern inside `$(` (820–826): closed in step 5.

## Readers the steps didn't name

The first version of this plan listed these readers as "Not yet assigned to a step." Each assignment below is a **proposal of the F-8 pull request**, made from a read of the reader at `455d96c`, for the maintainer to review. "Stays" means that the reader decides no boundary itself, or that its rule is policy; the text it reads still comes from the lexer.

### Boundary

| Reader | Proposal | Why |
|---|---|---|
| `is_comment` | Stays | Tests only the first character of a unit, in Python and Node units too. It reads no quote, and where a comment starts inside a line is step 4 |
| `dequoted`, on one word (6 of 15 sites: 7060, 10817, 11991, 12045, 12309, 12314) | Step 9 | `Word.literal` is the quote-removed word. Where it's `None`, the site keeps `dequoted` |
| `dequoted`, on a whole text (the other 9 sites) | Stays | It finds no end. It takes out every quote to find a hidden name (`rebinds`, 2356), which errs towards a finding |
| `_reads_on_open` | Step 8c | Counts parentheses in `unquoted` to find an array's end. `Lexed.exit` holds that as `=(` |
| `RHS`, `DECLARED` | Step 9 | Both spell out a quote grammar for an assignment's value, which is the rest of a `Word` with `assignment` |
| `REF_PIECE` | Step 6 | Splits a line at quotes and `${` the way `shell_refs` reads it, so it moves with `expansions` |
| `ARRAY_LITERAL` | Step 8b, last uses 8c | Always applied to the output of `unquoted`. The `=(` span replaces it, also for nested parentheses |

### Command word

| Reader | Proposal | Why |
|---|---|---|
| `names_tee_or_cat` | Step 9 | Tokenizes with `STAGE_WORD`, which goes there. The rule "any word of the stage" stays |
| `SHELL_PRINT` | Step 9 | A regular expression for "a command starts here," which is `Word.first` |
| `print_words` | Step 9 | Words come from `Command.words`. The rule "any word named `echo`" stays |
| `piped_openers` | Stays | Counts groups opened after a pipe with `segment_role`, which stays. Its input changes in 8b |
| `pipes_into_compound` | Step 9, the rule stays | Splits a stage at blanks and skips `!` and `time` to find its first word, which `Command.words` holds. The rule "a compound's opener keeps the print on the log" is policy. Its input changes in 8b |
| `Checker.statement_head` | Step 9 | Splits at blanks without quotes, so `x="a b" echo` has the head `b"`. It becomes the first word of a `Command` that isn't an assignment |
| `Bindings.read_words` | Step 9 | Takes the word list of `shell_words` and `without_redirects`, and both go there. Which words bind a name stays policy |
| `Bindings.read_command_words` | Step 9 | Finds the command word after prefixes and assignments on its own |
| `statement_codes` | Step 9 | Built from `shell_words`, `without_redirects` and `word_value`, which all go there |
| `HIDDEN_OUTPUT` | Stays | Holds no quote grammar and errs to the log. It also finds a `coproc` that the line join tore apart, which no lexer word shows. Its input changes in 8b |
| `check_text` | Step 9, the rule stays | Finds the command word on its own (5465–5475): splits at blanks, skips `KEYWORDS` and `time -p --`, cuts at a redirect. That becomes the first word of a `Command`. Which commands run nothing (`NO_OP`) is policy and stays. Before that, `code_of` (step 4) and `statements_of` (8b) change its input. Its Python and Node part is out of scope |

### Redirect target

| Reader | Proposal | Why |
|---|---|---|
| `STDOUT_REDIRECT` | Step 9 | Finds operator and descriptor by look-behind, which `Redirect` holds as fields |
| `LOG_TARGET` | Step 9 | Allows for one quote before the path. The list of streams stays as policy, matched on the target's `literal` |
| `NUMBERED_STDOUT` | Step 9 | Rewrites `1<&` and `01>` so that `destination` reads them. With `Redirect.descriptor` read as a number there's nothing to rewrite |
| `OTHER_FD_TO_ENV_FILE` | Step 9 | A `Redirect` with a descriptor other than 1 and an env file as target |

## What the standard proof can't see

- **Forms outside the corpus grammar.** The measurements found classes with one text in 16429, and `$$'` isn't generated at all. Each step adds the forms it reads differently to the corpus before it compares.
- **Step 9 has no old reader to compare with.** The command-word readers answer different questions, so P1 doesn't apply there and only P2 holds the step.
- **Errors that depend on the order of reads.** P2 compares body by body, each from a cold cache, which is how the fail-open of #645 stayed hidden. The tool's `order` command audits the bodies in a shuffled order in one process and compares with the cold result.
- **Consumer repositories.** Only this repository's 70 bodies are audited; the guard runs nowhere else today.

## Risks and stop conditions

**Risks**

- Removing a misreading removes a refusal that some body relied on (steps 5 and 8).
- `nested_walk` has only ever served the additional readings, where "failing closed" had one direction. As the only reader, its fail-closed choices (4543–4546) may hide a print.
- Mixed old and new projections during step 8.
- Run time: bodies go through the lexer once per nesting level, as today (docstring 6985–6987).

**Stop and re-plan when**

- any P4 difference appears;
- a body is refused before, accepted after, and bash prints, and it isn't fixed inside the step;
- the lexer needs a dialect flag to keep a verdict;
- a repository body gets a finding;
- a step exceeds about 800 changed lines in the module, or needs a third fix round—revert it, as #513 was.

## Open questions

Questions 1, 3 and 5 are decided by the operator (nolte/gh-plumbing#641, comment of 2026-12-24).

1. **Decided: "refused before, accepted now, bash silent" fails a step**, unless its class is accepted explicitly in that step's pull request.
2. **Exact spellings** of the last two rows of the forms table. Still open; it doesn't block step 1.
3. **Decided: criterion 2 of #641 covers shell readers only.** The Python and Node readers are out of scope.
4. **Measured in part, still open: how wrong is `nested_walk` against bash?** On the corpus, 5 of 141448 compared substitution ends differ, in one class. By hand, more misreads turned up in forms the corpus doesn't generate: `case` after an assignment or a redirect, `in esac)`, and `\"` in a double-quoted backtick. So the corpus number holds for its forms only, and starts weren't compared. **For the maintainer to decide before step 1:** whether `nested_walk` stays the base. "Substitution ends against bash" has the evidence both ways.
5. **Decided: the differential is run by hand** against the baseline pinned by SHA (`455d96c`), with the result table in the pull request. CI holds no committed result baseline.
6. **Review of this plan.** One independent read checked 130 anchors at `471c3d3` (all hold), the three contradictions below (all hold) and the central claim. Its corrections are worked in above; the corpus counts under "Measured disagreements" weren't recounted, and the timings were about 1.7 times slower on the reviewer's run, with the measured text not recorded. The anchors were moved to `455d96c` for F-8 by a line match of the two versions: every anchored line has the same text in both, except the end of the time-bound examples (1330), which #648 rewrote.
7. **Closed: no coverage threshold is in force** for new code in `scripts/`. `fail-under` in `.github/workflows/reusable-python-coverage.yaml:39-45` defaults to 0, which turns the gate off, and the caller, `.github/workflows/build-static-tests.yaml:199-205`, sets none. The first version of this plan assumed a threshold. Coverage is reported, and no step fails on it.

## Where the code contradicts the issue

- **The issue's strongest datum no longer reproduces.** `process_substitutions` delegates to `substitutions` (6640), and both end `cat <(echo "a ) $VALUE")` at 23. The live instance of that class is `open_at_end` (4171).
- **`shell_refs` and `process_substitutions` aren't independent readers** any more; `_outside_single_quotes` is `Checker._outside_single_quotes`.
- **The reader count is understated.** The issue says "at least twelve," "five" and "four"; the code has about thirty boundary deciders, at least fifteen command-word readers and at least twelve redirect readers.
- **The `expansions` scanner of #645 isn't a consolidation base.** It's a flat quote toggle; the base is `nested_walk`.
- **Repository body count.** The bodies of #640 and #645 state 77 and 79 `run:` bodies; `candidate_files`/`bodies_of` give 70, in 20 of the 31 candidate files, at `471c3d3`.
