#!/usr/bin/env python3
"""Refuse area labels in the release-drafter categories, and ways around that.

release-drafter lists a pull request under every category one of its labels
matches. boring-cyborg derives *area* labels from the touched paths, so they
co-occur with the pull request's *type* label. An area label used as a
category label therefore renders a pull request twice: #413 removed
`project-config`, `cicd` and `dependencies` from Maintenance, and #475 found
`documentation` left behind, filing every `fix` that touched `docs/` under
both Bug Fixes and Maintenance.

Predicate, for commons-release-drafter-v8.yml:

  * no `changelog` or `version-resolver` category names a key of
    `labelPRBasedOnFilePath` in commons-boring-cyborg.yml in its `when`. The
    selector is the whole path-label map, so an area label added to
    boring-cyborg later is covered without anyone listing it here. `label` and
    `labels` count, and `exclude-label` and `exclude-labels` too: a `fix`
    that drops out of Bug Fixes because it touched `docs/` is the same fault.
  * no category's `when` holds a label pattern (`*` or `/regex/flags`).
    release-drafter v8.1.0 would match area labels with it, and v8.0.0
    compares it literally, so consumers of this one file would get different
    notes.
  * none of the keys release-drafter v8 deprecates is set. They select
    categories as well, and v8 announces their removal.
  * `_extends` isn't set: it would bring in content nobody checks here.
  * no second commons-release-drafter* file exists (#629): a consumer pointed
    at it would run past this check.

Exempt from the area-label rule: `pre-exclude` and `pre-include`. They decide
whether a pull request is listed at all, never under how many headings, so
leaving out an area is a legitimate use.

Not covered: a `paths` condition, which can tie a category to an area without
naming a label.

A missing or malformed file is a finding, never a pass.
"""

import re
import sys
from pathlib import Path

import yaml

DRAFTER = Path(".github/commons-release-drafter-v8.yml")
CYBORG = Path(".github/commons-boring-cyborg.yml")
DRAFTER_GLOB = "commons-release-drafter*"

# parseCategories() in release-drafter's packages/core/src/config, v8.0.0 and
# v8.1.0: every field it warns about, with the key that succeeds it.
DEPRECATED = {
    "exclude-labels": "a `type: pre-exclude` category",
    "exclude-paths": "a `type: pre-exclude` category",
    "include-labels": "a `type: pre-include` category",
    "include-paths": "a `type: pre-include` category",
    "version-resolver": "`type: version-resolver` categories with `semver-increment`",
}
DEPRECATED_IN_CATEGORY = ("label", "labels")

# label-matcher.ts and string-to-regex.ts of v8.1.0.
PATTERN = re.compile(r"/.+/[AJUXgimsuxy]*")


class Malformed(Exception):
    """The file can't be checked, so it can't pass."""


def load(source: Path) -> dict:
    try:
        data = yaml.safe_load(source.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise Malformed(f"{source}: file not found") from None
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as error:
        raise Malformed(f"{source}: can't be read as YAML: {error}") from None
    if not isinstance(data, dict):
        raise Malformed(f"{source}: must be a mapping")
    return data


def area_labels(cyborg: Path) -> set[str]:
    areas = load(cyborg).get("labelPRBasedOnFilePath")
    if not isinstance(areas, dict) or not areas:
        raise Malformed(f"{cyborg}: `labelPRBasedOnFilePath` must be a non-empty mapping")
    return set(areas)


def is_pattern(label: str) -> bool:
    return "*" in label or PATTERN.fullmatch(label) is not None


def condition_labels(condition: object, where: str) -> list[str]:
    if not isinstance(condition, dict):
        raise Malformed(f"{where}: every `when` condition must be a mapping")
    labels = []
    for key in ("label", "exclude-label"):
        if key in condition:
            labels.append(condition[key])
    for key in ("labels", "exclude-labels"):
        if key in condition:
            if not isinstance(condition[key], list):
                raise Malformed(f"{where}: `{key}` must be a list")
            labels.extend(condition[key])
    if not all(isinstance(label, str) for label in labels):
        raise Malformed(f"{where}: every label must be a string")
    return labels


def findings(config: dict, areas: set[str]) -> list[str]:
    out = [f"{DRAFTER}: deprecated key `{key}`, use {successor}"
           for key, successor in DEPRECATED.items() if key in config]
    if "_extends" in config:
        out.append(f"{DRAFTER}: `_extends` brings in content this check doesn't see")
    categories = config.get("categories")
    if not isinstance(categories, list):
        raise Malformed(f"{DRAFTER}: `categories` must be a list")
    for index, category in enumerate(categories):
        where = f"{DRAFTER}: categories[{index}]"
        if not isinstance(category, dict):
            raise Malformed(f"{where}: must be a mapping")
        kind = category.get("type", "changelog")
        where += f" ({category.get('title', kind)})"
        out += [f"{where}: deprecated key `{key}`, use `when`"
                for key in DEPRECATED_IN_CATEGORY if key in category]
        when = category.get("when", [])
        for condition in when if isinstance(when, list) else [when]:
            for label in condition_labels(condition, where):
                if is_pattern(label):
                    out.append(f"{where}: label pattern '{label}', name the labels instead")
                elif label in areas and kind not in ("pre-exclude", "pre-include"):
                    out.append(f"{where}: area label '{label}'")
    return out


def main() -> int:
    errors = [f"{other}: second release-drafter configuration, {DRAFTER} must stay the only one"
              for other in sorted(DRAFTER.parent.glob(DRAFTER_GLOB)) if other != DRAFTER]
    try:
        errors += findings(load(DRAFTER), area_labels(CYBORG))
    except Malformed as error:
        errors.append(str(error))
    if errors:
        print(
            f"The shared release-drafter configuration is refused. An area label from {CYBORG} "
            "must not select a category or version level: a pull request then renders under its "
            "type and its area (see #413, #475).",
            file=sys.stderr,
        )
        for error in errors:
            print(f"  {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
