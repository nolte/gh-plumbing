"""Tests for the draft-notes Vale check of reusable-release-drafter.yml (#615).

The publish gate in reusable-release-publish.yml was the only Vale run over
release notes, so the notes met their only prose check at the irreversible
step and every release's first dispatch failed there. The drafter now lints the
draft it just wrote on every run -- but as an early hint only: every outcome
ends with exit 0, so a wording finding never turns the develop push red. A
regression either way is invisible in a normal run: a check that starts to
block turns develop-health red over prose, one that is dropped or skips
silently brings #615 back.

The step's `run:` body is read from the workflow file itself and run under
bash against stubs for `gh` and `vale`, with the checkout and install steps'
outcomes as the runner would pass them, as in test_release_publish_vale.py.
"""

from __future__ import annotations

import json
import os
import re
import pathlib
import subprocess

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = REPO_ROOT / ".github" / "workflows" / "reusable-release-drafter.yml"
PUBLISH = REPO_ROOT / ".github" / "workflows" / "reusable-release-publish.yml"
CHECK = "Check the draft notes with Vale"

GH_STUB = """#!/usr/bin/env bash
echo "gh $*" >> "$STUB_LOG"
printf '%s' "$STUB_RELEASE"
exit "$STUB_GH_EXIT"
"""

VALE_STUB = """#!/usr/bin/env bash
echo "vale $*" >> "$STUB_LOG"
if [[ "$1" == "sync" ]]; then exit "$STUB_SYNC_EXIT"; fi
cp "$2" "$STUB_SEEN"
printf '%s\\n' "$STUB_VALE_OUT"
exit "$STUB_CHECK_EXIT"
"""


def steps() -> list[dict]:
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    return doc["jobs"]["update_release_draft"]["steps"]


def step(name: str) -> dict:
    [found] = [s for s in steps() if s.get("name") == name]
    return found


@pytest.fixture
def run(tmp_path):
    stubs = tmp_path / "stubs"
    stubs.mkdir()
    for name, body in (("gh", GH_STUB), ("vale", VALE_STUB)):
        stub = stubs / name
        stub.write_text(body, encoding="utf-8")
        stub.chmod(0o755)
    work = tmp_path / "work"
    work.mkdir()
    script = tmp_path / "step.sh"
    script.write_text(step(CHECK)["run"], encoding="utf-8")
    log = tmp_path / "calls.log"

    def _run(outcome: str = "success", result: str = "installed", *, body: str = "Fixes the thing.",
             tag: str = "v9.9.9", draft_id: str = "4242", vale_ini: bool = True,
             checkout: str = "success", gh_exit: int = 0, sync: int = 0, check: int = 0,
             vale_out: str = ""):
        log.write_text("", encoding="utf-8")
        ini = work / ".vale.ini"
        if vale_ini:
            ini.write_text("MinAlertLevel = suggestion\n", encoding="utf-8")
        elif ini.exists():
            ini.unlink()
        env = {
            "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}",
            "REPO": "owner/repo",
            "GH_TOKEN": "unused",
            "DRAFT_ID": draft_id,
            "CHECKOUT_OUTCOME": checkout,
            "VALE_OUTCOME": outcome,
            "VALE_RESULT": result,
            "STUB_LOG": str(log),
            "STUB_SEEN": str(tmp_path / "seen.md"),
            "STUB_RELEASE": json.dumps({"id": 4242, "tag_name": tag, "body": body, "draft": True}),
            "STUB_GH_EXIT": str(gh_exit),
            "STUB_SYNC_EXIT": str(sync),
            "STUB_CHECK_EXIT": str(check),
            "STUB_VALE_OUT": vale_out,
            "LC_ALL": "C.UTF-8",
            # jq may be an asdf shim, which reads its version from the home
            # directory.
            "HOME": os.environ.get("HOME", str(tmp_path)),
        }
        proc = subprocess.run(["bash", "-e", str(script)], cwd=work, env=env,
                              capture_output=True, text=True, check=False)
        calls = [line for line in log.read_text(encoding="utf-8").splitlines() if line]
        return proc, calls

    return _run


# --- install failures warn, never fail -------------------------------------


def test_download_failure_warns_and_skips(run):
    proc, calls = run("failure", "download-failed")
    assert proc.returncode == 0
    assert "::warning::Could not download Vale" in proc.stdout
    assert calls == [], "nothing else runs once the check is skipped"


def test_checksum_mismatch_warns_and_says_to_investigate(run):
    proc, calls = run("failure", "checksum-mismatch")
    assert proc.returncode == 0
    assert "::warning::" in proc.stdout
    assert "no longer matches the SHA-256" in proc.stdout
    assert "Investigate before publishing" in proc.stdout
    assert "::error::" not in proc.stdout
    assert calls == []


