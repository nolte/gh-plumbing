"""Class guard: no workflow lets the merge action merge a pull request from a fork.

`pascalgn/automerge-action` merges forks unless `MERGE_FORKS` is "false", and
the `automerge` label survives a later push, so for a fork the label isn't tied
to the commit a maintainer reviewed.
"""

from __future__ import annotations

import pathlib

import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
ACTION = "pascalgn/automerge-action@"


def merge_steps(text: str) -> list[dict]:
    jobs = yaml.safe_load(text).get("jobs", {})
    return [
        step
        for job in jobs.values()
        for step in job.get("steps", [])
        if step.get("uses", "").lower().startswith(ACTION)
    ]


def merges_forks(text: str) -> bool:
    # The action compares with exactly "false"; an unquoted YAML false reaches
    # it as that string, a quoted "False" doesn't.
    return any(
        (value := (step.get("env") or {}).get("MERGE_FORKS")) != "false" and value is not False
        for step in merge_steps(text)
    )


def test_no_workflow_merges_forks() -> None:
    texts = {p.name: p.read_text("utf-8") for p in WORKFLOWS.glob("*.y*ml")}
    assert merge_steps(texts["reusable-automerge.yaml"])
    assert [name for name, text in texts.items() if merges_forks(text)] == []


def test_guard_sees_a_missing_or_changed_setting() -> None:
    text = (WORKFLOWS / "reusable-automerge.yaml").read_text("utf-8")
    line = '          MERGE_FORKS: "false"\n'
    assert line in text
    assert merges_forks(text.replace(line, ""))
    for value in ('"true"', '"False"', "0", ""):
        assert merges_forks(text.replace(line, f"          MERGE_FORKS: {value}\n")), value
