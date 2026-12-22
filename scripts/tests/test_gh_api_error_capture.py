"""Class guard for #524: a `gh api` error body must never be read as data.

The class: on an HTTP error `gh api` exits non-zero AND prints the error body
to STDOUT -- also with `--jq`, which is then not applied (measured:
`gh api "/users/does-not-exist-zz9q[bot]" --jq .id 2>/dev/null || echo ""`
prints `{"message":"Not Found",...}`). A fallback inside the substitution,

    value=$(gh api "<endpoint>" 2>/dev/null || echo '')

therefore does not replace the error body, it is appended to it: the capture
holds the body (plus the fallback's output) and the substitution succeeds, so
neither the caller nor `bash -e` sees the failure. #524 took
`{"message":"Not Found"}` for readable branch protection with every
restriction off; the bot-uid lookup in reusable-release-publish.yml would
have written the body into a commit author e-mail.

A fallback outside the substitution has the same effect when it discards
the status: `value=$(gh api ...) || true` (or `|| :`, `|| echo ...`) keeps
the error body in value and carries on with it.

The allowed pattern decides success by gh's exit status and resets the
capture on failure:

    if ! value=$(gh api "<endpoint>" 2>/dev/null); then
      value=""
    fi

(or `value=$(gh api ...) || value=''`, or `if value=$(gh api ...) &&
<validate "$value">; then ... else ... fi`, or `|| exit 1`, or no fallback at
all, so `bash -e` fails the step). A value with a known shape is additionally
validated (e.g. a numeric id) before use.

This test scans the `run:` script of every workflow under .github/workflows
and every action under .github/actions, and reports file:line for

- a `$( ... )` or backtick substitution whose command is `gh api` -- also
  behind `NAME=value` env assignments, `command`, `env` or `exec` -- with any
  top-level `||` inside it (`|| echo`, `|| true`, `|| { echo; }`,
  `|| jq -n '[]'`, `|| cat f`, ...);
- `var=$(gh api ...) || <fallback>` whose fallback neither resets var
  (`|| var=...`) nor leaves (`exit`, `return`, or a `{ ...; }` group doing
  either).

It is a textual check: single-quoted strings, shell comments and quoted
heredoc bodies (`<<'PY'`) are skipped, as are quoted strings and nested
substitutions inside the substitution; line continuations and substitutions
spanning several lines are followed.
"""

from __future__ import annotations

import pathlib
import re

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SCANNED_ROOTS = (REPO_ROOT / ".github" / "workflows", REPO_ROOT / ".github" / "actions")

# `gh api` as the substitution's command, behind any `NAME=value` env
# assignments and the `command`/`env`/`exec` wrappers.
_GH_API = (r"""(?:(?:[A-Za-z_][A-Za-z0-9_]*=(?:"[^"]*"|'[^']*'|[^\s"']*)|command|env|exec)\s+)*"""
           r"gh\s+api\b")
GH_API_SUBST = re.compile(r"(\$\(|`)\s*(?=" + _GH_API + ")")
# The variable a substitution is assigned to: `x=$(`, `x="$(`, `local x=$(`.
ASSIGNED = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)=\"?$")
HEREDOC = re.compile(r"""<<-?[ \t]*(['"]?)([A-Za-z_][A-Za-z0-9_]*)\1""")


