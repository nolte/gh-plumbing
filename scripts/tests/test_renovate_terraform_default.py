"""Guard the Terraform-default regex manager of renovate.json (#533).

The manager anchors on the indentation of the `terraform_version` input and
on the shape of one table row. A reformat of either would make it match
nothing, silently: Renovate reports no error for a manager without a hit.
"""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FILES = [
    ".github/workflows/reusable-terraform-checks.yaml",
    "docs/de/workflows/static-tests.md",
    "docs/en/workflows/static-tests.md",
]


def _manager():
    config = json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))
    found = [m for m in config["customManagers"]
             if m.get("depNameTemplate") == "hashicorp/terraform"]
    assert len(found) == 1
    return found[0]


def _py(js_pattern):
    # Renovate's patterns are JavaScript: (?<name>...) is (?P<name>...) here.
    return re.compile(re.sub(r"\(\?<(?![=!])", "(?P<", js_pattern))


def _hits():
    manager = _manager()
    file_res = [re.compile(p[1:-1]) for p in manager["managerFilePatterns"]]
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True,
                             capture_output=True, text=True).stdout.splitlines()
    files = sorted(f for f in tracked if any(r.search(f) for r in file_res))
    hits = []
    for name in files:
        text = (ROOT / name).read_text(encoding="utf-8")
        for pattern in manager["matchStrings"]:
            hits += [(name, m.group("currentValue")) for m in _py(pattern).finditer(text)]
    return files, hits


def test_the_manager_selects_the_workflow_and_both_docs_pages_only():
    files, _ = _hits()
    assert files == FILES


def test_each_file_holds_exactly_one_pin_and_all_three_agree():
    _, hits = _hits()
    assert sorted(name for name, _ in hits) == FILES, hits
    # One value, not a fixed one: Renovate raises all three in one change.
    assert len({value for _, value in hits}) == 1, hits


def test_the_workflow_pin_is_the_default_of_the_terraform_version_input():
    _, hits = _hits()
    value = dict(hits)[FILES[0]]
    lines = (ROOT / FILES[0]).read_text(encoding="utf-8").splitlines()
    start = lines.index("      terraform_version:")
    block = []
    for line in lines[start + 1:]:
        if not line.startswith("        "):
            break
        block.append(line)
    assert f'        default: "{value}"' in block
