# Roadmap

This file is the work queue governed by `spec/project/roadmap/`. Each entry is a
level-3 heading followed by a `yaml` code block (`id`, `title`, `detail`,
`outcomes`, `target_sprint`, `mvp`, `status`, in that order) and a free-text
body. `roadmap-plan` and `roadmap-refine` own the detail level (`detail`: `fine`
/ `coarse` / `backlog`) and the status lifecycle (`status`: `proposed`,
`active`, `done`, plus `cancelled`). Don't hand-edit those fields here.

Entries carry monotonically increasing IDs starting at `R-1`, never reused.
Outcome IDs (`O-n` in `goals.md`) are an independent counter. The two streams
never cross.

`gh-plumbing` shipped the three minimum-viable-product items below before
adopting the planning suite, because it's a mature, portfolio-wide
configuration source. This roadmap records them retroactively as `status: done`,
mapped to sprint 1, so the mission's minimum viable product resolves. See
`project/mission.md` §Source.

## Phase 1: Shared delivery and governance baseline

### R-1: Reusable workflow library

```yaml
id: R-1
title: Reusable GitHub Actions workflow library
detail: fine
outcomes: [O-1]
target_sprint: 1
mvp: true
status: done
```

The `reusable-*.yaml` workflow library covers linting, docs, spelling, test
coverage, container build and publish, Ansible and Terraform checks, release
automation, and security scanning. The README §Workflows lists the full
catalogue. Downstream `nolte/*` repositories call it via
`uses: nolte/gh-plumbing/.github/workflows/reusable-<name>.yaml@<tag>`.
Capability `reusable-github-actions-workflows` in `project/portfolio.yml`.

### R-2: Probot configuration commons

```yaml
id: R-2
title: Probot configuration commons
detail: fine
outcomes: [O-2]
target_sprint: 1
mvp: true
status: done
```

The `Probot` presets cover four areas: settings, boring-cyborg, release-drafter,
and stale. A downstream repository inherits them by extending the shared commons
file. Governance stays uniform across the portfolio. Capability
`probot-commons-config` in `project/portfolio.yml`.

### R-3: Renovate shared presets

```yaml
id: R-3
title: Renovate shared presets
detail: fine
outcomes: [O-3]
target_sprint: 1
mvp: true
status: done
```

The `renovate-configs/common` preset. Downstream repositories extend it via
`extends: ["github>nolte/gh-plumbing//renovate-configs/common"]`. It gives
consistent dependency-update grouping, scheduling, and labelling. Capability
`renovate-shared-presets` in `project/portfolio.yml`.

## Phase 2: Release supply-chain hardening

### R-4: Release archives with build provenance and digest-pinned actions

```yaml
id: R-4
title: Release archives with build provenance and digest-pinned actions
detail: fine
outcomes: [O-1, O-4]
target_sprint: 4
mvp: false
status: active
```

A consumer repository builds an arbitrary Task-built release archive, attests its
build provenance, and attaches it to the release-drafter draft before publish,
through a new `reusable-release-archive.yml` that runs ahead of `release-publish`.
The shared `actionlint` reusable refuses every external `uses:` not pinned to a
commit digest, with no exemption. The best-practices spec forbids post-publish
steps from rewriting release metadata, and `nolte/vale-style` retires its local
archive workflow onto the new reusable. Requirements:
`project/requirements/release-archive-provenance.md` (R1–R9, AC1–AC4), from #446.

Features:

- [ ] `reusable-release-archive.yml`: Task-built archive, provenance attestation, attach to draft before publish (gh-plumbing)
- [ ] `zizmor` `unpinned-uses` step in `reusable-actionlint.yaml`, hash pin required for every external reference (gh-plumbing)
- [ ] Post-publish metadata rule in `spec/project/github-actions-best-practices/` (`nolte/claude-shared`)
- [ ] `nolte/vale-style` consumes `reusable-release-archive.yml` and deletes `release-cd-archive.yml` (after a gh-plumbing release ships the first feature)
- [ ] Spec corpus requires digest pins with a tag comment for `nolte/gh-plumbing` and own-org references, no later than the release that ships the pinning check (`nolte/claude-shared`)

## Phase 3: Shared-configuration upkeep

### R-5: One release-drafter commons file on release-drafter v8

```yaml
id: R-5
title: One release-drafter commons file on release-drafter v8
detail: coarse
outcomes: [O-2]
target_sprint: null
mvp: false
status: cancelled
```

Every consumer moves its `gh-plumbing` pin to `v3.0.0` or later and points
`.github/release-drafter.yml` at the v8 commons file. After that, one shared file
carries the release-drafter configuration without deprecated keys, and the guard
and the docs describe that single-file state. Scope and acceptance criteria: #629.

Cancelled on 2026-12-30 as a roadmap item, not as work: #629 delivered the outcome
directly, without a feature or a sprint, and `done` needs a closed sprint. The
surviving file is `.github/commons-release-drafter-v8.yml`.

### R-6: One shared shell lexer for the workflow-command masking guard

```yaml
id: R-6
title: One shared shell lexer for the workflow-command masking guard
detail: fine
outcomes: [O-4]
target_sprint: 5
mvp: false
status: active
```

Every shell reader in `scripts/workflow_command_masking.py` takes quote, comment,
substitution and here-document boundaries, the command word and the redirect
list from one lexer, so a masking fix no longer corrects one reader while another
keeps the same misreading. For the maintainer, a masking defect is then fixed in
one place, and a differential against the guard at the start of the work shows
per step that no verdict got weaker. The lexer is the promoted `nested_walk`, not
a new scanner. The move runs in twelve steps, each merged and proven on its own.
Steps and proof per step: `project/plans/masking-guard-shared-lexer.md`. Scope
and acceptance criteria: #641.

Features:

- [x] Step 0: differential harness for two guards, no guard change
- [x] Step 0: plan gaps closed (reader assignment, pinned baseline, check of `nested_walk` against bash)
- [ ] Before step 1: corpus generators for the known `nested_walk` misreads, no guard change
- [ ] Step 1: lexer core `lex` and `Lexed`, the `nested_walk` family as views
- [ ] Step 2: `open_at_end`, `ansi_escapes_blanked` and `_ansi_close` on the lexer
- [ ] Step 3: the `context_walk` family on the lexer
- [ ] Step 4: comment start (`code_of`) from the lexer
- [ ] Step 5: substitution ends from the lexer
- [ ] Step 6: expansions from the lexer
- [ ] Step 7: `$(` runs in here-documents on the lexer
- [ ] Step 8: `_unquoted` replaced, in three parts (redirect readers, statement splitting, words)
- [ ] Step 9: command word and redirect list from the lexer
- [ ] Step 10: here-document opener from the lexer
- [ ] Step 11: closure, old views deleted and the cumulative differential run