def inert(script: str) -> list[tuple[int, int]]:
    """Spans of script in which a substitution isn't one.

    Single-quoted strings, comments and the bodies of heredocs with a quoted
    delimiter (`<<'PY'`). An unquoted heredoc body expands substitutions, but
    its quotes are literal, so it is skipped without being marked.
    """
    spans = []
    pending: list[tuple[str, bool]] = []
    i, n, in_double = 0, len(script), False
    while i < n:
        c = script[i]
        if c == "\n" and pending and not in_double:
            for delimiter, quoted in pending:
                body_start = i + 1
                end = re.compile(r"^[ \t]*" + re.escape(delimiter) + r"[ \t]*$", re.M).search(script, body_start)
                i = end.end() if end else n
                if quoted:
                    spans.append((body_start, i))
            pending = []
            continue
        if c == "\\":
            i += 2
        elif c == '"':
            in_double = not in_double
            i += 1
        elif in_double:
            i += 1
        elif c == "'":
            end = _skip_single(script, i)
            spans.append((i, end))
            i = end
        elif c == "#" and (i == 0 or script[i - 1] in " \t\n;"):
            end = script.find("\n", i)
            end = n if end < 0 else end
            spans.append((i, end))
            i = end
        elif (heredoc := HEREDOC.match(script, i)) and not script.startswith("<<<", i):
            pending.append((heredoc.group(2), bool(heredoc.group(1))))
            i = heredoc.end()
        else:
            i += 1
    return spans


def _skip_single(text: str, i: int) -> int:
    """Index after the `'...'` string whose opening quote is at i."""
    end = text.find("'", i + 1)
    return len(text) if end < 0 else end + 1


def _skip_double(text: str, i: int, closer: str) -> int:
    """Index after the `"..."` string whose opening quote is at i."""
    j = i + 1
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
        elif c == '"':
            return j + 1
        elif c == "`" and closer == "`":
            # A backtick inside a string inside backticks ends the outer one.
            return j
        elif text.startswith("$(", j):
            j, _ = substitution(text, j)
        else:
            j += 1
    return len(text)


def substitution(text: str, start: int) -> tuple[int, str]:
    """Parse the `$( ... )` or the backtick substitution at start.

    Returns the index after its closing parenthesis (or backtick) and its
    top-level text: the body with quoted strings and nested substitutions
    blanked and line continuations joined.
    """
    closer = "`" if text[start] == "`" else ")"
    j = start + (1 if closer == "`" else 2)
    depth = 0
    top: list[str] = []
    while j < len(text):
        c = text[j]
        if c == "\\":
            top.append(" " if text[j + 1:j + 2] == "\n" else text[j:j + 2])
            j += 2
        elif c == "'":
            j = _skip_single(text, j)
            top.append(" ")
        elif c == '"':
            j = _skip_double(text, j, closer)
            top.append(" ")
        elif text.startswith("$(", j):
            j, _ = substitution(text, j)
            top.append(" ")
        elif c == "#" and (not top or top[-1].isspace()) and text[j - 1] != "$":
            nl = text.find("\n", j)
            j = len(text) if nl < 0 else nl
        elif c == "`" and closer == "`":
            return j + 1, "".join(top)
        elif c == "(":
            depth += 1
            top.append(c)
            j += 1
        elif c == ")" and closer == ")":
            if depth == 0:
                return j + 1, "".join(top)
            depth -= 1
            top.append(c)
            j += 1
        else:
            top.append(c)
            j += 1
    return len(text), "".join(top)


def _discarding_fallback(text: str, end: int, var: str) -> bool:
    """Whether `|| <fallback>` after an assignment ending at end discards gh's status.

    Allowed: resetting the captured variable (`|| x=''`), `exit`, `return`,
    or a `{ ...; }` group that does one of those. Anything else -- `|| true`,
    `|| :`, `|| echo`, `|| printf`, ... -- keeps the error body in the
    variable and lets the script go on with it.
    """
    if text[end:end + 1] == '"':
        end += 1
    tail = text[end:].replace("\\\n", " ")
    match = re.match(r"[ \t]*\|\|[ \t]*", tail)
    if not match:
        return False
    rest = tail[match.end():]
    allowed = rf"(?:{re.escape(var)}=|exit\b|return\b)"
    if re.match(allowed, rest):
        return False
    if rest.startswith("{"):
        group = rest[:rest.find("}") + 1 or len(rest)]
        return not re.search(r"(?:^|[{;\s])" + allowed, group)
    return True


