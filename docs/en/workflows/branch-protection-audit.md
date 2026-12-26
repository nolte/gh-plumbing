# Branch-protection audit

Compares the branch protection a repository **declares** in `.github/settings.yml` against what GitHub **enforces**, and fails when the two disagree.

The fault it looks for is invisible by design. A declaration lands in the file, the Probot Settings App reports nothing, and the protection never applies. Nobody notices until a merge that should have been blocked goes through.

---

## Why a script rather than a settings check

Enforcement comes from **two independent mechanisms**, and the union of both gates a merge:

| Mechanism | Endpoint | Written by |
|---|---|---|
| classic branch protection | `/branches/{branch}/protection` | the Probot Settings App, from `.github/settings.yml` |
| repository and organisation rulesets | `/rules/branches/{branch}` | not the Settings App |

Reading only the first reports a branch as unprotected while a ruleset enforces it. The audit reads both.

---

## Usage

```yaml title=".github/workflows/portfolio-branch-protection-audit.yml"
on:
  schedule:
    - cron: "0 6 * * 1"
  workflow_dispatch:

permissions:
  contents: read

jobs:
  audit:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-branch-protection-audit.yaml@<full-commit-sha> # <release-tag>
    with:
      repos: ""
      branch: develop
      app-id: ${{ vars.PORTFOLIO_APP_ID }}
    secrets:
      token: ${{ secrets.GITHUB_TOKEN }}
      app-private-key: ${{ secrets.PORTFOLIO_APP_PRIVATE_KEY }}
```

| Input | Default | Effect |
|---|---|---|
| `repos` | `""` | Space-separated `owner/name` list. Empty surveys every non-archived, non-fork repository of the owner. |
| `branch` | `develop` | The branch whose protection the audit compares. |
| `app-id` | `""` | Numeric App ID. Set it to read across a portfolio, which a plain `GITHUB_TOKEN` can't do. |

!!! tip "Run it on a schedule, not on a pull request"
    The fault is drift over time. Protection that applied once can stop applying, and no commit marks the moment it does. Weekly is enough, and a daily run teaches the reader to ignore it.

---

## Reading the verdict

| Status | Meaning |
|---|---|
| `ok` | Everything declared is enforced, by either mechanism. |
| `drift` | A declared context is enforced by neither. This is the finding the audit exists for. |
| `unprotected` | Contexts are declared and nothing enforces anything. |
| `unparsable` | The repository's `.github/settings.yml` can't be decoded, isn't valid YAML, or parses into something other than a settings mapping, such as a list, a branch entry that isn't a mapping, a `contexts` or `checks` value that isn't a list, or an empty context name. The same holds for a file that's empty or holds only comments, and for one the API sends no content for, which it does for a file over 1 MB. What the repository declares is unknown, or nothing the audit can compare. The report quotes nothing from the file. |
| `unreadable` | At least one endpoint refused the read, so part of the answer is unknown. A repository that answers not found (404) is `unreadable` too: GitHub answers that way for a private repository the token can't reach. The run reports it with a warning and doesn't fail on it. |
| `no-settings` | The repository has no `.github/settings.yml`. The audit reads the repository itself to confirm that it exists for the token. |

A declaration names its contexts under `required_status_checks`, as `contexts` or as `checks`. The audit reads both and counts a context named more than once as one, on the declared and on the enforced side.

`unreadable` isn't `unprotected`. A refused read tells you nothing about the branch, and reporting it as unprotected would send somebody to "fix" a repository that's correctly configured.

!!! warning "The portfolio App can't read classic protection"
    Reading classic branch protection requires `administration: read`. The ruleset endpoint doesn't. The portfolio App holds no `administration` permission on purpose, see the [setup](../portfolio-app/setup.md). With its token the classic half stays unknown. A repository whose declared contexts a ruleset doesn't cover is then `unreadable`, with the ruleset contexts counted. See [issue #387](https://github.com/nolte/gh-plumbing/issues/387).

    `unreadable` doesn't fail the run. The summary counts it apart from the failures, and the run prints a warning with the count. The run still fails when a repository is `drift`, `unprotected` or `unparsable`, and when no surveyed repository's `.github/settings.yml` was read, since such a run audits nothing. A file the token was refused counts as unread, and so do an `unparsable` one and the file of a repository that answers not found; a missing file in a repository the token reads (`no-settings`) counts as read. It also fails when the API rate limit is hit, a request gets no answer for 30 seconds or loses its connection, a request path isn't a valid URL, the API answers with an unexpected status, a response isn't JSON or is nested too deeply to decode, a ruleset read returns something that isn't a list or a rule the audit can't read, a classic protection read returns something other than a protection mapping, the owner's repository listing is refused, answers nothing or isn't a list of repositories, the read of a repository without a settings file returns something other than a repository, a list read holds more than 100 full pages, or the commons file is missing, empty, comes without content, can't be read with the token, isn't valid YAML or isn't a settings mapping. The script's `--exit-zero` flag, meant for a one-off survey, silences the failing statuses, but none of the other reasons. See [issue #490](https://github.com/nolte/gh-plumbing/issues/490).

---

## Central configuration

```yaml title=".github/workflows/reusable-branch-protection-audit.yaml"
{%
   include "../../../.github/workflows/reusable-branch-protection-audit.yaml"
%}
```
