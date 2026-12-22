"""Every test module under scripts/tests must run in a job of build-static-tests.yaml.

A test file no job names passes nothing and fails nothing: it rots unseen.
#525 found two such files, and test_renovate_annotations.py went stale the
same way after #600, its expected versions overtaken by Renovate's own bumps.
"""
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "build-static-tests.yaml"
TESTS = ROOT / "scripts" / "tests"


def _wired():
    """Paths, relative to scripts/, that some job hands to pytest."""
    jobs = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]
    wired = set()
    for job in jobs.values():
        args = (job.get("with") or {})
        if args.get("working-directory") != "scripts":
            continue
        # Filter options are refused below, so a non-option token is a path.
        wired.update(a for a in str(args.get("pytest-args", "")).split()
                     if not a.startswith("-"))
    return wired


def test_every_test_module_runs_in_a_job():
    wired = _wired()
    args = " ".join(str((j.get("with") or {}).get("pytest-args", ""))
                    for j in yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"].values())
    # Deselecting filters hide tests without naming a file; refuse them here.
    # -k and -m also take their value attached (-kname, -mslow).
    assert not [a for a in args.split()
                if a.split("=", 1)[0] in {"--deselect", "--ignore", "--ignore-glob"}
                or (a.startswith(("-k", "-m")) and not a.startswith("--"))], (
        "filter options hide tests from this guard")
    if "tests" in wired:  # a job running the whole directory covers them all
        return
    unwired = sorted(f"tests/{p.name}" for p in TESTS.glob("test_*.py")
                     if f"tests/{p.name}" not in wired)
    assert unwired == [], (
        f"{', '.join(unwired)} run(s) in no job of {WORKFLOW.name}: "
        "add each to a job's pytest-args, or nothing ever runs it")


def test_every_wired_module_exists():
    # The other direction: a renamed or deleted file left in pytest-args
    # fails the job with "file not found", but only once a pull request runs it.
    missing = sorted(a for a in _wired() if a.startswith("tests/")
                     and not (ROOT / "scripts" / a.split("::", 1)[0]).exists())
    assert missing == [], f"{', '.join(missing)} named in {WORKFLOW.name} but missing"
