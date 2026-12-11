# Group pre-analysis: 2026-12-11-refresh-master-truthful-messages

> Run-scoped artifact. Committed on the integration branch, removed with a fix-forward
> `git rm` before the bundle merges. It must never reach the default branch, and it must
> never be hidden behind a `.gitignore` entry.

## Scope of this analysis

**Research question:** Which texts of `reusable-release-cd-refresh-master.yml` and
ADR-001 state something that doesn't hold, and what must each say instead?

**The group's single logical change, in one sentence:** The failure texts of the
refresh-master workflow and ADR-001 state only what holds: no App permission the App
doesn't have, and no definite "NOT refreshed" where the write may have landed.

**Out of scope:** any change to what the workflow does (strategy, write paths, exit
codes); granting the App `administration: read` (operator decided against it,
2026-12-11); `docs/{en,de}/portfolio-app/setup.md`, which already states the truth and
stays as the reference the other texts are aligned to.

**Tier:** 2 — one repository, two issues, message texts in one workflow, one ADR in two
languages, one test file.

**Origin:** lane of `issue-backlog-partition` run `2026-12-11-gh-plumbing`
(`lane: true`). Record re-checked against the live issues and `develop@222df12`; one
addition: ADR-001's claim sits at en `:178-180` and de `:185-194`, and the workflow
comments at `:141` and `:169` name `GITHUB_TOKEN` and are correct.

## Members

| Issue | Class | Admitting predicate | Evidence |
|---|---|---|---|
| #534 | bug | shared touch surface | body names `.github/workflows/reusable-release-cd-refresh-master.yml:680`, the summary heading of the step "Refuse: no permitted write path" (`:563-690`) |
| #535 | bug | shared touch surface | body names the same file, `:511`, `:598`, `:602`, `:647`, `:653`; four of the five sit in the same step and feed the `msg` and summary the heading stands over; both change assertions in `scripts/tests/test_refresh_master_strategy.py` (`:342`, `:357` against `:358`, `:529`) |

Both issues: author `nolte` (admin, trusted), no comments, no linked pull request, open.

**Dependency ordering:** independent. Worked #534 then #535: the heading first, then
the texts under it.

**Shared touch surface:** `.github/workflows/reusable-release-cd-refresh-master.yml`
(step `:563-690`), `scripts/tests/test_refresh_master_strategy.py`.

### Asserted causes, re-checked

| Member | Cause | Result |
|---|---|---|
| #534 | the heading is printed for a failed write too | confirmed by reading: `:564` runs the step for `refused` and for `rejected`; `:680` is unconditional; `:613-614` and `:626` say the write may have landed. The delegated run pins it with a failing test first. |
| #535 | five texts and ADR-001 claim the App token can read branch protection | confirmed by reading: `grep -n "portfolio App token"` → `:511`, `:598`, `:602`, `:647`, `:653`; ADR-001 en `:179`; against `docs/en/portfolio-app/setup.md:70` (`Administration: No access`). The issue says no live run was made; none is needed for a text correction, since the claim contradicts the repository's own setup record. |

## Mode decision

**Mode:** A — single strand.

**Reason:** no member is likely to need removal: #535's option is decided, both have
fixed acceptance criteria, and both edit one step.

**Working copy:** created 2026-12-11 via the `git worktree add -b` fallback
(`task -l` lists no `worktree:add`): `~/repos/.worktrees/gh-plumbing/refresh-master-truthful-messages`,
branch `fix/2026-12-11-refresh-master-truthful-messages`.

## Structural finding

**Cluster shape:** symptom cluster — confirms the partition's provisional kind.

**Root cause or defect class:** the step composes its message from literals written
when the write paths were added (#524, #525, #527); two of those literals state as fact
something the code or the setup record contradicts.

**Process finding:** none. #535 repeats a known shape (a claim copied from one text into
five), which the corpus grep in the delegated run covers; #534 was raised by #527's review.

