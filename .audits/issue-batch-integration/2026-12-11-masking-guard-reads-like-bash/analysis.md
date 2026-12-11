---
group_id: 2026-12-11-masking-guard-reads-like-bash
status: approved
tier: 2
mode: A
kind: class
type: fix
lane: true
handed_by: issue-backlog-partition/2026-12-11-2-gh-plumbing
base: origin/develop @ a0ae772
---

# Group pre-analysis: 2026-12-11-masking-guard-reads-like-bash

> Transient. Committed on the integration branch, removed with `git rm` before the branch is returned.

## Question

Where does `scripts/workflow_command_masking.py` still read a shell line differently from bash so that a line that prints a value is skipped, and which of those readings can be closed without losing a finding or breaking a pinned reading?

## Logical change

The masking guard reads a shell line and a heredoc's end the way bash does: a line starting with `//` is no comment in shell, and a delimiter the guard reads short is refused or pinned as not covered.

## Members

| Issue | Class | Predicate | Evidence | Asserted cause |
|---|---|---|---|---|
| #543 | security | dependency chain; shared touch surface | its third body passes only because the delimiter check at `:8282` skips comment lines; both bodies name the script | verified by run at a0ae772: `:4131` `startswith(("#", "//"))` is language-blind; `//bin/echo "$VALUE"` → 0 findings, bash prints |
| #542 | security | dependency chain; shared touch surface | extends the delimiter checks `:8259-8282` that #543 changes the input of | verified by run at a0ae772: all 22 listed forms → 0 findings, bash prints |

Order: #543, then #542. One differential run of `develop` against the tip serves both.

## Structural finding (class cluster)

Third round in this class (#515, #523, #532, now these): each fix was found by the review of the one before. The guard has no systematic comparison with bash; every round rediscovers it by fuzzing. Preventive change inside the group: the differential harness the last two rounds wrote in a scratch directory (grammar, both module versions, bash oracle) becomes a checked-in test helper with a small fixed-seed corpus that runs in the test lane and fails when the head accepts a body bash prints from, outside the pinned "Not covered" families. **Process finding**, filed as its own issue if the helper doesn't fit this group's size: the class recurs because the oracle isn't part of the suite.

## Mode

Mode A, one strand: #542 builds on #543's reading.

## Constraints carried from #513 and #532

- Every change is measured: `develop` against the head over the repository's bodies and a fuzz corpus with bash as oracle; 0 findings lost.
- Every top-level function is compared by `ast.dump` against `origin/develop`; each differing function is listed and justified. Interpreter detection stays identical unless a change to the comment predicate's call is unavoidable there, and then that call is the only difference.
- No refactoring, no renames.

## Plan

### #543 — `//` is a comment only where the language makes it one

- `is_comment` keeps its signature and reads `#` only; the three `py`/`js` call sites (`:6138`, `:6262`, `:8345`), `is_comment_unit` and the three ungated sites (`:6189`, `:6292`, `:6302`) read `//` as a comment only for a `js` unit. Python gets `#` only: a line starting with `//` in Python is code (a continued floor division).
- Whether fewer functions change by adding a language argument instead is decided by measurement in the member run; the smaller AST diff wins.
- Tests first: the three bodies of the issue yield findings; a `//` comment line in a `node` heredoc is still a comment; a Python heredoc line starting with `//` is read as code.
- Seen, not changed here: `#` is not a comment in JavaScript either; filed if the differential shows a false accept.

### #542 — per family: refuse where the differential is clean, pin otherwise

| Family | Forms | Plan |
|---|---|---|
| split operator | `cat <\` / `<$E` | refuse: the joined text holds `<<$E`; the check reads the joined unit |
| split delimiter | `cat <<E\` / `$x` | refuse likewise |
| backslash-quoted rest | `<<E\ F`, `<<E\'`, `<<E\"`, `<<E\\`, `<<'E'\'`, `<<'E'\ F` | refuse: the #515 check already refuses a partly quoted delimiter whose parts are name characters; extend it to a backslash-quoted character of any kind |
| prefix delimiter | `<<E{x}`, `<<E@`, `<<E:`, `<<E/x`, `<<E%`, `<<E=x`, `<<E+x`, `<<E,x`, `<<E~`, `<<E!`, `<<E[x]`, `<<E*`, `<<E?`, `<<E^`, `echo a[1<<true]` | refuse only if no #523 "reads as before" test changes; the wider attempt in #532 broke eight. Otherwise stay "Not covered", with a pinning test for every listed form instead of one |

A family whose refusal loses a finding, changes a pinned reading or adds an over-refusal the repository's own workflows hit, falls back to "Not covered" with all its forms pinned. New over-refusals are listed under "Refused although harmless".

## Completeness matrix

| Member | Source | Tests | Docs | Workflows / config | Consumers, upgrade, rollback |
|---|---|---|---|---|---|
| #543 | `scripts/workflow_command_masking.py`: `is_comment`, `is_comment_unit`, the `py`/`js` and ungated call sites; docstring. Check: AST list; self-audit of the repository → no finding | `scripts/tests/test_workflow_command_masking.py`: the issue's three bodies, the `js` and `py` neighbours; each fails on a0ae772 first. Check: the test file and the full suite | not applicable: no docs page covers the guard (`grep -rn "Not covered" docs README.md` → none); the module docstring is the documentation | not applicable: `build-static-tests.yaml` runs the test file already | the guard runs on this repository only; a workflow line starting with `//` would now be read. Rollback: revert the squash commit |
| #542 | same file: `unreadable_delimiter`, `partly_quoted_delimiter`, the delimiter checks in `_audit_body`; docstring "Not covered" `:621-636`, "Refused although harmless" `:1367-1383` | same test file: one test per form refused, the pin test `:6339-6354` updated, every form left open pinned; #523 cases `:5738-5954` unchanged unless the plan gate allows otherwise | as above | as above | as above; new refusals of harmless code are listed in the docstring and the PR |

Differential harness: checked in only if approved (see structural finding); otherwise kept in the scratch directory and its numbers quoted in the PR.

## Risks

- Regressions in a module where 4 of 6 review rounds of #513 broke interpreter detection. Mitigation: the constraints above, and an independent security-briefed differential review before the branch returns.
- Over-refusal of harmless workflow code. Mitigation: the self-audit of this repository must stay at zero findings; every new class is documented.

## Out of scope

`#` in JavaScript units; the redirect and inner-shell gaps documented by #547; the quadratic `nested_stray` path.

## Open questions

1. Prefix-delimiter family: may the eight #523 "reads as before" tests change, or does that family stay "Not covered"?
2. Check the differential harness in as a test helper with a fixed-seed corpus (about 2,000 bodies, bash needed on the runner), or keep it out of the repository?

## Approval

Operator, 2026-12-11T22:00:58Z: classification security confirmed for #543 and #542; plan approved in the careful variant: refuse a family only where no existing test changes, the prefix family otherwise stays Not covered with a pin per form; the differential harness stays out of the repository and is filed as 548. Authorises the dispatch of both members as `authorised_by: 2026-12-11-masking-guard-reads-like-bash/plan-approval`; lane, ends at `committed-locally`. Requirements gate: the group plan with its measured causes stands in for a requirement artefact (operator decision at this gate).