@pytest.mark.parametrize("result", ["invalid-pin", "unsupported-platform", "run-failed", "", "something-new"])
def test_every_other_install_failure_warns(run, result):
    proc, calls = run("failure", result)
    assert proc.returncode == 0
    assert "::warning::Installing Vale failed with result" in proc.stdout
    assert calls == []


def test_vale_sync_failure_warns_and_skips(run):
    proc, calls = run(sync=1)
    assert proc.returncode == 0
    assert "::warning::'vale sync' could not fetch the style packages" in proc.stdout
    assert not any(c.startswith("vale --minAlertLevel") for c in calls)


# --- findings warn with the fix, a clean draft passes ----------------------


def test_vale_errors_warn_with_the_fix_command(run, tmp_path):
    proc, calls = run(check=1, vale_out="draft-notes.vale.md:1:1:Vale.Spelling:Did you really mean 'teh'?")
    assert proc.returncode == 0
    assert "Did you really mean 'teh'?" in proc.stdout, "the Vale output reaches the log"
    assert "::warning::The notes of draft 'v9.9.9' carry Vale errors" in proc.stdout
    assert "gh release edit 'v9.9.9' --notes-file ..." in proc.stdout
    assert "before dispatching Release Publish" in proc.stdout
    assert "::error::" not in proc.stdout
    assert "vale --minAlertLevel=error draft-notes.vale.md" in calls
    assert not (tmp_path / "work" / "draft-notes.vale.md").exists(), "the notes file is removed"


def test_vale_that_cannot_run_warns(run):
    proc, _ = run(check=2)
    assert proc.returncode == 0
    assert "::warning::Vale could not check the notes of draft 'v9.9.9'" in proc.stdout


def test_clean_notes_pass(run):
    proc, calls = run()
    assert proc.returncode == 0
    assert "Draft notes pass Vale at error level." in proc.stdout
    assert "::warning::" not in proc.stdout
    assert calls == ["gh api repos/owner/repo/releases/4242", "vale sync",
                     "vale --minAlertLevel=error draft-notes.vale.md"]


def test_vale_output_is_neutralised(run):
    proc, _ = run(check=1, vale_out="x\r::error::forged ##[error]forged")
    assert proc.returncode == 0
    assert "\r" not in proc.stdout
    assert "##[" not in proc.stdout
    assert "x?::error::forged #?[error]forged" in proc.stdout


# --- bot handles are read as the publish gate reads them (#630) -------------


@pytest.mark.parametrize(
    ("line", "seen"),
    [
        (
            "- `chore(deps): update x` (#1) @[renovate[bot]](https://github.com/apps/renovate)",
            "- `chore(deps): update x` (#1) bot",
        ),
        ("- `chore(deps): update x` (#1) @dependabot[bot]", "- `chore(deps): update x` (#1) bot"),
        (
            "Thanks (@renovate[bot], @[github-actions[bot]](https://github.com/apps/github-actions))",
            "Thanks (bot, bot)",
        ),
        # Left alone: a link destination that is no App page, a human handle.
        ("@[renovate[bot]](https://example.com/apps/renovate)", "@[renovate[bot]](https://example.com/apps/renovate)"),
        ("- `fix: y` (#2) @nolte", "- `fix: y` (#2) @nolte"),
    ],
)
def test_vale_does_not_read_a_bot_handle(run, tmp_path, line, seen):
    proc, _ = run(body=f"## Changes\n\n{line}\n")
    assert proc.returncode == 0
    assert (tmp_path / "seen.md").read_text(encoding="utf-8") == f"## Changes\n\n{seen}\n"


def bot_handle_expressions(run_body: str) -> list[str]:
    [body] = re.findall(r"bot_handles\(\) \{\n(.*?)\n\s*\}", run_body, flags=re.S)
    return re.findall(r"-e '([^']*)'", body)


def test_bot_handle_stand_in_matches_the_publish_gate():
    # This check is only worth its warning while it reads the notes the way
    # the gate does: a difference warns on text the gate accepts, or stays
    # quiet on text it refuses.
    publish = yaml.safe_load(PUBLISH.read_text(encoding="utf-8"))
    [gate] = [s for job in publish["jobs"].values() for s in job.get("steps", [])
              if s.get("name") == "Check the release notes with Vale"]
    here = bot_handle_expressions(step(CHECK)["run"])
    assert len(here) == 2
    assert here == bot_handle_expressions(gate["run"])


# --- skips -----------------------------------------------------------------


def test_empty_body_is_skipped(run):
    proc, calls = run(body="  \n")
    assert proc.returncode == 0
    assert "::notice::The notes of draft 'v9.9.9' are empty" in proc.stdout
    assert not any(c.startswith("vale") for c in calls)


def test_no_vale_ini_is_skipped_with_a_notice(run):
    proc, calls = run("skipped", "", vale_ini=False)
    assert proc.returncode == 0
    assert "::notice::No .vale.ini in the repository root" in proc.stdout
    assert "::warning::" not in proc.stdout
    assert calls == [], "neither gh nor vale runs"