**Preventive change:** a test that no text of the workflow or ADR-001 contains
`portfolio App token, which can read` — part of #535's row, not a separate rule.

**Recurrence fed to the portfolio loop:** none.

## Plan approval

**Authorised by:** `2026-12-11-refresh-master-truthful-messages/plan-approval`, covering
the members, mode, and order above. As a lane, the run stops at `committed-locally`.

**Group requirement artifact (class cluster only):** not applicable — symptom cluster.

## Completeness matrix

Columns derived from the repository: workflows, tests under `scripts/tests/`, docs
(en + de); no `spec/` tree, no generated index. Reusable workflows are consumed by ref,
so the last column stays.

| Member | Config / workflows | Tests | Docs | Existing installations / upgrade / rollback |
|---|---|---|---|---|
| #534 | `reusable-release-cd-refresh-master.yml` `:674-680`: when `REJECTED` is set, the summary heading reads `### Presentation branch refresh not confirmed` and the message opens with `Could not confirm the refresh of …`; with no write attempted both keep `NOT refreshed` / `Cannot refresh …`; check: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest scripts/tests/test_refresh_master_strategy.py -q` | `scripts/tests/test_refresh_master_strategy.py`: the rejected-write cases (`:529` and its siblings) expect the new heading and opening, the refused cases (`:358`) keep the old ones, and one test asserts the `::error::` line and the summary open alike; check: same command | not applicable — `grep -rn "NOT refreshed" docs/` finds no page quoting the heading (the delegated run records the grep's output) | a consumer's failed release run shows a different heading and opening; no input, secret, output, exit code or artifact path changes; health gate: none (reusable workflow consumed by ref); rollback restores the old texts; check: `git diff origin/develop -- .github/workflows/reusable-release-cd-refresh-master.yml` touches only lines inside `echo`/string literals of the refuse step |
| #535 | same file, `:511`, `:598`, `:602`, `:647`, `:653`: the clause "Pass `app-id` and `app-private-key` so the portfolio App token, which can read the branch protection (administration: read), is used" is replaced by what holds — neither `GITHUB_TOKEN` nor the portfolio App token can read classic branch protection (the App holds no `administration` permission on purpose) — and by the remedy the operator picks at the gate; check: same pytest command and `git grep -n "can read the branch protection"` → no hit | same test file: `:342`, `:357` follow the new texts; one new test fails if the workflow or ADR-001 claims the App token reads branch protection; check: same command | `docs/en/decisions/adr-001-presentation-branch-reset.md:173-180` and `docs/de/…:185-194` say the same as the workflow; `setup.md` unchanged; check: `mkdocs build --strict`, `vale --minAlertLevel=error` on the added English lines, and the corpus grep over `docs/`, `README.md` and `.github/` for the old claim | as for #534: texts only; a consumer that passed `app-id` for this reason keeps working, the advice just stops promising a read it never got |

## Risks

- A remedy that names something the workflow can't use would replace one untrue text by
  another. The delegated run checks the remedy against the strategy step (`:150-260`):
  what it reads with `contents: read`, and what it treats as unknown.
- The messages pass through `shown()` and `md_enc`; the new literals must stay literals
  (no new variable in them). The masking guard (`scripts/workflow_command_masking.py`)
  scans this file and must stay green.

## Open questions for the operator

- **The remedy for unreadable classic protection (#535) — decided at the plan gate (2026-12-11): ruleset or fast-forward, no administration-scoped token.** Considered: the plan names two — move
  the target's protection from classic branch protection into a ruleset, which the
  workflow reads with `contents: read`, or bring the target back onto the release
  history so it fast-forwards. A third would be to pass, as `token`, a token that holds
  `administration: read`; the plan leaves it out, because it asks consumers to hand a
  release workflow an administration-scoped token.

## Member results

| Member | Specialist | Check | Actual output |
|---|---|---|---|

## Deviations

| Member | Kind | What changed |
|---|---|---|

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|
