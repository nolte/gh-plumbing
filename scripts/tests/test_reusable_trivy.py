"""Behavioural tests for `fail-on-findings` in reusable-trivy.yaml (#682).

The step behind the input promises that a fixable critical finding fails the
job, that a scan Trivy couldn't finish fails it with another message instead of
passing, and that nothing changes for a caller who doesn't set the input.

Each test runs the step's real `run:` body under bash in a throwaway
directory. Trivy is a stub on PATH that records its arguments and answers with
a canned report, log and exit code, so the tests judge the step, not the
scanner; `jq` is the real tool.
"""

from __future__ import annotations

import pathlib
import subprocess

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOWS = REPO_ROOT / ".github" / "workflows"
SCAN = "Run Trivy vulnerability scanner in repo mode"
UPLOAD = "Upload Trivy scan results to GitHub Security tab"
GATE = "Fail on fixable critical findings"
FOUND = "::error title=Trivy::Critical findings"
NOT_SCANNED = "::error title=Trivy::Trivy could not scan the repository"

STUB = """#!/usr/bin/env bash
printf '%s\\0' "$@" > "$STUB_ARGS"
ls -A > "$STUB_ARGS.tree"
printf '%b' "$STUB_LOG" >&2
while (( $# )); do
  if [[ "$1" == --output && "$STUB_REPORT" != none ]]; then printf '%b' "$STUB_REPORT" > "$2"; fi
  shift
done
exit "$STUB_STATUS"
"""


def workflow(name: str = "reusable-trivy.yaml") -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def steps() -> list[dict]:
    return workflow()["jobs"]["build"]["steps"]


def step(name: str) -> dict:
    found = [s for s in steps() if s.get("name") == name]
    assert len(found) == 1
    return found[0]


@pytest.fixture
def run(tmp_path):
    work, temp, bin_dir = (tmp_path / d for d in ("work space", "temp", "bin"))
    for directory in (work, temp, bin_dir):
        directory.mkdir()
    stub = bin_dir / "trivy"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    (work / "trivy-results.sarif").write_text("{}", encoding="utf-8")
    args = tmp_path / "args"

    def _run(status: int, report: str = "report line\\n", log: str = "log line\\n"):
        env = {"PATH": f"{bin_dir}:/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C.UTF-8",
               "RUNNER_TEMP": str(temp), "GITHUB_WORKSPACE": str(work), "STUB_ARGS": str(args),
               "STUB_REPORT": report, "STUB_LOG": log, "STUB_STATUS": str(status)}
        proc = subprocess.run(["bash", "-e", "-c", step(GATE)["run"]], cwd=work, env=env,
                              capture_output=True, text=True, check=False)
        proc.args_seen = args.read_text(encoding="utf-8").split("\0")[:-1]
        proc.tree = (tmp_path / "args.tree").read_text(encoding="utf-8").split()
        return proc

    _run.work, _run.temp = work, temp
    return _run


def test_no_finding_passes(run):
    proc = run(0)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert proc.stdout.splitlines() == ["trivy: log line", "trivy: report line", "No fixable critical finding."]


def test_a_finding_fails_and_is_in_the_log(run):
    proc = run(10, report="│ minimist │ CVE-2021-44906 │\\n")
    assert proc.returncode == 1
    lines = proc.stdout.splitlines()
    assert "trivy: │ minimist │ CVE-2021-44906 │" in lines
    assert lines[-1].startswith(FOUND)
    assert NOT_SCANNED not in proc.stdout


@pytest.mark.parametrize("status", [1, 2, 126, 127, 137])
def test_a_failed_scan_fails_with_its_own_message(run, status):
    proc = run(status, report="none", log="FATAL\\tno database\\n")
    assert proc.returncode == 1
    assert proc.stdout.splitlines()[0] == "trivy: FATAL no database"
    assert proc.stdout.splitlines()[-1].startswith(NOT_SCANNED)
    assert FOUND not in proc.stdout


@pytest.mark.parametrize("status", [0, 10])
def test_no_report_means_nothing_was_scanned(run, status):
    proc = run(status, report="none")
    assert proc.returncode == 1
    assert proc.stdout.splitlines()[-1].startswith(NOT_SCANNED)


def test_the_scan_is_the_promised_one(run):
    proc = run(0)
    assert proc.args_seen == [
        "fs", "--cache-dir", f"{run.work}/.cache/trivy", "--skip-db-update",
        "--severity", "CRITICAL", "--ignore-unfixed", "--exit-code", "10", "--format", "table",
        "--output", f"{run.temp}/trivy-report", "."]


def test_the_uploaded_report_is_not_scanned(run):
    assert (run.work / "trivy-results.sarif").exists()
    assert "trivy-results.sarif" not in run(0).tree


@pytest.mark.parametrize("status, channel", [(0, "report"), (10, "report"), (0, "log"), (1, "log")])
def test_repository_content_cannot_start_a_workflow_command(run, status, channel):
    hostile = "::error::a\\r::error::b\\n  ::add-mask::c\\n##[error]d ##[group]\\n\\033[31me\\xff\\n"
    proc = run(status, **{channel: hostile})
    shown = [line for line in proc.stdout.split("\n") if line.startswith("trivy: ")]
    assert shown[0 if channel == "log" else 1:][:4] == [
        "trivy: ::error::a ::error::b", "trivy:   ::add-mask::c",
        "trivy: #?[error]d #?[group]", "trivy: ?[31me\N{REPLACEMENT CHARACTER}"]
    assert "##[" not in proc.stdout and "\r" not in proc.stdout and "\033" not in proc.stdout
    commands = [line for line in proc.stdout.split("\n") if line.lstrip().startswith("::")]
    assert len(commands) == (1 if status else 0)
    assert proc.stderr == ""


def test_the_input_is_an_opt_in_boolean():
    # YAML 1.1 reads the key `on` as true.
    declared = workflow()[True]["workflow_call"]["inputs"]["fail-on-findings"]
    assert (declared["type"], declared["default"], declared["required"]) == ("boolean", False, False)


def test_the_gate_comes_last_and_only_the_input_decides():
    assert [s["name"] for s in steps()] == ["Checkout code", SCAN, UPLOAD, GATE]
    gate = step(GATE)
    # No condition on the event: it runs on fork and Dependabot pull requests.
    assert gate["if"] == "${{ inputs.fail-on-findings }}"
    assert set(gate) == {"name", "if", "run"}
    assert "${{" not in gate["run"]
    assert "continue-on-error" not in workflow()["jobs"]["build"]


def test_scan_and_upload_do_not_depend_on_the_input():
    scan, upload = step(SCAN), step(UPLOAD)
    assert set(scan) == {"name", "uses", "with"}
    assert scan["with"] == {"scan-type": "fs", "ignore-unfixed": True, "format": "sarif",
                            "output": "trivy-results.sarif", "severity": "CRITICAL", "cache": False}
    assert set(upload) == {"name", "if", "uses", "with"}
    assert upload["with"] == {"sarif_file": "trivy-results.sarif"}
    assert " ".join(upload["if"].split()) == (
        "github.event_name != 'pull_request' || "
        "(github.event.pull_request.head.repo.full_name == github.repository && "
        "github.actor != 'dependabot[bot]')")


def test_this_repository_opts_in():
    assert workflow("build-static-tests.yaml")["jobs"]["security"]["with"] == {"fail-on-findings": True}
