# Pre-analysis: #578 — a non-list branches value and an unchecked shape in the trigger guard still read as nothing declared

> Transient artifact. Removed fix-forward (`git rm`) before the branch is handed back.

- **Issue:** https://github.com/nolte/gh-plumbing/issues/578 (author `nolte`, trusted; no comments)
- **Run:** `2026-12-18-578`, lane of backlog partition `2026-12-18-gh-plumbing` (`lane: true` → stops at `committed-locally`)
- **Worktree:** `/home/nolte/repos/.worktrees/gh-plumbing/578-declaration-shapes`, branch `fix/578-declaration-shape-checks` off `origin/develop` `d9945e2` (`git worktree add -b`; no `task worktree:add` target in `task -l`)
- **Verification mode:** `local` (`verification_policy.py mode` → `local`)
- **Requirements gate:** no artefact under `project/requirements/`; the issue's three acceptance criteria are concrete and testable. Operator override granted at the single gate (2026-12-18): the acceptance criteria suffice.

## Classification

`bug` — two validators read a malformed declaration as declaring nothing and end `ok` / pass. Not `security`: the fault is fail-open on the repository's own settings file, which only an admin writes.

## Verified cause (re-measured on `d9945e2`, partition record re-checked)

| Claim | Check | Result |
|---|---|---|
| `is_settings_mapping` accepts a non-list `branches` | `scripts/branch_protection_audit.py:598` `entries = doc.get("branches") or []`; probe | `{"branches": {}}`, `0`, `""` → `True` (established, partition agent probe on `d9945e2`) |
| `required_check_triggers.py` reads without a shape check | `scripts/required_check_triggers.py:165` `for entry in doc.get("branches") or []`, `:170` calls `branch_protection_audit.declared_contexts(...)`; `grep is_settings_mapping scripts/required_check_triggers.py` → nothing | `contexts: 0` → `declared_contexts` returns `[]`, guard passes (established) |
| `is_listing_entry` accepts empty `full_name` | `scripts/branch_protection_audit.py:333-336` checks `isinstance(..., str)` only | established by reading |
| `is_status_checks_mapping` already refuses `contexts: 0` | `scripts/branch_protection_audit.py:472-491` | so WP2 can reuse `is_settings_mapping` rather than adding a new check (established by reading) |

## Scope

In: the three acceptance criteria, plus the `is_listing_entry` empty-name item the issue lists as related.
Out: any change to the Settings App, to `commons-settings.yml`, or to other readers of `settings.yml`.

## Work packages

| Id | Problem | Acceptance | Files | Specialist | Depends |
|---|---|---|---|---|---|
| WP1 | `is_settings_mapping` treats a falsy non-list `branches` (`{}`, `0`, `""`, `false`) as no branches; `is_listing_entry` takes `full_name: ""` | non-list, non-null `branches` → `unparsable` with a `READ_FAULTS` row (`scripts/tests/test_branch_protection_audit.py:1501`); null/absent stay "nothing declared"; empty `full_name` is not a listing entry, pinned by a test; docstrings name #578 | `scripts/branch_protection_audit.py`, `scripts/tests/test_branch_protection_audit.py` | `nolte-engineering:fullstack-developer` | — |
| WP2 | `required_check_triggers.py` calls `declared_contexts` on an unchecked document | a settings or commons document failing `is_settings_mapping` for a declared branch (and a non-list `branches`) is refused with an `::error::` and exit ≠ 0, pinned by tests; no traceback | `scripts/required_check_triggers.py`, `scripts/tests/test_required_check_triggers.py` | `nolte-engineering:fullstack-developer` | WP1 |
| WP3 | AC3: live output unchanged | `scripts/branch_protection_audit.py` against the live portfolio, develop vs head, identical table; `required_check_triggers.py` on this repository passes on both | none (measurement) | generalist (measurement only) | WP1, WP2 |

## Class guard (defect-class-guards)

Class: *a declaration reader takes a value of the wrong shape as "nothing declared"*. Existing guard: the `READ_FAULTS` matrix and `test_*_has_its_rows_in_read_faults` (`scripts/tests/test_branch_protection_audit.py:1980`). The run adds the `branches` rows to it and puts `required_check_triggers.py` behind the same `is_settings_mapping` predicate, so one predicate guards both readers. Sweep predicate: `grep -nE 'get\("[a-z_]+"\) or (\[\]|\{\})' scripts/branch_protection_audit.py scripts/required_check_triggers.py`, every hit triaged.

## Risks

- A live repository whose settings hold a falsy non-list `branches` would turn from `ok` to `unparsable`. WP3 measures that none does.
- `required_check_triggers.py` runs in this repository's static CI; a stricter read must not refuse `.github/settings.yml` or the commons as they are.

## Findings

| Source | Head SHA | Finding | Triage |
|---|---|---|---|
| fullstack-developer (sweep) | cb2c5c2 | non-mapping `protection` (`0`, `""`, `false`, `[]`) passes `is_settings_mapping` | reproduced, same class → fixed in lane (3a53024) |
| review lane 1 (general-purpose, read-only) | 3a53024 | non-string branch `name` (`1.0`, `5`, `true`) makes required contexts vanish in the trigger guard, rc=0 | reproduced (`--root` probe: "No findings", rc=0) → fixed in lane (af1151a) |
| review lane 1 | 3a53024 | invalid YAML in settings/commons ends the trigger guard on a traceback | reproduced → fixed in lane (af1151a) |
| review lane 1 | 3a53024 | `contexts: [""]` now a shape refusal instead of a no-producer finding | accepted: still fails, consistent with #563 |
| review lane 2 (re-review) | af1151a | commons without `_extends` refused on a parse error but not on a shape error | accepted: fails loud, not fail-open |
| review lane 2 | af1151a | an unreadable file (`chmod 000`) reports "does not parse as YAML" | accepted: fails loud; wording only |
| re-review | af1151a | no blocking finding; 821 passed | — |

**WP3 (AC3):** `branch_protection_audit.py` against the live portfolio, develop `d9945e2` vs `cb2c5c2`, `3a53024` and `af1151a`: `diff` empty each time, exit 0 (95 lines). `required_check_triggers.py` on this repository: `No findings`, exit 0.

**Class sweep:** `grep -nE 'get\("[a-z_]+"\) or (\[\]|\{\})' scripts/branch_protection_audit.py scripts/required_check_triggers.py` → 14 hits: `branches`/`protection` reads now behind `is_settings_mapping`; `contexts`/`checks` behind `is_status_checks_mapping`; live-API reads behind `is_protection_mapping`; `jobs`/`steps` read workflows, not declarations.

**Out of scope, seen on the way:** `scripts/tests/test_renovate_annotations.py::test_every_annotated_pin_is_read` fails on develop `d9945e2` (expects python `3.14` for `reusable-docs-freshness.yaml`, file has `3.15` since #610); the file isn't in `build-static-tests.yaml`'s test list, so CI stays green. Candidate for its own issue.
