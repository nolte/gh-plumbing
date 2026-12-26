# Branch-Protection-Audit

Vergleicht die Branch-Protection, die ein Repository in `.github/settings.yml` **deklariert**, mit dem, was GitHub tatsächlich **durchsetzt**, und scheitert, wenn beides auseinanderfällt.

Der Fehler, den das Audit sucht, ist von Natur aus unsichtbar. Die Deklaration landet in der Datei, die Probot Settings App meldet nichts, und die Protection greift nie. Auffallen würde es erst bei einem Merge, der hätte blockiert werden müssen.

---

## Warum ein Skript und nicht eine Settings-Prüfung

Die Durchsetzung stammt aus **zwei unabhängigen Mechanismen**, und die Vereinigung beider entscheidet über einen Merge:

| Mechanismus | Endpunkt | Geschrieben von |
|---|---|---|
| klassische Branch-Protection | `/branches/{branch}/protection` | der Probot Settings App, aus `.github/settings.yml` |
| Repository- und Organisations-Rulesets | `/rules/branches/{branch}` | nicht von der Settings App |

Wer nur den ersten liest, meldet einen Branch als ungeschützt, während ein Ruleset ihn durchsetzt. Das Audit liest beide.

---

## Verwendung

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

| Input | Default | Wirkung |
|---|---|---|
| `repos` | `""` | Leerzeichengetrennte `owner/name`-Liste. Leer erfasst jedes nicht archivierte Repository des Owners, das kein Fork ist. |
| `branch` | `develop` | Der Branch, dessen Protection verglichen wird. |
| `app-id` | `""` | Numerische App-ID. Für einen portfolio-weiten Lauf nötig, den ein einfacher `GITHUB_TOKEN` nicht leisten kann. |

!!! tip "Zeitgesteuert laufen lassen, nicht am Pull Request"
    Der Fehler ist Drift über die Zeit. Protection, die einmal griff, kann aufhören zu greifen, und kein Commit markiert den Moment. Wöchentlich genügt; ein täglicher Lauf erzieht die Leserschaft dazu, ihn zu übersehen.

---

## Das Verdikt lesen

| Status | Bedeutung |
|---|---|
| `ok` | Alles Deklarierte wird durchgesetzt, von einem der beiden Mechanismen. |
| `drift` | Ein deklarierter Kontext wird von keinem durchgesetzt. Genau dafür gibt es das Audit. |
| `unprotected` | Kontexte sind deklariert, und nichts setzt irgendetwas durch. |
| `unparsable` | Die `.github/settings.yml` des Repositorys lässt sich nicht dekodieren, ist kein gültiges YAML oder ergibt etwas anderes als ein Settings-Mapping, etwa eine Liste, einen Branch-Eintrag, der kein Mapping ist, einen Wert unter `contexts` oder `checks`, der keine Liste ist, oder einen leeren Kontextnamen. Dasselbe gilt für eine Datei, die leer ist oder nur Kommentare enthält, und für eine, zu der die API keinen Inhalt liefert, was sie bei einer Datei über 1 MB tut. Was das Repository deklariert, bleibt unbekannt, oder es ist nichts, was der Audit vergleichen kann. Der Bericht zitiert nichts aus der Datei. |
| `unreadable` | Mindestens ein Endpunkt hat den Lesezugriff verweigert, ein Teil der Antwort bleibt also unbekannt. Auch ein Repository, das mit „nicht gefunden“ (404) antwortet, ist `unreadable`: So antwortet GitHub für ein privates Repository, das der Token nicht erreicht. Der Lauf meldet das mit einer Warnung und scheitert nicht daran. |
| `no-settings` | Das Repository hat keine `.github/settings.yml`. Der Audit liest das Repository selbst, um zu bestätigen, dass es für den Token existiert. |

Eine Deklaration nennt ihre Kontexte unter `required_status_checks`, als `contexts` oder als `checks`. Der Audit liest beide und zählt einen mehrfach genannten Kontext einmal, auf der deklarierten wie auf der durchgesetzten Seite.

`unreadable` ist nicht `unprotected`. Ein verweigerter Lesezugriff sagt nichts über den Branch aus, und ihn als ungeschützt zu melden schickt jemanden los, um ein korrekt konfiguriertes Repository zu „reparieren".

!!! warning "Die Portfolio-App kann klassische Protection nicht lesen"
    Das Lesen klassischer Branch-Protection erfordert `administration: read`, der Ruleset-Endpunkt nicht. Die Portfolio-App hat absichtlich keine `administration`-Berechtigung, siehe das [Setup](../portfolio-app/setup.md). Mit ihrem Token bleibt die klassische Hälfte unbekannt. Ein Repository, dessen deklarierte Kontexte kein Ruleset abdeckt, ist dann `unreadable`, die Ruleset-Kontexte werden mitgezählt. Siehe [Issue #387](https://github.com/nolte/gh-plumbing/issues/387).

    `unreadable` lässt den Lauf nicht scheitern. Die Zusammenfassung zählt es getrennt von den Fehlern, und der Lauf gibt eine Warnung mit der Anzahl aus. Der Lauf scheitert weiterhin, wenn ein Repository `drift`, `unprotected` oder `unparsable` ist, und wenn in keinem erfassten Repository `.github/settings.yml` gelesen wurde, denn ein solcher Lauf prüft nichts. Eine Datei, die dem Token verweigert wurde, gilt als ungelesen, ebenso eine `unparsable` und die Datei eines Repositorys, das mit „nicht gefunden“ antwortet; eine fehlende Datei in einem Repository, das der Token liest (`no-settings`), gilt als gelesen. Er scheitert auch, wenn das API-Rate-Limit erreicht ist, ein Request 30 Sekunden lang keine Antwort erhält oder seine Verbindung verliert, ein Request-Pfad keine gültige URL ist, die API mit einem unerwarteten Status antwortet, eine Antwort kein JSON ist oder zu tief verschachtelt ist, um dekodiert zu werden, ein Ruleset-Lesezugriff etwas anderes als eine Liste oder eine Regel liefert, die der Audit nicht lesen kann, ein Lesezugriff auf die klassische Protection etwas anderes als ein Protection-Mapping liefert, die Repository-Liste des Owners verweigert wird, nichts liefert oder keine Liste von Repositorys ist, der Lesezugriff auf ein Repository ohne Settings-Datei etwas anderes als ein Repository liefert, ein Listen-Lesezugriff mehr als 100 volle Seiten umfasst oder die Commons-Datei fehlt, leer ist, ohne Inhalt geliefert wird, mit dem Token nicht lesbar, kein gültiges YAML oder kein Settings-Mapping ist. Das Flag `--exit-zero` des Skripts, gedacht für eine einmalige Bestandsaufnahme, unterdrückt die scheiternden Status, aber keinen der übrigen Gründe. Siehe [Issue #490](https://github.com/nolte/gh-plumbing/issues/490).

---

## Zentrale Konfiguration

```yaml title=".github/workflows/reusable-branch-protection-audit.yaml"
{%
   include "../../../.github/workflows/reusable-branch-protection-audit.yaml"
%}
```
