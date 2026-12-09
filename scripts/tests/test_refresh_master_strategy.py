"""Behavioural tests for #524: the presentation branch is fast-forwarded first.

reusable-release-cd-refresh-master.yml runs three steps in sequence: the
strategy step reads the target's classic protection and ruleset rules, the
refresh step writes (fast-forward, else merge or reset), and the refusal step
fails the job when no write path is permitted. These tests run the steps'
real `run:` bodies in that order, the way the job wires their outputs, against
a `gh` stub and REAL git repositories: a bare `origin` and a clone of it, so
ancestry, the pushes and their flags are git's own.

#524: with GITHUB_TOKEN the classic protection endpoint is unreadable, `gh api`
printed its error body to stdout, the step took that body for readable
protection with every restriction off, merged into a linear-history master and
got a 409 -- where a plain fast-forward would have worked.
"""

from __future__ import annotations

import shutil

import pytest

from test_workflow_command_injection import commands, git, run  # noqa: F401 -- `run` is a fixture

WORKFLOW = "reusable-release-cd-refresh-master.yml"
STRATEGY = "Determine the write strategy from the target's protection"
REFRESH = "Refresh the presentation branch"
REFUSE = "Refuse: no permitted write path"

NOT_FOUND = '{"message":"Not Found","documentation_url":"https://docs.github.com/rest","status":"404"}'

# Like the real gh, a failed call prints the error body to STDOUT and exits
# non-zero. Each endpoint's body and exit status are set per test.
GH_STUB = r"""#!/usr/bin/env bash
echo "gh $*" >> "$STUB_LOG"
reply() { printf '%s\n' "$1"; exit "$2"; }
case "$2" in
  */merges) reply '{"sha":"0000000000000000000000000000000000000000"}' "${STUB_MERGE_EXIT:-0}" ;;
  */protection) reply "${STUB_PROT:-$NOT_FOUND}" "${STUB_PROT_EXIT:-1}" ;;
  */rules/branches/*) reply "${STUB_RULES:-[]}" "${STUB_RULES_EXIT:-0}" ;;
  */branches/*) reply "${STUB_BRANCH:-{\"protected\":true\}}" "${STUB_BRANCH_EXIT:-0}" ;;
  *) exit 2 ;;
esac
"""

LINEAR_NO_FORCE = '{"required_linear_history":{"enabled":true},"allow_force_pushes":{"enabled":false}}'
LINEAR_FORCE = '{"required_linear_history":{"enabled":true},"allow_force_pushes":{"enabled":true}}'
MERGE_OK = '{"required_linear_history":{"enabled":false},"allow_force_pushes":{"enabled":false}}'


def outputs(text: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in text.splitlines() if line)


@pytest.fixture
def repos(tmp_path):
    """A bare origin with `master` at base, a release tag v1.0.0 on a child of it."""
    origin = tmp_path / "origin.git"
    seed = tmp_path / "seed"
    git(tmp_path, "init", "-q", "--bare", "-b", "develop", str(origin))
    seed.mkdir()
    git(seed, "init", "-q", "-b", "develop")
    (seed / "f").write_text("base\n", encoding="utf-8")
    git(seed, "add", "-A")
    git(seed, "commit", "-q", "-m", "base")
    base = git(seed, "rev-parse", "HEAD")
    (seed / "f").write_text("release\n", encoding="utf-8")
    git(seed, "commit", "-q", "-am", "release")
    release = git(seed, "rev-parse", "HEAD")
    git(seed, "tag", "v1.0.0")
    git(seed, "remote", "add", "origin", str(origin))
    git(seed, "push", "-q", "origin", "develop", "v1.0.0", f"{base}:refs/heads/master")
    work = tmp_path / "work-clone"
    git(tmp_path, "clone", "-q", str(origin), str(work))

    def diverge() -> str:
        """Put a commit on origin's master that the release does not contain."""
        git(seed, "checkout", "-q", "-b", "side", base)
        (seed / "g").write_text("side\n", encoding="utf-8")
        git(seed, "add", "-A")
        git(seed, "commit", "-q", "-m", "side")
        side = git(seed, "rev-parse", "HEAD")
        git(seed, "push", "-q", "origin", f"{side}:refs/heads/master")
        return side

    return {"origin": origin, "work": work, "base": base, "release": release, "diverge": diverge}


