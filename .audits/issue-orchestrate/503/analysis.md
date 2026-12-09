---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "503"
classification: "infra"
secondary-classes: []
route: "direct"
status: draft
created: "2026-12-09"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #503 — No CI lane runs terraform fmt, validate or test for terraform/portfolio-app
- **URL**: https://github.com/nolte/gh-plumbing/issues/503
- **Labels**: cicd
- **Linked items**: found while fixing #497 (#499, merged). No comment, no closing PR.
- **Prior art checked**: no open PR; no requirement artefact; `terraform/` last changed by #509/#510, no CI change. Hand-off record from `issue-backlog-partition` run `2026-12-09-gh-plumbing` re-checked: holds.
- **Working copy**: `/home/nolte/repos/.worktrees/gh-plumbing/503-terraform-ci-lane`, branch `ci/503-terraform-checks-lane` off `origin/develop` @ b70a4a6; detect=200; created via fallback `git worktree add -b`; ignore check: ignored=1
- **Lane**: `lane: true` — stops at `committed-locally`.
- **Requirements gate**: the issue's acceptance list is the requirement; the operator decided "not a required check" on 2026-11-21 and confirmed it on 2026-12-09 in session. The three design choices under "Scope" are approved with this artifact.

## Classification

- **Primary class**: infra
- **Secondary class(es)**: none
- **Rationale**: a missing CI lane, not a red workflow and not a product defect; it is decomposed here (the `workflow-health-triage` hand-over applies to a failing run, and none exists).
- **Asserted cause verified**: confirmed at b70a4a6. `grep -n -i terraform .github/workflows/build-static-tests.yaml .pre-commit-config.yaml` → empty; `reusable-tf-lint.yaml` installs and runs tflint only; `terraform/portfolio-app/tests/owner_mode.tftest.hcl` exists; `terraform/portfolio-app/versions.tf` `required_version = ">= 1.6.0"`; `.tool-versions` pins no terraform.

## Scope

Design choices (approved with this artifact):

1. **A new reusable workflow** `reusable-terraform-checks.yaml` carries the logic, and `build-static-tests.yaml` calls it — the repository's own pattern (CLAUDE.md §"Reusable workflow pattern"). It is a new public entry point for consumers.
2. **The job runs on every pull request and push** that `build-static-tests.yaml` already runs on, not only on ones touching `terraform/`. A path filter inside a required-check workflow is what #462 warns about; the suite uses a mocked provider and needs no credentials.
3. **Terraform is pinned** as an input default of the reusable workflow (a current 1.x release ≥ 1.7, chosen and stated by the implementer), installed through `hashicorp/setup-terraform` pinned by commit SHA with `terraform_wrapper: false`. The module's own floor (`>= 1.6.0`) is not raised.

- **In scope**: the reusable workflow, the caller job, the docs for the new workflow (README table and `docs/{en,de}/workflows/`), recording "not a required check" (PR notes; issue comment at promotion).
- **Out of scope**: making the lane required (`.github/settings.yml` / `commons-settings.yml` untouched); a pre-commit hook for terraform; changing `reusable-tf-lint.yaml`; raising the module's `required_version`.

## Route

- **Decision**: direct
- **Rationale**: one outcome, one PR strand, no roadmap item.

## Work packages

### P1 — `reusable-terraform-checks.yaml` and its caller

- **Problem statement**: nothing runs `terraform fmt`, `validate` or `test` for `terraform/portfolio-app`.
- **Acceptance criteria**:
  1. `.github/workflows/reusable-terraform-checks.yaml` (`workflow_call`): inputs `working_directory` (required) and `terraform_version` (default pinned ≥ 1.7); `permissions: contents: read`; checkout with `persist-credentials: false`; every `uses:` pinned by full commit SHA with the version comment; steps `terraform fmt -check -recursive`, `terraform init -backend=false -input=false`, `terraform validate`, `terraform test`, each failing the job on its own; inputs reach `run:` only through `env:` (no `${{ inputs.* }}` inside a script).
  2. `build-static-tests.yaml` gains a job that calls it for `terraform/portfolio-app`; the job needs no secret.
  3. Run locally with the pinned Terraform version in `terraform/portfolio-app`: all four commands pass on this tree (output reported). A deliberately mis-formatted file and a deliberately broken test each make their command fail (shown, then reverted).
  4. The repository's own guards pass on the new files: `pre-commit run --files …` (cache guards), `scripts/checkout_credentials.py`, `scripts/workflow_command_masking.py`, `scripts/required_check_triggers.py` if they scan it, and their test suites named in `build-static-tests.yaml:167`.
  5. The lane is **not** added to any required-context list.
- **Touched files / artifacts**: `.github/workflows/reusable-terraform-checks.yaml` (new), `.github/workflows/build-static-tests.yaml`
- **Specialist**: `nolte-engineering:fullstack-developer` — no specialist names GitHub Actions workflow authoring; `nolte-shared:cicd-pipeline-reviewer` reviews the result read-only.
- **Depends on**: none

### P2 — Document the new workflow

- **Problem statement**: a reusable workflow that isn't in the README table and the workflow docs doesn't exist for consumers.
- **Acceptance criteria**: a row in the README workflow table (between the `<!--td-workflows-start-->` markers, markers intact); a section or page under `docs/en/workflows/` and its `docs/de/` counterpart with inputs, a caller example pinned to `@<tag>`, and the note that the module under test needs Terraform ≥ 1.7 only for its tests; `mkdocs.yml` nav updated if a page is added; `vale --minAlertLevel=error` clean on added EN lines; `mkdocs build --strict` passes.
- **Touched files / artifacts**: `README.md`, `docs/en/workflows/*`, `docs/de/workflows/*`, `mkdocs.yml` (if a page is added)
- **Specialist**: `nolte-engineering:fullstack-developer` (same dispatch); Vale pass by `nolte-shared:prose-vale-curator` only if alerts remain.
- **Depends on**: P1

## Existing installations / upgrade / rollback

health gate: none (reusable workflows consumed by ref). P1 adds a new invocation name (`reusable-terraform-checks.yaml`) and changes none; P2 touches no persisted state, consumer configuration key, invocation name or artifact path. A rollback removes the new workflow; no consumer uses it yet.

## Dependency ordering

P1 → P2.

## Risks

- **A new third-party action** (`hashicorp/setup-terraform`) in a repository with `sha_pinning_required`: pinned by SHA; Renovate tracks it.
- **`terraform init` needs the registry**: a registry outage reddens a non-required lane; accepted with "not required".
- **Collision with the unmerged #525 branch** in `build-static-tests.yaml` (it edits the `pytest-args` line, this adds a job): the later branch rebases.
- **New public surface**: input names are an API from the first release; keep them to the two above.

## Open questions

none beyond the three design choices above.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

