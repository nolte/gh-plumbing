"""Behavioural tests for the digest check of reusable-actionlint.yaml (#446).

The check promises that every external `uses:` reference without a 40-character
commit digest fails the job, whatever the inputs, a zizmor config or an ignore
comment say, and that a file zizmor can't read never passes as clean.

The tests run the real zizmor: the promise rests on what its `unpinned-uses`
audit reports and on its JSON, and a stub would only repeat our reading of
both. The `Install zizmor` step's own body installs it, so the tests judge the
pinned version and checksum the workflow ships; that needs PyPI. Each test
then runs the check's real `run:` body under bash in a throwaway repository.
The failure modes zizmor doesn't show on demand use a stub in its place.
"""

from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "reusable-actionlint.yaml"
DIGEST = "3d3c42e5aac5ba805825da76410c181273ba90b1"
INSTALL = "Install zizmor"
CHECK = "Refuse actions without a commit digest"
NOT_CHECKED = "::error title=Unpinned action::zizmor could not check the workflow and action files"


def job() -> dict:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]["actionlint"]


def step(name: str) -> dict:
    found = [s for s in job()["steps"] if s.get("name") == name]
    assert len(found) == 1
    return found[0]


def run_step(name: str, cwd: pathlib.Path, temp: pathlib.Path, **env: str) -> subprocess.CompletedProcess:
    env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": os.environ.get("HOME", str(temp)),
           "RUNNER_TEMP": str(temp)} | {k: str(v) for k, v in job()["env"].items()} | env
    return subprocess.run(["bash", "-c", step(name)["run"]], cwd=cwd, env=env,
                          capture_output=True, text=True, check=False)


@pytest.fixture(scope="session")
def zizmor(tmp_path_factory) -> pathlib.Path:
    """RUNNER_TEMP after the workflow's own install step."""
    temp = tmp_path_factory.mktemp("zizmor")
    checkout = tmp_path_factory.mktemp("checkout")
    # `python3 -m pip` would import this one from the checkout.
    for module in ("pip", "sitecustomize"):
        (checkout / f"{module}.py").write_text(f"raise SystemExit('{module}.py of the checkout ran')\n", encoding="utf-8")
    (checkout / "pip.conf").write_text("[global]\nindex-url = http://127.0.0.1:9/\nno-index = true\n", encoding="utf-8")
    proc = run_step(INSTALL, checkout, temp)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return temp


