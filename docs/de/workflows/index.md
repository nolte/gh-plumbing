# Workflows

Wiederverwendbare GitHub-Actions-Workflows liegen unter `.github/workflows/reusable-*.y{a}ml`. Konsumenten referenzieren sie über:

```yaml
uses: nolte/gh-plumbing/.github/workflows/reusable-<name>.yaml@<full-commit-sha> # <release-tag>
```

!!! warning "Den Commit-Digest eines Releases pinnen, niemals `@develop` oder einen bloßen Tag"

    `<full-commit-sha>` und `<release-tag>` sind bewusst Platzhalter. Wähle eine
    Version auf der [Releases-Seite](https://github.com/nolte/gh-plumbing/releases),
    schreibe den 40-stelligen Commit-Digest ihres Tags hinter das `@` und behalte
    den Tag im Kommentar dahinter, damit Renovate die Bumps vorschlagen kann.
    `git ls-remote https://github.com/nolte/gh-plumbing '<release-tag>^{}' '<release-tag>'`
    gibt den Digest aus; erscheinen zwei Zeilen, nimm die, die auf `^{}` endet.

    Ein Tag lässt sich nach deinem Review auf anderen Code verschieben, ein
    Digest nicht. `reusable-actionlint.yaml` lehnt jede Referenz ohne Digest ab,
    siehe [Statische Tests](static-tests.md#workflow-lint).

    Diese Seiten zeigten früher `@develop`. Konsumenten, die der Dokumentation
    folgten, waren also *deshalb* ungepinnt. Eine Branch-Referenz löst auf das
    auf, worauf der Branch zur Laufzeit zeigt — eine Änderung hier erreicht
    deine CI sofort und ungeprüft.

    Die Wrapper-Workflows dieses Repositories nutzen eine lokale Pfadangabe,
    etwa `uses: ./.github/workflows/reusable-trivy.yaml`. Diese Form löst gegen
    den aktuellen Commit auf, ein Pull Request hier testet also die Workflows,
    die er ändert. Für Consumer ist sie nicht nutzbar, weil die Datei in einem
    anderen Repository liegt.

---

## Katalog

{%
   include-markdown "../../../README.md"
   start="<!--td-workflows-start-->"
   end="<!--td-workflows-end-->"
%}

---

## Detailliert dokumentiert

<div class="grid cards" markdown>

-   :material-check-all: **Statische Tests**

    ---

    Führt die Pre-Commit-Hooks aus, die ein Repository deklariert.

    [:octicons-arrow-right-24: reusable-pre-commit](static-tests.md)

-   :material-source-pull: **Pull-Request-Lint**

    ---

    Conventional-Commits-Titel, Pflichtabschnitte im Body, Class Sweep und Audit-Traceability.

    [:octicons-arrow-right-24: reusable-pr-lint](pr-lint.md)

-   :material-chart-box-outline: **Coverage**

    ---

    Python- oder Node.js-Testabdeckung in die Job-Zusammenfassung rendern, mit optionalem `fail-under`-Gate.

    [:octicons-arrow-right-24: Coverage-Workflows](coverage.md)

-   :material-shield-check: **Branch-Protection-Audit**

    ---

    Deklarierte Branch-Protection mit dem vergleichen, was GitHub durchsetzt — klassische Protection und Rulesets.

    [:octicons-arrow-right-24: Branch-Protection-Audit](branch-protection-audit.md)

-   :material-book-open-variant: **Dokumentation**

    ---

    Eine MkDocs-Site bauen und auf GitHub Pages veröffentlichen.

    [:octicons-arrow-right-24: reusable-mkdocs](documentation.md)

-   :material-tag: **Release**

    ---

    Release-Notes als Entwurf pflegen und `master` auf den aktuellen Release-Tag bringen.

    [:octicons-arrow-right-24: Release-Workflows](release.md)

-   :material-package-variant-closed: **Release-Archive**

    ---

    Ein Release-Archiv über ein Task-Target bauen, seine Provenance attestieren und es vor dem Veröffentlichen an den Entwurf hängen.

    [:octicons-arrow-right-24: Release-Archive](release-archive.md)

-   :material-home-assistant: **HACS-Validierung**

    ---

    Eine HACS-Custom-Integration mit `hacs/action` und `hassfest` validieren und das Release-ZIP-Asset ausliefern.

    [:octicons-arrow-right-24: HACS-Validierung](hacs.md)

-   :material-docker: **Container-Images**

    ---

    Ein `Dockerfile` linten und trocken bauen, dann ein Image mit plattformsignierter Build-Provenance veröffentlichen.

    [:octicons-arrow-right-24: Container-Images](container.md)

</div>

!!! info "Konventionen"
    Jeder wiederverwendbare Workflow nimmt seine Eingaben über `workflow_call.inputs` entgegen. Aufrufer übergeben Secrets explizit — dieses Repository liest keine umgebungsweiten Organisation-Secrets.
