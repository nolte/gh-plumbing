---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "671"
classification: "bug"
secondary-classes: ["security"]
route: "direct"
status: approved
created: "2026-12-29"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #671 — release-cd-refresh-master: the fast-forward is refused when the release adds workflow files, and setup.md sets Workflows to No access
- **URL**: https://github.com/nolte/gh-plumbing/issues/671
- **Labels**: bug
- **Linked items**: #535, #525 (earlier remedy-text corrections for the same workflow); no pull request references #671 (`gh pr list --state all --search "671 in:body"`: empty)
- **Prior art checked**: no `project/requirements/` artefact for this issue; ADR-001 and `docs/en/portfolio-app/setup.md` on `origin/develop` @ 6edcb03
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/671-app-workflows-permission`; detect=1; created via fallback `git worktree add -b fix/671-app-workflows-permission`; ignore check `git check-ignore -q` on this path: ignored=1

## Classification

- **Primary class**: bug
- **Secondary class(es)**: security (the remedy widens a GitHub App permission)
- **Rationale**: a shipped reusable fails on a release that carries workflow files and then reports the wrong cause.
- **Asserted cause verified**:
  - confirmed, wrong message: `.github/workflows/reusable-release-cd-refresh-master.yml:658-660` on `origin/develop` picks the `pull_request` reason from the strategy output alone and never reads the response text; `rejected()` at `:405-420` passes the response through unparsed.
  - confirmed, documented state: `docs/en/portfolio-app/setup.md:71` sets `Workflows` to `No access`.
  - confirmed, no mint narrows: all six `actions/create-github-app-token` uses on `origin/develop` pass only `app-id` and `private-key` (the audit also `owner`); none sets a `permission-*` input (`git grep -A12 create-github-app-token origin/develop -- .github/workflows`).
  - unestablished: the GH013 refusal itself was not re-run here; it rests on the issue's quoted response from run 51968675142. Re-running that run after the grant settles it.
  - unestablished: whether the ruleset bypass suffices once the permission is held. The same re-run settles it.

## Operator decision (recorded 2026-12-29, this session)

Grant the App `Workflows: Read and write` and narrow the minted token per job. Chosen over keeping `No access` with a `/merges` fallback, and over documenting the gap only.

## Scope

- **In scope**: the refusal message names the `workflows` permission when the response says so; every mint site except the propagation pins its token to the permissions the App holds today, so the new grant reaches only the propagation; a test guards both; `setup.md` and ADR-001 (en and de) state the new permission and why.
- **Out of scope**:
  - Changing the App's permission and accepting it on the installation: an operator action in the GitHub settings, a precondition for the fix to take effect.
  - Narrowing each job below today's permission set (for example automerge without `actions: read`): each needs its own measurement of what the job calls.
  - Consumers bumping their pins. Until they do, their pinned reusables mint an unnarrowed token that holds `workflows` once the grant exists.
  - The `/merges` fallback from the issue comment: not chosen.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one pull request, no roadmap item.

## Work packages

### P1 — The refusal names the `workflows` permission

- **Problem statement**: a push refused with `without \`workflows\` permission` is reported as a likely `pull_request` rule, with a remedy that changes nothing.
- **Acceptance criteria**: when the quoted response contains `without \`workflows\` permission`, the error line and the step summary name the missing `workflows` permission as the cause, not the `pull_request` rule, for every `PULL_REQUEST` and `UNREAD` value; the remedy points at `setup.md` for the App and says `GITHUB_TOKEN` cannot hold the permission; every other response keeps today's text (existing tests stay green); new pytest cases in `scripts/tests/test_refresh_master_strategy.py` cover a rejected fast-forward, create and reset.
- **Touched files / artifacts**: `.github/workflows/reusable-release-cd-refresh-master.yml`, `scripts/tests/test_refresh_master_strategy.py`
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: none

### P2 — Only the propagation receives the new permission

- **Problem statement**: an unnarrowed mint gives every job each permission the App holds, so the grant would reach automerge, release-drafter, release-publish, mkdocs and the audit.
- **Acceptance criteria**: the mints in `reusable-automerge.yaml`, `reusable-release-drafter.yml`, `reusable-release-publish.yml`, `reusable-mkdocs.yaml` and `reusable-branch-protection-audit.yaml` each request exactly today's set (`permission-contents: write`, `permission-pull-requests: write`, `permission-issues: write`, `permission-actions: read`), so their tokens are what they are today and never include `workflows`; the mint in `reusable-release-cd-refresh-master.yml` stays unnarrowed, with a comment saying why (it must hold `workflows`, and an unnarrowed mint works before and after the grant); a new pytest guard fails when a `create-github-app-token` use in `.github/workflows/` sets no `permission-*` input and is not the propagation, or requests `workflows`; `actionlint` stays green.
- **Touched files / artifacts**: the six `reusable-*` files above, one new or extended test under `scripts/tests/`
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: none (dispatched together with P1: same specialist, same test tree)