def offending(script: str) -> list[int]:
    """0-based script lines on which a `gh api` capture with a fallback starts.

    Flagged: any top-level `||` inside a substitution whose command is
    `gh api`, and a `|| <fallback>` after `var=$(gh api ...)` that neither
    resets var nor exits.
    """
    lines = []
    spans = inert(script)
    for match in GH_API_SUBST.finditer(script):
        begin = match.start()
        if any(lo <= begin < hi for lo, hi in spans):
            continue
        before = script[script.rfind("\n", 0, begin) + 1:begin]
        end, top = substitution(script, begin)
        assigned = ASSIGNED.search(before)
        if "||" in top or (assigned and _discarding_fallback(script, end, assigned.group(1))):
            lines.append(script.count("\n", 0, begin))
    return lines


def run_scripts(path: pathlib.Path):
    """Yield (first file line, script) for every scalar `run:` in a YAML file.

    A literal block (`run: |`) keeps one script line per file line; any other
    scalar style is reported at the line its value starts on.
    """
    root = yaml.compose(path.read_text(encoding="utf-8"))
    stack = [root] if root is not None else []
    while stack:
        node = stack.pop()
        if isinstance(node, yaml.MappingNode):
            for key, value in node.value:
                if (isinstance(key, yaml.ScalarNode) and key.value == "run"
                        and isinstance(value, yaml.ScalarNode)):
                    first = value.start_mark.line + (2 if value.style == "|" else 1)
                    yield first, value.value
                else:
                    stack.append(value)
        elif isinstance(node, yaml.SequenceNode):
            stack.extend(node.value)


def yaml_files() -> list[pathlib.Path]:
    files = []
    for root in SCANNED_ROOTS:
        if root.is_dir():
            files += [p for p in root.rglob("*") if p.suffix in (".yml", ".yaml") and p.is_file()]
    return sorted(files)


def test_scan_covers_the_workflows():
    files = yaml_files()
    assert REPO_ROOT / ".github" / "workflows" / "reusable-release-publish.yml" in files
    assert sum(1 for f in files for _ in run_scripts(f)) > 50


def test_no_gh_api_capture_with_a_fallback_inside_the_substitution():
    hits = []
    for path in yaml_files():
        for first, script in run_scripts(path):
            for line in offending(script):
                text = script.splitlines()[line].strip()
                hits.append(f"{path.relative_to(REPO_ROOT)}:{first + line}: {text}")
    assert not hits, (
        "`gh api` prints its HTTP error body to stdout; a fallback inside the "
        "substitution keeps that body as the captured value (#524). Decide by "
        "exit status instead: `if ! v=$(gh api ...); then v=\"\"; fi`.\n"
        + "\n".join(hits))


@pytest.mark.parametrize("script", [
    # The two pre-fix lines from develop (#524).
    """classic=$(gh api "repos/${GITHUB_REPOSITORY}/branches/${TARGET}/protection" 2>/dev/null || echo '')""",
    """uid=$(gh api "/users/${slug}[bot]" --jq .id 2>/dev/null || echo "")""",
    # The same shape in its other spellings.
    "x=$(gh api repos/o/r || true)",
    "x=$(gh api repos/o/r||printf '')",
    "x=$(gh api repos/o/r 2>/dev/null || :)",
    'x="$(gh api repos/o/r --jq .id || echo 0)"',
    "x=$( gh api repos/o/r | jq -r .id || echo none )",
    "x=$(gh api \\\n  repos/o/r \\\n  --jq .id 2>/dev/null \\\n  || echo '')",
    "x=$(gh api \"repos/$(owner)/r\" --jq \"$(filter)\" || echo '')",
    # Any fallback inside the substitution (#524 review S3).
    "x=$(gh api a || { echo ''; })",
    "x=$(gh api a || jq -n '[]')",
    "x=$(gh api a || cat fallback.json)",
    "x=$(gh api a || echoes)",
    # A status-discarding fallback outside it.
    "x=$(gh api a) || true",
    "x=$(gh api a 2>/dev/null) || echo",
    "x=$(gh api a) || :",
    "x=$(gh api a) || printf '%s' none",
    'x="$(gh api a)" || true',
    "local x=$(gh api a) || true",
    "x=$(gh api a) || y=''",
    "x=$(gh api a) || { echo 'failed'; }",
    "x=$(gh api a) \\\n  || true",
    # gh behind env assignments or the command builtin.
    "x=$(command gh api a || echo '')",
    "x=$(GH_TOKEN=t gh api a || echo '')",
    'x=$(GH_TOKEN="$t" GH_HOST=h env gh api a || true)',
    "x=$(command gh api a) || true",
    # Backticks.
    "x=`gh api a || echo`",
    "x=`gh api a` || true",
    "x=`GH_TOKEN=t gh api \"a\" --jq '.id' || echo ''`",
])
def test_the_class_is_caught(script):
    assert offending(script) == [0]


