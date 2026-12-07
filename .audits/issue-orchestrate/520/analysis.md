---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "520"
classification: "bug"
secondary-classes: ["security"]
route: "direct"
status: approved
created: "2026-12-05"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #520 — Masking guard: multi-line substitution comments, continuation-line redirects and other gaps the #517 review found
- **URL**: https://github.com/nolte/gh-plumbing/issues/520
- **Labels**: bug, cicd, security
- **Linked items**: #517 (origin; its review rounds @ 7cdd964, 5bf46c9, 93e1e76), PR #521 (merged 2026-12-05 as 3db5245; its pre-merge review @ 692fa77 produced form 8, in the issue's only comment). Earlier rounds: #507, #511, #513, #515.
- **Author / trust**: body and comment by `nolte` (association `owner`) — trusted; the Acceptance section is treated as the requirement.
- **Prior art checked**: `project/features/` (no masking-guard feature entry), open PRs for #520 (none; only #521, merged), the module docstring's "Not covered" list, which already documents forms 1–5 and 6 as #517 gaps (`scripts/workflow_command_masking.py:461-746`, entries at 701-711, 718-743).
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/520-masking-guard-gaps`, branch `fix/520-masking-guard-gaps` off develop @ 3db5245; ignore check `git check-ignore -q .audits/issue-orchestrate/520/analysis.md` → exit 1 (not ignored).
- **Requirements gate**: explicit operator override — no artifact under `project/requirements/`; the issue's Acceptance section plus the operator's hard constraints (below) are the requirement.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: security
- **Rationale**: the guard accepts shell forms that put an unmasked value into the log, an env file or the summary (a workflow-command-injection bypass of a CI security control); forms 5 and 8 are performance defects in the same tool.
- **Asserted cause verified**: confirmed for every form, see Measurements.

## Measurements

All on the worktree head 3db5245 unless stated. "Findings" = `len(audit_body(Body(...), entries=()))`.

| # | Claim | Status | Evidence |
|---|---|---|---|
| M1 | Forms 1, 2a, 2b, 3 (canonical SHELL_SHOWN), 4, 6a `\unset`, 6b `un""set`, 6c `declare -l` are accepted (0 findings) | established | orchestrator measurement on 3db5245 |
| M2 | Form 3 writes `x a\|b*<x>` unencoded into the summary; form 6b prints `::error::Q` to the log | established | orchestrator bash oracle |
| M3 | Form 5 is exponential: one line `echo "$V" ` + `$(`×N | established | N=10 0.15 s, 12 0.61 s, 14 2.47 s, 16 9.85 s (×4 per +2 → 2^N) |
| M4 | Form 5 cause: `substituted_log_prints` recurses into each body twice — directly (`:2627`) and through `logged_prints(body)` (`:2628` → `:2536`) — so each nesting level doubles the calls | established (reading; consistent with M3) | `scripts/workflow_command_masking.py:2610-2632`, `:2532-2538` |
| M5 | Form 8 is quadratic: `echo hi`×N + `} <<< "x" > f`×N | established | N=150 0.89 s, 300 3.04 s, 600 11.78 s (×~3.9 per ×2); #521 review: N=1200 2.3 s develop-before vs 49.5 s |
| M6 | Form 8 cause: `sink_units` calls `closed_group(units[:k], ...)` per fed closer (`:3106`); without an opener `closed_group` walks back over every earlier unit recomputing `balance` (`:1962-1984`); `units[:k]` copies O(k). Same shape in `logical_lines` (`:2129`) | established (reading; consistent with M5) | `:1962-1984`, `:3095-3110`, `:2129` |
| M7 | Form 4 cause: `writes_summary` only reads a `>` not preceded by a digit (`(?<![0-9<])>`), so `1> "$GITHUB_STEP_SUMMARY"` is no summary write; `ENV_FILE` has no such lookbehind, hence the env-file variant is refused | established (reading) | `:1846`, `:1065-1070` |
| M8 | Form 3 cause: `summary_text` marks a one-line group "inline" only when a statement's first word is in `OPENERS`; `(` isn't one, and statements split on `;`/`&&`/`\|\|`/`&` only, so only `true ) >> …` is read as the summary write | established (reading; behaviour per M1/M2) | `:4433-4451`, `OPENERS`/`CLOSERS` `:2306-2307` |
| M9 | Form 2c cause: `logical_lines` joins on any trailing `\` without backslash parity | established (reading) | `:2111`; second parity-blind check `:4022` |
| M10 | Forms 1/2a/2b cause: `_unquoted` and `logical_lines` read each physical line alone; a `#` inside an open `$(` isn't a comment to them, an open quote/`${`/backtick/`$'` doesn't join the next line | established (reading; behaviour per M1) | `:1628-1666`, `:2089-2150`, `destination` `:1774-1832` |
| M11 | Form 6 cause: `file_target_names` matches `unset`/`declare`/… after `w.strip("\"'")` only (edge quotes; no backslash/inner-quote removal); a name argument must fullmatch an identifier, so `"RUNNER_TEMP[0]"`, `$n`, `"$1"` are skipped, not failed closed; attribute flags ignored; only `function mktemp`, `mktemp()`, `alias mktemp=` void mktemp trust | established (reading; 6a–6c per M1) | `:5302-5350`, esp. `:5327-5338`; `dequoted()` exists at `:1269` |
| M12 | Form 7 holds and needs both entries: with `install_dir="$1"` inserted before `echo "$install_dir" >> "$GITHUB_PATH"`, 0 findings with ALLOWED; dropping only the file-wide `install_dir` entry (`:1450`) → 1 finding (`install_dir` unmasked); dropping only `<env line start>` (`:1467`) → 1 finding | established | scratch run against the worktree; `actions/setup-vale/setup-vale.sh:155` assigns, `:157` sinks |
| M13 | Baseline: self-audit rc=0 (1.9 s); 2803 tests collected | established | `python3 scripts/workflow_command_masking.py`; `pytest --collect-only` |
| M14 | Forms 6d–6h (`unset "RUNNER_TEMP[0]"`, `n=…; unset $n`, `fn() { unset "$1"; }`, `alias -- mktemp=`, `hash -p`) are accepted on 3db5245 | established | orchestrator `audit_body(entries=())`: 0 findings each |
| M15 | Trusted names/dirs are per-body ContextVars read by `unreadable_target` from inside `destination` → `logged_prints` | established | `:1706-1707`, `:1753-1754`, set/reset `:5355-5360` |