@pytest.fixture
def job(run, repos, tmp_path):  # noqa: F811 -- the imported fixture
    git_log = tmp_path / "git.log"
    real_git = shutil.which("git")
    # STUB_MB_FAILS=n: the first n `git merge-base` calls exit 128, as when
    # the target's commit is not in the clone (#524 review, N1).
    git_stub = ('#!/usr/bin/env bash\necho "git $*" >> "$GIT_LOG"\n'
                'if [ "$1" = merge-base ] && [ -n "${STUB_MB_FAILS:-}" ]; then\n'
                '  n=$(cat "$GIT_LOG.mb" 2>/dev/null || echo 0)\n'
                '  if [ "$n" -lt "$STUB_MB_FAILS" ]; then echo $((n + 1)) > "$GIT_LOG.mb"; exit 128; fi\n'
                f'fi\nexec {real_git} "$@"\n')
    gh_log = tmp_path / "gh.log"

    def _job(env: dict[str, str]):
        base_env = {"TARGET": "master", "FROM_REF": "v1.0.0", "NOT_FOUND": NOT_FOUND, "GIT_LOG": str(git_log),
                    "GIT_TERMINAL_PROMPT": "0", **env}
        stubs = {"gh": GH_STUB, "git": git_stub}
        strategy, out, _ = run(WORKFLOW, STRATEGY, base_env, stubs_extra=stubs)
        assert strategy.returncode == 0, strategy.stdout + strategy.stderr
        assert commands(strategy) == []
        result = {"strategy": strategy, "outputs": outputs(out), "refresh": None, "refuse": None, "summary": ""}
        o = result["outputs"]
        refused = ""
        if o["mode"] != "blocked":
            refresh, out, summary = run(WORKFLOW, REFRESH, {**base_env, "MODE": o["mode"], "CAUSE": o["cause"]}, cwd=repos["work"],
                                        stubs_extra=stubs)
            result["refresh"], result["summary"] = refresh, summary
            refused = outputs(out).get("refused", "") if refresh.returncode == 0 else ""
        if o["mode"] == "blocked" or refused == "true":
            refuse, _, summary = run(WORKFLOW, REFUSE, {**base_env, "REASON": o["reason"], "CAUSE": o["cause"],
                                                        "DIVERGED": refused}, stubs_extra=stubs)
            result["refuse"], result["summary"] = refuse, summary
        result["gh"] = gh_log.read_text(encoding="utf-8") if gh_log.exists() else ""
        result["git"] = git_log.read_text(encoding="utf-8") if git_log.exists() else ""
        result["master"] = git(repos["origin"], "rev-parse", "refs/heads/master")
        return result

    return _job


def pushes(log: str) -> list[str]:
    return [line for line in log.splitlines() if line.startswith("git push")]


# --- (a) fast-forward first --------------------------------------------------


@pytest.mark.parametrize("protection, prot_exit", [
    (LINEAR_NO_FORCE, "0"),   # readable: linear history, no force pushes
    (NOT_FOUND, "1"),         # #524: GITHUB_TOKEN cannot read it
])
def test_an_ancestor_target_is_fast_forwarded_without_force_or_merge(job, repos, protection, prot_exit):
    r = job({"STUB_PROT": protection, "STUB_PROT_EXIT": prot_exit})
    assert r["refresh"].returncode == 0, r["refresh"].stdout + r["refresh"].stderr
    assert r["refuse"] is None
    assert r["master"] == repos["release"]
    [push] = pushes(r["git"])
    assert push == f"git push origin {repos['release']}:refs/heads/master"
    assert "--force" not in push
    assert "/merges" not in r["gh"]
    assert "is an ancestor of" in r["refresh"].stdout and "fast-forwarding it." in r["refresh"].stdout
    assert "| Strategy | " in r["summary"] and "(fast-forwarded) |" in r["summary"]


