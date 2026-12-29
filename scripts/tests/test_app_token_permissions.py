"""Guard for #671: only the release propagation may hold the App's `workflows` permission.

actions/create-github-app-token gives a token every permission the installation
holds unless a `permission-*` input is set. The portfolio App is granted
`workflows` for one job, the push of a release that carries workflow files. A
mint site without the inputs works just as well and says nothing, so a new or
edited one would quietly receive a token that may rewrite workflow files. This
walks the workflow files and fails on such a site.
"""

from __future__ import annotations

import pathlib

import pytest
import yaml

WORKFLOWS = pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows"
ACTION = "actions/create-github-app-token"
# The one mint that must hold `workflows`: file and step name.
UNNARROWED = ("reusable-release-cd-refresh-master.yml", "Mint App installation token")
PINNED = {
    "permission-contents": "write",
    "permission-pull-requests": "write",
    "permission-issues": "write",
    "permission-actions": "read",
}


def mint_sites(directory: pathlib.Path) -> list[tuple[str, str, dict]]:
    """Every step that mints an App token: file name, step name, `with:` inputs."""
    sites = []
    for path in sorted(directory.glob("*.y*ml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        for job_id, job in (doc.get("jobs") or {}).items():
            for index, step in enumerate(job.get("steps") or []):
                if str(step.get("uses", "")).split("@")[0].strip().rstrip("/").lower() == ACTION:
                    name = step.get("name") or f"{job_id}, step {index + 1}"
                    # Input names are case-insensitive to the runner.
                    sites.append((path.name, name, {k.lower(): v for k, v in (step.get("with") or {}).items()}))
    return sites


def findings(directory: pathlib.Path) -> list[str]:
    found = []
    for file, step, inputs in mint_sites(directory):
        if (file, step) == UNNARROWED:
            continue
        permissions = {k: v for k, v in inputs.items() if k.startswith("permission-")}
        if permissions != PINNED:
            found.append(f"{file}, step '{step}': the App token must request exactly {PINNED}, "
                         f"but requests {permissions or 'every permission the App holds'} (#671)")
    return found


def test_every_mint_site_but_the_propagation_pins_its_permissions():
    assert findings(WORKFLOWS) == []


def test_the_propagation_mints_an_unnarrowed_token():
    # Also keeps the exemption from outliving the step it names.
    [inputs] = [i for file, step, i in mint_sites(WORKFLOWS) if (file, step) == UNNARROWED]
    assert not [k for k in inputs if k.startswith("permission-")]


@pytest.mark.parametrize("file, step, permissions, clean", [
    ("w.yaml", "Mint", PINNED, True),
    ("w.yml", "Mint", {}, False),
    ("w.yaml", "Mint", {k: v for k, v in PINNED.items() if k != "permission-issues"}, False),
    ("w.yaml", "Mint", {**PINNED, "permission-contents": "read"}, False),
    ("w.yaml", "Mint", {**PINNED, "permission-workflows": "write"}, False),
    # The exemption is one step in one file.
    (UNNARROWED[0], "Mint again", {}, False),
    ("w.yaml", UNNARROWED[1], {}, False),
    (*UNNARROWED, {}, True),
])
def test_the_guard_names_file_and_step(tmp_path, file, step, permissions, clean):
    doc = {"jobs": {"j": {"steps": [
        {"run": "true"}, {"name": step, "uses": f"{ACTION}@0000", "with": {"app-id": "1", **permissions}}]}}}
    (tmp_path / file).write_text(yaml.safe_dump(doc), encoding="utf-8")
    found = findings(tmp_path)
    if clean:
        assert found == []
    else:
        [message] = found
        assert file in message and f"'{step}'" in message
