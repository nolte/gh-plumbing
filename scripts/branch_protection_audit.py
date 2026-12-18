#!/usr/bin/env python3
"""Compare declared branch protection against what GitHub actually enforces.

Branch protection declared in `.github/settings.yml` is frequently not applied.
The declaration looks correct, the Probot Settings App reports nothing, and the
protection is absent. Nobody notices until a merge that should have been
blocked goes through -- see issue #387.

The defining property of that fault is invisibility: no error, no log, no
failed check. This script makes it visible, and fails when declared protection
is missing so a scheduled run cannot pass silently.

It reports *per declared context* rather than diffing sets, because the
interesting case in practice is partial application.

Enforcement comes from TWO independent mechanisms and the union of both is what
actually gates a merge:

  * classic branch protection, which the Probot Settings App writes from
    `.github/settings.yml`  -> /branches/{branch}/protection
  * repository and organisation rulesets, which it does not touch
    -> /rules/branches/{branch}

Reading only the first is how the initial version of this script reported
`docs / MkDocs Build` as unenforced on `gh-plumbing` when a ruleset had been
enforcing it all along.

Reads only. Classic branch protection needs `administration: read`; contents and
rulesets don't. The portfolio App holds no administration permission on purpose,
so with its token the classic half stays unknown. Repositories it cannot read
are reported as `unreadable` rather than skipped, since an unreadable repository
is indistinguishable from an unprotected one otherwise -- but reported, with a
warning, not failed (#490): the run fails on `drift`, `unprotected` and
`unparsable` (a `.github/settings.yml` that is not valid YAML, #537, not a
settings mapping, #538, or empty or not delivered, #549), and when no
repository's `.github/settings.yml` was read, because the token was refused it,
the repository answers not found, or the file doesn't parse (#539, #549).
"""

from __future__ import annotations

import argparse
import base64
import http.client
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"
# Seconds a request may take to connect, and then between reads of its answer.
# Without it a request that hangs kept the audit running until the job
# timeout, with no report written (#539).
REQUEST_TIMEOUT = 30
COMMONS_REPO = "nolte/gh-plumbing"
COMMONS_PATH = ".github/commons-settings.yml"

