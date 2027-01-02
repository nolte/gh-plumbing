# Release

Release handling spans four workflows and one Probot configuration.

- **`reusable-release-drafter.yml`** maintains the draft release with a generated changelog as PRs land.
- **`reusable-release-drafter-autolabel.yml`** applies the type label from each pull request's title and removes the type labels the title no longer implies, so the changelog files it under one category.
- **`reusable-release-publish.yml`** promotes the open draft to a published release for a given tag, with an optional dry-run validation gate.
- **`reusable-release-cd-refresh-master.yml`** points the presentation branch at the published release tag, so it always tracks the latest release. It fast-forwards the branch first: a plain push, with no force and no merge commit, whenever the branch is an ancestor of the release commit. That works under linear history and under a ban on force pushes. A pull-request requirement, a `pull_request` ruleset rule or classic required reviews, doesn't stop the attempt: GitHub accepts the push when the token's actor may bypass the requirement, and a failed push fails the run with a diagnosis that names it as the likely cause. A branch that already contains the release commit, as on a re-run of an older tag, isn't moved. Only when the branch has diverged does it read the target's protection: a merge commit where merge commits are allowed, or where only the classic protection is unreadable and no ruleset requires linear history; else a force-with-lease reset where it read that force pushes are allowed; else a loud refusal with a diagnosis. It never resets on protection it can't read, and it reads the ruleset rules across all pages. A branch refreshed by a merge stays diverged, so later releases merge again. See [ADR-001](../decisions/adr-001-presentation-branch-reset.md).
- **`_extends: gh-plumbing:.github/commons-release-drafter-v8.yml`** provides shared release-drafter categorization. It needs release-drafter v8. A caller whose pin still runs v6 changes its pin and this pointer together, see [Upgrading to release-drafter v8](#upgrading-to-release-drafter-v8).

---

## Draft releases

### Workflow

```yaml title=".github/workflows/release-drafter.yml"
on:
  push:
    branches:
      - develop

jobs:
  update_release_draft:
    uses: nolte/gh-plumbing/.github/workflows/reusable-release-drafter.yml@<full-commit-sha> # <release-tag>
    secrets:
      token: ${{ secrets.GITHUB_TOKEN }}
```

A repository without a published release needs a comparison baseline. release-drafter v8 lists the changes since the last published release, and without one it writes `* No changes` and logs `A previous (published) release is required to find changes`. Pass `from` with a ref to compare against, usually the root commit (`git rev-list --max-parents=0 HEAD`):

```yaml title=".github/workflows/release-drafter.yml"
    uses: nolte/gh-plumbing/.github/workflows/reusable-release-drafter.yml@<full-commit-sha> # <release-tag>
    with:
      from: <root commit SHA>
```

The reusable passes `from` to release-drafter only while every release of the repository is a draft or a prerelease, or there is none. After the first full release it ignores the input, and the last release is the baseline again, so you can leave the line in place. The check looks at the releases only, not at your release-drafter configuration: a repository that sets `include-pre-releases`, `prerelease`, `filter-by-commitish`, or `tag-prefix` may have release-drafter select its last release differently, and then `from` is passed or dropped at the wrong time.

After each update, the workflow checks the draft notes with the same pinned
Vale that the publish gate uses, at error level. It only warns: a finding
shows up as an annotation on the release-drafter run, with the
`gh release edit` command to fix the draft, and never fails the run. The
publish gate still refuses notes with Vale errors, so fix them before you
dispatch the publish. A repository without a `.vale.ini` in its root skips
the check.

### Probot

```yaml title=".github/release-drafter.yml"
_extends: gh-plumbing:.github/commons-release-drafter-v8.yml
```

This is the only shared release-drafter configuration, and it needs release-drafter v8. The reusable workflows run v8 from gh-plumbing `v3.0.0` on. If your pin is older, see [Upgrading to release-drafter v8](#upgrading-to-release-drafter-v8).

!!! warning "Your own `categories` replace the shared list"
    The shared `categories` list holds more than the changelog headings: it also keeps pull requests labeled `release` or `experimental` out of the notes, and it sets the version. If your `.github/release-drafter.yml` has its own `categories`, they replace the whole list. Without such rules of your own, those pull requests appear in the notes, and every release is a patch, even one with a `breaking-change` label. To add categories and keep the shared ones, use the long form of `_extends`:

    ```yaml title=".github/release-drafter.yml"
    _extends:
      from: gh-plumbing:.github/commons-release-drafter-v8.yml
      strategy:
        categories: append

    categories:
      - title: ⚡ Performance
        when:
          labels:
            - "performance"
    ```

!!! warning "Deprecated keys in your own file"
    Next to the shared list, `exclude-labels`, `exclude-paths`, or a `version-resolver.default` other than `patch` fails the Release Drafter run, because the list already has a category for that job. Labels under `version-resolver.major`, `version-resolver.minor`, or `version-resolver.patch` don't replace the shared version rules, they add to them. Write such rules as `categories` with `type: pre-exclude` or `type: version-resolver` instead. The shared configuration sets no deprecated key, so a deprecation warning in the log points at your own file.

!!! tip "Categorization"
    Release-drafter buckets PRs by label. [commons-settings](../probot/settings.md) declares the shared label palette, and [boring-cyborg](../probot/labelling.md) applies the labels to each PR.

### Type labels on pull requests

The categories match *type* labels only: `feat`, `fix`, `chore`, `docs`. The `autolabeler:` block in the shared configuration derives that label from the Conventional-Commits title. release-drafter runs it only on pull-request events, never on the push that updates the draft. Without the workflow below, a pull request merged without a hand-applied type label lands under no category. A `!` before the colon, as in `feat!:`, adds `breaking-change` as well, which raises the major version.

release-drafter only adds labels unless its configuration sets `sync-labels: true`, which the shared configuration doesn't. When a title changes type, for example from `feat:` to `fix:`, the old label would stay and the changelog would list the pull request twice. So once release-drafter has run, the reusable removes every other type label from the pull request. A title that implies no type label, such as `refactor:`, `ci:`, or free text, removes nothing, so a label set by hand stays. Other labels, such as `documentation`, `release`, or `experimental`, are never removed. If the pull request lacks the label its title implies, the step logs that and removes nothing. That's the normal case for a repository whose own release-drafter configuration uses other label names. A repository whose configuration assigns `feat`, `fix`, `chore`, or `docs` by file path or branch loses that label when the title implies a different one and the pull request carries it. Removing a label needs no extra permission: `pull-requests: write` covers it.

```yaml title=".github/workflows/release-drafter-autolabel.yml"
on:
  pull_request_target:
    types: [opened, reopened, edited]

permissions:
  contents: read

jobs:
  autolabel:
    permissions:
      contents: read
      pull-requests: write
    uses: nolte/gh-plumbing/.github/workflows/reusable-release-drafter-autolabel.yml@<full-commit-sha> # <release-tag>
    secrets:
      token: ${{ secrets.GITHUB_TOKEN }}
```

!!! warning "Why `pull_request_target`"
    Under `pull_request`, a fork pull request gets a read-only token and the label write fails. The reusable checks out nothing and reads only metadata, such as the title and branch name. No code from the pull request runs with the write token. Don't add a checkout of the pull request head to it.

!!! tip "Without an event policy: `pull_request`"
    GitHub blocks `pull_request_target` in public repositories that have no Actions event policy for it. A repository whose pull requests come from its own branches can use `pull_request` instead and skip forks:

    ```yaml
    on:
      pull_request:
        types: [opened, reopened, edited]

    jobs:
      autolabel:
        if: github.event.pull_request.head.repo.full_name == github.repository
    ```

    Everything else stays as shown earlier. A pull request from a fork then needs its type label by hand.

!!! note "Area labels aren't categories"
    boring-cyborg labels such as `documentation` or `cicd` describe *where* a pull request changed something. A category that matched one listed the pull request a second time, next to its type. A pre-commit hook in gh-plumbing refuses that combination in the shared configuration. It also refuses label patterns such as `*`, keys that release-drafter v8 deprecates, and a second shared release-drafter file.

### Upgrading to release-drafter v8

From gh-plumbing `v3.0.0` on, `reusable-release-drafter.yml` and `reusable-release-drafter-autolabel.yml` run release-drafter v8 ([#625](https://github.com/nolte/gh-plumbing/issues/625)). Up to `v2.4.0` they run v6 or older. The shared configuration works with v8 only: v6 doesn't know its change variables, such as `$CHANGE_TITLE`, and prints them as plain text. The earlier file for v6, `commons-release-drafter.yml`, no longer exists.

Your pin decides which release-drafter version runs. The shared configuration doesn't follow that pin: release-drafter reads it from the default branch of gh-plumbing. An old pin therefore doesn't keep the old file. Change both in the same pull request:

1. Raise the pin of `reusable-release-drafter.yml` and `reusable-release-drafter-autolabel.yml` to `v3.0.0` or later.
2. Point `.github/release-drafter.yml` at the shared file:

    ```yaml title=".github/release-drafter.yml"
    _extends: gh-plumbing:.github/commons-release-drafter-v8.yml
    ```

!!! warning "Change the pin and the pointer together"
    With the new pin and the old pointer, both workflows fail with `Repo load failed. Config file not found with error 404. (target: nolte/gh-plumbing:.github/commons-release-drafter.yml)`. The new pointer doesn't help under the old pin either, because v6 can't use the shared file.

    A caller that changes neither still points at the deleted file. How a v6 run reacts to that is untested, so don't rely on its draft until you have upgraded.

!!! note "Templates of your own"
    A repository that overrides `change-template`, `pr-template`, or `commit-template` in its own `.github/release-drafter.yml` uses the `$CHANGE_*` names under v8, for example `$CHANGE_TITLE` instead of `$TITLE`. An old name in `change-template` fails the run with `'change-template' uses variables removed from change-entry templates`.

!!! note "Extending a file in the same repository"
    Under v8, release-drafter resolves a relative `_extends` target in the same repository and ref starting from the folder of the extending file. A target in another repository still starts at that repository's root, so the pointer in the preceding steps needs no change. A repository that extends a file of its own writes a leading `/`, which starts at the repository root: `/.github/<file>`. This repository itself uses `gh-plumbing:/.github/commons-release-drafter-v8.yml`.

!!! note "Where v8 reads your configuration"
    Under v8, release-drafter reads the repository's own `.github/release-drafter.yml` from the ref the workflow runs for. Under v6, it always came from the default branch. For a push to the default branch, and for `pull_request_target` on a pull request against the default branch, both are the same ref.

The workflow files need no other change. Under v8, the action takes its token from an input, and both reusable workflows pass it. `secrets.token`, `app-id`, and the `permissions:` of the calling job stay as they are.

---

## Publish a release

```yaml title=".github/workflows/release-publish.yml"
on:
  workflow_dispatch:
    inputs:
      tag:
        description: "Tag to publish (must match an open release-drafter draft)."
        required: true
        type: string
      dry_run:
        description: "Validate without flipping draft=false."
        required: false
        type: boolean
        default: false

jobs:
  publish:
    uses: nolte/gh-plumbing/.github/workflows/reusable-release-publish.yml@<full-commit-sha> # <release-tag>
    with:
      tag: ${{ inputs.tag }}
      dry_run: ${{ inputs.dry_run }}
    secrets:
      token: ${{ secrets.GITHUB_TOKEN }}
```

!!! note "Tag must match an existing draft"
    `tag` must match the tag on an existing release-drafter draft. There is no
    "newest wins" heuristic—if no draft exists for the given tag the workflow
    fails fast. Run the draft workflow on `develop` first.

!!! tip "Attach a built archive before publish"
    To ship a Task-built archive with build provenance, run
    [`reusable-release-archive.yml`](release-archive.md) ahead of this workflow
    and order the publish job after it with `needs:`. Pass the archive's
    `target-sha` output as `expected-target-sha`. The workflow then refuses to
    publish when the draft target is no longer the commit the archive came
    from. It also refuses the input together with `auto-align: true`.

    | Input | Default | Effect |
    | --- | --- | --- |
    | `expected-target-sha` | empty | Full commit SHA the draft target must equal; the workflow pins the target to it before publishing |

!!! tip "Dry run"
    Set `dry_run: true` to run every validation gate without flipping the
    draft to a published release. Useful for verifying the publish path
    before the actual release.

!!! warning "Publishing refuses when the cascade can't run"
    Before the flip, the workflow checks that
    `release-cd-refresh-master.yml` exists and is active. A release published
    into a dead cascade leaves the presentation branch stale behind a green
    run, which is how `v2.0.0` went unnoticed here for six weeks.

    A repository that deliberately keeps no presentation branch sets
    `require-cascade: false`. The gate still refuses when the workflow exists
    and is switched off, because a cascade that's present and disabled is a
    different fact from one nobody wanted.

    | Input | Default | Effect |
    | --- | --- | --- |
    | `require-cascade` | `true` | Require the cascade workflow to exist and be active before publishing |

---

## Refresh `master` on release

```yaml title=".github/workflows/release-cd-refresh-master.yml"
on:
  release:
    types: [published]

jobs:
  refresh_presentation_branch:
    uses: nolte/gh-plumbing/.github/workflows/reusable-release-cd-refresh-master.yml@<full-commit-sha> # <release-tag>
    secrets:
      token: ${{ secrets.GITHUB_TOKEN }}
```

!!! note "`GITHUB_TOKEN` and a diverged target"
    `GITHUB_TOKEN` usually can't read classic branch protection, so the workflow
    treats it as unknown. The portfolio App token can't read it either: the App
    holds no `administration` permission on purpose, see the
    [setup](../portfolio-app/setup.md). That concerns only a target that has
    classic protection. A target protected by rulesets alone reports
    `protection.enabled: false` in its branch response, and the workflow reads
    that as no classic protection. A fast-forward still succeeds. On a diverged
    target whose classic protection it can't read, the workflow attempts a merge
    when no ruleset requires linear history, and never resets. If GitHub rejects
    the merge, or a ruleset requires linear history, the run fails and names the
    likely cause and what the caller can do about it. A target brought back onto
    the release history fast-forwards again, unless a requirement forbids direct
    writes to it.

!!! warning "Direct commits to master"
    Don't commit to `master` directly. A commit there diverges the branch from the next release, so that refresh can't fast-forward it: the workflow then merges, resets and discards the commit, or refuses, depending on the branch's protection. Until then, a re-run of the current release leaves the branch where it is.

---

## Central configuration

=== "Release drafter workflow"

    ```yaml
    {%
       include "../../../.github/workflows/reusable-release-drafter.yml"
    %}
    ```

=== "Release publish workflow"

    ```yaml
    {%
       include "../../../.github/workflows/reusable-release-publish.yml"
    %}
    ```

=== "Refresh master workflow"

    ```yaml
    {%
       include "../../../.github/workflows/reusable-release-cd-refresh-master.yml"
    %}
    ```

=== "Release drafter Probot configuration"

    ```yaml
    {%
       include "../../../.github/commons-release-drafter-v8.yml"
    %}
    ```
