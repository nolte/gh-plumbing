"""Guard the renovate: comment manager and the runner-matrix manager of renovate.json.

Renovate reports no error for a regex manager that matches nothing, and none
for a comment it can't read: a typo in an annotation or a reformatted matrix
line makes the pin age silently again, which is the drift the managers exist
to end. A `-latest` runner label carries no version, so nothing ages it either.
"""
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WORKFLOWS = ROOT / ".github" / "workflows"

# Every pin the comment manager must see, as (file, depName). The version is
# left out on purpose: Renovate raises it, so a pinned value here goes stale
# with the first bump and fails a test that guards the manager, not the pin.
EXPECTED_ANNOTATIONS = sorted([
    (".github/workflows/reusable-actionlint.yaml", "zizmor"),
    (".github/workflows/reusable-docs-freshness.yaml", "python"),
    (".github/workflows/reusable-mkdocs-build.yaml", "python"),
    (".github/workflows/reusable-mkdocs.yaml", "python"),
    (".github/workflows/reusable-nodejs-coverage.yaml", "node"),
    (".github/workflows/reusable-pr-lint.yaml", "python"),
    (".github/workflows/reusable-python-coverage.yaml", "python"),
    (".github/workflows/reusable-release-archive.yml", "go-task/task"),
    (".github/workflows/reusable-shellcheck.yaml", "koalaman/shellcheck"),
    (".github/workflows/reusable-spelling-vale.yaml", "vale-cli/vale"),
    (".github/workflows/reusable-tf-lint.yaml", "terraform-linters/tflint"),
    ("docs/de/workflows/pr-lint.md", "python"),
    ("docs/de/workflows/release-archive.md", "go-task/task"),
    ("docs/en/workflows/pr-lint.md", "python"),
    ("docs/en/workflows/release-archive.md", "go-task/task"),
])


def _managers():
    return json.loads((ROOT / "renovate.json").read_text(encoding="utf-8"))["customManagers"]


def _manager(dep_type):
    found = [m for m in _managers() if m.get("depTypeTemplate") == dep_type]
    assert len(found) == 1
    return found[0]


def _py(js_pattern):
    # Renovate's patterns are JavaScript: (?<name>...) is (?P<name>...) here.
    return re.compile(re.sub(r"\(\?<(?![=!])", "(?P<", js_pattern))


def _files(manager):
    file_res = [re.compile(p[1:-1]) for p in manager["managerFilePatterns"]]
    tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, check=True,
                             capture_output=True, text=True).stdout.splitlines()
    return sorted(f for f in tracked if any(r.search(f) for r in file_res))


def _annotation_hits():
    manager = _manager("renovate-annotation")
    hits = []
    for name in _files(manager):
        text = (ROOT / name).read_text(encoding="utf-8")
        for pattern in manager["matchStrings"]:
            hits += [(name, m) for m in _py(pattern).finditer(text)]
    return hits


def test_every_annotated_pin_is_read():
    hits = _annotation_hits()
    found = sorted((name, m["depName"]) for name, m in hits)
    assert found == EXPECTED_ANNOTATIONS
    # The manager must still read a version, or Renovate has nothing to raise.
    assert all(re.fullmatch(r"v?\d+(\.\d+)*", m["currentValue"]) for _, m in hits)


def test_no_renovate_comment_goes_unread():
    # A comment the manager can't parse, an option out of order for example,
    # would match nothing. Count the comments against the hits.
    manager = _manager("renovate-annotation")
    comments = sum((ROOT / name).read_text(encoding="utf-8").count("renovate:")
                   for name in _files(manager))
    assert comments == len(_annotation_hits())


def test_a_pin_and_its_docs_row_carry_the_same_options():
    # One branch per depName only holds if every place resolves alike.
    options = {}
    for _, m in _annotation_hits():
        key = (m["datasource"], m["packageName"], m["versioning"], m["extractVersion"])
        options.setdefault(m["depName"], set()).add(key)
    assert all(len(v) == 1 for v in options.values()), options


