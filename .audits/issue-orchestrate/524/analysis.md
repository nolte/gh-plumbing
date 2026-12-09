---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "524"
classification: "bug"
secondary-classes: ["security"]
route: "direct"
status: approved
created: "2026-12-09"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #524 — fix(release-cd-refresh-master): fast-forward the target instead of a merge commit under linear history
- **URL**: https://github.com/nolte/gh-plumbing/issues/524
- **Labels**: none
- **Linked items**: none (no comments, no PRs referencing #524)
- **Prior art checked**: ADR-001 (presentation-branch reset, rejected "fast-forward only" because diverged targets exist), ADR-006, #414, #421, #492, #506; no open PR
- **Working copy**: /home/nolte/repos/github/gh-plumbing-524; detect=no-taskfile (no `worktree:add` task); created via fallback `git worktree add -b fix/524-refresh-fast-forward ../gh-plumbing-524 origin/develop`; ignore check `git check-ignore -q`: not ignored
- **Requirements gate**: no artefact under `project/requirements/`; operator override 2026-12-08 ("ok"): the issue's *Expected* section is the requirement.

## Classification

- **Primary class**: bug
- **Secondary class(es)**: security (fail-open protection read)
- **Rationale**: the reusable refresh picks a write strategy GitHub then refuses; consumer release v0.1.0 left `main` stale.
- **Asserted cause verified**: **partly refuted.** The issue says the pre-check does not read `required_linear_history`. It does (`reusable-release-cd-refresh-master.yml:142-143`). Measured cause:
  - consumer run 47919819078 logged `Strategy for 'main': merge`, `classic protection readable: yes`, `ruleset rules: (none)`;
  - the consumer calls with `GITHUB_TOKEN` only (`kamerplanter-appliance/.github/workflows/release-cd-refresh-master.yml`, no `app-id`), which cannot read `branches/main/protection`;
  - `gh api` writes the HTTP error body to **stdout** (local: `$(gh api repos/nolte/does-not-exist-xyz/branches/x/protection 2>/dev/null || echo '')` → `{"message":"Not Found",…}`), so `$classic` is non-empty, "readable: yes", `.required_linear_history.enabled // false` → `false` → `merge`;
  - admin read of the target: `required_linear_history: true`, `allow_force_pushes: false`, no rulesets; `main` (`c1d8a52`) was an ancestor of `2fa0890`, so a non-force fast-forward was possible (operator's manual push confirms).

## Scope

- **In scope**:
  - fast-forward first when the target is an ancestor of the source commit;
  - read success decided by `gh api`'s exit status, never by stdout content; unreadable classic protection = unknown = restricted (fail closed, as the step's own #421 comment already claims);
  - merge/reset only when no fast-forward is possible; refusal with a diagnosis (incl. "protection unreadable with this token, pass `app-id`") instead of a 409;
  - class sweep hit `reusable-release-publish.yml:600` (bot uid lookup: error body becomes the commit e-mail);
  - a guard test refusing `$(gh api … || echo …)` stdout capture in workflows;
  - docs EN/DE (`docs/*/workflows/release.md`, ADR-001 revision note).
- **Out of scope**: changing consumers' protection; making the App token mandatory; the caller wrapper `release-cd-refresh-master.yml` (unchanged contract).

## Route

- **Decision**: direct
- **Rationale**: one outcome (refresh succeeds or refuses correctly), one PR strand, no roadmap item.

## Work packages

### P1 — Fast-forward first, fail-closed protection read

- **Problem statement**: the refresh picks `merge` on an unreadable protection and never tries a fast-forward.
- **Acceptance criteria**:
  1. target ancestor of source → plain `git push <sha>:refs/heads/<target>` (no force, no merge), action `fast-forwarded`, regardless of linear-history/force settings; only a `pull_request` rule blocks it;
  2. `gh api` failure on the classic endpoint → logged `classic protection readable: no`, linear history and force treated as forbidden; not fast-forwardable → refusal naming the unreadable protection and the `app-id` remedy, exit 1, no API write;
  3. rules endpoint failure handled explicitly (no jq crash on an error object);
  4. readable + merge permitted + diverged → `/merges` as before; readable + force permitted + linear → reset as before;
  5. existing masking/summary tests stay green; new pytest cases in the existing harness cover 1–3.
- **Touched files**: `.github/workflows/reusable-release-cd-refresh-master.yml`, `scripts/tests/test_workflow_command_injection.py` or a new `scripts/tests/test_refresh_master_strategy.py`
- **Specialist**: nolte-engineering:fullstack-developer
- **Depends on**: none

### P2 — Class sweep remainder + guard

- **Problem statement**: `reusable-release-publish.yml:600` captures `gh api --jq .id` stdout with `|| echo ""`; on error the JSON error body becomes the uid in the commit e-mail (measured: `--jq` does not suppress the body).
- **Acceptance criteria**: uid empty on any `gh api` failure; a pytest guard scans `.github/workflows/*.y*ml` and fails on `$(gh api … || echo/true …)` stdout capture; guard passes on the fixed tree and fails on the pre-fix lines.
- **Touched files**: `.github/workflows/reusable-release-publish.yml`, `scripts/tests/test_gh_api_error_capture.py` (new)
- **Specialist**: nolte-engineering:fullstack-developer
- **Depends on**: P1

### P3 — Docs

- **Problem statement**: release.md and ADR-001 describe merge/reset/refuse without the fast-forward step or the unreadable-protection refusal.
- **Acceptance criteria**: EN and DE `workflows/release.md` list fast-forward → merge → reset → refuse; ADR-001 gets a revision note (#524) explaining FF-first does not contradict "fast-forward only rejected"; Vale clean at `--minAlertLevel=error` on added lines; `mkdocs build --strict` green.
- **Touched files**: `docs/en/workflows/release.md`, `docs/de/workflows/release.md`, `docs/{en,de}/decisions/adr-001-presentation-branch-reset.md`
- **Specialist**: nolte-shared:audience-doc-author
- **Depends on**: P1

## Existing installations / upgrade / rollback

health gate: none (reusable workflow consumed by tag/SHA). Surfaces read: inputs `from_branch`, `target_branch`, `app-id`, secrets `token`, `app-private-key` — unchanged.

| Package | Upgraded state | Update health gate | Rollback | Proving check |
|---|---|---|---|---|
| P1 | consumers on the new tag fast-forward; `GITHUB_TOKEN`-only consumers with a diverged target now get a refusal instead of an attempted merge | none (reusable workflow) | pin back to v2.4.0 restores old behaviour | pytest cases for the four strategy paths |
| P2 | bot commit e-mail without uid when lookup fails | none | pin back | guard + unit case |
| P3 | not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path | | | |

## Dependency ordering

P1 → P2 ; P1 → P3

## Risks

- Behaviour change for `GITHUB_TOKEN`-only consumers with diverged targets (merge attempt → refusal). Mitigation: diagnosis names the fix; FF-first makes divergence rare after the first FF. Recorded in Risk / rollout notes.
- Security-sensitive path (token-bearing workflow, protection reading): security-briefed read-only diff review before the PR.

## Open questions

none (fail-closed confirmed by operator 2026-12-08).

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| `reusable-release-publish.yml:600` swallows `gh api` error body into uid | class sweep | fixed directly (P2) | `gh api "/users/does-not-exist-zz9q[bot]" --jq .id 2>/dev/null \|\| echo ""` prints the error JSON | — |
| S1 merge fail-closed reds GITHUB_TOKEN consumers whose target was refreshed by merge (permanently diverged) | diff review @ b72bc51 | fixed directly (be91553, operator-approved 2026-12-09) | ancestry logic + probe matrix | — |
| S2 unprotected branch + linear-only ruleset now resets instead of refusing | diff review @ b72bc51 | accepted behaviour change, PR Risk / rollout notes | probe cell unprotected/lin → reset | — |
| S3 guard false negatives (`|| true` outside, `|| {`, prefixes, backticks) | diff review @ b72bc51 | fixed directly (f8a417c) | offending() returned [] | — |
| N1 merge-base exit 128 read as diverged | diff review @ b72bc51 | fixed directly (be91553) | reproduced rc 128 | — |
| N2 missing classic fields permissive | diff review @ b72bc51 | fixed directly (be91553) | `{"url":"x"}` → merge | — |
| N3 imprecise reason/remedy for unreadable rules | diff review @ b72bc51 | fixed directly (be91553) | probe | — |
| N4 bypass actors, no --paginate, reset backwards, classic PR reviews → GH006 (pre-existing) | diff review @ b72bc51 | filed | — | #525 |
| re-review: S1/S3/N1–N3 closed, no blocker/should-fix | diff review @ be91553 | — | probe matrix 11×7, 155 tests | — |
| N-a guard misses `local x=$(gh api …)` | diff review @ be91553 | dismissed for this PR: no occurrence in repo; noted in PR | offending() returned [] | — |
| N-b cause says unreadable for a partially read classic object | diff review @ be91553 | dismissed: real API always returns the fields | probe onlylin0 | — |
| N-c S2 not in docs | diff review @ be91553 | fixed via PR Risk / rollout notes | — | — |

## Dispatch log
2026-12-09 P1 dispatched to nolte-engineering:fullstack-developer — cd75a03: FF-first, exit-status reads, fail-closed classic/rules, single refusal step with cause; 17 new tests (12 fail on develop), suite 3603 passed; extra: `GET branches/{t}` `.protected==false` as positive "no classic protection" (unprotected 404 otherwise). Masking allowlist entry `classic` removed.
2026-12-09 P2 dispatched to nolte-engineering:fullstack-developer — a541bd0: uid by exit status + numeric check; guard scripts/tests/test_gh_api_error_capture.py (23 tests; finds exactly the 3 develop hits); suite 3626 passed.
2026-12-09 P3 dispatched to nolte-shared:audience-doc-author — release.md EN/DE + ADR-001 EN/DE #524 revision; vale 0 errors, mkdocs --strict green. Orchestrator sharpened the "Direct commits to master" warning (EN/DE), which was only true for the reset path.
2026-12-09 S3 follow-up to nolte-engineering:fullstack-developer — f8a417c (59 guard tests).
2026-12-09 S1/N1–N3 follow-up to nolte-engineering:fullstack-developer — be91553; suite 3671 passed (orchestrator re-ran: 3671 passed, masking guard PASS).
