"""Tests for scripts/label_drift.py, and for label names other files rely on."""

from __future__ import annotations

import json
import pathlib
import re
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))

import branch_protection_audit as audit  # noqa: E402
import label_drift as drift  # noqa: E402

BUG = {"name": "bug", "color": "#CC0000", "description": "Broken."}
LIVE_BUG = {"name": "bug", "color": "cc0000", "description": "Broken."}
EXTENDS = {"_extends": "gh-plumbing:.github/commons-settings.yml"}


def test_the_same_label_in_both_spellings_is_no_drift():
    assert not any(drift.compare([BUG], [], [LIVE_BUG]).values())


def test_missing_extra_and_changed_are_told_apart():
    found = drift.compare([BUG, {"name": "feat"}], [{"name": "own"}],
                          [LIVE_BUG | {"description": None}, {"name": "old", "color": "000000"}])
    assert found == {"missing": ["feat", "own"], "extra": ["old"], "changed": ["bug"]}


def test_a_label_declared_twice_may_match_either_entry():
    assert not any(drift.compare([BUG | {"color": "#000000"}], [BUG], [LIVE_BUG]).values())


def test_a_short_numeric_color_is_padded_like_the_app_does():
    assert drift.look({"color": 999})[0] == "000999"


@pytest.mark.parametrize("labels", ["bug", {"bug": {}}, ["bug"], [{"color": "x"}]])
def test_a_label_list_of_another_shape_is_refused(labels):
    with pytest.raises(audit.Unparsable):
        drift.labels_of({"labels": labels})


@pytest.mark.parametrize("settings,live,status", [
    (None, [], "unmanaged"),
    ({"repository": {"name": "x"}}, [], "unmanaged"),
    (EXTENDS, [LIVE_BUG], "ok"),
    ({"_extends": "nolte/gh-plumbing:.github/commons-settings.yml"}, [LIVE_BUG], "ok"),
    (EXTENDS, [], "drift"),
    (EXTENDS | {"labels": "bug"}, [], "unreadable"),
])
def test_status_of_a_repository(monkeypatch, settings, live, status):
    monkeypatch.setattr(audit, "read_yaml_file", lambda *_: settings)
    monkeypatch.setattr(audit, "api_list", lambda *_: live)
    assert drift.check_repo("nolte/x", [BUG], "t")[0] == status


@pytest.mark.parametrize("live,code", [([LIVE_BUG], 0), ([], 1)])
def test_main_fails_on_drift_only(monkeypatch, tmp_path, capsys, live, code):
    monkeypatch.setenv("GH_TOKEN", "t")
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setattr("sys.argv", ["label_drift.py"])
    monkeypatch.setattr(audit, "read_yaml_file", lambda repo, path, _: (
        {"labels": [BUG]} if path == audit.COMMONS_PATH else EXTENDS))
    listing = [{"full_name": "nolte/a", "archived": False, "fork": False},
               {"full_name": "nolte/b", "archived": True, "fork": False}]
    monkeypatch.setattr(audit, "api_list", lambda path, _: (
        listing if path.startswith("users/") else live))
    assert drift.main() == code
    assert "nolte/b" not in capsys.readouterr().out
    assert "Label drift" in (tmp_path / "summary").read_text()


def test_an_empty_listing_ends_the_run(monkeypatch):
    monkeypatch.setattr(audit, "api_list", lambda *_: [])
    with pytest.raises(SystemExit):
        drift.repositories("nolte", "t")


def _declared():
    settings = yaml.safe_load((ROOT / audit.COMMONS_PATH).read_text(encoding="utf-8"))
    return [label["name"] for label in settings["labels"]]


def test_labels_the_reusables_and_the_drafter_name_are_declared():
    workflows = ROOT / ".github" / "workflows"
    stale = (workflows / "reusable-stale.yaml").read_text(encoding="utf-8")
    named = {name.strip() for value in re.findall(r"(?:exempt-\w+-labels|stale-\w+-label):(.+)", stale)
             for name in value.split(",")}
    lint = yaml.safe_load((workflows / "reusable-pr-lint.yaml").read_text(encoding="utf-8"))
    named.add(lint[True]["workflow_call"]["inputs"]["audit-label"]["default"])
    drafter = yaml.safe_load(
        (ROOT / ".github" / "commons-release-drafter-v8.yml").read_text(encoding="utf-8"))
    named |= {rule["label"] for rule in drafter["autolabeler"]}
    cyborg = yaml.safe_load(
        (ROOT / ".github" / "commons-boring-cyborg.yml").read_text(encoding="utf-8"))
    named |= set(cyborg["labelPRBasedOnFilePath"])
    assert named - set(_declared()) == set()


def test_no_label_is_declared_twice():
    names = _declared()
    assert len(names) == len(set(names))


@pytest.mark.parametrize("title,breaking", [
    ("feat!: x", True), ("fix(api)!: x", True), ("refactor!: x", True),
    ("feat: x!: y", False), ("feat(api): x", False)])
def test_an_exclamation_mark_in_the_title_means_breaking_change(title, breaking):
    drafter = yaml.safe_load(
        (ROOT / ".github" / "commons-release-drafter-v8.yml").read_text(encoding="utf-8"))
    rule = next(r for r in drafter["autolabeler"] if r["label"] == "breaking-change")
    assert any(re.search(p.strip("/"), title) for p in rule["title"]) is breaking


def test_the_preset_reads_the_version_in_this_settings_file():
    # A regex manager without a hit reports no error, and the sync it is there
    # to trigger would silently never happen.
    preset = json.loads((ROOT / "renovate-configs" / "common.json").read_text(encoding="utf-8"))
    manager = next(m for m in preset["customManagers"] if m.get("depNameTemplate") == audit.COMMONS_REPO)
    pattern = manager["managerFilePatterns"][0].strip("/")
    assert re.search(pattern, ".github/settings.yml") and re.search(pattern, ".github/settings.yaml")
    expression = manager["matchStrings"][0].replace("(?<", "(?P<")
    text = (ROOT / ".github" / "settings.yml").read_text(encoding="utf-8")
    assert len(re.findall(expression, text)) == 1
