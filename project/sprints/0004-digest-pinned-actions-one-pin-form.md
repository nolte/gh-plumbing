---
number: 4
status: active
started: 2026-12-26
ended: null
value_statement: A consumer maintainer's pull request fails with file and line when a workflow references an external action without a commit digest, and the portfolio's specs and docs show the one pin shape that passes.
artifact_ref: null
last_commit: 836e77fb42749f1979fada536eb7fdf8f7cfc169
roadmap_items: [R-4]
features: [F-3, F-4, F-6]
---

## Goal

A consumer maintainer who adds a tag-pinned or branch-pinned `uses:` sees the
shared `actionlint` check turn red and reads the file and line from its output.
The fix is one pin shape, a full commit digest with a trailing comment that
names the release tag, and every place the maintainer looks it up gives that
same answer. The sprint delivers the rest of roadmap item R-4 from issue #446;
F-2 and F-5 shipped in sprint 2.

- F-3 adds a `zizmor` step with the `unpinned-uses` audit to
  `reusable-actionlint.yaml` and moves the usage examples under `docs/` and in
  `CLAUDE.md` to the digest form. The check is breaking for consumers, so it
  ships in a new major release.
- F-6 changes the pin rules of the specification corpus in
  `nolte/claude-shared` to the same form and drops the own-organization tag
  exemption.
- F-4 adds the rule against rewriting a release after publish to
  `github-actions-best-practices` in `nolte/claude-shared`. It closes the last
  open point of #446 and shares the target file with F-6.

Order inside the sprint: the check of F-3 reaches `develop` first. F-6 merges
after it, because its `acceptance-3` has the specification state that `zizmor`
enforces pinning, and before the major release that carries F-3, so that no
consumer who follows the corpus turns red. F-4 and F-6 merge one after the
other; both edit `github-actions-best-practices`.

F-3 `acceptance-1` verifies the sprint value: a `uses:` pinned to a tag or
branch turns the check red and names the file and line.

## Features

- [F-3](../features/unpinned-action-check.md): Refuse non-digest-pinned actions in the shared `actionlint` check, status: in_progress
- [F-4](../features/post-publish-metadata-rule.md): Best-practices rule against post-publish release rewrites, status: in_progress
- [F-6](../features/spec-digest-pin-alignment.md): Align the spec corpus on digest pins for portfolio workflow references, status: done

## Out of scope

- Fixing unpinned references in consumer repositories. Each consumer pins its
  own workflows when it moves to the major release that carries F-3.
- Nested references inside third-party actions. Whether `zizmor` reads them is
  an open point of F-3.
- Sprint 3 and roadmap item R-6. This sprint starts after sprint 3 closes.

## Review notes

_Populated by `sprint-review` at closure._
