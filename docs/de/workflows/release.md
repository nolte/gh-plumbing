# Release

Das Release-Handling erstreckt sich über vier Workflows und eine Probot-Konfiguration.

- **`reusable-release-drafter.yml`** pflegt den Release-Entwurf mit generiertem Changelog, sobald Pull Requests gemerged werden.
- **`reusable-release-drafter-autolabel.yml`** setzt das Typ-Label aus dem Titel jedes Pull Requests und entfernt Typ-Labels, die der Titel nicht mehr ergibt, damit der Changelog ihn unter genau einer Kategorie führt.
- **`reusable-release-publish.yml`** befördert den offenen Entwurf zu einem veröffentlichten Release für einen bestimmten Tag, mit optionalem Dry-Run-Validierungs-Gate.
- **`reusable-release-cd-refresh-master.yml`** richtet den Präsentationsbranch auf den veröffentlichten Release-Tag aus, damit er immer dem aktuellen Release entspricht. Er spult den Branch zuerst per Fast-Forward vor: ein einfacher Push ohne Force und ohne Merge-Commit, sobald der Branch ein Vorfahre des Release-Commits ist. Das funktioniert unter Linear History und unter einem Verbot von Force-Pushes. Eine Pull-Request-Pflicht, also eine `pull_request`-Ruleset-Regel oder klassisch verlangte Reviews, verhindert den Versuch nicht: GitHub nimmt den Push an, wenn der Actor des Tokens die Pflicht umgehen darf, und ein gescheiterter Push lässt den Lauf mit einer Diagnose scheitern, die sie als wahrscheinliche Ursache nennt. Ein Branch, der den Release-Commit schon enthält, etwa beim erneuten Lauf eines älteren Tags, wird nicht bewegt. Erst wenn der Branch divergiert ist, liest er die Protection des Ziels: einen Merge-Commit, wo Merge-Commits erlaubt sind oder wo nur die klassische Protection nicht lesbar ist und kein Ruleset Linear History verlangt; sonst einen `force-with-lease`-Reset, wo er gelesen hat, dass Force-Pushes erlaubt sind; sonst eine laute Verweigerung mit Diagnose. Auf eine Protection, die er nicht lesen kann, setzt er nie zurück, und die Ruleset-Regeln liest er über alle Seiten. Ein per Merge aktualisierter Branch bleibt divergiert, spätere Releases mergen also erneut. Siehe [ADR-001](../decisions/adr-001-presentation-branch-reset.md).
- **`_extends: gh-plumbing:.github/commons-release-drafter-v8.yml`** liefert die geteilte Release-Drafter-Kategorisierung. Sie braucht Release-Drafter v8. Ein Aufrufer, dessen Pin noch v6 ausführt, ändert seinen Pin und diesen Zeiger gemeinsam, siehe [Umstieg auf Release-Drafter v8](#umstieg-auf-release-drafter-v8).

---

## Release-Entwürfe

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

Ein Repository ohne veröffentlichtes Release braucht eine Vergleichsbasis. release-drafter v8 listet die Änderungen seit dem letzten veröffentlichten Release. Fehlt eines, schreibt es `* No changes` und protokolliert `A previous (published) release is required to find changes`. Übergib mit `from` eine Referenz als Vergleichsbasis, in der Regel den Root-Commit (`git rev-list --max-parents=0 HEAD`):

```yaml title=".github/workflows/release-drafter.yml"
    uses: nolte/gh-plumbing/.github/workflows/reusable-release-drafter.yml@<full-commit-sha> # <release-tag>
    with:
      from: <SHA des Root-Commits>
```

Der Reusable reicht `from` nur an release-drafter weiter, solange das Repository kein Release hat, das weder Entwurf noch Prerelease ist. Nach dem ersten ignoriert er den Input, und das letzte Release ist wieder die Vergleichsbasis. Die Zeile kann also stehen bleiben. Die Prüfung sieht nur die Releases, nicht deine release-drafter-Konfiguration: Setzt ein Repository `include-pre-releases`, `prerelease`, `filter-by-commitish` oder `tag-prefix`, wählt release-drafter sein letztes Release unter Umständen anders, und `from` wird dann zum falschen Zeitpunkt übergeben oder verworfen.

Nach jeder Aktualisierung prüft der Workflow die Notizen des Entwurfs mit
demselben gepinnten Vale wie das Publish-Gate, auf Fehlerstufe. Er warnt nur:
Ein Fund erscheint als Annotation am Release-Drafter-Lauf, mit dem
`gh release edit`-Befehl zum Korrigieren, und lässt den Lauf nie scheitern.
Das Publish-Gate lehnt Notizen mit Vale-Fehlern weiterhin ab; korrigiere sie
also, bevor du den Publish startest. Ein Repository ohne `.vale.ini` im
Wurzelverzeichnis überspringt die Prüfung.

### Probot

```yaml title=".github/release-drafter.yml"
_extends: gh-plumbing:.github/commons-release-drafter-v8.yml
```

Das ist die einzige geteilte Release-Drafter-Konfiguration, und sie braucht Release-Drafter v8. Die Reusable-Workflows führen v8 ab gh-plumbing `v3.0.0` aus. Ist dein Pin älter, siehe [Umstieg auf Release-Drafter v8](#umstieg-auf-release-drafter-v8).

!!! warning "Eigene `categories` ersetzen die geteilte Liste"
    Die geteilte Liste `categories` enthält mehr als die Überschriften des Changelogs: Sie hält auch Pull Requests mit dem Label `release` oder `experimental` aus den Notizen heraus, und sie bestimmt die Version. Hat deine `.github/release-drafter.yml` eigene `categories`, ersetzen sie die ganze Liste. Ohne eigene Regeln dieser Art erscheinen diese Pull Requests in den Notizen, und jedes Release wird ein Patch, selbst eines mit dem Label `breaking-change`. Um Kategorien zu ergänzen und die geteilten zu behalten, verwende die Langform von `_extends`:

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

!!! warning "Veraltete Schlüssel in deiner eigenen Datei"
    Neben der geteilten Liste lassen `exclude-labels`, `exclude-paths` oder ein anderer Wert als `patch` in `version-resolver.default` den Release-Drafter-Lauf scheitern, weil die Liste für diese Aufgabe schon eine Kategorie hat. Labels unter `version-resolver.major`, `version-resolver.minor` oder `version-resolver.patch` ersetzen die geteilten Versionsregeln nicht, sondern kommen hinzu. Schreibe solche Regeln stattdessen als `categories` mit `type: pre-exclude` oder `type: version-resolver`. Die geteilte Konfiguration setzt keinen veralteten Schlüssel, eine Deprecation-Warnung im Log verweist also auf deine eigene Datei.

!!! tip "Kategorisierung"
    Release-Drafter sortiert PRs anhand von Labels. [commons-settings](../probot/settings.md) deklariert die geteilte Label-Palette, und [boring-cyborg](../probot/labelling.md) hängt die Labels an die einzelnen PRs.

### Typ-Labels an Pull Requests

Die Kategorien greifen nur auf *Typ*-Labels: `feat`, `fix`, `chore`, `docs`. Der Block `autolabeler:` in der geteilten Konfiguration leitet dieses Label aus dem Conventional-Commits-Titel ab. Release-Drafter führt ihn nur bei Pull-Request-Events aus, nie beim Push, der den Entwurf aktualisiert. Ohne den folgenden Workflow landet ein Pull Request, der ohne von Hand gesetztes Typ-Label gemerged wird, unter keiner Kategorie. Ein `!` vor dem Doppelpunkt, wie in `feat!:`, setzt zusätzlich `breaking-change` und erhöht damit die Major-Version.

Release-Drafter fügt Labels nur hinzu, solange seine Konfiguration nicht `sync-labels: true` setzt, und die geteilte Konfiguration setzt es nicht. Wechselt ein Titel den Typ, etwa von `feat:` zu `fix:`, bliebe das alte Label stehen, und der Changelog führte den Pull Request zweimal. Deshalb entfernt der Reusable nach Release-Drafter jedes andere Typ-Label vom Pull Request. Ein Titel, der kein Typ-Label ergibt, etwa `refactor:`, `ci:` oder freier Text, entfernt nichts, ein von Hand gesetztes Label bleibt also stehen. Andere Labels wie `documentation`, `release` oder `experimental` werden nie entfernt. Fehlt dem Pull Request das Label, das sein Titel ergibt, protokolliert der Schritt das und entfernt nichts. Das ist der Normalfall für ein Repository, dessen eigene Release-Drafter-Konfiguration andere Label-Namen verwendet. Ein Repository, dessen Konfiguration `feat`, `fix`, `chore` oder `docs` über Dateipfad oder Branch vergibt, verliert dieses Label, wenn der Titel ein anderes ergibt und der Pull Request dieses trägt. Das Entfernen braucht keine zusätzliche Berechtigung: `pull-requests: write` deckt es ab.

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

!!! warning "Warum `pull_request_target`"
    Unter `pull_request` erhält ein Pull Request aus einem Fork ein Token mit reinen Leserechten, und das Setzen des Labels schlägt fehl. Der Reusable checkt nichts aus und liest nur Metadaten wie Titel und Branch-Namen. Kein Code aus dem Pull Request läuft mit dem Schreib-Token. Füge ihm keinen Checkout des Pull-Request-Heads hinzu.

!!! tip "Ohne Event-Policy: `pull_request`"
    GitHub blockiert `pull_request_target` in öffentlichen Repositorys, die keine Actions-Event-Policy dafür haben. Ein Repository, dessen Pull Requests aus eigenen Branches kommen, kann stattdessen `pull_request` verwenden und Forks überspringen:

    ```yaml
    on:
      pull_request:
        types: [opened, reopened, edited]

    jobs:
      autolabel:
        if: github.event.pull_request.head.repo.full_name == github.repository
    ```

    Alles andere bleibt wie oben gezeigt. Ein Pull Request aus einem Fork braucht sein Typ-Label dann von Hand.

!!! note "Bereichs-Labels sind keine Kategorien"
    boring-cyborg-Labels wie `documentation` oder `cicd` beschreiben, *wo* ein Pull Request etwas geändert hat. Eine Kategorie, die auf eines davon griff, listete den Pull Request ein zweites Mal neben seinem Typ. Ein Pre-commit-Hook in gh-plumbing verweigert diese Kombination in der geteilten Konfiguration. Er verweigert auch Label-Muster wie `*`, Schlüssel, die Release-Drafter v8 als veraltet führt, und eine zweite geteilte Release-Drafter-Datei.

### Umstieg auf Release-Drafter v8

Ab gh-plumbing `v3.0.0` führen `reusable-release-drafter.yml` und `reusable-release-drafter-autolabel.yml` Release-Drafter v8 aus ([#625](https://github.com/nolte/gh-plumbing/issues/625)). Bis `v2.4.0` führen sie v6 oder älter aus. Die geteilte Konfiguration funktioniert nur mit v8: v6 kennt ihre Change-Variablen wie `$CHANGE_TITLE` nicht und gibt sie als reinen Text aus. Die frühere Datei für v6, `commons-release-drafter.yml`, gibt es nicht mehr.

Dein Pin entscheidet, welche Release-Drafter-Version läuft. Die geteilte Konfiguration folgt diesem Pin nicht: Release-Drafter liest sie vom Default-Branch von gh-plumbing. Ein alter Pin bewahrt deshalb nicht die alte Datei. Ändere beides im selben Pull Request:

1. Hebe den Pin von `reusable-release-drafter.yml` und `reusable-release-drafter-autolabel.yml` auf `v3.0.0` oder neuer.
2. Richte `.github/release-drafter.yml` auf die geteilte Datei aus:

    ```yaml title=".github/release-drafter.yml"
    _extends: gh-plumbing:.github/commons-release-drafter-v8.yml
    ```

!!! warning "Pin und Zeiger gemeinsam ändern"
    Mit neuem Pin und altem Zeiger scheitern beide Workflows mit `Repo load failed. Config file not found with error 404. (target: nolte/gh-plumbing:.github/commons-release-drafter.yml)`. Der neue Zeiger hilft unter dem alten Pin ebenso wenig, weil v6 die geteilte Datei nicht verwenden kann.

    Ein Aufrufer, der keines von beiden ändert, zeigt weiter auf die gelöschte Datei. Wie ein v6-Lauf darauf reagiert, ist nicht getestet. Verlass dich also bis zum Umstieg nicht auf seinen Entwurf.

!!! note "Eigene Templates"
    Ein Repository, das `change-template`, `pr-template` oder `commit-template` in seiner eigenen `.github/release-drafter.yml` überschreibt, verwendet unter v8 die `$CHANGE_*`-Namen, zum Beispiel `$CHANGE_TITLE` statt `$TITLE`. Ein alter Name in `change-template` lässt den Lauf mit `'change-template' uses variables removed from change-entry templates` scheitern.

!!! note "Eine Datei im selben Repository erweitern"
    v8 löst ein relatives `_extends`-Ziel im selben Repository und Ref gegen das Verzeichnis der erweiternden Datei auf. Ein Ziel in einem anderen Repository beginnt weiterhin an dessen Wurzel, der Zeiger aus den vorstehenden Schritten braucht also keine Änderung. Ein Repository, das eine eigene Datei erweitert, schreibt einen führenden `/`, der an der Repository-Wurzel beginnt: `/.github/<file>`. gh-plumbing selbst verwendet `gh-plumbing:/.github/commons-release-drafter-v8.yml`.

!!! note "Woher v8 deine Konfiguration liest"
    Unter v8 liest Release-Drafter die eigene `.github/release-drafter.yml` des Repositorys von dem Ref, für den der Workflow läuft. v6 las sie immer vom Default-Branch. Bei einem Push auf den Default-Branch und bei `pull_request_target` für einen Pull Request gegen den Default-Branch ist beides derselbe Ref.

Die Workflow-Dateien brauchen keine weitere Änderung. v8 bezieht sein Token aus einem Input der Action, und beide Reusable-Workflows übergeben ihn. `secrets.token`, `app-id` und die `permissions:` des aufrufenden Jobs bleiben, wie sie sind.

---

## Release veröffentlichen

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

!!! note "Tag muss zu einem bestehenden Entwurf passen"
    `tag` muss zum Tag eines bestehenden Release-Drafter-Entwurfs passen. Es
    gibt keine „neuester gewinnt"-Heuristik — existiert kein Entwurf für den
    angegebenen Tag, scheitert der Workflow sofort. Zuvor den
    Draft-Workflow auf `develop` laufen lassen.

!!! tip "Ein gebautes Archiv vor dem Veröffentlichen anhängen"
    Um ein mit Task gebautes Archiv mit Build-Provenance auszuliefern, rufe
    [`reusable-release-archive.yml`](release-archive.md) vor diesem Workflow auf
    und ordne den Publish-Job per `needs:` dahinter ein. Gib den Output
    `target-sha` des Archivs als `expected-target-sha` weiter: Der Workflow
    verweigert dann das Veröffentlichen, wenn das Ziel des Entwurfs nicht mehr
    der Commit ist, aus dem das Archiv stammt, und er verweigert den Input
    zusammen mit `auto-align: true`.

    | Input | Default | Wirkung |
    | --- | --- | --- |
    | `expected-target-sha` | leer | Vollständiger Commit-SHA, dem das Ziel des Entwurfs entsprechen muss; der Workflow setzt das Ziel vor dem Veröffentlichen fest darauf |

!!! tip "Dry Run"
    `dry_run: true` setzen, um jeden Validierungs-Gate auszuführen, ohne den
    Entwurf zu einem veröffentlichten Release umzuschalten. Nützlich, um den
    Publish-Pfad vor dem eigentlichen Release zu verifizieren.

!!! warning "Das Publizieren verweigert sich, wenn die Kaskade nicht laufen kann"
    Vor dem Umschalten prüft der Workflow, ob `release-cd-refresh-master.yml`
    existiert und aktiv ist. Ein Release, das in eine tote Kaskade hinein
    veröffentlicht wird, lässt den Präsentationsbranch hinter einem grünen
    Lauf zurück — so blieb `v2.0.0` hier sechs Wochen unbemerkt.

    Ein Repository, das bewusst keinen Präsentationsbranch führt, setzt
    `require-cascade: false`. Das Gate verweigert weiterhin, wenn der Workflow
    existiert und abgeschaltet ist: eine vorhandene, deaktivierte Kaskade ist
    etwas anderes als eine, die niemand wollte.

    | Input | Default | Wirkung |
    | --- | --- | --- |
    | `require-cascade` | `true` | Verlangt vor dem Publizieren, dass der Kaskaden-Workflow existiert und aktiv ist |

---

## `master` beim Release auffrischen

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

!!! note "`GITHUB_TOKEN` und ein divergiertes Ziel"
    `GITHUB_TOKEN` kann die klassische Branch-Protection meist nicht lesen,
    deshalb behandelt der Workflow sie als unbekannt. Das Token der
    Portfolio-App kann sie ebenso wenig lesen: Die App hat absichtlich keine
    `administration`-Berechtigung, siehe das [Setup](../portfolio-app/setup.md).
    Das betrifft nur ein Ziel mit klassischer Protection. Ein Ziel, das allein
    durch Rulesets geschützt ist, meldet in seiner Branch-Antwort
    `protection.enabled: false`, und der Workflow liest das als „keine
    klassische Protection". Ein Fast-Forward gelingt trotzdem. Auf einem
    divergierten Ziel, dessen klassische Protection er nicht lesen kann,
    versucht der Workflow einen Merge, wenn kein Ruleset Linear History
    verlangt, und setzt nie zurück. Lehnt GitHub den Merge ab oder verlangt ein
    Ruleset Linear History, scheitert der Lauf und nennt die wahrscheinliche
    Ursache und was der Aufrufer dagegen tun kann. Ein Ziel, das zurück auf die
    Release-History gebracht wird, kommt wieder per Fast-Forward voran, sofern
    keine Anforderung direkte Schreibzugriffe darauf verbietet.

!!! warning "Direkte Commits auf master"
    Nicht direkt auf `master` committen. Ein Commit dort lässt den Branch vom nächsten Release abweichen, sodass dessen Refresh nicht vorspulen kann: Der Workflow mergt dann, setzt zurück und verwirft den Commit, oder verweigert, je nach Protection des Branches. Bis dahin lässt ein erneuter Lauf des aktuellen Releases den Branch, wo er ist.

---

## Zentrale Konfiguration

=== "Release-Drafter-Workflow"

    ```yaml
    {%
       include "../../../.github/workflows/reusable-release-drafter.yml"
    %}
    ```

=== "Release-Publish-Workflow"

    ```yaml
    {%
       include "../../../.github/workflows/reusable-release-publish.yml"
    %}
    ```

=== "Refresh-master-Workflow"

    ```yaml
    {%
       include "../../../.github/workflows/reusable-release-cd-refresh-master.yml"
    %}
    ```

=== "Release-Drafter-Probot-Konfiguration"

    ```yaml
    {%
       include "../../../.github/commons-release-drafter-v8.yml"
    %}
    ```