### P3 — `setup.md` and ADR-001 state the same thing

- **Problem statement**: `setup.md` records `Workflows: No access`; ADR-001 says nothing about workflow files in a propagated release.
- **Acceptance criteria**: `docs/en/portfolio-app/setup.md` and `docs/de/portfolio-app/setup.md` list `Workflows: Read and write` among the granted permissions with the reason (a propagated release moves workflow files by `git push`), drop it from the `No access` table, say that every reusable but the propagation pins its token without it, and tell the operator of an existing App how to add the permission and accept it on the installation; ADR-001 (en and de) gains a dated revision note with the same statement, the measurement (run 51968675142) and what stays unestablished; `vale --minAlertLevel=error` is clean on the added English lines; `mkdocs build --strict` passes.
- **Touched files / artifacts**: `docs/en/portfolio-app/setup.md`, `docs/de/portfolio-app/setup.md`, `docs/en/decisions/adr-001-presentation-branch-reset.md`, `docs/de/decisions/adr-001-presentation-branch-reset.md`
- **Specialist**: `nolte-shared:audience-doc-author` (audience artefact: `AUDIENCES.md`)
- **Depends on**: P1, P2 (the docs quote the final wording and the pinned set)

## Existing installations / upgrade / rollback

| Package | Upgraded state | Update health gate | What a rollback restores and what it can't | Proving check |
|---|---|---|---|---|
| P1 | a consumer bumping its pin gets the new message; no behaviour change in the write | none (reusable workflow consumed by pinned commit); surfaces read: step outputs `rejected`, `rejection` | pinning the previous release restores the old message | pytest `scripts/tests/test_refresh_master_strategy.py` |
| P2 | a consumer bumping its pin gets App tokens pinned to today's set in five reusables | none (same artefact kind); surfaces read: inputs `app-id`, secret `app-private-key`, the App's granted permissions | pinning the previous release restores the unnarrowed mint; it cannot withdraw the App's grant | the new mint-site guard; first automerge and release-drafter run on `develop` after the merge still acts as the App |
| P3 | not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path | | | |

## Dependency ordering

(P1 + P2) → P3

## Risks

- **A consumer whose App lacks one of the four pinned permissions**: the mint then fails, `continue-on-error` falls back to `secrets.token`, and the job runs without the App identity. Mitigation: the portfolio runs one App with exactly this set (`setup.md`); the pull request's rollout notes name the case.
- **The grant precedes the narrowing at every consumer**: pinned releases mint unnarrowed tokens. Mitigation: stated in `setup.md` and the rollout notes; consumers bump their pins.
- **The grant alone may not be enough** (bypass unestablished). Mitigation: re-run `nolte/claude-goose` run 51968675142 after the grant; the corrected message reports whatever GitHub answers next.
- **Security-sensitive paths** (`.github/workflows/`, token minting): `code-security-reviewer` scopes the surface is replaced by a general-purpose read-only agent with shell (the reviewer has none), briefed for security, over `git diff origin/develop...HEAD` before the pull request.

## Open questions

- Requirements gate: no `project/requirements/` artefact exists. The issue carries a measurement and two acceptance criteria, and the operator chose the option. Proceeding needs the operator's override, asked at the single gate.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| B1: the installation may not hold `issues: write` / `actions: read`, so the narrowed mint would fail | diff review @ c58a66b | open until measured: the mint step of this PR's own Automerge run decides; operator stated the App is updated | read the "Mint App installation token" step outcome of the PR's Automerge run | #671 |
| N4: "only this workflow's token carries it" overstated | diff review @ c58a66b | fixed directly (040917a) | grep the four doc files | |
| N3: guard missed `uses:` with trailing slash or blanks | diff review @ c58a66b | fixed directly (040917a) | `pytest scripts/tests/test_app_token_permissions.py` | |
| N2: one fixed set over-grants the audit and mkdocs jobs | diff review @ c58a66b | out of scope as planned; named in Risk / rollout notes | | |
| R1/R2: older pins and any same-repository PR holding the key can mint a token with `workflows` | diff review @ c58a66b | named in Risk / rollout notes | | |

## Dispatch log

2026-12-29 P1+P2 dispatched to nolte-engineering:fullstack-developer — P1 applied, P2 delivered as a patch held for the operator's permission check; applied after the operator updated the App
2026-12-29 P3 dispatched to nolte-shared:audience-doc-author — four doc files plus terraform/portfolio-app/README.md
