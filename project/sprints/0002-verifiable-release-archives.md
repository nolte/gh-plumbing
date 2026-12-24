---
number: 2
status: closed
started: 2026-11-15
ended: 2026-12-24
value_statement: Consumers of a nolte release archive can verify where it was built, and it's attached before the release goes public.
artifact_ref: v3.0.0
last_commit: 922876200afe677cc7e9941ef676f67da1d26055
roadmap_items: [R-4]
features: [F-2, F-5]
---

## Goal

A consumer who downloads a release archive from a `nolte/*` repository runs
`gh attestation verify` against it and learns which workflow built it. The
archive reaches the draft before the release becomes public, so no window exists in
which the release lacks its asset. The sprint delivers roadmap item R-4 from
issue #446:

- F-2 adds `reusable-release-archive.yml`. It builds a Task-built archive,
  attests it, and attaches it to the draft before publish.
- F-3 makes the shared `actionlint` check refuse every external `uses:` that
  isn't pinned to a commit digest.
- F-4 adds a best-practices rule: steps after publish never rewrite release
  metadata.
- F-5 moves `nolte/vale-style` onto the reusable workflow for
  `nolte-styles.zip`.
- F-6 makes the specification corpus require digest pins for
  `nolte/gh-plumbing` and own-org references.

Order inside the sprint: F-5 starts once a gh-plumbing release that contains
F-2 exists. F-4 and F-6 both edit `github-actions-best-practices` in
`nolte/claude-shared`, so their pull requests land one after the other. F-6
lands no later than the release that ships F-3.

F-5 `acceptance-2` verifies the sprint value: `gh attestation verify` succeeds
for the `nolte-styles.zip` of the next vale-style release.

## Features

- [F-2](../features/reusable-release-archive.md): Reusable release archive with build provenance, status: done
- [F-5](../features/vale-style-archive-migration.md): vale-style publishes its archive through the reusable step, status: done

## Out of scope

- Tag-pinned third-party actions in the `dockerfile-best-practices`
  specification. Issue 743 in the shared Claude plugin repository tracks them,
  a consistency finding of F-6.
- Rolling `reusable-release-archive.yml` out to consumer repositories other
  than `nolte/vale-style`.

## Review notes

Closed on 2026-12-24.

**Value delivered.** `features/vale-style-archive-migration.md` (F-5)
`acceptance-2` verifies the value statement and is checked. Measured on
`nolte/vale-style` `v0.2.2` (run 51658187763): `nolte-styles.zip` was attached
at 20:05:21Z and the release published at 20:05:43Z, and
`gh attestation verify nolte-styles.zip --repo nolte/vale-style --signer-workflow nolte/gh-plumbing/.github/workflows/reusable-release-archive.yml --source-ref refs/heads/develop`
exits 0 with source commit `e52378c4`. The command without `--signer-workflow`
fails, because the reusable workflow in gh-plumbing signs the record.

**Artefact.** `artifact_ref: v3.0.0`, the gh-plumbing release that ships
`reusable-release-archive.yml`, which vale-style pins by commit.

- `git rev-parse v3.0.0^{commit}`: `e8f19ca0dcab1b259c645cc18895efe5c2f51495`, exit 0.
- `gh release view v3.0.0`: published, not a draft.
- `git merge-base --is-ancestor v3.0.0 <last_commit>`: exit 0, so the artefact
  is reachable from `last_commit`.

The `v0.2.2` release of `nolte/vale-style` is the place where the value shows.
It belongs to another repository and isn't this sprint's artefact.

**Features taken out.** F-3, F-4 and F-6 left the sprint on 2026-12-24 by the
operator's decision. None was started, so each stays `ready` with no sprint and
no carry-over line applies. The `## Goal` section still names them as planned.
Roadmap item R-4 stays `active` until a later sprint delivers them; its
`target_sprint` still names this sprint and needs a new target from
`sprint-plan`.

**Release chain.** Skipped: release-notes-curate / release-publish-trigger;
reason: the artefact `v3.0.0` was published on 2026-12-22, before this review.
The operator dispatches the open `v3.1.0` draft by hand.

**Blog triggers.** No unconsumed blog-trigger deferrals: `project/blog-triggers/`
doesn't exist.
