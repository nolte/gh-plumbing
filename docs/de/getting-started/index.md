# Erste Schritte

`gh-plumbing` bietet drei Integrationsflächen. Wähle die, die zur gewünschten Änderung in deinem Ziel-Repository passt.

---

## Integrationsfläche wählen

<div class="grid cards" markdown>

-   :material-cog-sync: **Reusable Workflow**

    ---

    Rufe einen `reusable-*.yaml`-Workflow aus deinem eigenen `.github/workflows/*.yaml` auf.

    [:octicons-arrow-right-24: Workflow-Katalog](../workflows/index.md)

-   :material-robot: **Probot-Konfiguration**

    ---

    Erweitere eine geteilte `commons-*.yml` per `_extends:` ohne Workflow-Änderungen.

    [:octicons-arrow-right-24: Probot-Konfiguration](../probot/index.md)

-   :material-update: **Renovate-Preset**

    ---

    Referenziere das geteilte Preset in `renovate.json`, um Labels und Basiskonfiguration zu erben.

    [:octicons-arrow-right-24: Preset ansehen](#renovate-preset)

</div>

---

## Reusable Workflow

```yaml title=".github/workflows/build-static-tests.yaml"
on:
  pull_request:
  push:
    branches: [develop] # durch den eigenen Default-Branch ersetzen

jobs:
  static:
    uses: nolte/gh-plumbing/.github/workflows/reusable-pre-commit.yaml@<full-commit-sha> # <release-tag>
```

Behalte den Trigger `pull_request`: Ohne ihn meldet sich der erforderliche Check bei einem Pull-Request aus einem Fork nie. Siehe [Statische Tests](../workflows/static-tests.md).

!!! note "Referenz-Auswahl"
    - Pinne den 40-stelligen Commit-Digest eines Releases und nenne dessen Tag im Kommentar dahinter, wie im Beispiel. Das ist die Form, die `reusable-actionlint.yaml` für eine Referenz in ein anderes Repository annimmt.
    - Ein bloßer Tag wie `@vX.Y.Z` lässt sich nach deinem Review auf anderen Code verschieben, deshalb lehnt die Prüfung ihn ab.
    - Ein Branch wie `@develop` oder `@master` ändert sich mit jedem Merge oder Release unter dir. Referenziere keinen.

---

## Probot `_extends`

```yaml title=".github/settings.yml"
_extends: gh-plumbing:.github/commons-settings.yml

repository:
  name: my-project
  description: My project description
  topics: example, demo
```

Die [Probot Settings App](https://probot.github.io/apps/settings/) löst den `_extends:`-Schlüssel auf. Lokale Schlüssel überschreiben geerbte Werte.

---

## Renovate-Preset

```json title="renovate.json"
{
  "extends": [
    "github>nolte/gh-plumbing//renovate-configs/common"
  ]
}
```

Das Preset aktiviert Pre-Commit-Updates, das Dependency-Dashboard und vergibt die Labels `chore` und `dependencies`.

### Pull-Request-Volumen

Das Preset begrenzt außerdem, wie viele Renovate-Pull-Requests ein Consumer gleichzeitig offen hält:

- `prConcurrentLimit: 5`: höchstens fünf offene Renovate-Pull-Requests gleichzeitig. Das Limit zählt auch Renovate-Branches ohne Pull-Request mit, weil das Branch-Limit denselben Wert erbt.
- `prHourlyLimit: 2`: höchstens zwei neue Pull-Requests pro Stunde. Das entspricht Renovates eigenem Standardwert.
- `groupName: "digests"` für die Update-Typen `digest` und `pinDigest` des Managers `github-actions`: alle GitHub-Actions-Digest-Bumps landen in einem gemeinsamen Pull-Request. Digest-Bumps von Container-Images bleiben eigene Pull-Requests, weil ein Image-Rebuild einen Security-Fix ohne Vulnerability-Alert enthalten kann.
- `github-actions (non-major)`: Minor- und Patch-Updates von Actions teilen sich den Branch `renovate/github-actions-non-major`. Runner-Labels bleiben außen vor, weil ein Image-Wechsel eine eigene Entscheidung ist.
- `actions` und `docker actions`: Die Major-Updates der `actions/*`- und der `docker/*`-Actions landen jeweils als eine Gruppe auf `renovate/major-actions` bzw. `renovate/major-docker-actions`. Ein brechendes Major hält seine ganze Gruppe auf, bis es behoben oder herausgelöst ist.
- `python tooling (non-major)`: Minor- und Patch-Updates jeder PyPI-Abhängigkeit, egal welcher Manager sie liest (Requirements-Dateien, `pyproject.toml`, `Pipfile`, Inline-pip-Pins), teilen sich `renovate/python-tooling-non-major`. Major-Updates bleiben eigene Pull-Requests, ausgenommen der MkDocs-Stack unten, und `pre-commit` behält seine eigene Gruppe.
- `mkdocs`: Jedes Update des MkDocs-Stacks, Majors eingeschlossen, teilt sich `renovate/mkdocs`: `mkdocs`, seine `mkdocs-*`- und `mkdocstrings`-Plugins und -Themes, `pymdown-extensions`, `Markdown` und `Pygments`. Diese Pakete setzen einander über Update-Typen hinweg voraus, ein Minor des einen kann also ein Major des anderen brauchen, und der Docs-Build prüft sie zusammen ([#607](https://github.com/nolte/gh-plumbing/pull/607), [#365](https://github.com/nolte/gh-plumbing/pull/365)).
- `pre-commit hooks`: Jedes Update der Hook-Repositories in `.pre-commit-config.yaml`, Majors eingeschlossen, teilt sich `renovate/pre-commit-hooks`, ebenso die `additional_dependencies` eines Hooks, der `language: python`, `node` oder `golang` setzt. Die Hooks sind Lint-Werkzeuge, die ein Lint-Job gemeinsam ausführt. Ein brechendes Major lässt also nur diesen Job scheitern und hält die Gruppe auf, bis es behoben oder herausgelöst ist.
- `npm (non-major)`: Minor- und Patch-Updates von allem, was der Manager `npm` liest, teilen sich `renovate/npm-non-major`: Pakete, `overrides` und `resolutions` sowie die Version von Node.js oder des Paketmanagers in `engines`, `packageManager` oder `volta`. Major-Updates bleiben eigene Pull-Requests, und die Majors eines Monorepos bleiben eine Gruppe.
- `tool versions (non-major)`: Minor- und Patch-Updates der Pins in einer `.tool-versions`-Datei teilen sich `renovate/tool-versions-non-major`, egal ob der Manager `asdf` die Zeile liest oder ein eigener Regex-Manager. Die Laufzeiten `python`, `node` und `golang` bleiben eigene Pull-Requests, weil ein Laufzeit-Minor ändert, worauf der Code läuft. Die Regel nimmt genau diese drei Namen aus: Soll eine weitere Laufzeit wie `ruby` oder `java` draußen bleiben, ergänze eine eigene Regel, die die Gruppe für sie zurücksetzt. Major-Updates bleiben ebenfalls eigene Pull-Requests.
- `terraform providers (non-major)`: Minor- und Patch-Updates der Terraform-Provider, die der Manager `terraform` liest, teilen sich `renovate/terraform-providers-non-major`, zusammen mit ihren Einträgen in `.terraform.lock.hcl`. Module und Major-Updates bleiben eigene Pull-Requests.
- `terraform`: Jeder Pin der Terraform-CLI bewegt sich gemeinsam auf `renovate/terraform`: `required_version` in einem `terraform`-Block, die `terraform`-Zeile der `.tool-versions`, eine `.terraform-version`-Datei und eine Version, die ein Regex-Manager aus den Releases von `hashicorp/terraform` liest. Ein Major landet auf `renovate/major-terraform`. Das Container-Image `hashicorp/terraform` bleibt ein eigener Pull-Request.
- `vale`: Jedes Update der Vale-Toolchain, Majors eingeschlossen, teilt sich `renovate/vale`: das als `vale-cli/vale` gepinnte Vale-Binary, die Regeln aus `nolte/vale-style` sowie die Style-Pakete von Microsoft und RedHat, wo ein eigener Regex-Manager ihre Release-URL liest. Die Gruppe nimmt nur Release-Pins auf, ein Vale-Hook in `.pre-commit-config.yaml` bleibt also in `pre-commit hooks`. Alle ändern, welche Alerts der Spelling-Check meldet, ein Lint-Lauf deckt sie also gemeinsam ab. Das Vale-Binary bleibt von Automerge ausgenommen, die Gruppe merged daher nicht automatisch, solange sie das Binary enthält.
- Ausnahme ist `nolte/gh-plumbing`: Seine Updates landen in keiner dieser Gruppen und tragen `automerge: false`, sodass jeder Pin-, Digest- oder Versions-Bump einer gh-plumbing-Referenz als eigener Pull-Request zur menschlichen Bestätigung kommt, wie es `spec/project/workflow-health/` verlangt. Die Regel steht im Preset hinter den Gruppenregeln. Halte jede Consumer-Regel, die GitHub Actions gruppiert oder automatisch merged, von `nolte/gh-plumbing` fern, weil Consumer-Regeln das Preset überstimmen.

Der Grund: Unter Branch-Protection mit `strict: true` stellt jeder Merge den kompletten Workflow-Fan-out jedes offenen Renovate-Branches neu in die Warteschlange. Weniger offene Branches sind daher der Hebel ([#439](https://github.com/nolte/gh-plumbing/issues/439)).

Einen anderen Wert setzt du über denselben Schlüssel in deiner eigenen `renovate.json`. Für die Gruppierungsregel gilt dasselbe, weil Renovate Consumer-Regeln hinter die Regeln des Presets hängt: Zum Abschalten der Gruppierung setzt du in einem `packageRules`-Eintrag mit denselben Match-Bedingungen wie die Gruppenregel sowohl `groupName` als auch `groupSlug` auf `null`. Eine eigene Regel, die für dieselben Updates `groupName` setzt, ersetzt die Gruppe des Presets, und Renovate leitet den Branch-Namen aus deinem Namen ab. Setz `groupSlug` nur dann zusätzlich, wenn der Name ein Template ist, weil Renovate den Slug dann aus dem Template-Text bildet. Eine solche Regel setzt `separateMajorMinor: false` nicht zurück, das die Regeln `mkdocs`, `pre-commit hooks` und `vale` setzen: Sollen die Majors deiner eigenen Gruppe wieder auf einem `major-`-Branch landen, ergänze dort `separateMajorMinor: true`. Renovate merged einen gruppierten Pull-Request nur automatisch, wenn jedes Update darin `automerge: true` trägt.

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

!!! note "Was die Limits nicht berühren"
    - Pull-Requests aus Vulnerability-Alerts ignorieren beide Limits, und Renovate gruppiert sie nie. Ein Security-Fix wartet also nicht.
    - Ein niedrigeres Limit schließt keine bereits offenen Pull-Requests. Es greift, sobald diese gemergt oder geschlossen werden.
    - Ein Consumer, der das Preset auf `#vX.Y.Z` pinnt, erhält die neuen Standardwerte erst mit dem nächsten Pin-Bump.

### Inline-pip-Pins in Workflows

Das Preset verfolgt auch Python-Pakete, die ein Workflow mit exaktem Pin installiert, etwa `pip install pytest==9.1.1` in einem `run:`-Step oder einem Input-Wert. Kein eingebauter Renovate-Manager liest diese Zeilen, und ein Reusable Workflow kann keine Requirements-Datei aus seinem eigenen Repository lesen. Der Pin bleibt deshalb inline ([#467](https://github.com/nolte/gh-plumbing/issues/467)).

- Geltungsbereich: Dateien unter `.github/workflows/`. Nur exakte `==`-Pins passen. Bereiche, Extras und `-r`-Requirements-Dateien bleiben außen vor.
- Versionen: Renovate liest sie aus PyPI. Minor- und Patch-Bumps landen in der Gruppe `python tooling (non-major)`; ein Major-Bump kommt als eigener Pull-Request, innerhalb der Pull-Request-Volumen-Limits.
- `pre-commit` bildet eine Gruppe über Manager hinweg: Ein Pin in einer Requirements-Datei und ein Pin in einem Workflow bewegen sich gemeinsam auf dem Branch `renovate/pre-commit` und laufen so nie auseinander.

Zum Abschalten den Dependency-Typ deaktivieren, den der Manager setzt:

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

### Vale-Binary in `.vale-version`

Das Preset hebt `VALE_VERSION` in einer `.vale-version`-Datei an, dem Pin, den `actions/setup-vale` liest ([#488](https://github.com/nolte/gh-plumbing/issues/488)). Renovate liest die Versionen aus den Releases von `vale-cli/vale` auf GitHub.

Ein Repository braucht diese Datei nur, um ein anderes Vale zu pinnen als `gh-plumbing`. Ohne die Datei und ohne die Inputs `version` und `sha256` liest die Action die `.vale-version`, die sie selbst mitbringt, und zwar an dem Commit, auf den das Repository die Action pinnt ([#631](https://github.com/nolte/gh-plumbing/issues/631)). Das neue Vale kommt dann mit dem `gh-plumbing`-Bump, und die folgenden Schritte entfallen. Der Output `pin-source` der Action nennt die gelesene Quelle. „Ohne die Datei“ meint den Workspace zum Zeitpunkt des Action-Laufs: Ein Repository mit eigener Datei checkt sie vor der Action in die Workspace-Wurzel aus oder setzt `version-file`.

- Renovate kann die Prüfsumme in derselben Datei nicht neu berechnen, deshalb hält das Preset diese Bumps aus dem Automerge heraus.
- Vor dem Merge die `VALE_SHA256`-Zeile durch die `Linux_64-bit`-Zeile aus der Prüfsummendatei des neuen Releases ersetzen. Bis dahin verweigert die Action die Datei.
- Eine `vale`-Zeile in `.tool-versions` hebt Renovate nicht an. Sie von Hand auf dieselbe Version setzen.

Das [README](https://github.com/nolte/gh-plumbing#actions) beschreibt das Dateiformat und die Action.
