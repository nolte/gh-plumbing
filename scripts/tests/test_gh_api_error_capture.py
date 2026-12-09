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

The allowed pattern decides success by gh's exit status, outside the
substitution, and resets the capture on failure:

    if ! value=$(gh api "<endpoint>" 2>/dev/null); then
      value=""
    fi

(or `if value=$(gh api ...) && <validate "$value">; then ... else ... fi`,
or no fallback at all, so `bash -e` fails the step). A value with a known
shape is additionally validated (e.g. a numeric id) before use.

This test scans the `run:` script of every workflow under .github/workflows
and every action under .github/actions, and fails on a `$( ... )` command
substitution whose command starts with `gh api` and which carries a top-level
`|| echo`, `|| printf`, `|| true` or `|| :` fallback, reporting file:line. It
is a textual check: quotes and nested substitutions are skipped, line
continuations and substitutions spanning several lines are followed.
Backtick substitutions are not scanned; the repository doesn't use them.
"""

from __future__ import annotations

import pathlib
import re

import pytest
import yaml

REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
SCANNED_ROOTS = (REPO_ROOT / ".github" / "workflows", REPO_ROOT / ".github" / "actions")

GH_API_SUBST = re.compile(r"\$\(\s*gh\s+api\b")
FALLBACK = re.compile(r"\|\|\s*(?:echo|printf|true|:)(?=[\s;&|)]|$)")


def _skip_single(text: str, i: int) -> int:
    """Index after the `'...'` string whose opening quote is at i."""
    end = text.find("'", i + 1)
    return len(text) if end < 0 else end + 1


def _skip_double(text: str, i: int) -> int:
    """Index after the `"..."` string whose opening quote is at i."""
    j = i + 1
    while j < len(text):
        c = text[j]
        if c == "\\":
            j += 2
        elif c == '"':
            return j + 1
        elif text.startswith("$(", j):
            j, _ = substitution(text, j)
        else:
            j += 1
    return len(text)


def substitution(text: str, start: int) -> tuple[int, str]:
    """Parse the `$( ... )` at start.

    Returns the index after its closing parenthesis and its top-level text:
    the body with quoted strings and nested substitutions blanked and line
    continuations joined.
    """
    j = start + 2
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
            j = _skip_double(text, j)
            top.append(" ")
        elif text.startswith("$(", j):
            j, _ = substitution(text, j)
            top.append(" ")
        elif c == "#" and (not top or top[-1].isspace()) and text[j - 1] != "$":
            nl = text.find("\n", j)
            j = len(text) if nl < 0 else nl
        elif c == "(":
            depth += 1
            top.append(c)
            j += 1
        elif c == ")":
            if depth == 0:
                return j + 1, "".join(top)
            depth -= 1
            top.append(c)
            j += 1
        else:
            top.append(c)
            j += 1
    return len(text), "".join(top)


def offending(script: str) -> list[int]:
    """0-based script lines on which a `$(gh api ... || <fallback>)` starts."""
    lines = []
    for match in GH_API_SUBST.finditer(script):
        _, top = substitution(script, match.start())
        if FALLBACK.search(top):
            lines.append(script.count("\n", 0, match.start()))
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
    "x=$(gh api repos/o/r || echoes)",
])
def test_allowed_forms_pass(script):
    assert offending(script) == []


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
