# Group pre-analysis: 2026-12-11-audit-read-robustness

> Run-scoped artifact. Committed on the integration branch, removed with a fix-forward
> `git rm` before the bundle merges. It must never reach the default branch, and it must
> never be hidden behind a `.gitignore` entry.

## Scope of this analysis

**Research question:** Do #537 and #536 form one change to
`scripts/branch_protection_audit.py`, and what does each need in source, tests and docs
so that a misbehaving remote read ends in a reported, red result?

**The group's single logical change, in one sentence:** The branch-protection audit
guards and bounds its remote reads, so that a settings file that doesn't parse or a list
that never ends produces a reported, red result instead of a traceback or a job timeout
with no report.

**Out of scope:** a `timeout-minutes` on the audit workflows (neither issue asks for it);
any other unhandled read fault (a `contents` payload without `content`, a non-UTF-8
file); the `PY_MD` copy at `scripts/branch_protection_audit.py:58`. Anything found there
is filed as a new issue.

**Tier:** 2 — one repository, two issues, three files plus docs; no published contract
changes shape (see the last matrix column).

**Origin:** lane of `issue-backlog-partition` run `2026-12-11-gh-plumbing`
(`lane: true`). The partition's record was re-checked against the live issues and the
code at `222df12`; nothing in it was found wrong.

## Members

| Issue | Class | Admitting predicate | Evidence |
|---|---|---|---|
| #537 | bug | shared touch surface | body names `scripts/branch_protection_audit.py` `:228-235`; `read_yaml_file` is called at `:322` (`audit_repo`) and `:635` (`main`) |
| #536 | bug | shared touch surface | body names the same file, `api_list()` `:204-225` and the listing in `main()` `:621-633`; both members edit `main()` and `scripts/tests/test_branch_protection_audit.py` |

Both issues: author `nolte` (admin, trusted), no comments, no linked pull request, state
open (`gh issue view`, 2026-12-11).

**Dependency ordering:** independent. Worked #537 then #536, so the smaller change
rebases onto the larger one inside `main()`.

**Shared touch surface:** `scripts/branch_protection_audit.py` (`main()` `:619-635`),
`scripts/tests/test_branch_protection_audit.py`,
`docs/{en,de}/workflows/branch-protection-audit.md`.

### Asserted causes, re-checked

| Member | Cause | Result |
|---|---|---|
| #537 | `read_yaml_file` parses remote YAML with no error handling; no `YAMLError` handler exists | confirmed by reading: `:235` is a bare `yaml.safe_load(...)`; `audit_repo` `:321-329` catches only `Forbidden`; `:635` has no handler. Not yet run against a broken file — the delegated run reproduces it with a failing test before the first tracked change. |
| #536 | two `while True` loops without a page cap | confirmed by reading: `api_list` `:206-225`, `main` `:622-633`. Correction to the body: the `main` loop ends only on an empty page. The failing test is written first, as above. |

## Mode decision

**Mode:** A — single strand.

**Reason:** no member is likely to need removal. Both have fixed acceptance criteria, no
external dependency and no outstanding review; #537 carries the `security` label but its
class is `bug`. Both edit the same function, so sub-branches would only add conflicts.

**Working copy:** `/home/nolte/repos/.worktrees/gh-plumbing/audit-read-robustness`, branch `fix/2026-12-11-audit-read-robustness` off `origin/develop` @ `222df12`; detect=no-taskfile-target (`task -l` lists no `worktree:add`); created via the `git worktree add -b` fallback.

## Structural finding

**Cluster shape:** symptom cluster — confirms the partition's provisional kind.

**Root cause or defect class:** the script treats two properties of a remote answer as
given: that a fetched file is well-formed YAML, and that a paginated list ends. Every
other fault of a read already has a named, fixed-message path (`api()` `:163-183`: 404,
403, 429, 401; `api_list` `:213-220`: not a list). These two were left out, and both end
the same way: the run stops and writes no report.

**Process finding:** none. Both defects predate #529 and were raised by its review,
which is the gate working.

**Preventive change:** none beyond the tests this group adds; a rule would restate what
the review already caught.

**Recurrence fed to the portfolio loop:** none.

## Plan approval

**Authorised by:** `2026-12-11-audit-read-robustness/plan-approval`, covering the
members, mode, and order above. Revoked for undispatched members by any structural
regression until re-approved. As a lane, the run stops at `committed-locally`; the pull
request, its merge and the closing of #537 and #536 belong to the serial train.

**Group requirement artifact (class cluster only):** not applicable — symptom cluster;
each issue carries its own acceptance criteria.

