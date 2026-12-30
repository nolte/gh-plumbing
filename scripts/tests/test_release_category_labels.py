"""Tests for .github/scripts/check-release-category-labels.py (#413, #475, #629).

The load-bearing case is the area label that reaches a category: release-drafter
then lists a pull request under its type and its area. Every other refusal
closes a way to get one past the check, in a file every consumer reads live.
One test runs the check against this repository's real files.
"""

from __future__ import annotations

import importlib.util
import pathlib

import pytest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
MODULE_PATH = REPO_ROOT / ".github" / "scripts" / "check-release-category-labels.py"
_spec = importlib.util.spec_from_file_location("check_release_category_labels", MODULE_PATH)
check = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(check)

CYBORG = "labelPRBasedOnFilePath:\n  documentation: [docs/**]\n  cicd: [.github/workflows/**]\n"
CLEAN = """\
categories:
  - title: Bug Fixes
    when: {labels: [fix, bug]}
  - type: pre-exclude
    when: {labels: [release]}
  - type: version-resolver
    semver-increment: minor
    when: [{label: feat}, {labels: [enhancement]}]
  - type: version-resolver
    semver-increment: patch
"""


@pytest.fixture
def run(tmp_path, monkeypatch, capsys):
    """Run the check over a tree with these files; None leaves a file out."""
    monkeypatch.chdir(tmp_path)

    def _run(drafter: str | None = CLEAN, cyborg: str | None = CYBORG, **others: str):
        (tmp_path / ".github").mkdir()
        files = {"commons-release-drafter-v8.yml": drafter, "commons-boring-cyborg.yml": cyborg}
        for name, text in files.items():
            if text is not None:
                (tmp_path / ".github" / name).write_text(text, encoding="utf-8")
        for name, text in others.items():
            (tmp_path / ".github" / name).write_text(text, encoding="utf-8")
        return check.main(), capsys.readouterr().err

    return _run


def category(when: str, kind: str = "changelog") -> str:
    return f"categories:\n  - type: {kind}\n    when: {when}\n"


def test_this_repository_is_clean(monkeypatch, capsys):
    monkeypatch.chdir(REPO_ROOT)
    assert check.main() == 0, capsys.readouterr().err


def test_a_clean_configuration_passes(run):
    assert run() == (0, "")


@pytest.mark.parametrize("kind", ["changelog", "version-resolver", "unknown-type"])
@pytest.mark.parametrize("when", [
    "{label: documentation}",
    "{labels: [fix, documentation]}",
    "[{labels: [fix]}, {label: documentation}]",
    "[{labels: [fix]}, {labels: [documentation]}]",
    "{labels: [fix], exclude-label: documentation}",
    "{labels: [fix], exclude-labels: [documentation]}",
])
def test_an_area_label_in_a_condition_is_refused(run, kind, when):
    status, err = run(category(when, kind))
    assert status == 1
    assert "area label 'documentation'" in err


def test_a_category_without_a_type_is_a_changelog_category(run):
    status, err = run("categories:\n  - title: Docs\n    when: {label: cicd}\n")
    assert status == 1
    assert "categories[0] (Docs): area label 'cicd'" in err


@pytest.mark.parametrize("kind", ["pre-exclude", "pre-include"])
def test_a_pre_filter_may_name_an_area_label(run, kind):
    assert run(category("{labels: [documentation]}", kind)) == (0, "")


@pytest.mark.parametrize("kind", ["changelog", "version-resolver", "pre-exclude", "pre-include"])
@pytest.mark.parametrize("pattern", [
    "*", "doc*", "*ation", "feat*", "/^doc/", "/DOCUMENTATION/i", "/cicd|fix/gx",
])
def test_a_label_pattern_is_refused(run, kind, pattern):
    status, err = run(category(f"{{labels: ['{pattern}']}}", kind))
    assert status == 1
    assert f"label pattern '{pattern}'" in err


@pytest.mark.parametrize("label", ["a/b", "/fix", "/fix/z", "//"])
def test_a_label_with_a_slash_is_no_pattern(run, label):
    assert run(category(f"{{labels: ['{label}']}}")) == (0, "")


@pytest.mark.parametrize("key, value", [
    ("exclude-labels", "[release]"),
    ("exclude-paths", "[docs/**]"),
    ("include-labels", "[fix]"),
    ("include-paths", "[src/**]"),
    ("version-resolver", "{default: patch}"),
])
def test_a_deprecated_top_level_key_is_refused(run, key, value):
    status, err = run(f"{CLEAN}{key}: {value}\n")
    assert status == 1
    assert f"deprecated key `{key}`" in err


@pytest.mark.parametrize("key, value", [("label", "fix"), ("labels", "[fix]")])
def test_a_deprecated_category_key_is_refused(run, key, value):
    status, err = run(f"categories:\n  - title: Bugs\n    {key}: {value}\n")
    assert status == 1
    assert f"deprecated key `{key}`" in err


def test_extends_is_refused(run):
    status, err = run(f"_extends: /.github/other.yml\n{CLEAN}")
    assert status == 1
    assert "`_extends`" in err


@pytest.mark.parametrize("name", [
    "commons-release-drafter.yml", "commons-release-drafter-v9.yml", "commons-release-drafter.yaml",
])
def test_a_second_configuration_is_refused(run, name):
    status, err = run(**{name: CLEAN})
    assert status == 1
    assert f"{name}: second release-drafter configuration" in err


@pytest.mark.parametrize("missing", ["drafter", "cyborg"])
def test_a_missing_file_fails(run, missing):
    status, err = run(**{missing: None})
    assert status == 1
    assert "file not found" in err


@pytest.mark.parametrize("files, message", [
    ({"drafter": ""}, "must be a mapping"),
    ({"drafter": "- a\n"}, "must be a mapping"),
    ({"drafter": "a: [\n"}, "can't be read as YAML"),
    ({"drafter": "template: x\n"}, "`categories` must be a list"),
    ({"drafter": "categories: [fix]\n"}, "categories[0]: must be a mapping"),
    ({"drafter": category("fix")}, "condition must be a mapping"),
    ({"drafter": category("null")}, "condition must be a mapping"),
    ({"drafter": category("{labels: documentation}")}, "`labels` must be a list"),
    ({"drafter": category("{label: [documentation]}")}, "every label must be a string"),
    ({"cyborg": ""}, "must be a mapping"),
    ({"cyborg": "labelPRBasedOnFilePath: {}\n"}, "must be a non-empty mapping"),
])
def test_a_malformed_file_fails(run, files, message):
    status, err = run(**files)
    assert status == 1
    assert message in err
