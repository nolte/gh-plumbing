# Labelling

Labelt PRs und Issues automatisch über [boring-cyborg](https://probot.github.io/apps/boring-cyborg/). Änderungen unter `./docs` erhalten zum Beispiel das Label `documentation`.

---

## Verwendung

```yaml title=".github/boring-cyborg.yml"
{%
   include "../../../.github/boring-cyborg.yml"
%}
```

---

## Geteilte Labelling-Regeln

```yaml title=".github/commons-boring-cyborg.yml"
{%
   include "../../../.github/commons-boring-cyborg.yml"
%}
```

---

## Label-Palette

`commons-settings.yml` deklariert die Label-Palette. Die [Settings App](settings.md) wendet sie an.

```yaml
{%
   include "../../../.github/commons-settings.yml"
   start="# <!--td-commons-settings-labels-start-->"
   end="# <!--td-commons-settings-labels-end-->"
%}
```

---

## Wer setzt welches Label

| Gruppe | Labels | Gesetzt durch |
|---|---|---|
| Issue-Typ | `bug`, `enhancement`, `question` | Issue-Template |
| Pull-Request-Typ, genau einer | `feat`, `fix`, `chore`, `docs` | [Autolabel-Workflow](../workflows/release.md#typ-labels-an-pull-requests), aus dem Titel |
| Bereich | `cicd`, `documentation`, `project-config`, `spec`, `frontend`, `backend` | boring-cyborg, aus den Pfaden |
| Wirkung | `breaking-change`, `security` | Autolabel-Workflow bei `!` im Titel, sonst von Hand |
| Steuerung | `automerge`, `on-hold`, `stale`, `release`, `experimental`, `audit` | Workflow oder von Hand |

Ein Label, das nur ein Repository braucht, gehört in die Liste `labels:` der eigenen `.github/settings.yml`. Die Settings App löscht jedes Label, das keine der beiden Dateien deklariert.

`label-drift.yaml` vergleicht wöchentlich die deklarierten Labels jedes öffentlichen Repositorys mit den vorhandenen und schlägt bei einem Unterschied fehl. Zum Beheben änderst du die `.github/settings.yml` des Repositorys; ein Kommentar genügt.