## Completeness matrix

Columns derived from the repository: it has `scripts/` with tests, `docs/` (MkDocs,
en + de), `.github/workflows/`, and no `spec/` tree and no generated index. It ships
reusable workflows consumed by ref, so the last column stays.

| Member | Source | Tests | Docs | Config / workflows | Existing installations / upgrade / rollback |
|---|---|---|---|---|---|
| #537 | `scripts/branch_protection_audit.py`: `read_yaml_file` raises a dedicated exception on `yaml.YAMLError` that carries no file text; `audit_repo` turns it into a new status `unparsable` with a fixed note and returns; `unparsable` joins `FAILING`, the sort order and the headline of `render()`; a commons file that doesn't parse ends the run with a fixed `::error::` (see open question); check: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests/test_branch_protection_audit.py -q` | `scripts/tests/test_branch_protection_audit.py`: a malformed `settings.yml` yields `unparsable`, the other repositories are still audited, `verdict()` returns 1, and a marker string placed in the file appears in neither report form nor a message; a malformed commons file ends the run with the fixed message; check: same command, plus the coverage gate of `build-static-tests.yaml:120-124` | `docs/en/workflows/branch-protection-audit.md:61-73` and the German page: new status row and the sentence listing what fails the run; check: `mkdocs build --strict` and `vale --minAlertLevel=error` on the added English lines | not applicable — `reusable-branch-protection-audit.yaml:103` calls the script with unchanged arguments | a consumer's run that met a broken file was red with a traceback and is red with a report now; a new status value `unparsable` appears in the report text; health gate: none (reusable workflow consumed by ref); touches no input, secret, output name or artifact path; rollback restores the traceback; check: `git diff origin/develop -- .github/workflows/reusable-branch-protection-audit.yaml` is empty |
| #536 | same file: a constant `MAX_PAGES` (100 pages, 10,000 items); `api_list` and the repository listing in `main()` end the run with a fixed `::error::` on reaching it, never returning the partial list; check: same pytest command | same test file: one test per loop feeds full pages without end and expects `SystemExit` with the fixed message after `MAX_PAGES` reads; the existing `paged` tests `:618-671` stay green; check: same command | same two pages: the cap joins the sentence at `:73` listing what fails the run; check: as for #537 | not applicable — no workflow file changes; a `timeout-minutes` is out of scope | not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path; a list longer than 10,000 items would now fail, and the largest real one is the owner's repository list, far below it |

## Risks

- A new failing status turns a scheduled audit red for a repository whose
  `settings.yml` is broken. That is the issue's second acceptance criterion; before, the
  same run was red with a traceback.
- `MAX_PAGES` set too low would fail a legitimate long list. 100 pages is two orders of
  magnitude above the portfolio's repository count.
- The exception text of PyYAML quotes file lines. The new exception must not chain or
  carry it into any printed message; the marker test covers that.

## Open questions for the operator

- **Malformed commons file — decided at the plan gate (2026-12-11):** the run ends with a fixed `::error::`. Considered: the plan ends the run with a fixed `::error::`, as a rate
  limit or a 401 does, because without the commons no extending repository's declared
  state can be resolved. The alternative is to go on and mark every repository that
  `_extends` the commons as `unparsable`, which produces a report of nearly identical
  rows.

## Member results

Filled during implementation.

| Member | Specialist | Check | Actual output |
|---|---|---|---|
| #537 | nolte-engineering:fullstack-developer (commit `08df964`) | asserted cause: new tests against the unchanged script | `7 failed, 54 passed`; `yaml.scanner.ScannerError: mapping values are not allowed here` with the marker line of the file quoted — cause confirmed by run |
| #537 | same | `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests/test_branch_protection_audit.py -q` | `61 passed in 0.26s` (re-run by the orchestrator at `08df964`) |
| #537 | same | `git diff origin/develop -- .github/workflows/reusable-branch-protection-audit.yaml` | empty |
| #537 | same | `vale --minAlertLevel=error docs/en/workflows/branch-protection-audit.md` | `0 errors, 0 warnings and 0 suggestions in 1 file.` (specialist's run) |

## Deviations

| Member | Kind | What changed |
|---|---|---|
| #537 | local adaptation | the extra clause in the headline and the `::error::` appears only when a repository is `unparsable`; existing texts and their tests stay unchanged |
| #537 | local adaptation | the "coverage gate" named in the matrix has no threshold (`fail-under` unset in the `audit-tests` job); coverage measured anyway: 94% against 93% on develop |

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
