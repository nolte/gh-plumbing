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
    boring-cyborg later is covered without anyone listing it here.
  * no category's `when` holds a label pattern (`*` or `/regex/flags`).
    release-drafter v8.1.0 would match area labels with it, and v8.0.0
    compares it literally, so consumers of this one file would get different
    notes.
  * categories and their conditions hold only keys v8.0.0 knows. It drops any
    other key, a typo included, without a warning, and a condition left empty
    matches every pull request. So an empty condition is refused as well, and
    a `pre-exclude` or `pre-include` without `when`. A `changelog` or
    `version-resolver` category without `when` is the fallback and passes.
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

A missing or malformed file is a finding, never a pass. That includes a
repeated key, which makes release-drafter refuse the file, and a `<<` merge
key, which it doesn't expand; PyYAML alone would accept both.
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

# config.schema.ts of v8.0.0, the oldest release a consumer runs.
CATEGORY_KEYS = {"title", "type", "when", "exclusive", "collapse-after", "semver-increment"}
PREDICATES = ("conventional", "label", "labels", "path", "paths")
CONDITION_KEYS = {*PREDICATES, "labels-mode", "paths-mode"}
CONVENTIONAL_KEYS = {"type", "types", "scope", "scopes", "breaking"}
PRE_FILTERS = ("pre-exclude", "pre-include")

# label-matcher.ts and string-to-regex.ts of v8.1.0.
PATTERN = re.compile(r"/.+/[AJUXgimsuxy]*")


class Malformed(Exception):
    """The file can't be checked, so it can't pass."""


class StrictLoader(yaml.SafeLoader):
    """Refuse what PyYAML resolves and release-drafter's YAML parser doesn't."""

    def construct_mapping(self, node, deep=False):
        if any(key.tag == "tag:yaml.org,2002:merge" for key, _ in node.value):
            raise yaml.constructor.ConstructorError(
                None, None, "`<<` merge keys aren't expanded by release-drafter", node.start_mark)
        mapping = super().construct_mapping(node, deep=deep)
        if len(mapping) != len(node.value):
            raise yaml.constructor.ConstructorError(
                None, None, "a key is set twice in this mapping", node.start_mark)
        return mapping


def load(source: Path) -> dict:
    try:
        data = yaml.load(source.read_text(encoding="utf-8"), Loader=StrictLoader)
    except FileNotFoundError:
        raise Malformed(f"{source}: file not found") from None
    except (OSError, ValueError, yaml.YAMLError) as error:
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


def shown(value: str) -> str:
    """Keep file text from ending its log line or starting a workflow command."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", "?", value).replace("##[", "#?[")


def unknown_keys(mapping: dict, known: set[str], where: str) -> list[str]:
    return [f"{where}: key `{key}` is unknown to release-drafter v8.0.0, which ignores it"
            for key in mapping if key not in known]


def condition_labels(condition: dict, where: str) -> list[str]:
    labels = condition.get("labels", [])
    if not isinstance(labels, list):
        raise Malformed(f"{where}: `labels` must be a list")
    if "label" in condition:
        labels = [*labels, condition["label"]]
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
        out += unknown_keys(category, CATEGORY_KEYS.union(DEPRECATED_IN_CATEGORY), where)
        when = category.get("when", [])
        conditions = when if isinstance(when, list) else [when]
        if not conditions and ("when" in category or kind in PRE_FILTERS):
            out.append(f"{where}: no `when` condition, so it matches every pull request")
        for condition in conditions:
            if not isinstance(condition, dict):
                raise Malformed(f"{where}: every `when` condition must be a mapping")
            out += unknown_keys(condition, CONDITION_KEYS, where)
            if isinstance(condition.get("conventional"), dict):
                out += unknown_keys(condition["conventional"], CONVENTIONAL_KEYS, where)
            if not any(condition.get(key) for key in PREDICATES):
                out.append(f"{where}: empty `when` condition, it matches every pull request")
            for label in condition_labels(condition, where):
                if is_pattern(label):
                    out.append(f"{where}: label pattern '{label}', name the labels instead")
                elif label in areas and kind not in PRE_FILTERS:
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
            print(f"  {shown(error)}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
