# ADR-001: Choose the presentation-branch write strategy from the target

**Status:** Revised (2026-09-14, 2026-12-09, 2026-12-11, 2026-12-29) · **Issues:** [#384](https://github.com/nolte/gh-plumbing/issues/384), [#414](https://github.com/nolte/gh-plumbing/issues/414), [#524](https://github.com/nolte/gh-plumbing/issues/524), [#525](https://github.com/nolte/gh-plumbing/issues/525), [#540](https://github.com/nolte/gh-plumbing/issues/540), [#671](https://github.com/nolte/gh-plumbing/issues/671)

!!! warning "What this revision changes"
    The original decision—always reset with a force-with-lease push—held
    that one strategy could serve every presentation branch. It can't. The
    reset solves a linear-history ruleset and is itself rejected by a branch
    that forbids force pushes, which is the configuration this repository's own
    `master` carries. Two releases published green while `master` stayed on
    `v1.1.26`. The decision below now selects per target. A quoted section at
    the end preserves the original text, because its reasoning still explains
    why the merge alone isn't enough either.

!!! warning "What the #524 revision changes (2026-12-09)"
    The workflow now tries a fast-forward before anything else. A target that
    is an ancestor of the release commit moves with a plain push: no force, no
    merge commit. Linear history and a ban on force pushes both permit that
    push, so the strategy no longer depends on what the step can read about
    the target. The step judges each protection read by the exit status of
    `gh api`, not by its output. Before, an unreadable classic protection
    looked like it had no restrictions. The workflow then tried a merge on a
    linear-history branch, and GitHub rejected it with 409, although a
    fast-forward would have moved it. That happened on the `v0.1.0` release
    of `kamerplanter-appliance` on 2026-12-07. This doesn't reverse the
    rejected "Fast-forward only" alternative below: the fast-forward is now
    the first choice, and merge and reset remain the fallbacks for a target
    that has diverged.

!!! warning "What the #525 revision changes (2026-12-09)"
    A pull-request requirement no longer stops the workflow before it writes.
    That covers a `pull_request` ruleset rule and classic required pull
    request reviews. GitHub accepts a direct push under either from an actor
    that may bypass it. The workflow can't see bypass actors, so it attempts
    the write and lets GitHub decide. When GitHub rejects the write, the run
    fails with a diagnosis. It names the requirement it read and a fix that
    can lift it. Before, the run refused at once and recommended a bypass
    actor, which then had no effect. A target that already contains the
    release commit now stays put. Before, a re-run of an older
    tag's release reset such a target backwards or called `/merges` with
    nothing to merge. The ruleset rules are now read across all pages.

!!! warning "What the #540 revision changes (2026-12-11)"
    A target protected by rulesets alone no longer counts as having
    unreadable classic protection. The branch response reports
    `protection.enabled: false` for it, and the workflow takes that as no
    classic protection. Such a target now merges where its rules permit merge
    commits, and resets where they forbid merges but permit force pushes.
    Before, the merge ran as unverified, and the reset was refused.

!!! warning "What the #671 revision changes (2026-12-29)"
    A propagated release may carry workflow files, and this record now says
    what that needs. The fast-forward, the creation of the branch and the
    reset are pushes. GitHub refuses a push that creates or updates a file
    under `.github/workflows/` from an App token without the `workflows`
    permission. The portfolio App therefore holds `Workflows: Read and write`,
    see the [setup](../portfolio-app/setup.md), and among the reusable workflows of
    this release only this workflow's token requests it. `GITHUB_TOKEN` can never hold it. Measured on
    `nolte/claude-goose`, run 51968675142, `v0.1.0` with the reusable at
    `v3.0.0`: the release carried six workflow files, and GitHub answered
    `GH013`. The response read
    ``refusing to allow a GitHub App to create or update workflow `.github/workflows/automerge.yml` without `workflows` permission``.
    The target didn't move. The run named a `pull_request` rule as the likely
    cause. The diagnosis now names the missing permission when GitHub's
    response does. The `/merges` API moved workflow files without the
    permission, in this repository's run 51946184067 for `v3.1.0`. Two things
    aren't established: whether `/merges` is exempt in general, and whether
    the ruleset bypass suffices for `nolte/claude-goose` once the App holds
    the permission. A re-run of run 51968675142 settles the second.

## Context

After a release, `reusable-release-cd-refresh-master.yml` updates the
presentation branch (`main` or `master`) so it tracks the newest release. It did
this with `devmasx/merge-branch`, which calls the GitHub `merges` API. That API
creates a merge commit.

A consumer whose presentation branch carries a linear-history ruleset rejects
that call:

```text
POST /repos/nolte/workstation/merges: 409
This branch must not contain merge commits.
```

The release itself publishes and the docs deploy. Only the presentation branch
stays stale, so the failure is easy to miss.

The branch also drifts. In this repository `master` carries synthetic merge
commits that never existed on `develop`, and `master` isn't an ancestor of
`develop`. A plain fast-forward push is therefore rejected as well.

Two real consumer configurations forbid opposite things:

| Target rule | Forbids | Breaks |
|---|---|---|
| linear history | merge commits | the `/merges` API call |
| no force pushes | history rewrites | the force-with-lease push |
| `pull_request` ruleset rule or classic required reviews | direct writes from an actor without a bypass | all three writes, fast-forward included |

A survey of the four presentation branches in the portfolio found three
carrying a `pull_request` rule. Two of those have **no bypass actor at all**.
No credential this workflow can hold will write to them.

## Decision

Fast-forward first. When the target is an ancestor of the release commit, push
the release commit without `--force`. That needs no merge commit and no
rewrite, so it doesn't depend on the target's protection. A target that
already contains the release commit isn't moved at all. That happens when an
older tag's release runs again. Moving it would rewind the branch, and a merge
would have nothing to add.

A pull-request requirement doesn't skip the write. Such a requirement is a
`pull_request` ruleset rule or classic required pull request reviews. GitHub
accepts a direct write under it from an actor on its bypass list, and the
workflow doesn't read that list. So it attempts the fast-forward, or the
fallback below, and GitHub decides. A failed write fails the run with a
diagnosis. It names the requirement as the likely cause, unless GitHub's
response names a missing `workflows` permission: then the diagnosis names that
instead ([#671](https://github.com/nolte/gh-plumbing/issues/671)). If the requirement is the cause,
add the token's actor to the bypass list, relax the requirement, or stop
refreshing the branch. The diagnosis also quotes the response, because a merge
conflict, a moved target or a network error fails the write as well. When the
workflow read no such requirement, the diagnosis names what it couldn't read
as a possible cause.

When the target has diverged, read its protection and pick the fallback from it:

- **merge commits permitted** → the `/merges` API. Preferred when both work,
  because it adds to the branch instead of rewriting it.
- **merge forbidden, force push permitted** → force-with-lease push of the
  release tag, the strategy this record originally chose. Only when the
  classic protection and the rulesets were both read: a reset discards
  history, so it never runs on an unknown.
- **classic protection unreadable, rulesets readable and without a
  linear-history rule** → the `/merges` API all the same. The merge only adds
  to the branch, and GitHub enforces linear history on the server, so the
  worst case is a rejected merge. Its error names the unreadable protection
  as the likely cause.
- **otherwise** → refuse without writing, with a diagnosis naming the rule or
  the unreadable endpoint that blocked it, and fail the run. Unreadable
  rulesets leave only the fast-forward.

The step consults both mechanisms. Classic branch protection and rulesets work
independently, and either can forbid either operation. An unreadable endpoint
counts as unknown, never as permissive: assuming "unprotected" from a
failed read is the mistake [#421](https://github.com/nolte/gh-plumbing/issues/421)
found in the branch-protection audit. A read counts as successful by the exit
status of `gh api`, because on an HTTP error `gh` prints the error body to
standard output ([#524](https://github.com/nolte/gh-plumbing/issues/524)).
The ruleset rules are read across all pages. A page that isn't a list makes the
whole read unknown ([#525](https://github.com/nolte/gh-plumbing/issues/525)).

A branch protected by rulesets alone has no classic protection, and the step
learns that from the branch response: it reports `protected: true`, because a
ruleset applies, and `protection.enabled: false`
([#540](https://github.com/nolte/gh-plumbing/issues/540)). Only the JSON
boolean `false` counts. A missing field, `null` or any other value falls
through to the protection endpoint, as before. Classic protection therefore
stays unreadable only where it exists and the token lacks
`administration: read`.

If that field were ever wrong, the step would pick a write the classic
protection might forbid. For most tokens GitHub rejects such a write on the
server, and the run fails: a rejected push through the refusal step, which
reports the refresh as not confirmed, a rejected merge through the refresh
step's own error. A token whose actor may bypass the protection is the
exception, such as an admin token while the protection doesn't apply to
administrators, or an actor on a bypass allowance. GitHub may accept from it a
write the protection forbids others. Before this revision, an admin token read
the protection endpoint and the step honoured what it read, and a token that
couldn't read it never reset.

### What each read needs and how it was established

| Read | Permission | Evidence |
|---|---|---|
| `GET /repos/{owner}/{repo}/branches/{branch}`, including `protection.enabled` | "Contents" repository permission (read), per GitHub's REST docs "Get a branch"; none for a public repository | Measured 2026-12-11 without a token: `nolte/vale-style` `develop`, rulesets only, reports `protected: true` and `protection.enabled: false`; `nolte/gh-plumbing` `master` and `develop`, classic protection, report `protected: true` and `protection.enabled: true`. Measured 2026-12-11 across 66 protected branches in 38 public repositories of one account: the 59 with classic protection all report `enabled: true`, 27 of them without required status checks; the 7 protected by rulesets alone all report `enabled: false`, and `/protection` answers 404 for each. **Not measured:** private repositories, including with a token that holds contents read only; organisation repositories; classic rules with a wildcard pattern; GitHub Enterprise Server. |
| `GET /repos/{owner}/{repo}/branches/{branch}/protection` | "Administration" repository permission (read), per GitHub's REST docs "Get branch protection" | Measured 2026-12-11 on `nolte/vale-style` `develop`, rulesets only: 404 "Branch not protected" for an admin, 401 without a token. |
| `GET /repos/{owner}/{repo}/rules/branches/{branch}` | "Metadata" repository permission (read), per GitHub's REST docs "Get rules for a branch"; none for a public repository | Measured 2026-12-11 on `nolte/vale-style` `develop`: 200 without a token. |

## Alternatives considered

**Exempt the release App from the ruleset.** Rejected in the original decision,
and still rejected as the *only* answer—it hollows out a rule the consumer
chose, and every repository needs the same exemption. It remains the right
operator action for a specific target, and the refusal message says so. Since
#525 the workflow attempts the write under a pull-request requirement, so such
an exemption takes effect.

**Read the bypass actors before the write.** Rejected in #525. GitHub returns
a ruleset's `bypass_actors` only to a caller with write access to that
ruleset. The same response carries `current_user_can_bypass`, with the values
`always`, `pull_requests_only`, `never` or `exempt`. Whether that field gives
a usable answer for `GITHUB_TOKEN` or an App installation token wasn't
verified. Attempting the write needs neither: GitHub applies its own rules,
and a failed write still fails the run with a diagnosis.

**Document that consumers must not apply a linear-history ruleset.** Rejected.
It moves a constraint onto the consumer instead of repairing the shared tool.

**Retire the cascade and point consumers at the release tag.** Considered in
[#414](https://github.com/nolte/gh-plumbing/issues/414) and not chosen here. It
removes the whole class of failure rather than routing around it, but it changes
what `master` means portfolio-wide, which is a larger decision than the one this
record governs.

**Fast-forward only.** Rejected. It works only if the presentation branch never
diverges, and this repository's `master` already carries synthetic merge commits
that `develop` never had. The #524 revision makes the fast-forward the first
choice, not the only one: a diverged target still falls back to the merge or
the reset, so this rejection stands.

## Consequences

The failure is now loud. A target the workflow can't write to fails the run and
names the blocking rule. Before, it left a stale presentation branch behind a
green release—the state `v2.0.0` and `v2.0.1` both reached, unnoticed for six
weeks.

Under a pull-request requirement, a run without a bypass makes one rejected
write attempt before it fails. Nothing is written. With a bypass, the branch
moves. A re-run of an older tag's release doesn't move the branch and stays
green.

Consumers whose presentation branch permits merge commits stop seeing a history
rewrite at each release. They get a merge commit again, as before #404. Only the
branches that forbid merges keep the rewrite.

A caller that passes only `GITHUB_TOKEN` usually can't read classic branch
protection, because that endpoint needs `administration: read`. The portfolio
App token can't read it either: the App holds no `administration` permission on
purpose, see the [setup](../portfolio-app/setup.md). That concerns only a target
that has classic protection: a target protected by rulesets alone is recognised
from the branch response as having none. For a target that can still
fast-forward, it doesn't matter either. For a diverged target whose classic
protection the run can't read, it attempts the merge when the readable rulesets
require no linear history, and never resets. When GitHub rejects that merge, or
a ruleset requires linear history, the run fails and names the likely cause and
what the caller can do about it. A target brought back onto the release history
fast-forwards again, unless a requirement forbids direct writes to it.

A release that adds or changes a file under `.github/workflows/` moves by push
only with a token that holds the App's `workflows` permission
([#671](https://github.com/nolte/gh-plumbing/issues/671)). A caller that passes only
`GITHUB_TOKEN` can't push such a release: that token can never hold the
permission. The App holds it since 2026-12-29, and every other reusable that
mints the App token requests a fixed set without it, see the
[setup](../portfolio-app/setup.md). The merge path moved workflow files without
the permission in one measured run. Whether that holds in general isn't
established.

A target refreshed by a merge stays diverged: the merge commit never reaches
`develop`, so every later release takes the merge path again. Refusing the
unverified merge would therefore fail every release of such a consumer, which
is why the workflow attempts it.

Dropping `devmasx/merge-branch` survives the revision: the merge path calls the
`/merges` API directly, so the third-party action stays out of a step that holds
`contents: write` on a protected branch.

Anyone holding local commits on a presentation branch still needs to move them
before a release. The docs describe that branch as automatically refreshed and
not a place to commit to, and the reset path still rewrites it.

## Superseded decision (2026-08-01)

Kept because its reasoning still explains why a merge alone isn't enough
either—a linear-history ruleset rejects the `/merges` call outright:

> Replace the merge with a force-with-lease push of the release tag onto the
> target branch. The lease value comes from reading the target ref immediately
> before the push, so a concurrent update aborts instead of losing data.

Its stated consequences held only for a target that permits force pushes. There,
the presentation branch becomes an exact mirror of the release tag, and the
reset discards the synthetic merge commits of the old mechanism. On a target
that forbids force pushes, none of it happened. GitHub refused the push and the
branch stayed where it was.