def test_failed_checkout_warns(run):
    proc, calls = run("skipped", "", vale_ini=False, checkout="failure")
    assert proc.returncode == 0
    assert "::warning::Could not check out the repository" in proc.stdout
    assert calls == []


@pytest.mark.parametrize("draft_id", ["", "12; rm -rf /", "abc"])
def test_no_usable_release_id_is_skipped(run, draft_id):
    proc, calls = run(draft_id=draft_id)
    assert proc.returncode == 0
    assert "::notice::release-drafter reported no release id" in proc.stdout
    assert calls == []


def test_unreadable_release_warns(run):
    proc, calls = run(gh_exit=1)
    assert proc.returncode == 0
    assert "::warning::Could not read draft release 4242" in proc.stdout
    assert not any(c.startswith("vale") for c in calls)


def test_draft_is_read_by_id_not_by_tag(run):
    _, calls = run()
    assert calls[0] == "gh api repos/owner/repo/releases/4242"
    assert not any("release view" in c or "release list" in c for c in calls)


# --- an editable tag is masked (#492) --------------------------------------


@pytest.mark.parametrize("check", [0, 1])
def test_tag_with_control_characters_is_masked(run, check):
    tag = "v1\n::error::forged\r##[error]forged"
    proc, _ = run(tag=tag, check=check, body="x" if check else "  ")
    assert proc.returncode == 0
    lines = proc.stdout.splitlines()
    assert not any(line.startswith("::error::") for line in lines)
    assert "##[" not in proc.stdout
    assert "\r" not in proc.stdout
    assert "v1?::error::forged?#?[error]forged" in proc.stdout


# --- wiring ----------------------------------------------------------------


def test_check_runs_after_the_restore_and_tolerates_failure():
    names = [s.get("name") for s in steps()]
    drafter = names.index("Update Release Draft")
    restore = names.index("Restore project-context block")
    checkout = names.index("Check out the repository for its Vale configuration")
    pinned = names.index("Check out gh-plumbing at the pinned commit")
    install = names.index("Install Vale (checksum-verified)")
    check = names.index(CHECK)
    assert drafter < restore < checkout < pinned < install < check
    assert check == len(names) - 1

    for i in (checkout, pinned, install, check):
        assert steps()[i]["continue-on-error"] is True, names[i]
    assert "if" not in steps()[check], "the check always reports, also when the install was skipped"


def test_install_and_pinned_checkout_match_the_publish_gate():
    inst = step("Install Vale (checksum-verified)")
    assert inst["id"] == "vale"
    assert inst["uses"] == "./.gh-plumbing/actions/setup-vale"
    assert inst["with"] == {"version-file": ".gh-plumbing/.vale-version"}
    assert "secrets" not in str(inst), "no secret reaches the action"

    co = step("Check out gh-plumbing at the pinned commit")
    assert co["with"]["repository"] == "${{ job.workflow_repository }}"
    assert co["with"]["ref"] == "${{ job.workflow_sha }}"
    assert co["with"]["path"] == ".gh-plumbing"
    assert co["with"]["persist-credentials"] is False

    caller = step("Check out the repository for its Vale configuration")
    assert caller["id"] == "checkout"
    assert caller["with"]["persist-credentials"] is False
    assert "repository" not in caller["with"] and "path" not in caller["with"]

    for s in (inst, co):
        assert s["if"] == "${{ hashFiles('.vale.ini') != '' }}", "a caller without Vale downloads nothing"


def test_check_reads_the_drafters_release_id():
    assert step("Update Release Draft")["id"] == "drafter"
    env = step(CHECK)["env"]
    assert env["DRAFT_ID"] == "${{ steps.drafter.outputs.id }}"
    assert env["CHECKOUT_OUTCOME"] == "${{ steps.checkout.outcome }}"
    assert env["VALE_OUTCOME"] == "${{ steps.vale.outcome }}"
    assert env["VALE_RESULT"] == "${{ steps.vale.outputs.result }}"
    assert "--minAlertLevel=error" in step(CHECK)["run"]
    # Every exit is 0: the check warns, it never fails the drafter.
    code = "\n".join(line for line in step(CHECK)["run"].splitlines()
                     if not line.lstrip().startswith("#"))
    assert set(re.findall(r"\bexit\b\s*(\S*)", code)) == {"0"}


def test_new_steps_are_bounded_in_time():
    for name in (CHECK, "Install Vale (checksum-verified)",
                 "Check out gh-plumbing at the pinned commit",
                 "Check out the repository for its Vale configuration"):
        assert step(name)["timeout-minutes"] == 5


def test_job_permissions_are_unchanged():
    doc = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    assert doc["jobs"]["update_release_draft"]["permissions"] == {
        "contents": "write", "pull-requests": "read"}
