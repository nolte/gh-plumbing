---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "537"
classification: "bug"
secondary-classes: []
route: "direct"
status: approved
created: "2026-12-11"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #537 — fix(branch-protection-audit): a settings.yml that does not parse aborts the audit with a raw traceback
- **URL**: https://github.com/nolte/gh-plumbing/issues/537
- **Labels**: bug, cicd, security
- **Linked items**: #490, #529 (origin); group member with #536
- **Prior art checked**: `closedByPullRequestsReferences` empty; `gh pr list --state open` → `[]`; no `project/requirements/` or `project/features/` entry for the audit script
- **Working copy**: `~/repos/.worktrees/gh-plumbing/audit-read-robustness` (the group's integration branch `fix/2026-12-11-audit-read-robustness`, Mode A); created by the group run via fallback `git worktree add -b`; ignore check `git check-ignore -q` on this path: ignored=1
- **Group delegation**: `authorised_by: 2026-12-11-audit-read-robustness/plan-approval`; resolved against `.audits/issue-batch-integration/2026-12-11-audit-read-robustness/analysis.md` (commit `e0594e8`), which carries the approval and lists #537. No pull request, no push, no issue comment from this run.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: none (the `security` label reflects the unencoded traceback text; the defect is an unhandled error path)
- **Rationale**: an unhandled parse error ends the whole audit; confirmed by the group's plan approval (class is not `security`, so no separate confirmation).
- **Asserted cause verified**: confirmed by reading at `222df12`: `scripts/branch_protection_audit.py:235` is a bare `yaml.safe_load(...)`; `audit_repo` `:321-329` catches only `Forbidden`; `main` `:635` reads the commons with no handler. Reproduction by a failing test is P1's first step, before any change to the script; its output is recorded in the dispatch log.
- **Requirements gate**: no artefact under `project/requirements/` covers the audit script. Operator decision at the group's plan gate (2026-12-11) stands in for elicitation: the issue's three acceptance criteria were approved as the matrix row, and the one open requirement was decided there (a commons file that doesn't parse ends the run with a fixed `::error::`).

## Scope

- **In scope**: a `settings.yml` that doesn't parse becomes the failing status `unparsable` for that repository and the audit goes on; a commons file that doesn't parse ends the run with a fixed message; no file text reaches log, summary or messages; tests; docs en + de.
- **Out of scope**: the page cap (#536, next member on this branch); `timeout-minutes`; other read faults (a payload without `content`, a non-UTF-8 file, a YAML document that isn't a mapping) — filed as new issues when found.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one strand inside the group's bundle, no roadmap item.

## Work packages

### P1 — Report an unparsable settings file, stop on an unparsable commons file

- **Problem statement**: `read_yaml_file` lets `yaml.YAMLError` escape; the run ends with a traceback that quotes file lines.
- **Acceptance criteria**: (1) with one repository whose `settings.yml` is malformed and one healthy repository, both appear in the report, the first with status `unparsable`, and `verdict()` returns 1; (2) a marker string placed in the malformed file appears in neither `render(markdown=True)`, `render(markdown=False)`, nor any message or exception text; (3) a malformed commons file ends `main()` with `SystemExit` carrying a fixed `::error::` text without the marker; (4) `--exit-zero` doesn't silence the commons stop, and follows the existing rule for `FAILING` statuses otherwise; (5) the existing tests stay green; (6) docs en + de name the new status and that it fails the run.
- **Touched files / artifacts**: `scripts/branch_protection_audit.py`, `scripts/tests/test_branch_protection_audit.py`, `docs/en/workflows/branch-protection-audit.md`, `docs/de/workflows/branch-protection-audit.md`
- **Specialist**: `nolte-engineering:fullstack-developer` (bug fix with matching tests; resolved from the session's agent catalog on 2026-12-11). The two docs sentences ride along: no docs specialist matches a status-table row without an audience artefact.
- **Depends on**: none

## Existing installations / upgrade / rollback

P1: a consumer's audit run that met a broken file was red with a traceback and is red with a report now; the report text gains the status value `unparsable`; health gate: none (reusable workflow consumed by ref); touches no input, secret, output name or artifact path; rollback restores the traceback; check: `git diff origin/develop -- .github/workflows/reusable-branch-protection-audit.yaml` is empty.

## Dependency ordering

P1.

## Risks

- PyYAML's error text quotes the file. Mitigation: the new exception is raised `from None` with no arguments taken from the error; acceptance criterion 2 tests it.
- The diff touches text that reaches a workflow log. Mitigation: the group's diff review is briefed for security.

## Open questions

none

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| `scripts/branch_protection_audit.py:248` a payload without `content`, invalid base64 or non-UTF-8 content still ends the run with a traceback (`KeyError`, `binascii.Error`, `UnicodeDecodeError`) | specialist result (P1) | to file — out of scope per the plan | not reproduced yet; read only | pending |
| `:280`, `:325`, `:358`, `:469` YAML that parses but isn't a mapping raises `AttributeError` at `settings.get(...)` | specialist result (P1) | to file — out of scope per the plan | not reproduced yet; read only | pending |
| `:667` a 403 on the commons file leaves `main()` as an uncaught `Forbidden` | specialist result (P1) | to file — out of scope per the plan | not reproduced yet; read only | pending |

## Dispatch log
2026-12-11 P1 dispatched to nolte-engineering:fullstack-developer — done, commit 08df964 (4 files, +203/-10). Cause reproduced before the change: 7 new tests failed on the unchanged script with `yaml.scanner.ScannerError: mapping values are not allowed here ... - name: develop MARKER-537-q7v: [unclosed` (the file line quoted in the traceback). After: `61 passed in 0.26s` (orchestrator re-run of `pytest scripts/tests/test_branch_protection_audit.py -q`); full suite as reported by the specialist `4023 passed in 159.38s`; coverage of the module 94% (develop 93%, no threshold configured); `git diff origin/develop -- .github/workflows/reusable-branch-protection-audit.yaml` empty; `vale --minAlertLevel=error docs/en/workflows/branch-protection-audit.md` → `0 errors`.
Local adaptations: the "or have a .github/settings.yml that does not parse" clause in the headline and the `::error::` appears only when a repository is `unparsable`, so existing messages stay byte-identical; `Unparsable` is raised outside the `except` block so `__context__` holds no PyYAML error either.
