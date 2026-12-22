---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "625"
classification: "refactor"
secondary-classes: ["infra"]
route: "direct"
status: approved
created: "2026-12-22"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #625 — Migrate the release-drafter workflows off v6 (v7/v8 drop disable-releaser and change _extends resolution)
- **URL**: https://github.com/nolte/gh-plumbing/issues/625
- **Labels**: enhancement, dependencies, cicd
- **Linked items**: #622 (v8 bump, merged 2026-12-21T21:13Z), #624 (pin back + Renovate hold, merged 2026-12-21T22:18Z)
- **Prior art checked**: no open PR references #625; no `project/requirements/` artefact; `renovate.json` hold rule from #624 names this migration as its removal point.
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/625-release-drafter-v8` (branch `chore/625-release-drafter-v8` off `origin/develop` @ 90d042e); detect=200; created via fallback `git worktree add -b`; ignore check `git check-ignore -q` on this path: ignored=1

## Classification

- **Primary class**: refactor
- **Secondary class(es)**: infra (CI dependency migration; no red run, so not a `workflow-health-triage` hand-over)
- **Rationale**: a major-version migration of one action that must keep both workflows' behaviour (draft on push, label-only on pull request).
- **Asserted cause verified**: measured against upstream `release-drafter/release-drafter` at v8.0.0 = commit `219950ee989b0cc9e6515de35a006bb6686309b7` (shallow clone, read only).
  1. **`disable-releaser` gone, autolabelling moved to a sub-action — confirmed.** `action.yml` at 219950e has no `disable-releaser`/`disable-autolabeler`; `autolabeler/action.yml` exists (`runs.main: ../dist/actions/autolabeler/run.js`, inputs `token`, `config-name`, `dry-run`).
  2. **`_extends` resolution — confirmed for this repository, refuted for consumers.** `packages/gh-actions/src/common/config/normalize-filepath.ts` at 219950e: a relative target in the *same repository and ref* as the extending file resolves against that file's directory; a relative target in *another* repository keeps a leading `.github/` unchanged. Run through the upstream functions (`parseConfigTarget` + `normalizeFilepath`, node 22, no token):

     | Extending repo | `_extends` | Resolved |
     |---|---|---|
     | consumer | `gh-plumbing:.github/commons-release-drafter.yml` | `nolte/gh-plumbing@(default):.github/commons-release-drafter.yml` |
     | gh-plumbing | `gh-plumbing:.github/commons-release-drafter.yml` | `nolte/gh-plumbing@develop:.github/.github/commons-release-drafter.yml` (the observed 404) |
     | gh-plumbing | `gh-plumbing:/.github/commons-release-drafter.yml` | `nolte/gh-plumbing@develop:.github/commons-release-drafter.yml` |
     | consumer | `gh-plumbing:/.github/commons-release-drafter.yml` | `nolte/gh-plumbing@(default):.github/commons-release-drafter.yml` |

     So the pointer every consumer carries resolves on v8 without a change; only gh-plumbing's own `.github/release-drafter.yml` (a same-repo self-reference) breaks. All three failing runs the issue cites are gh-plumbing runs. The statement "failed for every consumer" (#624, issue Context) is **unestablished**: no Release Drafter run exists in claude-shared, vale-style, taskfiles, kamerplanter, pre-commit-hooks or blog between 21:00Z and 22:30Z on 2026-12-21 (`gh run list --created`). It stays unestablished until a consumer run on v8 is observed (P4).
  3. **Token precedence — settled: the `token` input wins.** `packages/gh-actions/src/drafter/runner.ts:33,39` and `autolabeler/runner.ts:21,34` pass `input.token` to the config loader and the API adapter; `action.yml` defaults that input to `${{ github.token }}`; `common/shared-input.schema.ts` copies it into `GITHUB_TOKEN` only when the variable is unset. With today's `env: GITHUB_TOKEN` and no `with: token`, v8 would write the draft with the job's `github.token` and silently drop the App token.
  - Also read: the v8 config schema is a non-strict zod `object` and still accepts `categories[].labels`, `version-resolver`, `autolabeler[].label/title/branch`, `exclude-labels`, `change-template`, `change-title-escapes`, `$AUTHOR`; the unknown `branches:` key is ignored. **Unestablished**: that the rendered draft body is identical to v6's — settled by the dry-run in P4.
  - **Unestablished**: that v6.4.0 resolves the absolute form `gh-plumbing:/.github/…`. The contents API returns the file for a leading-slash path (`gh api repos/nolte/gh-plumbing/contents//.github/commons-release-drafter.yml`), but v6's own target regex was not read. It matters only for a rollback of the pin without the pointer; a revert of the squash commit restores both.

