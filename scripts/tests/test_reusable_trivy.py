"""Behavioural tests for `fail-on-findings` in reusable-trivy.yaml (#682).

The step behind the input promises that a fixable critical finding fails the
job, that a scan Trivy couldn't finish fails it with another message instead of
passing, and that nothing changes for a caller who doesn't set the input.

Each test runs the step's real `run:` body under bash in a throwaway git
repository. Trivy is a stub on PATH that records its arguments and answers with
a canned report, log and exit code, so the tests judge the step, not the
scanner; `git` and `jq` are the real tools.
"""

from __future__ import annotations

import pathlib
import shutil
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
cat package-lock.json > "$STUB_ARGS.lock"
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


def git(work: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   cwd=work, check=True, capture_output=True)


def commit(work: pathlib.Path) -> None:
    git(work, "add", "-A", "-f")
    git(work, "commit", "-q", "--no-gpg-sign", "-m", "x")


@pytest.fixture
def run(tmp_path):
    work, temp, bin_dir = (tmp_path / d for d in ("work space", "temp", "bin"))
    for directory in (work, temp, bin_dir):
        directory.mkdir()
    stub = bin_dir / "trivy"
    stub.write_text(STUB, encoding="utf-8")
    stub.chmod(0o755)
    (work / "package-lock.json").write_text("lock", encoding="utf-8")
    git(work, "init", "-q")
    commit(work)
    (work / "trivy-results.sarif").write_text("{}", encoding="utf-8")
    args = tmp_path / "args"

    def _run(status: int, report: str = "report line\\n", log: str = "log line\\n"):
        for old in tmp_path.glob("args*"):
            old.unlink()
        env = {"HOME": str(tmp_path), "PATH": f"{bin_dir}:/usr/local/bin:/usr/bin:/bin", "LC_ALL": "C.UTF-8",
               "RUNNER_TEMP": str(temp), "GITHUB_WORKSPACE": str(work), "STUB_ARGS": str(args),
               "STUB_REPORT": report, "STUB_LOG": log, "STUB_STATUS": str(status)}
        proc = subprocess.run(["bash", "-e", "-c", step(GATE)["run"]], cwd=work, env=env,
                              capture_output=True, text=True, check=False)
        proc.scanned = args.exists()
        if not proc.scanned:
            return proc
        proc.lock = (tmp_path / "args.lock").read_text(encoding="utf-8")
        proc.args_seen = args.read_text(encoding="utf-8").split("\0")[:-1]
        proc.tree = (tmp_path / "args.tree").read_text(encoding="utf-8").split()
        return proc

    _run.work, _run.temp, _run.bin = work, temp, bin_dir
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


def test_a_report_from_before_the_scan_does_not_count(run):
    (run.temp / "trivy-report").write_text("planted", encoding="utf-8")
    proc = run(0, report="none")
    assert proc.returncode == 1
    assert proc.stdout.splitlines()[-1].startswith(NOT_SCANNED)
    assert "planted" not in proc.stdout


def test_the_restore_downloads_no_lfs_files(run):
    stub = run.bin / "git"
    stub.write_text("""#!/usr/bin/env bash
if [[ "$1" == restore && "${GIT_LFS_SKIP_SMUDGE:-}" != 1 ]]; then echo "would download" >&2; exit 1; fi
exec /usr/bin/git "$@"
""", encoding="utf-8")
    stub.chmod(0o755)
    assert run(0).returncode == 0


def test_the_scan_is_the_promised_one(run):
    proc = run(0)
    assert proc.args_seen == [
        "fs", "--cache-dir", f"{run.work}/.cache/trivy", "--skip-db-update",
        "--scanners", "vuln,secret", "--pkg-types", "os,library",
        "--severity", "CRITICAL", "--ignore-unfixed", "--exit-code", "10", "--format", "table",
        "--output", f"{run.temp}/trivy-report", "."]


def test_the_uploaded_report_is_not_scanned(run):
    assert (run.work / "trivy-results.sarif").exists()
    assert "trivy-results.sarif" not in run(0).tree


def test_a_deleted_trivy_directory_is_scanned_again(run):
    (run.work / "trivy").mkdir()
    (run.work / "trivy" / "package-lock.json").write_text("{}", encoding="utf-8")
    commit(run.work)
    shutil.rmtree(run.work / "trivy")  # as setup-trivy does
    assert "trivy" in run(0).tree
    assert (run.work / "trivy" / "package-lock.json").exists()


def test_a_file_overwritten_through_a_report_symlink_is_restored(run):
    report = run.work / "trivy-results.sarif"
    report.unlink()
    report.symlink_to("package-lock.json")
    commit(run.work)
    report.write_text("sarif", encoding="utf-8")  # as the first scan does
    assert (run.work / "package-lock.json").read_text(encoding="utf-8") == "sarif"
    assert run(0).lock == "lock"


@pytest.mark.parametrize("linked", [None, ".cache", ".cache/trivy"])
def test_a_committed_database_is_refused(run, linked):
    database = run.work / ("elsewhere" if linked else ".cache/trivy") / "trivy" / "db"
    database.mkdir(parents=True)
    (database / "metadata.json").write_text("{}", encoding="utf-8")
    if linked:
        link = run.work / linked
        link.parent.mkdir(exist_ok=True)
        link.symlink_to(run.work / "elsewhere")
    commit(run.work)
    proc = run(0)
    assert proc.returncode == 1 and not proc.scanned
    assert proc.stdout.splitlines()[-1].startswith(NOT_SCANNED)
    assert ".cache/trivy is committed" in proc.stdout


@pytest.mark.parametrize("broken", ["ls-files", "restore"])
def test_a_failing_git_fails_the_step(run, broken):
    stub = run.bin / "git"
    stub.write_text(f"""#!/usr/bin/env bash
if [[ "$1" == {broken} ]]; then echo "fatal: ##[error]x" >&2; exit 10; fi
exec /usr/bin/git "$@"
""", encoding="utf-8")
    stub.chmod(0o755)
    proc = run(0)
    assert proc.returncode == 1 and not proc.scanned
    assert proc.stdout.splitlines()[0] == "trivy: fatal: #?[error]x"
    assert proc.stdout.splitlines()[-1].startswith(NOT_SCANNED)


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
    # Nothing around the step may switch it off or point it at another tree.
    job = workflow()["jobs"]["build"]
    assert not {"if", "continue-on-error", "defaults", "container"} & set(job)
    assert not {"defaults", "env"} & set(workflow())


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
    caller = workflow("build-static-tests.yaml")["jobs"]["security"]
    assert caller["with"] == {"fail-on-findings": True}
    assert "if" not in caller
