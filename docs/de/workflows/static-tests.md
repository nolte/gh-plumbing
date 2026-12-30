# Statische Tests

Führt ein minimales Bündel statischer Analyse bei jedem Pull-Request und bei jedem Push auf den Default-Branch aus und liefert schnelles Feedback ohne externe Dienste.

- [`pre-commit`](https://pre-commit.com), in einer festgelegten Version installiert, führt die in `.pre-commit-config.yaml` definierten Hooks auf allen Dateien aus; [`actions/cache`](https://github.com/actions/cache), auf einen vollständigen Commit-SHA gepinnt, cacht die Hook-Umgebungen (siehe [Cache der Hook-Umgebungen](#cache-der-hook-umgebungen))

---

## Verwendung

```yaml title=".github/workflows/build-static-tests.yaml"
on:
  pull_request:
  push:
    branches: [develop] # durch den eigenen Default-Branch ersetzen

jobs:
  static:
    uses: nolte/gh-plumbing/.github/workflows/reusable-pre-commit.yaml@<full-commit-sha> # <release-tag>
```

!!! tip "Erforderlicher Status-Check"
    Kombiniere den Workflow mit einer Branch-Protection-Regel, die den Check `static / Static CI Tests` verlangt — siehe [Settings](../probot/settings.md).

!!! warning "Fork-Pull-Requests brauchen den Trigger `pull_request`"
    Ein Fork pusht nie in das Basis-Repository. Mit einem reinen Push-Trigger meldet sich der erforderliche Check bei einem Pull-Request aus einem Fork nie, und dieser Pull-Request bleibt blockiert. `pull_request_target` ist keine Alternative. Standardmäßig checkt es den Basis-Branch aus, der erforderliche Check wird also grün, ohne die Änderungen des Pull-Requests zu testen. Checkt man stattdessen den Head des Pull-Requests aus, läuft der Code des Forks mit dem Schreib-Token und den Secrets des Basis-Repositorys. Bei einem Fork-Pull-Request überspringt `reusable-trivy.yaml` den Upload seines Scan-Berichts in den Security-Tab, weil das Token dort nur Leserechte hat.

---

## Fork-Wächter

Erforderliche Checks wie `static / Static CI Tests` laufen bei `pull_request`, und GitHub führt einen `pull_request`-Workflow aus dem Merge-Commit des Pull-Requests aus. Bei einem Fork-Pull-Request stammen die Workflow-Dateien und die Skripte, die sie aufrufen, aus dem Fork. Ein Fork kann sie also so lange ändern, bis jeder Job durchläuft. Ein erforderlicher Kontext nennt nur die App und den Check, daher erfüllt ihn auch ein Check, den der Fork definiert.

`reusable-fork-guard.yaml` ist der Check, den ein Fork nicht umschreiben kann. Rufe ihn aus einem `pull_request_target`-Workflow auf und verlange seinen Kontext neben den anderen:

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

Der Workflow meldet sein Ergebnis als Commit-Status `fork-guard`, und diesen Status verlangst du als Kontext. Der Check schlägt fehl, wenn der Pull-Request aus einem Fork stammt und einen geschützten Pfad hinzufügt, ändert, entfernt oder umbenennt. Standardmäßig sind das `.github/*`, `scripts/*`, `actions/*`, das Taskfile und `taskfiles/*`, `.pre-commit-config.yaml`, jede `requirements*.txt`, die Konfigurationsdateien von pytest und coverage sowie `mkdocs.yml`. Mit `protected-paths` ersetzt du die Liste. Jede Zeile ist ein Bash-Muster, und `*` passt auch auf `/`. Ein Pull-Request aus einem Branch desselben Repositorys besteht den Check. Um eine berechtigte Fork-Änderung an einem geschützten Pfad zu übernehmen, pusht ein Maintainer sie erneut auf einen Branch des Repositorys.

!!! warning "Warum `pull_request_target` hier sicher ist"
    `pull_request_target` führt die Definition aus dem Default-Branch aus, der Pull-Request kann also weder den Check noch seine Liste ändern. Der Workflow checkt nichts aus und liest keinen Dateiinhalt. Er listet die geänderten Dateinamen über die Compare-API und vergleicht sie als reine Zeichenketten. Sein einziges Schreibrecht ist `statuses`, um das Ergebnis zu melden. Füge ihm keinen Checkout hinzu.

!!! warning "Den Status verlangen, nicht den Check-Run"
    Der Check-Run des Jobs heißt `fork-guard / Protected Paths`. Verlange diesen Namen nicht: Ein Fork kann einen Workflow mit einem gleichnamigen Job hinzufügen, der durchläuft, und dieselbe App meldet dann beide Check-Runs. Einen Commit-Status kann ein Fork nicht setzen, weil das Token seines `pull_request`-Laufs nur Leserechte hat.

!!! info "Den Kontext einführen"
    `pull_request_target` führt die Workflow-Datei aus dem Basis-Branch aus. Merge den Workflow vor oder zusammen mit der Änderung, die seinen Kontext verlangt. Die Branch-Protection ändert sich erst, wenn die Settings den Default-Branch erreichen, und dann liegt der Workflow schon dort.

---

## Cache der Hook-Umgebungen

Der Workflow cacht `~/.cache/pre-commit`, wo pre-commit die Hook-Umgebungen installiert. Der Cache-Key setzt sich aus dem Betriebssystem-Release des Runners, der installierten pre-commit-Version, dem Python-Installationspfad und einem Hash der `.pre-commit-config.yaml` zusammen. Ein neues Ubuntu-Image hinter `ubuntu-latest` oder eine neue pre-commit-Version startet deshalb einen frischen Cache, statt Umgebungen wiederherzustellen, die für ein anderes System gebaut wurden.

Wiederherstellen und Speichern sind getrennte Schritte. Der Workflow speichert den Cache nur in einem `pull_request`-Lauf, nur bei einem Cache-Miss und bevor `pre-commit run` irgendeinen Hook ausführt. Einen Cache, den ein Pull-Request-Lauf speichert, sieht nur dieser Pull-Request. Läufe auf dem Default-Branch, Pushes auf andere Branches und `pull_request_target`-Läufe stellen höchstens wieder her und speichern nie. So kann Hook-Code keine Hook-Umgebungen in den Cache des Default-Branches schreiben, aus dem jeder Branch des Repositorys wiederherstellt.

!!! info "Weniger Cache-Treffer"
    Der Default-Branch erhält nie einen gespeicherten Cache. Läufe auf dem Default-Branch und der erste Lauf jedes Pull-Requests installieren die Hook-Umgebungen von Grund auf, der nächste Lauf desselben Pull-Requests stellt sie wieder her. Ein Aufrufer, der den Workflow nur bei `push` auslöst, nutzt den Cache nie.

!!! warning "Restrisiko"
    Hook-Code läuft auf dem Runner und kann das Token lesen, mit dem der Runner den Cache-Dienst anspricht. Damit kann Hook-Code weiterhin jeden Cache-Eintrag im Scope des aktuellen Laufs schreiben, auf dem Default-Branch also im Scope des Default-Branches. Die Trennung von Wiederherstellen und Speichern schließt diesen Weg nicht. Das gelingt nur, wenn die Hooks isoliert vom Runner laufen, zum Beispiel in einem Container ohne den Runner-Kontext.

---

## Docker-Hub-Rate-Limits

Ein Hook mit `language: docker_image` zieht sein Image bei jedem Lauf, und pre-commit kann es nicht cachen: Diese Sprache setzt `ENVIRONMENT_DIR = None` mit `install_environment = no_install`, das Image bleibt also im Store des Docker-Daemons und landet nie unter `~/.cache/pre-commit` — dem einzigen Pfad, den dieser Workflow an `actions/cache` übergibt.

Ein anonymer Pull zählt gegen ein Budget, das an der Quell-IP hängt, und GitHub-gehostete Runner teilen sich ihre Ausgangsadressen plattformweit. Die Lane verbraucht damit ein Budget, das jedes andere Repository im selben Runner-Netz ebenfalls verbraucht — eine Rate-Limit-Ablehnung kann einen erforderlichen Check also aus einem Grund rot färben, der nichts mit dem Diff zu tun hat.

Zwei optionale Parameter verschieben die Zählung auf ein Konto-Budget:

| Parameter | Art | Default | Zweck |
| --- | --- | --- | --- |
| `dockerhub-username` | Input | `""` | Docker-Hub-Kontoname. Ein Benutzername ist nicht geheim, deshalb reist er als Input. Leer überspringt den Login-Schritt. |
| `dockerhub-token` | Secret | nicht gesetzt | Docker-Hub-Personal-Access-Token zu diesem Konto. Es muss den Scope „Public Repo Read-only“ haben, weil pre-commit-Hooks im selben Job es lesen können. |

Das Token gehört zu einer eigenen Docker ID, die nur die CI nutzt (ein Bot-Konto), nicht zu einer persönlichen, und bekommt ein Ablaufdatum und regelmäßige Rotation. Da Hook-Code es lesen kann, verbraucht ein Leck dann nur das Pull-Kontingent dieses Kontos und legt keine anderswo genutzte Identität offen. Aus demselben Grund persistiert der Workflow das Checkout-Token nicht (`persist-credentials: false`). Ein Hook, der von `origin` fetcht, funktioniert deshalb nur in einem öffentlichen Repository, und ein privater Aufrufer braucht einen eigenen Workflow.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  static:
    uses: nolte/gh-plumbing/.github/workflows/reusable-pre-commit.yaml@<full-commit-sha> # <release-tag>
    with:
      dockerhub-username: ${{ vars.DOCKERHUB_USERNAME }}
    secrets:
      dockerhub-token: ${{ secrets.DOCKERHUB_TOKEN }}
```

!!! info "Beide Parameter sind optional"
    Ein Aufrufer, der keinen von beiden übergibt, läuft exakt so wie vor ihrer Einführung: Der Login-Schritt wird übersprungen, die Pulls bleiben anonym. Ein Repository, dessen `.pre-commit-config.yaml` keinen `language: docker_image`-Hook deklariert, gewinnt nichts durch das Setzen.

!!! warning "Ein defektes Credential degradiert, es lässt den Lauf nicht scheitern"
    Der Login-Schritt trägt `continue-on-error`. Ein abgelaufenes Token, ein Token, das einem Fork-Pull-Request vorenthalten wird, oder ein Benutzername ohne Token fallen alle auf anonyme Pulls zurück und erzeugen eine Warning-Annotation. Hart zu scheitern würde die erforderliche Lane bei jedem Pull-Request rot färben — schlimmer als das Rate-Limit, das der Login vermeidet. Das Run-Log nennt immer den verwendeten Modus.

!!! question "Warum kein GHCR-Mirror?"
    Die Hooks auf einen Mirror zu zeigen, braucht ein `entry:`-Override und entkoppelt damit den Image-Tag vom `rev:` des Hooks. Genau dieses `rev:` beobachtet die Update-Automatisierung — der Mirror würde unbeobachtet altern.

---

## Workflow-Lint

`reusable-actionlint.yaml` führt zwei Prüfungen auf den Workflow-Dateien des aufrufenden Repositorys aus. [`actionlint`](https://github.com/rhysd/actionlint) meldet ungültige Workflow-Dateien. Die Digest-Prüfung lehnt danach jede externe `uses:`-Referenz ab, die nicht auf einen 40-stelligen Commit-Digest gepinnt ist. Sie läuft auch, wenn `actionlint` fehlgeschlagen ist, ein Lauf zeigt also die Befunde beider. Der Workflow braucht nur `contents: read`.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  actionlint:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-actionlint.yaml@<full-commit-sha> # <release-tag>
```

### Digest-Prüfung

Die Prüfung liest die versionierten Dateien `.github/workflows/*.yml` und `*.yaml` in der Wurzel des Repositorys und jede versionierte Datei, die genau `action.yml` oder `action.yaml` heißt. Sie schlägt bei einem Tag, einem Branch oder einem gekürzten Digest fehl, bei Actions wie bei Reusable Workflows, und nennt Datei und Zeile. Für `actions/*`, `github/*` und `nolte/*` gibt es keine Ausnahme. Lokale `./`-Referenzen bestehen.

Kein Input, keine `zizmor`-Konfiguration, kein Ignore-Kommentar und kein `.gitignore`-Eintrag nimmt eine Referenz aus. `fail_level` und `actionlint_flags` erreichen nur `actionlint`.

Um einen Befund zu beheben, pinnst du den Commit, auf den der Tag zeigt, und nennst den Tag in einem Kommentar dahinter. Renovate liest den Kommentar und aktualisiert beides:

```yaml
# abgelehnt
- uses: actions/checkout@<release-tag>
# akzeptiert
- uses: actions/checkout@<full-commit-sha> # <release-tag>
```

`git ls-remote https://github.com/actions/checkout '<release-tag>' '<release-tag>^{}'` gibt den Digest aus. Erscheinen zwei Zeilen, nimm die, die auf `^{}` endet.

!!! warning "Was die Prüfung nicht abdeckt"
    Die Prüfung liest keine Submodule und überspringt `docker://`-Referenzen. Sie schaut auch nicht in Actions von Dritten hinein: Eine Action, die du per Digest pinnst, kann selbst eine andere Action per Tag aufrufen. Eine Referenz mit zwei `@`-Zeichen, etwa `owner/action@<release-tag>@<full-commit-sha>`, besteht, weil `zizmor` nur den Text nach dem letzten liest. Ein Pull-Request kann außerdem den aufrufenden Workflow selbst ändern, zum Beispiel dessen Pin oder den ganzen Job.

!!! info "Eine Datei, die die Prüfung nicht lesen kann, lässt den Job fehlschlagen"
    Kann [`zizmor`](https://docs.zizmor.sh/) eine Workflow- oder Action-Datei nicht lesen, schlägt der Job mit `zizmor could not check the workflow and action files` fehl, statt die Datei zu überspringen. Benenne eine Datei namens `action.yml` oder `action.yaml`, die keine GitHub-Action ist, um oder verschiebe sie, und sorge dafür, dass jede Workflow-Datei gültiges YAML ist, das GitHub akzeptiert.

!!! info "Was der Job braucht"
    Der Job installiert `zizmor` in einer festen Version von PyPI und prüft die Prüfsumme. Er braucht Zugriff auf PyPI und einen x86_64-Linux-Runner, den der Workflow selbst wählt. Ein Ausfall von PyPI färbt den Job rot.

---

## Shell-Lint

`reusable-shellcheck.yaml` prüft Shell-Skripte mit [ShellCheck](https://www.shellcheck.net/). Der Workflow installiert ein festgelegtes ShellCheck-Release und prüft dessen Prüfsumme, bevor er es ausführt; die Version ändert sich also nur mit einem Release dieses Repositorys. Er prüft jede passende Datei, nicht nur die in einem Pull-Request geänderten, und meldet jeden Befund als Annotation: als Fehler, als Warnung oder, für die Stufen `info` und `style`, als Hinweis. Er braucht nur `contents: read` und schreibt nichts in den Pull-Request.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  shellcheck:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-shellcheck.yaml@<full-commit-sha> # <release-tag>
```

| Input | Standard | Zweck |
| --- | --- | --- |
| `fail_level` | `error` | Schweregrad, ab dem der Job fehlschlägt: `error`, `warning`, `info`, `any` oder `none`. Befunde darunter annotiert der Job, ohne fehlzuschlagen. |
| `path` | `.` | Basisverzeichnis der Suche, eines pro Zeile. Ein Pfad, den es nicht gibt, lässt den Job fehlschlagen. |
| `pattern` | `*.sh` | Dateinamensmuster der Skripte, eines pro Zeile. |
| `exclude` | `*/.git/*` | Pfadmuster, das ausgelassen wird, eines pro Zeile. Ein Wert ersetzt den Standard. |
| `check_all_files_with_shebangs` | `false` | Prüft zusätzlich jede Datei, deren erste Zeile `sh`, `bash`, `dash` oder `ksh` als Interpreter nennt, unabhängig vom Dateinamen. |
| `shellcheck_flags` | `--external-sources` | Flags für ShellCheck, an Leerzeichen und Zeilenenden getrennt. Das Ausgabeformat setzt der Workflow selbst. |

Der Job ist grün, wenn keine Datei passt. Ein Repository ohne Shell-Skripte kann den Workflow daher schon aufrufen, bevor es welche hat.

Der Workflow liefert kein Artefakt, derselbe Aufruf funktioniert also als Gate in einem Release-Pfad. Mit `needs:` vor den veröffentlichenden Job gesetzt, stoppt ein Befund ab `fail_level` die Veröffentlichung:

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

!!! info "Skripte in Workflow-Dateien"
    Der Workflow liest nur Skriptdateien. Die Shell in den `run:`-Blöcken von Workflow-Dateien deckt `reusable-actionlint.yaml` ab.

---

## Sicherheitsscan

`reusable-trivy.yaml` durchsucht die Dateien des aufrufenden Repositorys mit [Trivy](https://trivy.dev/) nach verwundbaren Abhängigkeiten und eingecheckten Secrets und lädt das Ergebnis in den Security-Tab hoch. Standardmäßig lässt ein Befund den Job nie fehlschlagen. Verlangst du in diesem Zustand den Check `security / Build`, belegt er nur, dass der Scan gelaufen ist, nicht, dass er nichts gefunden hat.

Mit `fail-on-findings: true` schlägt der Job bei kritischen Befunden fehl:

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  security:
    permissions:
      contents: read
      security-events: write # Upload in den Security-Tab
      actions: read # braucht der Upload in einem privaten Repository
    uses: nolte/gh-plumbing/.github/workflows/reusable-trivy.yaml@<full-commit-sha> # <release-tag>
    with:
      fail-on-findings: true
```

| Input | Standard | Zweck |
| --- | --- | --- |
| `fail-on-findings` | `false` | Lässt den Job bei einer Schwachstelle vom Schweregrad `CRITICAL` fehlschlagen, für die es eine korrigierte Version gibt, oder bei einem kritischen Secret, etwa einem AWS-Zugriffsschlüssel. Das Job-Log listet diese Befunde auf. |

Es entscheidet ein zweiter Scan nach dem Upload, ein roter Job hat seine Ergebnisse also trotzdem abgeliefert. Niedrigere Schweregrade lassen den Job nicht fehlschlagen, obwohl der Security-Tab sie zeigt. Auch eine Schwachstelle ohne korrigierte Version lässt ihn nicht fehlschlagen, und der Security-Tab führt sie nicht auf.

Bei Pull-Requests aus Forks und von Dependabot hat das Token nur Leserechte, deshalb überspringt der Workflow den Upload. Mit `fail-on-findings: true` beurteilt der Check sie trotzdem, und nur das Job-Log zeigt ihre Befunde.

### Einen Befund akzeptieren

Aktualisiere zuerst die Abhängigkeit, oder entferne und widerrufe das Secret. Um einen Befund bewusst zu akzeptieren, trägst du seine ID in eine Datei `.trivyignore` in der Wurzel des Repositorys ein, eine ID pro Zeile, mit dem Grund in einem Kommentar:

```text title=".trivyignore"
# <Grund>
<CVE-ID>
```

Das Job-Log zeigt die ID; bei einem Secret ist es der Name in Klammern, etwa `aws-access-key-id`. Ein Eintrag gilt für das ganze Repository, die ID eines Secrets nimmt also jedes Secret dieses Typs aus. Der Eintrag entfernt den Befund auch aus dem Upload in den Security-Tab.

!!! warning "Änderungen an `.trivyignore` und `trivy.yaml` prüfen"
    Ein Pull-Request kann seinen eigenen Eintrag in `.trivyignore` mitbringen und den Check damit grün färben. Er kann den Scan auch über eine `trivy.yaml` in der Wurzel des Repositorys einschränken, zum Beispiel mit `scan.skip-files`, `ignore-policy` oder `vulnerability.ignore-status`. Gegen diese Datei legt der Workflow nur die Scanner, die Pakettypen und den Schweregrad fest. Prüfe Änderungen an beiden Dateien im Review.

!!! info "Der Check kann ohne Codeänderung rot werden"
    Jeder Lauf lädt die aktuelle Schwachstellendatenbank herunter. Eine neu veröffentlichte kritische Schwachstelle kann einen Job fehlschlagen lassen, der am Vortag noch bestanden hat. Kann der zweite Scan nicht zu Ende laufen, schlägt der Job mit `Trivy could not scan the repository` fehl, statt zu bestehen. Schlägt der erste Scan fehl, endet der Job dort mit der Meldung von Trivy selbst, gleich was der Input sagt.

---

## Terraform-Prüfungen

`reusable-terraform-checks.yaml` führt die in Terraform eingebauten Prüfungen auf einem Modul aus. Der Workflow installiert ein festgelegtes Terraform-Release mit [hashicorp/setup-terraform](https://github.com/hashicorp/setup-terraform) und führt im Verzeichnis des Moduls vier Schritte aus, von denen jeder den Job für sich fehlschlagen lässt:

1. `terraform fmt -check -recursive -diff` prüft die Formatierung des Moduls und aller Verzeichnisse darunter.
2. `terraform init -backend=false -input=false` installiert die Provider. Er liest keinen State.
3. `terraform validate` prüft die Konfiguration.
4. `terraform test` führt die `*.tftest.hcl`-Dateien des Moduls aus.

Der Job gibt Terraform keine Zugangsdaten. Ein Test mit `mock_provider` läuft ohne sie; ein Test, der einen echten Provider aufruft, schlägt fehl. Der Workflow braucht nur `contents: read`. `reusable-tf-lint.yaml` führt `tflint` aus (siehe [Terraform-Lint](#terraform-lint)) und deckt diese Prüfungen nicht ab.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  terraform-checks:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-terraform-checks.yaml@<full-commit-sha> # <release-tag>
    with:
      working_directory: terraform/my-module
```

| Input | Standard | Zweck |
| --- | --- | --- |
| `working_directory` | erforderlich | Verzeichnis des Moduls, relativ zur Wurzel des Repositorys. Ein Verzeichnis, das es nicht gibt oder das keine `*.tf`- oder `*.tf.json`-Datei enthält, lässt den Job fehlschlagen. |
| `terraform_version` | `1.17.3` | Zu installierendes Terraform-Release. Der Standard ist eine feste Version, nie `latest`. Renovate schlägt eine Anhebung als Pull Request in diesem Repository vor. Wer auf einen Tag pinnt, bekommt einen neuen Standard erst mit einem neuen Tag. |

!!! info "`mock_provider` braucht Terraform 1.7"
    `terraform test` mit einem `mock_provider`-Block braucht Terraform 1.7 oder neuer, ebenso `init` und `validate` in einem Verzeichnis, das einen solchen Test enthält. Wer `terraform_version` setzt, wählt 1.7 oder neuer. Das `required_version` des Moduls selbst darf niedriger bleiben: Es gilt für die Nutzer des Moduls, die seine Tests nicht ausführen.

In diesem Repository prüft der Job `terraform/portfolio-app` beim Öffnen, Aktualisieren und Wiedereröffnen eines Pull-Requests, bei jedem Push auf `develop` und `master` und bei einem manuellen Lauf. Er ist kein Required Check. Ein Ausfall der Registry während `init` färbt ihn rot, blockiert aber keinen Merge.

---

## Terraform-Lint

`reusable-tf-lint.yaml` prüft Terraform-Quellen mit [`tflint`](https://github.com/terraform-linters/tflint). Standardmäßig läuft der Workflow auf drei Runnern, je einem Ubuntu-, macOS- und Windows-Runner. Jeder Zweig installiert ein festgelegtes `tflint`-Release mit [terraform-linters/setup-tflint](https://github.com/terraform-linters/setup-tflint), führt `tflint --init` aus, um die Plugins zu installieren, die die `tflint`-Konfiguration nennt, und dann `tflint -f compact` in der Wurzel des Repositorys. Ein Befund lässt den Zweig fehlschlagen.

`tflint --init` lädt die Plugins mit dem Secret `token` herunter, das hält das Rate-Limit der GitHub-API fern. Das Plugin-Verzeichnis landet in einem Cache, dessen Schlüssel das Betriebssystem, die Architektur und das OS-Release des Runners, die `tflint`-Version und einen Hash der Konfigurationsdatei enthält. Nur ein `pull_request`-Lauf speichert den Cache, und nur bei einem Fehltreffer; jeder andere Lauf stellt höchstens wieder her. Der Workflow braucht nur `contents: read`.

```yaml title=".github/workflows/build-static-tests.yaml"
jobs:
  tflint:
    permissions:
      contents: read
    uses: nolte/gh-plumbing/.github/workflows/reusable-tf-lint.yaml@<full-commit-sha> # <release-tag>
    secrets:
      token: ${{ secrets.GITHUB_TOKEN }}
```

| Input | Standard | Zweck |
| --- | --- | --- |
| `tflint_version` | siehe Workflow | Zu installierendes `tflint`-Release und Teil des Cache-Schlüssels. Der Standard ist eine feste Version. Renovate schlägt eine Anhebung als Pull Request in diesem Repository vor. Wer auf einen Tag pinnt, bekommt einen neuen Standard erst mit einem neuen Tag. |
| `config_path` | `.tflint.hcl` | Pfad zur `tflint`-Konfiguration. Ihr Hash ist Teil des Cache-Schlüssels; wer die Konfiguration woanders ablegt, setzt den Input, sonst unterscheidet der Schlüssel keine Konfigurationen mehr. |
| `os` | siehe Workflow | JSON-Array von Runner-Labels, ein Zweig pro Label. Der Standard enthält je ein Ubuntu-, macOS- und Windows-Label, jedes auf eine Version gepinnt. Renovate schlägt eine Anhebung als Pull Request in diesem Repository vor. Wer auf einen Tag pinnt, bekommt neue Labels erst mit einem neuen Tag. |

Wer Zweige weglassen will, übergibt die gewünschten Labels. Um zum Beispiel nur auf Ubuntu zu prüfen, übergibt man ein einziges Ubuntu-Label; das Label unten ist ein Beispiel, nicht der aktuelle Pin:

```yaml
    with:
      os: '["ubuntu-24.04"]'
```

!!! warning "Check-Namen folgen der OS-Familie"
    Jeder Zweig heißt nach der OS-Familie seines Labels, nicht nach dem Label selbst. Die Check-Namen bleiben `tflint (ubuntu-latest)`, `tflint (macos-latest)` und `tflint (windows-latest)`, gleich welche Version ein Label pinnt. Nur Labels, die mit `ubuntu-` oder `macos-` beginnen, landen in ihrer eigenen Familie; jedes andere Label, auch ein selbst gehostetes oder eigenes, ergibt `tflint (windows-latest)`. Wer einen Zweig weglässt, entfernt dessen Check aus den Required Checks seines Branch-Schutzes, sonst wartet jeder Pull Request auf einen Check, der nie kommt. Zwei Labels einer Familie erzeugen zwei Checks mit demselben Namen. Ein Wert, der kein JSON-Array ist, lässt den Lauf beim Aufklappen der Matrix fehlschlagen. Ein leeres Array `'[]'` lässt keinen Zweig zum Laufen übrig.

---

## Zentrale Konfiguration

```yaml title=".github/workflows/reusable-pre-commit.yaml"
{%
   include "../../../.github/workflows/reusable-pre-commit.yaml"
%}
```
