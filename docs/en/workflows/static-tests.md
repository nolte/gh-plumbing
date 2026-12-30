# Static tests

Runs a minimal static analysis bundle on every pull request and on every push to the default branch to give fast feedback without external services.

- [`pre-commit`](https://pre-commit.com), installed at a pinned version, runs the hooks defined in `.pre-commit-config.yaml` on all files; [`actions/cache`](https://github.com/actions/cache), pinned to a full commit SHA, caches the hook environments (see [Hook environment cache](#hook-environment-cache))

---

## Usage

```yaml title=".github/workflows/build-static-tests.yaml"
on:
  pull_request:
  push:
    branches: [develop] # replace with your default branch

jobs:
  static:
    uses: nolte/gh-plumbing/.github/workflows/reusable-pre-commit.yaml@<full-commit-sha> # <release-tag>
```

!!! tip "Required status check"
    Combine the workflow with a branch-protection rule that requires the `static / Static CI Tests` check—see [Settings](../probot/settings.md).

!!! warning "Fork pull requests need the `pull_request` trigger"
    A fork never pushes to the base repository. With a push-only trigger the required check never reports on a pull request from a fork, so that pull request stays blocked. `pull_request_target` isn't an alternative. By default it checks out the base branch, so the required check passes without testing the pull request's changes. Checking out the pull request's head instead runs the fork's code with the base repository's write token and secrets. On a fork pull request `reusable-trivy.yaml` skips uploading its scan report to the Security tab, because the token there has read-only access.

---

## Fork guard

Required checks such as `static / Static CI Tests` run on `pull_request`, and GitHub runs a `pull_request` workflow from the pull request's merge commit. On a fork pull request, the workflow files and the scripts they call come from the fork. A fork can therefore edit them until every job passes. A required context names only the app and the check, so a check the fork defines satisfies it.

`reusable-fork-guard.yaml` is the check a fork can't rewrite. Call it from a `pull_request_target` workflow and require its context next to the others:

```yaml title=".github/workflows/fork-guard.yaml"
on:
  pull_request_target:
    types: [opened, synchronize, reopened, edited]

permissions:
  contents: read

jobs:
  fork-guard:
    permissions:
      contents: read
      statuses: write
    uses: nolte/gh-plumbing/.github/workflows/reusable-fork-guard.yaml@<full-commit-sha> # <release-tag>
```

The workflow posts its verdict as the commit status `fork-guard`, and that status is the context to require. The check fails when the pull request comes from a fork and adds, changes, removes, or renames a protected path. By default those are `.github/*`, `scripts/*`, `actions/*`, the Taskfile and `taskfiles/*`, `.pre-commit-config.yaml`, any `requirements*.txt`, the pytest and coverage configuration files, and `mkdocs.yml`. Pass `protected-paths` to replace the list. Each line is a bash pattern, and `*` also matches `/`. A pull request from a branch of the same repository passes. To land a legitimate fork change to a protected path, a maintainer re-pushes it to a branch of the repository.

!!! warning "Why `pull_request_target` is safe here"
    `pull_request_target` runs the definition from the default branch, so the pull request can't change the check or its list. The workflow checks out nothing and reads no file content. It lists the changed file names through the compare API and matches them as plain strings. Its only write scope is `statuses`, for posting the verdict. Don't add a checkout to it.

!!! warning "Require the status, not the check run"
    The job's own check run has the name `fork-guard / Protected Paths`. Don't require that name: a fork can add a workflow with a job of the same name that passes, and the same app then reports both check runs. A fork can't post a commit status, because the token of its `pull_request` run has read-only access.

!!! info "Rolling out the context"
    `pull_request_target` runs the workflow file from the base branch. Merge the workflow before, or together with, the change that makes its context required. Branch protection changes only when the settings reach the default branch, and by then the workflow is there.

---

## Hook environment cache

The workflow caches `~/.cache/pre-commit`, where pre-commit installs the hook environments. The cache key combines the runner's operating system release, the installed pre-commit version, the Python installation path, and a hash of `.pre-commit-config.yaml`. A new Ubuntu image behind `ubuntu-latest` or a new pre-commit version therefore starts a fresh cache instead of restoring environments built for another system.

Restoring and saving are separate steps. The workflow saves the cache only in a `pull_request` run, only on a cache miss, and before `pre-commit run` executes any hook. A cache saved by a pull request run is visible to that pull request only. Runs on the default branch, pushes to other branches, and `pull_request_target` runs restore at most and never save. This keeps hook code from writing hook environments into the default branch's cache, which every branch of the repository restores from.

!!! info "Fewer cache hits"
    The default branch never receives a saved cache. Runs on the default branch and the first run of each pull request install the hook environments from scratch, and the next run of the same pull request restores them. A caller that triggers the workflow only on `push` never uses the cache.

!!! warning "Residual risk"
    Hook code runs on the runner and can read the token the runner uses for the cache service. With it, hook code can still write any cache entry in the current run's scope, which on the default branch is the default branch's scope. Splitting restore and save doesn't close this path. Only running the hooks isolated from the runner, for example in a container without the runner context, does.

---

## Docker Hub rate limits

A hook declared with `language: docker_image` pulls its image on every run, and pre-commit can't cache it: that language sets `ENVIRONMENT_DIR = None` with `install_environment = no_install`, so the image stays in the Docker daemon's store and never reaches `~/.cache/pre-commit`, the only path this workflow hands to `actions/cache`.

An anonymous pull counts against a budget that belongs to the source IP address, and GitHub-hosted runners share egress addresses across the platform. The lane therefore spends a budget that every other repository on the same runner network also spends, so a rate-limit rejection can redden a required check for a reason unrelated to the diff.

Two optional parameters move the count to a per-account budget:

| Parameter | Kind | Default | Purpose |
| --- | --- | --- | --- |
| `dockerhub-username` | input | `""` | Docker Hub account name. A username isn't secret, so it travels as an input. Empty skips the login step. |
| `dockerhub-token` | secret | unset | Docker Hub personal access token for that account. It must have the "Public Repo Read-only" scope, because pre-commit hooks in the same job can read it. |

Create the token on a dedicated Docker ID used only by CI (a bot account), not a personal one, give it an expiration date, and rotate it. Hook code can read the token, so a leak then spends only that account's pull quota and exposes no identity you use elsewhere. For the same reason the workflow doesn't persist the checkout token (`persist-credentials: false`). A hook that fetches from `origin` therefore works only in a public repository, and a private consumer needs a workflow of its own.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  static:
    uses: nolte/gh-plumbing/.github/workflows/reusable-pre-commit.yaml@<full-commit-sha> # <release-tag>
    with:
      dockerhub-username: ${{ vars.DOCKERHUB_USERNAME }}
    secrets:
      dockerhub-token: ${{ secrets.DOCKERHUB_TOKEN }}
```

!!! info "Both parameters are optional"
    A caller that passes neither runs exactly as it did before they existed: the login step is skipped and the pulls stay anonymous. A repository whose `.pre-commit-config.yaml` declares no `language: docker_image` hook has nothing to gain from setting them.

!!! warning "A broken credential degrades, it doesn't fail"
    The login step carries `continue-on-error`, so an expired token, a token withheld from a fork's pull request, or a username set without a token all fall back to anonymous pulls and emit a warning annotation. Failing instead would redden the required lane on every pull request, which is worse than the rate limit the login avoids. The run log always states which mode it used.

!!! question "Why not mirror the images to GHCR?"
    Pointing the hooks at a mirror needs an `entry:` override, which decouples the image tag from the hook's `rev:`. That `rev:` is the pin the update automation watches, so the mirror would age unwatched.

---

## Workflow lint

`reusable-actionlint.yaml` runs two checks on the workflow files of the calling repository. [`actionlint`](https://github.com/rhysd/actionlint) reports invalid workflow files. The digest check then refuses every external `uses:` reference that isn't pinned to a 40-character commit digest. It runs even when `actionlint` failed, so one run shows the findings of both. The workflow needs `contents: read` only.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  actionlint:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-actionlint.yaml@<full-commit-sha> # <release-tag>
```

### Digest check

The check reads the tracked files `.github/workflows/*.yml` and `*.yaml` at the root of the repository, and every tracked file named exactly `action.yml` or `action.yaml`. It fails on a tag, a branch, or a shortened digest, for actions and reusable workflows alike, and names the file and line. `actions/*`, `github/*`, and `nolte/*` get no exemption. Local `./` references pass.

No input, `zizmor` configuration, ignore comment, or `.gitignore` entry exempts a reference. `fail_level` and `actionlint_flags` reach `actionlint` only.

To fix a finding, pin the commit the tag points to and name the tag in a trailing comment. Renovate reads the comment and updates both:

```yaml
# refused
- uses: actions/checkout@<release-tag>
# accepted
- uses: actions/checkout@<full-commit-sha> # <release-tag>
```

`git ls-remote https://github.com/actions/checkout '<release-tag>' '<release-tag>^{}'` prints the digest. If it prints two lines, take the one that ends in `^{}`.

!!! warning "What the check doesn't cover"
    The check doesn't read submodules and skips `docker://` references. It also doesn't look inside third-party actions: an action you pin by digest can itself call another action by tag. A reference with two `@` signs, such as `owner/action@<release-tag>@<full-commit-sha>`, passes, because `zizmor` reads only the text after the last one. A pull request can also change the calling workflow itself, for example its pin or the whole job.

!!! info "A file the check can't read fails the job"
    If [`zizmor`](https://docs.zizmor.sh/) can't read a workflow or action file, the job fails with `zizmor could not check the workflow and action files` instead of skipping the file. Rename or move a file named `action.yml` or `action.yaml` that isn't a GitHub action, and make every workflow file valid YAML that GitHub accepts.

!!! info "What the job needs"
    The job installs `zizmor` from PyPI at a fixed version and verifies its checksum. It needs access to PyPI and an x86_64 Linux runner, which the workflow selects itself. A PyPI outage turns the job red.

---

## Shell lint

`reusable-shellcheck.yaml` lints shell scripts with [ShellCheck](https://www.shellcheck.net/). The workflow installs one fixed ShellCheck release and verifies its checksum before running it, so the version changes only with a release of this repository. It checks every matching file, not only the files a pull request changes, and reports each finding as an annotation: an error, a warning, or a notice for the `info` and `style` levels. It needs `contents: read` only and writes nothing to the pull request.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  shellcheck:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-shellcheck.yaml@<full-commit-sha> # <release-tag>
```

| Input | Default | Purpose |
| --- | --- | --- |
| `fail_level` | `error` | Severity at which the job fails: `error`, `warning`, `info`, `any`, or `none`. The job annotates findings below it without failing. |
| `path` | `.` | Base directory to search, one per line. A path that doesn't exist fails the job. |
| `pattern` | `*.sh` | File name pattern of the scripts, one per line. |
| `exclude` | `*/.git/*` | Path pattern to leave out, one per line. A value replaces the default. |
| `check_all_files_with_shebangs` | `false` | Also lint every file whose first line names `sh`, `bash`, `dash`, or `ksh` as its interpreter, whatever the file's name. |
| `shellcheck_flags` | `--external-sources` | Flags for ShellCheck, split on spaces and line ends. The workflow sets the output format itself. |

The job passes when no file matches. A repository without shell scripts can therefore call the workflow before it has any.

The workflow delivers no artifact, so the same call works as a gate in a release path. Put it in front of the publishing job with `needs:`, and a finding at or above `fail_level` stops the publication:

```yaml title=".github/workflows/release-publish.yml"
jobs:
  shellcheck:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-shellcheck.yaml@<full-commit-sha> # <release-tag>
  publish:
    needs: shellcheck
    permissions:
      contents: write
    uses: nolte/gh-plumbing/.github/workflows/reusable-release-publish.yml@<full-commit-sha> # <release-tag>
```

!!! info "Scripts in workflow files"
    The workflow reads script files only. `reusable-actionlint.yaml` covers the shell in the `run:` blocks of workflow files.

---

## Security scan

`reusable-trivy.yaml` scans the files of the calling repository with [Trivy](https://trivy.dev/) for vulnerable dependencies and committed secrets, and uploads the result to the Security tab. By default a finding never fails the job. If you require the `security / Build` check in that state, it proves only that the scan ran, not that it found nothing.

With `fail-on-findings: true` the job fails on critical findings:

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  security:
    permissions:
      contents: read
      security-events: write # upload to the Security tab
      actions: read # needed by the upload in a private repository
    uses: nolte/gh-plumbing/.github/workflows/reusable-trivy.yaml@<full-commit-sha> # <release-tag>
    with:
      fail-on-findings: true
```

| Input | Default | Purpose |
| --- | --- | --- |
| `fail-on-findings` | `false` | Fail the job on a vulnerability of severity `CRITICAL` that has a fixed version, or on a critical secret such as an AWS access key. The job log lists these findings. |

A second scan after the upload decides, so a red job has still delivered its results. Lower severities don't fail the job, although the Security tab shows them. A vulnerability without a fixed version doesn't fail it either, and the Security tab doesn't list it.

On pull requests from forks and from Dependabot the token is read-only, so the workflow skips the upload. With `fail-on-findings: true` the check still judges them, and the job log is the only place that shows their findings.

### Accept a finding

First update the dependency, or remove and revoke the secret. To accept a finding on purpose, add its ID to a `.trivyignore` file in the root of the repository, one ID per line, with the reason in a comment:

```text title=".trivyignore"
# <reason>
<CVE-ID>
```

The job log shows the ID; for a secret it's the name in parentheses, such as `aws-access-key-id`. An entry covers the whole repository, so the ID of a secret exempts every secret of that type. The entry also removes the finding from the upload to the Security tab.

!!! warning "Review changes to `.trivyignore` and `trivy.yaml`"
    A pull request can add its own `.trivyignore` entry and turn the check green. It can also narrow the scan through a `trivy.yaml` in the root of the repository, for example with `scan.skip-files`, `ignore-policy` or `vulnerability.ignore-status`. The workflow fixes only the scanners, the package types and the severity against that file. Review changes to both files.

!!! info "The check can turn red without a code change"
    Every run downloads the current vulnerability database. A newly published critical vulnerability can fail a job that passed the day before. If the second scan can't finish, the job fails with `Trivy could not scan the repository` instead of passing. If the first scan fails, the job stops there with Trivy's own message, whatever the input says.

---

## Terraform checks

`reusable-terraform-checks.yaml` runs the checks built into Terraform on one module. It installs a fixed Terraform release with [hashicorp/setup-terraform](https://github.com/hashicorp/setup-terraform) and runs four steps in the module's directory, each of which fails the job on its own:

1. `terraform fmt -check -recursive -diff` checks the formatting of the module and every directory below it.
2. `terraform init -backend=false -input=false` installs the providers. It reads no state.
3. `terraform validate` checks the configuration.
4. `terraform test` runs the module's `*.tftest.hcl` files.

The job passes no credentials to Terraform. A test that uses `mock_provider` runs without them; a test that calls a real provider fails. The workflow needs `contents: read` only. `reusable-tf-lint.yaml` runs `tflint` (see [Terraform lint](#terraform-lint)) and doesn't cover these checks.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  terraform-checks:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-terraform-checks.yaml@<full-commit-sha> # <release-tag>
    with:
      working_directory: terraform/my-module
```

| Input | Default | Purpose |
| --- | --- | --- |
| `working_directory` | required | Directory of the module, relative to the repository root. A directory that doesn't exist or has no `*.tf` or `*.tf.json` file fails the job. |
| `terraform_version` | `1.17.3` | Terraform release to install. The default is a fixed version, never `latest`. Renovate proposes a raise as a pull request in this repository. A caller pinned to a tag gets a new default only with a new tag. |

!!! info "`mock_provider` needs Terraform 1.7"
    `terraform test` with a `mock_provider` block needs Terraform 1.7 or later, and so do `init` and `validate` in a directory that holds such a test. If you set `terraform_version`, pick 1.7 or later. The module's own `required_version` can stay lower: it applies to the module's consumers, who don't run its tests.

In this repository the job checks `terraform/portfolio-app` when a pull request is opened, updated or reopened, on every push to `develop` and `master`, and on a manual run. It isn't a required check. A registry outage during `init` turns it red, but doesn't block a merge.

---

## Terraform lint

`reusable-tf-lint.yaml` lints Terraform sources with [`tflint`](https://github.com/terraform-linters/tflint). By default it runs on three runners, one Ubuntu, one macOS, and one Windows runner. Each leg installs a fixed `tflint` release with [terraform-linters/setup-tflint](https://github.com/terraform-linters/setup-tflint), runs `tflint --init` to install the plugins that the `tflint` config names, and then runs `tflint -f compact` in the repository root. A finding fails the leg.

`tflint --init` downloads the plugins with the `token` secret, which keeps the GitHub API rate limit at bay. The plugin directory goes into a cache whose key holds the runner's OS, architecture and OS release, the `tflint` version, and a hash of the config file. Only a `pull_request` run saves the cache, and only on a miss; every other run restores at most. The workflow needs `contents: read` only.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  tflint:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-tf-lint.yaml@<full-commit-sha> # <release-tag>
    secrets:
      token: ${{ secrets.GITHUB_TOKEN }}
```

| Input | Default | Purpose |
| --- | --- | --- |
| `tflint_version` | see the workflow | `tflint` release to install, and part of the cache key. The default is a fixed version. Renovate proposes a raise as a pull request in this repository. A caller pinned to a tag gets a new default only with a new tag. |
| `config_path` | `.tflint.hcl` | Path to the `tflint` config. Its hash is part of the cache key, so set it when your config lives elsewhere; otherwise the key stops telling configs apart. |
| `os` | see the workflow | JSON array of runner labels, one leg per label. The default holds one Ubuntu, one macOS, and one Windows label, each pinned to a version. Renovate proposes a raise as a pull request in this repository. A caller pinned to a tag gets new labels only with a new tag. |

To drop legs, pass the labels you want. For example, to lint on Ubuntu only, pass one Ubuntu label; the label below is an example, not the current pin:

```yaml
    with:
      os: '["ubuntu-24.04"]'
```

!!! warning "Check names follow the OS family"
    Each leg is named after the OS family of its label, not after the label itself. The check names stay `tflint (ubuntu-latest)`, `tflint (macos-latest)`, and `tflint (windows-latest)` whatever version a label pins. Only labels that start with `ubuntu-` or `macos-` map to their own family; any other label, a self-hosted or custom one included, produces `tflint (windows-latest)`. If you drop a leg, remove its check from your branch protection's required checks, or every pull request waits for a check that never comes. Two labels of one family produce two checks of one name. A value that isn't a JSON array fails the run when the matrix expands. An empty array `'[]'` leaves no leg to run.

---

## Central configuration

```yaml title=".github/workflows/reusable-pre-commit.yaml"
{%
   include "../../../.github/workflows/reusable-pre-commit.yaml"
%}
```
