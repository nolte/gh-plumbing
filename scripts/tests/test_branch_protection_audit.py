"""Tests for scripts/branch_protection_audit.py.

The load-bearing cases are the ones where the two enforcement mechanisms
disagree about how much is known. Enforcement comes from classic branch
protection AND rulesets, and either read can fail on its own -- so "enforced
nothing" and "could not be read" are different answers, and the audit is only
useful if it never returns one when it means the other (#421).

Every test drives `audit_repo` with both API calls stubbed, so no test touches
the network or needs a token.
"""

from __future__ import annotations

import base64
import email.message
import importlib.util
import io
import json
import pathlib
import re

import pytest

MODULE_PATH = pathlib.Path(__file__).resolve().parents[1] / "branch_protection_audit.py"
_spec = importlib.util.spec_from_file_location("branch_protection_audit", MODULE_PATH)
audit = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
_spec.loader.exec_module(audit)

REPO = "nolte/example"
BRANCH = "develop"

DECLARES_THREE = {
    "_extends": "gh-plumbing:.github/commons-settings.yml",
    "branches": [
        {
            "name": BRANCH,
            "protection": {
                "required_status_checks": {
                    "contexts": ["static / Static CI Tests", "docs / MkDocs Build", "actionlint / Workflow Lint"]
                }
            },
        }
    ],
}


def ruleset_payload(*contexts):
    """A /rules/branches response enforcing `contexts`."""
    return [
        {
            "type": "required_status_checks",
            "parameters": {"required_status_checks": [{"context": c} for c in contexts]},
        }
    ]


def classic_payload(*contexts):
    """A /branches/{branch}/protection response enforcing `contexts`."""
    return {
        "required_status_checks": {"contexts": list(contexts), "strict": True},
        "enforce_admins": {"enabled": True},
        "restrictions": None,
    }


@pytest.fixture
def stub(monkeypatch):
    """Stub both endpoints. `rules` and `protection` may be a value or Forbidden."""

    def configure(rules, protection, settings=DECLARES_THREE):
        def fake_api(path, token):
            payload = rules if "/rules/branches/" in path else protection
            if payload is audit.Forbidden:
                raise audit.Forbidden(path)
            return payload

        monkeypatch.setattr(audit, "api", fake_api)
        monkeypatch.setattr(audit, "read_yaml_file", lambda *a, **k: settings)

    return configure


def test_ruleset_contexts_survive_an_unreadable_classic_read(stub):
    """The regression #421 reports: two contexts read, `Enforced 0` printed.

    The ruleset read succeeds and returns two contexts; the classic read is
    refused. The contexts that were read must still be counted.
    """
    stub(ruleset_payload("docs / MkDocs Build", "static / Static CI Tests"), audit.Forbidden)

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["live"] == ["docs / MkDocs Build", "static / Static CI Tests"]
    assert result["ruleset"] == ["docs / MkDocs Build", "static / Static CI Tests"]
    # None, not []: nothing is known about classic protection here.
    assert result["classic"] is None


def test_gap_with_unreadable_classic_is_unknown_not_drift(stub):
    """A context no ruleset enforces may still be enforced by the unreadable half.

    `drift` asserts the context is absent. The evidence does not support that,
    so the verdict stays `unreadable` -- but the count must be honest.
    """
    stub(ruleset_payload("docs / MkDocs Build", "static / Static CI Tests"), audit.Forbidden)

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "unreadable"
    assert result["missing"] == ["actionlint / Workflow Lint"]
    assert len(result["live"]) == 2, "the two contexts that were read must be counted"


def test_ruleset_covering_everything_is_ok_even_when_classic_is_unreadable(stub):
    """#421's third acceptance criterion: such a repository must not fail the job.

    Classic protection can only add to a complete ruleset, so the answer is
    complete even though half of it could not be read.
    """
    stub(
        ruleset_payload(
            "static / Static CI Tests", "docs / MkDocs Build", "actionlint / Workflow Lint"
        ),
        audit.Forbidden,
    )

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "ok"
    assert result["missing"] == []


def test_both_reads_refused_is_unreadable_with_nothing_enforced(stub):
    """`unreadable` keeps its original meaning when genuinely nothing was read."""
    stub(audit.Forbidden, audit.Forbidden)

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "unreadable"
    assert result["live"] == []


def test_classic_and_ruleset_union_still_gates(stub):
    """Regression guard: the readable path must keep merging both mechanisms."""
    stub(
        ruleset_payload("docs / MkDocs Build"),
        classic_payload("static / Static CI Tests", "actionlint / Workflow Lint"),
    )

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "ok"
    assert result["live"] == [
        "actionlint / Workflow Lint",
        "docs / MkDocs Build",
        "static / Static CI Tests",
    ]


def test_read_and_empty_is_unprotected_not_unreadable(stub):
    """The distinction #421 asks for: read successfully and enforcing nothing."""
    stub([], None)

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "unprotected"
    assert result["live"] == []


def test_genuine_drift_is_still_reported(stub):
    """The finding the audit exists for must survive the fix."""
    stub([], classic_payload("static / Static CI Tests", "docs / MkDocs Build"))

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "drift"
    assert result["missing"] == ["actionlint / Workflow Lint"]


def test_render_distinguishes_unreadable_classic_from_absent(stub):
    """`(none)` claims a fact; an unreadable endpoint supports no such claim."""
    stub(ruleset_payload("docs / MkDocs Build"), audit.Forbidden)
    unreadable = audit.audit_repo(REPO, BRANCH, {}, "t")

    stub([], classic_payload("static / Static CI Tests"), settings={"branches": []})
    absent = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert "(not readable with this token)" in audit.render([unreadable])
    assert "(none)" in audit.render([absent])


def test_render_counts_enforced_from_live(stub):
    """The summary table is what a reader sees first; it must match the detail."""
    stub(ruleset_payload("docs / MkDocs Build", "static / Static CI Tests"), audit.Forbidden)

    report = audit.render([audit.audit_repo(REPO, BRANCH, {}, "t")])

    assert "| 3 | 2 |" in report, "declared 3, enforced 2 -- never `| 3 | 0 |` (#421)"


# --- #442: entries that apply nothing, or race the commons -------------------

COMPLETE = {
    "required_pull_request_reviews": None,
    "required_status_checks": {"strict": True, "contexts": ["static / Static CI Tests"]},
    "enforce_admins": True,
    "restrictions": None,
}


def settings_with(protection, extends=True):
    doc = {"branches": [{"name": BRANCH, "protection": protection}]}
    if extends:
        doc["_extends"] = "gh-plumbing:.github/commons-settings.yml"
    return doc


def test_complete_entry_has_no_findings():
    assert audit.entry_findings(settings_with(dict(COMPLETE)), {"branches": []}, BRANCH) == []


@pytest.mark.parametrize("field", audit.REQUIRED_PROTECTION_FIELDS)
def test_each_absent_required_field_is_named(field):
    protection = {k: v for k, v in COMPLETE.items() if k != field}
    findings = audit.entry_findings(settings_with(protection), {"branches": []}, BRANCH)
    assert len(findings) == 1
    assert f"`{field}`" in findings[0]


def test_null_counts_as_present():
    protection = dict(COMPLETE, required_status_checks=None)
    assert audit.entry_findings(settings_with(protection), {"branches": []}, BRANCH) == []


def test_same_branch_in_commons_and_repository_is_a_race():
    commons = {"branches": [{"name": BRANCH, "protection": dict(COMPLETE)}]}
    findings = audit.entry_findings(settings_with(dict(COMPLETE)), commons, BRANCH)
    assert len(findings) == 1
    assert "concatenates" in findings[0]


def test_commons_entry_alone_is_no_race():
    commons = {"branches": [{"name": BRANCH, "protection": dict(COMPLETE)}]}
    assert audit.entry_findings({"_extends": "x"}, commons, BRANCH) == []


def test_commons_are_ignored_without_extends():
    commons = {"branches": [{"name": BRANCH, "protection": dict(COMPLETE)}]}
    assert audit.entry_findings(settings_with(dict(COMPLETE), extends=False), commons, BRANCH) == []


def test_incomplete_entry_is_reported_by_the_audit(stub):
    stub(ruleset_payload(), classic_payload("static / Static CI Tests"),
         settings=settings_with({"required_status_checks": {"contexts": ["static / Static CI Tests"]}}))
    result = audit.audit_repo(REPO, BRANCH, {"branches": []}, "token")
    assert result["status"] == "ok"
    assert any("omits" in n for n in result["notes"])


def test_enforce_admins_note_reads_the_repository_entry(stub):
    unapplied = dict(classic_payload("static / Static CI Tests"), enforce_admins={"enabled": False})
    stub(ruleset_payload(), unapplied, settings=settings_with(dict(COMPLETE)))
    result = audit.audit_repo(REPO, BRANCH, {"branches": []}, "token")
    assert any("looks unapplied" in n for n in result["notes"])


# --- the step summary (#506) ----------------------------------------------------

HOSTILE = "[x](u) @user #1 <img src=x> |b| `c`"


def test_the_summary_encodes_settings_and_api_text(stub):
    """Context names, the branch and `_extends` come from settings.yml or the API.

    The summary is Markdown: each such value is entity-encoded inside <code>,
    so none adds a link, an image, a mention or a table cell. The plain report
    for the log is the one it always was.
    """
    settings = {
        "_extends": HOSTILE,
        "branches": [{"name": BRANCH, "protection": {"required_status_checks": {"contexts": [HOSTILE, "ok"]}}}],
    }
    stub(ruleset_payload("ok"), classic_payload(HOSTILE + " live"), settings=settings)
    result = audit.audit_repo(REPO + HOSTILE, BRANCH, {}, "t")
    assert any(HOSTILE in n for n in result["notes"]), "a note quotes a context"

    markdown = audit.render([result]).replace("&#64;<!-- -->", "&#64;")
    rest = re.sub(r"<code>[^<]*</code>", "", markdown)
    for fragment in ("[x](", "<img", "@user", "#1", "|b|", "`c`"):
        assert fragment not in rest, fragment
    for element in re.findall(r"<code>([^<]*)</code>", markdown):
        assert not re.search(r"[\x21-\x2f\x3a-\x40\x5b-\x60\x7b-\x7e]", re.sub(r"&#[0-9]+;", "", element))
    table = [line for line in markdown.splitlines() if line.startswith("| <code>")]
    assert len(table) == 1 and table[0].count("|") == 6, "one row, five cells"

    plain = audit.render([result], markdown=False)
    assert f"`{REPO + HOSTILE}`" in plain and f"declared but not enforced: {HOSTILE}" in plain


def test_a_note_without_a_markdown_form_is_encoded_whole():
    result = {"repo": REPO, "branch": BRANCH, "status": "drift", "notes": [f"raw {HOSTILE}"]}
    assert f"- {audit.md_code('raw ' + HOSTILE)}" in audit.render([result])


# --- #490: `unreadable` is reported, not failed -------------------------------

READ_ALL = ("static / Static CI Tests", "docs / MkDocs Build", "actionlint / Workflow Lint")

# Per-repository answers: (settings, rules, protection). Forbidden in any slot
# is a refused read; None for protection is "no classic protection";
# Unparsable for settings is a file that doesn't parse.
OK = (DECLARES_THREE, [], classic_payload(*READ_ALL))
DRIFT = (DECLARES_THREE, [], classic_payload("static / Static CI Tests"))
UNPROTECTED = (DECLARES_THREE, [], None)
CLASSIC_REFUSED = (DECLARES_THREE, ruleset_payload("docs / MkDocs Build"), audit.Forbidden)
NOTHING_READ = (audit.Forbidden, audit.Forbidden, audit.Forbidden)


@pytest.fixture
def portfolio(monkeypatch, capsys, tmp_path):
    """Run main() over `repos`, a {name: answers} map; return (exit, stdout, stderr, summary)."""

    def run(repos, *args):
        def answers(path):
            name = "/".join(path.split("/")[1:3])
            return repos[name]

        def fake_yaml(repo, path, token):
            if repo == audit.COMMONS_REPO:
                return {}
            settings = repos[repo][0]
            if settings is audit.Forbidden:
                raise audit.Forbidden(path)
            if settings is audit.Unparsable:
                raise audit.Unparsable()
            return settings

        def fake_api(path, token):
            if path.startswith("users/"):
                return []
            if re.fullmatch(r"repos/[^/]+/[^/]+", path):
                # The repository itself (#549): it exists for the token.
                return {"full_name": path[len("repos/"):]}
            payload = answers(path)[1 if "/rules/branches/" in path else 2]
            if payload is audit.Forbidden:
                raise audit.Forbidden(path)
            return payload

        summary = tmp_path / "summary.md"
        monkeypatch.setattr(audit, "api", fake_api)
        monkeypatch.setattr(audit, "read_yaml_file", fake_yaml)
        monkeypatch.setenv("GH_TOKEN", "t")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        monkeypatch.setattr("sys.argv", ["audit", *args, *repos])
        status = audit.main()
        out, err = capsys.readouterr()
        return status, out, err, summary.read_text(encoding="utf-8")

    return run