# The step summary is Markdown that GitHub renders (#506). Repository names,
# branch names, context names and `_extends` values are repository content or
# API responses, so the summary writes each one encoded, then wrapped: a
# control character becomes a question mark and an ASCII punctuation
# character its numeric HTML entity (`@` also gets an empty comment after it,
# so no e-mail autolink forms), inside <code> (md_code) or <pre> (md_pre). The same helpers as
# scripts/workflow_command_masking.py's PY_MD, which a test holds this copy to.
def md_enc(value):
    return re.sub(r"[\x21-\x2f\x3a-\x40\x5b-\x60\x7b-\x7e]",
                  lambda m: "&#64;<!-- -->" if m.group() == "@" else f"&#{ord(m.group())};",
                  re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", "?", str(value)))


def md_code(value):
    return f"<code>{md_enc(value)}</code>"


def md_pre(value):
    lines = str(value).replace("\r\n", "\n").split("\n")
    return "<pre>" + "\n".join(md_enc(line) for line in lines) + "\n</pre>"


def log_text(value) -> str:
    """A value for the plain report, which is printed to the job log.

    A line break in a context name or `_extends` value would start a new log
    line, and a log line that starts with `::` is a workflow command. Control
    characters become a question mark, as in md_enc(). `##[` -- the runner's
    older command syntax, read anywhere in a line -- becomes `#?[`, as in
    scripts/checkout_credentials.py. Nothing else changes.
    """
    return re.sub(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]", "?", str(value)).replace("##[", "#?[")


class Note(str):
    """A detail line: the str is the plain text, `markdown` the same line for the step summary."""

    markdown: str


def note(template: str, *values) -> Note:
    """A Note whose `{}` slots take values: as given in the text, md_code() in the Markdown.

    A slot written as `` `{}` `` is a code span in the text; in the Markdown
    the backticks go, since md_code() already wraps the value.
    """
    pieces = template.split("{}")
    assert len(pieces) == len(values) + 1, template
    plain, markdown = pieces[0], pieces[0]
    for i, value in enumerate(values):
        quoted = pieces[i].endswith("`") and pieces[i + 1].startswith("`")
        plain += log_text(value) + pieces[i + 1]
        markdown = (markdown[:-1] if quoted else markdown) + md_code(value) \
            + (pieces[i + 1][1:] if quoted else pieces[i + 1])
    result = Note(plain)
    result.markdown = markdown
    return result


class Forbidden(Exception):
    """The token may not read this resource.

    `read` holds what earlier pages of a paginated read returned before the
    refusal (see api_list); empty for a single read.
    """

    def __init__(self, path: str, read=None):
        super().__init__(path)
        self.read = list(read or [])


class Unparsable(Exception):
    """A YAML file that could not be decoded or safe_load() could not turn into data.

    Carries nothing: PyYAML's messages quote the file, which is another
    repository's content and would bypass log_text() and md_code().
    """


class Undelivered(Unparsable):
    """A file the contents API names but sends no content for (#549).

    For a file over 1 MB it answers `content: ""` and `encoding: "none"`.
    Decoded, that is an empty file, which declares nothing. An answer that
    is JSON `null` is no content either.
    """


class Empty(Unparsable):
    """A file that was read and holds no document: empty, comments only, or `null` (#549)."""


# What api() returns for a body that is JSON `null`. Not None, which is a 404:
# "the API sent nothing" and "there is nothing" are different answers (#549).
# No endpoint the audit reads answers null, so every caller treats it as a
# malformed answer; it is no mapping, no list and has no `content`.
NULL = object()


def is_rate_limited(exc: urllib.error.HTTPError) -> bool:
    """Whether a 403 is a rate limit rather than a permission gap.

    The primary limit says so in its headers (`x-ratelimit-remaining: 0` or a
    `retry-after`). A secondary limit may carry neither -- remaining stays
    above zero -- and only says "rate limit" in its body, so the body is read
    (once) as well. A body that can't be read counts as no evidence.
    """
    headers = exc.headers or {}
    if headers.get("x-ratelimit-remaining") == "0" or headers.get("retry-after") is not None:
        return True
    try:
        body = exc.read() or b""
    except Exception:  # an unreadable body is no evidence either way
        return False
    return "rate limit" in body.decode("utf-8", errors="replace").lower()


def api(path: str, token: str):
    """GET a JSON endpoint.

    Returns None on 404. Raises Forbidden on 403 so a permission gap is never
    mistaken for an absent protection rule -- with a token that cannot read
    administration, every repository would otherwise look unprotected, which is
    the most dangerous possible false negative for this script. A rate limit
    ends the run instead: every 429, and a 403 that is_rate_limited() says is
    one. So does a request that times out or loses its connection, and an
    answer that isn't JSON (#539) or is nested too deeply to decode (#549);
    there is no retry. A body that is JSON `null` returns NULL, not None.
    """
    req = urllib.request.Request(
        f"{API}/{path}",
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "gh-plumbing-branch-protection-audit",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT) as resp:
            body = resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        if exc.code == 429 or (exc.code == 403 and is_rate_limited(exc)):
            # A rate limit is not a permission gap. Read as Forbidden, it made
            # every later repository `unreadable` -- a warning, not a failure
            # (#490) -- so a run cut short by the limit ended green. The
            # message stays fixed: the response body is never echoed.
            raise SystemExit(
                "::error::the API rate limit was hit. An audit that stopped "
                "reading part-way must fail loudly, not report the rest of the "
                "portfolio as unreadable."
            ) from exc
        if exc.code == 403:
            raise Forbidden(path) from exc
        if exc.code == 401:
            raise SystemExit(
                "::error::the token was rejected (401). A scheduled audit that "
                "cannot authenticate must fail loudly, not report an empty "
                "portfolio as healthy."
            )
        # Any other status: the reason phrase is the server's text, so only
        # the numeric code goes into the message.
        raise SystemExit(
            f"::error::the API answered with an unexpected status ({int(exc.code)}). "
            "An audit that cannot read an answer must fail loudly, not guess "
            "what it said."
        ) from None
    # Before HTTPException, its base: the path was never sent. Its message
    # quotes the path, which carries repository and branch names.
    except http.client.InvalidURL:
        raise SystemExit(
            "::error::a request path is not a valid URL, so the request was not "
            "sent. An audit that cannot address what it reads must fail loudly, "
            "not guess what it meant."
        ) from None
    # After HTTPError, which is an OSError too: a refusal is an answer, these
    # are none. OSError covers socket.timeout, URLError, a lost or refused
    # connection and ssl.SSLError; http.client's exceptions a connection lost
    # while the body is read. Their messages may name the host or quote the
    # answer: fixed text.
    except (OSError, http.client.HTTPException):
        raise SystemExit(
            "::error::an API request timed out or lost its connection. An audit "
            "that cannot finish its reads must fail loudly, not hang or report "
            "what it read as the portfolio."
        ) from None
    try:
        data = json.loads(body)
    # JSONDecodeError and UnicodeDecodeError are ValueErrors; JSONDecodeError
    # holds the body.
    except ValueError:
        raise SystemExit(
            "::error::an API response is not JSON. An audit that cannot parse "
            "the answer must fail loudly, not guess what it said."
        ) from None
    # Not a ValueError: the decoder gives up on nesting deeper than the
    # interpreter's stack allows (#549).
    except RecursionError:
        raise SystemExit(NESTED_TOO_DEEPLY) from None
    return NULL if data is None else data


PER_PAGE = 100
# Well above any real list in the portfolio: 10,000 items.
MAX_PAGES = 100
# Both list reads stop with it. The message stays fixed: no path, owner or
# page content in it.
PAGE_CAP = (
    "::error::a list read did not end within the page cap. An audit that "
    "cannot read a list to its end must fail loudly, not treat what it read "
    "as the whole list."
)
# An answer nested deeper than the JSON decoder can follow (#549). Fixed: the
# decoder's message names how far it got.
NESTED_TOO_DEEPLY = (
    "::error::an API response is nested too deeply to decode. An audit that "
    "cannot parse the answer must fail loudly, not guess what it said."
)
# A rule that isn't a mapping, or a `required_status_checks` rule whose
# parameters don't hold a list of mappings with a string `context` (#549).
# Fixed: the rule is the API's and carries context names.
RULES_UNREADABLE = (
    "::error::a ruleset read returned a rule the audit cannot read. An audit "
    "that cannot parse the answer must fail loudly, not count it as no rules."
)
# A classic-protection answer of another shape than is_protection_mapping()
# describes (#549). Fixed for the same reason.
PROTECTION_UNREADABLE = (
    "::error::a classic branch protection read returned something the audit "
    "cannot read. An audit that cannot parse the answer must fail loudly, not "
    "guess what is enforced."
)
# The answer to the question "does this repository exist for the token?"
# that is neither a 404, a 403 nor what is_repository() accepts (#549).
REPOSITORY_UNREADABLE = (
    "::error::a repository read returned something other than a repository. "
    "An audit that cannot parse the answer must fail loudly, not guess "
    "whether the repository can be read."
)
# No commons file (404), one that holds no document, or one the contents API
# sent no content for (#549). Tolerated before: every repository that only
# extends the commons was then audited against nothing and reported `ok`.
COMMONS_MISSING = (
    "::error::the commons settings file is missing, empty or was not "
    "delivered. An audit that cannot read what repositories extend must fail "
    "loudly, not audit them against nothing."
)
# A listing page that isn't a list of repositories (#538). Fixed too: the
# body is the API's, and the elements carry repository names.
LISTING_UNREADABLE = (
    "::error::the repository listing is not a list of repositories. An audit "
    "that cannot read the listing must fail loudly, not audit part of the "
    "portfolio as all of it."
)
# A 404 on the owner's listing (#539): read as "no repositories", it reported
# an empty portfolio as healthy. api() returns None for a 404 and NULL for a
# JSON null; main() ends both the same way, so the message names both.
LISTING_MISSING = (
    "::error::the owner's repository listing answered nothing: not found "
    "(404), or null. An audit that cannot list the portfolio must fail "
    "loudly, not report an empty portfolio as healthy."
)
# A plain 403 on the owner's listing: Forbidden elsewhere is a status, here
# there is no repository yet to give it to.
LISTING_FORBIDDEN = (
    "::error::the token may not read the owner's repository listing. An audit "
    "that cannot list the portfolio must fail loudly, not report an empty "
    "portfolio as healthy."
)


def is_listing_entry(item) -> bool:
    """A listing element main() can read: a mapping with a string `full_name`, `archived` and `fork`.

    The `full_name` not empty: no repository is named "", and auditing one
    under that name reads nothing the listing meant (#578).
    """
    full_name = item.get("full_name") if isinstance(item, dict) else None
    return (isinstance(full_name, str) and full_name != ""
            and "archived" in item and "fork" in item)


def is_repository(answer) -> bool:
    """Whether the answer to `GET /repos/{owner}/{repo}` is a repository.

    A mapping whose `full_name` reads `owner/name` (#563). The name isn't
    compared with the one asked for: GitHub redirects a renamed or transferred
    repository to where it is now, the settings read before this one followed
    the same redirect, and names ignore case. A repository answering under
    another name is still the one whose settings file is missing.
    """
    if not isinstance(answer, dict):
        return False
    name = answer.get("full_name")
    return isinstance(name, str) and re.fullmatch(r"[^/\s]+/[^/\s]+", name) is not None


def api_list(path: str, token: str) -> list:
    """GET every page of a list endpoint, `PER_PAGE` items at a time.

    A single GET returns the first page only, so items beyond it were never
    seen -- a `required_status_checks` rule there was reported as missing
    enforcement. Pages are read until one comes back short or empty, as the
    repository listing in main() does. A 404 ends the list (on the first page
    it means "nothing here", as with api()). A 403 on any page raises
    Forbidden carrying the items the earlier pages returned. Any other body
    that isn't a list ends the run: read as "no rules", it would report
    enforcement as missing on evidence the audit never had. A list still
    going after `MAX_PAGES` full pages ends the run too: read as the whole
    list, the part read would be reported as all the rules. Whether it is
    still going is read, not assumed: after `MAX_PAGES` full pages one page
    more is asked for, and only an item on it ends the run (#549).

    A 404 or 403 reads the same on every page, the one after the cap included
    (#563). Neither can turn a verdict to `ok`: rules only add enforcement,
    so a list cut short reports too little of it, never too much. At worst it
    ends in a `drift` that isn't one, which is red and gets looked at. The
    repository listing ends the run there instead, because a listing cut short
    leaves repositories out of the report, which nobody would see.
    """
    items: list = []
    separator = "&" if "?" in path else "?"
    page = 1
    while True:
        try:
            batch = api(f"{path}{separator}per_page={PER_PAGE}&page={page}", token)
        except Forbidden as exc:
            raise Forbidden(path, items) from exc
        if batch is None:
            return items
        if not isinstance(batch, list):
            # The path carries the repository and branch names, which are
            # input text: the message stays fixed.
            raise SystemExit(
                "::error::a ruleset read returned something other than a list. "
                "An audit that cannot parse the answer must fail loudly, not "
                "count it as no rules."
            )
        if not batch:
            return items
        if page > MAX_PAGES:
            raise SystemExit(PAGE_CAP)
        items += batch
        if len(batch) < PER_PAGE:
            return items
        page += 1


def read_yaml_file(repo: str, path: str, token: str):
    """Fetch and parse a YAML file from a repository's default branch.

    Returns None when there is no such file (404), and only then. Raises
    Unparsable when the payload doesn't decode to UTF-8 text, or safe_load()
    fails on that text; Undelivered when the API sent no content for a file
    that has some; Empty when the file holds no document.
    """
    payload = api(f"repos/{repo}/contents/{path}", token)
    if payload is None:
        return None
    import yaml  # imported late so --help works without the dependency

    # `content: ""` is an empty file only where the API says the file is
    # empty. For a file over 1 MB it sends the same with `encoding: "none"`
    # and the real size (#549).
    if payload is NULL:
        raise Undelivered()
    if isinstance(payload, dict) and payload.get("content") == "":
        size = payload.get("size")
        if payload.get("encoding") == "none" or (
                isinstance(size, int) and not isinstance(size, bool) and size > 0):
            raise Undelivered()
    failed = empty = False
    try:
        text = base64.b64decode(payload["content"]).decode()
    # KeyError: no `content`; TypeError: `content` null, or the payload a
    # list (a directory) or NULL; ValueError: binascii.Error (invalid
    # base64), a non-ASCII `content`, and UnicodeDecodeError -- whose message
    # quotes bytes of the file (#538).
    except (KeyError, TypeError, ValueError):
        failed = True
    if not failed:
        try:
            document = yaml.safe_load(text)
        # Not yaml.YAMLError alone: the constructors raise ValueError (`!!int`, a
        # bad date), KeyError (`!!bool`) and RecursionError (deep nesting), and
        # their messages quote the file just the same.
        except Exception:
            failed = True
        else:
            if document is not None:
                return document
            empty = True
    # Raised outside the handlers, so not even __context__ holds the error.
    if empty:
        raise Empty()
    raise Unparsable() from None


def status_check_contexts(checks) -> list:
    """The contexts a `required_status_checks` mapping names, declared or live.

    The branch-protection API takes and answers them in two fields: `contexts`,
    a list of names, and `checks`, a list of mappings with a `context` (and an
    `app_id`). Read from `contexts` alone, a declaration written with `checks`
    declared nothing and the repository ended `ok` (#549).

    In order, each once: a context named twice, or in both fields as GitHub
    answers it, is one check to pass. An empty name is returned from either
    field, so a caller can refuse it or leave it out (#563).
    """
    names = list(checks.get("contexts") or [])
    names += [check["context"] for check in checks.get("checks") or []]
    return list(dict.fromkeys(names))


def is_status_checks_mapping(checks) -> bool:
    """Whether status_check_contexts() can read `checks`.

    A mapping whose `contexts`, if any, is a list of strings and whose
    `checks`, if any, is a list of mappings with a string `context`. Absent
    and null (a YAML key without a value) name nothing; any other value that
    isn't a list, `0`, `{}`, `""` and `false` included, is a fault (#563).
    """
    if not isinstance(checks, dict):
        return False
    contexts = checks.get("contexts")
    if contexts is None:
        contexts = []
    if not isinstance(contexts, list) or not all(isinstance(c, str) for c in contexts):
        return False
    entries = checks.get("checks")
    if entries is None:
        entries = []
    return isinstance(entries, list) and all(
        isinstance(e, dict) and isinstance(e.get("context"), str) for e in entries)


def is_protection_mapping(protection) -> bool:
    """Whether a classic-protection answer has the shape audit_repo() reads (#549).

    A mapping; its `required_status_checks` null, absent or what
    is_status_checks_mapping() accepts; its `enforce_admins` null, absent or
    a mapping. Anything else made audit_repo() raise, or read a string as a
    list of one-letter contexts.
    """
    if not isinstance(protection, dict):
        return False
    checks = protection.get("required_status_checks")
    if checks is not None and not is_status_checks_mapping(checks):
        return False
    admins = protection.get("enforce_admins")
    return admins is None or isinstance(admins, dict)


def ruleset_contexts(rules) -> list:
    """The contexts the `required_status_checks` rules in `rules` enforce, sorted.

    Ends the run on a rule that isn't a mapping, and on a
    `required_status_checks` rule whose parameters aren't a mapping holding a
    list of mappings, each with a string `context` (#549). Rules of another
    type are not read beyond their type.
    """
    found = set()
    for rule in rules:
        if not isinstance(rule, dict):
            raise SystemExit(RULES_UNREADABLE)
        if rule.get("type") != "required_status_checks":
            continue
        parameters = rule.get("parameters")
        checks = parameters.get("required_status_checks") if isinstance(parameters, dict) else None
        if not isinstance(checks, list) or not all(
                isinstance(c, dict) and isinstance(c.get("context"), str) for c in checks):
            raise SystemExit(RULES_UNREADABLE)
        found.update(c["context"] for c in checks if c["context"])
    return sorted(found)


def declared_contexts(settings, commons, branch: str):
    """Resolve the contexts a repository declares for one branch.

    A per-repo entry wins over the commons entry of the same name. That is the
    behaviour the hosted Probot Settings App shows; its current source
    concatenates `_extends` arrays instead (#442). Both readings agree as long
    as the commons and the repository don't declare the same branch, which is
    why the commons no longer declare `develop`.
    """
    def contexts_from(doc):
        if not isinstance(doc, dict):
            return None
        for entry in doc.get("branches") or []:
            if entry.get("name") != branch:
                continue
            checks = (entry.get("protection") or {}).get("required_status_checks")
            if checks is None:
                continue
            return status_check_contexts(checks)
        return None

    own = contexts_from(settings)
    if own is not None:
        return own
    # Only fall through to the commons when the repository extends them.
    if settings and settings.get("_extends"):
        return contexts_from(commons) or []
    return []


# The fields GitHub's "Update branch protection" endpoint requires (each may be
# null, none may be absent). The Settings App PUTs a branch entry as it stands,
# so an entry missing one is rejected with 422 and nothing in it applies.
REQUIRED_PROTECTION_FIELDS = (
    "required_status_checks",
    "enforce_admins",
    "required_pull_request_reviews",
    "restrictions",
)


def _entry(doc, branch: str):
    """The `branches:` entry named `branch` in `doc`, or None."""
    if not isinstance(doc, dict):
        return None
    for entry in doc.get("branches") or []:
        if isinstance(entry, dict) and entry.get("name") == branch:
            return entry
    return None


def is_settings_mapping(doc, branch: str) -> bool:
    """Whether `doc` has the shape the reads of a declaration assume for `branch`.

    A mapping; its `branches` a list of mappings; in the entry named `branch`
    a mapping `protection`, whose `required_status_checks` is a mapping with
    a list of strings as `contexts` and a list of mappings with a string
    `context` as `checks` (#549), no name empty: no check reports under an
    empty name, so it declares nothing that can be enforced (#563). Each may
    be absent, and null or empty where the reads allow it. Anything else made
    declared_contexts(), entry_findings() or audit_repo() raise, or read a
    string as a list of one-letter contexts (#538). Absent and null
    `branches` declare nothing; any other value that isn't a list, `0`, `{}`,
    `""` and `false` included, is a fault: read with `or []`, they declared
    nothing too (#578). The same holds for `protection`: absent and null
    declare no protection, any other value that isn't a mapping, `0`, `""`,
    `false` and `[]` included, is a fault (#578). And for every entry's
    `name`: absent and null name no branch; anything but a string, `1.0`,
    `5` and `true` included, names one no read finds, since `1.0` is not
    "1.0", and an empty one names no branch at all (#578).
    """
    if not isinstance(doc, dict):
        return False
    entries = doc.get("branches")
    if entries is None:
        entries = []
    if not isinstance(entries, list) or not all(isinstance(e, dict) for e in entries):
        return False
    names = [e.get("name") for e in entries]
    if not all(n is None or (isinstance(n, str) and n != "") for n in names):
        return False
    for entry in entries:
        if entry.get("name") != branch:
            continue
        protection = entry.get("protection")
        if protection is None:
            continue
        if not isinstance(protection, dict):
            return False
        checks = protection.get("required_status_checks")
        if checks is None:
            continue
        if not is_status_checks_mapping(checks) or "" in status_check_contexts(checks):
            return False
    return True


def entry_findings(settings, commons, branch: str) -> list[Note]:
    """Declaration faults that make a branch entry apply nothing, or race (#442).

    Both are silent: the Settings App reports neither, and the live protection
    simply stops following the declaration.
    """
    findings = []
    own = _entry(settings, branch)
    protection = (own or {}).get("protection")
    if isinstance(protection, dict):
        absent = [f for f in REQUIRED_PROTECTION_FIELDS if f not in protection]
        if absent:
            # The field names are this script's own constants: kept as code spans.
            findings.append(note(
                "the `{}` entry omits " + ", ".join(f"`{f}`" for f in absent) + "; "
                "the branch-protection API requires every one of them, so the "
                "Settings App update for this branch fails and later changes to "
                "it stop applying (#442)", branch,
            ))
    if own is not None and settings.get("_extends") and _entry(commons, branch) is not None:
        findings.append(note(
            "both this repository and the commons declare `{}`; the "
            "Settings App source concatenates `_extends` arrays, so the two "
            "entries can be applied in parallel and the last write wins (#442)", branch,
        ))
    return findings


def audit_repo(repo: str, branch: str, commons, token: str) -> dict:
    result = {"repo": repo, "branch": branch, "notes": []}

    try:
        settings = read_yaml_file(repo, ".github/settings.yml", token)
    except Forbidden:
        result["status"] = "unreadable"
        # Not rendered: verdict() needs to tell "nothing at all was read" from
        # "the classic half was refused", which share the status.
        result["settings_refused"] = True
        result["notes"].append(note("the token may not read this repository's contents"))
        return result
    except Undelivered:
        result["status"] = "unparsable"
        result["notes"].append(note(
            "the contents API sent no content for this repository's "
            ".github/settings.yml, as it does for a file over 1 MB, so what "
            "it declares is unknown"
        ))
        return result
    except Empty:
        result["status"] = "unparsable"
        result["notes"].append(note(
            "this repository's .github/settings.yml is empty: it holds no "
            "settings mapping, so it declares nothing the audit can compare"
        ))
        return result
    except Unparsable:
        result["status"] = "unparsable"
        result["notes"].append(note(
            "this repository's .github/settings.yml does not parse as YAML, "
            "so what it declares is unknown"
        ))
        return result
    if settings is None:
        # A 404 on the file says "no such file" for a repository the token
        # reads, and "no such repository" for a private one outside its
        # reach: GitHub hides those behind a 404, not a 403. The repository
        # itself answers which (#549).
        try:
            repository = api(f"repos/{repo}", token)
        except Forbidden:
            repository = None
        if repository is None:
            result["status"] = "unreadable"
            result["settings_refused"] = True
            result["notes"].append(note(
                "the repository answers not found (404) or refuses the read: "
                "it does not exist, or it is private and outside what the "
                "token reads, so whether it has a .github/settings.yml is unknown"
            ))
            return result
        if not is_repository(repository):
            raise SystemExit(REPOSITORY_UNREADABLE)
        result["status"] = "no-settings"
        result["notes"].append(note("no .github/settings.yml"))
        return result
    if not is_settings_mapping(settings, branch):
        result["status"] = "unparsable"
        result["notes"].append(note(
            "this repository's .github/settings.yml parses, but not as a "
            "settings mapping, so what it declares is unknown"
        ))
        return result

    result["extends"] = settings.get("_extends") or "(none)"
    declared = declared_contexts(settings, commons, branch)
    result["declared"] = declared
    result["notes"].extend(entry_findings(settings, commons, branch))

    # Read rulesets FIRST. A repository with no classic branch protection can
    # still be fully protected by one, so returning early on a 404 from the
    # protection endpoint would report it as unprotected -- the most dangerous
    # error an audit can make, because it sends someone to "fix" a repository
    # that is correctly configured. nolte/claude-home-assistant is exactly that
    # case, and the first version of this script got it wrong.
    try:
        rules = api_list(f"repos/{repo}/rules/branches/{branch}", token)
    except Forbidden as exc:
        # A rule read before the refusal does gate a merge; keep it (#421).
        rules = exc.read
        result["notes"].append(note(
            "the token may not read rulesets here; enforcement may be "
            "under-reported"
        ))
    ruleset_ctx = ruleset_contexts(rules)
    result["ruleset"] = ruleset_ctx

    try:
        protection = api(f"repos/{repo}/branches/{branch}/protection", token)
    except Forbidden:
        # The ruleset read above already succeeded, and a ruleset context gates
        # a merge whether or not classic protection can be read. Discarding it
        # here reported `Enforced 0` and `unreadable` for branches a ruleset was
        # actively protecting -- the audit contradicting its own detail lines
        # (#421). Keep what was read; report only what genuinely is unknown.
        #
        # None, not []: "could not be read" is a different fact from "read and
        # empty", and render() prints them differently.
        result["classic"] = None
        result["live"] = ruleset_ctx
        missing = [c for c in declared if c not in ruleset_ctx]
        result["missing"] = missing
        result["notes"].append(note(
            "the token may not read classic branch protection here; the ruleset "
            "read succeeded and its contexts are counted as enforced"
        ))
        if not missing:
            # Every declared context is already enforced by a ruleset. Classic
            # protection can only add to that, so the answer is complete even
            # though half of it is unreadable, and the audit must not fail.
            result["status"] = "ok"
            if declared:
                result["notes"].append(note(
                    "every declared context is enforced by a ruleset -- protected, "
                    "just not by the Settings App"
                ))
        else:
            # The gap may or may not be covered by the classic protection that
            # could not be read. That is unknown, and `drift` would assert
            # something stronger than the evidence supports.
            result["status"] = "unreadable"
            result["notes"].append(note(
                "no ruleset enforces: {} -- classic protection "
                "could not be read, so this is unknown rather than proven drift", ", ".join(missing),
            ))
        return result
    if protection is None:
        result["classic"] = []
        result["live"] = ruleset_ctx
        missing = [c for c in declared if c not in ruleset_ctx]
        if declared and not ruleset_ctx:
            result["status"] = "unprotected"
            result["notes"].append(note(
                f"{len(declared)} context(s) declared, and neither classic "
                "protection nor a ruleset enforces anything"
            ))
        elif missing:
            result["status"] = "drift"
            result["notes"].append(note("declared but not enforced: {}", ", ".join(missing)))
            result["notes"].append(note(
                "no classic branch protection; a ruleset enforces the rest"
            ))
        else:
            result["status"] = "ok"
            if declared:
                result["notes"].append(note(
                    "no classic branch protection, but a ruleset enforces every "
                    "declared context -- protected, just not by the Settings App"
                ))
        return result

    if not is_protection_mapping(protection):
        raise SystemExit(PROTECTION_UNREADABLE)
    checks = protection.get("required_status_checks") or {}
    # An empty name enforces nothing, as in ruleset_contexts().
    classic = [c for c in status_check_contexts(checks) if c]
    result["strict"] = checks.get("strict")
    result["enforce_admins"] = (protection.get("enforce_admins") or {}).get("enabled")
    result["restrictions"] = "present" if protection.get("restrictions") else "null"

    result["classic"] = classic
    # The union gates the merge; either mechanism alone is an incomplete answer.
    live = sorted(set(classic) | set(ruleset_ctx))
    result["live"] = live

    # Distinguish "the declared block was applied and something was dropped"
    # from "the declared block was never applied". A branch entry that declares
    # enforce_admins and reports none is a different fault from one that
    # reports it and is missing a context. The repository's own entry wins;
    # the commons only count when the repository extends them and declares
    # no entry of that name (the commons no longer declare `develop`, #442).
    sources = [settings]
    if settings.get("_extends") and isinstance(commons, dict):
        sources.append(commons)
    for doc in sources:
        entry = _entry(doc, branch)
        if entry is None:
            continue
        wanted = entry.get("protection") or {}
        if wanted.get("enforce_admins") and not result["enforce_admins"]:
            result["notes"].append(note(
                "declares `enforce_admins` but it is not enforced -- "
                "the declared block looks unapplied, not merely incomplete"
            ))
        break

    missing = [c for c in declared if c not in live]
    extra = [c for c in live if c not in declared]
    result["missing"] = missing
    result["extra"] = extra

    if missing:
        result["status"] = "drift"
        result["notes"].append(note("declared but not enforced: {}", ", ".join(missing)))
    else:
        result["status"] = "ok"
    if extra:
        result["notes"].append(note("enforced but not declared: {}", ", ".join(extra)))
    return result


# The statuses that fail the run. `unreadable` isn't one (#490): the portfolio
# App holds no administration permission on purpose, so classic protection is
# refused on every run, and a check that is red every time teaches nobody
# anything. It is reported in the headline and with a warning instead.
# `unparsable` is (#537): a declaration nobody can read protects nothing.
FAILING = ("drift", "unprotected", "unparsable")


def verdict(results: list[dict], exit_zero: bool = False) -> tuple[int, list[str]]:
    """The exit status and the workflow commands that announce it.

    The messages carry counts only, never a repository-supplied value, so none
    of them can be made to start another workflow command.
    """
    messages = []
    unreadable = [r for r in results if r["status"] == "unreadable"]
    if unreadable:
        messages.append(
            f"::warning::{len(unreadable)} of {len(results)} repositories could not "
            "be read completely; their status is unreadable, which is unknown "
            "rather than proven drift, and doesn't fail the run"
        )
    # The floor under the rule above: a run that read no repository's
    # declaration has audited nothing, and must not produce a green run. A
    # declaration is unread when the token was refused it, the repository
    # answers not found, or it doesn't parse (#539, #549); `no-settings`
    # counts as read, since the repository was read and has no such file. Like a 401, this isn't drift, so
    # --exit-zero doesn't silence it. An empty survey (no repository at all)
    # is not caught here and passes as before.
    if results and all(r.get("settings_refused") or r["status"] == "unparsable" for r in results):
        messages.append(
            f"::error::no .github/settings.yml was read in any of the {len(results)} "
            "surveyed repositories: the token was refused, the repository was "
            "not found, or the file does not parse as a settings mapping. An audit that reads nothing must fail "
            "loudly, not report the portfolio as healthy."
        )
        return 1, messages
    failing = [r for r in results if r["status"] in FAILING]
    if failing and not exit_zero:
        # The clause only when it applies: drift alone keeps its message.
        unparsable = any(r["status"] == "unparsable" for r in failing)
        messages.append(
            f"::error::{len(failing)} repositories do not enforce their declared "
            "branch protection"
            + (", or have a .github/settings.yml that does not parse as a settings mapping"
               if unparsable else "")
        )
        return 1, messages
    return 0, messages


def render(results: list[dict], markdown: bool = True) -> str:
    """The report: for the step summary (`markdown`), or as plain text for the log.

    In the Markdown every repository-, settings- or API-supplied value is
    md_code() (#506); the plain text keeps the code spans it always had.
    """
    order = {"drift": 0, "unprotected": 1, "unparsable": 2, "unreadable": 3, "no-settings": 4, "ok": 5}
    results = sorted(results, key=lambda r: (order.get(r["status"], 9), r["repo"]))

    def code(value) -> str:
        return md_code(value) if markdown else f"`{log_text(value)}`"

    def codes(values) -> str:
        return ", ".join(code(v) for v in values)

    def text(item) -> str:
        if not markdown:
            return log_text(item)
        # A note built without note() carries no Markdown form: encoded whole.
        return item.markdown if isinstance(item, Note) else md_code(item)

    lines = ["# Branch protection: declared versus enforced", ""]
    failing = [r for r in results if r["status"] in FAILING]
    unreadable = [r for r in results if r["status"] == "unreadable"]
    lines.append(
        f"**{len(failing)} of {len(results)}** surveyed repositories do not enforce "
        "what they declare"
        + (", or have a .github/settings.yml that does not parse as a settings mapping"
           if any(r["status"] == "unparsable" for r in failing) else "")
        + "."
    )
    lines.append("")
    lines.append(
        f"**{len(unreadable)} of {len(results)}** could not be read completely, so "
        "part of their protection is unknown. That is reported, not failed."
    )
    lines.append("")
    lines.append("| Repository | Branch | Declared | Enforced | Status |")
    lines.append("|---|---|---|---:|---|")
    for r in results:
        lines.append(
            f"| {code(r['repo'])} | {code(r['branch'])} | {len(r.get('declared', []))} "
            f"| {len(r.get('live', []))} | {r['status']} |"
        )

    detail = [r for r in results if r["notes"]]
    if detail:
        lines += ["", "## Detail", ""]
        for r in detail:
            lines.append(f"### {code(r['repo'])}")
            lines.append("")
            for item in r["notes"]:
                lines.append(f"- {text(item)}")
            if r.get("declared"):
                lines.append(f"- declared: {codes(r['declared'])}")
            if r.get("live"):
                lines.append(f"- enforced: {codes(r['live'])}")
            if "classic" in r or r.get("ruleset"):
                if r.get("classic") is None and "classic" in r:
                    # Distinct from `(none)`: the endpoint refused the read, so
                    # nothing is known about classic protection here. Reporting
                    # that as "none" is what made the audit look self-contradictory.
                    classic_repr = "(not readable with this token)"
                elif r.get("classic"):
                    classic_repr = codes(r["classic"])
                else:
                    classic_repr = "(none)"
                lines.append(f"  - via classic protection: {classic_repr}")
                lines.append(
                    f"  - via ruleset: "
                    f"{codes(r['ruleset']) if r.get('ruleset') else '(none)'}"
                )
            if r.get("restrictions"):
                # restrictions is one of two literals; the other two are what
                # the API returned.
                admins = md_code(r.get("enforce_admins")) if markdown else log_text(r.get("enforce_admins"))
                strict = md_code(r.get("strict")) if markdown else log_text(r.get("strict"))
                lines.append(
                    f"- `restrictions`: {r['restrictions']}, "
                    f"`enforce_admins`: {admins}, "
                    f"`strict`: {strict}"
                )
            lines.append(f"- `_extends`: {code(r.get('extends', '(unknown)'))}")
            lines.append("")
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repos", nargs="*", help="owner/name; default: every non-archived nolte repo")
    parser.add_argument("--branch", default="develop")
    parser.add_argument("--owner", default="nolte")
    parser.add_argument(
        "--exit-zero",
        action="store_true",
        help="report drift without failing; for an initial survey, not for the schedule. "
             "A run that reads no repository's settings, each refused, not found or "
             "unparsable, "
             "still fails, and so does a read that ends the run",
    )
    args = parser.parse_args()

    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        print("::error::GH_TOKEN or GITHUB_TOKEN must be set", file=sys.stderr)
        return 2

    repos = args.repos
    if not repos:
        repos = []
        page = 1
        while True:
            try:
                batch = api(f"users/{args.owner}/repos?per_page={PER_PAGE}&page={page}", token)
            except Forbidden:
                raise SystemExit(LISTING_FORBIDDEN) from None
            # Neither is drift, so --exit-zero doesn't silence them.
            if batch is None or batch is NULL:
                raise SystemExit(LISTING_MISSING)
            if not isinstance(batch, list) or not all(is_listing_entry(r) for r in batch):
                raise SystemExit(LISTING_UNREADABLE)
            # A listing still going at the cap would audit part of the
            # portfolio as all of it. Whether it is still going is read, as
            # in api_list(): only an entry on the page after the cap ends
            # the run (#549). Not drift, so --exit-zero doesn't silence it.
            if batch and page > MAX_PAGES:
                raise SystemExit(PAGE_CAP)
            repos += [
                r["full_name"]
                for r in batch
                # Forks carry upstream's configuration and would drown the
                # signal; archived repositories cannot be fixed.
                if not r["archived"] and not r["fork"]
            ]
            # A short or empty page is the last one, as in api_list().
            if len(batch) < PER_PAGE:
                break
            page += 1

    try:
        commons = read_yaml_file(COMMONS_REPO, COMMONS_PATH, token)
    except (Undelivered, Empty):
        raise SystemExit(COMMONS_MISSING) from None
    except Unparsable:
        # Every repository that extends the commons would be audited against
        # nothing. Not drift, so --exit-zero doesn't silence it.
        raise SystemExit(
            "::error::the commons settings file does not parse as YAML. An audit "
            "that cannot read what repositories extend must fail loudly, not "
            "audit them against nothing."
        ) from None
    except Forbidden:
        # The same as above, refused rather than unparsable (#538).
        raise SystemExit(
            "::error::the token may not read the commons settings file. An audit "
            "that cannot read what repositories extend must fail loudly, not "
            "audit them against nothing."
        ) from None
    # A commons file that parses into something other than a settings mapping
    # -- at the top level too, which declared_contexts() reads as declaring
    # nothing -- audits every extending repository against nothing as well
    # (#538). So does an absent one (#549); an empty one ended above.
    if commons is None:
        raise SystemExit(COMMONS_MISSING)
    if not is_settings_mapping(commons, args.branch):
        raise SystemExit(
            "::error::the commons settings file parses, but not as a settings "
            "mapping. An audit that cannot read what repositories extend must "
            "fail loudly, not audit them against nothing."
        )

    results = [audit_repo(repo, args.branch, commons, token) for repo in repos]
    print(render(results, markdown=False))

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as handle:
            handle.write(render(results) + "\n")

    status, messages = verdict(results, args.exit_zero)
    for message in messages:
        print(message, file=sys.stderr)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
