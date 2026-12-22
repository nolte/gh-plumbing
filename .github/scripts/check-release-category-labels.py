#!/usr/bin/env python3
"""Refuse area labels in the release-drafter categories and version-resolver.

release-drafter lists a pull request under every category one of its labels
matches. boring-cyborg derives *area* labels from the touched paths, so they
co-occur with the pull request's *type* label. An area label used as a
category label therefore renders a pull request twice: #413 removed
`project-config`, `cicd` and `dependencies` from Maintenance, and #475 found
`documentation` left behind, filing every `fix` that touched `docs/` under
both Bug Fixes and Maintenance.

Predicate: no label in any `categories[*].labels` or
`version-resolver.<level>.labels` of commons-release-drafter.yml is a key of
`labelPRBasedOnFilePath` in commons-boring-cyborg.yml. The selector is the
whole path-label map, so an area label added to boring-cyborg later is covered
without anyone listing it here.

commons-release-drafter-v8.yml extends that file for callers on release-drafter
v8 and replaces only the keys whose syntax differs there. A key it sets
replaces the inherited one as a whole, so `categories` or `version-resolver`
in it would take the v8 callers past the predicate above. Second predicate:
when that file exists, it sets none of `categories`, `version-resolver`,
`autolabeler` and `exclude-labels`, and its `_extends` is exactly
`/.github/commons-release-drafter.yml`; commons-release-drafter.yml stays the
only place that decides which labels select a category, and the v8 callers
can't be pointed past it.
"""

import sys
from pathlib import Path

import yaml

DRAFTER = Path(".github/commons-release-drafter.yml")
DRAFTER_V8 = Path(".github/commons-release-drafter-v8.yml")
INHERITED_ONLY = ("categories", "version-resolver", "autolabeler", "exclude-labels")
V8_EXTENDS = f"/{DRAFTER.as_posix()}"
CYBORG = Path(".github/commons-boring-cyborg.yml")


def area_labels(cyborg: Path) -> set[str]:
    data = yaml.safe_load(cyborg.read_text()) or {}
    return set((data.get("labelPRBasedOnFilePath") or {}).keys())


def findings(drafter: Path, areas: set[str]) -> list[str]:
    data = yaml.safe_load(drafter.read_text()) or {}
    out: list[str] = []
    for category in data.get("categories") or []:
        for label in category.get("labels") or []:
            if label in areas:
                out.append(f"category '{category.get('title')}' matches area label '{label}'")
    for level, spec in (data.get("version-resolver") or {}).items():
        if not isinstance(spec, dict):
            continue
        for label in spec.get("labels") or []:
            if label in areas:
                out.append(f"version-resolver '{level}' lists area label '{label}'")
    return out


def overrides(drafter_v8: Path) -> list[str]:
    if not drafter_v8.exists():
        return []
    data = yaml.safe_load(drafter_v8.read_text()) or {}
    return [key for key in INHERITED_ONLY if key in data]


def extends_elsewhere(drafter_v8: Path) -> bool:
    if not drafter_v8.exists():
        return False
    data = yaml.safe_load(drafter_v8.read_text()) or {}
    return data.get("_extends") != V8_EXTENDS


def main() -> int:
    status = 0
    overridden = overrides(DRAFTER_V8)
    if overridden:
        print(
            f"{DRAFTER_V8}: must inherit these keys from {DRAFTER}, not set them "
            "-- a key set here replaces the checked one for every caller on "
            "release-drafter v8:",
            file=sys.stderr,
        )
        for key in overridden:
            print(f"  {key}", file=sys.stderr)
        status = 1
    if extends_elsewhere(DRAFTER_V8):
        print(
            f"{DRAFTER_V8}: `_extends` must be exactly '{V8_EXTENDS}' -- any "
            "other target takes every caller on release-drafter v8 past the "
            "checked file.",
            file=sys.stderr,
        )
        status = 1
    errors = findings(DRAFTER, area_labels(CYBORG))
    if errors:
        print(
            f"{DRAFTER}: area labels from {CYBORG} must not select a release-notes "
            "category or version level -- a pull request then renders under its "
            "type and its area (see #413, #475):",
            file=sys.stderr,
        )
        for e in errors:
            print(f"  {e}", file=sys.stderr)
        status = 1
    return status


if __name__ == "__main__":
    sys.exit(main())
