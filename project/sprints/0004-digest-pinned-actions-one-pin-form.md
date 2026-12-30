---
number: 4
status: closed
started: 2026-12-26
ended: 2026-12-30
value_statement: A consumer maintainer's pull request fails with file and line when a workflow references an external action without a commit digest, and the portfolio's specs and docs show the one pin shape that passes.
artifact_ref: v4.0.0
last_commit: 94c5df1f51f86827506525832da86a8ff89a2877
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

- [F-3](../features/unpinned-action-check.md): Refuse non-digest-pinned actions in the shared `actionlint` check, status: done
- [F-4](../features/post-publish-metadata-rule.md): Best-practices rule against post-publish release rewrites, status: done
- [F-6](../features/spec-digest-pin-alignment.md): Align the spec corpus on digest pins for portfolio workflow references, status: done

## Out of scope

- Fixing unpinned references in consumer repositories. Each consumer pins its
  own workflows when it moves to the major release that carries F-3.
- Nested references inside third-party actions. `zizmor` runs offline and doesn't
  read them, see the note of 2026-12-26 in F-3.
- Sprint 3 and roadmap item R-6. This sprint starts after sprint 3 closes.

## Review notes

Closed on 2026-12-30.

The sprint passed `review` in the closing session: features, verifier and
artefact were checked before the status changed to `closed`.

**Value delivered.** `features/unpinned-action-check.md` (F-3) `acceptance-1`
verifies the value statement and is checked. Its hook,
`test_a_tag_branch_or_short_digest_fails_with_file_and_line` in
`scripts/tests/test_reusable_actionlint.py`, passed on 2026-12-30 at `94c5df1`.
The second half of the value statement rests on F-3 `acceptance-5` for the docs
and on F-6 for the specifications.

**Artefact.** `artifact_ref: v4.0.0`, the gh-plumbing release that carries the
check.

- `git rev-parse v4.0.0^{commit}`: `94c5df1f51f86827506525832da86a8ff89a2877`, exit 0.
- `gh release view v4.0.0`: published on 2026-12-30 at 13:40:39Z, not a draft.
- The tag's commit equals `last_commit`.

F-4 and F-6 shipped in `nolte/claude-shared` `v1.0.0`. That release belongs to
another repository and isn't this sprint's artefact. It came out on 2026-12-29,
before `v4.0.0`, as the sprint's order asks.

**Roadmap.** R-4 is `done`: F-2, F-3, F-4, F-5 and F-6 are all `done`.

**Carry-overs.** None. No feature left the sprint.

**Release chain.** Chained: release-notes-curate (project-context block of the
`v4.0.0` draft corrected on 2026-12-30), release-publish-trigger (dry run
52761279448 and run 52761689446, both success). The operator approved both on
2026-12-30. The run `release-cd-refresh-master.yml` 52761919179 then brought the
tag to `master`, and run 52761919237 delivered the docs.

**Blog triggers.** No unconsumed blog-trigger deferrals: `project/blog-triggers/`
doesn't exist.