def commands(stream, kind):
    return [line for line in stream.splitlines() if line.startswith(f"::{kind}::")]


def test_unreadable_alone_passes_with_one_warning(portfolio):
    """Criterion 1: the worst status is `unreadable`, so the run is green."""
    status, out, err, _ = portfolio({"nolte/a": CLASSIC_REFUSED, "nolte/b": OK})

    assert status == 0
    assert commands(err, "error") == []
    warnings = commands(err, "warning")
    assert len(warnings) == 1
    assert "1 of 2 repositories could not be read completely" in warnings[0]


@pytest.mark.parametrize("failing", [DRIFT, UNPROTECTED], ids=["drift", "unprotected"])
def test_drift_and_unprotected_still_fail_beside_unreadable(portfolio, failing):
    """Criterion 1: only `unreadable` stops failing the run."""
    status, _, err, _ = portfolio({"nolte/a": CLASSIC_REFUSED, "nolte/b": failing})

    assert status == 1
    assert commands(err, "error") == [
        "::error::1 repositories do not enforce their declared branch protection"
    ]
    assert len(commands(err, "warning")) == 1


def test_exit_zero_keeps_reporting_drift_without_failing(portfolio):
    """Criterion 4: --exit-zero still means "report drift, don't fail"."""
    status, out, err, _ = portfolio({"nolte/a": DRIFT}, "--exit-zero")

    assert status == 0
    assert commands(err, "error") == []
    assert "| drift |" in out


def test_headline_counts_failing_and_unreadable_apart(portfolio):
    """Criterion 2: a green run with unknowns must not read as "all enforced"."""
    _, out, _, summary = portfolio(
        {"nolte/a": CLASSIC_REFUSED, "nolte/b": DRIFT, "nolte/c": OK, "nolte/d": NOTHING_READ}
    )

    for report in (out, summary):
        assert "**1 of 4** surveyed repositories do not enforce what they declare." in report
        assert "**2 of 4** could not be read completely" in report
        assert "do not enforce what they declare, or could not be read" not in report


def test_nothing_readable_fails_closed(portfolio):
    """Criterion 3: a token that reads no settings.yml has audited nothing."""
    status, _, err, _ = portfolio({"nolte/a": NOTHING_READ, "nolte/b": NOTHING_READ})

    assert status == 1
    errors = commands(err, "error")
    assert len(errors) == 1
    assert errors == [floor(2)]


def test_nothing_readable_fails_even_with_exit_zero(portfolio):
    """Criterion 3: like a 401, a token that reads nothing isn't drift to waive."""
    status, _, err, _ = portfolio({"nolte/a": NOTHING_READ}, "--exit-zero")

    assert status == 1
    assert len(commands(err, "error")) == 1


def test_one_readable_settings_lifts_the_floor(portfolio):
    """Criterion 3 is a floor, not a ratio: one read repository is an audit."""
    status, _, err, _ = portfolio({"nolte/a": NOTHING_READ, "nolte/b": OK})

    assert status == 0
    assert commands(err, "error") == []
    assert len(commands(err, "warning")) == 1


def test_empty_survey_passes_as_before(portfolio):
    """Criterion 3: zero repositories surveyed keeps today's behaviour, exit 0."""
    status, out, err, _ = portfolio({})

    assert status == 0
    assert err == ""
    assert "**0 of 0** surveyed repositories do not enforce what they declare." in out


def test_a_rejected_token_still_fails(monkeypatch):
    """Criterion 3: a 401 keeps ending the run as it did."""
    def reject(req, timeout=None):
        raise audit.urllib.error.HTTPError(req.full_url, 401, "Unauthorized", {}, None)

    monkeypatch.setattr(audit.urllib.request, "urlopen", reject)
    with pytest.raises(SystemExit, match=r"^::error::the token was rejected \(401\)"):
        audit.api("repos/nolte/example/contents/x", "t")


def test_statuses_and_detail_lines_are_unchanged(portfolio):
    """Criterion 4: only the exit status and the headline moved."""
    _, out, _, _ = portfolio({"nolte/a": CLASSIC_REFUSED, "nolte/b": NOTHING_READ})

    assert "| `nolte/a` | `develop` | 3 | 1 | unreadable |" in out
    assert "| `nolte/b` | `develop` | 0 | 0 | unreadable |" in out
    assert "- the token may not read this repository's contents" in out
    assert "classic protection could not be read, so this is unknown rather than proven drift" in out


INJECTED = "x\n::warning::injected\r::error::too\u2028::notice::three"


def test_no_printed_line_can_start_a_workflow_command(portfolio):
    """Criterion 2: settings.yml text reaches the log; it must stay one line.

    A context name with a line break used to print a line of its own, and a
    log line that starts with `::` is a workflow command.
    """
    settings = {
        "_extends": INJECTED,
        "branches": [{"name": BRANCH, "protection": {"required_status_checks": {"contexts": [INJECTED]}}}],
    }
    status, out, err, _ = portfolio({"nolte/a": (settings, [], classic_payload(INJECTED + "!")),
                                     "nolte/b": CLASSIC_REFUSED})

    assert status == 1
    assert [line for line in out.splitlines() if line.startswith("::")] == []
    assert [line.split("::")[1] for line in err.splitlines()] == ["warning", "error"]
    assert "x?::warning::injected?::error::too?::notice::three" in out


def test_log_text_neutralises_the_legacy_command_syntax():
    """The runner also reads `##[command]` anywhere in a line, not only at its start."""
    assert audit.log_text("x ##[error]pwn") == "x #?[error]pwn"
    assert "##[" not in audit.log_text("###[x] #\n#[y] \u2028 \u2029")


def test_repository_and_branch_names_cannot_start_a_legacy_command(portfolio):
    """Repository and branch names in the plain report go through log_text() too."""
    hostile = "nolte/a ##[error]R"
    status, out, _, _ = portfolio({hostile: CLASSIC_REFUSED}, "--branch", "dev\n::error::BR ##[error]B")

    assert status == 0
    assert "##[" not in out
    assert [line for line in out.splitlines() if line.startswith("::")] == []
    assert "`nolte/a #?[error]R`" in out and "`dev?::error::BR #?[error]B`" in out


def test_enforce_admins_and_strict_go_through_log_text():
    """Both are printed as the API returned them; they get no free pass."""
    value = "x\n::error::y ##[error]z"
    result = {"repo": REPO, "branch": BRANCH, "status": "ok", "notes": ["n"],
              "restrictions": "null", "enforce_admins": value, "strict": value}

    plain = audit.render([result], markdown=False)

    assert [line for line in plain.splitlines() if line.startswith("::")] == []
    assert "##[" not in plain
    assert "`enforce_admins`: x?::error::y #?[error]z, `strict`: x?::error::y #?[error]z" in plain


def test_classic_refused_everywhere_is_reported_not_failed(portfolio):
    """The #490 scenario: settings read, classic refused, a gap no ruleset covers.

    That is every repository under the portfolio App. Each is `unreadable`, and
    the run is green with one warning -- the floor only fires when no
    settings.yml was read at all, not when every status is `unreadable`.
    """
    status, out, err, _ = portfolio({"nolte/a": CLASSIC_REFUSED, "nolte/b": CLASSIC_REFUSED})

    assert status == 0
    assert commands(err, "error") == []
    assert commands(err, "warning") == [
        "::warning::2 of 2 repositories could not be read completely; their status "
        "is unreadable, which is unknown rather than proven drift, and doesn't fail the run"
    ]
    rows = [line for line in out.splitlines() if line.startswith("| `nolte/")]
    assert len(rows) == 2 and all(row.endswith("| unreadable |") for row in rows)


SECONDARY_LIMIT = b'{"message":"You have exceeded a secondary rate limit."}'
NOT_ACCESSIBLE = b'{"message":"Resource not accessible by integration"}'


def refuse(code, body=None, **headers):
    """An urlopen that answers every request with `code`, `headers` and `body`."""
    message = email.message.Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value

    def answer(req, timeout=None):
        fp = None if body is None else io.BytesIO(body)
        raise audit.urllib.error.HTTPError(req.full_url, code, "refused", message, fp)

    return answer


@pytest.mark.parametrize("code, body, headers", [
    (403, None, {"x_ratelimit_remaining": "0"}),
    (403, None, {"retry_after": "60"}),
    (429, None, {"retry_after": "60"}),
    (429, None, {"X_RateLimit_Remaining": "0"}),
    (403, SECONDARY_LIMIT, {"x_ratelimit_remaining": "4000"}),
    (429, None, {}),
], ids=[
    "403-remaining-0", "403-retry-after", "429-retry-after", "429-remaining-0",
    "403-secondary-limit-body", "429-bare",
])
def test_a_rate_limit_fails_the_run(monkeypatch, code, body, headers):
    """A rate limit isn't a permission gap; as Forbidden it ended a cut-short run green."""
    monkeypatch.setattr(audit.urllib.request, "urlopen", refuse(code, body, **headers))
    with pytest.raises(SystemExit, match=r"^::error::the API rate limit was hit\. ") as caught:
        audit.api("repos/nolte/example/branches/develop/protection", "t")
    assert "secondary" not in str(caught.value)


@pytest.mark.parametrize("body", [None, NOT_ACCESSIBLE], ids=["no-body", "permission-body"])
def test_a_plain_403_is_still_unreadable(monkeypatch, body):
    """With rate limit left, a 403 is the permission gap it always was."""
    def urlopen(req, timeout=None):
        if "/rules/branches/" in req.full_url:
            return io.BytesIO(json.dumps(ruleset_payload("docs / MkDocs Build")).encode())
        return refuse(403, body, x_ratelimit_remaining="4999")(req)

    monkeypatch.setattr(audit.urllib.request, "urlopen", urlopen)
    monkeypatch.setattr(audit, "read_yaml_file", lambda *a, **k: DECLARES_THREE)

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "unreadable"
    assert result["classic"] is None and result["ruleset"] == ["docs / MkDocs Build"]


# --- the ruleset read follows pagination (#490 P2) ------------------------------

# 100 is the most GitHub returns per page, so the audit asks for it.
FILLER = [{"type": "deletion", "parameters": {}}] * 100


def page_cap():
    return getattr(audit, "MAX_PAGES", 100)


@pytest.fixture
def paged(monkeypatch):
    """Stub the rules endpoint page by page; `pages` maps a page number to its answer."""

    def configure(pages, protection=None, beyond=()):
        """Pages missing from `pages` answer `beyond` -- endless full pages if FILLER."""
        seen = []

        def fake_api(path, token):
            if "/rules/branches/" not in path:
                return protection
            # A read without paging parameters gets what GitHub sends it: page 1.
            match = re.search(r"[?&]per_page=(\d+)&page=(\d+)$", path)
            page = int(match.group(2)) if match else 1
            assert not match or int(match.group(1)) == 100
            # Bounds the stub itself: a loop without a cap fails here instead
            # of hanging the suite.
            assert page <= page_cap() + 1, f"read page {page}, past the page cap"
            seen.append(page)
            payload = pages.get(page, beyond if beyond is None else list(beyond))
            if payload is audit.Forbidden:
                raise audit.Forbidden(path)
            return payload

        monkeypatch.setattr(audit, "api", fake_api)
        monkeypatch.setattr(audit, "read_yaml_file", lambda *a, **k: DECLARES_THREE)
        return seen

    return configure


def test_a_status_check_rule_on_the_second_page_is_enforced(paged):
    """A rule beyond the first page gates a merge like any other."""
    seen = paged({1: FILLER, 2: ruleset_payload(*READ_ALL)})

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["ruleset"] == sorted(READ_ALL)
    assert result["status"] == "ok"
    assert seen == [1, 2]


def test_a_full_last_page_reads_one_empty_page_more(paged):
    seen = paged({1: FILLER})

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert seen == [1, 2]
    assert result["ruleset"] == []


def test_a_refused_later_page_keeps_the_note_and_the_earlier_rules(paged):
    """A 403 on any page is the "may not read rulesets" case it always was."""
    paged({1: ruleset_payload("docs / MkDocs Build") + FILLER[1:], 2: audit.Forbidden})

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert any("may not read rulesets" in n for n in result["notes"])
    assert result["ruleset"] == ["docs / MkDocs Build"], "what page 1 returned still gates"
    assert result["status"] == "drift"


def test_a_refused_first_page_keeps_the_note(paged):
    paged({1: audit.Forbidden})

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert any("may not read rulesets" in n for n in result["notes"])
    assert result["ruleset"] == []
    assert result["status"] == "unprotected"


