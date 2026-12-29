# ADR-001: Die Schreibstrategie für den Präsentationsbranch aus dem Ziel ableiten

**Status:** Überarbeitet (2026-09-14, 2026-12-09, 2026-12-11, 2026-12-29) · **Issues:** [#384](https://github.com/nolte/gh-plumbing/issues/384), [#414](https://github.com/nolte/gh-plumbing/issues/414), [#524](https://github.com/nolte/gh-plumbing/issues/524), [#525](https://github.com/nolte/gh-plumbing/issues/525), [#540](https://github.com/nolte/gh-plumbing/issues/540), [#671](https://github.com/nolte/gh-plumbing/issues/671)

!!! warning "Was diese Überarbeitung ändert"
    Die ursprüngliche Entscheidung — immer mit `force-with-lease` zurücksetzen —
    ging davon aus, dass eine Strategie für jeden Präsentationsbranch genügt.
    Das trifft nicht zu. Das Zurücksetzen löst ein Linear-History-Ruleset und
    scheitert selbst an einem Branch, der Force-Pushes verbietet — genau die
    Konfiguration, die der `master` dieses Repositories trägt. Zwei Releases
    liefen grün durch, während `master` auf `v1.1.26` stehen blieb. Die
    Entscheidung unten wählt jetzt je Ziel; der ursprüngliche Text bleibt unter
    „Abgelöste Entscheidung" erhalten, weil seine Begründung weiterhin erklärt,
    warum auch der Merge allein nicht ausreicht.

!!! warning "Was die Überarbeitung zu #524 ändert (2026-12-09)"
    Der Workflow versucht jetzt zuerst einen Fast-Forward. Ein Ziel, das ein
    Vorfahre des Release-Commits ist, wird mit einem einfachen Push bewegt:
    ohne Force, ohne Merge-Commit. Linear History und ein Verbot von
    Force-Pushes erlauben diesen Push beide, die Strategie hängt also nicht
    mehr davon ab, was der Schritt über das Ziel lesen kann. Der Schritt
    beurteilt jedes Lesen der Protection am Exit-Status von `gh api`, nicht an
    dessen Ausgabe. Vorher sah eine nicht lesbare klassische Protection wie
    „keine Einschränkungen" aus. Der Workflow versuchte dann einen Merge auf
    einem Linear-History-Branch, und GitHub lehnte ihn mit 409 ab, obwohl ein
    Fast-Forward ihn bewegt hätte. So geschehen beim Release `v0.1.0` von
    `kamerplanter-appliance` am 2026-12-07. Das kehrt die unten verworfene
    Alternative „Nur Fast-Forward" nicht um: Der Fast-Forward ist jetzt die
    erste Wahl, Merge und Reset bleiben die Rückfallebenen für ein Ziel, das
    divergiert ist.

!!! warning "Was die Überarbeitung zu #525 ändert (2026-12-09)"
    Eine Pull-Request-Pflicht hält den Workflow nicht mehr vor dem Schreiben
    an. Das gilt für eine `pull_request`-Ruleset-Regel und für klassisch
    verlangte Pull-Request-Reviews. GitHub nimmt unter beiden einen direkten
    Push von einem Actor an, der sie umgehen darf. Der Workflow sieht keine
    Bypass-Actors, also versucht er den Schreibzugriff und lässt GitHub
    entscheiden. Lehnt GitHub ihn ab, scheitert der Lauf mit einer Diagnose.
    Sie nennt die gelesene Pflicht und eine Abhilfe, die sie aufheben kann.
    Vorher verweigerte der Lauf sofort und empfahl einen Bypass-Actor, der
    dann nichts bewirkte. Ein Ziel, das den Release-Commit schon enthält,
    bleibt jetzt, wo es ist. Vorher setzte der erneute Lauf eines älteren
    Tags ein solches Ziel zurück oder rief `/merges` ohne etwas zu mergen auf.
    Die Ruleset-Regeln werden jetzt über alle Seiten gelesen.

!!! warning "Was die Überarbeitung zu #540 ändert (2026-12-11)"
    Ein Ziel, das allein durch Rulesets geschützt ist, gilt nicht mehr als
    Ziel mit nicht lesbarer klassischer Protection. Die Branch-Antwort meldet
    dafür `protection.enabled: false`, und der Workflow nimmt das als „keine
    klassische Protection". Ein solches Ziel wird jetzt gemergt, wo seine
    Regeln Merge-Commits erlauben, und zurückgesetzt, wo sie Merges verbieten,
    aber Force-Pushes erlauben. Vorher lief der Merge als unbestätigt, und das
    Zurücksetzen wurde verweigert.

!!! warning "Was die Überarbeitung zu #671 ändert (2026-12-29)"
    Ein propagiertes Release kann Workflow-Dateien enthalten, und dieser
    Eintrag hält jetzt fest, was das voraussetzt. Der Fast-Forward, das Anlegen
    des Branches und das Zurücksetzen sind Pushes. GitHub lehnt einen Push, der
    eine Datei unter `.github/workflows/` anlegt oder ändert, von einem
    App-Token ohne die `workflows`-Berechtigung ab. Die Portfolio-App hält
    deshalb `Workflows: Read and write`, siehe das
    [Setup](../portfolio-app/setup.md), und unter den Reusables dieses
    Releases fordert nur das Token dieses Workflows sie an. `GITHUB_TOKEN` kann sie nie halten. Gemessen an
    `nolte/claude-goose`, Run 51968675142, `v0.1.0` mit dem Reusable auf
    `v3.0.0`: Das Release enthielt sechs Workflow-Dateien, und GitHub
    antwortete mit `GH013`. Die Antwort lautete
    ``refusing to allow a GitHub App to create or update workflow `.github/workflows/automerge.yml` without `workflows` permission``.
    Das Ziel bewegte sich nicht. Der Lauf nannte eine
    `pull_request`-Regel als wahrscheinliche Ursache. Die Diagnose nennt jetzt
    die fehlende Berechtigung, wenn GitHubs Antwort sie nennt. Die
    `/merges`-API bewegte Workflow-Dateien ohne die Berechtigung, im Run
    51946184067 dieses Repositories für `v3.1.0`. Zwei Dinge sind nicht
    belegt: ob `/merges` generell ausgenommen ist, und ob der Ruleset-Bypass
    für `nolte/claude-goose` genügt, sobald die App die Berechtigung hält. Ein
    erneuter Lauf von Run 51968675142 klärt das zweite.

## Kontext

Nach einem Release aktualisiert `reusable-release-cd-refresh-master.yml` den
Präsentationsbranch (`main` oder `master`), damit er dem neuesten Release folgt.
Bisher geschah das mit `devmasx/merge-branch`, das die GitHub-`merges`-API
aufruft. Diese API erzeugt einen Merge-Commit.

Ein Consumer, dessen Präsentationsbranch ein Linear-History-Ruleset trägt, weist
den Aufruf ab:

```text
POST /repos/nolte/workstation/merges: 409
This branch must not contain merge commits.
```

Das Release selbst wird veröffentlicht und die Doku ausgeliefert. Nur der
Präsentationsbranch bleibt stehen, weshalb der Fehler leicht übersehen wird.

Der Branch driftet zudem. In diesem Repository trägt `master` synthetische
Merge-Commits, die es auf `develop` nie gab, und `master` ist kein Ancestor von
`develop`. Ein einfacher Fast-Forward-Push wird deshalb ebenfalls abgewiesen.

Zwei reale Consumer-Konfigurationen verbieten Gegensätzliches:

| Regel am Ziel | Verbietet | Bricht |
|---|---|---|
| Linear History | Merge-Commits | den `/merges`-API-Aufruf |
| keine Force-Pushes | History-Rewrites | den `force-with-lease`-Push |
| `pull_request`-Ruleset-Regel oder klassisch verlangte Reviews | direkte Schreibzugriffe eines Actors ohne Bypass | alle drei Schreibwege, auch den Fast-Forward |

Eine Erhebung der vier Präsentationsbranches im Portfolio fand drei mit einer
`pull_request`-Regel, davon zwei **ganz ohne Bypass-Actor** — dorthin schreibt
kein Credential, das dieser Workflow halten kann.

## Entscheidung

Zuerst Fast-Forward. Ist das Ziel ein Vorfahre des Release-Commits, wird der
Release-Commit ohne `--force` gepusht. Das braucht weder einen Merge-Commit noch
einen Rewrite und hängt daher nicht von der Protection des Ziels ab. Ein Ziel,
das den Release-Commit schon enthält, wird gar nicht bewegt. Das passiert, wenn
das Release eines älteren Tags erneut läuft. Es zu bewegen, würde den Branch
zurückspulen, und ein Merge hätte nichts hinzuzufügen.

Eine Pull-Request-Pflicht überspringt den Schreibzugriff nicht. Gemeint ist eine
`pull_request`-Ruleset-Regel oder klassisch verlangte Pull-Request-Reviews.
GitHub nimmt darunter einen direkten Schreibzugriff von einem Actor auf ihrer
Bypass-Liste an, und diese Liste liest der Workflow nicht. Also versucht er den
Fast-Forward oder die Rückfallebene unten, und GitHub entscheidet. Ein
gescheiterter Schreibzugriff lässt den Lauf mit einer Diagnose scheitern. Sie
nennt die Pflicht als wahrscheinliche Ursache, es sei denn, GitHubs Antwort
nennt eine fehlende `workflows`-Berechtigung: Dann nennt die Diagnose
stattdessen diese ([#671](https://github.com/nolte/gh-plumbing/issues/671)). Dazu
nennt sie die Abhilfe, falls die Pflicht die Ursache ist: den Actor des Tokens auf die Bypass-Liste setzen, die Pflicht
lockern oder den Branch nicht mehr aktualisieren. Außerdem zitiert sie die
Antwort, denn ein Merge-Konflikt, ein bewegtes Ziel oder ein Netzwerkfehler
lässt den Schreibzugriff ebenso scheitern. Hat der Workflow keine solche Pflicht
gelesen, nennt die Diagnose, was er nicht lesen konnte, als mögliche Ursache.

Ist das Ziel divergiert, seine Protection lesen und die Rückfallebene daraus
wählen:

- **Merge-Commits erlaubt** → die `/merges`-API. Bevorzugt, wenn beides ginge,
  weil sie den Branch ergänzt statt ihn umzuschreiben.
- **Merge verboten, Force-Push erlaubt** → `force-with-lease`-Push des
  Release-Tags, die Strategie dieser ADR in ihrer ursprünglichen Fassung. Nur
  wenn klassische Protection und Rulesets beide gelesen wurden: Ein Reset
  verwirft History und läuft daher nie auf einer Unbekannten.
- **klassische Protection nicht lesbar, Rulesets lesbar und ohne
  Linear-History-Regel** → trotzdem die `/merges`-API. Der Merge ergänzt den
  Branch nur, und GitHub erzwingt Linear History serverseitig; schlimmstenfalls
  wird der Merge abgelehnt. Seine Fehlermeldung nennt die nicht lesbare
  Protection als wahrscheinliche Ursache.
- **sonst** → verweigern, ohne zu schreiben, mit einer Diagnose, die die
  blockierende Regel oder den nicht lesbaren Endpunkt benennt, und den Lauf
  scheitern lassen. Nicht lesbare Rulesets lassen nur den Fast-Forward übrig.

Beide Mechanismen werden konsultiert, denn klassische Branch-Protection und
Rulesets sind unabhängig voneinander und jeder kann jede Operation verbieten.
Ein nicht lesbarer Endpunkt gilt als unbekannt, nie als erlaubend: aus einem
fehlgeschlagenen Lesen auf „ungeschützt" zu schließen ist genau der Fehler, den
[#421](https://github.com/nolte/gh-plumbing/issues/421) im Branch-Protection-Audit
gefunden hat. Ein Lesen gilt nach dem Exit-Status von `gh api` als erfolgreich,
denn bei einem HTTP-Fehler schreibt `gh` den Fehler-Body auf die
Standardausgabe ([#524](https://github.com/nolte/gh-plumbing/issues/524)).
Die Ruleset-Regeln werden über alle Seiten gelesen. Eine Seite, die keine Liste
ist, macht das ganze Lesen unbekannt
([#525](https://github.com/nolte/gh-plumbing/issues/525)).

Ein Branch, der allein durch Rulesets geschützt ist, hat keine klassische
Protection, und der Schritt erkennt das an der Branch-Antwort: Sie meldet
`protected: true`, weil ein Ruleset greift, und `protection.enabled: false`
([#540](https://github.com/nolte/gh-plumbing/issues/540)). Nur das
JSON-Boolean `false` zählt. Ein fehlendes Feld, `null` oder jeder andere Wert
führt wie bisher zum Protection-Endpunkt. Klassische Protection bleibt daher
nur dort nicht lesbar, wo es sie gibt und dem Token `administration: read`
fehlt.

Wäre dieses Feld je falsch, wählte der Schritt einen Schreibzugriff, den die
klassische Protection verbieten könnte. Für die meisten Tokens lehnt GitHub
einen solchen Schreibzugriff serverseitig ab, und der Lauf scheitert: ein
abgelehnter Push über den Verweigerungsschritt, der die Aktualisierung als nicht
bestätigt meldet, ein abgelehnter Merge über die eigene Fehlermeldung des
Aktualisierungsschritts. Die Ausnahme ist ein Token, dessen Actor die Protection
umgehen darf, etwa ein Admin-Token, solange die Protection nicht für
Administratoren gilt, oder ein Actor mit einer Bypass-Erlaubnis. Von ihm nimmt
GitHub womöglich einen Schreibzugriff an, den die Protection anderen verbietet.
Vor dieser Überarbeitung las ein Admin-Token den Protection-Endpunkt, und der
Schritt hielt sich an das Gelesene; ein Token, das ihn nicht lesen konnte,
setzte nie zurück.

### Was jedes Lesen braucht und wie das festgestellt wurde

| Lesen | Berechtigung | Beleg |
|---|---|---|
| `GET /repos/{owner}/{repo}/branches/{branch}`, einschließlich `protection.enabled` | Repository-Berechtigung „Contents" (read) laut GitHubs REST-Doku „Get a branch"; keine für ein öffentliches Repository | Gemessen am 2026-12-11 ohne Token: `nolte/vale-style` `develop`, nur Rulesets, meldet `protected: true` und `protection.enabled: false`; `nolte/gh-plumbing` `master` und `develop`, klassische Protection, melden `protected: true` und `protection.enabled: true`. Gemessen am 2026-12-11 über 66 geschützte Branches in 38 öffentlichen Repositories eines Accounts: Die 59 mit klassischer Protection melden alle `enabled: true`, 27 davon ohne verlangte Status-Checks; die 7 allein durch Rulesets geschützten melden alle `enabled: false`, und `/protection` antwortet für jeden mit 404. **Nicht gemessen:** private Repositories, auch mit einem Token, das nur Contents read hält; Organisations-Repositories; klassische Regeln mit Wildcard-Muster; GitHub Enterprise Server. |
| `GET /repos/{owner}/{repo}/branches/{branch}/protection` | Repository-Berechtigung „Administration" (read) laut GitHubs REST-Doku „Get branch protection" | Gemessen am 2026-12-11 auf `nolte/vale-style` `develop`, nur Rulesets: 404 „Branch not protected" für einen Admin, 401 ohne Token. |
| `GET /repos/{owner}/{repo}/rules/branches/{branch}` | Repository-Berechtigung „Metadata" (read) laut GitHubs REST-Doku „Get rules for a branch"; keine für ein öffentliches Repository | Gemessen am 2026-12-11 auf `nolte/vale-style` `develop`: 200 ohne Token. |

## Erwogene Alternativen

**Die Release-App vom Ruleset ausnehmen.** In der ursprünglichen Entscheidung
verworfen und als *alleinige* Antwort weiterhin verworfen — es höhlt eine Regel
aus, die der Consumer bewusst gesetzt hat, und muss in jedem Repository
wiederholt werden. Für ein einzelnes Ziel bleibt es die richtige
Operator-Maßnahme, und die Fehlermeldung sagt das auch. Seit #525 versucht der
Workflow den Schreibzugriff auch unter einer Pull-Request-Pflicht, eine solche
Ausnahme wirkt also.

**Die Bypass-Actors vor dem Schreiben lesen.** In #525 verworfen. GitHub liefert
die `bypass_actors` eines Rulesets nur einem Aufrufer mit Schreibzugriff auf
dieses Ruleset. Dieselbe Antwort enthält `current_user_can_bypass` mit den
Werten `always`, `pull_requests_only`, `never` oder `exempt`. Ob dieses Feld für
`GITHUB_TOKEN` oder ein App-Installation-Token eine verwertbare Antwort gibt,
wurde nicht geprüft. Den Schreibzugriff zu versuchen, braucht beides nicht:
GitHub wendet seine eigenen Regeln an, und ein gescheiterter Schreibzugriff lässt
den Lauf weiterhin mit einer Diagnose scheitern.

**Dokumentieren, dass Consumer kein Linear-History-Ruleset setzen dürfen.**
Verworfen. Es verlagert eine Einschränkung auf den Consumer, statt das geteilte
Werkzeug zu reparieren.

**Die Kaskade abschaffen und Consumer auf den Release-Tag verweisen.** In
[#414](https://github.com/nolte/gh-plumbing/issues/414) erwogen und hier nicht
gewählt. Es beseitigt die Fehlerklasse vollständig, statt sie zu umgehen, ändert
aber portfolio-weit die Bedeutung von `master` — eine größere Entscheidung als
die, die diese ADR trifft.

**Nur Fast-Forward.** Verworfen. Das funktioniert nur, wenn der
Präsentationsbranch nie divergiert, und der `master` dieses Repositories trägt
bereits synthetische Merge-Commits, die es auf `develop` nie gab. Die
Überarbeitung zu #524 macht den Fast-Forward zur ersten Wahl, nicht zur
einzigen: Ein divergiertes Ziel fällt weiterhin auf Merge oder Reset zurück,
diese Ablehnung bleibt also bestehen.

## Folgen

Der Fehlschlag ist jetzt laut. Ein Ziel, das der Workflow nicht beschreiben
kann, lässt den Lauf scheitern und benennt die blockierende Regel, statt einen
veralteten Präsentationsbranch hinter einem grünen Release zurückzulassen — der
Zustand, den `v2.0.0` und `v2.0.1` beide erreichten und der sechs Wochen
unbemerkt blieb.

Unter einer Pull-Request-Pflicht macht ein Lauf ohne Bypass einen abgelehnten
Schreibversuch, bevor er scheitert; geschrieben wird nichts. Mit Bypass bewegt
sich der Branch. Der erneute Lauf des Releases eines älteren Tags lässt den
Branch, wo er ist, und bleibt grün.

Consumer, deren Präsentationsbranch Merge-Commits erlaubt, sehen bei jedem
Release keinen History-Rewrite mehr, sondern wieder einen Merge-Commit wie vor
#404. Nur die Branches, die Merges verbieten, behalten das Zurücksetzen.

Ein Aufrufer, der nur `GITHUB_TOKEN` übergibt, kann die klassische
Branch-Protection meist nicht lesen, denn dieser Endpunkt verlangt
`administration: read`. Das Token der Portfolio-App kann sie ebenso wenig lesen:
Die App hat absichtlich keine `administration`-Berechtigung, siehe das
[Setup](../portfolio-app/setup.md). Das betrifft nur ein Ziel mit klassischer
Protection: Ein Ziel, das allein durch Rulesets geschützt ist, erkennt der
Workflow an der Branch-Antwort als Ziel ohne sie. Für ein Ziel, das sich noch
per Fast-Forward bewegen lässt, spielt es ebenfalls keine Rolle. Für ein
divergiertes Ziel, dessen klassische Protection der Lauf nicht lesen kann,
versucht er den Merge, wenn die lesbaren Rulesets keine Linear History
verlangen, und setzt nie zurück. Lehnt GitHub diesen Merge ab oder verlangt ein
Ruleset Linear History, scheitert der Lauf und nennt die wahrscheinliche Ursache
und was der Aufrufer dagegen tun kann. Ein Ziel, das zurück auf die
Release-History gebracht wird, kommt wieder per Fast-Forward voran, sofern keine
Anforderung direkte Schreibzugriffe darauf verbietet.

Ein Release, das eine Datei unter `.github/workflows/` anlegt oder ändert,
bewegt sich per Push nur mit einem Token, das die `workflows`-Berechtigung der
App hält ([#671](https://github.com/nolte/gh-plumbing/issues/671)). Ein Aufrufer, der
nur `GITHUB_TOKEN` übergibt, kann ein solches Release nicht pushen: Dieses Token
kann die Berechtigung nie halten. Die App hält sie seit dem 2026-12-29, und
jedes andere Reusable, das das App-Token mintet, fordert einen festen Satz ohne
sie an, siehe das [Setup](../portfolio-app/setup.md). Der Merge-Pfad bewegte
Workflow-Dateien in einem gemessenen Lauf ohne die Berechtigung. Ob das generell
gilt, ist nicht belegt.

Ein per Merge aktualisiertes Ziel bleibt divergiert: Der Merge-Commit erreicht
`develop` nie, also nimmt jedes spätere Release wieder den Merge-Pfad. Den
unbestätigten Merge zu verweigern, ließe daher jedes Release eines solchen
Consumers scheitern; deshalb versucht der Workflow ihn.

Der Verzicht auf `devmasx/merge-branch` übersteht die Überarbeitung: Der
Merge-Pfad ruft die `/merges`-API direkt auf, die Third-Party-Action bleibt also
aus einem Schritt heraus, der `contents: write` gegen einen geschützten Branch
hält.

Wer lokale Commits auf einem Präsentationsbranch hält, muss sie weiterhin vor
einem Release verschieben. Dieser Branch ist als automatisch aktualisiert
dokumentiert und nicht als Ort zum Committen, und der Reset-Pfad schreibt ihn
nach wie vor um.

## Abgelöste Entscheidung (2026-08-01)

Erhalten, weil ihre Begründung weiterhin erklärt, warum auch ein Merge allein
nicht genügt — ein Linear-History-Ruleset weist den `/merges`-Aufruf rundweg ab:

> Den Merge durch einen `force-with-lease`-Push des Release-Tags auf den
> Zielbranch ersetzen. Der Lease-Wert stammt aus dem Lesen der Ziel-Ref
> unmittelbar vor dem Push, sodass eine nebenläufige Aktualisierung abbricht
> statt Daten zu verlieren.

Ihre benannten Folgen galten, wie sich zeigte, nur für ein Ziel, das
Force-Pushes erlaubt: dass der Präsentationsbranch zum exakten Spiegel des
Release-Tags wird und das Zurücksetzen die synthetischen Merge-Commits des alten
Mechanismus verwirft. Auf einem Ziel, das Force-Pushes verbietet, geschah nichts
davon — der Push wurde abgewiesen und der Branch blieb, wo er war.
