# Pre-analysis: #615 — Release notes reach the Vale gate only at publish time

- Issue: https://github.com/nolte/gh-plumbing/issues/615 (OPEN, author nolte: trusted)
- Run: 2026-12-19-615, lane (`issue-backlog-partition` run 2026-12-18-gh-plumbing), base origin/develop d9945e2
- Worktree: ~/repos/.worktrees/gh-plumbing/615-draft-notes-vale, branch `fix/615-draft-notes-vale`
- Develop-health override: runs 49379003408 (triaged defect = this issue), 25970095265, 30715245456 (stale 0-job runs); operator 2026-12-19 ("die issues direkt beheben")
- Requirements gate: override — the issue states problem, proposal and out-of-scope; operator chose the in-repo option on 2026-12-18.

## Classification

`bug` (workflow-health `defect`, operator 2026-12-18): nothing lints the draft body before the publish gate, so every release's first dispatch fails there.

## Verified cause (established)

- The only Vale run over release notes: `.github/workflows/reusable-release-publish.yml:1049` (`vale --minAlertLevel=error "$notes"`); sweep `grep -rn "vale --minAlertLevel=error\|vale sync" .github/workflows/ actions/` → that step only.
- `reusable-release-drafter.yml` has no checkout and no Vale step (read in full on d9945e2).

## Scope

In: one non-blocking step group in `reusable-release-drafter.yml` after "Restore project-context block": checkout of the caller repo (`.vale.ini`), pinned gh-plumbing checkout at `job.workflow_sha`, `actions/setup-vale` from `.vale-version`, then "Check the draft notes with Vale" over the body of the draft release-drafter just wrote (by release id, not tag: two drafts share v3.0.0). Every outcome ends exit 0; Vale errors surface as a `::warning` with the fix command plus the neutralised Vale output. No `.vale.ini` in the caller → notice and skip. Tests via the stub harness of `test_release_publish_vale.py`. Docs EN/DE `workflows/release.md`.

Out: the publish gate stays as is (issue: "Out of scope: weakening the publish gate"); the `release-publish-trigger` skill (claude-shared); cleaning up the duplicate v3.0.0 drafts.

## Work packages

| id | Problem | Acceptance | Files | Specialist | Depends |
|---|---|---|---|---|---|
| P1 | Draft body is never linted before publish | Drafter run lints the draft by id; Vale errors warn, never fail; download/checksum/sync failure warn; empty body / no `.vale.ini` skip; output neutralised (#492 masking guard clean); checkout `persist-credentials: false` (#471 guard clean); actionlint 0 | `.github/workflows/reusable-release-drafter.yml`, new `scripts/tests/test_release_drafter_vale.py`, `build-static-tests.yaml` (wire test) | fullstack-developer (no dedicated workflow-YAML author) | — |
| P2 | Docs don't say the draft is checked early | EN/DE page names the early check and that it never blocks; mkdocs --strict 0; Vale EN 0 errors | `docs/en/workflows/release.md`, `docs/de/workflows/release.md` | audience-doc-author | P1 |

## Class guard

The defect class is "release text reaches its only prose check at the irreversible step". Guard: the new test asserts the drafter workflow carries the Vale step and that it can't fail the job (so it is neither removed nor turned into a blocker silently).

## Risks

- Consumer impact: every caller of the reusable drafter gets a Vale download on each develop push (~seconds); callers without `.vale.ini` skip.
- Annotations are warnings on develop pushes: visible, not blocking, so develop-health stays green.

## Findings

Reviewed head 72b3612 (security-briefed read-only review, general-purpose agent; stat 6 files +514/-1). Nothing blocking.

| Finding | Severity | Triage |
|---|---|---|
| No `timeout-minutes` on the new steps; a hung `vale sync` holds the serialised drafter queue | non-blocking | fixed in lane, 66c2fe7 (5 min per step, test `test_new_steps_are_bounded_in_time`) |
| Exit test only refused `exit 1` | nit | fixed in lane, 66c2fe7 (every code exit must be 0; mutation `exit 2` turns it red) |
| `GH_TOKEN` in the env while `vale sync` fetches the caller's packages | non-blocking | accepted: same pattern as the publish gate (`reusable-release-publish.yml:997-1049`); Vale scripts can't read env (Tengo modules text/fmt/math/vale only); new is the frequency (every develop push) — stated in Risk notes |
| Extra caller checkout on every push, even without `.vale.ini` | non-blocking | accepted, stated in Risk notes |
| Suggested fix command quotes the tag with `'...'` | nit | accepted: tag editable only with write access; publish gate prints the same |
| `neutralise` lets a mid-message `::cmd::` after LF through | nit | accepted: needs a caller-written rule; last step of the job; same as publish gate; masking guard clean |
| `.vale.ini` symlink out of the workspace gives an empty-result warning | nit | accepted, cosmetic |

Deviation: P2 (two doc paragraphs) was written by the orchestrator, not `audience-doc-author` (that agent needs an audience artifact; the change is two paragraphs). Checks: mkdocs --strict 0, Vale EN 0 errors.

Verification on 66c2fe7: pytest drafter+publish Vale+checkout tests 64 passed; masking guard rc 0; checkout guard rc 0; actionlint rc 0 with CI's `workflow_(repository|sha)` ignore. Not run: ShellCheck locally (not installed; actionlint's ShellCheck pass runs in CI); a real runner run.