@pytest.fixture
def repo(tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(["git", "init", "-q", str(work)], check=True)
    return work


def write(repo: pathlib.Path, name: str, text: str) -> None:
    path = repo / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def workflow(*uses: str) -> str:
    """A workflow whose first `uses:` stands on line 6."""
    return ("on: push\njobs:\n  a:\n    runs-on: ubuntu-26.04\n    steps:\n"
            + "".join(f"      - uses: {u}\n" for u in uses))


def composite(uses: str) -> str:
    """A composite action whose `uses:` stands on line 6."""
    return f"name: x\ndescription: x\nruns:\n  using: composite\n  steps:\n    - uses: {uses}\n"


def check(repo: pathlib.Path, temp: pathlib.Path) -> subprocess.CompletedProcess:
    subprocess.run(["git", "add", "-A", "-f"], cwd=repo, check=True)
    return run_step(CHECK, repo, temp)


def stub_zizmor(temp: pathlib.Path, status: int, output: str) -> None:
    stub = temp / "zizmor" / "bin" / "zizmor"
    stub.parent.mkdir(parents=True)
    stub.write_text(f"#!/usr/bin/env bash\nprintf '%s' '{output}'\n"
                    f"printf '::error::a\\r::error::b##[error]c\\n' >&2\nexit {status}\n", encoding="utf-8")
    stub.chmod(0o755)


def finding(path: str, line: int, uses: str) -> list[str]:
    return [f"./{path}:{line}: {uses} is not pinned to a commit digest",
            f"::error file={path},line={line},title=Unpinned action::{uses} is not pinned to a commit digest"]


def test_a_wrong_checksum_is_refused(tmp_path):
    proc = run_step(INSTALL, tmp_path, tmp_path, ZIZMOR_SHA256="0" * 64)
    assert proc.returncode != 0
    assert "DO NOT MATCH THE HASHES" in proc.stderr
    assert not (tmp_path / "zizmor").exists()


@pytest.mark.parametrize("uses", [
    "actions/checkout@v4", "some/thing@main", "github/codeql-action/init@v3",
    "nolte/gh-plumbing/actions/setup-vale@develop", "actions/checkout@3d3c42e",
    f"actions/checkout@{DIGEST}0"])
def test_a_tag_branch_or_short_digest_fails_with_file_and_line(repo, zizmor, uses):
    write(repo, ".github/workflows/t.yml", workflow(f"a/b@{DIGEST}", uses))
    proc = check(repo, zizmor)
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == finding(".github/workflows/t.yml", 7, uses)


def test_a_reusable_workflow_and_a_composite_action_are_checked(repo, zizmor):
    write(repo, ".github/workflows/t.yaml",
          "on: push\njobs:\n  a:\n    uses: nolte/gh-plumbing/.github/workflows/x.yaml@develop\n")
    write(repo, "actions/x/action.yml", composite("a/b@v1"))
    write(repo, "action.yaml", composite("a/c@v1"))
    proc = check(repo, zizmor)
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == [
        *finding(".github/workflows/t.yaml", 4, "nolte/gh-plumbing/.github/workflows/x.yaml@develop"),
        *finding("action.yaml", 6, "a/c@v1"),
        *finding("actions/x/action.yml", 6, "a/b@v1")]


def test_digest_pins_and_local_references_pass(repo, zizmor):
    write(repo, ".github/workflows/t.yml",
          workflow(f"actions/checkout@{DIGEST} # v7.0.1", "./actions/x", "docker://alpine:3.20")
          + f"  b:\n    uses: a/b/.github/workflows/x.yml@{DIGEST}\n"
          + "  c:\n    uses: ./.github/workflows/local.yml\n")
    write(repo, "actions/x/action.yml", composite(f"a/b@{DIGEST}"))
    proc = check(repo, zizmor)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "::" not in proc.stdout


def test_known_gap_a_digest_after_a_second_at_sign_passes(repo, zizmor):
    """Not wanted, only pinned: zizmor 1.33.1 takes the text after the last `@` as
    the ref. If this fails, zizmor closed the gap: turn the test around and drop
    the sentence about it from docs/*/workflows/static-tests.md."""
    write(repo, ".github/workflows/t.yml", workflow(f"a/b@v1@{DIGEST}"))
    proc = check(repo, zizmor)
    assert proc.returncode == 0, proc.stdout + proc.stderr


def test_an_aliased_step_is_reported_once(repo, zizmor):
    write(repo, ".github/workflows/t.yml",
          "on: push\njobs:\n  a:\n    runs-on: ubuntu-26.04\n    steps:\n"
          "      - &s\n        uses: a/b@v1\n      - *s\n")
    proc = check(repo, zizmor)
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == finding(".github/workflows/t.yml", 7, "a/b@v1")
    assert (zizmor / "zizmor-report.json").read_text(encoding="utf-8").count('"unpinned-uses"') > 1


def test_findings_of_other_audits_do_not_fail_the_check(repo, zizmor):
    write(repo, ".github/workflows/t.yml", workflow(f"a/b@{DIGEST}")
          + "      - run: echo ${{ github.event.issue.title }}\n")
    proc = check(repo, zizmor)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "template-injection" in (zizmor / "zizmor-report.json").read_text(encoding="utf-8")


def test_a_pre_commit_config_is_out_of_scope(repo, zizmor):
    write(repo, ".github/workflows/t.yml", workflow(f"a/b@{DIGEST}"))
    write(repo, ".pre-commit-config.yaml",
          "repos:\n  - repo: https://github.com/a/b\n    rev: v1\n    hooks: [{id: x}]\n")
    assert check(repo, zizmor).returncode == 0
    assert "pre-commit" not in (zizmor / "zizmor.log").read_text(encoding="utf-8")


def test_the_check_does_not_depend_on_the_inputs():
    """Neither input reaches the job's environment or the two steps, and
    neither step is skipped when actionlint failed."""
    assert "inputs." not in str(job()["env"])
    for name in (INSTALL, CHECK):
        assert "inputs." not in str(step(name)) and "INPUT_" not in str(step(name))
        assert "${{" not in step(name)["run"]
        assert "!cancelled()" in step(name)["if"]
        assert "continue-on-error" not in step(name)
    assert "continue-on-error" not in job()


@pytest.mark.parametrize("config", ["zizmor.yml", ".github/zizmor.yml"])
def test_neither_a_config_nor_an_ignore_comment_exempts(repo, zizmor, config):
    write(repo, ".github/workflows/t.yml", workflow("a/b@v1", "a/c@v1 # zizmor: ignore[unpinned-uses]"))
    write(repo, config, "rules:\n  unpinned-uses:\n    disable: true\n")
    proc = check(repo, zizmor)
    assert proc.returncode == 1
    assert proc.stdout.splitlines() == [*finding(".github/workflows/t.yml", 6, "a/b@v1"),
                                        *finding(".github/workflows/t.yml", 7, "a/c@v1")]


def test_a_gitignored_file_that_is_tracked_is_checked(repo, zizmor):
    write(repo, ".github/workflows/t.yml", workflow("a/b@v1"))
    write(repo, ".gitignore", "*\n")
    assert check(repo, zizmor).stdout.splitlines() == finding(".github/workflows/t.yml", 6, "a/b@v1")


@pytest.mark.parametrize("name, text", [
    (".github/workflows/bad.yml", "on: push\njobs:\n  a: [\n"),
    # Valid YAML, but no action definition.
    ("x/action.yml", "foo: 1\n"),
])
def test_a_file_zizmor_cannot_read_fails_instead_of_being_skipped(repo, zizmor, name, text):
    write(repo, ".github/workflows/t.yml", workflow(f"a/b@{DIGEST}"))
    write(repo, name, text)
    proc = check(repo, zizmor)
    assert proc.returncode == 1
    lines = proc.stdout.splitlines()
    assert lines[-1].startswith(NOT_CHECKED)
    assert all(line.startswith("zizmor: ") for line in lines[:-1])
    assert any(name in line for line in lines[:-1])


@pytest.mark.parametrize("status, output", [
    (1, "[]"), (2, "[]"), (3, "[]"), (10, "[]"), (101, "[]"), (127, ""),
    (0, ""), (0, "not json"), (0, "{}"), (0, "[] []"), (14, "["),
    (14, "[1]"), (14, "[{}]"), (14, '[{"ident": null}]')])
def test_an_unexpected_exit_or_output_fails(repo, tmp_path, status, output):
    stub_zizmor(tmp_path, status, output)
    write(repo, ".github/workflows/t.yml", workflow(f"a/b@{DIGEST}"))
    proc = check(repo, tmp_path)
    assert proc.returncode == 1
    first, last = proc.stdout.splitlines()
    assert first == "zizmor: ::error::a?::error::b#?[error]c"
    assert last.startswith(NOT_CHECKED)
    assert "Rename or move a file named action.yml or action.yaml that is not a GitHub action" in last


@pytest.mark.parametrize("locations", ["null", "[]", "[{}]", '[{"symbolic": {"kind": "Primary", "key": {"Remote": {}}}}]'])
def test_a_finding_of_an_unknown_shape_fails(repo, tmp_path, locations):
    stub_zizmor(tmp_path, 14, f'[{{"ident": "unpinned-uses", "locations": {locations}}}]')
    write(repo, ".github/workflows/t.yml", workflow(f"a/b@{DIGEST}"))
    proc = check(repo, tmp_path)
    assert proc.returncode != 0
    assert "is pinned" not in proc.stdout


def test_a_repository_without_workflow_or_action_files_passes(repo, tmp_path):
    write(repo, "README.md", "x\n")
    proc = check(repo, tmp_path)
    assert (proc.returncode, proc.stdout) == (0, "No workflow or action files found to check.\n")


def test_a_checkout_git_cannot_list_fails(tmp_path):
    work = tmp_path / "no-repo"
    work.mkdir()
    assert run_step(CHECK, work, tmp_path, GIT_CEILING_DIRECTORIES=str(tmp_path)).returncode != 0


@pytest.mark.parametrize("name, uses", [
    (".github/workflows/a\n::error::pwn.yml", "a/b@v1"),
    (".github/workflows/a\r::error::pwn.yml", "a/b@v1"),
    (".github/workflows/a##[error]pwn.yml", "a/b@v1"),
    (".github/workflows/a,line=1,title=x::pwn%0A.yml", "a/b@v1"),
    ("::error::pwn/action.yml", "a/b@v1"),
    (".github/workflows/t.yml", "'a/b@::error::pwn'"),
    (".github/workflows/t.yml", "'a/b@v1##[error]pwn%0A::error::x'"),
    (".github/workflows/t.yml", ">-\n          ::error::pwn/b@v1"),
])
def test_repository_content_cannot_start_a_workflow_command(repo, zizmor, name, uses):
    write(repo, name, composite(uses) if name.endswith("action.yml") else workflow(uses))
    proc = check(repo, zizmor)
    assert proc.returncode == 1
    lines = re.split(r"\r\n|\r|\n", proc.stdout.rstrip("\n"))
    assert len(lines) == 2, proc.stdout
    assert lines[0].startswith("./") and "##[" not in proc.stdout + proc.stderr
    # What sits between the first two `::` is the command: three properties,
    # so two commas, none added by a value.
    head, message = lines[1].removeprefix("::").split("::", 1)
    assert head.startswith("error file=") and head.count(",") == 2, head
    assert "%0A" not in message and "%0A" not in head
    assert "::" not in proc.stderr


@pytest.mark.parametrize("char", ["\x1b", "\x7f", "\x85", "\x9b"])
def test_control_characters_in_a_file_name_are_defused(repo, zizmor, char):
    write(repo, f".github/workflows/a{char}b.yml", workflow("a/b@v1"))
    proc = check(repo, zizmor)
    assert proc.returncode == 1
    assert proc.stdout.split("\n")[:-1] == finding(".github/workflows/a?b.yml", 6, "a/b@v1")


def test_an_unreadable_file_with_a_hostile_name_cannot_start_a_command(repo, zizmor):
    write(repo, ".github/workflows/a\n::error::pwn.yml", "on: [\n")
    proc = check(repo, zizmor)
    assert proc.returncode == 1 and proc.stderr == ""
    *log, last = proc.stdout.splitlines()
    assert log and all(line.startswith("zizmor: ") for line in log)
    assert last.startswith(NOT_CHECKED)


def test_this_repository_passes(zizmor, tmp_path):
    """On a copy of the tracked files as they are in the working tree."""
    names = subprocess.run(["git", "ls-files", "-z", "--", ".github", "actions"], cwd=REPO_ROOT, check=True,
                           capture_output=True, text=True).stdout.split("\0")
    copy = tmp_path / "copy"
    copy.mkdir()
    subprocess.run(["git", "init", "-q", str(copy)], check=True)
    for name in filter(None, names):
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO_ROOT / name, copy / name)
    assert (copy / ".github/workflows/reusable-actionlint.yaml").exists()
    proc = check(copy, zizmor)
    assert proc.returncode == 0, proc.stdout + proc.stderr