def test_the_524_run_now_fast_forwards(job, repos):
    # The exact #524 shape: protection unreadable with the error body on
    # stdout, no rulesets, master an ancestor of the release commit.
    r = job({})
    assert r["outputs"]["mode"] == "merge" and r["outputs"]["cause"] == "unverified"
    assert "  classic protection readable: no (absent or unreadable)" in r["strategy"].stdout.splitlines()
    assert r["refresh"].returncode == 0
    assert r["master"] == repos["release"]
    assert "/merges" not in r["gh"]


def test_already_current_writes_nothing(job, repos):
    git(repos["origin"], "update-ref", "refs/heads/master", repos["release"])
    r = job({"STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0"})
    assert r["refresh"].returncode == 0
    assert pushes(r["git"]) == [] and "/merges" not in r["gh"]
    assert "(already current) |" in r["summary"]


def test_a_missing_target_is_created(job, repos):
    git(repos["origin"], "update-ref", "-d", "refs/heads/master")
    r = job({})
    assert r["refresh"].returncode == 0
    assert r["master"] == repos["release"]
    assert "(created) |" in r["summary"]


# --- (b) unreadable classic protection: reset fails closed, merge is tried ----


def test_unreadable_protection_reads_as_unknown_not_as_unrestricted(run):  # noqa: F811
    proc, out, _ = run(WORKFLOW, STRATEGY, {"TARGET": "master", "NOT_FOUND": NOT_FOUND},
                       stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stderr
    o = outputs(out)
    # Not "merge commits are permitted": the merge is attempted, not known.
    assert o["mode"] == "merge" and o["cause"] == "unverified"
    assert o["reason"].startswith("the target's branch protection could not be read with this token and no "
                                  "ruleset requires linear history")
    assert "  classic protection readable: no (absent or unreadable)" in proc.stdout.splitlines()


def test_diverged_target_with_unreadable_protection_and_no_linear_rule_is_merged(job, repos):
    side = repos["diverge"]()
    r = job({})
    assert r["refresh"].returncode == 0, r["refresh"].stderr
    assert r["refuse"] is None
    assert "gh api repos/owner/repo/merges -f base=master -f head=" + repos["release"] in r["gh"]
    assert pushes(r["git"]) == [], "never a reset with unknown protection"
    assert r["master"] == side, "the stub merges nothing"
    assert "(merged) |" in r["summary"]


def test_a_rejected_unverified_merge_names_the_unreadable_protection(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_MERGE_EXIT": "1"})
    assert r["refresh"].returncode == 1
    assert r["refuse"] is None
    assert r["master"] == side and pushes(r["git"]) == []
    [line] = commands(r["refresh"])
    assert line.startswith("::error::Merging v1.0.0 into 'master' failed. The target's classic branch protection "
                           "could not be read with this token, so a linear-history requirement may be the cause. "
                           'Response: {"sha":')
    assert "`app-id` and `app-private-key`" in line and "(issue #524)." in line


def test_diverged_target_with_unreadable_protection_and_a_linear_rule_is_refused(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_RULES": '[{"type":"required_linear_history"}]'})
    assert r["outputs"] == {"mode": "refuse", "cause": "unreadable", "reason": r["outputs"]["reason"]}
    assert r["refuse"].returncode == 1
    assert r["master"] == side, "nothing is written"
    assert pushes(r["git"]) == [] and "/merges" not in r["gh"]
    [line] = commands(r["refuse"])
    assert line.startswith("::error::Cannot refresh 'master' to v1.0.0: the target has diverged from the release "
                           "commit, so it cannot be fast-forwarded, and merge commits are forbidden, and the "
                           "target's branch protection could not be read with this token")
    assert "`app-id`" in line and "fast-forwarded (issue #524)." in line
    assert "### Presentation branch NOT refreshed" in r["summary"]


def test_diverged_target_with_nothing_readable_is_refused_naming_both(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["outputs"]["cause"] == "both_unreadable"
    assert r["refuse"].returncode == 1
    assert r["master"] == side and pushes(r["git"]) == [] and "/merges" not in r["gh"]
    [line] = commands(r["refuse"])
    assert "neither the target's branch protection nor its ruleset rules could be read" in line
    assert "`app-id`" in line and "`contents: read`" in line


@pytest.mark.parametrize("protection", ['{"url":"x"}', '{"required_linear_history":"x","allow_force_pushes":[]}'])
def test_a_classic_object_missing_the_settings_counts_as_unknown(job, repos, protection):
    side = repos["diverge"]()
    r = job({"STUB_PROT": protection, "STUB_PROT_EXIT": "0"})
    assert r["outputs"]["mode"] == "merge" and r["outputs"]["cause"] == "unverified"
    assert ("  classic protection readable: yes, but incomplete (missing settings treated as unknown)"
            in r["strategy"].stdout.splitlines())
    assert "/merges" in r["gh"] and pushes(r["git"]) == []
    assert r["master"] == side


def test_missing_force_setting_never_resets(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_PROT": '{"required_linear_history":{"enabled":true}}', "STUB_PROT_EXIT": "0"})
    assert r["outputs"]["mode"] == "refuse" and r["outputs"]["cause"] == "unreadable"
    assert r["master"] == side and pushes(r["git"]) == []


# --- (c) merge when merge commits are known permitted -------------------------


@pytest.mark.parametrize("env", [
    {"STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0"},
    # protected=false on the branch: no classic protection, readable with contents: read.
    {"STUB_BRANCH": '{"protected":false}'},
])
def test_diverged_target_is_merged_when_merges_are_permitted(job, repos, env):
    side = repos["diverge"]()
    r = job(env)
    assert r["outputs"]["mode"] == "merge"
    assert r["refresh"].returncode == 0, r["refresh"].stderr
    assert r["refuse"] is None
    assert "gh api repos/owner/repo/merges -f base=master -f head=" + repos["release"] in r["gh"]
    assert pushes(r["git"]) == []
    assert r["master"] == side, "the stub merges nothing"
    assert "(merged) |" in r["summary"]


def test_a_failed_merge_does_not_claim_certainty(job, repos):
    repos["diverge"]()
    r = job({"STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0", "STUB_MERGE_EXIT": "1"})
    assert r["refresh"].returncode == 1
    [line] = commands(r["refresh"])
    assert line.startswith("::error::Merging v1.0.0 into 'master' failed. The strategy step read no rule against "
                           "merge commits")
    assert "even though" not in line


# --- (d) reset when only force pushes are permitted ---------------------------


def test_diverged_linear_target_with_force_pushes_is_reset_with_a_lease(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0"})
    assert r["outputs"]["mode"] == "reset"
    assert r["refresh"].returncode == 0, r["refresh"].stderr
    assert r["master"] == repos["release"]
    [push] = pushes(r["git"])
    assert push == f"git push --force-with-lease=master:{side} origin {repos['release']}:refs/heads/master"
    assert "/merges" not in r["gh"]
    assert "(reset) |" in r["summary"]


def test_diverged_target_forbidding_both_is_refused_as_forbidden(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_PROT": LINEAR_NO_FORCE, "STUB_PROT_EXIT": "0"})
    assert r["outputs"]["cause"] == "forbidden"
    assert r["refuse"].returncode == 1
    assert r["master"] == side
    [line] = commands(r["refuse"])
    assert "the target forbids merge commits and force pushes alike. Allow merge commits or force pushes" in line
    assert "app-id" not in line


# --- (e) unreadable ruleset rules --------------------------------------------


def test_a_failed_rules_read_does_not_crash_and_fails_closed(run):  # noqa: F811
    proc, out, _ = run(WORKFLOW, STRATEGY, {
        "TARGET": "master", "NOT_FOUND": NOT_FOUND, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0",
        "STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"}, stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stderr
    o = outputs(out)
    assert o["mode"] == "refuse" and o["cause"] == "rules_unreadable"
    assert o["reason"].startswith("the target's ruleset rules could not be read, so")
    assert ("  ruleset rules: unreadable (merge commits and force pushes treated as forbidden)"
            in proc.stdout.splitlines())


def test_a_rules_body_that_is_not_an_array_counts_as_unreadable(run):  # noqa: F811
    # A zero exit with an object body (not what the endpoint returns) must
    # not crash jq's `.[]?` reads or read as "no rules".
    proc, out, _ = run(WORKFLOW, STRATEGY, {
        "TARGET": "master", "NOT_FOUND": NOT_FOUND, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0",
        "STUB_RULES": NOT_FOUND}, stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stderr
    assert outputs(out)["mode"] == "refuse"


def test_unreadable_rules_never_reset_and_do_not_point_at_the_app(job, repos):
    # Classic protection permits the reset; unknown rules still forbid it.
    side = repos["diverge"]()
    r = job({"STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0", "STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["outputs"]["mode"] == "refuse" and r["outputs"]["cause"] == "rules_unreadable"
    assert r["refuse"].returncode == 1
    assert r["master"] == side and pushes(r["git"]) == [] and "/merges" not in r["gh"]
    [line] = commands(r["refuse"])
    assert "the run only fast-forwards" in line and "`contents: read`" in line and "re-run" in line
    assert "app-id" not in line


def test_rules_unreadable_still_fast_forwards(job, repos):
    r = job({"STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["refresh"].returncode == 0
    assert r["master"] == repos["release"]


# --- pull_request rule: still blocks every direct write ----------------------


def test_a_pull_request_rule_blocks_even_the_fast_forward(job, repos):
    r = job({"STUB_RULES": '[{"type":"pull_request"}]'})
    assert r["outputs"]["mode"] == "blocked"
    assert r["refresh"] is None
    assert r["refuse"].returncode == 1
    assert r["master"] == repos["base"]
    [line] = commands(r["refuse"])
    assert "neither a fast-forward, a merge nor a reset may be pushed directly" in line
    assert "Grant the release App a bypass actor" in line
    assert line.count("diverged") == 0


def test_hostile_target_in_strategy_and_refusal_lines_is_masked(run):  # noqa: F811
    target = "master\n::warning::injected"
    proc, out, _ = run(WORKFLOW, STRATEGY, {"TARGET": target, "NOT_FOUND": NOT_FOUND}, stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0
    assert commands(proc) == []
    o = outputs(out)
    proc, _, _ = run(WORKFLOW, REFUSE, {"TARGET": target, "FROM_REF": "v1", "REASON": o["reason"],
                                        "CAUSE": o["cause"], "DIVERGED": "true"})
    assert proc.returncode == 1
    [line] = commands(proc)
    assert line.startswith("::error::Cannot refresh 'master?::warning::injected' to v1: the target has diverged")


# --- ancestry that git cannot answer (#524 review, N1) -----------------------


def test_an_unanswerable_ancestry_is_fetched_and_asked_again(job, repos):
    r = job({"STUB_MB_FAILS": "1"})
    assert r["refresh"].returncode == 0, r["refresh"].stderr
    assert "git fetch --force origin refs/heads/master" in r["git"].splitlines()
    assert r["master"] == repos["release"]
    assert "(fast-forwarded) |" in r["summary"]


def test_an_ancestry_still_unanswerable_fails_without_writing(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0", "STUB_MB_FAILS": "2"})
    assert r["outputs"]["mode"] == "reset"
    assert r["refresh"].returncode == 1
    assert r["master"] == side and pushes(r["git"]) == [] and "/merges" not in r["gh"]
    [line] = commands(r["refresh"])
    assert line.startswith(f"::error::Could not tell whether 'master' at {side} is an ancestor of {repos['release']}, "
                           "even after fetching it again")
