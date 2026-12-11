---
group_id: 2026-12-11-audit-honest-verdict
status: approved
tier: 2
mode: A
kind: class
type: fix
lane: true
handed_by: issue-backlog-partition/2026-12-11-2-gh-plumbing
base: origin/develop @ a0ae772
---

# Group pre-analysis: 2026-12-11-audit-honest-verdict

> Transient. Committed on the integration branch, removed with `git rm` before the branch is returned.

## Question

Which reads of `scripts/branch_protection_audit.py` can still end the audit without a report or with a green verdict that read nothing, and what does each end with instead?

## Logical change

The branch-protection audit ends every remaining read fault and every unread portfolio with a finding or a fixed error and a red verdict, instead of a traceback, a hang or a green run that read nothing.

## Members

| Issue | Class | Predicate | Evidence | Asserted cause |
|---|---|---|---|---|
| #538 | bug | shared touch surface | both bodies name `scripts/branch_protection_audit.py`; both edit the listing loop `main` `:666-686` | verified by run at a0ae772 (partition record); one sub-claim refuted in part: a top-level non-mapping commons is tolerated, only a non-mapping nested entry raises (`:285`) |
| #539 | bug | shared touch surface | same | verified by run at a0ae772 |

Order: #538, then #539. No hard dependency; one strand because both edit `main`.

## Structural finding (class cluster)

#537/#536 closed two read faults by enumerating them; their review found six more (#538, #539). The class is "a read whose failure has no handled path". The preventive change inside this group: one test that drives every documented fault through `main` and asserts a fixed message or a status, never a traceback (a table-driven guard), so a new read site without a handled path fails a test. No process finding beyond that.

## Mode

Mode A, one strand: neither member is removable without the other's edits to `main`, and both are certain to be accepted.

## Plan

### #538 — every read fault of a settings file is a status or a fixed error

- `read_yaml_file`: a payload without `content`, invalid base64 and bytes that aren't UTF-8 raise `Unparsable` (the decode moves inside the guarded region; the exception still carries no file text).
- `audit_repo`: a `settings.yml` that parses to something other than a mapping is `unparsable`. The note says the file "does not parse as a YAML mapping" where that is the cause; fixed text, no file content.
- Commons: a 403 on the commons read and a non-mapping nested entry end the run with a fixed `::error::`, like the commons parse failure of #537 (operator decision of 2026-12-11: the commons stops the run).
- Listing: a body that isn't a list ends the run with a fixed `::error::`.

### #539 — a hang, a missing owner and an unread portfolio end red

- `api()`: `urlopen(req, timeout=REQUEST_TIMEOUT)` with a module constant of 30 seconds; a timeout or a connection error ends the run with a fixed `::error::` ("a request did not answer"). No retry.
- Listing: a 404 on `users/{owner}/repos` ends the run with a fixed `::error::`; `PER_PAGE` replaces the literal; the loop ends on a short page as `api_list` does.
- Floor in `verdict()`: fires when no repository's declaration was read, counting `unparsable` as not read. A repository that has no `settings.yml` (`no-settings`) counts as read: its absence was established. So `[unparsable, refused]` is red with and without `--exit-zero`; `[no-settings, refused]` stays as it is, and the PR records why.
- No `timeout-minutes` in the workflows: the request timeout bounds the run (at most `MAX_PAGES` × repositories × 30 s is still long, so the reusable job gets `timeout-minutes: 30` as a second bound — **decision at the plan gate**, because it changes a reusable workflow consumers call).

## Completeness matrix

| Member | Source | Tests | Docs | Workflows / config | Consumers, upgrade, rollback |
|---|---|---|---|---|---|
| #538 | `scripts/branch_protection_audit.py`: `read_yaml_file`, `audit_repo`, `declared_contexts`/`entry_findings` callers, `main`. Check: the audit test file passes | `scripts/tests/test_branch_protection_audit.py`: one test per fault (4 payload faults, 3 non-mapping settings, nested non-mapping commons, 403 commons, dict listing) plus the table-driven guard; each fails on a0ae772 first. Check: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests/test_branch_protection_audit.py -q` | `docs/{en,de}/workflows/branch-protection-audit.md`: the `unparsable` row and the "what fails the run" sentence. Check: `vale --minAlertLevel=error` on the English page; `test_docs_freshness.py` | not applicable: no workflow reads these statuses by name (`git grep -n unparsable .github` → check in the run) | consumers call the reusable workflow at `@develop`; a run that used to crash now reports. Rollback: revert the squash commit |
| #539 | same file: `api`, `verdict`, `main` listing, `--exit-zero` help | same test file: timeout (stubbed `urlopen` raising `TimeoutError`/`URLError`), 404 listing, floor cases with and without `--exit-zero`, short-page end. Each fails first | same pages: when the run fails | `reusable-branch-protection-audit.yaml`: `timeout-minutes` only if approved; then `actionlint` in CI and `test_required_check_triggers.py` | a consumer whose audit hung now fails after 30 s per request; `--exit-zero` runs that read nothing turn red (intended, named in the PR) |

Coverage gate: `build-static-tests.yaml` `audit-tests` job (installs `requirements-audit.txt` since #544).

## Risks

- A too-wide `except` could hide a programming error as `unparsable`; the handlers name exception types, and the guard test asserts messages.
- The floor change turns runs red that were green; that is the point, and it is named under consumer impact.
- Fixed messages must carry no repository-supplied value (workflow-command injection); tests place a marker in every fault payload and assert it appears nowhere.

## Out of scope

Retries and backoff; auditing rulesets; anything in `reusable-branch-protection-audit.yaml` beyond the optional `timeout-minutes`.

## Open questions

1. `timeout-minutes: 30` on the reusable audit job: yes or no.

## Approval

Operator, 2026-12-11T22:00:58Z: plan approved as proposed, with timeout-minutes: 30 on the reusable audit job. Authorises the dispatch of both members as `authorised_by: 2026-12-11-audit-honest-verdict/plan-approval`; lane, ends at `committed-locally`. Requirements gate: the group plan with its measured causes stands in for a requirement artefact (operator decision at this gate).