def test_a_404_on_the_rules_means_no_rules(paged):
    seen = paged({1: None}, protection=classic_payload(*READ_ALL))

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert seen == [1]
    assert result["ruleset"] == []
    assert result["status"] == "ok"
    assert not any("rulesets" in n for n in result["notes"])


@pytest.mark.parametrize("body", [{"message": "Moved"}, "rules"], ids=["dict", "str"])
def test_a_rules_body_that_is_not_a_list_fails_the_run(paged, body):
    """Read as "no rules", it reported enforcement missing on no evidence."""
    paged({1: body}, protection=classic_payload(*READ_ALL))

    with pytest.raises(SystemExit, match=r"^::error::a ruleset read returned something other than a list\. "):
        audit.audit_repo(REPO, BRANCH, {}, "t")


# --- a settings file that doesn't parse (#537) ----------------------------------

# PyYAML quotes the offending line in its message, so the marker sits on it: a
# report, message or exception that carries file text carries the marker.
MARKER = "MARKER-537-q7v"
MALFORMED = (
    "_extends: gh-plumbing:.github/commons-settings.yml\n"
    "branches:\n"
    f"  - name: develop {MARKER}: [unclosed\n"
)
HEALTHY = (
    "_extends: gh-plumbing:.github/commons-settings.yml\n"
    "branches:\n"
    "  - name: develop\n"
    "    protection:\n"
    "      required_status_checks:\n"
    "        contexts: [static / Static CI Tests, docs / MkDocs Build, actionlint / Workflow Lint]\n"
)


def test_the_marker_is_what_pyyaml_would_leak():
    """The premise of the tests below: unhandled, the error text carries the file."""
    import yaml

    with pytest.raises(yaml.YAMLError) as caught:
        yaml.safe_load(MALFORMED)
    assert MARKER in str(caught.value)


@pytest.fixture
def served(monkeypatch, capsys, tmp_path):
    """Run main() with real read_yaml_file(); `files` maps a repository to its settings.yml text.

    The commons file is `commons`. Every repository's classic protection
    enforces READ_ALL and no ruleset applies. Returns (exit, stdout, stderr, summary).
    """

    def run(files, *args, commons="branches: []\n"):
        def fake_api(path, token):
            if path.startswith("users/"):
                return []
            if "/contents/" in path:
                repo = "/".join(path.split("/")[1:3])
                text = commons if repo == audit.COMMONS_REPO else files[repo]
                return {"content": base64.b64encode(text.encode()).decode()}
            if "/rules/branches/" in path:
                return []
            return classic_payload(*READ_ALL)

        summary = tmp_path / "summary.md"
        monkeypatch.setattr(audit, "api", fake_api)
        monkeypatch.setenv("GH_TOKEN", "t")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        monkeypatch.setattr("sys.argv", ["audit", *args, *files])
        status = audit.main()
        out, err = capsys.readouterr()
        return status, out, err, summary.read_text(encoding="utf-8") if summary.exists() else ""

    return run


def test_an_unparsable_settings_file_is_reported_and_the_audit_goes_on(served):
    status, out, err, summary = served({"nolte/a": MALFORMED, "nolte/b": HEALTHY})

    assert status == 1
    for report in (out, summary):
        assert "unparsable |" in report
        assert "| ok |" in report
    assert "| `nolte/a` | `develop` | 0 | 0 | unparsable |" in out
    assert "| `nolte/b` | `develop` | 3 | 3 | ok |" in out
    assert len(commands(err, "error")) == 1


def test_unparsable_is_a_failing_status():
    """Counted, sorted and announced with drift and unprotected; the wording says which."""
    results = [
        {"repo": "nolte/a", "branch": BRANCH, "status": "ok", "notes": []},
        {"repo": "nolte/b", "branch": BRANCH, "status": "unreadable", "notes": []},
        {"repo": "nolte/c", "branch": BRANCH, "status": "drift", "notes": []},
        {"repo": "nolte/z", "branch": BRANCH, "status": "unparsable", "notes": []},
    ]

    status, messages = audit.verdict(results)

    assert status == 1
    assert [m for m in messages if m.startswith("::error::")] == [
        "::error::2 repositories do not enforce their declared branch protection, "
        "or have a .github/settings.yml that does not parse as a settings mapping"
    ]
    plain = audit.render(results, markdown=False)
    assert ("**2 of 4** surveyed repositories do not enforce what they declare, "
            "or have a .github/settings.yml that does not parse as a settings mapping.") in plain
    rows = [line.split("`")[1] for line in plain.splitlines() if line.startswith("| `nolte/")]
    assert rows == ["nolte/c", "nolte/z", "nolte/b", "nolte/a"]


def test_exit_zero_reports_an_unparsable_file_without_failing(served):
    """--exit-zero keeps its meaning for every failing status."""
    status, out, err, _ = served({"nolte/a": MALFORMED, "nolte/b": HEALTHY}, "--exit-zero")

    assert status == 0
    assert commands(err, "error") == []
    assert "| unparsable |" in out


def test_no_text_of_the_unparsable_file_is_reported(served):
    status, out, err, summary = served({"nolte/a": MALFORMED, "nolte/b": HEALTHY})
    results = [
        audit.audit_repo("nolte/a", BRANCH, {}, "t"),
        audit.audit_repo("nolte/b", BRANCH, {}, "t"),
    ]

    for text in (out, err, summary, audit.render(results, markdown=True),
                 audit.render(results, markdown=False), *audit.verdict(results)[1]):
        assert MARKER not in text
    assert results[0]["notes"] == [
        "this repository's .github/settings.yml does not parse as YAML, so what it declares is unknown"
    ]


