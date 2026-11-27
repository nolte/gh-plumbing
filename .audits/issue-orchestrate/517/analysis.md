---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "517"
classification: "bug"
secondary-classes: ["security"]
route: "direct"
status: approved
created: "2026-11-27"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #517 — Masking guard: comment redirects, >&2 in non-last pipeline stages and other forms the #515 review found
- **URL**: https://github.com/nolte/gh-plumbing/issues/517
- **Labels**: bug, cicd, security
- **Linked items**: follow-up to #515 (closed by PR #518, merged as 49fa87b); predecessors #513, #507, #492
- **Prior art checked**: PR #518 (merged); no open PR references #517 (`gh pr list --state all --search 517` returned only #518); no `project/features/` or roadmap entry
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/517-masking-guard-review-forms`, branch `fix/517-masking-guard-review-forms` off `origin/develop` 49fa87b; detect=200; created via fallback `git worktree add -b`; ignore check `git check-ignore -q` on this path: ignored=1
- **Trust**: issue author `nolte` is the repository owner; no comments
- **Requirements gate**: no artefact under `project/requirements/` for #517; **operator override recorded 2026-11-27** — the issue's forms and its Acceptance list are the requirement

## Classification

- **Primary class**: bug
- **Secondary class(es)**: security
- **Rationale**: the guard accepts shell forms that leak an unchecked value to the log, an env file or the step summary; a defect in a security control (confirmed by the operator, as for #513/#515)
- **Asserted cause verified**: confirmed on develop 49fa87b by running `guard.audit` on each form (probe built from the test file's `workflow()`/`check()` helpers):
  - Form 1 — `echo "x $VALUE" # > f.txt`, `#> f.txt`, heredoc opener `cat <<EOF #> f.txt`: no finding. `destination()` (`scripts/workflow_command_masking.py:1516`) reads `STDOUT_REDIRECT` on `unquoted(text)` without removing the trailing comment; `code_of()` (:2494) is not applied there. **established**
  - Form 2 — six listed forms plus `|&`: no finding; controls `>&2 | cat > f.txt` and `>&2 | tee > f.txt` report `VALUE`. In `_logged_prints` (:2221) the `by_tail`/`logs` branch only records a print when the pipeline `reaches_log`; `to_std_stream()` is consulted only in `close()` for group closers. **established**
  - Form 3 — group, `if … fi`, `for … done` with `2>&1 >/dev/null` and closer `>> "$GITHUB_STEP_SUMMARY"`: no finding; control `2>> "$GITHUB_STEP_SUMMARY"` reports `VALUE`. **established** for the accept/refuse behaviour; the exact code path in `numeric_printf_args` (:4733) and the summary rule is **unestablished** (not traced; the specialist traces it before editing)
  - Form 4 — `>/dev/std"err"` and `f=/dev/stderr; … > "$f"`: no finding; control `>/dev/stderr` reports `VALUE`. `LOG_TARGET` (:1501) and `STREAM_PATH` (:1885) match only a literal path. **established**
  - Form 5 — `Allowed("actions/setup-vale/setup-vale.sh", ENV_LEADING, …)` (:1295) has no `step`, `after` or `source`; the script has one line-start env write (`actions/setup-vale/setup-vale.sh:157`). **established**
  - Issue line numbers refer to 0d1ae7c; the numbers above are develop 49fa87b (same positions for `destination`, `_logged_prints`, `code_of`).
  - The review's "116,297 forms, no regression" figure is **unestablished** here (prior art, not re-run); P4 measures afresh.

## Scope

