# Labelling

Automatically labels PRs and issues using [boring-cyborg](https://probot.github.io/apps/boring-cyborg/). Changes under `./docs`, for example, receive the `documentation` label.

---

## Usage

```yaml title=".github/boring-cyborg.yml"
{%
   include "../../../.github/boring-cyborg.yml"
%}
```

---

## Shared labelling rules

```yaml title=".github/commons-boring-cyborg.yml"
{%
   include "../../../.github/commons-boring-cyborg.yml"
%}
```

---

## Label palette

`commons-settings.yml` declares the label palette. The [Settings App](settings.md) applies it.

```yaml
{%
   include "../../../.github/commons-settings.yml"
   start="# <!--td-commons-settings-labels-start-->"
   end="# <!--td-commons-settings-labels-end-->"
%}
```

---

## Who sets which label

| Group | Labels | Set by |
|---|---|---|
| Issue type | `bug`, `enhancement`, `question` | Issue template |
| Pull-request type, exactly one | `feat`, `fix`, `chore`, `docs` | [Type-label workflow](../workflows/release.md#type-labels-on-pull-requests), from the title |
| Area | `cicd`, `documentation`, `project-config`, `spec`, `frontend`, `backend` | boring-cyborg, from the paths |
| Impact | `breaking-change`, `security` | Type-label workflow for a `!` in the title, otherwise by hand |
| Control | `automerge`, `on-hold`, `stale`, `release`, `experimental`, `audit` | Workflow or by hand |

A label only one repository needs belongs in the `labels:` list of that repository's own `.github/settings.yml`. The Settings App deletes every label that neither file declares.

`label-drift.yaml` compares the declared labels of every public repository with the live ones each week and fails on a difference. To fix one, change the `.github/settings.yml` of that repository; a comment is enough.
