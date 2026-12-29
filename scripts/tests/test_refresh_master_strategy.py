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

#525: a pull-request requirement (a `pull_request` ruleset rule or classic
required reviews) no longer skips the write: it is attempted, and a push GitHub
rejects fails the job through the refusal step with a diagnosis. A target that
already contains the release commit is never moved, and the rules read is
paginated. The `job` fixture evaluates each step's real `if:` and `env:` from
the workflow file, so the wiring between the steps is the file's own.
"""

from __future__ import annotations

import html
import pathlib
import re
import shutil

import pytest
import yaml

from test_workflow_command_injection import commands, git, run  # noqa: F401 -- `run` is a fixture

WORKFLOW = "reusable-release-cd-refresh-master.yml"
STRATEGY = "Determine the write strategy from the target's protection"
REFRESH = "Refresh the presentation branch"
REFUSE = "Refuse: no permitted write path"

NOT_FOUND = '{"message":"Not Found","documentation_url":"https://docs.github.com/rest","status":"404"}'

# Like the real gh, a failed call prints the error body to STDOUT and exits
# non-zero. Each endpoint's body and exit status are set per test. The stub's
# rules endpoint has a second page (STUB_RULES_PAGE2) only under `--paginate`.
# Real gh joins array pages into ONE array (cli/cli pkg/cmd/api/pagination.go,
# paginatedArrayReader), so that is the stub's default; STUB_PAGINATE=concat
# prints the pages one after another instead, a form the step tolerates.
# STUB_RULES_SILENT=1: the rules call prints nothing and exits 0.
GH_STUB = r"""#!/usr/bin/env bash
echo "gh $*" >> "$STUB_LOG"
reply() { printf '%s\n' "$1"; exit "$2"; }
case "$2" in
  */merges) reply "${STUB_MERGE_BODY:-{\"sha\":\"0000000000000000000000000000000000000000\"\}}" "${STUB_MERGE_EXIT:-0}" ;;
  */protection) reply "${STUB_PROT:-$NOT_FOUND}" "${STUB_PROT_EXIT:-1}" ;;
  */rules/branches/*)
    [ -z "${STUB_RULES_SILENT:-}" ] || exit "${STUB_RULES_EXIT:-0}"
    case " $* " in
      *" --paginate "*)
        if [ -n "${STUB_RULES_PAGE2:-}" ] && [ "${STUB_PAGINATE:-join}" = join ]; then
          reply "$(jq -cn --argjson a "${STUB_RULES:-[]}" --argjson b "$STUB_RULES_PAGE2" '$a + $b')" "${STUB_RULES_EXIT:-0}"
        fi
        reply "${STUB_RULES:-[]}${STUB_RULES_PAGE2:-}" "${STUB_RULES_EXIT:-0}" ;;
      *) reply "${STUB_RULES:-[]}" "${STUB_RULES_EXIT:-0}" ;;
    esac ;;
  */branches/*) reply "${STUB_BRANCH:-{\"protected\":true\}}" "${STUB_BRANCH_EXIT:-0}" ;;
  *) exit 2 ;;
esac
"""

LINEAR_NO_FORCE = '{"required_linear_history":{"enabled":true},"allow_force_pushes":{"enabled":false}}'
LINEAR_FORCE = '{"required_linear_history":{"enabled":true},"allow_force_pushes":{"enabled":true}}'
MERGE_OK = '{"required_linear_history":{"enabled":false},"allow_force_pushes":{"enabled":false}}'
# Classic protection as GitHub returns it with "Require a pull request before
# merging" on: the key is present only when the requirement is.
REVIEWS = ('{"required_linear_history":{"enabled":true},"allow_force_pushes":{"enabled":false},'
           '"required_pull_request_reviews":{"required_approving_review_count":1}}')
PR_RULE = '[{"type":"pull_request","parameters":{"required_approving_review_count":1}}]'
# The fixed sentence after any failed write (#525 re-review, N1): the write may
# have landed, so the target's state is not claimed.
RERUN = ("It may have reached the target anyway; a re-run is safe, since it leaves a target that already has "
         "the release where it is. ")
# What holds for unreadable classic protection (#535): no token this workflow
# is given can read it, the portfolio App's included.
NEITHER = ("Neither `GITHUB_TOKEN` nor the portfolio App token can read classic branch protection (the App holds no "
           "`administration` permission on purpose)")
# What holds for unreadable ruleset rules (#541): the endpoint needs the
# "Metadata" repository permission (read), per GitHub's REST docs "Get rules
# for a branch", and every token valid for the repository has it: a classic
# token needs the scope for a private repository and, under SAML SSO, the
# organisation's authorisation, which "valid for this repository" covers
# (review N4).
RULESETS = ("The rulesets endpoint needs only metadata read access, which every token valid for this repository "
            "has, so an unreadable answer is a failed request: re-run the job, and if it repeats, check that the "
            "token is valid for this repository.")

# What GitHub answers a push that a ruleset or branch protection forbids,
# shaped like GH013/GH006, with a line that would open a workflow command if
# it reached the log unmasked.
REJECTING_HOOK = r"""#!/usr/bin/env bash
echo "error: GH013: Repository rule violations found for refs/heads/master." >&2
echo "- Changes must be made through a pull request. ##[warning]injected" >&2
exit 1
"""

WORKFLOW_DOC = yaml.safe_load(
    (pathlib.Path(__file__).resolve().parents[2] / ".github" / "workflows" / WORKFLOW).read_text(encoding="utf-8"))
STEPS = {s.get("name"): s for s in WORKFLOW_DOC["jobs"]["refresh_presentation_branch"]["steps"]}
EXPRESSION = re.compile(r"\$\{\{\s*(.*?)\s*\}\}")


def outputs(text: str) -> dict[str, str]:
    return dict(line.split("=", 1) for line in text.splitlines() if line)


def _term(term: str, ctx: dict[str, str]) -> str:
    term = term.strip()
    if term.startswith("'") and term.endswith("'"):
        return term[1:-1]
    return ctx.get(term, "")


def _value(expr: str, ctx: dict[str, str]) -> str:
    """`a || b` as a value: the first non-empty operand, as the runner does."""
    for term in expr.split("||"):
        if v := _term(term, ctx):
            return v
    return ""


def _condition(expr: str, ctx: dict[str, str]) -> bool:
    """The `if:` subset this workflow uses: `x == 'l'`, `x != 'l'`, joined by `&&` and `||`."""
    def atom(a: str) -> bool:
        for op in ("==", "!="):
            if op in a:
                left, right = a.split(op, 1)
                return (_term(left, ctx) == _term(right, ctx)) == (op == "==")
        return _term(a, ctx) != ""
    return any(all(atom(a) for a in alt.split("&&")) for alt in expr.split("||"))


def step_env(name: str, ctx: dict[str, str]) -> dict[str, str]:
    return {k: EXPRESSION.sub(lambda m: _value(m.group(1), ctx), str(v))
            for k, v in (STEPS[name].get("env") or {}).items()}


def step_runs(name: str, ctx: dict[str, str]) -> bool:
    cond = STEPS[name].get("if")
    if cond is None:
        return True
    return _condition(EXPRESSION.sub(lambda m: m.group(1), str(cond)), ctx)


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

    def ahead() -> str:
        """Put origin's master on a child of the release commit (#525, G3)."""
        git(seed, "checkout", "-q", "-b", "later", release)
        (seed / "f").write_text("later\n", encoding="utf-8")
        git(seed, "commit", "-q", "-am", "later")
        later = git(seed, "rev-parse", "HEAD")
        git(seed, "push", "-q", "origin", f"{later}:refs/heads/master")
        return later

    def reject_pushes() -> None:
        """Make origin refuse every ref update, as GitHub does under a rule the pusher can't bypass."""
        hook = origin / "hooks" / "pre-receive"
        hook.write_text(REJECTING_HOOK, encoding="utf-8")
        hook.chmod(0o755)

    return {"origin": origin, "work": work, "base": base, "release": release, "diverge": diverge,
            "ahead": ahead, "reject_pushes": reject_pushes}


@pytest.fixture
def job(run, repos, tmp_path):  # noqa: F811 -- the imported fixture
    git_log = tmp_path / "git.log"
    real_git = shutil.which("git")
    # STUB_MB_FAILS=n: the first n `git merge-base` calls exit 128, as when
    # the target's commit is not in the clone (#524 review, N1).
    # STUB_PUSH_FAIL=text: every push prints text and exits 128 without
    # reaching origin, as git does when the network fails.
    # STUB_MOVE_BEFORE_PUSH=sha: origin's master is moved to sha just before
    # the push, as another writer would, so a lease goes stale.
    # STUB_PUSH_LANDS_THEN_FAIL=text: the push really reaches origin, then
    # text is printed and git exits 128, as when the connection drops after
    # the remote accepted the update (#525 re-review, N1).
    git_stub = ('#!/usr/bin/env bash\necho "git $*" >> "$GIT_LOG"\n'
                'if [ "$1" = merge-base ] && [ -n "${STUB_MB_FAILS:-}" ]; then\n'
                '  n=$(cat "$GIT_LOG.mb" 2>/dev/null || echo 0)\n'
                '  if [ "$n" -lt "$STUB_MB_FAILS" ]; then echo $((n + 1)) > "$GIT_LOG.mb"; exit 128; fi\n'
                'fi\n'
                'if [ "$1" = push ] && [ -n "${STUB_PUSH_FAIL:-}" ]; then printf \'%s\\n\' "$STUB_PUSH_FAIL" >&2; exit 128; fi\n'
                'if [ "$1" = push ] && [ -n "${STUB_MOVE_BEFORE_PUSH:-}" ]; then\n'
                f'  {real_git} --git-dir="$STUB_ORIGIN" update-ref refs/heads/master "$STUB_MOVE_BEFORE_PUSH"\n'
                'fi\n'
                'if [ "$1" = push ] && [ -n "${STUB_PUSH_LANDS_THEN_FAIL:-}" ]; then\n'
                f'  {real_git} "$@" >/dev/null 2>&1\n'
                '  printf \'%s\\n\' "$STUB_PUSH_LANDS_THEN_FAIL" >&2; exit 128\n'
                f'fi\nexec {real_git} "$@"\n')
    gh_log = tmp_path / "gh.log"

    def _job(env: dict[str, str]):
        base_env = {"TARGET": "master", "FROM_REF": "v1.0.0", "NOT_FOUND": NOT_FOUND, "GIT_LOG": str(git_log),
                    "GIT_TERMINAL_PROMPT": "0", "STUB_ORIGIN": str(repos["origin"]), **env}
        stubs = {"gh": GH_STUB, "git": git_stub}
        # The expression context: the job's inputs and each step's outputs,
        # as the runner exposes them to the later steps' `if:` and `env:`.
        ctx = {"inputs.target_branch": base_env["TARGET"], "inputs.from_branch": base_env["FROM_REF"],
               "secrets.token": "unused"}
        strategy, out, _ = run(WORKFLOW, STRATEGY, {**base_env, **step_env(STRATEGY, ctx)}, stubs_extra=stubs)
        assert strategy.returncode == 0, strategy.stdout + strategy.stderr
        assert commands(strategy) == []
        result = {"strategy": strategy, "outputs": outputs(out), "refresh": None, "refuse": None, "summary": ""}
        ctx.update({f"steps.strategy.outputs.{k}": v for k, v in result["outputs"].items()})
        failed = False
        if step_runs(REFRESH, ctx):
            refresh, out, summary = run(WORKFLOW, REFRESH, {**base_env, **step_env(REFRESH, ctx)}, cwd=repos["work"],
                                        stubs_extra=stubs)
            result["refresh"], result["summary"] = refresh, summary
            failed = refresh.returncode != 0
            if not failed:
                result["refresh_outputs"] = outputs(out)
                ctx.update({f"steps.refresh.outputs.{k}": v for k, v in outputs(out).items()})
        # A step without a status function in `if:` runs only while every
        # earlier step succeeded.
        if not failed and step_runs(REFUSE, ctx):
            refuse, _, summary = run(WORKFLOW, REFUSE, {**base_env, **step_env(REFUSE, ctx)}, stubs_extra=stubs)
            result["refuse"], result["summary"] = refuse, summary
        result["gh"] = gh_log.read_text(encoding="utf-8") if gh_log.exists() else ""
        result["git"] = git_log.read_text(encoding="utf-8") if git_log.exists() else ""
        result["master"] = git(repos["origin"], "for-each-ref", "--format=%(objectname)", "refs/heads/master")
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
    assert "### Presentation branch left unchanged" in r["summary"]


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
                           "could not be read with this token, so a linear-history requirement or required pull "
                           "request reviews it holds may be the cause. "
                           'Response: {"sha":')
    assert NEITHER in line and "app-id" not in line
    assert line.endswith("bring the target back onto the release history so it can be fast-forwarded (issue #524).")


def test_diverged_target_with_unreadable_protection_and_a_linear_rule_is_refused(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_RULES": '[{"type":"required_linear_history"}]'})
    assert r["outputs"] == {"mode": "refuse", "cause": "unreadable", "reason": r["outputs"]["reason"],
                            "unread": "classic"}
    assert r["refuse"].returncode == 1
    assert r["master"] == side, "nothing is written"
    assert pushes(r["git"]) == [] and "/merges" not in r["gh"]
    [line] = commands(r["refuse"])
    assert line.startswith("::error::Cannot refresh 'master' to v1.0.0: the target has diverged from the release "
                           "commit, so it cannot be fast-forwarded, and merge commits are forbidden, and the "
                           "target's branch protection could not be read with this token")
    assert NEITHER in line and "app-id" not in line and "fast-forwarded (issue #524)." in line
    assert "### Presentation branch NOT refreshed" in r["summary"]


def test_diverged_target_with_nothing_readable_is_refused_naming_both(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["outputs"]["cause"] == "both_unreadable"
    assert r["refuse"].returncode == 1
    assert r["master"] == side and pushes(r["git"]) == [] and "/merges" not in r["gh"]
    [line] = commands(r["refuse"])
    assert "neither the target's branch protection nor its ruleset rules could be read" in line
    assert NEITHER in line and "app-id" not in line
    assert RULESETS in line and "`contents: read`" not in line
    assert line.endswith("Alternatively, bring the target back onto the release history so it can be fast-forwarded "
                         "(issue #524).")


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
    assert RULESETS + " Until the rules are readable the run only fast-forwards (issue #524)." in line
    assert "`contents: read`" not in line
    assert "app-id" not in line


def test_rules_unreadable_still_fast_forwards(job, repos):
    r = job({"STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["refresh"].returncode == 0
    assert r["master"] == repos["release"]


# --- pull-request requirement: attempt, then diagnose (#525, G1 + G4) --------


def test_a_pull_request_rule_with_a_bypass_is_fast_forwarded(job, repos):
    # Criterion 1: GitHub accepts the push (the token's actor bypasses the rule).
    r = job({"STUB_RULES": PR_RULE})
    assert r["outputs"]["mode"] != "blocked"
    assert r["outputs"]["pull_request"] == "ruleset"
    assert r["refresh"].returncode == 0, r["refresh"].stdout + r["refresh"].stderr
    assert r["refuse"] is None
    assert r["master"] == repos["release"]
    [push] = pushes(r["git"])
    assert push == f"git push origin {repos['release']}:refs/heads/master"
    assert "(fast-forwarded) |" in r["summary"]
    assert ("  pull request required: yes, by a `pull_request` ruleset rule; the write is attempted and succeeds "
            "only if this token's actor may bypass it" in r["strategy"].stdout.splitlines())


def test_a_pull_request_rule_without_a_bypass_fails_through_the_refusal(job, repos):
    # Criterion 2 (rewrites test_a_pull_request_rule_blocks_even_the_fast_forward).
    repos["reject_pushes"]()
    r = job({"STUB_RULES": PR_RULE})
    assert len(pushes(r["git"])) == 1, "the fast-forward is attempted"
    assert r["master"] == repos["base"], "nothing is written"
    assert r["refresh"].returncode == 0, "no raw git failure ends the run"
    assert commands(r["refresh"]) == []
    assert set(r["refresh_outputs"]) == {"rejected", "rejection"}
    assert r["refresh_outputs"]["rejected"] == "fast-forward"
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    assert line.startswith("::error::Could not confirm the refresh of 'master' to v1.0.0: the fast-forward push failed. "
                           f"{RERUN}The likely cause is the target's `pull_request` ruleset rule, which "
                           "requires every change to arrive through a pull request")
    assert "bypass list of the target's ruleset" in line and "relax the rule" in line
    assert "stop refreshing this branch" in line
    assert "GH013: Repository rule violations found" in line and "#?[warning]injected" in line
    assert "diverged" not in line
    # Classic protection is unreadable here: a requirement there may be the
    # cause instead, and the ruleset remedy would not lift it.
    assert "Part of the target's protection could not be read with this token" in line
    # #534: the write may have landed, so the summary does not say it did not.
    assert "### Presentation branch refresh not confirmed" in r["summary"]
    assert "NOT refreshed" not in r["summary"]
    assert "GH013" in r["summary"] and "##[" not in r["summary"]


def test_classic_required_reviews_without_a_bypass_fails_naming_them(job, repos):
    # Criterion 3: classic protection is readable and requires reviews.
    repos["reject_pushes"]()
    r = job({"STUB_PROT": REVIEWS, "STUB_PROT_EXIT": "0"})
    assert len(pushes(r["git"])) == 1
    assert r["master"] == repos["base"]
    assert r["refresh"].returncode == 0 and commands(r["refresh"]) == [], "no raw git failure ends the run"
    assert r["refuse"].returncode == 1
    assert r["outputs"]["pull_request"] == "classic"
    [line] = commands(r["refuse"])
    assert ("The likely cause is the target's classic branch protection, which requires pull request reviews "
            "(`required_pull_request_reviews`)" in line)
    assert "bypass required pull requests" in line and "stop refreshing this branch" in line
    assert "ruleset rule" not in line and "could not be read" not in line
    assert "GH013" in line


def test_a_rejected_fast_forward_without_a_known_requirement_names_the_unread_protection(job, repos):
    # Criterion 4: classic protection unreadable, no pull_request rule read.
    repos["reject_pushes"]()
    r = job({})
    assert r["master"] == repos["base"]
    assert r["refresh"].returncode == 0 and commands(r["refresh"]) == [], "no raw git failure ends the run"
    assert r["refuse"].returncode == 1
    assert "pull_request" not in r["outputs"]
    assert r["outputs"]["unread"] == "classic"
    [line] = commands(r["refuse"])
    assert line.startswith("::error::Could not confirm the refresh of 'master' to v1.0.0: the fast-forward push failed. "
                           f"{RERUN}The strategy step read no pull-request requirement, but the target's "
                           "branch protection could not be read with this token, so a requirement it holds may be "
                           "the cause")
    assert NEITHER in line and "app-id" not in line
    assert "check the target's branch protection against this token's actor" in line
    assert "next run names" not in line, "nothing lets the next run read it (#535)"
    # git's response, every line kept on one masked line, git's padding trimmed.
    assert ("Response: remote: error: GH013: Repository rule violations found for refs/heads/master. | remote: - "
            "Changes must be made through a pull request. #?[warning]injected | To ") in line
    assert "(pre-receive hook declined) | error: failed to push some refs to" in line
    assert "<code>" in r["summary"] and "GH013" in r["summary"]


def test_a_rejected_fast_forward_with_everything_read_says_so(job, repos):
    repos["reject_pushes"]()
    r = job({"STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0"})
    assert r["refresh"].returncode == 0, "no raw git failure ends the run"
    assert r["refuse"].returncode == 1
    assert "pull_request" not in r["outputs"] and "unread" not in r["outputs"]
    [line] = commands(r["refuse"])
    assert "The strategy step read no requirement that forbids this write" in line
    assert ("the target may have moved during the run, the token may lack write access, or the error may be "
            "transient") in line
    assert "app-id" not in line


def test_classic_and_ruleset_requirements_together_are_both_named_as_the_likely_cause(job, repos):
    # #525 re-review, N2: the `both` wording is hedged like the single ones.
    repos["reject_pushes"]()
    r = job({"STUB_RULES": PR_RULE, "STUB_PROT": REVIEWS, "STUB_PROT_EXIT": "0"})
    assert r["outputs"]["pull_request"] == "both" and "unread" not in r["outputs"]
    assert r["master"] == repos["base"]
    assert r["refresh"].returncode == 0 and r["refresh_outputs"]["rejected"] == "fast-forward"
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    assert line.startswith(f"::error::Could not confirm the refresh of 'master' to v1.0.0: the fast-forward push failed. {RERUN}"
                           "The likely cause is the target's `pull_request` ruleset rule together with its classic "
                           "branch protection, which requires pull request reviews (`required_pull_request_reviews`)")
    assert "If the requirements are the cause, add the actor" in line
    assert "relax both requirements" in line
    assert "Part of the target's protection could not be read" not in line
    assert "merge conflict" not in line


def test_a_push_that_lands_and_then_fails_does_not_claim_nothing_was_written(job, repos):
    # #525 re-review, N1: the remote accepted the update, then the connection
    # dropped. The write reports failure though the target moved.
    r = job({"STUB_RULES": PR_RULE,
             "STUB_PUSH_LANDS_THEN_FAIL": "fatal: the remote end hung up unexpectedly"})
    assert len(pushes(r["git"])) == 1
    assert r["master"] == repos["release"], "the push landed"
    assert r["refresh"].returncode == 0 and commands(r["refresh"]) == []
    assert r["refresh_outputs"]["rejected"] == "fast-forward"
    assert "nothing was written" not in r["refresh"].stdout
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    assert "nothing was written" not in line
    assert "a re-run is safe" in line
    assert "fatal: the remote end hung up unexpectedly" in line
    assert "nothing was written" not in r["summary"] and "a re-run is safe" in r["summary"]
    # The re-run the message promises is safe: it finds the target current.
    again = job({"STUB_RULES": PR_RULE})
    assert again["refresh"].returncode == 0 and again["refuse"] is None
    assert len(pushes(again["git"])) == 1, "the re-run writes nothing"
    assert "already points at" in again["refresh"].stdout
    assert again["master"] == repos["release"]


@pytest.mark.parametrize("env, mode, what", [
    # Merge commits permitted: the merge is chosen as today, through /merges.
    ({"STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0", "STUB_MERGE_EXIT": "1",
      # A response line break must not add an output entry.
      "STUB_MERGE_BODY": '{"message":"Changes must be made through a pull request. ##[warning]x"}\nrefused=true'},
     "merge", "the merge"),
    # Linear history, force pushes permitted: the reset is chosen as today.
    ({"STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0"}, "reset", "the reset push"),
])
def test_a_diverged_target_under_a_pull_request_rule_attempts_the_fallback(job, repos, env, mode, what):
    # Criterion 5.
    side = repos["diverge"]()
    repos["reject_pushes"]()
    r = job({"STUB_RULES": PR_RULE, **env})
    assert r["outputs"]["mode"] == mode and r["outputs"]["pull_request"] == "ruleset"
    if mode == "merge":
        assert "gh api repos/owner/repo/merges -f base=master -f head=" + repos["release"] in r["gh"]
        assert pushes(r["git"]) == []
    else:
        [push] = pushes(r["git"])
        assert push == f"git push --force-with-lease=master:{side} origin {repos['release']}:refs/heads/master"
    assert r["master"] == side, "nothing is written"
    assert r["refresh"].returncode == 0 and commands(r["refresh"]) == []
    assert set(r["refresh_outputs"]) == {"rejected", "rejection"} and r["refresh_outputs"]["rejected"] == mode
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    assert line.startswith(f"::error::Could not confirm the refresh of 'master' to v1.0.0: {what} failed. {RERUN}")
    assert "the target's `pull_request` ruleset rule" in line and "bypass list" in line
    assert "#?[warning]" in line
    assert "could not be read" not in line, "both protections were read"


def test_a_diverged_target_under_a_pull_request_rule_with_a_bypass_is_reset(job, repos):
    repos["diverge"]()
    r = job({"STUB_RULES": PR_RULE, "STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0"})
    assert r["outputs"]["mode"] == "reset"
    assert r["refresh"].returncode == 0 and r["refuse"] is None
    assert r["master"] == repos["release"]
    assert "(reset) |" in r["summary"]


def test_a_rejected_create_is_diagnosed(job, repos):
    git(repos["origin"], "update-ref", "-d", "refs/heads/master")
    repos["reject_pushes"]()
    r = job({"STUB_RULES": PR_RULE})
    assert r["refresh"].returncode == 0 and r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    assert f"the push that creates the target failed. {RERUN}" in line
    assert "merge conflict" not in line, "a create push cannot conflict"


# What git printed for the refused push in nolte/claude-goose run 51968675142
# (#671), target branch renamed to master.
WORKFLOWS_REFUSAL = """\
remote: error: GH013: Repository rule violations found for refs/heads/master.
remote: Review all repository rules at https://github.com/nolte/claude-goose/rules?ref=refs%2Fheads%2Fmaster
remote:
remote: - refusing to allow a GitHub App to create or update workflow `.github/workflows/automerge.yml` without \
`workflows` permission
remote:
To https://github.com/nolte/claude-goose
 ! [remote rejected] cb4cf07040e50b4632617c9fd5cc76ee43b38596 -> master (push declined due to repository rule violations)
error: failed to push some refs to 'https://github.com/nolte/claude-goose'"""


def refusal_texts(r) -> tuple[str, str]:
    """The refusal's one error line and its step summary, the summary as rendered text."""
    assert r["refresh"].returncode == 0 and commands(r["refresh"]) == [], "no raw git failure ends the run"
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    return line, html.unescape(r["summary"])


@pytest.mark.parametrize("env, target, what", [
    # The claude-goose case: a readable pull_request ruleset rule.
    ({"STUB_RULES": PR_RULE}, "ancestor", "the fast-forward push"),
    ({"STUB_PROT": REVIEWS, "STUB_PROT_EXIT": "0"}, "ancestor", "the fast-forward push"),
    ({"STUB_RULES": PR_RULE, "STUB_PROT": REVIEWS, "STUB_PROT_EXIT": "0"}, "ancestor", "the fast-forward push"),
    # No requirement read: classic, the rules, both or nothing unread.
    ({}, "ancestor", "the fast-forward push"),
    ({"STUB_BRANCH": '{"protected":false}', "STUB_RULES_EXIT": "1"}, "ancestor", "the fast-forward push"),
    ({"STUB_RULES_EXIT": "1"}, "ancestor", "the fast-forward push"),
    ({"STUB_BRANCH": '{"protected":false}'}, "ancestor", "the fast-forward push"),
    ({"STUB_RULES": PR_RULE}, "missing", "the push that creates the target"),
    ({"STUB_RULES": PR_RULE, "STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0"}, "diverged", "the reset push"),
])
def test_a_refusal_for_the_workflows_permission_names_it_as_the_cause(job, repos, env, target, what):
    # #671: the response states the cause, so it outranks whatever the
    # strategy step read or could not read.
    if target == "missing":
        git(repos["origin"], "update-ref", "-d", "refs/heads/master")
    elif target == "diverged":
        repos["diverge"]()
    r = job({**env, "STUB_PUSH_FAIL": WORKFLOWS_REFUSAL})
    line, summary = refusal_texts(r)
    assert line.startswith(f"::error::Could not confirm the refresh of 'master' to v1.0.0: {what} failed. {RERUN}"
                           "GitHub refused the write because this workflow's token lacks the `workflows` permission")
    assert line.endswith("Response: " + WORKFLOWS_REFUSAL.replace("\n", " | ")), "the response is still quoted"
    for text in (line, summary):
        assert "lacks the `workflows` permission" in text
        assert "`Workflows: Read and write`" in text and "docs/en/portfolio-app/setup.md" in text
        assert "`GITHUB_TOKEN` can never hold this permission" in text
        assert "stop refreshing this branch and point consumers at the release tag" in text
        assert "may not name every obstacle" in text
        for other in ("pull_request", "pull request", "bypass", "likely cause", "could not be read"):
            assert other not in text


@pytest.mark.parametrize("response", [
    # The same refusal without the phrase, and near misses of it.
    "refusing to allow a GitHub App to create or update workflow `.github/workflows/automerge.yml`",
    "without workflows permission",
    "without `contents` permission",
])
def test_a_refusal_without_the_workflows_phrase_keeps_the_pull_request_reason(job, response):
    line, summary = refusal_texts(job({"STUB_RULES": PR_RULE, "STUB_PUSH_FAIL": response}))
    for text in (line, summary):
        assert "The likely cause is the target's `pull_request` ruleset rule" in text
        assert "Part of the target's protection could not be read with this token" in text
        assert "lacks the `workflows` permission" not in text and "Workflows: Read and write" not in text


def test_a_merge_conflict_under_a_pull_request_rule_is_not_blamed_on_the_rule(job, repos):
    # #525 review F1: a merge that fails for its own reason, not the rule.
    side = repos["diverge"]()
    r = job({"STUB_RULES": PR_RULE, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0", "STUB_MERGE_EXIT": "1",
             "STUB_MERGE_BODY": '{"message":"Merge conflict","status":"409"}'})
    assert r["outputs"]["mode"] == "merge" and r["outputs"]["pull_request"] == "ruleset"
    assert r["master"] == side
    assert r["refresh"].returncode == 0 and commands(r["refresh"]) == []
    assert "GitHub rejected" not in r["refresh"].stdout
    assert "The write to 'master' failed. The next step reports why." in r["refresh"].stdout
    [line] = commands(r["refuse"])
    assert line.startswith(f"::error::Could not confirm the refresh of 'master' to v1.0.0: the merge failed. {RERUN}"
                           "The likely cause is the target's `pull_request` ruleset rule")
    assert "GitHub rejected" not in line
    assert "If the requirement is the cause, add the actor" in line
    assert ("Otherwise see the response: a merge conflict, a moved target or a transient error needs a re-run or "
            "a manual fix.") in line
    assert line.endswith('Response: {"message":"Merge conflict","status":"409"}')


@pytest.mark.parametrize("env, what, says", [
    # Network failure: the push never reaches GitHub.
    ({"STUB_PUSH_FAIL": "fatal: unable to access 'https://github.com/owner/repo/': Could not resolve host: "
                        "github.com"},
     "the fast-forward push", "Could not resolve host: github.com"),
    # git's own lease refusal: another writer moved the target.
    ({"STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0", "STUB_MOVE_BEFORE_PUSH": "base", "DIVERGE": "1"},
     "the reset push", "(stale info)"),
])
def test_a_push_that_fails_for_another_reason_is_not_reported_as_rejected(job, repos, env, what, says):
    # #525 review F2: not every failed push is GitHub's rejection under the rule.
    env = dict(env)
    if env.pop("DIVERGE", None):
        repos["diverge"]()
    if env.get("STUB_MOVE_BEFORE_PUSH") == "base":
        env["STUB_MOVE_BEFORE_PUSH"] = repos["base"]
    r = job({"STUB_RULES": PR_RULE, **env})
    assert r["outputs"]["pull_request"] == "ruleset"
    assert len(pushes(r["git"])) == 1
    assert r["refresh"].returncode == 0 and commands(r["refresh"]) == []
    assert "GitHub rejected" not in r["refresh"].stdout
    [line] = commands(r["refuse"])
    assert line.startswith(f"::error::Could not confirm the refresh of 'master' to v1.0.0: {what} failed. {RERUN}"
                           "The likely cause is the target's `pull_request` ruleset rule")
    assert "GitHub rejected" not in line
    assert ("Otherwise see the response: a moved target or a transient error needs a re-run or a manual "
            "fix.") in line
    assert "merge conflict" not in line, "a push cannot conflict"
    assert says in line


def test_the_quoted_response_is_capped_and_stays_one_masked_line(job, repos):
    # #525 review F8: 400 lines of 12 characters joined with ' | ' run far
    # past the cap; what is kept is 2000 characters on one masked line.
    repos["diverge"]()
    r = job({"STUB_RULES": PR_RULE, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0", "STUB_MERGE_EXIT": "1",
             "STUB_MERGE_BODY": "\n".join(["##[warning]z"] * 400)})
    rejection = r["refresh_outputs"]["rejection"]
    assert len(rejection) == 2000
    assert rejection.startswith("#?[warning]z | #?[warning]z | ")
    assert "##[" not in rejection and "\n" not in rejection and "\r" not in rejection
    assert commands(r["refresh"]) == []
    [line] = commands(r["refuse"])
    assert line.endswith("Response: " + rejection)


@pytest.mark.parametrize("rejected, heading, opening", [
    # Nothing was written: the target is known not to be refreshed.
    (False, "### Presentation branch NOT refreshed", "Cannot refresh "),
    # A write reported failure but may have landed (#534): not confirmed.
    (True, "### Presentation branch refresh not confirmed", "Could not confirm the refresh of "),
])
def test_the_error_line_and_the_summary_open_alike(job, repos, rejected, heading, opening):
    if rejected:
        repos["reject_pushes"]()
        r = job({"STUB_RULES": PR_RULE})
        assert r["refresh_outputs"]["rejected"] == "fast-forward"
    else:
        repos["diverge"]()
        r = job({"STUB_RULES": '[{"type":"required_linear_history"}]'})
        assert r["refresh_outputs"] == {"refused": "true"}
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    summary = r["summary"].splitlines()
    assert summary[0] == heading and summary[1] == ""
    sentence = summary[2]
    assert line.startswith(f"::error::{opening}'master' to v1.0.0: ")
    assert sentence.startswith(f"{opening}<code>master</code> to <code>v1&#46;0&#46;0</code>: ")
    # Both open with the same words before the quoted target.
    assert line.removeprefix("::error::").split("'", 1)[0] == sentence.split("<code>", 1)[0] == opening


# --- a target that already contains the release (#525, G3) -------------------


@pytest.mark.parametrize("mode, env", [
    ("merge", {"STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0"}),
    ("reset", {"STUB_PROT": LINEAR_FORCE, "STUB_PROT_EXIT": "0"}),
    ("refuse", {"STUB_PROT": LINEAR_NO_FORCE, "STUB_PROT_EXIT": "0"}),
])
def test_a_target_that_contains_the_release_is_not_moved(job, repos, mode, env):
    # Criterion 6: an older tag re-run must not rewind the target, nor merge.
    later = repos["ahead"]()
    r = job(env)
    assert r["outputs"]["mode"] == mode
    assert r["refresh"].returncode == 0, r["refresh"].stdout + r["refresh"].stderr
    assert r["refuse"] is None
    assert pushes(r["git"]) == [] and "/merges" not in r["gh"]
    assert r["master"] == later
    assert (f"Target branch 'master' at {later} already contains {repos['release']}; it is not moved."
            in r["refresh"].stdout.splitlines())
    assert "### Presentation branch left unchanged" in r["summary"]
    assert "| Strategy | <code>none</code> (already contains the release) |" in r["summary"]


# --- the rules read is paginated (#525, G2) ----------------------------------


# "join": gh's own form, every page in one array. "concat": the pages one
# after another, tolerated.
@pytest.mark.parametrize("paginate", ["join", "concat"])
def test_rules_on_a_second_page_are_seen(job, repos, paginate):
    # Criterion 7: classic unreadable; without page 2 the merge would be tried.
    repos["diverge"]()
    r = job({"STUB_RULES": '[{"type":"deletion"}]', "STUB_RULES_PAGE2": '[{"type":"required_linear_history"}]',
             "STUB_PAGINATE": paginate})
    assert r["outputs"]["mode"] == "refuse" and r["outputs"]["cause"] == "unreadable"
    assert "--paginate" in r["gh"]
    assert "  ruleset rules: deletion,required_linear_history" in r["strategy"].stdout.splitlines()
    assert "/merges" not in r["gh"]


@pytest.mark.parametrize("paginate", ["join", "concat"])
def test_a_pull_request_rule_on_a_second_page_is_seen(run, paginate):  # noqa: F811
    proc, out, _ = run(WORKFLOW, STRATEGY, {
        "TARGET": "master", "NOT_FOUND": NOT_FOUND, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0",
        "STUB_RULES": "[]", "STUB_RULES_PAGE2": "\n" + PR_RULE, "STUB_PAGINATE": paginate},
        stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stderr
    assert outputs(out)["pull_request"] == "ruleset"


@pytest.mark.parametrize("page2", [NOT_FOUND, "not json", '"x"'])
def test_a_second_page_that_is_not_an_array_makes_the_rules_unreadable(run, page2):  # noqa: F811
    # Only the tolerated concatenated form can carry a page like this; gh
    # itself fails the call instead.
    proc, out, _ = run(WORKFLOW, STRATEGY, {
        "TARGET": "master", "NOT_FOUND": NOT_FOUND, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0",
        "STUB_RULES": "[]", "STUB_RULES_PAGE2": page2, "STUB_PAGINATE": "concat"}, stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stderr
    o = outputs(out)
    assert o["mode"] == "refuse" and o["cause"] == "rules_unreadable"
    assert o["unread"] == "rules"


def test_a_rules_read_that_prints_nothing_counts_as_unreadable(run):  # noqa: F811
    # #525 review F4: no page at all is no read, though gh exited 0.
    proc, out, _ = run(WORKFLOW, STRATEGY, {
        "TARGET": "master", "NOT_FOUND": NOT_FOUND, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0",
        "STUB_RULES_SILENT": "1"}, stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stderr
    o = outputs(out)
    assert o["mode"] == "refuse" and o["cause"] == "rules_unreadable"
    assert o["unread"] == "rules"


def test_rule_types_are_masked_in_the_strategy_log(run):  # noqa: F811
    # #525 review F7: `.type` is API text and reaches the log.
    proc, out, _ = run(WORKFLOW, STRATEGY, {
        "TARGET": "master", "NOT_FOUND": NOT_FOUND, "STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0",
        "STUB_RULES": '[{"type":"deletion\\n::error::pwn ##[warning]x"}]'}, stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stderr
    assert commands(proc) == []
    assert "  ruleset rules: deletion?::error::pwn #?[warning]x" in proc.stdout.splitlines()
    assert outputs(out)["mode"] == "merge"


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


# --- unreadable classic protection: no token here can read it (#535) --------


def test_a_rejected_fast_forward_with_nothing_read_names_no_token_that_could_read_it(job, repos):
    repos["reject_pushes"]()
    r = job({"STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["outputs"]["unread"] == "both" and "pull_request" not in r["outputs"]
    assert r["refresh_outputs"]["rejected"] == "fast-forward"
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    assert NEITHER in line and "app-id" not in line
    assert RULESETS + " Then check the target's branch protection against this token's actor in the repository " \
        "settings (issue #525)." in line
    assert "`contents: read`" not in line


def test_a_rejected_fast_forward_with_unreadable_rules_names_the_metadata_read(job, repos):
    # #541: the rulesets endpoint needs metadata read, not contents read.
    repos["reject_pushes"]()
    r = job({"STUB_PROT": MERGE_OK, "STUB_PROT_EXIT": "0", "STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["outputs"]["unread"] == "rules" and "pull_request" not in r["outputs"]
    assert r["refuse"].returncode == 1
    [line] = commands(r["refuse"])
    assert ("The strategy step read no pull-request requirement, but the target's ruleset rules could not be "
            "read, so a rule may be the cause. " + RULESETS + " Then check the target's rulesets against this "
            "token's actor (issue #525).") in line
    assert "`contents: read`" not in line and NEITHER not in line


# --- a ruleset-only target has no classic protection (#540) -----------------
# GitHub's branch response for a branch protected by a ruleset alone, measured
# on 2026-12-11 (nolte/vale-style `develop`): `protected` is true, because a
# ruleset applies, and `protection.enabled` is false, because no classic
# protection exists. Its `/protection` endpoint answers 404 "Branch not
# protected" even to an admin.
RULESET_ONLY = '{"protected":true,"protection":{"enabled":false}}'
ABSENT_BY_ENABLED = "  classic protection readable: yes (none: the branch reports protection.enabled=false)"
# The rules that branch carries.
VALE_STYLE_RULES = '[{"type":"deletion"},{"type":"non_fast_forward"}]'


def strategy_only(run, env: dict[str, str]):  # noqa: F811
    proc, out, _ = run(WORKFLOW, STRATEGY, {"TARGET": "master", "NOT_FOUND": NOT_FOUND, **env},
                       stubs_extra={"gh": GH_STUB})
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return proc, outputs(out)


def gh_calls(tmp_path) -> list[str]:
    log = tmp_path / "gh.log"
    return log.read_text(encoding="utf-8").splitlines() if log.exists() else []


def test_a_ruleset_only_target_is_read_as_having_no_classic_protection(run, tmp_path):  # noqa: F811
    proc, o = strategy_only(run, {"STUB_BRANCH": RULESET_ONLY, "STUB_RULES": VALE_STYLE_RULES})
    assert not any(call.endswith("/protection") for call in gh_calls(tmp_path)), "no /protection read"
    # On develop: classic unknown, so a merge attempted unverified with
    # `unread=classic`. Now: classic absent, rules readable without a
    # linear-history rule, so merge commits are known permitted.
    assert o == {"mode": "merge", "cause": "", "reason": "merge commits are permitted"}
    assert ABSENT_BY_ENABLED in proc.stdout.splitlines()
    assert "  ruleset rules: deletion,non_fast_forward" in proc.stdout.splitlines()


@pytest.mark.parametrize("branch", [
    '{"protected":true,"protection":{"enabled":true}}',      # classic protection present
    '{"protected":true}',                                     # field missing
    '{"protected":true,"protection":{}}',                     # field missing in the object
    '{"protected":true,"protection":{"enabled":null}}',       # null is not false
    '{"protected":true,"protection":{"enabled":"false"}}',    # a string is not the boolean
    '{"protected":true,"protection":"false"}',                # not an object
    '{"protection":{"enabled":false}}',                       # `protected` missing: not the measured shape
    # Two documents (review N1): only a response of exactly one counts, so a
    # second document cannot override the first.
    '{"protected":true,"protection":{"enabled":true}}\n{"protected":true,"protection":{"enabled":false}}',
    '{"protected":true,"protection":{"enabled":false}}\n{"protected":true,"protection":{"enabled":false}}',
])
def test_a_branch_response_without_the_boolean_false_reads_the_protection_as_today(run, tmp_path, branch):  # noqa: F811
    _, today = strategy_only(run, {})
    (tmp_path / "gh.log").unlink()
    proc, o = strategy_only(run, {"STUB_BRANCH": branch})
    assert any(call.endswith("/protection") for call in gh_calls(tmp_path)), "the /protection read is made"
    assert o == today == {"mode": "merge", "cause": "unverified", "reason": today["reason"], "unread": "classic"}
    assert "  classic protection readable: no (absent or unreadable)" in proc.stdout.splitlines()


def test_protected_false_still_reads_as_absent_without_the_protection_read(run, tmp_path):  # noqa: F811
    proc, o = strategy_only(run, {"STUB_BRANCH": '{"protected":false}'})
    assert not any(call.endswith("/protection") for call in gh_calls(tmp_path))
    assert o == {"mode": "merge", "cause": "", "reason": "merge commits are permitted"}
    assert "  classic protection readable: yes (none: the branch reports protected=false)" in proc.stdout.splitlines()


def test_a_diverged_ruleset_only_target_without_a_linear_rule_is_merged_as_permitted(job, repos):
    # The vale-style shape. On develop the merge was attempted as unverified;
    # a rejection then blamed classic protection the branch does not have.
    side = repos["diverge"]()
    r = job({"STUB_BRANCH": RULESET_ONLY, "STUB_RULES": VALE_STYLE_RULES})
    assert r["outputs"] == {"mode": "merge", "cause": "", "reason": "merge commits are permitted"}
    assert "gh api repos/owner/repo/merges -f base=master -f head=" + repos["release"] in r["gh"]
    assert pushes(r["git"]) == [] and r["refuse"] is None
    assert r["master"] == side, "the stub merges nothing"
    assert "(merged) |" in r["summary"]


def test_a_diverged_ruleset_only_target_requiring_linear_history_is_reset(job, repos):
    # On develop: refused, `cause=unreadable`, because the classic force-push
    # setting of a branch without classic protection counted as unknown.
    # Now both mechanisms are known: the rules allow force pushes, and there
    # is no classic protection, so the reset runs with a lease.
    side = repos["diverge"]()
    r = job({"STUB_BRANCH": RULESET_ONLY, "STUB_RULES": '[{"type":"required_linear_history"}]'})
    assert r["outputs"] == {"mode": "reset", "cause": "",
                            "reason": "merge commits are forbidden, force pushes are permitted"}
    assert ABSENT_BY_ENABLED in r["strategy"].stdout.splitlines()
    assert "/merges" not in r["gh"] and r["refuse"] is None
    [push] = pushes(r["git"])
    assert push == f"git push --force-with-lease=master:{side} origin {repos['release']}:refs/heads/master"
    assert r["master"] == repos["release"]
    assert "(reset) |" in r["summary"]


def test_a_diverged_ruleset_only_target_forbidding_both_is_refused_without_an_unread_part(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_BRANCH": RULESET_ONLY,
             "STUB_RULES": '[{"type":"required_linear_history"},{"type":"non_fast_forward"}]'})
    assert r["outputs"] == {"mode": "refuse", "cause": "forbidden",
                            "reason": "the target forbids merge commits and force pushes alike"}
    assert r["refuse"].returncode == 1
    assert r["master"] == side and pushes(r["git"]) == [] and "/merges" not in r["gh"]


def test_a_ruleset_only_target_with_unreadable_rules_names_only_the_rules(job, repos):
    side = repos["diverge"]()
    r = job({"STUB_BRANCH": RULESET_ONLY, "STUB_RULES": NOT_FOUND, "STUB_RULES_EXIT": "1"})
    assert r["outputs"]["mode"] == "refuse" and r["outputs"]["cause"] == "rules_unreadable"
    assert r["outputs"]["unread"] == "rules"
    assert r["master"] == side and pushes(r["git"]) == [] and "/merges" not in r["gh"]


REPO = pathlib.Path(__file__).resolve().parents[2]
ADR_001 = ("docs/en/decisions/adr-001-presentation-branch-reset.md",
           "docs/de/decisions/adr-001-presentation-branch-reset.md")
RELEASE_DOCS = ("docs/en/workflows/release.md", "docs/de/workflows/release.md")
# The claims #535 removed: that the portfolio App token reads classic branch
# protection, or lets the refresh pick from the full protection. It holds no
# `administration` permission (docs/*/portfolio-app/setup.md). A wording
# guard, not a topic ban: passing `app-id` and `app-private-key` for another
# reason, and the correct statements that GITHUB_TOKEN lacks
# `administration: read`, do not match. Matched across line wraps and the
# workflow's escaped backticks, within one sentence ([^.]).
OLD_CLAIMS = (
    re.compile(r"app token[^.]{0,80}?(?:can read the branch protection|reads the protection)", re.IGNORECASE),
    re.compile(r"\\?`app-id\\?` and \\?`app-private-key\\?` so\b[^.]{0,80}?\b(?:reads?|can read)\b[^.]{0,30}?"
               r"\bprotection", re.IGNORECASE),
    re.compile(r"\\?`app-id\\?` und \\?`app-private-key\\?` übergeben, (?:damit|sodass)\b[^.]{0,80}?"
               r"\bprotection (?:liest|lesen)", re.IGNORECASE),
    re.compile(r"pick from the full protection", re.IGNORECASE),
    re.compile(r"aus der vollständigen protection wählen", re.IGNORECASE),
    re.compile(r"token der portfolio-app[^.]{0,40}?protection liest", re.IGNORECASE),
    # #541: the rulesets endpoint needs the "Metadata" repository permission
    # (read) per GitHub's REST docs "Get rules for a branch", not
    # `contents: read`. Only the quoted permission in one sentence with the
    # endpoint matches: a caller's `permissions:` block and a sentence about
    # contents access for the write or the branch read do not.
    re.compile(r"rulesets endpoint[^.]{0,80}?\\?`contents: read\\?`", re.IGNORECASE),
    re.compile(r"\\?`contents: read\\?`[^.]{0,20}?\bfor the rulesets endpoint", re.IGNORECASE),
)