## Scope

- **In scope**: all eight forms (body 1–7, comment 8) in `scripts/workflow_command_masking.py`; tests in `scripts/tests/test_workflow_command_masking.py`; the module docstring's "Not covered" / "Refused although harmless" lists and the `Allowed` docstring; the setup-vale ALLOWED entries (form 7). One PR.
- **Out of scope**: other "Not covered" entries not named by #520 (`cd /dev`, symlinks, command-written streams, `""$GITHUB_STEP_SUMMARY`, `$'\'' #'`, …); edits to audited workflows or `actions/setup-vale/setup-vale.sh`; non-reusable workflows; a real bash parser.

## Route

- **Decision**: direct — operator-confirmed 2026-12-05.
- **Rationale**: one outcome (close the #520 gaps), one file pair, one PR strand, no roadmap item; operator chose one PR for all eight forms.

## Hard constraints (every code package P1–P9)

- **HC1**: each form refused fail-closed with a test that fails on 3db5245 and passes after — or kept under "Not covered" with the reason (naming the missing parser).
- **HC2**: nothing 3db5245 refuses is accepted afterwards (proved in P10; each package keeps the full suite green).
- **HC3**: interpreter detection unchanged — `git diff 3db5245 -- scripts/workflow_command_masking.py` touches no line using `PY_INTERPRETER`/`JS_INTERPRETER`; interpreter tests green.
- **HC4**: `python3 scripts/workflow_command_masking.py` stays rc=0.
- **HC5**: the form's docstring entry removed/rewritten; new harmless refusals listed under "Refused although harmless".
- Tests: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests -q` from the worktree.

## Work packages

All packages edit the same two files: dispatch is **serial**. Performance first (makes P10's fuzzing fast), then local fixes, then riskier reading changes, differential review last.

### P1 — Bound the nested-substitution reading (form 5)
- **Problem statement**: `substituted_log_prints` reads each nested body twice per level → 2^N.
- **Acceptance criteria**: (a) `logged_prints`/`substituted_log_prints` return exactly what 3db5245 returns on every corpus line (equivalence harness/test); (b) `echo "$V" ` + `$(`×32 audits < 2 s, timings for N = 8/16/32/64 reported, doubling N at most ~quadruples time; (c) "many `$(` left open" (`:741-743`) removed from "Not covered"; HC2–HC5.
- **Approach (non-binding)**: compute `deeper` once and pass it, or memoise per call tree; a module-level text-keyed `lru_cache` is wrong (M15) — scope any cache to one `audit_body` call or key it on the trust context; test with two bodies differing only in trust.
- **Touched**: `substituted_log_prints` `:2610-2632`, `logged_prints` `:2502-2538`, maybe `substitution_bodies` `:2580-2588`, `summary_substitutions` `:2591-2607`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: none

### P2 — Linear closer-group reading (form 8)
- **Problem statement**: an unbalanced fed closer walks back over all earlier units recomputing balance → O(N²).
- **Acceptance criteria**: (a) `closed_group` text identical to 3db5245 for every call in the suite; (b) #521 body timings at N = 300/600/1200/2400 with t(2N)/t(N) ≤ 2.5 and N=1200 within 2× of 2.3 s; balanced `closers_1200` not slower than 3db5245; HC2–HC5.
- **Approach (non-binding)**: per-body cached `balance`/`code_of` per unit (prefix sums), index instead of `units[:k]`; same for `logical_lines` `:2129`.
- **Touched**: `closed_group` `:1962-1984`, `sink_units` `:3095-3147`, `logical_lines` `:2124-2137`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P1

### P3 — `1>` into the summary (form 4)
- **Problem statement**: `writes_summary` ignores a digit-prefixed `>`, so `{ echo "$VALUE" 1> "$GITHUB_STEP_SUMMARY"; } > f` passes.
- **Acceptance criteria**: that form and the `1>>` spelling refused, each tested; `2> "$GITHUB_STEP_SUMMARY"` reading unchanged (test); docstring entry `:735-740` removed; HC2–HC5.
- **Touched**: `writes_summary` `:1835-1846`, maybe `SUMMARY_FILE` `:1069-1070`, `summary_text` `:4415-4480`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P2

### P4 — Every statement of a one-line subshell into the summary (form 3)
- **Problem statement**: `( …; … ) >> "$GITHUB_STEP_SUMMARY"` is read as a summary write of its last statement only.
- **Acceptance criteria**: `( echo "x $(shown "$VALUE")"; true ) >> "$GITHUB_STEP_SUMMARY"` and the `( … || true )` variant refused; the same with `md_code`/`md_pre` encoding still accepted; nested `( { …; } )` tested; docstring entry `:730-734` removed; HC2–HC5.
- **Touched**: `summary_text` inline detection `:4433-4451` (treat `(`/`)` as opener/closer), maybe `redirected_groups` `:2764-2848`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P3

### P5 — Backslash parity for line joining (form 2c)
- **Problem statement**: an even run of trailing backslashes (`echo "$V" \\`) is joined to the next line, which bash doesn't do.
- **Acceptance criteria**: `echo "$VALUE" \\` + `# > f` refused; odd runs (`\`, `\\\`) still join (test); trailing backslashes in single quotes behave as in bash (oracle-checked test); escaped-backslash clause of `:723-729` removed; HC2–HC5.
- **Touched**: `logical_lines` `:2111`, check at `:4022`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P4

### P6 — Comment inside an open substitution (form 1)
- **Problem statement**: a comment-starting `#` inside `$(` hides the `)` from bash, but the guard ends the substitution there and reads following redirects as the line's.
- **Acceptance criteria**: `echo "$VALUE" $(true # x) > f` + `)` refused, plus backtick and `<(`/`>(` variants where bash reads the same; `$(true) # x` and `$(echo a#b) > f` keep their reading (tests); docstring entry `:718-722` removed; HC2–HC5.
- **Approach (non-binding)**: in `_unquoted`, a word-start `#` at `depth > 0` ends the scan with the substitution open, so `opens_substitution` holds and `destination` returns log (`:1813-1814`).
- **Touched**: `_unquoted` `:1628-1666`, maybe `substitutions` `:2541-2577`, `_skip_balanced` `:4813-4832`, `code_of` `:2930-2934`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P5

### P7 — Redirects on the continuation line of an open quote, `${`, backtick or `$'` (forms 2a, 2b)
- **Problem statement**: a line leaving a quote/`${`/backtick/`$'` open continues the command on the next line, but the guard reads lines alone, so `>&2` or `>> "$GITHUB_OUTPUT"` there isn't the print's.
- **Acceptance criteria**: `echo "$VALUE" > f "` + `" >&2` and `echo "$VALUE" > f x"` + `"y >> "$GITHUB_OUTPUT"` refused (the latter by the env-file rule), plus `${`, backtick, `$'` variants, each oracle-checked; a value-free multi-line string (`msg="a` / `b"`) keeps its reading; docstring entry `:723-729` removed; HC2–HC5 (HC4 load-bearing, see Q3).
- **Options**: (a) join physical lines across an open quote in `logical_lines` — closest to bash, but shifts unit indices used by block dominance, `assignments` and finding line numbers; (b) additive fail-closed: on a print-bearing line leaving a quote open, disbelieve its file redirects (log, as `opens_substitution` at `:1813`) and also read the continuation lines up to the close for an env-file/summary write attributed to that print. Recommendation: (b).
- **Touched**: `_unquoted` `:1628-1666` (report open-quote state like depth), `destination` `:1774-1832`, `sink_units` `:3095-3147`, `logical_lines` `:2089-2150` (option a); tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P6

### P8 — Obfuscated `unset`, attribute and alias spellings void trust (form 6)
- **Problem statement**: `file_target_names` recognises only plain spellings and silently skips unreadable name arguments, so nine spellings keep a runner dir, trusted name or `mktemp` trusted.
- **Acceptance criteria**: each of the nine #520 §6 spellings followed by `echo "$VALUE" > "$RUNNER_TEMP/dev/stderr"` (or `> "$f"`, `> "$tmp"`) refused, one test each, each confirmed leaking on 3db5245 by the oracle; by construction fail-closed: words compared after `dequoted()` (`:1269`); an `unset`/`declare`-family word with a non-literal or subscripted argument, an attribute flag (`-l -u -c -n -i -a -A`), any `alias` naming `mktemp` in its words, `hash -p`, and `eval` of text naming `mktemp` void the affected trust (all names/dirs where the target can't be told); the #517 entry `:701-711` removed or reduced to what stays out (with the missing-parser reason); HC2–HC5.
- **Touched**: `file_target_names` `:5302-5350`, `MKTEMP` `:5299`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P7

### P9 — Bind ALLOWED entries to the value's origin (form 7)
- **Problem statement**: setup-vale's file-wide `install_dir` entry (`:1450`) and its sink-line-bound `<env line start>` entry (`:1467`) keep covering the sink after an extra `install_dir="$1"`, though both reasons rest on `setup-vale.sh:155`.
- **Acceptance criteria — Option A (recommended)**: `Allowed` gains an origin pin (e.g. `assigned=` = exact text of the one assignment the reason relies on); `Checker.allowed` (`:4089-4119`) covers only when every assignment of the name in the body (`assignments()` plus the unset/read/for forms P8 counts) is that line; both setup-vale entries pin `install_dir="${RUNNER_TEMP}/setup-vale-${version}-$(basename "$work")"`; tests reproduce M12 (→ a finding for each entry) and a changed pinned assignment (→ entry stale, reported unused); self-audit rc=0; `Allowed` docstring "It binds the line, not the value's origin" (`:1313-1315`) rewritten. **Option B**: no code change; `Allowed` docstring and "Not covered" state why the sink binding suffices (in-repo file, reviewed edits, stale-entry check); a test pins M12 as documented behaviour. See Q1.
- **Touched**: `Allowed` `:1299-1331`, `Checker.allowed` `:4089-4119`, entries `:1444-1451`, `:1467-1468`, `audit()` unused-entry reporting `:5482-5506`; tests.
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P8 (option A reuses P8's assignment/unset counting)

### P10 — Differential review with a bash oracle (read-only, final)
- **Problem statement**: #513/#515/#517 introduced fail-open regressions found only by differential fuzzing; Acceptance demands proof against the previous head.
- **Acceptance criteria**: a report, no code edits: (a) corpus = every test input, forms 1–8 with variants, generated forms per class (hostile values such as `VALUE=$'Z\n::error::Q'`); (b) `audit_body(entries=())` on 3db5245 and on the PR head; (c) forms refused on 3db5245 and accepted on head listed — must be zero — and every head-accepted form run in bash showing no leak (`::` command or `##[` on the log, raw value in an env file, unencoded value in the summary); (d) interpreter detection: no changed line using `PY_INTERPRETER`/`JS_INTERPRETER`, identical `lang` per unit on the corpus; (e) P1/P2 timings and self-audit rc=0 confirmed on the final head. Findings routed back to the owning package.
- **Touched**: none in the repository (scratch corpus and report only).
- **Specialist**: `general-purpose` (needs Bash for both revisions and the oracle; `nolte-engineering:python-code-reviewer` and `nolte-engineering:code-security-reviewer` are Read/Grep/Glob only).
- **Depends on**: P1–P9

### Specialist resolution
- `/home/nolte/repos/github/claude-shared/agents/*.md` (19 agents): none implements Python or runs an oracle (docs/review/config agents; closest `cicd-pipeline-reviewer`, read-only, pipeline-level) — refuted as source here.
- Installed `nolte-engineering` (nolte-shared 0.1.11): `fullstack-developer` ("… fix a bug … plus matching tests"; Bash/Edit) — confirmed for P1–P9. `unit-test-generator` (scaffolds against `spec/project/test-tier-unit/`) not split out: tests are coupled to each fix. `general-purpose` (built-in) — confirmed for P10.

## Existing installations / upgrade / rollback

not applicable — the change is confined to `scripts/workflow_command_masking.py` and its tests, which run only in this repository's static CI; it ships no deployable artefact change and touches no persisted state, consumer configuration key, invocation name or artifact path (no reusable workflow is edited).

## Dependency ordering

P1 → P2 → P3 → P4 → P5 → P6 → P7 → P8 → P9 → P10 — strictly serial (same file). Logically P3–P6 and P8 are independent; serial order is for merge safety only.

## Risks

- **Fail-open regression from a new reading rule** (4 of 6 #513 rounds regressed interpreter detection; #515/#517 regressions found only by fuzzing) — mitigation: P10 differential + bash oracle vs 3db5245; prefer "disbelieve a redirect" over "believe a new one".
- **P1 cache leaking trust across bodies** (M15) — mitigation: per-`audit_body` scope; two-body test.
- **P7 blast radius** (joining shifts unit indices) — mitigation: option (b); P10 also compares finding line numbers.
- **Self-audit turns red** after P6/P7/P8 fail closed on a real workflow — mitigation: self-audit per package; a hit is either a real leak (workflow fix as a separate package, operator call) or a harmless refusal to list.
- **New rules re-introduce slowness** — P10 re-times P1/P2 bodies on the final head.
- **Security-sensitive path** (CI security control): before the PR, a security-briefed read-only diff review scoped to the guard's sink/trust readings, from a session rooted in the worktree (`security-review`); `code-security-reviewer` has no shell, so oracle work stays with P10.

## Open questions

Operator decisions 2026-12-05: Q1 → Option A, only the two form-7 setup-vale `install_dir` entries; Q2 → bound and remove the "Not covered" entry; Q3 → option (b), additive fail-closed; Q4 → direct route, plan approved.

- **Q1 (form 7 / P9)**: Option A (origin pin in `Allowed`, both setup-vale entries pinned to `setup-vale.sh:155`, fail closed on any other assignment) vs Option B (docstring rationale for sink binding). Recommendation A (checkable, small; M12 shows B rests on review alone). Apply A also to `result`/`version`/`sha256` (`:1444-1449`) or only the two form-7 entries?
- **Q2 (form 5 / P1)**: a bound is feasible (M4). Confirm the "Not covered" entry is removed rather than kept as pathological.
- **Q3 (P7)**: option (b) vs (a)? Unestablished whether the tree holds print lines with an open quote — settled by the self-audit after P7.
- **Q4 (route)**: confirm direct route (single PR) for all eight forms.

## Findings

<!-- filled during dispatch -->

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| P1 cause wider than M4: process-substitution bodies read once per backtick reading; heredoc lines too | specialist result | fixed directly (85d4cc8) | `<(`×14: 3.8 s on 3db5245 | none |
| P2 cause wider than M6: per-closer group predicates and `redirected_groups` walk-back also quadratic | specialist result | fixed directly (d6a3a3a) | without them t(2N)/t(N) ≈ 2.8 | none |
| P3: `1>>` already refused on 3db5245 (second `>`) | specialist result | plan corrected; test pins it | `1>>` into summary | none |
| P5: separate-only reading would drop 651 prior refusals (HC2) | specialist result | fixed directly (e499aa2): bodies whose join rules differ are read both ways, findings united | `echo "x $(shown "$V")" \\` + `>> "$GITHUB_STEP_SUMMARY"` | none |
| P5: trailing space on a continuation line swallowed by `strip()` | specialist result | fixed directly (e499aa2, amended before push) | `echo a \` / `"$V" \ ` / `> f` | none |
| P6: blanking the rest of line after `#` dropped summary writes in 190 bodies (HC2) | specialist result | fixed directly (80af0aa): depth reports open, text unchanged | generated variants | none |
| 2000-line continuation chain takes ~37 s, same on 3db5245 | specialist result | pre-existing, out of scope; recorded | 2000 `\` lines | not filed (operator decision at close) |
| P7 cause wider than planned: a value *on* an open quote's continuation line was never read (`echo "` / `$VALUE` / `" >&2`) | specialist result | fixed directly (c7751b6) | bash oracle `::error::` | none |
| P8 related: `printf -vf`, `read "f"`, nameref rebinding, `PATH`/`BASH_CMDS` voiding mktemp | specialist result | fixed directly (579debe) | tests | none |
| "a mask line that isn't a statement" (`msg="`, `x=$(shown "$x")`, `"`) stays under Not covered | specialist result | out of scope, stays documented | docstring | not filed |
| `assignments()` reads a multi-line quoted RHS holding a value as a literal (`x="` / `$VALUE` / `"`; `echo "a $x"`), accepted on 3db5245 and head | specialist result, orchestrator-confirmed (bash `::error::`) | in class of form 2 → fixed in this PR as P7b (460cbd2) | see cell | none |
| P10 @460cbd2 B1: a line opening a quote without a print inverted the next line's reading (`: "` / `" ; echo "$VALUE" "` / `"`) | P10 review (general-purpose), orchestrator-confirmed (bash leaks) | blocking → fixed in R1 (a121ebb) | see cell | none |
| P10 @460cbd2 B2: `eval`/`command eval`/`builtin eval`, `declare -g "f=…"`, `export --` in a function not bound; bypassed the constant rule and the setup-vale pin | P10 review, orchestrator-confirmed | blocking → fixed in R1 (7cbbca3) | `eval 'f=/dev/stderr'` | none |
| P10 @460cbd2 B3: `$'a\'` over a line end hid a summary redirect on the next line | P10 review, orchestrator-confirmed | blocking → fixed in R1 (6cdaa6e, c54b9d0) | see cell | none |
| P10 @460cbd2 NB1–NB5: runtime command words/alias/trap; JOINED_LINES overflow and heredoc in a quote; multi-line subshell into summary; `x=(` array; setup-vale pin not binding RHS names | P10 review | in class → fixed in R1 (7cbbca3, a121ebb, 258a4ec, fdf1125, a340003) | tests | none |
| R1 oracle: a line starting inside `$(`/backtick read alone (`: "$(true` / `)"; echo x"$V" > f "$(true` / `)" >&2`) | R1 specialist (P10 oracle on interim head), orchestrator-confirmed (bash `::error::`) | fixed directly (13c3bee) | see cell | none |
| P10 NB7: quadratic summary-group runtime (800 groups 39 s), pre-existing | P10 review | out of scope (operator: not in R1) | 800 summary groups | follow-up proposed at close |
| `case` inside `$(` (oracle class c1, 144 leaks), pre-existing, documented | P10 review | out of scope, stays documented | generated c1 | follow-up proposed at close |
| `source /dev/stdin <<< 'f=/dev/stderr'` (oracle class c6, 12 leaks), pre-existing, `source` under Not covered | R1 specialist | out of scope, stays documented | generated c6 | follow-up proposed at close |
| P11 @13c3bee F1: quote continuation applies only to print rules; `Bindings`, constant rule, multi-line trap text and `exec` redirects still read a line starting inside a quote/`$(` alone (`f=out.txt` / `: "` / `"; eval f=/dev/stderr` / `echo "$VALUE" > "$f"`) | P11 review (general-purpose), orchestrator-confirmed (bash `::error::`) | blocking → R2 | see cell | none |
| P11 @13c3bee F2: `eval --` not read; eval nesting beyond EVAL_DEPTH=3 accepted (fail-open) | P11 review, orchestrator-confirmed | blocking → R2 | `eval -- f=/dev/stderr` | none |
| P11 @13c3bee F3: runtime-named binder sets `Bindings.unknown` but the constant rule ignores it (`n=x; declare -g "$n=$VALUE"`) | P11 review, orchestrator-confirmed | blocking → R2 | see cell | none |
| P11 N1 (`time -p`/`command -p`/`{fd}<`/`alias $c`), N3 (`)` in a comment inside `x=(`), doc nits a–c | P11 review | in class → R2 | P11 repros | none |
| P11 N2 (case `)` closes a subshell's `(`; `"$s"` summary alias pre-existing), N4 (setup-vale pin doesn't pin `basename`), N5 (nested multi-line subshells ~3× slower) | P11 review | out of R2: document / follow-up proposed at close | P11 repros | follow-up proposed at close |
| P12 @3f5d399 B1: heredoc opener followed by an open context on the same line; bash reads the next lines as quote text, the guard as heredoc body (`cat <<EOF >/dev/null; : "` / `"; unset RUNNER_TEMP` / `EOF`); `quote_joined` docstring wrong | P12 review (general-purpose), orchestrator-confirmed (bash leaks) | blocking → R3 (fail-closed) | see cell | none |
| P12 B2: a `<<` inside quotes read as a heredoc opener hides the following lines (`echo "use <<true" > /dev/null` / `echo "$VALUE"` / `true`) | P12 review, orchestrator-confirmed | blocking → R3 (fail-closed) | see cell | none |
| P12 B4 (exec redirect in eval/trap code not read by the summary rule), B5 (`BASH_ALIASES[u]=unset`) | P12 review | in class → R3 | P12 repros | none |
| P12 B3: unbalanced quoted `(`/`)` inside `$(…)` merges the next statement (`: $(: ")"); unset RUNNER_TEMP`), pre-existing; B6 `mapfile/readarray -C`; B7 `select` menu on stderr | P12 review, B3 orchestrator-confirmed | out of R3: document under Not covered | P12 repros | follow-up proposed at close |

## Dispatch log

<!-- appended during operation 5 -->
2026-12-05 P1+P2 dispatched to nolte-engineering:fullstack-developer — 85d4cc8 (P1: per-call memo keyed on trust; also `<(`/`>(` and heredocs were exponential) and d6a3a3a (P2: `ClosedGroups`; also `redirected_groups` and per-closer predicates were quadratic). Orchestrator check: 3247 passed, self-audit rc=0, INTERPRETER diff 0, `$(`×24 0.02 s, form 8 N=1200 1.85 s.
2026-12-06 P3–P6 dispatched to nolte-engineering:fullstack-developer — e4d98ec (P3 form 4), bf178e0 (P4 form 3), e499aa2 (P5 form 2c), 80af0aa (P6 form 1). Specialist differential vs 3db5245: 97,089 bodies, 0 newly accepted, 0 with fewer findings, 6,397 newly refused. Orchestrator check: 3315 passed, self-audit rc=0 (2.1 s), INTERPRETER diff 0, forms 1/2c/3/4 accepted on 3db5245 and refused on head.
2026-12-06 P7–P9 dispatched to nolte-engineering:fullstack-developer — c7751b6 (P7 forms 2a/2b, option b), 579debe (P8 form 6, 14 spellings), 8bb6d7e (P9 form 7, option A, `Allowed.assigned`). Specialist differential vs 3db5245: 145,164 bodies, 0 newly accepted, 0 fewer findings. Orchestrator check: 3361 passed, self-audit rc=0 (2.3 s), INTERPRETER diff 0, forms 2a/2b/6 refused on head and accepted on 3db5245; `msg="a`/`b"` control unchanged. P7b dispatched for the multi-line assignment finding.
2026-12-06 P7b to nolte-engineering:fullstack-developer — 460cbd2 (`open_assignments`: a RHS leaving a context open over an expansion is unknown, in `Checker.assigned` and `bindings()`). Specialist differential: 162,126 bodies, 0 newly accepted, 0 fewer findings. Orchestrator check: 3374 passed, self-audit rc=0 (2.4 s), INTERPRETER diff 0, `x="`/`$VALUE`/`"` and `x="a`/`$VALUE"` refused on head, accepted on 3db5245. P10 dispatched at head 460cbd2.
2026-12-06 P10 to general-purpose (read-only, bash oracle) — reviewed head 460cbd2: 36,204 bodies, 0 newly accepted, 0 fewer; interpreter unchanged; 3374 passed; blocking B1–B3, non-blocking NB1–NB7. Operator scope: fix B1–B3 + NB1–NB5 in R1, NB7 not.
2026-12-06 R1 to nolte-engineering:fullstack-developer — head 13c3bee (a121ebb, 6cdaa6e, 7cbbca3, fdf1125, 258a4ec, a340003, c54b9d0, 13c3bee). Specialist differential: 191,061 bodies, 0 newly accepted, 0 fewer; oracle leaks 1446 → 156 (c1 144, c6 12). Orchestrator check: self-audit rc=0, INTERPRETER diff 0, B1/B2a/B2b/B3/B3b/NB1/13c3bee forms refused on head and accepted on 3db5245, `trap 'rm -f "$f"' EXIT` still accepted. Re-review (P11, general-purpose, read-only, bash oracle) dispatched at head 13c3bee.
2026-12-06 P11 re-review (general-purpose, read-only, bash oracle) — reviewed head 13c3bee: HC2 266,526 bodies, 0 newly accepted / 0 fewer vs 3db5245; HC1/HC3/HC4 met; oracle leaking-accepted 18000 (base) / 9427 (460cbd2) / 611 (head), 0 accepted-on-head-refused-on-460cbd2; blocking F1–F3. Orchestrator: 3426 passed on 13c3bee, F1/F2a/F2b/F3 confirmed (0 findings, bash leaks). Operator: R2 = F1–F3 + EVAL_DEPTH fail-closed + N1 + N3 + doc nits; N2/N4/N5 documented/follow-up. R2 dispatched to nolte-engineering:fullstack-developer.
2026-12-06 R2 to nolte-engineering:fullstack-developer — head 3f5d399 (6b080f5 F1 shared quote-joined reading, c1a9761 F2, b49187c F3 `Bindings.rebound`, a96684a N1, 66a730c N3, 3f5d399 docs). Specialist: 3497 passed; HC2 266,922 bodies, 0 newly accepted / 0 fewer vs 3db5245 and vs 13c3bee; oracle leaking-accepted 18,109 / 709 / 413 (base / 13c3bee / head), residue documented (case in `$(`, `source /dev/stdin`, `env $e`, N2). Orchestrator check: self-audit rc=0 (3.7 s), INTERPRETER diff 0, F1/F2a/F2b/F3 and B1–B3/NB1 repros refused on head, `trap 'rm -f "$f"' EXIT` accepted, open `"$(` print chain linear (n=200/400/800: 2.5/5.1/10.9 s). Confirmation review P12 (general-purpose, read-only, bash oracle) dispatched at head 3f5d399.
2026-12-06 P12 confirmation review (general-purpose, read-only, bash oracle) — reviewed head 3f5d399: HC2 266,526 + 64,568 bodies, 0 newly accepted / 0 fewer vs 3db5245 and 13c3bee; HC1/HC3/HC4 met; 3497 passed; open-context cases scale ~linearly; findings B1–B7 all pre-existing (accepted on 3db5245). Orchestrator confirmed B1–B3 (0 findings, bash leaks). Operator: R3 = B1, B2, B4, B5 fail-closed; B3, B6, B7 documented + follow-up; then a targeted review of the R3 diff only, then close. R3 dispatched to nolte-engineering:fullstack-developer.
2026-12-07 R3 to nolte-engineering:fullstack-developer — head bc6f309 (d6f8573 B1+B2 heredoc opener read as bash does: `opens_after_heredoc` refuses an open context after `<<`, stray `<<` in quotes/`${`/comment/`((` gets a second STRAY_SKIPPED reading, findings = union; a2bacd4 B4 summary code in eval/trap read, unreadable eval/trap/runtime command word → `<command output>`; 1df94c0 B5 any `BASH_ALIASES` mention = alias definition and rebind of `shown`/`md_*`; bc6f309 B3/B6/B7 under Not covered, D1). Deliberate change: `{ echo "uploaded<<EOF"; … } >> "$GITHUB_OUTPUT"` now refused as `<env line start>` (bash writes a multi-line env line). Specialist: 3586 passed; HC1 R3 tests vs 3db5245 83 failed / 8 passed (intended); HC2 335,608 bodies, 0 newly accepted / 0 fewer vs 3db5245 and vs 3f5d399; oracle leaking-accepted 28,908 / 2,522 / 51 (base / 3f5d399 / head), the 51 = 15× B3 + 36× rb-mask, both documented; stray-`<<` bodies ~2.5× constant factor, linear. Orchestrator check: self-audit rc=0 (2.1 s), INTERPRETER diff 0, B1/B2/B5/trap-echo and B4 ev/ev--/tr/evfd repros 0/0/≥1 (3db5245 / 3f5d399 / head), B3 0 everywhere (documented), harmless heredoc/RUNNER_TEMP forms unchanged.
2026-12-07 P13 targeted R3-diff review (general-purpose, read-only, bash oracle) — reviewed head bc6f309 (scripts identical at 30c62c5): no regression (own differential 34,768 bodies r2→head: 0 fewer, 4,586 more; repo audit 0 findings / 0 stale). Blocking, all pre-existing (0 on 3db5245/3f5d399/head, bash leaks), variants of R3 forms: F1 `((` left open after `<<` (B1); F2 quote inside a backtick around `<<` (B2); F3 `((`/`$((` opened on the previous line (B2); F4 `$[ ]`, array subscripts, `\<<`, one-line backtick `cat <<x` (B2, fix or document); F5 runtime command word + backtick/`${` open over the line in eval summary code (B4). Non-blocking: ANSI-C `$'…\x45…'` alias/BASH_ALIASES names on the mask path (pre-R3 root, undocumented); one-line many quoted `<<` quadratic (19.8 s at n=2000). Docstrings inaccurate: :393, `opens_after_heredoc`, `real_heredoc`, `code_summary`. Orchestrator confirmed F1, F2, F3, F5 (head 0 findings; bash log leak ×3, raw summary ×1).
2026-12-07 R4 (docs only) to nolte-engineering:fullstack-developer — 8fe2aef: F1–F5, ANSI-C alias names and the many-quoted-`<<` time bound under Not covered; docstrings of the module (~393, ~931), `opens_after_heredoc`, `real_heredoc`, `code_summary` corrected. Orchestrator check: AST without docstrings identical to a9d0e78, self-audit rc=0; specialist: 3586 passed, pre-commit passed. Close-out: artifact removed, PR via pull-request-create.