def _runner_lists(text):
    # matchStringsStrategy recursive: each expression searches only inside
    # the matches of the one before it; the last one extracts the labels.
    manager = _manager("github-runner-matrix")
    assert manager["matchStringsStrategy"] == "recursive"
    *narrowing, _ = (_py(p) for p in manager["matchStrings"])
    ranges = [text]
    for pattern in narrowing:
        ranges = [m.group(0) for r in ranges for m in pattern.finditer(r)]
    return ranges


def test_the_runner_matrix_labels_are_read():
    # Since #599 the tflint matrix is fromJSON(inputs.os), so the labels
    # stand in the default of the `os` input, not in the matrix.
    manager = _manager("github-runner-matrix")
    inner = _py(manager["matchStrings"][-1])
    text = (WORKFLOWS / "reusable-tf-lint.yaml").read_text(encoding="utf-8")
    lists = _runner_lists(text)
    assert len(lists) == 1 and lists[0].startswith("default: '[")
    hits = list(inner.finditer(lists[0]))
    # Families only: Renovate raises the version, as with the annotations above.
    assert sorted(m["depName"] for m in hits) == ["macos", "ubuntu", "windows"]
    assert all(re.fullmatch(r"\d+(\.\d+)*", m["currentValue"]) for m in hits)


def test_the_runner_matrix_manager_reads_a_literal_list_too():
    # Another workflow may still carry a literal matrix list.
    lists = _runner_lists("jobs:\n  x:\n    strategy:\n      matrix:\n"
                          "        os: [ubuntu-24.04, windows-2022]\n")
    assert lists == ["os: [ubuntu-24.04, windows-2022]"]


def test_the_runner_matrix_manager_stays_in_the_os_input():
    # The walk to `default:` must stop at the next input key, and a label
    # in the description must not be read.
    text = ("on:\n  workflow_call:\n    inputs:\n"
            "      os:\n        description: |\n"
            "          For example [\"ubuntu-24.04\"].\n"
            "        type: string\n"
            "      other:\n        type: string\n"
            "        default: '[\"ubuntu-22.04\"]'\n")
    assert _runner_lists(text) == []
    # With a default of its own, that default alone is read: neither the
    # description's label nor the next input's.
    own = text.replace("        type: string\n      other:",
                       "        type: string\n        default: '[\"macos-15\"]'\n      other:")
    assert own != text
    assert _runner_lists(own) == ["""default: '["macos-15"]"""]


def test_no_workflow_runs_on_a_latest_label():
    found = []
    for path in sorted(WORKFLOWS.glob("*.y*ml")):
        # The labels of an `os` input default pick the runner as well.
        for runner_list in _runner_lists(path.read_text(encoding="utf-8")):
            if re.search(r"\b(ubuntu|macos|windows)-latest\b", runner_list):
                found.append(f"{path.name}: {runner_list}")
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            code = line.split("#", 1)[0]
            # Only where a label picks the runner: the tflint job name keeps
            # the old -latest names on purpose, as check contexts.
            if not re.match(r"\s*(runs-on|os):", code):
                continue
            if re.search(r"\b(ubuntu|macos|windows)-latest\b", code):
                found.append(f"{path.name}:{number}")
    assert not found


def test_the_tflint_legs_keep_their_check_names():
    # Consumers require `tflint (ubuntu-latest)` and its siblings; the pinned
    # labels must not leak into the check context (see reusable-tf-lint.yaml).
    text = (WORKFLOWS / "reusable-tf-lint.yaml").read_text(encoding="utf-8")
    name = re.search(r"^    name: (tflint \(.*\))$", text, re.M).group(1)
    expression = re.search(r"\$\{\{ (.*) \}\}", name).group(1)
    for label, family in [("ubuntu-26.04", "ubuntu-latest"), ("macos-26", "macos-latest"),
                          ("windows-2025", "windows-latest")]:
        result = None
        for branch in expression.split(" || "):
            prefix = re.search(r"startsWith\(matrix\.os, '([^']+)'\) && '([^']+)'", branch)
            if prefix is None:
                result = branch.strip("'")
                break
            if label.startswith(prefix.group(1)):
                result = prefix.group(2)
                break
        assert result == family, (label, result)
