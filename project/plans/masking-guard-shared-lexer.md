# Plan: One shared shell lexer for the masking guard

<!--
Migration plan for #641 (its first acceptance criterion). Written 2026-12-24 from a
read of `scripts/workflow_command_masking.py` at `471c3d3`. It decides nothing by
itself: each migration step is its own pull request with its own proof.
-->

All line numbers refer to `scripts/workflow_command_masking.py` at `471c3d3` unless another file is named.

Limits of this reading:

- **No bash oracle run.** Every number below is reader against reader, in process.
- **The test suite wasn't run** for this plan.
- **Interpreter.** Measurements used `/usr/bin/python3` (3.14.4, PyYAML 6.0.3).

## Context

The guard reads a `run:` body as line units (`logical_lines`, 5082) and takes up to 4 join readings times 5 stray readings of each body (`_audit_readings` 12629, `_audit_body_readings` 12511). The rule throughout is "what any reading refuses is refused." Inside a reading, some thirty functions and a dozen regexes each decide on their own where a quote, comment, substitution or heredoc ends.

Constraints taken as requirements:

- No verdict weaker than the guard at the start of the work.
- Heredoc interpreter detection (5172–5179: `PY_INTERPRETER`/`JS_INTERPRETER` searched in `text[:match.start()]`) stays byte for byte.
- One revertible pull request per step, full suite green.
- A reading memoised by text must be a function of the text alone (#645).
- The lexer is linear in the text.

Predecessor: #642 (memoisation in `clean_summary` 10674 and `constant_shell` 10625) merges first. The baseline for every differential is the `develop` tip after that merge, pinned by SHA in step 0. The plan touches neither method.

### Can an existing reader be promoted?

Yes: `nested_walk` (4520–4796). It's the only reader that already does all of the following:

- carries a context stack in and out (`stack`), which the line-unit model needs;
- reads every context kind: `'`, `"`, `$'`, a backtick as code, `${`, `$(`, `<(`/`>(`, `((`/`$((`, `$[`, array subscripts, compound assignments, comments (one in a backtick ends at its close, 4713–4719), unquoted-heredoc text (`HEREDOC_CONTEXT`, 4490), `$$'`;
- tracks the command position and redirect operators with descriptor and target (4598–4633, 4720–4739), because a subscript depends on them;
- reads a `case` pattern's `)` inside `$(` (4757–4760);
- runs iteratively, with no recursion.

Measured single-pass cost: 0.95 s per 1 MB line (`_unquoted` 0.37 s, `context_walk` 0.44 s).

What it lacks is output. It returns the final stack and two counts, plus two side lists (`escaped`, `spaces`). The plan makes it emit spans; it doesn't write a new scanner.

"Only output is missing" is too short, though. A review of this plan against the code found four properties of `nested_walk` that the span model has to settle in step 1, before any consumer moves:

- **Two readings behind `escaped`.** With `escaped` passed, `$$'a\'b'` leaves a quote open; without it, nothing is open (4661–4664). Bash agrees with the `escaped` reading. One memoised `lex(text, entry)` can't serve both, so step 1 either takes bash's reading everywhere, which is a verdict change, or proves that no consumer of the other reading changes its verdict.
- **Steps of several characters.** `$((`, `$'`, a backslash escape and `))` are read in one step (4655–4658, 4683–4685, 4703, 4769–4772), so the stack isn't defined at every offset.
- **Changes after the fact.** `((cd a) )` is re-read from arithmetic to a subshell once the `)` is seen (4700–4706), and a backtick closes every context open inside it at once (4665–4666).
- **A comment ends the read.** The walk breaks at the first comment (4715), also across a line break in the text, so `lex` reads a line unit and not a text of several lines.

`expansions` (8628, from #645) can't be the lexer. It toggles one flat quote flag and knows no substitution context, which is exactly why `"a $(echo "${x:-'$VALUE'}")"` is misread (see Forms).

## Inventory

Columns: (a) quote, (b) comment, (c) substitution or expansion end, (d) heredoc, (e) command word, (f) redirect target. "Sites" are call sites in the module (grep, definition excluded).

### Boundary deciders (a)–(d)

| Reader | Line | Decides | Sites, main callers | Known disagreement |
|---|---|---|---|---|
| `_unquoted` (via `unquoted` 2724, `opens_substitution` 2739) | 2745 | a, b only inside `$(`, c | `unquoted` 49; indirectly `code_of` 24, `statements_of` 15 | Reads `$'a\'` as closed by the escaped quote at top level (2817); `${` is no context; a top-level `#` is no comment |
| `delimiter_faults` | 3268 | a in the delimiter word, d | 4 (`unreadable_delimiter` 3232, `delimiter_runs_on` 3258) | Own quote walk, 3296–3334 |
| `stray_at`, `_stray_marks` | 3697, 3750 | d; arithmetic by counting `((`/`))` with `str.find` | 5 | Three dialects by `STRAY_EXTENDED`/`STRAY_NESTED`/`STRAY_TIGHT` (3843–3856) |
| `open_at_end` | 4156 | a, c | 1 (`continues_line` 4922) | Counts parentheses without quotes inside a substitution (4170–4171): `cat <(echo "a ) $VALUE")` reads as open |
| `context_walk` (via `context_scan` 4200, `open_contexts` 4183) | 4206 | a, b, c | 15 + 13 | Backtick opaque; no arithmetic |
| `arithmetic_walk` | 4353 | a, b, c, arithmetic | 2, through `walk_prefix` 4300 | — |
| `nested_walk` (+ `nested_arithmetic_walk` 4799, `nested_quote_walk` 4806) | 4520 | a, b, c, e, f | 10 | `case` word misread after `\>` (1 corpus text) |
| `ansi_escapes_blanked` | 4813 | a, c | 1 (`quote_joined` 5052) | Copy of `context_walk`'s machine |
| `_backticks`, `backtick_closes` | 4320, 4336 | c | 2 | — |
| `continues_line` | 4896 | b, line continuation | 1 (`joins_next` 4933) | Consumer of the two walkers above |
| `real_heredoc`, `logical_lines` | 4969, 5082 | d (`HEREDOC.search` 5130; delimiter equality 5112) | 3 / 11 | The plain reading takes the first `<<` wherever it stands |
| `HEREDOC`, `HEREDOC_WORD`, `HEREDOC_OPERATOR` | 2143, 3184, 3208 | d | several | Regex on raw text |
| `substitutions` | 6736 | a, c | 9 | Sees a substitution inside a top-level comment; ends `$(case a in a) …)` at the pattern's `)` |
| `_skip_balanced` | 11315 | a, c | 4 (6756, 11391, 11405, 11487) | Same |
| `_backtick_end` | 11414 | c | 4 | — |
| `_brace_end` | 11350 | a, c | 1 (8670) | — |
| `_expansion_end` | 11401 | c | 5 | `${` by `_skip_balanced`, not `_brace_end` |
| `expansions` | 8628 | a, c for `${` | 3 (8616, 6884, 6893) | Flat quote toggle (8650–8655) |
| `Checker._outside_single_quotes` | 10959 | a | 4 (8423, 8428, 10942, 12152) | No substitution context |
| `quote_in_expansion_pattern`, `_flat_quote_in_pattern` ×3, `_nested_quote_in_pattern` | 9488, 9512, 9552 | a, c | 1 | Four readings of its own, any hit counts (9506–9508) |
| `_print_word`, `_double_quoted` | 11458, 11437 | a, b, c, f | 1 (`PrintArgs`) | Single quote by `str.find` (11508) |
| `word_value` | 11984 | a | 2 | — |
| `_ansi_close` | 8439 | a | 1 | — |
| `heredoc_substitution_runs` | 8452 | c over heredoc lines | 1 | "Lighter reader" (docstring 839–841) |
| `_reads_on_open` | 8413 | array-literal parentheses by count | 1 | Read twice, with and without comment (8408) |
| `code_of` + `LINE_COMMENT` | 7725, 7693 | b | 24 | See measurements |
| `is_comment` | 5402 | b, line start only | 36 | — |
| `dequoted` | 2350 | a (removes every quote) | 15 | — |
| Regex word grammars: `RHS` 2179, `DECLARED` 2198, `TARGET_WORD` 2871, `STAGE_WORD` 3072, `SHELL_TOKEN` 5807, `REF_PIECE` 8686, `ARRAY_LITERAL` 6354 | — | a | — | `"(?:[^"\\]|\\.)*"\|'[^']*'` repeated six times |

### Command word (e)

At least fifteen readers:

- `command_word` 3081 (1 site, `pipes_to_log` 3170), `names_tee_or_cat` 3136
- `SHELL_PRINT` 2205, `print_words` 6585 (4 sites)
- `reserved_words` 6436, `segment_role` 6372 (7 sites), `piped_openers` 6393, `pipes_into_compound` 6526
- `nested_walk`'s `end()` 4603
- `cat_stages` 7046, `Checker.statement_head` 10914
- `Bindings.read_words` 12177, `Bindings.read_command_words` 12313
- `statement_codes` 12022, `runs_eval` 11963
- `placed_targets` 5815 (`tee`/`dd`), `FIRST_WORD` in `closer_fed` 3392, `HIDDEN_OUTPUT` 6414, `check_text` 5420

### Redirect target (f)

At least twelve readers:

- `destination` 2958 (`STDOUT_REDIRECT` 2836, `TARGET_WORD`, `LOG_TARGET` 2829), `writes_summary` 3036
- `LEADING_REDIRECT` in `command_word` 3100
- `redirects_to_std_stream` 5942, `stderr_to_stdout` 5950
- `placed_targets` 5897–5913, `nested_walk` 4720–4739, `_print_word` 11488–11500
- `without_redirects` 12131 (`REDIRECT_WORD` 12125), `fd_variables_blanked` 2845
- `closer_streams` 6501 (`NUMBERED_STDOUT` 6495), `OTHER_FD_TO_ENV_FILE` 3178, `heredoc_reading` 3352

### The issue's list against the code

- Every name the issue lists still exists.
- Two are no longer independent: `process_substitutions` (6631–6639) is a filter over `substitutions` since #640, and `shell_refs` (8585) delegates to `expansions` and `_brace_end`.
- `_outside_single_quotes` is a static method of `Checker`, not a module function.
- Missed by the issue: `stray_at`/`_stray_marks`, `arithmetic_walk`, `real_heredoc` and the `HEREDOC*` regexes, `_brace_end`, `_expansion_end`, `expansions`, `_print_word`, `word_value`, the `quote_in_expansion_pattern` trio, `_ansi_close`, `heredoc_substitution_runs`, `_reads_on_open`, `code_of`, `dequoted`, `backtick_closes`, and the regex grammars.
- Out of scope, and the plan assumes criterion 2 means shell readers only: the Python and Node lexers (`_js_line` 5524, `_py_line` 5646, `js_code` 6074, `py_code` 6181, `call_args` 8925, `bracket_state` 9029).

## Measured disagreements

Corpus: `masking_corpus.corpus(seed, 2000)` for seeds 548, 1, 2, 3, so 8000 bodies. Texts are every non-comment physical line plus every shell unit of the default reading: 16429 unique, of which the 16364 of at most 300 characters were used for the prefix measurements. No bash.

| Question | Readers compared | Differing | Cause |
|---|---|---|---|
| The issue's datum `cat <(echo "a ) $VALUE")` | `process_substitutions`, `substitutions` | 0: both return `('<', 6, 23)` | Fixed by #582/#640 |
| Same text, "open at end" | `open_at_end` vs the three walkers | `open_at_end` True, walkers `()` | 4170: parentheses counted without quotes |
| Anything open at the line end | `open_at_end`, `context_walk`, `arithmetic_walk`, `nested_walk` | 1267 of 16429 texts | 953: only `open_at_end` says open (`for y in "$(echo ")")"; do`). 296: only `nested_walk`, which also holds a subshell `(`, so not a real disagreement. 18 others |
| Substitution open at the line end | `_unquoted`, `context_walk`, `substitutions` | 75 texts | 70: `_unquoted` and/or `substitutions` see `# $(` in a comment as open. 5: `context_walk` open after `$'a\'b'` or a comment inside `$(` |
| End column of `$(`, `<(`, `>(` | `_unquoted` vs `substitutions` | 0 of 6664 spans | Agree since #582 |
| Same | `context_walk` vs `substitutions` | 78 spans | All in a top-level comment (walker: no substitution) |
| Same | `nested_walk` vs `substitutions` | 80 spans | 78 as above. 1: `x=$( case a in a) …;; esac )`—`substitutions` ends at column 17, `nested_walk` at 67. 1: `nested_walk` takes an argument `case` after `\>` for a compound and never closes (the corpus text wasn't kept; three spellings tried in review close correctly, so step 0 has to find it again) |
| Backtick end | `substitutions` vs `context_walk`/`nested_walk` | 74 of 1563 | All in a comment |
| `${` end | `_brace_end`, `_expansion_end`, `context_walk`, `nested_walk`, pairwise, 3244 openers | 15, 12, 15, 12, and 3 between the walkers | Comment (12–15); `${` after a stray backtick (3) |
| Comment start | `code_of` vs `context_scan` | 298 of 16364 | 295: a `#` inside an open `$(` that `code_of` doesn't cut. 3: `code_of` cuts where the walker is inside `$'…'` or a backtick |
| An operator (`\| ; & < >`) read as code or as quoted, before the comment | `unquoted(backticks=True)` vs `context_walk` | 356 of 16364 | Every one has a `$'…\'…'` before the operator; none without |

Notes:

- `arithmetic_walk` showed 577 "differences" on `$((…))` ends. They're an artefact of measuring on a truncated prefix (the `))` is read across the cut) and aren't counted.
- Command-word and redirect readers answer different questions by design (`print_words` reads every word, 6588), so a count would not be meaningful. They're inventoried, not measured.
- Repository bodies, by `candidate_files`/`bodies_of`: 70, in 20 of the 31 candidate files, 2566 lines; `audit` gives 0 findings, 0 stale of 68 `ALLOWED` entries, in 4.3 s.

## Lexer interface

One function, promoted from `nested_walk`:

```python
def lex(text: str, entry: tuple[str, ...] = ()) -> Lexed
```

`entry` is the stack the lines before left open, with `HEREDOC_CONTEXT` for a line of an unquoted heredoc, exactly as `nested_walk` takes it today (4487–4490, 5119).

`Lexed` is immutable (tuples and frozen `dataclass` types with slots):

- **`spans: tuple[Span, ...]`**, in order of start.
  - `Span(kind, start, body, end, stop, parent, closed)`: `start` is the opener, `body` the first character after it, `end` the closer, `stop` just past it, `parent` an index or `-1`. An unclosed span has `end == stop == len(text)` and `closed=False`.
  - Kinds are the stack symbols that exist today (4479–4486) plus `#` for a comment. `$(`, `<(` and `>(` are told apart by the opener text.
- **`exit: tuple[str, ...]`**: what's open at the end. Equals today's `nested_walk(text, entry)[0]`.
- **`runs`**: the flat partition, sorted `(offset, span index)` pairs, one per change of innermost span. `at(i)` is a bisect over it.
- **`comment: int | None`**: where the comment that ends the text's code starts. The lexer reads nothing after that offset, so a text is one line unit.
- **`escaped: tuple[int, ...]`**: the offsets of escaped quotes inside `$'` spans, today's side list of the same name (4659–4660). Step 8 keys a refusal on it.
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

- **Nesting.** Represented by `parent`. A backtick is a code span closed by the first unescaped backtick, whatever is open inside (4530–4533); a span that the backtick closes that way is marked `closed=False` and ends at the backtick. A `((` that turns out to be a subshell gets the kind it ends with, and step 1 pins by test what its content was read as. Its body's escape level is the consumer's (`backtick_unescaped` 6778 stays).
- **Heredocs.** The lexer reports heredoc operators and delimiters on a line. Which lines belong to a heredoc, the delimiter comparison (5109–5113) and interpreter detection (5172–5179) stay in `logical_lines`.
- **Line continuation.** The lexer joins nothing. It reports `continues` and `exit`; `logical_lines` and `quote_joined` keep forming units, with a blank or tight (`tight_lines` 3859).
- **Readings.** The join readings (`BASH_JOINS`, `QUOTE_JOINS`) stay; they form different texts. The stray readings become filters over one lexer pass: each `<<` carries its context from `stack_at`, plus whether a backslash escapes it, and a reading chooses which contexts make it text. The lexer has no dialect flag. Needing one is a stop condition. The `escaped` reading that `nested_walk` has today is the first test of that rule, and step 1 settles it.
- **Depth and `DeepCuts`.** The lexer reads the whole text iteratively and never truncates. `cut_deep` (6897) and `read_to_depth` (6912) keep their place and their rule: the cut is made in the text, once, before any reader, and noted by `noted_cut`. Only where the cut spans come from changes: `deeper_than(SUBSTITUTION_DEPTH)` and `deeper_than(EXPANSION_DEPTH, "${")`, replacing `nested_spans` and `deep_modifiers`. Bounds and `RECURSION_FRAMES` stay until the last recursive consumer is gone (step 11).
- **Memoisation.** `lru_cache` keyed `(text, entry)`. Safe across readings and bodies because `lex` reads no `ContextVar` and no body state, and returns immutable values. `PRINTS_MEMO` (6653) is unchanged. It still needs its own key, because print readings depend on `FILE_TARGETS`/`TRUSTED_DIRS`.

### Invariants, each pinned by a test in step 1

1. **Total.** Returns for every `str`; fuzzed over a shell alphabet and over every prefix of every corpus text.
2. **Partition.** `runs` cover `[0, len)` once; spans nest properly.
3. **Prefix.** `lex(text[:i], entry).exit == lex(text, entry).stack_at(i)` for every `i` at a token boundary; `stack_at` is defined only there, and inside a step of several characters (`$((`, `$'`, an escape, `))`) it returns the state before the step. This is what `walk_prefix` relies on today. The bounded look-aheads of those steps and the one unbounded look-ahead (a comment in a backtick, 4716) are tested explicitly.
4. **Text-only.** The same result under every combination of the reading flags, and `lex(body)` equals the parent's spans inside that body, shifted, for every substitution with no backtick anywhere in its stack: inside a backtick, quotes and escapes are read by the backtick's rule (4655, 4665), so the body alone reads differently. This is the #645 property.
5. **Linear.** An optional step counter is asserted `≤ c·len(text)` on the adversarial families of the docstring (1268–1329: nested `$(`, quotes, backticks, `<<`, `${`, `)` that close nothing), at two sizes. Wall-clock tests in the style of the 34 existing `…_linear_time` tests are added as a second line. The `` "`" in open_ `` scans (4655, 4665, 4714) are O(depth) per character and become a counter.

### Deliberately not done

No syntax tree; no `if`/`fi` structure (`blocks_of` 7731, `segment_role`, `reserved_words` stay, on lexer words); no expansion values; no aliases, globs or brace expansion; no wrapper knowledge (`COMMAND_WRAPPERS` 3077 stays consumer policy); no classification of a target (`unreadable_target` 2912 stays); no Python or Node.

## Migration steps

### Standard proof

Every step runs all of P1–P6 and puts the table in its pull request:

- **P1, readers.** Old function against new projection over every unique text (lines, units of every reading, substitution bodies of every level) of seeds 548, 5501, 5502, 5731, 5901 at 20000 bodies each, plus the repository's bodies. These are the seeds of #640's review. Every differing class is listed with what bash does.
- **P2, verdicts.** Baseline guard and previous step's guard against head on the same bodies, with and without the `after` entry. Findings are compared in full (path, line, message), and so are the used `ALLOWED` entries.
  - A body refused only by the old guard goes to bash. Pass: none prints unexcused.
  - Refused before, accepted now, bash silent: also a failure, unless the operator accepts the class in the pull request and the docstring's "Refused although harmless" entry is removed with it.
  - A crash is a failure.
- **P3, repository.** `audit` gives 0 findings and 0 stale entries; per body, the set of used entries is identical.
- **P4, interpreter detection.** Lines 5172–5179 take a `re.Match` (`match.start()`, `match.group(1)`, `match.group(2)`), so step 10 has to hand them an object with that interface. Step 2 changes which lines join under `BASH_JOINS`; a P4 difference that comes only from such a join is listed with bash's reading and doesn't stop the step, every other difference does. A committed grid of heredoc openers (interpreter × delimiter spelling × redirect × position, at least the 9360 forms of #640's review). `logical_lines` must give the same `lang`, `dest`, `origin`, `expands`, `piped`, `fd_logged`, `summary` per unit under every reading.
- **P5, suite and time.** Full suite green; the docstring's time-bound examples timed old against new, none more than 1.5 times slower.
- **P6.** The lexer invariants.

Rollback for every step: revert its one commit. Each step keeps the old public function names as thin views until step 11, so no later step depends on a removed name.

### Step 0. Harness (no guard change)

- **Scope.** `scripts/tests/masking_differential.py`, with P1–P4 as commands, taking `--old <git ref or path>`; a small `test_masking_differential.py`, wired into `build-static-tests.yaml:201` because `test_ci_wiring.py` requires it; the pinned baseline SHA.
  - No reusable two-guard runner exists today. `masking_corpus.py --guard` (line 582) takes one guard.
  - `load_guard` (lines 445–452) registers both versions under the same `sys.modules` name; the runner must load them under distinct names.
- **Verdict change.** None.
- **Proof.** Self-test: a guard against itself gives 0 differences; a seeded mutant is found.
- **Size.** About 400 lines of tests.

### Step 1. Lexer core

- **Scope.** `lex` and `Lexed`; `nested_walk`, `nested_arithmetic_walk`, `nested_quote_walk`, `ansi_quotes_marked` and the `escaped` and `spaces` collections become views. No other consumer.
- **Verdict change.** None.
- **Proof.** P1 must be exact identity for `nested_walk` with every argument combination in use (`mark`, `counted`, `upto`, `checkpoint`, `escaped`, `spaces`); P2–P6. If the two `escaped` readings can't both be views of one `Lexed`, the step stops and the choice goes to the operator with bash's output for each differing text; "Verdict change: None" holds only if they can.
- **Size.** +450 / −300.

### Step 2. `open_at_end`, `ansi_escapes_blanked`, `_ansi_close`

One call site each. First because this is the largest measured disagreement (953 texts) with the smallest surface.

- **Verdict change.** Possible under `BASH_JOINS` only (`continues_line` 4922). Bash decides each class. Expected: lines such as `for y in "$(echo ")")"; do \` are no longer joined as open.
- **Size.** −70.

### Step 3. `context_walk` family

- **Scope.** `context_scan`, `open_contexts`, `arithmetic_walk`, `walk_prefix`, `scan_prefix`, `_walk_checkpoints`, `_scan_checkpoints`, `_backticks`, `backtick_closes`, `_stray_marks`; 28 call sites.
- **Verdict change.** The three walkers differ by design (backtick opaque or code; arithmetic or not), and the stray readings are defined by which walker is asked. Each reading keeps its filter, so the expectation is none. P1 will show the residue (3 `${` texts, 1 `case` text). The `case` misread of `nested_walk` is fixed here with bash as judge.
- **Size.** −350.

### Step 4. Comment start

- **Scope.** `code_of` → `Lexed.code_end`; 24 call sites.
- **Verdict change.** Stricter only is expected. In the 295 measured texts the new reading cuts more, and what takes a line off the log is read only before the comment (2968–2975). The 3 reverse texts are `$'…'` and backtick cases and go to bash.
- **Size.** ±60.

### Step 5. Substitution ends

- **Scope.** `substitutions`, `_skip_balanced`, `_backtick_end`, `backtick_bodies`, `nested_spans`, and the cut.
- **Verdict change.**
  - A substitution inside a comment is no longer one (70–78 texts): fewer findings on comment text. Each such body goes through P2; a body refused only for comment text is "weaker but silent" and needs the operator's decision. The fallback is keeping comment text read, as a consumer rule.
  - `$(case a in a) …)` is read to its real close, which closes `doc-case-in-substitution` (`masking_corpus.py:140`; `test_a_gap_is_still_open` fails by design, so remove the entry).
- **Size.** −200.

### Step 6. Expansions

- **Scope.** `expansions`' quote state, `_brace_end`, `_expansion_end`, `deep_modifiers`, `quote_in_expansion_pattern` (four readings become one), `Checker._outside_single_quotes`.
- **Verdict change.** Stricter: the two expansion forms of #640 (see Forms).
- **Size.** −250.

### Step 7. Heredoc `$(` runs

- **Scope.** `heredoc_substitution_runs` on `lex(…, (HEREDOC_CONTEXT,))`, carried line to line.
- **Verdict change.** Stricter: `${x:-)}` in a run.
- **Size.** −40.

### Step 8. `_unquoted`

In three pull requests by consumer cluster. Both projections keep offsets, so they can coexist.

- **8a.** Redirect readers: `destination`, `writes_summary`, `redirects_to_std_stream`, `stderr_to_stdout`, `closer_streams`, `heredoc_reading`, `fd_variables_blanked`.
- **8b.** Statement splitting: `statements_of`, `closer_fed`, `fed_statement_end`, `_logged_prints`, and through them `blocks_of`, `Checks`, `Holding`.
- **8c.** Words: `shell_words`, `_print_word_texts`, `cat_stages`, `runs_eval`, `assignments`, `Bindings`. They move to the quote projection here and to `Lexed.commands` in step 9, so they're touched twice; moving them only once means doing step 9 before 8c, which step 9's own review decides. Then delete `_unquoted` and the `ANSI_MARKS` reading (`marks_quotes` 12790, `as_written` 4891, `ANSI_QUOTE`).
- **Verdict change.** This is the risky step. The 356 measured texts all hinge on `$'…\'…'`, where the old reading inverts quoting for the rest of the line. Today the misreading is one of the unioned readings, so removing it can remove refusals. Bash decides. If any class is refused before and accepted after, the consumer keeps a refusal keyed on what the lexer itself reports (`Lexed.escaped`: an escaped quote in a `$'` span on a line that prints a value), not a second reader. `${…}` contents become a context (`python3 - ${X:-a|b}`; the test file pins such forms near line 2990).
- **Size.** 8a ±300, 8b ±400, 8c −350.

### Step 9. Command word and redirect list

- **Scope.** `Lexed.commands`; `command_word`, `LEADING_REDIRECT`, `STAGE_WORD`, `TARGET_WORD`, `SHELL_TOKEN`, `REDIRECT_WORD`, `without_redirects`, `_print_word`, `word_value`, `placed_targets`' tokenizing, `reserved_words`. Policy stays where it lives today: wrappers, "any word named `echo`," `unreadable_target`.
- **Verdict change.** Stricter: a quoted or escaped descriptor before the command word; `1<&2`.
- **Size.** ±600; split into words and redirects if larger.

### Step 10. Heredoc opener

Last because of the #513 history.

- **Scope.** `HEREDOC`, `HEREDOC_WORD`, `HEREDOC_OPERATOR`, `delimiter_faults`, `partly_quoted_delimiter`, `stray_at`, `nested_stray`, `real_heredoc`, `tight_lines`' use; the `STRAY_*` readings become filters. Lines 5172–5179 aren't touched.
- **Verdict change.** None expected.
- **Proof.** P4 is the gate, with zero differences.
- **Size.** −400.

### Step 11. Closure

- **Scope.**
  - Delete the views kept for rollback.
  - Add a test that the removed names are gone and that no regex constant embeds a quote grammar. That test fails until the readers listed under "Not yet assigned to a step" are moved or named as kept.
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
| Closer redirect split by a line continuation | accepted | Stays unless a follow-up reads every rule on bash's join (docstring 1337–1345). The lexer joins no lines |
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
| `tee`/`dd of=` variable target in `<(…)`, in `x=$(… \| tee "$f")`, or with an outer `f=x;` | the probed spellings are refused | Unknown spellings. The third is assignment scoping (`file_target_names` 12378), not a lexer task |

Two further forms are deferred to "a shared lexer" in the docstring but aren't in the issue:

- `{` alone closed by a `}` inside a line (842–849): stays; it needs statement pairing.
- A `case` pattern inside `$(` (820–826): closed in step 5.

## Not yet assigned to a step

The inventory names readers that no step moves and that the plan doesn't name as kept. Criterion 2 of the issue isn't shown for them until each has a step or a reason to stay:

- Boundary: `is_comment` (36 sites), `dequoted` (15), `_reads_on_open`, and the regular expressions `RHS`, `DECLARED`, `REF_PIECE`, `ARRAY_LITERAL`.
- Command word: `names_tee_or_cat`, `SHELL_PRINT`, `print_words`, `piped_openers`, `pipes_into_compound`, `Checker.statement_head`, `Bindings.read_words`, `Bindings.read_command_words`, `statement_codes`, `HIDDEN_OUTPUT`, `check_text`.
- Redirect target: `STDOUT_REDIRECT`, `LOG_TARGET`, `NUMBERED_STDOUT`, `OTHER_FD_TO_ENV_FILE`.

Step 0 assigns each of them, and the plan is updated in that pull request.

## What the standard proof can't see

- **Forms outside the corpus grammar.** The measurements found classes with one text in 16429, and `$$'` isn't generated at all. Each step adds the forms it reads differently to the corpus before it compares.
- **Step 9 has no old reader to compare with.** The command-word readers answer different questions, so P1 doesn't apply there and only P2 holds the step.
- **Errors that depend on the order of reads.** P2 compares body by body, each from a cold cache, which is how the fail-open of #645 stayed hidden. Step 0 adds a run that audits the bodies in a shuffled order in one process and compares with the cold result.
- **Consumer repositories.** Only this repository's 70 bodies are audited; the guard runs nowhere else today.

## Risks and stop conditions

**Risks**

- Removing a misreading removes a refusal that some body relied on (steps 5 and 8).
- `nested_walk` has only ever served the additional readings, where "failing closed" had one direction. As the only reader, its fail-closed choices (4542–4545) may hide a print.
- Mixed old and new projections during step 8.
- Run time: bodies go through the lexer once per nesting level, as today (docstring 6984–6986).

**Stop and re-plan when**

- any P4 difference appears;
- a body is refused before, accepted after, and bash prints, and it isn't fixed inside the step;
- the lexer needs a dialect flag to keep a verdict;
- a repository body gets a finding;
- a step exceeds about 800 changed lines in the module, or needs a third fix round—revert it, as #513 was.

## Open questions

1. **Is "refused before, accepted now, bash silent" allowed?** Criterion 3 of the issue permits it; the maintainers' constraint forbids it. The plan assumes forbidden unless the operator accepts a class per pull request. Steps 5 and 8 are much cheaper if it's allowed.
2. **Exact spellings** of the last two rows of the forms table.
3. **Does criterion 2 cover the Python and Node readers?** Assumed not.
4. **How wrong is `nested_walk` against bash?** Only reader against reader was measured. Step 0 should add a bash check of span ends before step 1 is trusted.
5. **Baseline in CI.** Is the differential kept as a hand-run tool with results in the pull request (the precedent of #640 and #645), or is a committed baseline wanted?
6. **Review of this plan.** One independent read checked 130 anchors (all hold), the three contradictions below (all hold) and the central claim. Its corrections are worked in above; the corpus counts under "Measured disagreements" weren't recounted, and the timings were about 1.7 times slower on the reviewer's run, with the measured text not recorded.
7. **Coverage.** `reusable-python-coverage` runs on this module; its threshold applies to the new code and wasn't read for this plan.

## Where the code contradicts the issue

- **The issue's strongest datum no longer reproduces.** `process_substitutions` delegates to `substitutions` (6639), and both end `cat <(echo "a ) $VALUE")` at 23. The live instance of that class is `open_at_end` (4170).
- **`shell_refs` and `process_substitutions` aren't independent readers** any more; `_outside_single_quotes` is `Checker._outside_single_quotes`.
- **The reader count is understated.** The issue says "at least twelve," "five" and "four"; the code has about thirty boundary deciders, at least fifteen command-word readers and at least twelve redirect readers.
- **The `expansions` scanner of #645 isn't a consolidation base.** It's a flat quote toggle; the base is `nested_walk`.
- **Repository body count.** The bodies of #640 and #645 state 77 and 79 `run:` bodies; `candidate_files`/`bodies_of` give 70, in 20 of the 31 candidate files, at `471c3d3`.