def test_the_parse_error_carries_no_file_text(monkeypatch):
    monkeypatch.setattr(audit, "api", lambda path, token: {
        "content": base64.b64encode(MALFORMED.encode()).decode()})

    with pytest.raises(audit.Unparsable) as caught:
        audit.read_yaml_file(REPO, ".github/settings.yml", "t")

    assert caught.value.args == ()
    assert str(caught.value) == "" and MARKER not in repr(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


COMMONS_UNPARSABLE = (
    "::error::the commons settings file does not parse as YAML. An audit that "
    "cannot read what repositories extend must fail loudly, not audit them "
    "against nothing."
)


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
def test_an_unparsable_commons_file_ends_the_run(served, args):
    """Operator decision (#537): it stops the run, and --exit-zero doesn't silence it."""
    with pytest.raises(SystemExit) as caught:
        served({"nolte/b": HEALTHY}, *args, commons=MALFORMED)

    assert caught.value.code == COMMONS_UNPARSABLE
    assert MARKER not in str(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


# --- a list read ends within the page cap (#536) --------------------------------

PAGE_CAP = (
    "::error::a list read did not end within the page cap. An audit that cannot "
    "read a list to its end must fail loudly, not treat what it read as the "
    "whole list."
)
RULES_PATH = f"repos/{REPO}/rules/branches/{BRANCH}"


@pytest.fixture
def small_cap(monkeypatch):
    """A cap of 3 pages keeps the cap tests fast; one test uses the real value."""
    monkeypatch.setattr(audit, "MAX_PAGES", 3, raising=False)
    return 3


def test_the_page_cap_is_100_pages():
    """10,000 items, well above any list in the portfolio."""
    assert audit.MAX_PAGES == 100


def test_endless_full_pages_stop_at_the_real_cap(paged):
    seen = paged({}, beyond=FILLER)

    with pytest.raises(SystemExit) as caught:
        audit.api_list(RULES_PATH, "t")

    assert caught.value.code == PAGE_CAP
    assert seen == list(range(1, 102)), "the cap, and the one page that says the list goes on"


@pytest.mark.parametrize("after", [FILLER, ruleset_payload(*READ_ALL)], ids=["full", "short"])
def test_a_list_still_going_after_the_cap_ends_the_run(paged, small_cap, after):
    """An item on page cap + 1 is past the cap, and nothing is returned."""
    seen = paged({page: FILLER for page in range(1, small_cap + 1)}, beyond=after)

    with pytest.raises(SystemExit) as caught:
        audit.api_list(RULES_PATH, "t")

    assert caught.value.code == PAGE_CAP
    assert seen == [1, 2, 3, 4], "one read past the cap, none after it"


@pytest.mark.parametrize("after", [[], None], ids=["empty", "404"])
def test_a_list_exactly_full_at_the_cap_is_complete(paged, small_cap, after):
    """MAX_PAGES full pages and nothing after them is a whole list (#549).

    Before, page cap + 1 wasn't read, and a complete list ended the run."""
    seen = paged({page: FILLER for page in range(1, small_cap + 1)}, beyond=after)

    items = audit.api_list(RULES_PATH, "t")

    assert seen == [1, 2, 3, 4]
    assert items == FILLER * 3


def test_the_cap_ends_the_run_through_the_audit(paged, small_cap):
    """audit_repo doesn't turn the stop into a status: no report from a partial list."""
    paged({}, protection=classic_payload(*READ_ALL), beyond=FILLER)

    with pytest.raises(SystemExit) as caught:
        audit.audit_repo(REPO, BRANCH, {}, "t")

    assert caught.value.code == PAGE_CAP


@pytest.mark.parametrize(
    "last", [ruleset_payload(*READ_ALL), [], None], ids=["short", "empty", "404"]
)
def test_a_list_that_ends_on_the_last_allowed_page_is_complete(paged, small_cap, last):
    """MAX_PAGES - 1 full pages and an end on page MAX_PAGES is a whole list."""
    seen = paged({1: FILLER, 2: FILLER, 3: last}, beyond=FILLER)

    items = audit.api_list(RULES_PATH, "t")

    assert seen == [1, 2, 3]
    assert items == FILLER + FILLER + (last or [])


def test_the_message_names_no_path(paged, small_cap):
    paged({}, beyond=FILLER)

    with pytest.raises(SystemExit) as caught:
        audit.api_list("repos/nolte/MARKER-536-repo/rules/branches/MARKER-536-branch", "t")

    assert "MARKER-536" not in str(caught.value.code)
    assert caught.value.code == PAGE_CAP


def owner_page(page, full=True):
    """A repository listing page: one audited repository, then forks and archived ones."""
    repos = [{"full_name": f"nolte/r{page}", "archived": False, "fork": False}]
    filler = 99 if full else 9
    repos += [
        {"full_name": f"nolte/x{page}-{i}", "archived": i % 2 == 0, "fork": i % 2 == 1}
        for i in range(filler)
    ]
    return repos


@pytest.fixture
def listed(monkeypatch, capsys, tmp_path):
    """Run main() without named repositories; `pages` maps a listing page to its answer.

    Pages missing from `pages` answer `beyond`. Every listed repository is OK.
    Returns (seen listing pages, audited repositories, run) where run() returns
    (exit, stdout, stderr, summary).
    """
    seen, audited = [], []

    def run(pages, *args, beyond=()):
        def fake_api(path, token):
            if path.startswith("users/"):
                match = re.search(r"^users/nolte/repos\?per_page=100&page=(\d+)$", path)
                assert match, path
                page = int(match.group(1))
                assert page <= page_cap() + 1, f"read page {page}, past the page cap"
                seen.append(page)
                return pages.get(page, beyond if beyond is None else list(beyond))
            audited.append("/".join(path.split("/")[1:3]))
            return [] if "/rules/branches/" in path else classic_payload(*READ_ALL)

        summary = tmp_path / "summary.md"
        monkeypatch.setattr(audit, "api", fake_api)
        monkeypatch.setattr(
            audit, "read_yaml_file",
            lambda repo, path, token: {} if repo == audit.COMMONS_REPO else DECLARES_THREE,
        )
        monkeypatch.setenv("GH_TOKEN", "t")
        monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
        monkeypatch.setattr("sys.argv", ["audit", *args])
        try:
            status = audit.main()
        finally:
            out, err = capsys.readouterr()
            run.out, run.err = out, err
            run.summary = summary.read_text(encoding="utf-8") if summary.exists() else ""
        return status, out, err, run.summary

    return seen, audited, run


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
def test_an_endless_repository_listing_ends_the_run(listed, small_cap, args):
    """No report from a truncated listing, and --exit-zero doesn't silence the stop."""
    seen, audited, run = listed
    with pytest.raises(SystemExit) as caught:
        run({}, *args, beyond=owner_page(0))

    assert caught.value.code == PAGE_CAP
    assert seen == [1, 2, 3, 4], "one read past the cap, none after it"
    assert audited == [], "no repository of the partial listing is audited"
    assert run.out == "" and run.summary == ""


@pytest.mark.parametrize("last", ["short", "empty"])
def test_a_listing_that_ends_on_the_last_allowed_page_is_complete(listed, small_cap, last):
    """MAX_PAGES - 1 full pages and an end on page MAX_PAGES -- short or empty -- is a whole listing."""
    seen, audited, run = listed
    end = owner_page(3, full=False) if last == "short" else []
    status, out, _, _ = run({1: owner_page(1), 2: owner_page(2), 3: end}, beyond=owner_page(0))

    assert status == 0
    assert seen == [1, 2, 3]
    expected = ["nolte/r1", "nolte/r2"] + (["nolte/r3"] if last == "short" else [])
    assert sorted(set(audited)) == expected, "forks and archived stay out"
    assert f"**0 of {len(expected)}** surveyed repositories" in out


def test_a_listing_exactly_full_at_the_cap_is_complete(listed, small_cap):
    """Its end is page MAX_PAGES + 1, which is read (#549; not read before, #536)."""
    seen, audited, run = listed
    status, _, _, _ = run({1: owner_page(1), 2: owner_page(2), 3: owner_page(3), 4: []}, beyond=owner_page(0))

    assert status == 0
    assert seen == [1, 2, 3, 4]
    assert sorted(set(audited)) == ["nolte/r1", "nolte/r2", "nolte/r3"]


def test_a_listing_still_going_after_the_cap_ends_the_run(listed, small_cap):
    seen, audited, run = listed
    with pytest.raises(SystemExit) as caught:
        run({1: owner_page(1), 2: owner_page(2), 3: owner_page(3), 4: owner_page(4, full=False)})

    assert caught.value.code == PAGE_CAP
    assert seen == [1, 2, 3, 4]
    assert audited == []


def test_named_repositories_read_no_listing(listed, small_cap):
    seen, audited, run = listed
    status, _, _, _ = run({}, "nolte/a", beyond=owner_page(0))

    assert status == 0
    assert seen == []
    assert set(audited) == {"nolte/a"}


# safe_load() raises more than YAMLError: its constructors raise ValueError,
# KeyError and RecursionError, and some quote the file (the !!bool and !!float
# ones lower-cased, hence the case-insensitive search).
CONSTRUCTOR_FAULTS = {
    "scanner-error": MALFORMED,
    "invalid-date": f"since: 2026-13-45  # {MARKER}\n",
    "hex-without-digits": f"x: 0x_  # {MARKER}\n",
    "int-tag": f'x: !!int "{MARKER}"\n',
    "bool-tag": f'x: !!bool "{MARKER}"\n',
    "float-tag": f'x: !!float "{MARKER}"\n',
    "sexagesimal-int-tag": f'x: !!int "1:{MARKER}"\n',
    "deep-nesting": f"{MARKER}: " + "[" * 3000,
}


def leaks(text) -> bool:
    return MARKER.lower() in str(text).lower()


@pytest.mark.parametrize("text", CONSTRUCTOR_FAULTS.values(), ids=CONSTRUCTOR_FAULTS.keys())
def test_every_parse_failure_is_unparsable_and_carries_nothing(monkeypatch, text):
    monkeypatch.setattr(audit, "api", lambda path, token: {
        "content": base64.b64encode(text.encode()).decode()})

    with pytest.raises(audit.Unparsable) as caught:
        audit.read_yaml_file(REPO, ".github/settings.yml", "t")

    assert caught.value.args == ()
    assert caught.value.__cause__ is None and caught.value.__context__ is None


@pytest.mark.parametrize("text", CONSTRUCTOR_FAULTS.values(), ids=CONSTRUCTOR_FAULTS.keys())
def test_every_parse_failure_is_reported_and_the_audit_goes_on(served, text):
    """The deep-nesting case also shows the run is sane after a RecursionError."""
    status, out, err, summary = served({"nolte/a": text, "nolte/b": HEALTHY})

    assert status == 1
    assert "| `nolte/a` | `develop` | 0 | 0 | unparsable |" in out
    assert "| `nolte/b` | `develop` | 3 | 3 | ok |" in out
    assert len(commands(err, "error")) == 1
    for report in (out, err, summary):
        assert not leaks(report)


@pytest.mark.parametrize("name", ["int-tag", "deep-nesting"])
def test_a_commons_file_that_fails_to_construct_ends_the_run(served, name):
    with pytest.raises(SystemExit) as caught:
        served({"nolte/b": HEALTHY}, commons=CONSTRUCTOR_FAULTS[name])

    assert caught.value.code == COMMONS_UNPARSABLE
    assert not leaks(caught.value)


# --- the remaining read faults (#538) -------------------------------------------

# Each fault input carries this marker; a report, message or exception that
# carries input text carries the marker.
MARKER_538 = "MARKER-538-w4t"


def leaks_538(text) -> bool:
    return MARKER_538.lower() in str(text).lower()


# A `contents` answer read_yaml_file() cannot turn into text.
PAYLOAD_FAULTS = {
    "no-content": {"name": MARKER_538, "encoding": "base64"},
    "content-null": {"name": MARKER_538, "content": None},
    "invalid-base64": {"content": MARKER_538 + "x"},
    "non-ascii-base64": {"content": "ü" + MARKER_538},
    "not-utf-8": {"content": base64.b64encode(b"\xff\xfe" + MARKER_538.encode()).decode()},
    "a-directory": [{"name": MARKER_538, "type": "file"}],
}


@pytest.mark.parametrize("payload", PAYLOAD_FAULTS.values(), ids=PAYLOAD_FAULTS.keys())
def test_a_payload_that_does_not_decode_is_unparsable_and_carries_nothing(monkeypatch, payload):
    monkeypatch.setattr(audit, "api", lambda path, token: payload)

    with pytest.raises(audit.Unparsable) as caught:
        audit.read_yaml_file(REPO, ".github/settings.yml", "t")

    assert caught.value.args == ()
    assert caught.value.__cause__ is None and caught.value.__context__ is None
    assert not leaks_538(repr(caught.value))


# YAML that parses, but not into the shape a settings file has: the reads in
# declared_contexts(), entry_findings() and audit_repo() raised on it, or read
# a string as a list of one-letter contexts.
SHAPE_FAULTS = {
    "a-list": f"- a\n- {MARKER_538}\n",
    "a-string": f"{MARKER_538}\n",
    "a-number": f"42\n# {MARKER_538}\n",
    "branches-a-string": f"_extends: x\nbranches: {MARKER_538}\n",
    "branches-a-number": f"_extends: x\nbranches: 7\nx: {MARKER_538}\n",
    "branches-a-mapping": f"_extends: x\nbranches: {{{MARKER_538}: 1}}\n",
    # #578: a falsy value in place of the list, read with `or []`, declared nothing
    **{f"branches-{name}": f"_extends: x\nbranches: {value}\nx: {MARKER_538}\n"
       for name, value in {"an-empty-mapping": "{}", "zero": "0", "an-empty-string": '""',
                           "false": "false"}.items()},
    # #578: a falsy value in place of the protection mapping, read with `or {}`, protected nothing
    **{f"protection-{name}": f"_extends: x\nx: {MARKER_538}\nbranches:\n  - name: develop\n    protection: {value}\n"
       for name, value in {"zero": "0", "an-empty-string": '""', "false": "false",
                           "an-empty-list": "[]"}.items()},
    # #578: a name no read finds (1.0 is not "1.0"), or none at all
    **{f"name-{name}": f"_extends: x\nx: {MARKER_538}\nbranches:\n  - name: {value}\n"
       for name, value in {"a-float": "1.0", "a-number": "5", "true": "true", "an-empty-string": '""'}.items()},
    "an-entry-a-string": f"_extends: x\nbranches: [{MARKER_538}]\n",
    "protection-a-list": f"_extends: x\nbranches:\n  - name: develop\n    protection: [{MARKER_538}]\n",
    "checks-a-list": (
        "_extends: x\nbranches:\n  - name: develop\n    protection:\n"
        f"      required_status_checks: [{MARKER_538}]\n"
    ),
    "contexts-a-string": (
        "_extends: x\nbranches:\n  - name: develop\n    protection:\n"
        f"      required_status_checks:\n        contexts: {MARKER_538}\n"
    ),
    "a-context-a-number": (
        f"_extends: x\nx: {MARKER_538}\nbranches:\n  - name: develop\n    protection:\n"
        "      required_status_checks:\n        contexts: [1]\n"
    ),
}
SHAPE_NOTE = (
    "this repository's .github/settings.yml parses, but not as a settings "
    "mapping, so what it declares is unknown"
)


@pytest.mark.parametrize("text", SHAPE_FAULTS.values(), ids=SHAPE_FAULTS.keys())
def test_a_settings_file_of_the_wrong_shape_is_unparsable(served, text):
    status, out, err, summary = served({"nolte/a": text, "nolte/b": HEALTHY})

    assert status == 1
    assert "| `nolte/a` | `develop` | 0 | 0 | unparsable |" in out
    assert "| `nolte/b` | `develop` | 3 | 3 | ok |" in out
    assert f"- {SHAPE_NOTE}" in out
    assert len(commands(err, "error")) == 1
    for report in (out, err, summary):
        assert not leaks_538(report)


@pytest.mark.parametrize("payload", PAYLOAD_FAULTS.values(), ids=PAYLOAD_FAULTS.keys())
def test_a_settings_payload_that_does_not_decode_is_reported_and_the_audit_goes_on(monkeypatch, payload):
    def api(path, token):
        if path.startswith("repos/nolte/a/contents/"):
            return payload
        if "/contents/" in path:
            return b64(HEALTHY)
        return [] if "/rules/branches/" in path else classic_payload(*READ_ALL)

    monkeypatch.setattr(audit, "api", api)
    results = [audit.audit_repo("nolte/a", BRANCH, {}, "t"), audit.audit_repo("nolte/b", BRANCH, {}, "t")]

    assert [r["status"] for r in results] == ["unparsable", "ok"]
    for text in (audit.render(results, markdown=True), audit.render(results, markdown=False),
                 *audit.verdict(results)[1]):
        assert not leaks_538(text)


# The repository extends the commons and declares no `develop` entry of its
# own, so what it declares comes from the commons alone.
EXTENDS_ONLY = "_extends: gh-plumbing:.github/commons-settings.yml\n"
COMMONS_SHAPE = (
    "::error::the commons settings file parses, but not as a settings mapping. "
    "An audit that cannot read what repositories extend must fail loudly, not "
    "audit them against nothing."
)
COMMONS_FORBIDDEN = (
    "::error::the token may not read the commons settings file. An audit that "
    "cannot read what repositories extend must fail loudly, not audit them "
    "against nothing."
)


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
@pytest.mark.parametrize("text", SHAPE_FAULTS.values(), ids=SHAPE_FAULTS.keys())
def test_a_commons_file_of_the_wrong_shape_ends_the_run(served, text, args):
    """A top-level one too: tolerated, it audited every extending repository against nothing."""
    with pytest.raises(SystemExit) as caught:
        served({"nolte/b": EXTENDS_ONLY}, *args, commons=text)

    assert caught.value.code == COMMONS_SHAPE
    assert not leaks_538(caught.value)
    assert caught.value.__cause__ is None


def test_a_top_level_non_mapping_commons_audited_against_nothing():
    """Why the top-level case ends the run: the extending repository declared nothing."""
    import yaml

    assert audit.declared_contexts(yaml.safe_load(EXTENDS_ONLY), ["a"], BRANCH) == []


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
def test_a_refused_commons_file_ends_the_run(monkeypatch, served, args):
    def refused(repo, path, token):
        raise audit.Forbidden(f"repos/{repo}/contents/{MARKER_538}")

    monkeypatch.setattr(audit, "read_yaml_file", refused)
    with pytest.raises(SystemExit) as caught:
        served({}, "nolte/b", *args)

    assert caught.value.code == COMMONS_FORBIDDEN
    assert not leaks_538(caught.value)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__


LISTING_UNREADABLE = (
    "::error::the repository listing is not a list of repositories. An audit "
    "that cannot read the listing must fail loudly, not audit part of the "
    "portfolio as all of it."
)
LISTING_FAULTS = {
    "a-mapping": {"message": MARKER_538},
    "a-string": MARKER_538,
    "an-element-a-string": [MARKER_538],
    "an-element-without-full-name": [{"name": MARKER_538, "archived": False, "fork": False}],
    "an-element-without-archived": [{"full_name": f"nolte/{MARKER_538}", "fork": False}],
    "an-element-without-fork": [{"full_name": f"nolte/{MARKER_538}", "archived": False}],
    "a-full-name-not-a-string": [{"full_name": [MARKER_538], "archived": False, "fork": False},
                                 {"full_name": "nolte/b", "archived": False, "fork": False}],
    # #578: no repository is named ""
    "a-full-name-empty": [{"full_name": "", "name": MARKER_538, "archived": False, "fork": False},
                          {"full_name": "nolte/b", "archived": False, "fork": False}],
}


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
@pytest.mark.parametrize("body", LISTING_FAULTS.values(), ids=LISTING_FAULTS.keys())
def test_a_listing_that_is_not_a_list_of_repositories_ends_the_run(listed, body, args):
    seen, audited, run = listed
    with pytest.raises(SystemExit) as caught:
        run({1: body}, *args)

    assert caught.value.code == LISTING_UNREADABLE
    assert audited == []
    assert caught.value.__cause__ is None
    for text in (caught.value, run.out, run.err, run.summary):
        assert not leaks_538(text)


# --- every documented read fault through main() (#538) --------------------------

RULES_NOT_A_LIST = (
    "::error::a ruleset read returned something other than a list. An audit "
    "that cannot parse the answer must fail loudly, not count it as no rules."
)
RATE_LIMIT = (
    "::error::the API rate limit was hit. An audit that stopped reading "
    "part-way must fail loudly, not report the rest of the portfolio as "
    "unreadable."
)
REJECTED = (
    "::error::the token was rejected (401). A scheduled audit that cannot "
    "authenticate must fail loudly, not report an empty portfolio as healthy."
)
# #549
NESTED_TOO_DEEPLY = (
    "::error::an API response is nested too deeply to decode. An audit that "
    "cannot parse the answer must fail loudly, not guess what it said."
)
RULES_UNREADABLE = (
    "::error::a ruleset read returned a rule the audit cannot read. An audit "
    "that cannot parse the answer must fail loudly, not count it as no rules."
)
PROTECTION_UNREADABLE = (
    "::error::a classic branch protection read returned something the audit "
    "cannot read. An audit that cannot parse the answer must fail loudly, not "
    "guess what is enforced."
)
REPOSITORY_UNREADABLE = (
    "::error::a repository read returned something other than a repository. "
    "An audit that cannot parse the answer must fail loudly, not guess "
    "whether the repository can be read."
)
COMMONS_MISSING = (
    "::error::the commons settings file is missing, empty or was not "
    "delivered. An audit that cannot read what repositories extend must fail "
    "loudly, not audit them against nothing."
)
# Every message a read fault may end the run with. The guard compares the
# whole text: a message that quotes anything is not in this list.
FIXED_ERRORS = [
    PAGE_CAP, COMMONS_UNPARSABLE, COMMONS_SHAPE, COMMONS_FORBIDDEN,
    LISTING_UNREADABLE, RULES_NOT_A_LIST, RATE_LIMIT, REJECTED,
    NESTED_TOO_DEEPLY, RULES_UNREADABLE, PROTECTION_UNREADABLE, REPOSITORY_UNREADABLE, COMMONS_MISSING,
    # #539, defined below
    "REQUEST_FAILED", "NOT_JSON", "LISTING_MISSING",
    "UNEXPECTED_STATUS_502", "UNEXPECTED_STATUS_500", "LISTING_FORBIDDEN", "INVALID_URL",
]

SETTINGS_PATH = r"^repos/nolte/a/contents/\.github/settings\.yml$"
COMMONS_ROUTE = r"^repos/nolte/gh-plumbing/contents/"
LISTING_ROUTE = r"^users/nolte/repos\b"
RULES_ROUTE = r"^repos/nolte/a/rules/branches/"
PROTECTION_ROUTE = r"^repos/nolte/a/branches/"
REPOSITORY_ROUTE = r"^repos/nolte/a$"


def b64(text: str) -> dict:
    return {"content": base64.b64encode(text.encode()).decode()}


def http_error(code, body=b"", **headers):
    message = email.message.Message()
    for name, value in headers.items():
        message[name.replace("_", "-")] = value

    def answer(req):
        raise audit.urllib.error.HTTPError(req.full_url, code, MARKER_538, message, io.BytesIO(body))

    return answer


def endless_listing(req):
    return [{"full_name": f"nolte/{MARKER_538}-{i}", "archived": False, "fork": False} for i in range(100)]


def endless_rules(req):
    return [{"type": MARKER_538, "parameters": {}}] * 100


def wire(routes):
    """An urlopen serving the default portfolio -- nolte/a with HEALTHY, an empty
    commons, no rulesets, classic protection enforcing READ_ALL -- with
    `routes` ({pattern: answer}) taking precedence. An answer is JSON data, or
    a callable taking the request that returns JSON data or raises."""
    defaults = {
        LISTING_ROUTE: lambda req: [{"full_name": "nolte/a", "archived": False, "fork": False}]
        if req.full_url.endswith("&page=1") else [],
        SETTINGS_PATH: b64(HEALTHY),
        COMMONS_ROUTE: b64("branches: []\n"),
        RULES_ROUTE: [],
        r"^repos/nolte/a/branches/": classic_payload(*READ_ALL),
        REPOSITORY_ROUTE: {"full_name": "nolte/a"},
    }

    def urlopen(req, timeout=None):
        path = req.full_url[len(audit.API) + 1:]
        for table in (routes, defaults):
            for pattern, answer in table.items():
                if re.search(pattern, path):
                    if callable(answer):
                        answer = answer(req)
                    if hasattr(answer, "read"):
                        return answer
                    return io.BytesIO(json.dumps(answer).encode())
        raise AssertionError(f"unrouted {path}")

    return urlopen


def raise_(exc):
    raise exc


class FailingBody(io.BytesIO):
    """A response whose body raises `exc` while it is read."""

    def __init__(self, exc):
        super().__init__()
        self.exc = exc

    def read(self, *args):
        raise self.exc


class SlowBody(io.BytesIO):
    """A response whose body times out while it is read."""

    def read(self, *args):
        raise TimeoutError(MARKER_538)


def status_rule(parameters):
    """A rules answer holding one `required_status_checks` rule with `parameters`."""
    return first_page([{"type": "required_status_checks", "parameters": parameters}])


def first_page(items):
    """A list answer: `items` on page 1, nothing after it."""
    return lambda req: items if req.full_url.endswith("&page=1") else []


def full_until(last, page):
    """A list answer: `page(n)` up to page `last`, nothing after it."""
    return lambda req: page(req) if int(req.full_url.rsplit("=", 1)[1]) <= last else []


def one_audited_repository(req):
    """A full listing page: nolte/a, and 99 forks the audit leaves out."""
    return [{"full_name": "nolte/a", "archived": False, "fork": False}] + [
        {"full_name": f"nolte/{MARKER_538}-{i}", "archived": False, "fork": True} for i in range(99)]


DECLARES_WITH_CHECKS = (
    "branches:\n"
    "  - name: develop\n"
    "    protection:\n"
    "      required_status_checks:\n"
    "        strict: true\n"
    "        checks:\n"
    "          - context: static / Static CI Tests\n"
)
# A ruleset rule or a classic-protection answer of another shape than the
# audit reads: each ended audit_repo() in an AttributeError or TypeError, or
# was read as something it isn't (#549).
RULE_FAULTS = {
    "a-rule-a-string": first_page([MARKER_538]),
    "a-rule-null": first_page([None]),
    "parameters-a-string": status_rule(MARKER_538),
    "parameters-a-list": status_rule([MARKER_538]),
    "parameters-null": status_rule(None),
    "checks-a-number": status_rule({"required_status_checks": 5, "x": MARKER_538}),
    "checks-a-mapping": status_rule({"required_status_checks": {MARKER_538: 1}}),
    "a-check-a-string": status_rule({"required_status_checks": [MARKER_538]}),
    "a-context-a-number": status_rule({"required_status_checks": [{"context": 1, "x": MARKER_538}]}),
    "a-context-a-list": status_rule({"required_status_checks": [{"context": [MARKER_538]}]}),
    "no-context": status_rule({"required_status_checks": [{"integration_id": 1, "x": MARKER_538}]}),
}
PROTECTION_FAULTS = {
    "a-list": [MARKER_538],
    "an-empty-list": [],
    "a-string": MARKER_538,
    "false": False,
    "null": lambda req: io.BytesIO(b"null"),
    "status-checks-a-string": {"required_status_checks": MARKER_538},
    "status-checks-a-list": {"required_status_checks": [MARKER_538]},
    "contexts-a-string": {"required_status_checks": {"contexts": MARKER_538}},
    "a-context-a-number": {"required_status_checks": {"contexts": [1], "x": MARKER_538}},
    "checks-a-string": {"required_status_checks": {"checks": MARKER_538}},
    "a-check-a-string": {"required_status_checks": {"checks": [MARKER_538]}},
    "a-check-context-a-number": {"required_status_checks": {"checks": [{"context": 1, "x": MARKER_538}]}},
    "enforce-admins-a-string": {**classic_payload(*READ_ALL), "enforce_admins": MARKER_538},
    "enforce-admins-a-list": {**classic_payload(*READ_ALL), "enforce_admins": [MARKER_538]},
}
DEEP = b"[" * 200000


def declares(status_checks: str) -> str:
    """A settings file whose develop entry holds `status_checks` (YAML flow) and nothing else."""
    return ("branches:\n  - name: develop\n    protection:\n"
            f"      required_status_checks: {status_checks}\n")


# #563: `contexts` or `checks` neither absent, null nor a list, and an empty
# context name. With nothing enforced they ended `ok`, or `drift` for an empty
# name under `contexts`.
DECLARATION_FAULTS_563 = {
    **{f"{field}-{name}": declares(f"{{strict: true, {field}: {value}}}")
       for field in ("contexts", "checks")
       for name, value in {"zero": "0", "an-empty-mapping": "{}", "an-empty-string": '""',
                           "false": "false"}.items()},
    "contexts-an-empty-name": declares('{contexts: [""]}'),
    "contexts-an-empty-name-beside-another": declares('{contexts: ["static / Static CI Tests", ""]}'),
    "checks-an-empty-name": declares('{checks: [{context: ""}]}'),
    "checks-an-empty-name-beside-another": declares(
        '{checks: [{context: "static / Static CI Tests"}, {context: ""}]}'),
}
FULL_PAGE_WITH_RULES = ruleset_payload(*READ_ALL) + [{"type": MARKER_538, "parameters": {}}] * 99


def full_until_then(last, beyond):
    """A list answer: full pages holding READ_ALL's rule up to page `last`, then `beyond`."""
    return lambda req: FULL_PAGE_WITH_RULES if int(req.full_url.rsplit("=", 1)[1]) <= last else beyond(req)


# id: (routes, expected) -- expected is a fixed message the run ends with, the
# status the repository is reported with (nothing declared, nothing enforced,
# and the floor fails the run), or a row: (declared, enforced, status, exit
# status, exit status with --exit-zero).
READ_FAULTS = {
    # #537: a settings file or commons file that doesn't parse
    "settings-malformed": ({SETTINGS_PATH: b64(MALFORMED.replace(MARKER, MARKER_538))}, "unparsable"),
    "settings-int-tag": ({SETTINGS_PATH: b64(f'x: !!int "{MARKER_538}"\n')}, "unparsable"),
    "commons-malformed": ({COMMONS_ROUTE: b64(MALFORMED.replace(MARKER, MARKER_538))}, COMMONS_UNPARSABLE),
    # #536: a list read that doesn't end, or a ruleset answer that isn't a list
    "rules-endless": ({RULES_ROUTE: endless_rules}, PAGE_CAP),
    "listing-endless": ({LISTING_ROUTE: endless_listing}, PAGE_CAP),
    # #539: a request that doesn't answer, an answer that isn't JSON, no listing
    "settings-timeout": ({SETTINGS_PATH: lambda req: raise_(TimeoutError(MARKER_538))}, "REQUEST_FAILED"),
    "rules-timeout-reading-the-body": ({RULES_ROUTE: lambda req: SlowBody()}, "REQUEST_FAILED"),
    "listing-connection-refused": ({LISTING_ROUTE: lambda req: raise_(
        audit.urllib.error.URLError(ConnectionRefusedError(MARKER_538)))}, "REQUEST_FAILED"),
    "protection-reset": ({r"^repos/nolte/a/branches/": lambda req: raise_(ConnectionResetError(MARKER_538))},
                         "REQUEST_FAILED"),
    "commons-not-json": ({COMMONS_ROUTE: lambda req: io.BytesIO(f"<html>{MARKER_538}".encode())}, "NOT_JSON"),
    "listing-404": ({LISTING_ROUTE: http_error(404, MARKER_538.encode())}, "LISTING_MISSING"),
    # the review of #539
    "settings-ssl-error-reading-the-body": ({SETTINGS_PATH: lambda req: FailingBody(
        __import__("ssl").SSLError(MARKER_538))}, "REQUEST_FAILED"),
    "rules-ssl-eof-reading-the-body": ({RULES_ROUTE: lambda req: FailingBody(
        __import__("ssl").SSLEOFError(MARKER_538))}, "REQUEST_FAILED"),
    "protection-no-route-to-host": ({r"^repos/nolte/a/branches/": lambda req: raise_(OSError(113, MARKER_538))},
                                    "REQUEST_FAILED"),
    "protection-502": ({r"^repos/nolte/a/branches/": http_error(502, MARKER_538.encode())}, "UNEXPECTED_STATUS_502"),
    "commons-500": ({COMMONS_ROUTE: http_error(500, MARKER_538.encode())}, "UNEXPECTED_STATUS_500"),
    "listing-refused": ({LISTING_ROUTE: http_error(403, MARKER_538.encode(), x_ratelimit_remaining="4999")},
                        "LISTING_FORBIDDEN"),
    "settings-invalid-url": ({SETTINGS_PATH: lambda req: raise_(
        __import__("http.client").client.InvalidURL(MARKER_538))}, "INVALID_URL"),
    "listing-null": ({LISTING_ROUTE: lambda req: io.BytesIO(b"null")}, "LISTING_MISSING"),
    "rules-not-a-list": ({RULES_ROUTE: {"message": MARKER_538}}, RULES_NOT_A_LIST),
    # #490 and before: a rate limit, a rejected token
    "rate-limit": ({SETTINGS_PATH: http_error(403, MARKER_538.encode(), x_ratelimit_remaining="0")}, RATE_LIMIT),
    "rejected": ({LISTING_ROUTE: http_error(401, MARKER_538.encode())}, REJECTED),
    # #538
    **{f"settings-payload-{name}": ({SETTINGS_PATH: payload}, "unparsable")
       for name, payload in PAYLOAD_FAULTS.items()},
    **{f"settings-shape-{name}": ({SETTINGS_PATH: b64(text)}, "unparsable") for name, text in SHAPE_FAULTS.items()},
    **{f"commons-shape-{name}": ({SETTINGS_PATH: b64(EXTENDS_ONLY), COMMONS_ROUTE: b64(text)}, COMMONS_SHAPE)
       for name, text in SHAPE_FAULTS.items()},
    "commons-payload-not-utf-8": ({COMMONS_ROUTE: PAYLOAD_FAULTS["not-utf-8"]}, COMMONS_UNPARSABLE),
    "commons-refused": ({COMMONS_ROUTE: http_error(403, MARKER_538.encode(), x_ratelimit_remaining="4999")},
                        COMMONS_FORBIDDEN),
    **{f"listing-{name}": ({LISTING_ROUTE: body}, LISTING_UNREADABLE) for name, body in LISTING_FAULTS.items()},
    # #549, item 1: a ruleset rule or a classic-protection answer of the wrong shape
    **{f"rules-{name}": ({RULES_ROUTE: answer}, RULES_UNREADABLE) for name, answer in RULE_FAULTS.items()},
    **{f"protection-{name}": ({PROTECTION_ROUTE: answer}, PROTECTION_UNREADABLE)
       for name, answer in PROTECTION_FAULTS.items()},
    "rules-null": ({RULES_ROUTE: lambda req: io.BytesIO(b"null")}, RULES_NOT_A_LIST),
    # item 2: JSON nested deeper than the decoder follows
    "settings-nested-too-deeply": ({SETTINGS_PATH: lambda req: io.BytesIO(DEEP)}, NESTED_TOO_DEEPLY),
    "listing-nested-too-deeply": ({LISTING_ROUTE: lambda req: io.BytesIO(DEEP)}, NESTED_TOO_DEEPLY),
    "rules-nested-too-deeply": ({RULES_ROUTE: lambda req: io.BytesIO(DEEP)}, NESTED_TOO_DEEPLY),
    "protection-nested-too-deeply": ({PROTECTION_ROUTE: lambda req: io.BytesIO(DEEP)}, NESTED_TOO_DEEPLY),
    "commons-nested-too-deeply": ({COMMONS_ROUTE: lambda req: io.BytesIO(DEEP)}, NESTED_TOO_DEEPLY),
    # item 3: no commons file, or one that holds nothing
    "commons-404": ({SETTINGS_PATH: b64(EXTENDS_ONLY), COMMONS_ROUTE: http_error(404, MARKER_538.encode())},
                    COMMONS_MISSING),
    "commons-empty": ({SETTINGS_PATH: b64(EXTENDS_ONLY), COMMONS_ROUTE: b64("")}, COMMONS_MISSING),
    "commons-a-comment": ({SETTINGS_PATH: b64(EXTENDS_ONLY), COMMONS_ROUTE: b64(f"# {MARKER_538}\n")},
                          COMMONS_MISSING),
    "commons-yaml-null": ({COMMONS_ROUTE: b64(f"null  # {MARKER_538}\n")}, COMMONS_MISSING),
    "commons-over-1-mb": ({COMMONS_ROUTE: {"content": "", "encoding": "none", "size": 2000000,
                                           "name": MARKER_538}}, COMMONS_MISSING),
    "commons-json-null": ({COMMONS_ROUTE: lambda req: io.BytesIO(b"null")}, COMMONS_MISSING),
    # item 4: a settings file the API sent no content for, or that holds nothing
    "settings-over-1-mb": ({SETTINGS_PATH: {"content": "", "encoding": "none", "size": 2000000,
                                            "name": MARKER_538}}, "unparsable"),
    "settings-encoding-none": ({SETTINGS_PATH: {"content": "", "encoding": "none", "name": MARKER_538}},
                               "unparsable"),
    "settings-404-repository-no-name": ({SETTINGS_PATH: http_error(404, MARKER_538.encode()),
                                         REPOSITORY_ROUTE: {MARKER_538: 1}}, REPOSITORY_UNREADABLE),
    "settings-no-content-for-a-size": ({SETTINGS_PATH: {"content": "", "encoding": "base64", "size": 7,
                                                        "name": MARKER_538}}, "unparsable"),
    "settings-empty": ({SETTINGS_PATH: {"content": "", "encoding": "base64", "size": 0, "name": MARKER_538}},
                       "unparsable"),
    "settings-a-comment": ({SETTINGS_PATH: b64(f"# {MARKER_538}\n")}, "unparsable"),
    "settings-yaml-null": ({SETTINGS_PATH: b64(f"~  # {MARKER_538}\n")}, "unparsable"),
    "settings-json-null": ({SETTINGS_PATH: lambda req: io.BytesIO(b"null")}, "unparsable"),
    # item 5: a 404 on the settings file of a repository that answers 404 itself
    "settings-404-repository-404": ({SETTINGS_PATH: http_error(404, MARKER_538.encode()),
                                     REPOSITORY_ROUTE: http_error(404, MARKER_538.encode())}, "unreadable"),
    "settings-404-repository-refused": ({
        SETTINGS_PATH: http_error(404, MARKER_538.encode()),
        REPOSITORY_ROUTE: http_error(403, MARKER_538.encode(), x_ratelimit_remaining="4999")}, "unreadable"),
    "settings-404-repository-null": ({SETTINGS_PATH: http_error(404, MARKER_538.encode()),
                                      REPOSITORY_ROUTE: lambda req: io.BytesIO(b"null")}, REPOSITORY_UNREADABLE),
    "settings-404-repository-a-list": ({SETTINGS_PATH: http_error(404, MARKER_538.encode()),
                                        REPOSITORY_ROUTE: [MARKER_538]}, REPOSITORY_UNREADABLE),
    "settings-404-repository-read": ({SETTINGS_PATH: http_error(404, MARKER_538.encode())},
                                     (0, 0, "no-settings", 0, 0)),
    # item 6: `checks:` where the audit read `contexts:` only
    "settings-checks-nothing-enforced": ({SETTINGS_PATH: b64(DECLARES_WITH_CHECKS),
                                          PROTECTION_ROUTE: http_error(404, MARKER_538.encode())},
                                         (1, 0, "unprotected", 1, 0)),
    "settings-checks-a-string": ({SETTINGS_PATH: b64(
        DECLARES_WITH_CHECKS.replace("          - context: static / Static CI Tests\n", f"          - {MARKER_538}\n"))},
        "unparsable"),
    "settings-checks-a-context-a-number": ({SETTINGS_PATH: b64(
        DECLARES_WITH_CHECKS.replace("static / Static CI Tests", f"7  # {MARKER_538}"))}, "unparsable"),
    # item 7: a list exactly full at the page cap (3 here) is complete
    "rules-exactly-full-at-the-cap": ({RULES_ROUTE: full_until(3, endless_rules)}, (3, 3, "ok", 0, 0)),
    "listing-exactly-full-at-the-cap": ({LISTING_ROUTE: full_until(3, one_audited_repository)},
                                        (3, 3, "ok", 0, 0)),
    # #563: a falsy value in place of a list, and an empty context name
    **{f"settings-{name}": ({SETTINGS_PATH: b64(text), PROTECTION_ROUTE: http_error(404)}, "unparsable")
       for name, text in DECLARATION_FAULTS_563.items()},
    **{f"commons-{name}": ({SETTINGS_PATH: b64(EXTENDS_ONLY), COMMONS_ROUTE: b64(text)}, COMMONS_SHAPE)
       for name, text in DECLARATION_FAULTS_563.items()},
    **{f"protection-{field}-{name}": ({PROTECTION_ROUTE: {"required_status_checks": {field: value}}},
                                      PROTECTION_UNREADABLE)
       for field in ("contexts", "checks")
       for name, value in {"zero": 0, "an-empty-mapping": {}, "an-empty-string": "", "false": False}.items()},
    # a repository answer whose `full_name` names no repository, and one under another name (a rename)
    **{f"settings-404-repository-full-name-{name}": ({SETTINGS_PATH: http_error(404, MARKER_538.encode()),
                                                      REPOSITORY_ROUTE: {"full_name": value, "x": MARKER_538}},
                                                     REPOSITORY_UNREADABLE)
       for name, value in {"empty": "", "no-owner": "/a", "no-name": "nolte/", "no-slash": "a",
                           "three-parts": "nolte/a/b", "a-line-break": "nolte/a\n"}.items()},
    **{f"settings-404-repository-{name}": ({SETTINGS_PATH: http_error(404, MARKER_538.encode()),
                                            REPOSITORY_ROUTE: {"full_name": value}}, (0, 0, "no-settings", 0, 0))
       for name, value in {"renamed": "other/b.c-d_e", "in-another-case": "Nolte/A"}.items()},
    # the page after the cap (3 here) not found or refused: what was read stands
    "rules-404-after-the-cap": ({RULES_ROUTE: full_until_then(3, http_error(404, MARKER_538.encode())),
                                 PROTECTION_ROUTE: http_error(404)}, (3, 3, "ok", 0, 0)),
    "rules-refused-after-the-cap": ({
        RULES_ROUTE: full_until_then(3, http_error(403, MARKER_538.encode(), x_ratelimit_remaining="4999")),
        PROTECTION_ROUTE: http_error(404)}, (3, 3, "ok", 0, 0)),
}


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
@pytest.mark.parametrize("routes, expected", READ_FAULTS.values(), ids=READ_FAULTS.keys())
def test_every_read_fault_ends_in_a_status_or_a_fixed_error(monkeypatch, capsys, tmp_path, routes, expected, args):
    """No fault in READ_FAULTS ends the audit with a traceback or reports its input.

    Driven through main() with the real api() and read_yaml_file(). It covers
    the routes and faults listed above, not every read site: a new read site
    is covered once its faults are added to READ_FAULTS.
    """
    monkeypatch.setattr(audit, "MAX_PAGES", 3)
    monkeypatch.setattr(audit.urllib.request, "urlopen", wire(routes))
    monkeypatch.setenv("GH_TOKEN", "t")
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    monkeypatch.setattr("sys.argv", ["audit", *args])

    try:
        status = audit.main()
    except SystemExit as caught:
        ended = caught
    else:
        ended = None
    out, err = capsys.readouterr()
    report = summary.read_text(encoding="utf-8") if summary.exists() else ""

    if isinstance(expected, tuple):
        declared, enforced, reported, *exits = expected
        assert ended is None, ended
        assert f"| `nolte/a` | `develop` | {declared} | {enforced} | {reported} |" in out
        assert status == exits[bool(args)]
        for text in (out, err, report):
            assert not leaks_538(text)
        return
    expected = MESSAGES_539.get(expected, expected)
    if expected in FIXED_ERRORS or expected in MESSAGES_539.values():
        assert ended is not None, f"ended with {status}, not {expected}"
        assert ended.code == expected
        assert ended.code.startswith("::error::")
    else:
        assert ended is None, ended
        assert f"| `nolte/a` | `develop` | 0 | 0 | {expected} |" in out
        # nolte/a is the whole portfolio, and its declaration wasn't read:
        # the floor fails the run, --exit-zero or not (#539).
        assert status == 1
    for text in (out, err, report, ended):
        assert not leaks_538(text)


# --- a hanging request, a missing listing, an unread portfolio (#539) -----------

REQUEST_FAILED = (
    "::error::an API request timed out or lost its connection. An audit that "
    "cannot finish its reads must fail loudly, not hang or report what it "
    "read as the portfolio."
)
NOT_JSON = (
    "::error::an API response is not JSON. An audit that cannot parse the "
    "answer must fail loudly, not guess what it said."
)
LISTING_MISSING = (
    "::error::the owner's repository listing answered nothing: not found "
    "(404), or null. An audit that cannot list the portfolio must fail "
    "loudly, not report an empty portfolio as healthy."
)
UNEXPECTED_STATUS = (
    "::error::the API answered with an unexpected status ({}). An audit that "
    "cannot read an answer must fail loudly, not guess what it said."
)
LISTING_FORBIDDEN = (
    "::error::the token may not read the owner's repository listing. An audit "
    "that cannot list the portfolio must fail loudly, not report an empty "
    "portfolio as healthy."
)
INVALID_URL = (
    "::error::a request path is not a valid URL, so the request was not sent. "
    "An audit that cannot address what it reads must fail loudly, not guess "
    "what it meant."
)
MESSAGES_539 = {
    "REQUEST_FAILED": REQUEST_FAILED, "NOT_JSON": NOT_JSON, "LISTING_MISSING": LISTING_MISSING,
    "LISTING_FORBIDDEN": LISTING_FORBIDDEN, "INVALID_URL": INVALID_URL,
    "UNEXPECTED_STATUS_502": UNEXPECTED_STATUS.format(502), "UNEXPECTED_STATUS_500": UNEXPECTED_STATUS.format(500),
}


def floor(count):
    return (
        f"::error::no .github/settings.yml was read in any of the {count} surveyed "
        "repositories: the token was refused, the repository was not found, or "
        "the file does not parse as a settings mapping. An audit that reads "
        "nothing must fail loudly, not report the portfolio as healthy."
    )


def test_every_request_carries_a_30_second_timeout(monkeypatch):
    seen = []

    def urlopen(req, timeout=None):
        seen.append(timeout)
        return io.BytesIO(b"[]")

    monkeypatch.setattr(audit.urllib.request, "urlopen", urlopen)
    audit.api("repos/nolte/example/rules/branches/develop", "t")

    assert audit.REQUEST_TIMEOUT == 30
    assert seen == [30]


@pytest.mark.parametrize("fault", [
    lambda: TimeoutError(MARKER_538),
    lambda: __import__("socket").timeout(MARKER_538),
    lambda: audit.urllib.error.URLError(MARKER_538),
    lambda: audit.urllib.error.URLError(TimeoutError(MARKER_538)),
    lambda: ConnectionResetError(MARKER_538),
    lambda: __import__("http.client").client.RemoteDisconnected(MARKER_538),
    lambda: __import__("http.client").client.IncompleteRead(MARKER_538.encode()),
], ids=["timeout", "socket-timeout", "url-error", "url-error-timeout", "reset", "remote-disconnected",
        "incomplete-read"])
@pytest.mark.parametrize("where", ["open", "read"])
def test_a_request_that_does_not_answer_ends_the_run(monkeypatch, fault, where):
    """No retry: one failed request ends the run, with nothing of the request in the message."""
    class Failing(io.BytesIO):
        def read(self, *args):
            raise fault()

    def urlopen(req, timeout=None):
        if where == "open":
            raise fault()
        return Failing()

    monkeypatch.setattr(audit.urllib.request, "urlopen", urlopen)
    with pytest.raises(SystemExit) as caught:
        audit.api(f"repos/nolte/{MARKER_538}/contents/x", "t")

    assert caught.value.code == REQUEST_FAILED
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert not leaks_538(caught.value)


@pytest.mark.parametrize("body", [
    f"<html>{MARKER_538}</html>".encode(),
    b"\xff\xfe\xfd" + MARKER_538.encode(),
    b"",
], ids=["html", "not-utf", "empty"])
def test_a_response_that_is_not_json_ends_the_run(monkeypatch, body):
    monkeypatch.setattr(audit.urllib.request, "urlopen", lambda req, timeout=None: io.BytesIO(body))
    with pytest.raises(SystemExit) as caught:
        audit.api("repos/nolte/example/contents/x", "t")

    assert caught.value.code == NOT_JSON
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert not leaks_538(caught.value)


def test_an_http_error_is_still_read_before_a_connection_failure(monkeypatch):
    """HTTPError is a URLError: a 404 stays None, not a request that didn't answer."""
    monkeypatch.setattr(audit.urllib.request, "urlopen", refuse(404))
    assert audit.api("repos/nolte/example/contents/x", "t") is None


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
@pytest.mark.parametrize("pages", [{1: None}, {1: owner_page(1), 2: None}], ids=["first-page", "later-page"])
def test_a_missing_listing_ends_the_run(listed, args, pages):
    """None is a 404 or a JSON null: api() returns both alike, and the message names both."""
    """Read as "no repositories", a 404 reported an empty portfolio as healthy."""
    seen, audited, run = listed
    with pytest.raises(SystemExit) as caught:
        run(pages, *args)

    assert caught.value.code == LISTING_MISSING
    assert audited == [] and run.out == "" and run.summary == ""


def test_a_short_listing_page_ends_the_listing(listed):
    seen, audited, run = listed
    status, _, _, _ = run({1: owner_page(1, full=False)}, beyond=owner_page(0))

    assert status == 0
    assert seen == [1], "a short page is the last one, as in api_list()"
    assert set(audited) == {"nolte/r1"}


def test_the_listing_asks_for_per_page_items(monkeypatch, capsys):
    paths = []

    def fake_api(path, token):
        paths.append(path)
        return []

    monkeypatch.setattr(audit, "PER_PAGE", 7)
    monkeypatch.setattr(audit, "api", fake_api)
    monkeypatch.setattr(audit, "read_yaml_file", lambda *a: {})
    monkeypatch.setenv("GH_TOKEN", "t")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr("sys.argv", ["audit"])
    audit.main()

    assert paths == ["users/nolte/repos?per_page=7&page=1"]


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
def test_unparsable_and_refused_is_a_portfolio_nothing_was_read_in(portfolio, args):
    """No declaration was read: one didn't parse, the token was refused the other."""
    status, _, err, _ = portfolio({"nolte/a": (audit.Unparsable, [], None), "nolte/b": NOTHING_READ}, *args)

    assert status == 1
    assert commands(err, "error") == [floor(2)]


def test_all_unparsable_fails_even_with_exit_zero(served):
    status, _, err, _ = served({"nolte/a": MALFORMED, "nolte/b": MALFORMED}, "--exit-zero")

    assert status == 1
    assert commands(err, "error") == [floor(2)]


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
def test_no_settings_and_refused_stays_green(portfolio, args):
    """`no-settings` counts as read: the read succeeded and established that
    the repository declares nothing. Only a refused or unparsable read leaves
    the declaration unknown, so this run audited something and passes with a
    warning, as before #539."""
    status, out, err, _ = portfolio({"nolte/a": (None, [], None), "nolte/b": NOTHING_READ}, *args)

    assert status == 0
    assert commands(err, "error") == []
    assert len(commands(err, "warning")) == 1
    assert "| no-settings |" in out


def test_the_floor_message_carries_no_repository_value():
    results = [
        {"repo": f"nolte/{MARKER_538}", "branch": MARKER_538, "status": "unparsable", "notes": []},
        {"repo": f"nolte/{MARKER_538}2", "branch": MARKER_538, "status": "unreadable", "notes": [],
         "settings_refused": True},
    ]
    status, messages = audit.verdict(results, exit_zero=True)

    assert status == 1
    assert messages[-1] == floor(2)
    assert not any(leaks_538(m) for m in messages)


def test_the_exit_zero_help_names_what_still_fails(capsys, monkeypatch):
    monkeypatch.setattr("sys.argv", ["audit", "--help"])
    with pytest.raises(SystemExit):
        audit.main()
    text = " ".join(capsys.readouterr().out.split())
    assert "refused, not found or unparsable" in text


# --- the review of #539: the read faults left over ------------------------------

@pytest.mark.parametrize("fault", [
    lambda: __import__("ssl").SSLError(MARKER_538),
    lambda: __import__("ssl").SSLEOFError(MARKER_538),
    lambda: OSError(113, MARKER_538),
], ids=["ssl-error", "ssl-eof", "no-route-to-host"])
@pytest.mark.parametrize("where", ["open", "read"])
def test_an_os_error_ends_the_run_as_a_request_that_did_not_answer(monkeypatch, fault, where):
    def urlopen(req, timeout=None):
        if where == "open":
            raise fault()
        return FailingBody(fault())

    monkeypatch.setattr(audit.urllib.request, "urlopen", urlopen)
    with pytest.raises(SystemExit) as caught:
        audit.api("repos/nolte/example/contents/x", "t")

    assert caught.value.code == REQUEST_FAILED
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert not leaks_538(caught.value)


@pytest.mark.parametrize("code", [400, 409, 500, 502, 503])
def test_an_unexpected_status_ends_the_run_with_its_code_only(monkeypatch, code):
    def urlopen(req, timeout=None):
        raise audit.urllib.error.HTTPError(req.full_url, code, MARKER_538, email.message.Message(),
                                           io.BytesIO(MARKER_538.encode()))

    monkeypatch.setattr(audit.urllib.request, "urlopen", urlopen)
    with pytest.raises(SystemExit) as caught:
        audit.api(f"repos/nolte/{MARKER_538}/contents/x", "t")

    assert caught.value.code == UNEXPECTED_STATUS.format(code)
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert not leaks_538(caught.value)


def test_the_http_error_paths_keep_their_own_ends(monkeypatch):
    """HTTPError is an OSError too: its branch stays first."""
    monkeypatch.setattr(audit.urllib.request, "urlopen", refuse(404))
    assert audit.api("x", "t") is None
    monkeypatch.setattr(audit.urllib.request, "urlopen", refuse(403, x_ratelimit_remaining="4999"))
    with pytest.raises(audit.Forbidden):
        audit.api("x", "t")
    monkeypatch.setattr(audit.urllib.request, "urlopen", refuse(429))
    with pytest.raises(SystemExit, match=r"^::error::the API rate limit was hit\. "):
        audit.api("x", "t")
    monkeypatch.setattr(audit.urllib.request, "urlopen", refuse(401))
    with pytest.raises(SystemExit, match=r"^::error::the token was rejected \(401\)"):
        audit.api("x", "t")


@pytest.mark.parametrize("args", [(), ("--exit-zero",)], ids=["default", "exit-zero"])
def test_a_plain_403_on_the_listing_ends_the_run(monkeypatch, capsys, args):
    monkeypatch.setattr(audit.urllib.request, "urlopen", wire({
        LISTING_ROUTE: http_error(403, MARKER_538.encode(), x_ratelimit_remaining="4999")}))
    monkeypatch.setenv("GH_TOKEN", "t")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr("sys.argv", ["audit", *args])
    with pytest.raises(SystemExit) as caught:
        audit.main()

    assert caught.value.code == LISTING_FORBIDDEN
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert capsys.readouterr().out == ""


def test_a_path_that_is_not_a_url_is_not_reported_as_a_timeout(monkeypatch):
    """The real urlopen: http.client refuses the path before it connects, quoting it."""
    def no_connection(*args, **kwargs):
        raise AssertionError("a connection was attempted")

    monkeypatch.setattr(audit.urllib.request.socket, "create_connection", no_connection)
    with pytest.raises(SystemExit) as caught:
        audit.api(f"repos/nolte/a/branches/a {MARKER_538}/protection", "t")

    assert caught.value.code == INVALID_URL
    assert caught.value.__cause__ is None and caught.value.__suppress_context__
    assert not leaks_538(caught.value)


# --- the read faults #538/#539 left open (#549) ---------------------------------

def run_wired(monkeypatch, capsys, routes, *args):
    """main() over wire(routes); returns (exit, stdout, stderr)."""
    monkeypatch.setattr(audit.urllib.request, "urlopen", wire(routes))
    monkeypatch.setenv("GH_TOKEN", "t")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    monkeypatch.setattr("sys.argv", ["audit", *args])
    status = audit.main()
    out, err = capsys.readouterr()
    return status, out, err


def test_every_549_row_is_in_the_guard():
    """The acceptance criterion of #549: each handled item has its rows in READ_FAULTS."""
    for row in (
        "rules-a-rule-a-string", "protection-a-list", "protection-enforce-admins-a-string",  # item 1
        "settings-nested-too-deeply",  # item 2
        "commons-404", "commons-a-comment",  # item 3
        "settings-over-1-mb", "settings-empty", "settings-json-null",  # item 4
        "settings-404-repository-404",  # item 5
        "settings-checks-nothing-enforced",  # item 6
        "rules-exactly-full-at-the-cap", "listing-exactly-full-at-the-cap",  # item 7
    ):
        assert row in READ_FAULTS, row


def test_every_578_row_is_in_the_guard():
    """The acceptance criterion of #578: a falsy non-list `branches` and an empty `full_name` have their rows."""
    for row in (
        "settings-shape-branches-an-empty-mapping", "settings-shape-branches-zero",
        "settings-shape-branches-an-empty-string", "settings-shape-branches-false",
        "commons-shape-branches-an-empty-mapping", "commons-shape-branches-zero",
        "settings-shape-protection-zero", "settings-shape-protection-an-empty-string",
        "settings-shape-protection-false", "settings-shape-protection-an-empty-list",
        "commons-shape-protection-zero", "commons-shape-protection-an-empty-list",
        "settings-shape-name-a-float", "settings-shape-name-a-number", "settings-shape-name-true",
        "settings-shape-name-an-empty-string", "commons-shape-name-a-float",
        "listing-a-full-name-empty",
    ):
        assert row in READ_FAULTS, row


@pytest.mark.parametrize("branches", [{}, 0, "", False, "develop", {"develop": {}}],
                         ids=["an-empty-mapping", "zero", "an-empty-string", "false", "a-string", "a-mapping"])
def test_a_non_list_branches_is_not_a_settings_mapping(branches):
    """#578: read with `or []`, a falsy one declared nothing and the repository ended `ok`."""
    assert not audit.is_settings_mapping({"branches": branches}, BRANCH)
    assert not audit.is_settings_mapping({"_extends": "x", "branches": branches}, BRANCH)


@pytest.mark.parametrize("protection", [0, "", False, [], "x"],
                         ids=["zero", "an-empty-string", "false", "an-empty-list", "a-string"])
def test_a_non_mapping_protection_is_not_a_settings_mapping(protection):
    """#578: read with `or {}`, a falsy one declared no protection and the guard passed."""
    assert not audit.is_settings_mapping({"branches": [{"name": BRANCH, "protection": protection}]}, BRANCH)


@pytest.mark.parametrize("name", [1.0, 5, True, ""], ids=["a-float", "a-number", "true", "an-empty-string"])
def test_a_name_not_a_branch_name_is_not_a_settings_mapping(name):
    """#578: compared with `!=`, `name: 1.0` never matched "1.0" and its contexts vanished."""
    assert not audit.is_settings_mapping({"branches": [{"name": name}]}, BRANCH)
    assert not audit.is_settings_mapping({"branches": [{"name": BRANCH}, {"name": name}]}, BRANCH)


def test_an_absent_or_null_name_still_names_nothing():
    """#578 refuses a name that isn't a string; absent and null keep naming no branch."""
    assert audit.is_settings_mapping({"branches": [{"protection": None}, {"name": None}]}, BRANCH)


@pytest.mark.parametrize("entry", [{"name": BRANCH}, {"name": BRANCH, "protection": None},
                                   {"name": BRANCH, "protection": {}}],
                         ids=["absent", "null", "an-empty-mapping"])
def test_an_absent_or_null_protection_still_declares_nothing(entry):
    """#578 refuses a non-mapping `protection`; absent and null keep meaning "no protection"."""
    assert audit.is_settings_mapping({"branches": [entry]}, BRANCH)


@pytest.mark.parametrize("settings", [{}, {"branches": None}, {"branches": []}, {"_extends": "x", "branches": None}],
                         ids=["absent", "null", "an-empty-list", "extends-null"])
def test_an_absent_or_null_branches_still_declares_nothing(settings):
    """#578 refuses a non-list `branches`; absent and null keep meaning "nothing declared"."""
    assert audit.is_settings_mapping(settings, BRANCH)


@pytest.mark.parametrize("item, readable", [
    ({"full_name": "nolte/a", "archived": False, "fork": False}, True),
    ({"full_name": "", "archived": False, "fork": False}, False),
    ({"full_name": None, "archived": False, "fork": False}, False),
    ("nolte/a", False),
], ids=["a-name", "an-empty-name", "a-null-name", "a-string"])
def test_a_listing_entry_has_a_full_name(item, readable):
    """#578: an empty `full_name` passed as a string and was audited as a repository named ""."""
    assert audit.is_listing_entry(item) is readable


def test_a_json_null_is_not_a_404(monkeypatch):
    """api() returned None for both, so "sent nothing" read as "there is nothing"."""
    monkeypatch.setattr(audit.urllib.request, "urlopen", lambda req, timeout=None: io.BytesIO(b"null"))
    assert audit.api("x", "t") is audit.NULL

    monkeypatch.setattr(audit.urllib.request, "urlopen", lambda req, timeout=None: http_error(404)(req))
    assert audit.api("x", "t") is None


@pytest.mark.parametrize("payload, raised", [
    ({"content": "", "encoding": "none", "size": 2000000}, "Undelivered"),
    ({"content": "", "encoding": "base64", "size": 12}, "Undelivered"),
    ({"content": "", "encoding": "base64", "size": 0}, "Empty"),
    ({"content": ""}, "Empty"),
    ({"content": "", "encoding": "none"}, "Undelivered"),
    ({"content": "", "size": True}, "Empty"),
    ({"content": base64.b64encode(b"# only a comment\n").decode()}, "Empty"),
    ({"content": base64.b64encode(b"null\n").decode()}, "Empty"),
], ids=["over-1-mb", "no-content-for-a-size", "empty", "empty-no-size", "encoding-none", "size-a-boolean",
        "a-comment", "yaml-null"])
def test_a_file_without_a_document_is_not_a_missing_file(monkeypatch, payload, raised):
    """read_yaml_file() returns None for a 404 only (#549)."""
    monkeypatch.setattr(audit, "api", lambda path, token: payload)

    with pytest.raises(getattr(audit, raised)) as caught:
        audit.read_yaml_file(REPO, ".github/settings.yml", "t")

    assert type(caught.value) is getattr(audit, raised)
    assert isinstance(caught.value, audit.Unparsable)
    assert caught.value.args == ()


@pytest.mark.parametrize("payload, line", [
    ({"content": "", "encoding": "none", "size": 2000000},
     "- the contents API sent no content for this repository's .github/settings.yml, as it does for a "
     "file over 1 MB, so what it declares is unknown"),
    ({"content": "", "encoding": "base64", "size": 0},
     "- this repository's .github/settings.yml is empty: it holds no settings mapping, so it declares "
     "nothing the audit can compare"),
], ids=["over-1-mb", "empty"])
def test_an_undelivered_or_empty_settings_file_says_which(monkeypatch, capsys, payload, line):
    status, out, _ = run_wired(monkeypatch, capsys, {SETTINGS_PATH: payload})

    assert status == 1
    assert "| `nolte/a` | `develop` | 0 | 0 | unparsable |" in out
    assert line in out
    assert "no .github/settings.yml" not in out


def test_a_repository_that_answers_404_is_unreadable_not_no_settings(monkeypatch, capsys):
    """GitHub answers 404, not 403, for a private repository outside the token's reach."""
    status, out, err = run_wired(monkeypatch, capsys, {
        r"^repos/nolte/b/contents/\.github/settings\.yml$": http_error(404),
        r"^repos/nolte/b$": http_error(404),
    }, "nolte/a", "nolte/b")

    assert status == 0, "unreadable is reported, not failed (#490), and nolte/a was read"
    assert "| `nolte/b` | `develop` | 0 | 0 | unreadable |" in out
    assert "it does not exist, or it is private and outside what the token reads" in out
    assert "| `nolte/a` | `develop` | 3 | 3 | ok |" in out
    assert len(commands(err, "warning")) == 1 and commands(err, "error") == []


def test_a_repository_without_a_settings_file_is_still_no_settings(monkeypatch, capsys):
    asked = []

    def repository(req):
        asked.append(req.full_url)
        return {"full_name": "nolte/a"}

    status, out, _ = run_wired(monkeypatch, capsys, {SETTINGS_PATH: http_error(404), REPOSITORY_ROUTE: repository})

    assert status == 0
    assert "| `nolte/a` | `develop` | 0 | 0 | no-settings |" in out
    assert "- no .github/settings.yml" in out
    assert asked == [f"{audit.API}/repos/nolte/a"]


def test_the_repository_is_only_asked_when_the_settings_file_is_missing(monkeypatch, capsys):
    status, _, _ = run_wired(monkeypatch, capsys, {REPOSITORY_ROUTE: lambda req: raise_(AssertionError("asked"))})

    assert status == 0


def test_checks_declare_contexts_as_contexts_do():
    """The branch-protection API takes either field; the audit read `contexts` only."""
    settings = {"branches": [{"name": BRANCH, "protection": {"required_status_checks": {
        "contexts": ["a", "b"],
        "checks": [{"context": "b", "app_id": 1}, {"context": "c"}],
    }}}]}

    assert audit.is_settings_mapping(settings, BRANCH)
    assert audit.declared_contexts(settings, {}, BRANCH) == ["a", "b", "c"]


def test_checks_in_the_commons_are_declared_for_an_extending_repository():
    commons = {"branches": [{"name": BRANCH, "protection": {"required_status_checks": {
        "checks": [{"context": "a"}]}}}]}

    assert audit.declared_contexts({"_extends": "x"}, commons, BRANCH) == ["a"]


def test_checks_in_a_classic_answer_count_as_enforced(stub):
    stub([], {"required_status_checks": {"checks": [
        {"context": c, "app_id": 15368} for c in DECLARES_THREE["branches"][0]["protection"][
            "required_status_checks"]["contexts"]]}})

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["status"] == "ok"
    assert len(result["classic"]) == 3


def test_a_rule_of_another_type_is_not_read_beyond_its_type(stub):
    """Only `required_status_checks` rules are held to a shape: others have other parameters, or none."""
    stub([{"type": "deletion"}, {"type": "pull_request", "parameters": "x"}, *ruleset_payload(*READ_ALL)], None)

    assert audit.audit_repo(REPO, BRANCH, {}, "t")["status"] == "ok"


def test_an_empty_context_name_enforces_nothing(stub):
    """In a ruleset rule and in a classic `checks` entry alike."""
    stub([{"type": "required_status_checks", "parameters": {"required_status_checks": [{"context": ""}]}}],
         {"required_status_checks": {"checks": [{"context": ""}]}})

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["ruleset"] == [] and result["classic"] == [] and result["live"] == []
    assert result["status"] == "drift"


# --- checks, duplicate contexts and the repository answer read alike (#563) -----

@pytest.mark.parametrize("checks", [
    {}, {"contexts": None}, {"checks": None}, {"contexts": []}, {"checks": []},
    {"contexts": [], "checks": []}, {"contexts": None, "checks": None},
], ids=str)
def test_a_key_without_a_value_or_an_empty_list_declares_nothing(checks):
    """Absent, null and `[]` are no fault: only another value in place of a list is."""
    settings = {"branches": [{"name": BRANCH, "protection": {"required_status_checks": checks}}]}

    assert audit.is_settings_mapping(settings, BRANCH)
    assert audit.declared_contexts(settings, {}, BRANCH) == []
    assert audit.is_protection_mapping({"required_status_checks": checks})


def test_an_empty_name_on_another_branch_is_not_a_fault_of_this_one():
    settings = {"branches": [{"name": "main", "protection": {"required_status_checks": {"contexts": [""]}}}]}

    assert audit.is_settings_mapping(settings, BRANCH)


def test_a_duplicate_context_is_counted_once(monkeypatch, capsys):
    """Declared and enforced, within one field and across both."""
    status, out, _ = run_wired(monkeypatch, capsys, {
        SETTINGS_PATH: b64(declares("{contexts: [a, a, b], checks: [{context: b}, {context: a, app_id: 1}]}")),
        PROTECTION_ROUTE: {"required_status_checks": {
            "contexts": ["a", "b", "b"], "checks": [{"context": "a", "app_id": 1}, {"context": "b", "app_id": None}]}},
    })

    assert status == 0
    assert "| `nolte/a` | `develop` | 2 | 2 | ok |" in out


@pytest.mark.parametrize("checks", [{"contexts": [""]}, {"checks": [{"context": ""}]}], ids=["contexts", "checks"])
def test_an_empty_live_context_is_left_out_of_either_field(stub, checks):
    """As in a ruleset rule: it counted as enforced under `contexts` only."""
    stub([], {"required_status_checks": checks})

    result = audit.audit_repo(REPO, BRANCH, {}, "t")

    assert result["classic"] == [] and result["live"] == []
    assert result["status"] == "drift"


@pytest.mark.parametrize("checks", [{"contexts": [""]}, {"checks": [{"context": ""}]}], ids=["contexts", "checks"])
def test_an_empty_declared_name_stays_visible_to_the_trigger_guard(checks):
    """required_check_triggers.py reads declared_contexts() without
    is_settings_mapping(): left out here, it would go unreported there."""
    settings = {"branches": [{"name": BRANCH, "protection": {"required_status_checks": checks}}]}

    assert audit.declared_contexts(settings, {}, BRANCH) == [""]
