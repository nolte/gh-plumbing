# Getting started

`gh-plumbing` exposes three integration surfaces. Pick the one that matches the change you want in your target repository.

---

## Choose your integration

<div class="grid cards" markdown>

-   :material-cog-sync: **Reusable workflow**

    ---

    Call a `reusable-*.yaml` workflow from your own `.github/workflows/*.yaml`.

    [:octicons-arrow-right-24: Workflow catalog](../workflows/index.md)

-   :material-robot: **Probot configuration**

    ---

    Extend a shared `commons-*.yml` via `_extends:` without workflow changes.

    [:octicons-arrow-right-24: Probot configuration](../probot/index.md)

-   :material-update: **Renovate preset**

    ---

    Reference the shared preset in `renovate.json` to inherit labels and base configuration.

    [:octicons-arrow-right-24: See preset](#renovate-preset)

</div>

---

## Reusable workflow

```yaml title=".github/workflows/build-static-tests.yaml"
on:
  pull_request:
  push:
    branches: [develop] # replace with your default branch

jobs:
  static:
    uses: nolte/gh-plumbing/.github/workflows/reusable-pre-commit.yaml@<full-commit-sha> # <release-tag>
```

Keep the `pull_request` trigger: without it, a pull request from a fork never reports the required check. See [Static tests](../workflows/static-tests.md).

!!! note "Reference selection"
    - Pin the 40-character commit digest of a release and name its tag in a trailing comment, as the example shows. This is the form `reusable-actionlint.yaml` accepts for a reference into another repository.
    - A bare tag such as `@vX.Y.Z` can be moved to other code after your review, so the check refuses it.
    - A branch such as `@develop` or `@master` changes under you with every merge or release. Don't reference one.

---

## Probot `_extends`

```yaml title=".github/settings.yml"
_extends: gh-plumbing:.github/commons-settings.yml

repository:
  name: my-project
  description: My project description
  topics: example, demo
```

The [Probot Settings App](https://probot.github.io/apps/settings/) resolves the `_extends:` key. Local keys override inherited values.

---

## Renovate preset

```json title="renovate.json"
{
  "extends": [
    "github>nolte/gh-plumbing//renovate-configs/common"
  ]
}
```

The preset enables pre-commit updates, the dependency dashboard, and applies the `chore` + `dependencies` labels.

### Pull request volume

The preset also bounds how many Renovate pull requests a consumer carries:

- `prConcurrentLimit: 5`: at most five Renovate pull requests open at the same time. The cap also counts Renovate branches that have no pull request yet, because the branch limit inherits the same value.
- `prHourlyLimit: 2`: at most two new pull requests per hour. This restates the default that Renovate ships.
- `groupName: "digests"` for the `digest` and `pinDigest` update types of the `github-actions` manager: every GitHub Actions digest bump lands in one grouped pull request. Container-image digest bumps stay individual pull requests, because an image rebuild can carry a security fix without a vulnerability alert.
- `github-actions (non-major)`: minor and patch updates of actions share the branch `renovate/github-actions-non-major`. Runner labels stay out, because an image change is its own decision.
- `actions` and `docker actions`: the major updates of the `actions/*` and of the `docker/*` actions each land as one group, on `renovate/major-actions` and `renovate/major-docker-actions`. A breaking major holds its whole group until it's fixed or split out.
- `python tooling (non-major)`: minor and patch updates of every PyPI dependency, whichever manager reads it (requirements files, `pyproject.toml`, `Pipfile`, inline pip pins), share `renovate/python-tooling-non-major`. Major updates stay individual pull requests, the MkDocs stack below excepted, and `pre-commit` keeps its own group.
- `mkdocs`: every update of the MkDocs stack, majors included, shares `renovate/mkdocs`: `mkdocs`, its `mkdocs-*` and `mkdocstrings` plugins and themes, `pymdown-extensions`, `Markdown` and `Pygments`. These packages require each other across update types, so a minor of one can need a major of another, and the docs build tests them as one ([#607](https://github.com/nolte/gh-plumbing/pull/607), [#365](https://github.com/nolte/gh-plumbing/pull/365)).
- `pre-commit hooks`: every update of the hook repositories in `.pre-commit-config.yaml`, majors included, shares `renovate/pre-commit-hooks`, and so do the `additional_dependencies` of a hook that sets `language: python`, `node` or `golang`. The hooks are lint tooling that one lint job runs together, so a breaking major fails only that job and holds the group until it's fixed or split out.
- `npm (non-major)`: minor and patch updates of everything the `npm` manager reads share `renovate/npm-non-major`: packages, `overrides` and `resolutions`, and the Node.js or package manager version in `engines`, `packageManager` or `volta`. Major updates stay individual pull requests, and a monorepo's majors stay one group.
- `tool versions (non-major)`: minor and patch updates of the pins in a `.tool-versions` file share `renovate/tool-versions-non-major`, whether the `asdf` manager reads the line or a regex manager of your own does. The language runtimes `python`, `node` and `golang` stay individual pull requests, because a runtime minor changes what the code runs on. The rule excludes exactly these three names: to keep another runtime out, such as `ruby` or `java`, add a rule of your own that resets the group for it. Major updates stay individual pull requests too.
- `terraform providers (non-major)`: minor and patch updates of the Terraform providers the `terraform` manager reads share `renovate/terraform-providers-non-major`, together with their `.terraform.lock.hcl` entries. Modules and major updates stay individual pull requests.
- `terraform`: every pin of the Terraform CLI moves together on `renovate/terraform`: `required_version` in a `terraform` block, the `terraform` line of `.tool-versions`, a `.terraform-version` file, and a version that a regex manager reads from the `hashicorp/terraform` releases. A major goes to `renovate/major-terraform`. The `hashicorp/terraform` container image stays its own pull request.
- `vale`: every update of the Vale toolchain, majors included, shares `renovate/vale`: the Vale binary pinned as `vale-cli/vale`, the `nolte/vale-style` rules, and the Microsoft and RedHat style packages where a regex manager of your own reads their release URL. The group takes release pins only, so a Vale hook in `.pre-commit-config.yaml` stays in `pre-commit hooks`. All of them change which alerts the spelling check raises, so one lint run covers them. The Vale binary stays off automerge, so the group doesn't merge automatically while it contains the binary.
- `nolte/gh-plumbing` is the exception: its updates never join any of these groups and carry `automerge: false`, so every pin, digest, or version bump of a gh-plumbing reference arrives as its own pull request for a human to acknowledge, as `spec/project/workflow-health/` requires. The rule sits after the group rules in the preset. Keep any consumer rule that groups or automerges GitHub Actions from matching `nolte/gh-plumbing`, because consumer rules win over the preset.

The reason: under branch protection with `strict: true`, every merge re-queues the full workflow fan-out of every open Renovate branch, so fewer open branches is the lever ([#439](https://github.com/nolte/gh-plumbing/issues/439)).

To pick another value, add the same key to your own `renovate.json`. The same works for the grouping rule, because Renovate appends consumer rules after the preset rules: to opt out, add a `packageRules` entry with the same match conditions as the group rule that sets `groupName` and `groupSlug` to `null`. A rule of your own that sets `groupName` for the same updates replaces the group of the preset, and Renovate derives the branch name from your name. Set `groupSlug` as well only when the name is a template, because Renovate then builds the slug from the template text. Such a rule doesn't reset `separateMajorMinor: false`, which the `mkdocs`, `pre-commit hooks` and `vale` rules set: to get the majors of your own group back on a `major-` branch, add `separateMajorMinor: true` to it. Renovate merges a grouped pull request automatically only when every update in it carries `automerge: true`.

```json title="renovate.json"
{
  "extends": [
    "github>nolte/gh-plumbing//renovate-configs/common"
  ],
  "prConcurrentLimit": 10,
  "packageRules": [
    {
      "matchManagers": ["github-actions"],
      "matchUpdateTypes": ["digest", "pinDigest"],
      "groupName": null,
      "groupSlug": null
    }
  ]
}
```

!!! note "What the limits don't touch"
    - Vulnerability-alert pull requests ignore both limits, and Renovate never groups them, so a security fix never waits.
    - A lower cap doesn't close pull requests that are already open. The cap takes effect as they merge or close.
    - A consumer pinned to `#vX.Y.Z` receives these defaults with its next pin bump.

### Inline pip pins in workflows

The preset also tracks Python packages that a workflow installs with an exact pin, such as `pip install pytest==9.1.1` in a `run:` step or an input value. No built-in Renovate manager reads these lines, and a reusable workflow can't read a requirements file from its own repository, so the pin has to stay inline ([#467](https://github.com/nolte/gh-plumbing/issues/467)).

- Scope: files under `.github/workflows/`. Only exact `==` pins match. Ranges, extras, and `-r` requirement files stay out.
- Versions: Renovate reads them from PyPI. Minor and patch bumps join the `python tooling (non-major)` group; a major bump arrives as its own pull request, within the pull request volume limits.
- `pre-commit` forms one group across managers: a pin in a requirements file and a pin in a workflow move together on the branch `renovate/pre-commit`, so the two never drift apart.

To opt out, disable the dependency type the manager sets:

```json title="renovate.json"
{
  "extends": [
    "github>nolte/gh-plumbing//renovate-configs/common"
  ],
  "packageRules": [
    {
      "matchDepTypes": ["workflow-pip-pin"],
      "enabled": false
    }
  ]
}
```

### Vale binary in `.vale-version`

The preset bumps `VALE_VERSION` in a `.vale-version` file, the pin that `actions/setup-vale` reads ([#488](https://github.com/nolte/gh-plumbing/issues/488)). Renovate reads the versions from the `vale-cli/vale` releases on GitHub.

A repository needs this file only to pin another Vale than `gh-plumbing` does. Without the file and without the `version` and `sha256` inputs, the action reads the `.vale-version` that ships with it, at the commit the repository pins the action to ([#631](https://github.com/nolte/gh-plumbing/issues/631)). The new Vale then arrives with the `gh-plumbing` bump, and the following steps don't apply. The action's `pin-source` output names the source it read. "Without the file" means the workspace when the action runs: a repository that keeps its own file checks it out to the workspace root before the action, or sets `version-file`.

- Renovate can't recompute the checksum in the same file, so the preset keeps these bumps off automerge.
- Before merging, replace the `VALE_SHA256` line with the `Linux_64-bit` line of the new release's checksum file. Until then the action refuses the file.
- Renovate doesn't bump a `vale` line in `.tool-versions`. Set it to the same version by hand.

The [README](https://github.com/nolte/gh-plumbing#actions) describes the file format and the action.