@pytest.mark.parametrize("script", [
    # The fixed forms.
    'if ! uid=$(gh api "/users/${slug}[bot]" --jq .id 2>/dev/null); then\n  uid=""\nfi',
    'if classic=$(gh api "repos/o/r/protection" 2>/dev/null) &&\n   echo "$classic" | jq -e . >/dev/null; then :; fi',
    "x=$(gh api repos/o/r) || x=''",
    "x=$(gh api repos/o/r --jq .sha)",
    # A fallback that isn't inside a gh api substitution.
    "x=$(git rev-parse HEAD || echo '')",
    "gh api repos/o/r > f || echo 'failed'",
    # The fallback text quoted, nested or commented out.
    "x=$(gh api repos/o/r --jq '.a || echo')",
    'x=$(gh api "repos/o/r?q=a||echo")',
    "x=$(gh api repos/o/r --jq \"$(f || echo .)\")",
    "x=$(gh api repos/o/r # || echo ''\n)",
    "x=$(gh api a) || x=\"\"",
    "x=$(gh api a) || exit 1",
    "x=$(gh api a) || { echo 'failed' >&2; exit 1; }",
    "x=$(gh api a) || { x=''; }",
    "x=$(gh api a) && echo ok",
    "if x=$(gh api a); then :; fi",
    "if ! x=$(command gh api a); then x=''; fi",
    "x=`gh api a`",
    "if ! x=`gh api a`; then x=''; fi",
    "x=$(gh api a --jq '.[]' | sort)",
    # Not gh api, or only mentioned.
    "x=$(ghx api a || echo '')",
    "x=`git rev-parse HEAD || echo ''`",
    "echo 'run `gh api a || echo` by hand'",
    "# x=$(gh api a || echo '')",
    "true  # see `gh api a` || never",
    "python3 - <<'PY'\nprint('x=$(gh api a || echo)')\nPY",
])
def test_allowed_forms_pass(script):
    assert offending(script) == []


def test_an_unquoted_heredoc_body_is_scanned():
    # Its substitutions expand; a quoted delimiter's body is inert (above).
    assert offending("cat <<EOF\n$(gh api a || echo '')\nEOF") == [1]
    assert offending("cat <<'EOF'\n$(gh api a || echo '')\nEOF\nx=$(gh api b) || true") == [3]


def test_lines_are_reported_per_file_line(tmp_path):
    workflow = tmp_path / "w.yml"
    workflow.write_text(
        "jobs:\n"
        "  j:\n"
        "    steps:\n"
        "      - run: |\n"
        "          set -e\n"
        "          x=$(gh api a || echo '')\n"
        "      - run: y=$(gh api b || true)\n",
        encoding="utf-8")
    found = sorted(first + line for first, script in run_scripts(workflow) for line in offending(script))
    assert found == [6, 7]
