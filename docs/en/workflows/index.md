# Workflows

Reusable GitHub Actions workflows live under `.github/workflows/reusable-*.y{a}ml`. Consumers reference them via:

```yaml
uses: nolte/gh-plumbing/.github/workflows/reusable-<name>.yaml@<full-commit-sha> # <release-tag>
```

!!! warning "Pin the commit digest of a release, never `@develop` or a bare tag"

    `<full-commit-sha>` and `<release-tag>` are placeholders on purpose. Pick a
    version from the [releases page](https://github.com/nolte/gh-plumbing/releases),
    write the 40-character commit digest of its tag after the `@`, and keep the
    tag in the trailing comment, so Renovate can propose the bumps.
    `git ls-remote https://github.com/nolte/gh-plumbing '<release-tag>^{}' '<release-tag>'`
    prints the digest; if it prints two lines, take the one that ends in `^{}`.

    A tag can be moved to other code after you reviewed it; a digest can't.
    `reusable-actionlint.yaml` refuses every reference without one, see
    [Static tests](static-tests.md#workflow-lint).

    These pages previously showed `@develop`, so consumers that followed them
    ended up unpinned *because* they followed the documentation. A branch
    reference resolves to whatever that branch points at when your workflow
    runs, so a change here reaches your CI immediately and without review.

    This repository's own wrapper workflows use a local path, such as
    `uses: ./.github/workflows/reusable-trivy.yaml`. That form resolves against
    the current commit, so a pull request here tests the workflows it changes.
    A consumer can't use it, because the file lives in another repository.

---

## Catalog

{%
   include-markdown "../../../README.md"
   start="<!--td-workflows-start-->"
   end="<!--td-workflows-end-->"
%}

---

## Documented in detail

<div class="grid cards" markdown>

-   :material-check-all: **Static tests**

    ---

    Runs the pre-commit hooks a repository declares.

    [:octicons-arrow-right-24: reusable-pre-commit](static-tests.md)

-   :material-source-pull: **Pull-request lint**

    ---

    Conventional-Commits title, required body sections, class sweep, and audit traceability.

    [:octicons-arrow-right-24: reusable-pr-lint](pr-lint.md)

-   :material-chart-box-outline: **Coverage**

    ---

    Render Python or Node.js test coverage into the job summary, with an optional `fail-under` gate.

    [:octicons-arrow-right-24: Coverage workflows](coverage.md)

-   :material-book-open-variant: **Documentation**

    ---

    Build and publish an mkdocs site to GitHub Pages.

    [:octicons-arrow-right-24: reusable-mkdocs](documentation.md)

-   :material-tag: **Release**

    ---

    Draft release notes and refresh `master` to the latest release tag.

    [:octicons-arrow-right-24: Release workflows](release.md)

-   :material-package-variant-closed: **Release archives**

    ---

    Build a release archive with a Task target, attest its provenance, and attach it to the draft before publish.

    [:octicons-arrow-right-24: Release archives](release-archive.md)

-   :material-home-assistant: **HACS validation**

    ---

    Validate a HACS custom integration with `hacs/action` and `hassfest`, and ship the release ZIP asset.

    [:octicons-arrow-right-24: HACS validation](hacs.md)

-   :material-docker: **Container images**

    ---

    Lint and dry-build a `Dockerfile`, then publish an image with platform-signed build provenance.

    [:octicons-arrow-right-24: Container images](container.md)

-   :material-shield-check: **Branch-protection audit**

    ---

    Compare declared branch protection against what GitHub enforces, across classic protection and rulesets.

    [:octicons-arrow-right-24: Branch-protection audit](branch-protection-audit.md)

</div>

!!! info "Conventions"
    Every reusable workflow accepts its inputs via `workflow_call.inputs`. Callers pass secrets explicitly—this repository never reads ambient organization secrets.