# The false sentences as they stood on develop before #535, whitespace
# joined as the guard reads them, and legitimate sentences on the same topic.
FALSE_CLAIMS = (
    r"Pass \`app-id\` and \`app-private-key\` so the portfolio App token, which can read the branch protection "
    r"(administration: read), is used, or bring the target back onto the release history so it can be "
    r"fast-forwarded (issue #524).",
    r"Pass \`app-id\` and \`app-private-key\` so the portfolio App token, which can read the branch protection "
    r"(administration: read), is used, check that the token has \`contents: read\` for the rulesets endpoint and "
    r"re-run, or bring the target back onto the release history so it can be fast-forwarded (issue #524).",
    r"Pass \`app-id\` and \`app-private-key\` so the portfolio App token, which can read the branch protection "
    r"(administration: read), is used and the next run names the requirement, or check the target's branch "
    r"protection against this token's actor (issue #525).",
    r"Pass \`app-id\` and \`app-private-key\` so the portfolio App token, which can read the branch protection "
    r"(administration: read), is used, check that the token has \`contents: read\` for the rulesets endpoint, and "
    r"re-run the job (issue #525).",
    "When GitHub rejects that merge, or a ruleset requires linear history, the run fails and points at two fixes: "
    "pass `app-id` and `app-private-key` so the portfolio App token reads the protection, or bring the target back "
    "onto the release history so it can fast-forward again.",
    "Lehnt GitHub diesen Merge ab oder verlangt ein Ruleset Linear History, scheitert der Lauf und nennt zwei "
    "Abhilfen: `app-id` und `app-private-key` übergeben, damit das Token der Portfolio-App die Protection liest, "
    "oder das Ziel zurück auf die Release-History bringen, damit es wieder per Fast-Forward vorankommt.",
    "To let the workflow pick from the full protection, pass `app-id` and `app-private-key` so it uses the "
    "portfolio App token, or bring the target back onto the release history so it can fast-forward again.",
    "Damit der Workflow aus der vollständigen Protection wählen kann, `app-id` und `app-private-key` übergeben, "
    "sodass er das Token der Portfolio-App nutzt, oder das Ziel zurück auf die Release-History bringen, damit es "
    "wieder per Fast-Forward vorankommt.",
    # The four rulesets remedies #541 replaced, as the workflow carried them.
    r"The rulesets endpoint needs only read access, not the App: check that the token has \`contents: read\` and "
    r"re-run the job, since a transient API error clears on a re-run. Until the rules are readable the run only "
    r"fast-forwards (issue #524).",
    r"Neither \`GITHUB_TOKEN\` nor the portfolio App token can read classic branch protection (the App holds no "
    r"\`administration\` permission on purpose). Check that the token has \`contents: read\` for the rulesets "
    r"endpoint and re-run, or bring the target back onto the release history so it can be fast-forwarded "
    r"(issue #524).",
    r"The rulesets endpoint needs only read access: check that the token has \`contents: read\` and re-run the job, "
    r"then check the target's rulesets against this token's actor (issue #525).",
    r"Neither \`GITHUB_TOKEN\` nor the portfolio App token can read classic branch protection (the App holds no "
    r"\`administration\` permission on purpose). Check that the token has \`contents: read\` for the rulesets "
    r"endpoint and re-run the job, then check the target's branch protection against this token's actor in the "
    r"repository settings (issue #525).",
)
LEGITIMATE = (
    "Pass `app-id` and `app-private-key` so the write uses the App token.",
    "`app-id` und `app-private-key` übergeben, damit der Push als App erfolgt.",
    "We decided against moving the protection into a ruleset (#540).",
    # A caller's permissions block, as release.md shows it, whitespace joined.
    "permissions: contents: read jobs: refresh_presentation_branch: permissions: contents: read",
    # True sentences about contents access for the write and the branch read.
    "A token that holds only `contents: read` can't push to the target; the write needs `contents: write`.",
    "The branch response needs `contents: read`; the rulesets endpoint needs only metadata read access.",
    # The #541 wording itself.
    "The rulesets endpoint needs only metadata read access, which every token valid for this repository has, so "
    "an unreadable answer is a failed request: re-run the job, and if it repeats, check that the token is valid "
    "for this repository.",
)


@pytest.mark.parametrize("sentence", FALSE_CLAIMS)
def test_the_wording_guard_catches_each_removed_claim(sentence):
    assert any(claim.search(sentence) for claim in OLD_CLAIMS)


@pytest.mark.parametrize("sentence", LEGITIMATE)
def test_the_wording_guard_lets_legitimate_text_pass(sentence):
    assert not any(claim.search(sentence) for claim in OLD_CLAIMS)


@pytest.mark.parametrize("relpath", [f".github/workflows/{WORKFLOW}", *ADR_001, *RELEASE_DOCS])
def test_no_text_claims_the_app_token_reads_classic_protection(relpath):
    text = " ".join((REPO / relpath).read_text(encoding="utf-8").split())
    found = [m.group(0) for claim in OLD_CLAIMS for m in claim.finditer(text)]
    assert found == []