- **In scope**: refuse forms 1, 2, 4 fail-closed with tests; refuse form 3 fail-closed with tests (operator decision 2026-11-27); narrow the setup-vale `ENV_LEADING` entry to its one line by an anchor that goes stale when the line is gone (operator decision 2026-11-27); update the module docstring (predicate text, "Not covered", "Refused although harmless") to match; differential proof against develop 49fa87b with a bash oracle.
- **Out of scope**: any change to interpreter detection (`PY_INTERPRETER`/`JS_INTERPRETER` usage stays byte-identical to develop — acceptance criterion and standing feedback from #513); other "Not covered" entries; `${{ … }}` expressions; non-reusable workflows.

## Route

- **Decision**: direct
- **Rationale**: one coherent outcome (guard refuses the five reviewed forms), one PR strand, two files, no roadmap item.

## Work packages

### P1 — Shell redirect reading: forms 1, 2 and 4

- **Problem statement** (hypothesis, refutable): (1) `destination()` reads a redirect inside a trailing `#` comment; (2) a print that sends its own stdout to a standard stream in a non-last pipeline stage is dropped when the pipeline's tail writes a file, because the `to_std_stream()` rescue runs only for group closers — including `{ cat >&2; } <<EOF > f.txt`; (4) a stream path that is partly quoted or held in a variable (`>/dev/std"err"`, `> "$f"`) is read as a plain file.
- **Acceptance criteria**: every form listed in the issue under 1, 2 (incl. the `|&` variants and the heredoc group) and 4 yields a finding naming `VALUE`; each has a parametrized test in `scripts/tests/test_workflow_command_masking.py`; `echo "x $VALUE" > f.txt` and `echo "x # $VALUE" > f.txt`-style harmless controls stay accepted where they are accepted on develop, or the new refusal is listed under "Refused although harmless"; the repository self-audit test stays green; full suite green.
- **Touched files / artifacts**: `scripts/workflow_command_masking.py`, `scripts/tests/test_workflow_command_masking.py`
- **Specialist**: `nolte-engineering:fullstack-developer` (description: fix a bug with real code plus matching tests against the project's own stack)
- **Depends on**: none

### P2 — Numeric printf error into the step summary through a group: form 3

- **Problem statement** (hypothesis, refutable): the numeric-printf rule accepts a masked argument, and the summary-encoding requirement is not applied when the printf's stderr reaches `$GITHUB_STEP_SUMMARY` through a group, `if … fi` or `for … done` closer.
- **Acceptance criteria**: the three issue forms (group, `if`, `for`) yield a finding; the direct `2>> "$GITHUB_STEP_SUMMARY"` form stays refused; a numeric printf with a masked argument whose stderr goes to the log stays accepted as on develop; tests for each; suite green.
- **Touched files / artifacts**: same two files
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P1 (same file, sequential)

### P3 — Narrow the setup-vale `ENV_LEADING` entry: form 5

- **Problem statement**: the entry covers every future line-start env write in `actions/setup-vale/setup-vale.sh`.
- **Acceptance criteria**: the entry covers only `echo "$install_dir" >> "$GITHUB_PATH"`; a test adds a second line-start env write to a copy of the script and gets a finding; a test removes the anchored line and gets the entry reported stale; the self-audit stays green. Prefer an existing `Allowed` field; add a new one only if none can express a line anchor, and document it in the `Allowed` docstring.
- **Touched files / artifacts**: same two files
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P2 (same file, sequential)

### P4 — Differential proof and independent diff review

- **Problem statement**: four of six #513 review rounds regressed something the previous head refused; the acceptance requires a measured proof.
- **Acceptance criteria**: an agent that did not write the change (a) generates forms (the issue's forms crossed with prefixes, pipeline tails, redirect spellings, groups, heredocs; ≥ 50,000) and audits each with develop 49fa87b's module and the head's; **zero** forms refused by develop and accepted by the head; (b) every form the head accepts in the sampled families is run in bash with hostile values (`VALUE=$'Z\n::error::Q'`, `##[error]Q`) and none leaks to stdout/stderr, an env file or the summary; (c) `git diff origin/develop...HEAD` shows no changed line that uses `PY_INTERPRETER`/`JS_INTERPRETER`; (d) security-briefed read-only review of the diff, findings triaged, head SHA recorded.
- **Touched files / artifacts**: none tracked (harness in the session scratchpad)
- **Specialist**: `general-purpose` agent, read-only on the worktree, security-briefed (`nolte-engineering:code-security-reviewer` has no shell, so it cannot run the oracle — recorded lane note from #494)
- **Depends on**: P1, P2, P3

## Existing installations / upgrade / rollback

not applicable — the repository ships no deployable artefact (configuration-only; the guard runs only in this repository's `static` CI job via `build-static-tests.yaml:157`, no consumer calls it).

## Dependency ordering

P1 → P2 → P3 → P4. P1–P3 go to one specialist in one dispatch, one commit per package, because they edit the same two files.

## Risks

- **Regression of an existing refusal or of interpreter detection** — P4's differential measurement and the `PY_INTERPRETER`/`JS_INTERPRETER` diff check; a regressing hunk is reverted to develop, not patched forward.
- **New false positives in this repository's own workflows** — the self-audit test (`audit(REPO_ROOT)`) must stay green without new `ALLOWED` entries; any new harmless refusal is documented under "Refused although harmless".
- **Security-sensitive path** — the guard is a security control: the diff review in P4 is security-briefed and runs with the worktree path stated explicitly.
- **Vale annotation cap on the PR** — docstring changes are Python, not prose-linted; PR body kept plain.

## Open questions

none — form 3 and form 5 were decided by the operator on 2026-11-27.

## Class guard

The fix is itself the guard for the class (the masking guard refuses the forms mechanically, each with a test). The `## Class sweep` predicate for the PR: the P4 generator's count of forms develop accepts and bash leaks within the five families, and how many the head refuses.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| P2 hypothesis refuted: cause is `Checker.summary_text` skipping a statement whose last stage sends stdout elsewhere, not `numeric_printf_args` | specialist result | fixed directly | issue form 3 probes: develop `[]`, head `['VALUE']` | none |
| `#` inside `${...}`/backticks read as a comment (develop refuses, head accepts, bash leaks); 881 of 20,000 | diff review @ 7cdd964 | fixed directly | `echo "$VALUE" > f ${x:- #} >&2` | none |
| 344 of 200,000 newly accepted (`> f # >&2`) | diff review @ 7cdd964 | fixed directly (stream evidence read on the whole line) | verifier `run.py forms.jsonl` | none |
| form 4 only on the bare statement; `>|`, globs, concatenation, arrays, assigned runner dirs, permissive mktemp | diff review @ 7cdd964 | fixed directly | `{ echo "$VALUE" >/dev/std"err"; } > f`, `echo "$VALUE" >| /dev/stderr` | none |
| pipe in a trailing comment; here-string / `< <(...)` on a closer; quoted `2>&"1"` | diff review @ 7cdd964 | fixed directly | `echo "$VALUE" # | grep q > f`, `{ cat >&2; } <<< "$VALUE" > f` | none |
| `RUNNER_FILES` took `> ""$GITHUB_OUTPUT` off the env-file rule; unset/local runner dir; `mktemp` function; quadratic closer inputs; `( cat >&2 ) > f <<<` | diff review @ 5bf46c9 | fixed directly | verifier probes `r2a.txt`-`r2d.txt`; n=400: 10.91 s -> 0.94 s | none |
| pre-existing on develop: comment in a substitution holding `)`, one-line subshell into the summary, `1>` to the summary in a group, redirect on the continuation line of an open quote, exponential time on many open `$(` | diff review @ 5bf46c9 | documented under "Not covered"; to be filed after the green gate | verifier `r3_leaks.json` (692 leaking accepted forms, all in these classes) | to file |
| obfuscated unset/alias/hash/`declare -l` spellings bypass the new trust rules (develop accepts too) | diff review @ 93e1e76 | documented under "Not covered" | `\unset RUNNER_TEMP` + `echo "$VALUE" > "$RUNNER_TEMP/dev/stderr"` | to file |
| `Allowed.line` binds the sink line, not the value's origin (pre-existing) | diff review @ 7cdd964 | documented in the `Allowed` docstring; to be filed | `install_dir="$1"` before the anchored line: no finding on develop or head | to file |
| final gate: 0 of 410,000 newly accepted vs develop; blocking findings in code: 0 | diff review @ 93e1e76 | no findings requiring a code change | verifier `run4.py`; suite `3199 passed`; self-audit rc=0 | none |
| abe5df1 (docs only) after the reviewed head | orchestrator check | AST without docstrings identical to 93e1e76 | `ast.dump` comparison: True | none |

## Dispatch log

2026-11-27 P1-P3 dispatched to nolte-engineering:fullstack-developer - three commits; P2 hypothesis refuted and fixed at the real cause; new `Allowed.line` field
2026-11-27 P4 dispatched to general-purpose - review @ 7cdd964 failed (1 regression class, sibling gaps); round 2 fixed them
2026-11-28 P4 re-review @ 5bf46c9 - zero-newly-accepted gate holds; 5 flaws in new code fixed in round 3; 5 pre-existing classes documented
2026-11-28 branch rebased onto origin/develop a465579; P4 final @ 93e1e76 - 0 of 410,000 newly accepted, 3199 passed, self-audit rc=0; docs-only commit abe5df1 follows
