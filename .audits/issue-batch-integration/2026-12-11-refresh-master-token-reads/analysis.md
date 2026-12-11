---
group_id: 2026-12-11-refresh-master-token-reads
status: approved
tier: 2
mode: A
kind: symptom
type: fix
lane: true
handed_by: issue-backlog-partition/2026-12-11-2-gh-plumbing
base: origin/develop @ a0ae772
---

# Group pre-analysis: 2026-12-11-refresh-master-token-reads

> Transient. Committed on the integration branch, removed with `git rm` before the branch is returned.

## Question

What can the refresh's token really read about the target's protection, and where do the strategy step and its texts assume otherwise?

## Logical change

The presentation-branch refresh decides and reports by what its token can really read: a ruleset-only target is no longer taken for unreadable classic protection, and the texts name the permission the rulesets endpoint needs.

## Members

| Issue | Class | Predicate | Evidence | Asserted cause |
|---|---|---|---|---|
| #540 | bug | shared touch surface | both bodies name the workflow, `test_refresh_master_strategy.py`, ADR-001, the release page; both touch the remedy texts `:598-602`, `:647-653` | verified: `.github/workflows/reusable-release-cd-refresh-master.yml:172-181` takes `absent` only on `.protected == "false"`; `nolte/vale-style` `develop` (ruleset only): `protected: true`, `protection.enabled: false`, `/protection` 404 (admin), 401 (no token) |
| #541 | docs | shared touch surface | same | verified against the documentation: "Get rules for a branch" needs the "Metadata" repository permission (read), usable unauthenticated on public resources; unauthenticated read → 200. The texts `:600`, `:602`, `:650`, `:653` name `contents: read` |

Order: #540, then #541 (#540 may change the texts #541 rewords).

## Measurements made for this plan (2026-12-11, reads only)

| Read | Token | Result |
|---|---|---|
| `branches/develop` of `nolte/vale-style` (ruleset only) | none | `protected: true`, `protection.enabled: false` |
| `branches/master`, `branches/develop` of `nolte/gh-plumbing` (classic) | none | `protected: true`, `protection.enabled: true` |
| the same three | admin | identical |
| `rules/branches/develop` of `nolte/vale-style` | none | 200 |

So on a public repository the branch response tells classic protection from none without any permission. **Unestablished** (operator decision of 2026-12-11: rest on the documentation): the same reads on a private repository with a token that holds `contents: read` only, and what `/protection` answers there (403 or 404).

## Structural finding (symptom cluster)

Both members, and #535 before them, come from a permission that was assumed and never measured. Root cause: the strategy step's comments and texts state permissions from memory. Preventive change inside the group: the ADR gets a small table "what each read needs and how it was established" (documentation link or measurement, with date), and the texts quote from it. No process finding beyond that.

## Mode

Mode A, one strand; both members edit the same step.

## Plan

### #540 — a ruleset-only target has no classic protection (option 1 of the issue)

- Strategy step: classic protection is `absent` when the branch response reports `.protected == false` (as today) **or** `.protection.enabled == false`. A response without the field, or any other value, falls through to the `/protection` read exactly as today, so a token that isn't served the field behaves as on `develop`.
- Fail-safe argument, to be stated in the ADR: if `enabled: false` were ever wrong, the write GitHub forbids is rejected by GitHub, and the run ends through the existing "refresh not confirmed" path.
- Tests: stub cases for `protected: true` with `protection.enabled: false` (→ absent), `enabled: true` (→ `/protection` read), field missing (→ as today), value `null` or a string (→ as today). Fail first.
- ADR-001 en/de and the release page en/de: the "classic protection unreadable" paragraphs say when that still happens (classic protection present, no `administration: read`); the permission table is added.

### #541 — the texts name the permission the endpoint needs

- The four texts stop sending the caller after `contents: read`. They say the rulesets endpoint needs only metadata read access, which a token for this repository has, so an unreadable answer is a failed request: re-run, and if it repeats, check that the token belongs to this repository. Exact wording in the member run, pinned by tests.
- The comment at `:168` ("readable with contents: read") is corrected the same way.
- The wording guard of #545 gains the removed sentences.

## Completeness matrix

| Member | Source | Tests | Docs | Workflows / config | Consumers, upgrade, rollback |
|---|---|---|---|---|---|
| #540 | `.github/workflows/reusable-release-cd-refresh-master.yml` strategy step `:167-181`. Check: `bash -n` on the extracted block; masking and injection guards green | `scripts/tests/test_refresh_master_strategy.py`: the four stub cases, each failing on a0ae772 first; existing 60+ tests unchanged | ADR-001 en/de, `docs/{en,de}/workflows/release.md`. Check: `vale --minAlertLevel=error` on the English pages; `test_docs_freshness.py` | the workflow is the source; no other workflow or settings file changes (check: `git diff --stat`) | consumers at `@develop` with a ruleset-only presentation branch: the run can now reset or merge where it refused before. That is a behaviour change on the write path, named in the PR and worth a release-notes line. Rollback: revert the squash commit |
| #541 | same workflow, texts `:600`, `:602`, `:650`, `:653` and comment `:168` | same test file: pinned wording at `:375`, `:485`, `:911`, guard lists `:944`, `:950` | not applicable beyond the permission table: neither ADR-001 nor the release page names a permission for that endpoint (`git grep -n "rulesets endpoint" docs` → none) | none | text only; anything parsing the old sentences needs the new ones; nothing in this repository does |

## Risks

- #540 changes which write the workflow attempts. The fall-through keeps today's behaviour wherever the field is missing; the differential over all stub combinations (as in the #545 review: 3456 cases) must show differences only where `enabled` is `false`.
- The private-repository read stays unestablished; the PR says so.

## Out of scope

An administration-scoped token; changing the App's permissions; reading rulesets differently.

## Open questions

None beyond the plan gate.

## Approval

Operator, 2026-12-11T22:00:58Z: plan approved: option 1 of #540 (read protection.enabled, fall through when the field is missing); live read on a private repository stays unestablished, rest on documentation. Authorises the dispatch of both members as `authorised_by: 2026-12-11-refresh-master-token-reads/plan-approval`; lane, ends at `committed-locally`. Requirements gate: the group plan with its measured causes stands in for a requirement artefact (operator decision at this gate).
