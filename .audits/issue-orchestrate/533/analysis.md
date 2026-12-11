---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "533"
classification: "infra"
secondary-classes: []
route: "direct"
status: draft
created: "2026-12-11"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #533 — chore(renovate): track the Terraform default of the reusable Terraform checks workflow
- **URL**: https://github.com/nolte/gh-plumbing/issues/533
- **Labels**: dependencies, cicd
- **Linked items**: #503, #530 (origin: the workflow was added by #530, commit `c3a5ff4`)
- **Prior art checked**: `closedByPullRequestsReferences` empty; `gh pr list --state open` → `[]`; no `project/requirements/` or `project/features/` entry; roadmap R-4 / #446 concerns `uses:` digest pins, not this input default
- **Working copy**: `~/repos/.worktrees/gh-plumbing/533-renovate-terraform-default`, branch `chore/533-renovate-terraform-default` off `origin/develop` @ `222df12`; detect=no-taskfile-target; created via fallback `git worktree add -b`; ignore check `git check-ignore -q` on this path: ignored=1
- **Lane**: handed by `issue-backlog-partition` run `2026-12-11-gh-plumbing` with `lane: true`; the run stops at `committed-locally` (no push, no pull request, no issue comment).

## Classification

- **Primary class**: infra
- **Secondary class(es)**: none
- **Rationale**: dependency-tracking configuration plus one docs sentence; not CI health, so it is decomposed here and not handed to `workflow-health-triage`.
- **Asserted cause verified**: confirmed: `.github/workflows/reusable-terraform-checks.yaml:38` is `default: "1.17.3"`; `renovate-configs/common.json:49-99` holds five regex managers, none matching a `default:` line; `grep -rni terraform renovate.json renovate-configs/` → no hit; the action receives `${{ inputs.terraform_version }}`, so no built-in manager sees a literal.
- **Requirements gate**: operator decision 2026-12-11 (partition approval): the manager goes into this repository's `renovate.json`, not into the shared preset. The issue's two acceptance criteria stand as written.

## Scope

- **In scope**: one regex custom manager in `renovate.json` (datasource `github-releases`, package `hashicorp/terraform`, leading `v` stripped) that updates the default in the workflow and the same version where the docs repeat it (`docs/{en,de}/workflows/static-tests.md:182`, the `terraform_version` table row), so one Renovate pull request keeps all three in step; the docs sentence "raises by hand" corrected in en and de.
- **Out of scope**: the shared preset `renovate-configs/common.json` (no consumer impact); raising the version itself; `terraform/portfolio-app/versions.tf` (`required_version` is a constraint, not a pin).

## Route

- **Decision**: direct
- **Rationale**: one outcome, one pull-request strand, no roadmap item.

## Work packages

### P1 — Custom manager for the Terraform default

- **Problem statement**: no manager reads the default, so it ages silently.
- **Acceptance criteria**: (1) `renovate.json` validates (`renovate-config-validator`, or the validation the specialist has available, with its actual output); (2) the manager's regex matches exactly the default line in the workflow and the version cell in both docs pages, and nothing else in the repository — shown by a test or a scripted match listing every hit; (3) a local Renovate dry run (`--platform=local`, or the closest the environment allows) lists `hashicorp/terraform` with the current value `1.17.3`; where no dry run is possible, that is recorded as unestablished and the dependency dashboard after the merge is named as the settling observation; (4) the shared preset is byte-identical to `origin/develop`.
- **Touched files / artifacts**: `renovate.json`; if the repository has a test lane for Renovate config (`scripts/tests/`), a test there
- **Specialist**: `nolte-shared:renovate-config-author` (authors Renovate configuration and regex managers; resolved from the session's agent catalog on 2026-12-11)
- **Depends on**: none

### P2 — Docs sentence

- **Problem statement**: `docs/en/workflows/static-tests.md:182` and the German page say the repository raises the default by hand.
- **Acceptance criteria**: both pages say Renovate proposes the raise and that a caller pinned to a tag still gets a new default only with a new tag; the version cell keeps the form P1's regex matches; `vale --minAlertLevel=error` clean on the added English line.
- **Touched files / artifacts**: `docs/en/workflows/static-tests.md`, `docs/de/workflows/static-tests.md`
- **Specialist**: `nolte-shared:renovate-config-author` — rides with P1, because the sentence and the regex over the same table row must agree; no docs specialist matches a single table cell without an audience artefact.
- **Depends on**: P1

## Existing installations / upgrade / rollback

P1, P2: not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path. `renovate.json` configures this repository only; consumers extend `renovate-configs/common.json`, which stays unchanged. A later Renovate pull request that raises the default does reach consumers on `@develop`; that is the behaviour the issue asks for and each such pull request is reviewed on its own.

## Dependency ordering

P1 → P2.

## Risks

- A regex that also matches another `default:` line or version string would let Renovate rewrite it. Mitigation: acceptance criterion 2 lists every hit.
- Automerge rules of the shared preset could merge a Terraform major or minor raise unreviewed. Mitigation: the specialist reports which `packageRules` of the preset apply to the new dependency and proposes a rule only if a raise would automerge.

## Open questions

none — the scope question (repo-local or preset) was decided on 2026-12-11.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

