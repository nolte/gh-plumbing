#!/usr/bin/env python3
"""Compare the labels each repository declares with the ones it has.

The Probot Settings App applies labels only when a repository's own
`.github/settings.yml` changes, never when the shared commons do. A repository
nobody touches keeps its old palette without an error anywhere. This check
reads only, and fails on a difference. It reports:

  * missing: declared in the commons or the repository's own file, not live
  * extra: live, declared in neither; the next sync deletes it
  * changed: live with another color or description than declared

A repository without `.github/settings.yml` isn't managed by the App: it is
listed and doesn't fail the run.
"""

from __future__ import annotations

import argparse
import os
import sys

import branch_protection_audit as audit

SETTINGS_PATH = ".github/settings.yml"


def labels_of(document) -> list[dict]:
    """The `labels:` entries of a settings file. Raises Unparsable on any other shape."""
    if document is None:
        return []
    labels = document.get("labels") if isinstance(document, dict) else document
    if labels is None:
        return []
    if not isinstance(labels, list) or not all(
            isinstance(entry, dict) and isinstance(entry.get("name"), str) for entry in labels):
        raise audit.Unparsable()
    return labels


def look(label: dict) -> tuple[str, str]:
    """Color and description in the form the App compares: no `#`, six digits, lower case."""
    color = str(label.get("color") or "").removeprefix("#").rjust(6, "0").lower()
    return color, label.get("description") or ""


def compare(commons: list[dict], own: list[dict], live: list[dict]) -> dict[str, list[str]]:
    """Names per kind of difference. A label both files declare may match either."""
    declared: dict[str, list[dict]] = {}
    for label in commons + own:
        declared.setdefault(label["name"], []).append(label)
    current = {label["name"]: label for label in live}
    return {
        "missing": sorted(declared.keys() - current.keys()),
        "extra": sorted(current.keys() - declared.keys()),
        "changed": sorted(name for name in declared.keys() & current.keys()
                          if look(current[name]) not in [look(entry) for entry in declared[name]]),
    }


def extends_commons(settings) -> bool:
    """Whether `_extends` names the shared settings, with or without the owner."""
    value = settings.get("_extends") if isinstance(settings, dict) else None
    return isinstance(value, str) and value.removeprefix("nolte/") == (
        f"gh-plumbing:{audit.COMMONS_PATH}")


def check_repo(repo: str, commons: list[dict], token: str) -> tuple[str, dict[str, list[str]]]:
    try:
        settings = audit.read_yaml_file(repo, SETTINGS_PATH, token)
        if settings is None:
            return "unmanaged", {}
        own = labels_of(settings)
        shared = commons if extends_commons(settings) else []
        if not shared and not own:
            return "unmanaged", {}
        live = labels_of(audit.api_list(f"repos/{repo}/labels", token))
    except (audit.Unparsable, audit.Forbidden):
        return "unreadable", {}
    found = compare(shared, own, live)
    return ("drift" if any(found.values()) else "ok"), found


def repositories(owner: str, token: str) -> list[str]:
    try:
        listing = audit.api_list(f"users/{owner}/repos?type=owner", token)
    except audit.Forbidden:
        raise SystemExit(audit.LISTING_FORBIDDEN) from None
    if not listing:
        raise SystemExit(audit.LISTING_MISSING)
    if not all(audit.is_listing_entry(item) for item in listing):
        raise SystemExit(audit.LISTING_UNREADABLE)
    return sorted(item["full_name"] for item in listing
                  if not item["archived"] and not item["fork"])


def render(results: list[tuple[str, str, dict[str, list[str]]]]) -> str:
    lines = ["## Label drift", "", "| Repository | Status | Missing | Extra | Changed |",
             "|---|---|---|---|---|"]
    for repo, status, found in results:
        cells = [" ".join(audit.md_code(name) for name in found.get(kind, [])) or "-"
                 for kind in ("missing", "extra", "changed")]
        lines.append(f"| {audit.md_code(repo)} | {status} | {' | '.join(cells)} |")
    return "\n".join(lines) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--owner", default="nolte")
    parser.add_argument("repos", nargs="*", help="owner/name; default: every active repository")
    args = parser.parse_args()
    token = os.environ.get("GH_TOKEN", "")
    if not token:
        raise SystemExit("::error::GH_TOKEN is not set.")

    try:
        commons = labels_of(audit.read_yaml_file(audit.COMMONS_REPO, audit.COMMONS_PATH, token))
    except (audit.Unparsable, audit.Forbidden):
        commons = []
    if not commons:
        raise SystemExit(audit.COMMONS_MISSING)

    results = [(repo, *check_repo(repo, commons, token))
               for repo in args.repos or repositories(args.owner, token)]
    report = render(results)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(report)
    for repo, status, found in results:
        detail = "; ".join(f"{kind}: {', '.join(names)}" for kind, names in found.items() if names)
        print(audit.log_text(f"{repo}: {status}{' - ' + detail if detail else ''}"))
    failed = sum(status in ("drift", "unreadable") for _, status, _ in results)
    if failed:
        print(f"::error::{failed} repositories differ from their declared labels or can't be read.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