## Scope

- **In scope**: both reusable workflows on v8.0.0 (SHA-pinned); autolabel through the `autolabeler` sub-action; token through `with: token`; gh-plumbing's own `_extends` pointer; comments naming v6; docs note on the pointer; removal of the Renovate hold.
- **Out of scope**:
  - Consumer `.github/release-drafter.yml` files and the project-structure scaffolding in `nolte/claude-shared`: the documented pointer resolves unchanged (see above), so no consumer edit and no coordinated roll-out.
  - Replacing the hand-written "remove stale type labels" step with v8's `sync-labels: true`: it would also manage `release`/`experimental` and hand-applied labels, a behaviour change for every consumer. Follow-up candidate.
  - Switching `change-template` to `$AUTHORS` (the commons comment announces it "together with the v7 bump"): changes the release-note format and would list `Co-Authored-By` trailers. The comment is reworded; the template stays.
  - `actions/create-github-app-token` `app-id` → `client-id` (named out of scope by the issue).

## Route

- **Decision**: direct
- **Rationale**: one coherent outcome, one PR strand, no roadmap item.

## Work packages

### P1 — Move both reusable workflows to v8

- **Problem statement**: hypothesis — on v8 the drafter needs `with: token` to keep the App token, and the label-only run needs `release-drafter/release-drafter/autolabeler`.
- **Acceptance criteria**:
  - `reusable-release-drafter.yml`: `release-drafter/release-drafter@219950ee989b0cc9e6515de35a006bb6686309b7 # v8.0.0`, `with: token: ${{ steps.app-token.outputs.token || secrets.token }}`, no `env: GITHUB_TOKEN` on that step.
  - `reusable-release-drafter-autolabel.yml`: `release-drafter/release-drafter/autolabeler@219950e… # v8.0.0`, `with: token: ${{ secrets.token }}`, no `disable-releaser`; the removal step, permissions, concurrency and `workflow_call` interface unchanged (no new scope, input or secret — #422).
  - The drafter action never appears in the autolabel workflow, so a pull request cannot rewrite the draft.
  - `.github/release-drafter.yml`: `_extends: gh-plumbing:/.github/commons-release-drafter.yml` with a comment saying why this repository's pointer differs from the documented one.
  - Comments naming v6 / v6.4.0 / `index.js` in both workflows and in `commons-release-drafter.yml` (lines 3, 121–123) state what holds on v8.
  - `actionlint` and `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests -q` show no new failure against `origin/develop`.
- **Touched files / artifacts**: `.github/workflows/reusable-release-drafter.yml`, `.github/workflows/reusable-release-drafter-autolabel.yml`, `.github/release-drafter.yml`, `.github/commons-release-drafter.yml` (comments only)
- **Specialist**: `nolte-shared:cicd-pipeline-design`
- **Depends on**: none

### P2 — Remove the Renovate hold

- **Problem statement**: the `release-drafter/release-drafter` `allowedVersions: "<7.0.0"` rule would make Renovate propose a downgrade-free stall after P1.
- **Acceptance criteria**: the rule is gone from `renovate.json`; the file parses; `renovate-config-validator` passes (or is reported as not run); no other rule changes.
- **Touched files / artifacts**: `renovate.json`
- **Specialist**: `nolte-shared:renovate-config-author`
- **Depends on**: P1 (same PR; the hold must not go before the pin)

### P3 — Docs: pointer note

- **Problem statement**: `docs/{en,de}/workflows/release.md` show the pointer without saying that it is the cross-repository form.
- **Acceptance criteria**: both pages keep `_extends: gh-plumbing:.github/commons-release-drafter.yml` as the consumer form and say in one or two sentences that release-drafter v8 resolves a same-repository relative target against the extending file's directory, so a repository extending a file of its own uses a leading `/`. `vale --minAlertLevel=error` clean on the added English lines; `mkdocs build --strict` passes; README markers untouched.
- **Touched files / artifacts**: `docs/en/workflows/release.md`, `docs/de/workflows/release.md`
- **Specialist**: `nolte-shared:audience-doc-author` (against `AUDIENCES.md`)
- **Depends on**: P1

### P4 — Prove it on the draft PR before merge

- **Problem statement**: `Release Drafter Autolabel` runs under `pull_request_target` from `develop`, and the drafter runs on `push`; neither proves the PR's own change.
- **Acceptance criteria**: a temporary `pull_request` workflow on the branch calls both reusables from the PR head (`cache-mode: none`, same scopes as the real callers). Its runs show: (a) config chain loaded through the new pointer, (b) the autolabeler applied/confirmed the type label, (c) the drafter ran in v8's forced dry-run for a pull-request merge ref and logged the proposed release, with the real draft body unchanged (`gh release view` before/after). The workflow is removed by a fix-forward commit before the PR is marked ready. After the merge: the `develop` push run is green and the draft is updated by the App identity; the next pull request's autolabel run is green; one consumer's next Release Drafter run is green (settles the unestablished consumer claim).
- **Touched files / artifacts**: `.github/workflows/tmp-release-drafter-v8-proof.yml` (added, then removed)
- **Specialist**: no matching specialised agent — generalist remediation (orchestrator; a throwaway proof harness, not a pipeline design)
- **Depends on**: P1, P2, P3

## Existing installations / upgrade / rollback

Health gate: none (reusable workflows and shared configuration consumed at `@develop`).

| Package | Upgraded state | Update health gate | What a rollback restores and what it can't | Proving check |
|---|---|---|---|---|
| P1 | consumers at `@develop` run v8 on their next push / pull request; surfaces read: their `.github/release-drafter.yml` (`_extends` pointer, unchanged), `secrets.token`, `inputs.app-id`, caller `permissions:` (unchanged) | none (reusable workflow) | reverting the squash restores v6.4.0 and the old pointer; a draft body already rewritten by v8 is recomputed by the next v6 run | P4 pre-merge proof; post-merge consumer run |
| P2 | not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path | | | |
| P3 | not applicable — same | | | |

## Dependency ordering

P1 → P2 → P3 → P4

## Risks

- **`pull_request_target` + token handling is a security-sensitive path.** `code-security-reviewer` scopes the surface and the pre-PR diff review is security-briefed. The invariant: no checkout, no pull-request code, the drafter never reachable from the autolabel workflow.
- **v8 renders the draft differently from v6** (unestablished). Mitigation: P4 dry-run output is compared with the current draft; a material difference is a plan deviation and asks.
- **v8.0.0 is six days old.** Mitigation: SHA pin; rollback is one revert.
- **The proof workflow reaching `develop`.** Mitigation: removal is a closing condition of P4, checked with `git ls-files` before ready.
- **A consumer whose own `release-drafter.yml` extends a file in its own repository** would break like gh-plumbing did. None known; the docs note (P3) covers it and the release notes name it as the one required action.

## Open questions

- none. Requirements gate: no `project/requirements/` artefact exists; **operator override recorded 2026-12-22** (answer "Override"): the owner-written issue with its scope and acceptance criteria is the requirement basis. Plan approved at the single gate 2026-12-22 (answer "Freigeben").

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
| v8 rejects `$TITLE`/`$NUMBER`/`$AUTHOR` in `change-template` | specialist result (P1) | plan revision 1, fixed by P1b | `packages/core/src/config/merge-input-and-config.ts:231-246` @ 219950e | none |
| category-label guard and its pre-commit hook didn't see the `-v8` file | specialist result (P1b) | fixed directly | scratch copy with `categories: []` in the `-v8` file: rc=1 after the fix; `.pre-commit-config.yaml:23` | none |
| `AUDIENCES.md:143` revisit trigger (new `commons-*.yml`) fires | specialist result (P3) | noted in Risk / rollout notes; artifact owned by `audience-identify`, fails (a) | `AUDIENCES.md:143` | none |
| v8 logs deprecation warnings for `categories[*].labels`, `exclude-labels`, top-level `version-resolver` | specialist result (P1) | noted in Risk / rollout notes; rewriting them would break v6 callers of the base file, fails (b) | `parse-categories.ts:105-112,223-233` @ 219950e | none |
| docs claimed a specific symptom for "new pointer, old pin" that no run showed | diff review @ 874848b | fixed directly (symptom removed) | `docs/en/workflows/release.md:92`; reviewer read of `@probot/octokit-plugin-config` `_extends` regex (main, not the bundled version) | none |
| `-v8` comment limited the leading `/` to gh-plumbing; autolabel comment said "base branch"; docs line 52 "only ever adds labels" | diff review @ 874848b, security review | fixed directly | `normalize-filepath.ts:38-46` @ 219950e | none |
| guard didn't check the `-v8` file's `_extends` target | security review (N6) | fixed directly | scratch copy with a changed `_extends`: rc=1 | none |
| docs note equated `pull_request_target` ref with the default branch; "on every run" too wide | diff review @ f00e255 (0 blocking) | fixed directly | `docs/en/workflows/release.md:100-104` | none |
| proof workflow's dry-run depends on `commitish` not being set in configuration; restore step outside dry-run | security review (S1, N1, N2) | accepted for the proof; removal before ready is a closing condition | `release-orchestration.ts:111-124` @ 219950e | none |
| three drafts tagged `v3.0.0` made capture/restore ambiguous | diff review @ 874848b | two older drafts deleted on operator approval 2026-12-22 (488173377, 470679129) | `gh api repos/nolte/gh-plumbing/releases` | none |
| `CLAUDE.md:52` still names the old pointer pattern | diff review @ 874848b | not changed: project instructions, operator decision pending | `CLAUDE.md:52` | none |
| App token carries the installation's full permissions; backtick escape inside a code span | security review (N5, N7) | pre-existing, noted in Risk / rollout notes | `reusable-release-drafter.yml:69-72` | none |

## Plan revision 1 (2026-12-22, operator answer "Zweite Commons-Datei")

- **Refuted by P1, re-measured by the orchestrator:** "behaviour stays, commons comments only". v8.0.0 (219950e) `packages/core/src/config/merge-input-and-config.ts:231-246` throws on `$TITLE`, `$NUMBER`, `$AUTHOR`, `$AUTHORS` in `change-template`; validation runs on the composed `_extends` chain (`gh-actions/src/common/config/get-release-drafter-config.ts`). v6 prints unknown variables verbatim. No template serves both.
- **Refuted: "consumers call the reusable workflows at `@develop`"** (issue Scope). All 23 consumer `release-drafter.yml` callers pin a tag or SHA (`gh api …/contents/.github/workflows/release-drafter.yml`, 2026-12-22); the commons file is read from gh-plumbing's default branch. So the commons must stay v6-readable until consumers bump their pin.
- **Decision:** P1b adds `.github/commons-release-drafter-v8.yml` (`_extends: /.github/commons-release-drafter.yml`, overrides only `change-template: '- `$CHANGE_TITLE` ($CHANGE_REFERENCE) @$CHANGE_AUTHOR'`). gh-plumbing's own pointer becomes `gh-plumbing:/.github/commons-release-drafter-v8.yml`. `commons-release-drafter.yml` keeps its template; only its comments change. Specialist: same as P1.
- **P3 widened:** the docs show the v8 pointer `gh-plumbing:.github/commons-release-drafter-v8.yml` as the form for callers on the v8 reusable and keep the old one for v6 pins; the change is a required consumer action when bumping the pin (breaking-change label, release notes).
- **Scope correction:** "no consumer edit" holds only until a consumer bumps; the pointer switch is then required. Consumer repos themselves stay out of this run.

## Dispatch log

2026-12-22 P1 dispatched to general-purpose applying nolte-shared:cicd-pipeline-design — three files patched (both reusables on v8.0.0 with `with: token`, own pointer absolute); hypotheses 1-4 confirmed; refutation: `change-template` rejected by v8 (see Plan revision 1); actionlint rc=0 (shellcheck integration not run), pytest 1 failed (known baseline) / 5912 passed, pre-commit rc=0.
2026-12-22 P1b dispatched to general-purpose applying nolte-shared:cicd-pipeline-design — `.github/commons-release-drafter-v8.yml` added, own pointer switched, commons comments reworded; chain resolution confirmed with the upstream functions for gh-plumbing (push, pull_request) and a consumer; pytest -k "drafter or commons or release": 156 passed; not run against the API (P4).
2026-12-22 P2 dispatched to nolte-shared:renovate-config-author — hold rule removed; `renovate-config-validator --strict` exit 0; extract reads both pins as `release-drafter/release-drafter` v8.0.0; lookup dry-run and same-branch grouping NOT run (no token).
2026-12-22 P3 dispatched to nolte-shared:audience-doc-author — en/de `docs/*/workflows/release.md`: v8 pointer, pin/pointer table, upgrade section, second include tab; vale 3.15.2 (not the pinned 3.32.0) 0 errors; `mkdocs build --strict` rc=0 with unpinned local versions.
