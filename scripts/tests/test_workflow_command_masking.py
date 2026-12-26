"""Tests for scripts/workflow_command_masking.py (#492).

The defect this guards against produces no error: a value with a line break
followed by `::warning::...`, or with `##[warning]...` anywhere in a log line,
simply becomes a command of its own, and a `name=$value` line gains a second
entry. So the load-bearing cases are the shapes that look fine -- a message
that reads a variable assigned three lines up, a `{ ...; } >> "$GITHUB_OUTPUT"`
group, a Python f-string in a heredoc, a mask that handles line ends but not
`##[`, a check that sits after the print rather than before it, a check whose
`exit` never runs, an allow-list entry whose check was deleted or commented
out.

Each synthetic case builds a repository under `tmp_path`. One test runs the
guard against this repository itself, and two run it against this
repository's files with one repair undone, so the guard holds for the real
workflows and would see the regression.
"""

from __future__ import annotations

import importlib.util
import itertools
import pathlib
import re
import shutil
import subprocess
import sys
import time

import pytest

MODULE_PATH = pathlib.Path(__file__).resolve().parents[1] / "workflow_command_masking.py"
REPO_ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("workflow_command_masking", MODULE_PATH)
guard = importlib.util.module_from_spec(_spec)
assert _spec.loader is not None
# Registered first: @dataclass resolves its module through sys.modules.
sys.modules[_spec.name] = guard
_spec.loader.exec_module(guard)

PUBLISH = ".github/workflows/reusable-release-publish.yml"
HELPER = guard.SHELL_SHOWN
REFUSAL = ('if [[ "$VALUE" == *[[:cntrl:]]* || "$VALUE" == *\'##[\'* ]]; then\n'
           '  echo "::error::$(shown "$VALUE")"\n  exit 1\nfi')


def workflow(run: str, env: str = "          VALUE: ${{ inputs.value }}\n", name: str = "Step") -> str:
    body = "".join(f"          {line}\n" if line else "\n" for line in run.split("\n"))
    return (
        "name: W\non:\n  workflow_call:\njobs:\n  job:\n    runs-on: ubuntu-latest\n    steps:\n"
        f"      - name: {name}\n        env:\n{env}        run: |\n{body}"
    )


def write(root: pathlib.Path, rel: str, text: str) -> pathlib.Path:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def names(root: pathlib.Path, entries=()) -> list[tuple[int, str]]:
    findings, _ = guard.audit(root, tuple(entries))
    return [(f["line"], f["message"].split("`")[1]) for f in findings]


def check(tmp_path: pathlib.Path, run: str, **kwargs) -> list[str]:
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow(run, **kwargs))
    return [name for _, name in names(tmp_path)]


# --- what counts as a sink -------------------------------------------------


@pytest.mark.parametrize("line", [
    'echo "::error::bad $VALUE"',
    'echo "::warning title=x::${VALUE}"',
    "echo '::notice::'\"$VALUE\"",
    'echo "value=$VALUE" >> "$GITHUB_OUTPUT"',
    'echo "V=$VALUE" >> $GITHUB_ENV',
    'printf \'/opt/%s\\n\' "$VALUE" >> "${GITHUB_PATH}"',
    'echo "s=$VALUE" | tee -a "$GITHUB_STATE"',
    'echo "::error::$VALUE" >&2',
    # Plain log lines: '##[' needs no line break and no '::' prefix.
    'echo "plain $VALUE"',
    'printf \'Matched: %s\\n\' "$VALUE"',
    'if true; then echo "x $VALUE"; fi',
    'echo "x $VALUE" >&2',
])
def test_a_raw_input_in_a_sink_is_a_finding(tmp_path, line):
    assert check(tmp_path, line) == ["VALUE"]


@pytest.mark.parametrize("line", [
    'echo "$VALUE" > file.txt',
    'echo "$VALUE" | jq . > out.json',
    "echo '::error::$VALUE'",
    '# echo "::error::$VALUE"',
    'echo "::error::${{ inputs.value }}"',
    'echo "::error::no value"',
    'x=$(echo "$VALUE")',
    'gh api "x/$VALUE" 2>/dev/null || echo \'\'',
    'printf -v x \'%s\' "$VALUE"',
])
def test_lines_outside_the_class_are_ignored(tmp_path, line):
    assert check(tmp_path, line) == []


def test_a_group_write_counts_line_by_line(tmp_path):
    run = '{\n  echo "a=fixed"\n  echo "b=$VALUE"\n} >> "$GITHUB_OUTPUT"'
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow(run))
    [(line, name)] = names(tmp_path)
    assert name == "VALUE"
    text = (tmp_path / ".github/workflows/reusable-w.yaml").read_text().splitlines()
    assert 'echo "b=$VALUE"' in text[line - 1], "the finding names the physical line"


def test_a_group_into_a_file_is_not_a_log_line(tmp_path):
    assert check(tmp_path, '{\n  echo "### $VALUE"\n} >> out.md') == []


def test_a_group_into_the_summary_counts_line_by_line(tmp_path):
    # Successor of the case above for $GITHUB_STEP_SUMMARY, which is no longer
    # outside the class (#506): Markdown, read by the summary rule.
    write(tmp_path, REL, workflow('{\n  echo "### fixed"\n  echo "### $VALUE"\n} >> "$GITHUB_STEP_SUMMARY"'))
    [finding] = guard.audit(tmp_path, ())[0]
    assert finding["message"].startswith("`VALUE` reaches a step-summary write unencoded")
    text = (tmp_path / REL).read_text().splitlines()
    assert 'echo "### $VALUE"' in text[finding["line"] - 1], "the finding names the physical line"


def test_a_heredoc_into_an_env_file_counts_line_by_line(tmp_path):
    assert check(tmp_path, 'cat >> "$GITHUB_OUTPUT" <<EOF\nk=$VALUE\nEOF') == ["VALUE"]
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, "cat >> \"$GITHUB_OUTPUT\" <<'EOF'\nk=$VALUE\nEOF") == [], "quoted: no expansion"


def test_a_continued_line_is_one_sink(tmp_path):
    assert check(tmp_path, 'echo "::error::first" \\\n     "then $VALUE" >&2') == ["VALUE"]


# --- what counts as masked ---------------------------------------------------


def test_masked_by_the_helper_at_the_print(tmp_path):
    assert check(tmp_path, f'{HELPER}\necho "x $(shown "$VALUE")"\necho "::error::$(shown "${{VALUE}}")"') == []


def test_masked_by_the_last_assignment(tmp_path):
    assert check(tmp_path, f'{HELPER}\nshown_v=$(shown "$VALUE")\necho "::error::$shown_v"') == []


def test_the_helper_must_be_the_canonical_one(tmp_path):
    weak = 'shown() { printf \'%s\' "${1//[[:cntrl:]]/?}"; }'
    # The weak helper's own printf of "$1" is a raw print too.
    assert check(tmp_path, f'{weak}\necho "x $(shown "$VALUE")"') == ["1", guard.LEADING, "VALUE"]


def test_a_control_character_mask_alone_no_longer_counts(tmp_path):
    # It keeps a value on one line but leaves '##[' for the older syntax.
    assert check(tmp_path, 'echo "x ${VALUE//[[:cntrl:]]/?}"') == ["VALUE"]
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, 'echo "x ${SAFE//[[:cntrl:]]/$VALUE}"', env="          SAFE: fixed\n") == ["VALUE"]


def test_reassigned_raw_after_the_mask(tmp_path):
    run = f'{HELPER}\nshown_v=$(shown "$VALUE")\nshown_v="$VALUE"\necho "::error::$shown_v"'
    assert check(tmp_path, run) == ["shown_v"]


def test_an_append_keeps_the_name_unclean(tmp_path):
    assert check(tmp_path, 'x="lit"\nx+="$VALUE"\necho "::error::$x"') == ["x"]
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, f'{HELPER}\nx=$(shown "$VALUE")\nx+="$VALUE"\necho "::error::$x"') == ["x"]


# --- a masked assignment counts only where its block encloses the print (#507) ---

ISSUE_507_GAP_1 = f'{HELPER}\nx="$VALUE"\nif false; then\n  x=$(shown "$VALUE")\nfi\necho "::error::$x"'


def test_issue_507_a_mask_in_a_branch_that_does_not_run_is_a_finding(tmp_path):
    assert check(tmp_path, ISSUE_507_GAP_1) == ["x"]


@pytest.mark.parametrize("run", [
    # raw, then masked, at the print's own level
    f'{HELPER}\nx="$VALUE"\nx=$(shown "$x")\necho "::error::$x"\necho "v=$x" >> "$GITHUB_OUTPUT"',
    # raw, then masked in an outer block, the print in an inner one
    f'{HELPER}\nx="$VALUE"\nx=$(shown "$x")\nif true; then\n  for v in a; do\n    echo "::error::$x"\n  done\nfi',
    f'{HELPER}\nf() {{\n  local m="$1"\n  m=$(shown "$m")\n  if true; then\n    echo "x $m"\n  fi\n}}\nf "$VALUE"',
    # both inside the same branch, loop body, case arm, subshell, group
    f'{HELPER}\nif true; then\n  x=$(shown "$VALUE")\n  echo "::error::$x"\nfi',
    f'{HELPER}\nfor v in a; do\n  x=$(shown "$VALUE")\n  echo "::error::$x"\ndone',
    f'{HELPER}\ncase "$VALUE" in\n  a)\n    x=$(shown "$VALUE")\n    echo "::error::$x"\n    ;;\nesac',
    f'{HELPER}\n(\n  x=$(shown "$VALUE")\n  echo "::error::$x"\n)',
    # a later masked assignment that doesn't dominate is passed over
    f'{HELPER}\nx=$(shown "$VALUE")\nif true; then\n  x=$(shown "$OTHER")\nfi\necho "::error::$x"',
    # the mask may be followed by `&&` or `||`: it ran
    f'{HELPER}\nx=$(shown "$VALUE") || exit 1\necho "::error::$x"',
    # a heredoc into an env file, masked before it
    f'{HELPER}\nx=$(shown "$VALUE")\ncat >> "$GITHUB_OUTPUT" <<EOF\nv=$x\nEOF',
])
def test_a_dominating_mask_covers_the_print(tmp_path, run):
    assert check(tmp_path, run, env="          VALUE: ${{ inputs.value }}\n          OTHER: ${{ inputs.o }}\n") == []


@pytest.mark.parametrize("block", [
    'if true; then\n  x=$(shown "$x")\nfi',
    'if false; then\n  :\nelif true; then\n  x=$(shown "$x")\nfi',
    'if false; then\n  :\nelse\n  x=$(shown "$x")\nfi',
    'if false; then x=$(shown "$x"); fi',
    'for v in a; do\n  x=$(shown "$x")\ndone',
    'while false; do\n  x=$(shown "$x")\ndone',
    'case "$VALUE" in\n  a) x=$(shown "$x") ;;\nesac',
    '(\n  x=$(shown "$x")\n)',
    '( x=$(shown "$x") )',
    '{\n  x=$(shown "$x")\n}',
    '{ x=$(shown "$x"); }',
    'f() {\n  x=$(shown "$x")\n}\nf',
    'true && x=$(shown "$x")',
    'false || x=$(shown "$x")',
    'x=$(shown "$x") true',
    'x=$(shown "$x") | cat',
    'x=$(shown "$x") &',
])
def test_a_mask_whose_block_does_not_enclose_the_print_is_a_finding(tmp_path, block):
    assert check(tmp_path, f'{HELPER}\nx="$VALUE"\n{block}\necho "::error::$x"') == ["x"]


def test_a_mask_in_one_case_arm_does_not_cover_another(tmp_path):
    run = (f'{HELPER}\nx="$VALUE"\ncase "$VALUE" in\n  a)\n    x=$(shown "$x")\n    ;;\n'
           '  b)\n    echo "::error::$x"\n    ;;\nesac')
    assert check(tmp_path, run) == ["x"]


def test_a_mask_in_one_branch_does_not_cover_the_else_branch(tmp_path):
    run = f'{HELPER}\nx="$VALUE"\nif true; then\n  x=$(shown "$x")\nelse\n  echo "::error::$x"\nfi'
    assert check(tmp_path, run) == ["x"]


@pytest.mark.parametrize("run", [
    # a raw assignment after the dominating mask, before the print
    f'{HELPER}\nx=$(shown "$VALUE")\nif true; then\n  x="$VALUE"\nfi\necho "::error::$x"',
    f'{HELPER}\nx=$(shown "$VALUE")\nread -r x < f\necho "::error::$x"',
    # on the print's own line
    f'{HELPER}\nx=$(shown "$VALUE")\nx="$VALUE"; echo "::error::$x"',
    # on the mask's own line, after it
    f'{HELPER}\nx=$(shown "$VALUE"); x="$VALUE"\necho "::error::$x"',
    # after the print, inside a loop the mask is outside of: the next pass prints it
    f'{HELPER}\nx=$(shown "$VALUE")\nwhile true; do\n  echo "::error::$x"\n  x="$VALUE"\ndone',
    # a print in a function body, the mask outside: the body runs where it is called
    f'{HELPER}\nx=$(shown "$VALUE")\nf() {{\n  echo "::error::$x"\n}}\nx="$VALUE"\nf',
    # a raw assignment in a function body, called between the mask and the print
    f'{HELPER}\ng() {{ x="$VALUE"; }}\nx=$(shown "$VALUE")\ng\necho "::error::$x"',
    f'{HELPER}\ng() {{\n  x="$VALUE"\n}}\nx=$(shown "$VALUE")\ng\necho "::error::$x"',
])
def test_a_raw_value_that_can_reach_the_print_past_the_mask_is_a_finding(tmp_path, run):
    # A command line counts whole, so `x="$VALUE"; echo "::error::$x"` names VALUE too.
    found = check(tmp_path, run)
    assert "x" in found and set(found) <= {"x", "VALUE"}, found


@pytest.mark.parametrize("run", [
    'x=lit\n{ x="$VALUE"; }\necho "::error::$x"',
    'x=lit\nif true; then { x="$VALUE"; }; fi\necho "::error::$x"',
])
def test_an_assignment_after_a_group_brace_is_an_assignment(tmp_path, run):
    # Before #507 `{ x=...` read as no assignment, so x passed as a constant.
    assert check(tmp_path, run) == ["x"]


def test_a_mask_in_a_loop_re_applied_before_the_print_is_fine(tmp_path):
    run = f'{HELPER}\nwhile true; do\n  x=$(shown "$VALUE")\n  echo "::error::$x"\n  x="$VALUE"\ndone'
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("run", [
    f'{HELPER}\nx="$VALUE"\nx[1]=$(shown "$VALUE")\necho "::error::$x"',
    f'{HELPER}\nx="$VALUE"\nx[1]=$(shown "$VALUE")\necho "v=$x" >> "$GITHUB_OUTPUT"',
    f'{HELPER}\nread -ra x <<< "$VALUE"\nx[0]=$(shown "$VALUE")\necho "::error::${{x[*]}}"',
    f'{HELPER}\nx=("$VALUE" "$VALUE")\nx[0]=$(shown "$VALUE")\necho "::error::${{x[@]}}"',
])
def test_a_masked_element_does_not_mask_the_array(tmp_path, run):
    # `x[1]=$(shown ...)` sets one element: `$x` is `x[0]`, `${x[*]}` all of
    # them, still raw. An indexed assignment is an unmasked one.
    assert check(tmp_path, run) == ["x"]


def test_a_background_job_on_the_line_before_does_not_make_the_mask_conditional(tmp_path):
    # Only `&&`, `||` and `|` continue a list onto the next line; `&` ends it.
    run = f'{HELPER}\nx="$VALUE"\nsleep 1 &\nx=$(shown "$VALUE")\necho "::error::$x"'
    assert check(tmp_path, run) == []
    for tail in ("&&", "||", "|"):
        shutil.rmtree(tmp_path / ".github")
        assert check(tmp_path, run.replace("sleep 1 &", f"true {tail}")) == ["x"]


@pytest.mark.parametrize("unbalanced", [
    'v="$(\n  cat f\n)"',        # a substitution over lines: its `)` reads as a closer
    "jq '\n  if . then 1 else 2 end\n' f",  # a quoted string over lines, its words read as keywords
    "fi",                        # a closer without an opener
    "if true; then",             # an opener without a closer
])
def test_a_body_whose_blocks_cannot_be_attributed_gets_no_mask(tmp_path, unbalanced):
    # Errs towards a finding: the straight-line form is refused there too.
    run = f'{HELPER}\n{unbalanced}\nx="$VALUE"\nx=$(shown "$x")\necho "::error::$x"'
    assert "x" in check(tmp_path, run)


def test_setup_vale_finish_is_covered_by_its_dominating_mask():
    # actions/setup-vale/setup-vale.sh as shipped: `local ... message="$3"`,
    # then `message=$(shown "$message")` at the function's own level, then the
    # prints in the if/else below it.
    rel = "actions/setup-vale/setup-vale.sh"
    [body] = guard.bodies_of(REPO_ROOT, REPO_ROOT / rel)
    checker = guard.Checker(body, [body], guard.ALLOWED, set())
    prints = [k for k, u in enumerate(checker.units)
              if u.lang == "sh" and not guard.is_comment(u.text) and "echo" in u.text and "message" in u.text]
    assert len(prints) == 2
    assert all(checker.masked_before("message", k) for k in prints)
    assert not any(f["message"].startswith("`message`") for f in guard.audit_body(body))


def test_undoing_setup_vale_s_mask_dominance_is_seen(tmp_path):
    rel = "actions/setup-vale/setup-vale.sh"
    root = copy_with(tmp_path, rel, '  message=$(shown "$message")\n',
                     '  if [[ -n "$message" ]]; then\n    message=$(shown "$message")\n  fi\n')
    findings, _ = guard.audit(root)
    assert {(f["path"], f["message"].split("`")[1]) for f in findings} == {(rel, "message")}


# --- #507 review: forms block dominance and the env-file reading missed ------------

@pytest.mark.parametrize("definition", [
    'f() { echo "::error::$x"; }',
    'f() { echo "::error::$x"\n}',
    'function f() { echo "::error::$x"; }',
    'function f { echo "::error::$x"; }',
    'f () {\n  echo "::error::$x"\n}',
    'f()\n{\n  echo "::error::$x"\n}',
    'function f\n{\n  echo "::error::$x"\n}',
    'f() ( echo "::error::$x" )',
    'f() if true; then echo "::error::$x"; fi',
    'f() for i in 1; do echo "::error::$x"; done',
    'f() while true; do echo "::error::$x"; break; done',
    'f() case a in a) echo "::error::$x";; esac',
])
def test_a_print_in_a_function_body_is_seen_wherever_the_body_opens(tmp_path, definition):
    # The print sits in the body, though the line's `f` doesn't; the body runs
    # at the call, after the raw assignment.
    run = f'{HELPER}\nx=$(shown "$VALUE")\n{definition}\nx="$VALUE"\nf'
    assert check(tmp_path, run) == ["x"]


@pytest.mark.parametrize("definition", [
    'g() { x="$VALUE"; }',
    'g()\n{\n  x="$VALUE"\n}',
    'function g\n{\n  x="$VALUE"\n}',
    'g() ( x="$VALUE" )',
    'g() if true; then x="$VALUE"; fi',
    'g() case a in a) x="$VALUE";; esac',
])
def test_a_raw_assignment_in_a_function_body_is_seen_wherever_the_body_opens(tmp_path, definition):
    run = f'{HELPER}\n{definition}\nx=$(shown "$VALUE")\ng\necho "::error::$x"'
    assert check(tmp_path, run) == ["x"]


@pytest.mark.parametrize("run", [
    # the mask and the print in the same body, however it opens
    f'{HELPER}\nf()\n{{\n  local m="$1"\n  m=$(shown "$m")\n  echo "x $m"\n}}\nf "$VALUE"',
    f'{HELPER}\nfunction f {{\n  local m="$1"\n  m=$(shown "$m")\n  echo "x $m"\n}}\nf "$VALUE"',
    # a mask before a one-line function that prints, nothing raw after it
    # (`z=` first: a name set later in the loop holds only from the second
    # pass on, and the guard reads every name of the print's line, #586)
    f'{HELPER}\nx="$VALUE"\nx=$(shown "$x")\nz=\nwhile :; do echo "::error::$x"; [[ -n $z ]] && break; z=1; done',
    f'{HELPER}\nx=$(shown "$VALUE")\ntrue; if true; then echo "::error::$x"; fi; true',
])
def test_a_dominating_mask_still_covers_a_print_deeper_on_its_line(tmp_path, run):
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("loop", [
    'd=; true; while [[ -z $d ]]; do echo "::error::$x"\n  x="$VALUE"\n  [[ -n $e ]] && d=1; e=1\ndone',
    ': ; for i in 1 2; do echo "::error::$x"\nx="$VALUE"; done',
    'f() { :; }; for i in 1 2; do echo "::error::$x"\nx="$VALUE"; done',
    'arr=(a b); while :; do echo "::error::$x"\nx="$VALUE"; [[ -n $z ]] && break; z=1; done',
    '[[ a ]] && { while :; do echo "::error::$x"\nx="$VALUE"; [[ -n $z ]] && break; z=1; done; }',
    'if true; then for i in 1 2; do\n  echo "::error::$x"\n  x="$VALUE"\ndone; fi',
])
def test_a_print_in_a_loop_opened_after_another_statement_is_in_the_loop(tmp_path, loop):
    # Before the review fix, the line's other statement put the print at body
    # level, so the raw assignment later in the loop body went unseen.
    assert check(tmp_path, f'{HELPER}\nx=$(shown "$VALUE")\n{loop}') == ["x"]


@pytest.mark.parametrize("condition", [
    '[[ -n "$Q" ]] &&', '[[ -n "$Q" ]] ||', 'echo hi |', 'false &&\n# a comment', 'false &&\n', 'true && # why\n',
])
def test_a_mask_continuing_a_list_from_the_line_before_is_conditional(tmp_path, condition):
    run = f'{HELPER}\nx="$VALUE"\n{condition}\n  x=$(shown "$x")\necho "::error::$x"'
    assert check(tmp_path, run) == ["x"]


def test_a_mask_after_a_line_that_ends_its_list_still_covers(tmp_path):
    run = f'{HELPER}\nx="$VALUE"\ntrue && true\nx=$(shown "$x")\necho "::error::$x"'
    assert check(tmp_path, run) == []


# --- #513: forms the block and assignment reading let through ---------------


def test_issue_513_a_mask_in_a_substitution_over_lines_in_a_case_arm_is_a_finding(tmp_path):
    # The substitution's lone `)` read as a case pattern, so the mask inside
    # `$( ... )` counted for the arm; bash prints the raw value. A pattern is
    # never empty: the `)` now leaves the body unattributed, as at top level.
    run = (f'{HELPER}\nx="$VALUE"\ncase a in\n  a)\n    y=$(\n      x=$(shown "$x")\n    )\n'
           '    echo "x $x"\n    ;;\nesac')
    assert check(tmp_path, run) == ["x"]
    shutil.rmtree(tmp_path / ".github")
    # A pattern on a line of its own still opens the arm the mask covers.
    run = f'{HELPER}\nx="$VALUE"\ncase a in\n  a)\n    x=$(shown "$x")\n    echo "x $x"\n    ;;\nesac'
    assert check(tmp_path, run) == []


def test_issue_513_a_print_right_after_a_case_pattern_is_a_log_print(tmp_path):
    assert check(tmp_path, f'{HELPER}\nx="$VALUE"\ncase "$1" in b) echo "x $x" ;; esac') == ["x"]


def test_issue_513_a_mask_after_a_line_ending_in_a_stderr_pipe_is_conditional(tmp_path):
    # `|&` is a pipe: the mask on the next line runs in the pipeline's subshell.
    run = f'{HELPER}\nx="$VALUE"\ntrue |&\nx=$(shown "$x")\necho "v: $x"'
    assert check(tmp_path, run) == ["x"]


@pytest.mark.parametrize("raw", ['declare x[0]="$VALUE"', 'typeset x[0]="$VALUE"'])
def test_issue_513_an_indexed_declare_assignment_voids_the_mask(tmp_path, raw):
    assert check(tmp_path, f'{HELPER}\nx=$(shown "$VALUE")\n{raw}\necho "v: $x"') == ["x"]


def test_issue_513_an_assignment_with_a_nested_subscript_voids_the_mask(tmp_path):
    # `\[[^\]\s]*\]` stopped at the inner `]`, so `x[${a[0]}]=` was no assignment.
    run = f'{HELPER}\nx=$(shown "$VALUE")\nx[${{a[0]}}]="$VALUE"\necho "v: $x"'
    assert check(tmp_path, run) == ["x"]


@pytest.mark.parametrize("raw", [
    'case a in\n  a) x="$VALUE" ;;\nesac',
    'case a in a) x="$VALUE";; esac',
    'case a in (a) x="$VALUE";; esac',
    'a=1 x="$VALUE"',
    'typeset x="$VALUE"',
    'time x="$VALUE"',
    '! x="$VALUE"',
    'x[0]="$VALUE"',
    'if false; then :; elif x="$VALUE"; then :; fi',
    'while x="$VALUE"; [[ -z $d ]]; do d=1; done',
    'read -r a x <<<"q $VALUE"',
    'read -d \'\' -r -a q x <<<"$VALUE" || true',
    'read -p "q" x <<<"$VALUE"',
    'IFS=, read -r x <<<"$VALUE"',
    'select x in "$VALUE"; do break; done',
    'readarray -t x <<<"$VALUE"',
    'mapfile -d \'\' x < f',
    'getopts ab x',
    'let x=1',
    'set -- "$VALUE"; for x; do :; done',
    'set -- "$VALUE"\nfor x do :; done',
])
def test_a_raw_assignment_the_reader_used_to_miss_voids_the_mask(tmp_path, raw):
    assert check(tmp_path, f'{HELPER}\nx=$(shown "$VALUE")\n{raw}\necho "::error::$x"') == ["x"]


@pytest.mark.parametrize("raw", [
    'case a in\n  a) x="$VALUE" ;;\nesac',
    'a=1 x="$VALUE"',
    'read -r a x < f',
])
def test_a_raw_assignment_the_reader_used_to_miss_voids_the_constant_rule(tmp_path, raw):
    # Before the review fix, `case a in a) x="$VALUE" ;; esac` left x constant
    # on develop as well.
    assert check(tmp_path, f'x=lit\n{raw}\necho "::error::$x"') == ["x"]


@pytest.mark.parametrize("pseudo", [
    'if (( GITHUB_HEAD_REF==1 )); then :; fi',
    '( GITHUB_HEAD_REF=lit )',
    '( GITHUB_HEAD_REF=lit; true )',
    '(\n  GITHUB_HEAD_REF=lit\n)',
    'case a in (GITHUB_HEAD_REF=lit) :;; esac',
    'GITHUB_HEAD_REF=lit true',
    'a=1 GITHUB_HEAD_REF=lit true',
])
def test_an_assignment_that_does_not_reach_the_print_makes_no_name_constant(tmp_path, pseudo):
    # Arithmetic, a subshell, a case pattern, a command's environment: the
    # runner's value is what the print shows. `origin/develop` reported the
    # first four; the change under review made them constant.
    assert check(tmp_path, f'{pseudo}\necho "::error::$GITHUB_HEAD_REF"', env="          X: y\n") == ["GITHUB_HEAD_REF"]


def test_a_subshell_literal_in_a_function_makes_no_name_constant(tmp_path):
    run = 'f() {\n  ( m=lit )\n  echo "::error::$m"\n}\nf "$VALUE"'
    assert check(tmp_path, run) == ["m"]


def test_a_raw_assignment_in_a_subshell_still_counts(tmp_path):
    # Harmless in bash (the subshell's x doesn't reach the print), refused all
    # the same: the guard errs towards a finding. A `{ ...; }` group's
    # assignment is real and refused too (see above).
    assert check(tmp_path, 'x=lit; ( x="$VALUE" ); echo "::error::$x"') == ["VALUE", "x"]
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, 'x=lit\n( x="$VALUE" )\necho "::error::$x"') == ["x"]


def test_a_quoted_hash_right_after_a_quote_starts_no_comment(tmp_path):
    # `echo "a"#; fi; ...` prints `a#`; the rest of the line is code. Read as
    # a comment, the `fi` went unseen and the blocks shifted.
    run = (f'{HELPER}\nx="$VALUE"\nif false; then\n  x=$(shown "$x")\n  echo "a"#; fi; if true; then\n'
           '  echo "::error::$x"\nfi')
    assert check(tmp_path, run) == ["x"]


def test_a_hash_after_a_separator_starts_a_comment(tmp_path):
    run = f'{HELPER}\nx="$VALUE"\nx=$(shown "$x");# fi\necho "::error::$x"'
    assert check(tmp_path, run) == []


# --- #513 (P2): sinks and destinations the guard read as elsewhere ----------

# Stands for PY_HELPER, which is defined further down, in a parametrized run.
ISSUE_513_PY_HELPER = "@PY_HELPER@\n"


def issue_513_py(opener: str, line: str) -> str:
    """A Python heredoc opened with `opener` after its `<<'PY'`, printing `line`."""
    return (f"{HELPER}\npython3 - <<'PY'{opener}\nimport os, re, sys\n{ISSUE_513_PY_HELPER}"
            f"p = os.environ['VALUE']\n{line}\nPY")


def check_513(tmp_path, run: str) -> list[str]:
    return check(tmp_path, run.replace(ISSUE_513_PY_HELPER, PY_HELPER))


@pytest.mark.parametrize("pipe", ["| tee out.log", "| cat", "|& tee out.log", "| /usr/bin/tee -a out.log"])
def test_issue_513_a_shell_print_piped_into_tee_or_cat_is_a_log_print(tmp_path, pipe):
    # tee and cat print what they read: the `##[` reaches the log.
    assert check(tmp_path, f'{HELPER}\necho "##[warning]$VALUE" {pipe}') == ["VALUE"]


def test_issue_513_a_print_piped_into_another_command_is_a_log_print(tmp_path):
    # grep prints the matching line to the log: read so since #515, whatever
    # the command after the pipe does (what grep prints isn't followed).
    assert check(tmp_path, f'{HELPER}\necho "x $VALUE" | grep x') == ["VALUE"]


def test_issue_513_the_file_tee_writes_is_not_charged_to_the_print(tmp_path):
    # The print's statement ends at the pipe: `$RUNNER_X` names tee's file.
    assert check(tmp_path, f'{HELPER}\necho "x $(shown "$VALUE")" | tee "$RUNNER_X"') == []


@pytest.mark.parametrize("opener", [
    " > /dev/stderr", " >> /dev/stderr", " > /dev/stdout", " >/dev/fd/2", " > /proc/self/fd/2", " > >(cat)",
    ' > "/dev/stderr"',
])
def test_issue_513_a_heredoc_redirected_to_a_standard_stream_prints_to_the_log(tmp_path, opener):
    assert check_513(tmp_path, issue_513_py(opener, 'print("x", p)')) == ["p"]


@pytest.mark.parametrize("redirect", ["> /dev/stderr", ">/dev/stdout", ">> /dev/fd/1", "> >(cat)"])
def test_issue_513_a_shell_print_redirected_to_a_standard_stream_is_a_log_print(tmp_path, redirect):
    assert check(tmp_path, f'{HELPER}\necho "x $VALUE" {redirect}') == ["VALUE"]


def test_issue_513_a_heredoc_in_a_group_teed_into_an_env_file_is_read_as_the_log_as_well(tmp_path):
    # The group's closer pipes its stdout into tee, which prints it: the
    # entry begins a log line, as for `python3 - <<'PY' | tee -a ...`.
    run = (f"{HELPER}\n{{ python3 - <<'PY'\nimport os, re, sys\n{PY_HELPER}p = os.environ['VALUE']\n"
           "print(f\"{shown(p)}=x\")\nPY\n} | tee -a \"$GITHUB_OUTPUT\"")
    assert check(tmp_path, run) == [guard.LEADING, guard.ENV_LEADING]


def test_issue_513_a_heredoc_writing_only_stderr_to_an_env_file_prints_stdout_to_the_log(tmp_path):
    # `2>>` sends stderr into the env file; stdout stays on the log, where
    # the masked value begins the line.
    assert check_513(tmp_path, issue_513_py(' 2>> "$GITHUB_OUTPUT"', "print(shown(p))")) == [guard.LEADING]


def test_issue_513_a_print_redirected_to_the_summary_with_greater_ampersand_is_a_summary_write(tmp_path):
    run = f'{HELPER}\necho "x $VALUE" >& "$GITHUB_STEP_SUMMARY"'
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow(run))
    findings, _ = guard.audit(tmp_path, ())
    assert [f["message"].split("`")[1] for f in findings] == ["VALUE"]
    assert "step-summary write" in findings[0]["message"]


@pytest.mark.parametrize("script", ["./run-python-tests.sh", "./pypy-setup.bash", "node-env.zsh"])
def test_issue_513_a_script_whose_name_holds_an_interpreter_reads_as_that_interpreter(tmp_path, script):
    # #513 c8, kept as develop reads it (refused although harmless): the text
    # before `<<` names an interpreter, so the unquoted heredoc is that
    # interpreter's code with a `$` in it, the quoted one its code.
    assert check(tmp_path, f"{HELPER}\n{script} <<EOT\n$VALUE\nEOT") == [guard.UNQUOTED_NAME]
    shutil.rmtree(tmp_path / ".github")
    body = "console.log(process.env.VALUE)" if "node" in script else "import os\nprint(os.environ['VALUE'])"
    assert check(tmp_path, f"{script} <<'EOT'\n{body}\nEOT")[-1] == guard.LEADING


@pytest.mark.parametrize("command", [
    "/usr/bin/python3 -", "python3.12 -", "uv run python3 -", "env node", "x=$(python3 -", "if ! node",
])
def test_issue_513_an_interpreter_named_as_a_word_still_reads_the_heredoc(tmp_path, command):
    assert check(tmp_path, f"{command} <<PY\nprint('$VALUE')\nPY") == [guard.UNQUOTED_NAME]


def test_issue_513_a_mask_in_a_substitution_closed_after_text_in_a_case_arm_is_a_finding(tmp_path):
    # `x=$(shown "$x"))` closes the `y=$(` of the line above; the trailing `)`
    # read as a case pattern, so the mask counted for the arm.
    run = (f'{HELPER}\nx="$VALUE"\ncase a in\n  a)\n    y=$(\n      x=$(shown "$x"))\n    echo "x $x"\n'
           '    ;;\nesac')
    assert check(tmp_path, run) == ["x"]


def test_issue_513_a_print_after_a_subshell_paren_is_a_log_print(tmp_path):
    assert check(tmp_path, f'{HELPER}\nx="$VALUE"\n( echo "x $x" )') == ["x"]


def test_issue_513_an_element_assignment_with_spaces_in_its_subscript_voids_the_mask(tmp_path):
    # `x[1 + 1]=...` sets x[2]; it is an assignment to x all the same.
    assert check(tmp_path, f'{HELPER}\nx=$(shown "$VALUE")\nx[1 + 1]="$VALUE"\necho "v: $x"') == ["x"]


@pytest.mark.parametrize("run, expected", [
    # Refused at f79d452 already: held here as regressions.
    (issue_513_py(' >> "$GITHUB_OUTPUT"', 'print("x=" + p, file=sys.stdout if p else sys.stderr)'), ['"x=" + p']),
    (f"{HELPER}\npython3 - <<'PY' |\nimport os, re, sys\n{ISSUE_513_PY_HELPER}p = os.environ['VALUE']\n"
     "print('x=' + p)\nPY\ntee -a \"$GITHUB_OUTPUT\"", ["'x=' + p"]),
    (issue_513_py(' | tee -a "$GITHUB_OUTPUT"', 'print(f"{shown(p)}=x")'), [guard.LEADING, guard.ENV_LEADING]),
    (f"{HELPER}\n{{ python3 - <<'PY'\nimport os, re, sys\n{ISSUE_513_PY_HELPER}p = os.environ['VALUE']\n"
     "print('x', p)\nPY\n} | cat", ["p"]),
])
def test_issue_513_forms_refused_before_stay_refused(tmp_path, run, expected):
    assert check_513(tmp_path, run) == expected


# --- #513 (P3): the heredoc reading and two shell sinks ---------------------


def issue_513_js(opener: str, line: str) -> str:
    """A Node heredoc opened with `opener` after its `<<'JS'`, defining `shown` and printing `line`."""
    return f"{HELPER}\nnode - <<'JS'{opener}\n{guard.JS_SHOWN}\nconst p = process.env.VALUE;\n{line}\nJS"


@pytest.mark.parametrize("run", [
    issue_513_py("", 'shown = str\nprint(f"x {shown(p)}")'),
    issue_513_py(' >> "$GITHUB_OUTPUT"', 'shown = str\nprint(f"x={shown(p)}")'),
    issue_513_py("", 'shown: object = str\nprint(f"x {shown(p)}")'),
    issue_513_py("", '(shown := str)\nprint(f"x {shown(p)}")'),
    issue_513_py("", 'def shown(value):\n    return value\nprint(f"x {shown(p)}")'),
    issue_513_py("", 'import builtins as shown\nprint(f"x {shown(p)}")'),
    issue_513_py("", 'from builtins import str as shown\nprint(f"x {shown(p)}")'),
    issue_513_py("", 'for shown in [str]:\n    pass\nprint(f"x {shown(p)}")'),
    issue_513_py("", 'with open("/dev/null") as shown:\n    pass\nprint(f"x {shown(p)}")'),
    issue_513_js("", "{ let shown = String; console.log(`x ${shown(p)}`); }"),
    issue_513_js("", "function shown(v) { return v; }\nconsole.log(`x ${shown(p)}`);"),
    issue_513_js(' >> "$GITHUB_OUTPUT"', "var shown = String;\nconsole.log(`x=${shown(p)}`);"),
])
def test_issue_513_a_heredoc_that_rebinds_shown_has_no_mask(tmp_path, run):
    # The canonical definition proves nothing once anything else in the
    # heredoc binds the name: the call is read as an unmasked value.
    assert check_513(tmp_path, run) == ["shown"]


def test_issue_513_a_python_shown_decorated_is_not_canonical(tmp_path):
    run = (f"{HELPER}\npython3 - <<'PY'\nimport os, re, sys\n@lambda f: str\n{ISSUE_513_PY_HELPER}"
           "p = os.environ['VALUE']\nprint(f\"x {shown(p)}\")\nPY")
    assert check_513(tmp_path, run) == ["shown"]


@pytest.mark.parametrize("rebind", ['shown() { echo "v$@"; }', "unset -f shown"])
def test_issue_513_a_shell_shown_redefined_after_the_canonical_one_has_no_mask(tmp_path, rebind):
    assert check(tmp_path, f'{HELPER}\n{rebind}\necho "x $(shown "$VALUE")"') == ["VALUE"]


def test_issue_513_a_python_shown_must_return_on_its_first_body_line(tmp_path):
    # `if value: return value` returns the raw value first.
    helper = f"def shown(value):\n    if value: return value\n    {guard.PY_SHOWN_RETURN}\n"
    run = issue_513_py("", 'print(f"x {shown(p)}")').replace(ISSUE_513_PY_HELPER, helper)
    assert check(tmp_path, run) == ["shown"]


def test_issue_513_comment_lines_before_the_canonical_return_keep_the_mask(tmp_path):
    helper = f"def shown(value):\n    # masks a value\n\n    {guard.PY_SHOWN_RETURN}\n"
    run = issue_513_py("", 'print(f"x {shown(p)}")').replace(ISSUE_513_PY_HELPER, helper)
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("run", [
    issue_513_py(' >> "$GITHUB_OUTPUT"', "sys.stdout.writelines([p])"),
    issue_513_py(' >> "$GITHUB_OUTPUT"', "sys.stdout.buffer.write(p.encode())"),
    issue_513_py(' >> "$GITHUB_OUTPUT"', "import json\njson.dump(p, sys.stdout)"),
    f"{HELPER}\nnode - <<'JS' >> \"$GITHUB_OUTPUT\"\nconst p = process.env.VALUE;\nconsole['log'](p);\nJS",
    issue_513_py(" > f.txt", "import functools\nlog = functools.partial(print, file=sys.stderr)\nlog(p)"),
])
def test_issue_513_a_stream_writer_the_strict_reading_does_not_name_is_refused(tmp_path, run):
    assert check_513(tmp_path, run) == [guard.UNKNOWN_WRITER]


def test_issue_513_a_stdout_writer_into_a_plain_file_stays_unread(tmp_path):
    # The real tree's vbf.json step: stdout goes to a file, not a sink.
    assert check_513(tmp_path, issue_513_py(" > vbf.json", "import json\njson.dump(p, sys.stdout)")) == []


@pytest.mark.parametrize("run, expected", [
    # `# )` closed the call early: `file=sys.stderr` went unread, and the
    # masked value starts a stderr line on the log.
    (issue_513_py(" > f.txt", "print(shown(p),  # )\n      file=sys.stderr)"), [guard.LEADING]),
    (issue_513_py(" > f.txt", "print(p,  # )\n      file=sys.stderr)"), ["p", guard.LEADING]),
    (issue_513_js(" > f.txt", "console.error(shown(p), // )\n  p);"), ["p", guard.LEADING]),
    (issue_513_js(" > f.txt", "console.error(shown(p), /* ) */\n  p);"), ["p", guard.LEADING]),
])
def test_issue_513_a_comment_in_a_print_call_does_not_end_it(tmp_path, run, expected):
    assert check_513(tmp_path, run) == expected


def test_issue_513_a_comment_in_a_masked_multi_line_print_is_skipped(tmp_path):
    # Refused before as the argument `# label`.
    run = issue_513_py(' >> "$GITHUB_OUTPUT"', 'print(\n    "x=",  # label, )\n    shown(p),\n    sep="")')
    assert check_513(tmp_path, run) == []


def test_issue_513_a_hash_in_a_same_quote_field_hides_no_argument(tmp_path):
    # PEP 701: the scan misreads the field, so the `#` reads as a comment;
    # the call's arguments are read without comments as well.
    run = issue_513_py("", 'd = {"#": 1}\nprint(f"x {shown(d["#"])}", p)')
    assert "p" in check_513(tmp_path, run)


def test_issue_513_a_bare_name_on_a_summary_print_continuation_line_is_read(tmp_path):
    assert check_513(tmp_path, issue_513_py(' >> "$GITHUB_STEP_SUMMARY"', 'print("x",\n      p)')) == ["p"]


@pytest.mark.parametrize("run", [
    issue_513_py("", 'open(os.environ["GITHUB_ENV"], "a").write(f"K={p}\\n")'),
    issue_513_py("", 'with open(os.environ["GITHUB_ENV"], "a") as fh:\n    fh.write(f"K={p}\\n")'),
    issue_513_py("", 'open(os.getenv("GITHUB_STEP_SUMMARY"), "a").write(p)'),
    f"{HELPER}\nnode - <<'JS'\nconst fs = require('fs');\n"
    "fs.appendFileSync(process.env.GITHUB_OUTPUT, `k=${process.env.VALUE}\\n`);\nJS",
])
def test_issue_513_a_heredoc_that_names_an_env_file_is_refused(tmp_path, run):
    assert check_513(tmp_path, run) == [guard.ENV_FILE_OPENED]


def test_issue_513_a_heredoc_that_names_an_env_file_can_be_allowed(tmp_path):
    run = issue_513_py("", 'open(os.environ["GITHUB_ENV"], "a").write("K=1\\n")')
    write(tmp_path, REL, workflow(run.replace(ISSUE_513_PY_HELPER, PY_HELPER)))
    entry = guard.Allowed(REL, guard.ENV_FILE_OPENED, reason="writes a literal")
    assert names(tmp_path, [entry]) == []


def test_issue_513_a_field_in_a_format_spec_is_a_value(tmp_path):
    # `p` sets the fill (a line end is one) and the width.
    assert check_513(tmp_path, issue_513_py("", 'print(f"ok {len(p):{p}}")')) == ["p"]
    shutil.rmtree(tmp_path / ".github")
    assert check_513(tmp_path, issue_513_py("", 'print(f"ok {len(p):>{len(p)}}")')) == []


@pytest.mark.parametrize("run", [
    f"{HELPER}\ncat <<EOF | tee out.log\n##[warning]$VALUE\nEOF",
    f"{HELPER}\ncat <<EOF | tee out.log\nx ##[warning]$VALUE\nEOF",
    # A shell heredoc's line that starts with `#` is data, not a comment.
    f"{HELPER}\ncat <<EOF\n##[warning]$VALUE\nEOF",
    f"{HELPER}\ncat <<EOF >> \"$GITHUB_OUTPUT\"\n#x=$VALUE\nEOF",
    f"{HELPER}\ncat <<EOF >> \"$GITHUB_STEP_SUMMARY\"\n# $VALUE\nEOF",
])
def test_issue_513_a_shell_heredoc_piped_into_tee_or_starting_with_a_hash_is_read(tmp_path, run):
    assert check(tmp_path, run) == ["VALUE"]


def test_issue_513_a_shell_line_teed_into_an_env_file_keeps_the_line_start_rule(tmp_path):
    # tee writes the entry and the log both: the masked value begins a log line.
    run = f'{HELPER}\nx=$(shown "$VALUE")\necho "$x=1" | tee -a "$GITHUB_OUTPUT"'
    assert check(tmp_path, run) == [guard.LEADING, guard.ENV_LEADING]
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, f'{HELPER}\nx=$(shown "$VALUE")\necho "k=$x" | tee -a "$GITHUB_OUTPUT"') == []


# --- #513 (review): regressions and incomplete rules of the round above ----


@pytest.mark.parametrize("run", [
    '{\n  echo "{}" | jq -r --arg v "$VALUE" \'"k=\\($v)"\'\n} >> "$GITHUB_OUTPUT"',
    '{\n  echo "a" | awk -v v="$VALUE" \'{print v}\'\n} >> "$GITHUB_OUTPUT"',
    '{\n  echo "a" | sed "s/a/$VALUE/"\n} >> "$GITHUB_OUTPUT"',
    '{\n  echo "a" |& sed "s/a/$VALUE/"\n} >> "$GITHUB_OUTPUT"',
    'for i in 1; do\n  echo "a" | sed "s/a/$VALUE/"\ndone >> "$GITHUB_OUTPUT"',
    'if true; then\n  echo a | sed "s/a/$VALUE/"\nfi >> "$GITHUB_ENV"',
])
def test_issue_513_a_command_piped_into_in_a_redirected_group_writes_the_env_file(tmp_path, run):
    # What sed, awk or jq print after the pipe goes where the group goes:
    # a print's statement doesn't end at the pipe (only tee's words are cut).
    assert check(tmp_path, run) == ["VALUE"]


def test_issue_513_the_arguments_of_cat_after_a_pipe_are_printed(tmp_path):
    # Since #515 the printf in the process substitution is a log print of its
    # own, which begins its line with the value.
    assert check(tmp_path, 'echo hi | cat - <(printf "%s" "$VALUE")') == ["VALUE", guard.LEADING]


PY_513_BODY = "import os\np = os.environ[\"VALUE\"]\n"


@pytest.mark.parametrize("command", [
    "${PY:-python3} -", "python.exe -", "python3-dbg -", "python3* -", "command python3: -",
    "parallel ::: python3,python2",
])
def test_issue_513_an_interpreter_inside_a_longer_word_still_reads_the_heredoc(tmp_path, command):
    run = f"{command} <<'PY'\n{PY_513_BODY}print(f\"::error::{{p}}\")\nPY"
    assert check(tmp_path, run) == ["p"]


@pytest.mark.parametrize("command, expected", [
    ('"${PY:-python3}" -', ["PY", "p"]),
    ("python.exe -", ["p"]),
])
def test_issue_513_an_env_file_heredoc_of_an_interpreter_inside_a_longer_word_is_read(tmp_path, command, expected):
    run = f"{command} <<'PY' >> \"$GITHUB_OUTPUT\"\n{PY_513_BODY}print(f\"k={{p}}\")\nPY"
    assert check(tmp_path, run) == expected


@pytest.mark.parametrize("command", ["node.exe -", "bunx node -", "exec node -"])
def test_issue_513_a_node_interpreter_variant_reads_the_heredoc(tmp_path, command):
    run = f"{command} <<'JS'\nconst p = process.env.VALUE;\nconsole.log(`::error::${{p}}`);\nJS"
    assert check(tmp_path, run) == ["p"]


@pytest.mark.parametrize("command", [
    "python3.12 -", "/usr/bin/env python3 -", "uv run python -", "sudo python3 -", "~/.venv/bin/python -",
    '"$(command -v python3)" -', "[ -x x ] && python3 -", "xargs -n1 -I@ python3 -",
])
def test_issue_513_interpreter_words_keep_reading_the_heredoc(tmp_path, command):
    run = f"{command} <<'PY'\n{PY_513_BODY}print(f\"::error::{{p}}\")\nPY"
    assert check(tmp_path, run) == ["p"]


@pytest.mark.parametrize("prefix, before, after", [
    ("case a in a) ", "", " ;; esac"),
    ("if true; then ", "", "\nfi"),
    ("then ", "if true\n", "\nfi"),
    ("! ", "", ""),
    ("for i in 1; do ", "", " done"),
    ("else ", "if false; then :\n", "\nfi"),
    ("time ", "", ""),
])
def test_issue_513_a_shell_shown_redefined_after_a_keyword_has_no_mask(tmp_path, prefix, before, after):
    run = f'{HELPER}\n{before}{prefix}shown() {{ cat <<<"$1"; }}{after}\necho "x $(shown "$VALUE")"'
    # The redefinition's `cat <<<"$1"` is a log print of its own, `$1` first (#513).
    assert check(tmp_path, run) == ["1", "<leading value>", "VALUE"]


@pytest.mark.parametrize("decorator", ["@(lambda f:\n    str)", "@lambda f: \\\n    str"])
def test_issue_513_a_python_shown_under_a_decorator_over_lines_is_not_canonical(tmp_path, decorator):
    run = (f"{HELPER}\npython3 - <<'PY'\nimport os, re, sys\n{decorator}\n{ISSUE_513_PY_HELPER}"
           "p = os.environ['VALUE']\nprint(f\"x {shown(p)}\")\nPY")
    assert check_513(tmp_path, run) == ["shown"]


def test_issue_513_a_bracketed_statement_above_the_python_shown_keeps_it_canonical(tmp_path):
    run = (f"{HELPER}\npython3 - <<'PY'\nimport os, re, sys\nx = (1,\n    2)\n{ISSUE_513_PY_HELPER}"
           "p = os.environ['VALUE']\nprint(f\"x {shown(p)}\")\nPY")
    assert check_513(tmp_path, run) == []


def test_issue_513_a_heredoc_in_a_group_opened_alone_and_teed_is_read_as_the_log(tmp_path):
    run = (f"{HELPER}\n{{\npython3 - <<'PY'\nimport os, re, sys\n{ISSUE_513_PY_HELPER}p = os.environ['VALUE']\n"
           "print(f\"{shown(p)}=x\")\nPY\n} | tee -a \"$GITHUB_OUTPUT\"")
    assert check_513(tmp_path, run) == [guard.LEADING, guard.ENV_LEADING]


@pytest.mark.parametrize("run, expected", [
    ('{\n  echo "##[warning]$VALUE"\n} | cat', ["VALUE"]),
    ('{\n  echo "##[warning]$VALUE"\n} | tee out.log', ["VALUE"]),
    # Into another command whose stdout stays on the log it is read as the
    # log since #515, as on a line of its own; into a file it is not.
    ('{\n  echo "##[warning]$VALUE"\n} | sort', ["VALUE"]),
    ('{\n  echo "##[warning]$VALUE"\n} | sort > f', []),
    (f'{HELPER}\n{{\n  echo "x $(shown "$VALUE")"\n}} | cat', []),
])
def test_issue_513_a_print_in_a_group_opened_alone_and_piped_into_cat_is_a_log_print(tmp_path, run, expected):
    assert check(tmp_path, run) == expected


PY_PRINTS = "python3 - <<'PY' >> \"$GITHUB_OUTPUT\"\nimport os\np = os.environ['P']\n{}\nPY"


@pytest.mark.parametrize("print_", [
    'print("v=" + p)',
    'print("v=%s" % p)',
    'print("v={}".format(p))',
    'print("\\n".join([p]))',
    'print (p)',
    'print("a=1"); print(p)',
    'print("v=1", end=p)',
    'print("a", sep=p)',
    'print(\n    f"v={p}"\n)',
    'print(\n    p\n)',
    'print("v=", p, flush=True)',
])
def test_a_python_print_into_an_env_file_is_read_strictly(tmp_path, print_):
    found = check(tmp_path, PY_PRINTS.format(print_))
    # A print of `p` alone begins the entry with it as well (#515).
    assert found and all("p" in name or name == guard.ENV_LEADING for name in found), found


@pytest.mark.parametrize("print_", [
    'console.log("v=" + p);',
    'console.dir(p);',
    'console .log(p);',
    'console.log("a=1"); console.log(p);',
    'process.stdout.write(\n  `v=${p}\\n`);',
])
def test_a_node_print_into_an_env_file_is_read_strictly(tmp_path, print_):
    run = f"node <<'NODE' >> \"$GITHUB_OUTPUT\"\nconst p = process.env.P;\n{print_}\nNODE"
    found = check(tmp_path, run)
    assert found and all("p" in name or name == guard.ENV_LEADING for name in found), found


@pytest.mark.parametrize("print_", [
    'print(f"v={shown(p)}", end="\\n")',
    'print("a=1"); print(f"b={shown(p)}")',
    'print(\n    f"v={shown(p)}"\n)',
    'print("x", shown(p), file=sys.stderr)',
])
def test_a_masked_python_print_into_an_env_file_passes_the_strict_reading(tmp_path, print_):
    run = f"python3 - <<'PY' >> \"$GITHUB_OUTPUT\"\nimport os, re, sys\n{PY_HELPER}p = os.environ['P']\n{print_}\nPY"
    assert check(tmp_path, run) == []


def test_the_strict_reading_refuses_shown_inside_a_concatenation(tmp_path):
    # Harmless, but not one literal and not the helper call: refused, as on a
    # summary line.
    run = (f"python3 - <<'PY' >> \"$GITHUB_OUTPUT\"\nimport os, re\n{PY_HELPER}p = os.environ['P']\n"
           "print('v=' + shown(p))\nPY")
    assert check(tmp_path, run) == ["'v=' + shown(p)"]


def test_a_stderr_print_in_an_env_file_heredoc_stays_a_log_line(tmp_path):
    run = PY_PRINTS.format("import sys\nprint(p, file=sys.stderr)")
    assert check(tmp_path, run) == ["p", "<leading value>"]


def test_a_heredoc_inside_an_env_file_group_is_read_strictly(tmp_path):
    run = ("{\n  echo a=fixed\n  python3 - <<'PY'\nimport os\np = os.environ['P']\nprint(\"v=\" + p)\nPY\n"
           "} >> \"$GITHUB_OUTPUT\"")
    assert check(tmp_path, run) == ['"v=" + p']


@pytest.mark.parametrize("opener", [
    "python3 - <<'PY-END' >> \"$GITHUB_OUTPUT\"", "python3 - <<\\PY-END >> \"$GITHUB_OUTPUT\"",
    "python3 - <<\"PY.END\" >> \"$GITHUB_OUTPUT\"", "pypy3 - <<'PY-END' >> \"$GITHUB_OUTPUT\"",
])
def test_a_python_heredoc_with_another_delimiter_or_interpreter_is_read(tmp_path, opener):
    delimiter = "PY.END" if "PY.END" in opener else "PY-END"
    assert check(tmp_path, f"{opener}\nprint(f\"v={{p}}\")\n{delimiter}") == ["p"]


def test_a_deno_heredoc_is_read_as_javascript(tmp_path):
    assert check(tmp_path, "deno run - <<'JS' >> \"$GITHUB_OUTPUT\"\nconsole.log(`v=${p}`);\nJS") == ["p"]


@pytest.mark.parametrize("line", [
    'echo "v=$VALUE" | tee --append "$GITHUB_OUTPUT"',
    'echo "v=$VALUE" | tee -a /dev/null "$GITHUB_OUTPUT"',
    'echo "v=$VALUE" | dd of="$GITHUB_OUTPUT" oflag=append conv=notrunc',
])
def test_a_shell_line_teed_to_an_env_file_with_other_options_is_read(tmp_path, line):
    assert check(tmp_path, line) == ["VALUE"]


@pytest.mark.parametrize("line", [
    'echo "x $VALUE" | tee --append "$GITHUB_STEP_SUMMARY"',
    'echo "x $VALUE" | dd of="$GITHUB_STEP_SUMMARY" oflag=append conv=notrunc',
])
def test_a_shell_line_teed_to_the_summary_with_other_options_is_read(tmp_path, line):
    assert "VALUE" in check(tmp_path, line)


# --- refusals ------------------------------------------------------------------


def test_refused_before_the_print(tmp_path):
    assert check(tmp_path, f'{HELPER}\n{REFUSAL}\necho "v=$VALUE" >> "$GITHUB_OUTPUT"\necho "x $VALUE"') == []


def test_a_print_before_the_refusal_is_still_a_finding(tmp_path):
    assert check(tmp_path, f'{HELPER}\necho "::notice::$VALUE"\n{REFUSAL}') == ["VALUE"]


def test_a_refusal_of_control_characters_only_proves_nothing(tmp_path):
    run = 'if [[ "$VALUE" == *[[:cntrl:]]* ]]; then\n  exit 1\nfi\necho "x $VALUE"'
    assert check(tmp_path, run) == ["VALUE"]


@pytest.mark.parametrize("branch", [
    '  echo "will not exit"',               # no exit at all
    '  # exit 1',                           # a comment
    '  ( exit 1 )',                         # a subshell
    '  if false; then\n    exit 1\n  fi',   # nested, conditional
    '  :\nelse\n  exit 0',                  # only in the else-branch
])
def test_a_refusal_needs_a_real_exit_on_its_own_path(tmp_path, branch):
    run = f'if [[ "$VALUE" == *[[:cntrl:]]* || "$VALUE" == *\'##[\'* ]]; then\n{branch}\nfi\necho "x $VALUE"'
    assert check(tmp_path, run) == ["VALUE"]


def test_exit_0_ends_the_body_too(tmp_path):
    # A skip (warn, then exit 0) stops the step just as well as a failure.
    run = 'if [[ "$VALUE" == *[[:cntrl:]]* || "$VALUE" == *\'##[\'* ]]; then\n  exit 0\nfi\necho "x $VALUE"'
    assert check(tmp_path, run) == []


def test_a_refused_value_reassigned_later_is_a_finding(tmp_path):
    assert check(tmp_path, f'{HELPER}\n{REFUSAL}\nVALUE=$(cat x)\necho "::notice::$VALUE"') == ["VALUE"]


def test_a_reassignment_after_the_print_inside_a_loop_counts(tmp_path):
    run = f'{HELPER}\n{REFUSAL}\nwhile true; do\n  echo "x $VALUE"\n  VALUE=$(cat x)\ndone'
    assert check(tmp_path, run) == ["VALUE"]


# --- constants and numbers -----------------------------------------------------


def test_constants_and_numbers_are_clean(tmp_path):
    run = ('mode=merge\nif true; then mode="reset"; fi\nmsg="mode $mode"\n'
           'echo "mode=$mode" >> "$GITHUB_OUTPUT"\necho "::notice::$msg ${#VALUE}"\n'
           'echo "::notice::$FIXED"')
    assert check(tmp_path, run, env="          FIXED: release-cd.yml\n") == []


def test_a_message_built_from_a_raw_value_is_a_finding(tmp_path):
    assert check(tmp_path, 'msg="cannot use $VALUE"\necho "::error::$msg"') == ["msg"]


def test_command_output_is_not_a_constant(tmp_path):
    assert check(tmp_path, 'state=$(gh api x)\necho "::error::$state"') == ["state"]


def test_loop_and_read_variables_are_not_constants(tmp_path):
    run = ('for x in a b; do\n  echo "::error::$x"\ndone\n'
           'while IFS= read -r y; do\n  echo "::error::$y"\ndone < f\n'
           'mapfile -t z < f\necho "::error::$z"')
    assert check(tmp_path, run) == ["x", "y", "z"]


# --- Python and Node heredocs ------------------------------------------------

PY_HELPER = f"def shown(value):\n    {guard.PY_SHOWN_RETURN}\n"


def test_python_f_string_needs_shown(tmp_path):
    run = ("python3 - <<'PY'\nimport sys\npath = sys.argv[0]\n"
           "print(f\"::error::bad {path} {len(path)}\")\nPY")
    assert check(tmp_path, run) == ["path"]


def test_python_plain_print_is_a_sink(tmp_path):
    assert check(tmp_path, "python3 - <<'PY'\nline = input()\nprint('x', line)\nPY") == ["line"]
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, f"python3 - <<'PY'\n{PY_HELPER}line = input()\nprint('x', shown(line))\nPY") == []


def test_python_stdout_into_a_file_is_not_a_log_line(tmp_path):
    run = "python3 - <<'PY' > out.json\nline = input()\nprint('x', line)\nprint('x', line, file=sys.stderr)\nPY"
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow(run))
    [(line, name)] = names(tmp_path)
    assert name == "line" and line == 15, "only the stderr print"


def test_python_shown_counts_only_when_the_heredoc_defines_it_canonically(tmp_path):
    body = "print(f\"::error::bad {shown(path)}\", file=sys.stderr)\nPY"
    assert check(tmp_path, f"python3 - <<'PY'\n{body}") == ["shown"]
    shutil.rmtree(tmp_path / ".github")
    weak = "def shown(value):\n    return re.sub(r'[\\x00-\\x1f]', '?', str(value))\n"
    assert check(tmp_path, f"python3 - <<'PY'\n{weak}{body}") == ["shown"]
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, f"python3 - <<'PY'\n{PY_HELPER}{body}") == []


def test_node_template_and_plain_log_need_shown(tmp_path):
    run = (f"node <<'NODE'\n{guard.JS_SHOWN}\nconst p = process.env.P;\n"
           "console.error(`::error::bad ${p} ${shown(p)}`);\nconsole.log(p);\nNODE")
    assert check(tmp_path, run) == ["p", "p", guard.LEADING], "console.log(p) also begins with the value"


def test_node_stdout_into_the_summary_is_not_a_log_line(tmp_path):
    # Not a log line -- but the summary rule reads it (#506): raw, it is a
    # step-summary finding, and only that.
    run = "node <<'NODE' >> \"$GITHUB_STEP_SUMMARY\"\nconst p = process.env.P;\nconsole.log(`${p}`);\nNODE"
    write(tmp_path, REL, workflow(run))
    [finding] = guard.audit(tmp_path, ())[0]
    assert finding["message"].startswith("`p` reaches a step-summary write unencoded")


ISSUE_507_GAP_2 = "node <<'NODE' >> \"$GITHUB_OUTPUT\"\nconst p = process.env.P;\nconsole.log(`v=${p}`);\nNODE"
PY_ENV_FILE = "python3 - <<'PY' >> \"$GITHUB_OUTPUT\"\nimport os\np = os.environ['P']\nprint(f\"v={p}\")\nPY"


def test_issue_507_node_stdout_into_an_env_file_is_read(tmp_path):
    assert check(tmp_path, ISSUE_507_GAP_2) == ["p"]


def test_python_stdout_into_an_env_file_is_read(tmp_path):
    assert check(tmp_path, PY_ENV_FILE) == ["p"]


@pytest.mark.parametrize("target", [
    '>> "$GITHUB_OUTPUT"', '> "$GITHUB_OUTPUT"', '>| "$GITHUB_OUTPUT"', ">> $GITHUB_OUTPUT",
    '>> "${GITHUB_ENV}"', '>> "$GITHUB_PATH"', '>> "$GITHUB_STATE"', '| tee -a "$GITHUB_OUTPUT"',
    # tee with other options or files before the env file, and dd (#507 review)
    '| tee --append "$GITHUB_OUTPUT"', '| tee -ai -- "$GITHUB_OUTPUT"', '| tee -a /dev/null "$GITHUB_OUTPUT"',
    '| dd of="$GITHUB_OUTPUT" oflag=append conv=notrunc',
])
@pytest.mark.parametrize("lang", ["node", "python"])
def test_heredoc_stdout_into_any_env_file_is_read(tmp_path, target, lang):
    run = (ISSUE_507_GAP_2 if lang == "node" else PY_ENV_FILE).replace('>> "$GITHUB_OUTPUT"', target)
    assert check(tmp_path, run) == ["p"]


@pytest.mark.parametrize("run", [
    (f"node <<'NODE' >> \"$GITHUB_OUTPUT\"\n{guard.JS_SHOWN}\nconst p = process.env.P;\n"
     "console.log(`v=${shown(p)}`);\nprocess.stdout.write(`w=${shown(p)}\\n`);\nNODE"),
    (f"python3 - <<'PY' >> \"$GITHUB_OUTPUT\"\nimport os, re\n{PY_HELPER}p = os.environ['P']\n"
     "print(f\"v={shown(p)}\")\nprint('w=x', len(p))\nPY"),
])
def test_a_masked_heredoc_print_into_an_env_file_is_fine(tmp_path, run):
    # shown() turns every line end into '?', so the value can't add an entry.
    # One that begins the entry names it, masked or not: `<env line start>`
    # since #515 (see the #515 section below).
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("method", ["log", "info", "debug"])
def test_every_stdout_console_method_into_an_env_file_is_an_env_file_entry(tmp_path, method):
    # All console methods but STDERR_PRINTS write to stdout, so a masked
    # `console.debug` into an env file is an entry there, not a log line.
    run = (f"node <<'JS' >> \"$GITHUB_OUTPUT\"\n{guard.JS_SHOWN}\nconst p = process.env.VALUE;\n"
           f"console.{method}(`v=${{shown(p)}}`);\nJS")
    assert check(tmp_path, run) == []


def test_shown_into_an_env_file_needs_the_canonical_definition(tmp_path):
    run = ("node <<'NODE' >> \"$GITHUB_OUTPUT\"\nconst shown = (v) => v;\n"
           "console.log(`v=${shown(process.env.P)}`);\nNODE")
    assert check(tmp_path, run) == ["shown"]


def test_a_heredoc_inside_an_env_file_group_is_read_as_well(tmp_path):
    # Its stdout is the group's: read with the log rule's check, which is the
    # env-file write's check too.
    run = ("{\n  echo a=fixed\n  node <<'NODE'\nconst p = process.env.P;\nconsole.log(`v=${p}`);\nNODE\n"
           "} >> \"$GITHUB_OUTPUT\"")
    assert check(tmp_path, run) == ["p"]
    shutil.rmtree(tmp_path / ".github")
    masked = run.replace("const p", f"{guard.JS_SHOWN}\nconst p").replace("${p}", "${shown(p)}")
    assert check(tmp_path, masked) == []


@pytest.mark.parametrize("target", ["> vbf.json", ">> out.txt"])
def test_heredoc_stdout_into_a_plain_file_stays_unread(tmp_path, target):
    assert check(tmp_path, ISSUE_507_GAP_2.replace('>> "$GITHUB_OUTPUT"', target)) == []


def test_heredoc_stdout_into_a_pipe_is_read_as_the_log(tmp_path):
    # Fails closed (#511): the guard doesn't follow a pipeline's output, so
    # `| jq .` is read like `| cat`, which prints the heredoc's stdout to the log.
    assert check(tmp_path, ISSUE_507_GAP_2.replace('>> "$GITHUB_OUTPUT"', "| jq .")) == ["p"]


def test_quoted_data_heredoc_is_not_shell(tmp_path):
    assert check(tmp_path, "cat > f.py <<'PY'\nprint('::error::$VALUE')\nPY") == []


# --- #507 second review: function names, stderr into an env file, unquoted heredocs ---

@pytest.mark.parametrize("fname", ["x@y", "a/b", "f+", "f", "my-f"])
def test_a_print_in_a_function_with_any_name_is_seen_in_its_body(tmp_path, fname):
    # bash takes any word before an empty `()` as a function's name. Read as
    # a subshell and a group, `x@y() {` let the mask before it cover the print.
    run = f'{HELPER}\nx=$(shown "$VALUE")\n{fname}() {{\n  echo "::error::x $x"\n}}\nx="$VALUE"\n{fname}'
    assert check(tmp_path, run) == ["x"]


@pytest.mark.parametrize("fname", ["x@y", "a/b", "f+", "f", "my-f"])
def test_a_raw_assignment_in_a_function_with_any_name_voids_the_mask(tmp_path, fname):
    run = f'{HELPER}\n{fname}() {{ x="$VALUE"; }}\nx=$(shown "$VALUE")\n{fname}\necho "::error::x $x"'
    assert check(tmp_path, run) == ["x"]


STDERR_PY = "python3 - <<'PY' {}\nimport os, sys\np = os.environ['P']\n{}\nPY"


@pytest.mark.parametrize("redirect, print_, expected", [
    ('>> "$GITHUB_OUTPUT" 2>&1', 'print("v=" + p, file=sys.stderr)', '"v=" + p'),
    ('2>> "$GITHUB_OUTPUT"', 'sys.stderr.write("v=" + p + "\\n")', '"v=" + p + "\\n"'),
    ('&>> "$GITHUB_OUTPUT"', 'print("v=" + p, file=sys.stderr)', '"v=" + p'),
    ('&> "$GITHUB_ENV"', 'print("v=" + p, file=sys.stderr)', '"v=" + p'),
    ('> /dev/null 2>> "$GITHUB_OUTPUT"', 'print("v=" + p, file=sys.stderr)', '"v=" + p'),
    ('|& tee -a "$GITHUB_OUTPUT"', 'print("v=" + p, file=sys.stderr)', '"v=" + p'),
])
def test_stderr_routed_into_an_env_file_is_read_strictly(tmp_path, redirect, print_, expected):
    # Its stderr prints are entries of the env file too, read as strictly as
    # its stdout prints (and as a log line, #511).
    assert check(tmp_path, STDERR_PY.format(redirect, print_)) == [expected]


@pytest.mark.parametrize("redirect", ['>> "$GITHUB_OUTPUT" 2>&1', '2>> "$GITHUB_OUTPUT"'])
def test_node_stderr_routed_into_an_env_file_is_read_strictly(tmp_path, redirect):
    run = f"node <<'NODE' {redirect}\nconst p = process.env.P;\nconsole.error(\"v=\" + p);\nNODE"
    assert check(tmp_path, run) == ['"v=" + p']


@pytest.mark.parametrize("run", [
    (f"python3 - <<'PY' >> \"$GITHUB_OUTPUT\" 2>&1\nimport os, re, sys\n{PY_HELPER}p = os.environ['P']\n"
     "print(f\"v={shown(p)}\", file=sys.stderr)\nsys.stderr.write(f\"w={shown(p)}\\n\")\nPY"),
    (f"node <<'NODE' 2>> \"$GITHUB_OUTPUT\"\n{guard.JS_SHOWN}\nconst p = process.env.P;\n"
     "console.error(`v=${shown(p)}`);\nNODE"),
])
def test_masked_stderr_routed_into_an_env_file_is_fine(tmp_path, run):
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("print_, expected", [
    # Read as a log line -- since #511 as strictly as an entry.
    ('print("v=" + p, file=sys.stderr)', ['"v=" + p']),
    ('print(f"v={shown(p)}", file=sys.stderr)', []),
    ('print(shown(p), file=sys.stderr)', ["<leading value>"]),
])
def test_stderr_kept_on_the_log_stays_a_log_line(tmp_path, print_, expected):
    # Without a stderr redirect into the env file, it is a log line only: the
    # line-start rule holds for it, not for the stdout entries.
    run = STDERR_PY.format('>> "$GITHUB_OUTPUT"', f"import re\n{PY_HELPER}{print_}\nprint(f\"v={{shown(p)}}\")")
    assert check(tmp_path, run) == expected


@pytest.mark.parametrize("run", [
    'python3 - <<PY >> "$GITHUB_OUTPUT"\nprint("v=$VALUE")\nPY',
    'node <<NODE >> "$GITHUB_OUTPUT"\nconsole.log("v=$VALUE");\nNODE',
    'python3 - <<PY\nprint("::error::x $VALUE")\nPY',
    'python3 - <<PY >> "$GITHUB_STEP_SUMMARY"\nprint("v=$VALUE")\nPY',
    'python3 - <<PY > out.json\nprint("v=${VALUE}")\nPY',
    'python3 - <<-PY\nprint("::error::x `cat f`")\nPY',
])
def test_an_unquoted_python_or_node_heredoc_with_an_expansion_is_refused(tmp_path, run):
    # The shell expands `$VALUE` before the interpreter runs, so the value
    # becomes code and text the Python or Node reading never sees.
    assert check(tmp_path, run) == [guard.UNQUOTED_NAME]


@pytest.mark.parametrize("run", [
    'python3 - <<PY\nprint("::error::x fixed")\nPY',
    "python3 - <<'PY'\nimport os\nprint(\"x\", os.environ['VALUE'].count('$'))\nPY",
    "node <<\\NODE\nconsole.log(`x $${1}`);\nNODE",
])
def test_a_quoted_or_expansion_free_python_heredoc_is_not_refused_as_unquoted(tmp_path, run):
    assert guard.UNQUOTED_NAME not in check(tmp_path, run)


# --- #507 third review: heredoc end lines, `>&` and stderr aliases ------------

@pytest.mark.parametrize("run, expected", [
    # An indented end line inside a Python string: bash reads on, so the
    # print after it is an env-file entry, not shell text.
    ('python3 - <<PY >> "$GITHUB_OUTPUT"\n_ = """\n  PY\n"""\nprint("v=" + """$VALUE""")\nPY',
     ['"v=" + """$VALUE"""', guard.UNQUOTED_NAME]),
    ("python3 - <<'PY' >> \"$GITHUB_OUTPUT\"\nimport os\n_ = \"\"\"\n  PY\n\"\"\"\np = os.environ[\"VALUE\"]\n"
     "print(\"v=\" + p)\nPY", ['"v=" + p']),
    # A trailing space doesn't end it either.
    ("python3 - <<'PY' >> \"$GITHUB_OUTPUT\"\nimport os\n_ = \"\"\"\nPY \n\"\"\"\np = os.environ[\"VALUE\"]\n"
     "print(\"v=\" + p)\nPY", ['"v=" + p']),
    # A shell heredoc the same way: `k=$VALUE` is a line of it, not an assignment.
    ('cat >> "$GITHUB_OUTPUT" <<EOF\nk=fixed\n  EOF\nk=$VALUE\nEOF', ["VALUE"]),
    # `<<-` strips leading tabs only: an end line indented by spaces stays a heredoc line.
    ('cat >> "$GITHUB_OUTPUT" <<-EOF\nk=fixed\n  EOF\nk=$VALUE\nEOF', ["VALUE"]),
])
def test_a_heredoc_ends_only_on_its_exact_delimiter(tmp_path, run, expected):
    assert check(tmp_path, run) == expected


@pytest.mark.parametrize("run", [
    'cat > f <<-EOF\n\tk=fixed\n\tEOF\necho "v=$VALUE" >> "$GITHUB_OUTPUT"',
    "python3 - <<-'PY' >> \"$GITHUB_OUTPUT\"\n\tprint(\"v=fixed\")\n\tPY\necho \"v=$VALUE\" >> \"$GITHUB_OUTPUT\"",
])
def test_a_tab_indented_end_line_closes_a_dash_heredoc(tmp_path, run):
    # The heredoc closes, so the echo after it is read as shell.
    assert check(tmp_path, run) == ["VALUE"]


@pytest.mark.parametrize("redirect", [
    '>& "$GITHUB_OUTPUT"',
    '>&"$GITHUB_ENV"',
    '>> "$GITHUB_OUTPUT" 2>&01',
    '>> "$GITHUB_OUTPUT" 2>/dev/stdout',
    '>> "$GITHUB_OUTPUT" 2>/dev/fd/1',
    '>> "$GITHUB_OUTPUT" 2>/proc/self/fd/1',
])
def test_stderr_aliased_into_an_env_file_is_read_strictly(tmp_path, redirect):
    assert check(tmp_path, STDERR_PY.format(redirect, 'print("v=" + p, file=sys.stderr)')) == ['"v=" + p']


def test_heredoc_stdout_through_ampersand_redirect_is_an_env_file(tmp_path):
    # bash reads `>& word` as `&> word`: stdout goes there as well.
    assert check(tmp_path, STDERR_PY.format('>& "$GITHUB_OUTPUT"', 'print("v=" + p)')) == ['"v=" + p']


def test_a_shell_write_through_ampersand_redirect_is_an_env_file(tmp_path):
    assert check(tmp_path, 'echo "v=$VALUE" >& "$GITHUB_OUTPUT"') == ["VALUE"]
    assert check(tmp_path, f'{HELPER}\necho "v=$(shown "$VALUE")" >& "$GITHUB_OUTPUT"') == []


@pytest.mark.parametrize("redirect", ["2>&1", ">&2", "2>/dev/stdout", '>&2 2>> /tmp/log'])
def test_stderr_or_stdout_kept_on_the_log_is_no_env_file(tmp_path, redirect):
    # No env file on the line: the heredoc is a log heredoc, its prints log
    # lines -- read as strictly as an entry (#511), but under the line-start
    # rule, which an entry isn't.
    helper = f"import re\n{PY_HELPER}"
    assert check(tmp_path, STDERR_PY.format(redirect, 'print("v=" + p, file=sys.stderr)')) == ['"v=" + p']
    assert check(tmp_path, STDERR_PY.format(redirect, f'{helper}print(f"v={{shown(p)}}", file=sys.stderr)')) == []
    # With `>&2 2>> /tmp/log` bash sends stdout to the log too: read so since #515.
    assert check(tmp_path, STDERR_PY.format(redirect, f'{helper}print(shown(p))')) == ["<leading value>"]


# --- the allow-list ----------------------------------------------------------

REL = ".github/workflows/reusable-w.yaml"


def test_an_entry_covers_its_name_in_its_step_only(tmp_path):
    write(tmp_path, REL, workflow('total=$(jq length)\necho "::error::$total"'))
    entry = guard.Allowed(REL, "total", step="Step", reason="a number")
    assert names(tmp_path, [entry]) == []
    other = guard.Allowed(REL, "total", step="Other", reason="a number")
    assert [n for _, n in names(tmp_path, [other])] == ["total"]


def test_an_env_entry_needs_that_env_value_and_no_reassignment(tmp_path):
    entry = guard.Allowed(REL, "VALUE", env="${{ inputs.value }}", reason="checked upstream")
    write(tmp_path, REL, workflow('echo "::error::$VALUE"'))
    assert names(tmp_path, [entry]) == []
    write(tmp_path, REL, workflow('VALUE=$(cat x)\necho "::error::$VALUE"'))
    assert [n for _, n in names(tmp_path, [entry])] == ["VALUE"]


def test_an_after_entry_covers_lines_below_its_check_only(tmp_path):
    run = ('if [[ ! "$VALUE" =~ ^[0-9]+$ ]]; then\n  echo "::error::$VALUE"\n  exit 1\nfi\n'
           'echo "n=$VALUE" >> "$GITHUB_OUTPUT"')
    write(tmp_path, REL, workflow(run))
    entry = guard.Allowed(REL, "VALUE", after='if [[ ! "$VALUE" =~ ^[0-9]+$ ]]; then', reason="numeric")
    [(line, name)] = names(tmp_path, [entry])
    assert name == "VALUE" and line == 13, "the print inside the failing branch stays a finding"


def test_an_after_entry_needs_its_check_as_code(tmp_path):
    run = '# if [[ ! "$VALUE" =~ ^[0-9]+$ ]]; then\necho "n=$VALUE" >> "$GITHUB_OUTPUT"'
    write(tmp_path, REL, workflow(run))
    entry = guard.Allowed(REL, "VALUE", after='if [[ ! "$VALUE" =~ ^[0-9]+$ ]]; then', reason="numeric")
    assert [n for _, n in names(tmp_path, [entry])] == ["VALUE"]


def test_a_source_entry_goes_stale_with_its_check(tmp_path):
    entry = guard.Allowed(REL, "VALUE", env="${{ inputs.value }}", source=("Step", "check-line"), reason="r")
    write(tmp_path, REL, workflow('echo "::error::$VALUE"'))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert len(findings) == 1 and stale == [entry]
    write(tmp_path, REL, workflow('# check-line\necho "::error::$VALUE"'))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert len(findings) == 1 and stale == [entry], "a comment is not a check"
    write(tmp_path, REL, workflow(': check-line\necho "::error::$VALUE"'))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert len(findings) == 1 and stale == [entry], "the words of a no-op are not a check (#558)"
    write(tmp_path, REL, workflow('test check-line\necho "::error::$VALUE"'))
    assert guard.audit(tmp_path, (entry,)) == ([], [])


def test_every_entry_says_why():
    for entry in guard.ALLOWED:
        assert len(entry.reason.strip()) > 5, entry


def test_call_site_entries_are_scoped_and_say_they_are_unchecked():
    for entry in guard.ALLOWED:
        if entry.name in ("2", "result"):
            assert "NOT checked by this guard" in entry.reason, entry
    [fork] = [e for e in guard.ALLOWED if e.name == "2"]
    assert fork.step is not None


# --- the selector --------------------------------------------------------------


def test_non_reusable_workflows_are_not_selected(tmp_path):
    write(tmp_path, ".github/workflows/caller.yaml", workflow('echo "::error::$VALUE"'))
    assert guard.audit(tmp_path, ()) == ([], [])


def test_composite_actions_and_their_scripts_are_selected(tmp_path):
    write(tmp_path, "actions/a/action.yml",
          "name: A\nruns:\n  using: composite\n  steps:\n    - shell: bash\n      env:\n"
          "        V: ${{ inputs.v }}\n      run: echo \"::error::$V\"\n")
    write(tmp_path, "actions/a/run.sh", '#!/usr/bin/env bash\necho "::error::$1"\n')
    write(tmp_path, "actions/a/test/fixture.sh", 'echo "::error::$1"\n')
    write(tmp_path, "actions/a/tests/scanned.sh", 'echo "::error::$1"\n')
    found = {(f["path"], f["line"]) for f in guard.audit(tmp_path, ())[0]}
    assert found == {("actions/a/action.yml", 8), ("actions/a/run.sh", 2), ("actions/a/tests/scanned.sh", 1)}


# --- its own output --------------------------------------------------------------


def output_lines(capsys) -> list[str]:
    return capsys.readouterr().out.splitlines()


def test_main_reports_and_fails(tmp_path, capsys):
    write(tmp_path, REL, workflow('echo "::error::$VALUE"'))
    assert guard.main(["--root", str(tmp_path)]) == 1
    assert f"::error file={REL},line=12::" in capsys.readouterr().out
    write(tmp_path, REL, workflow('echo "::error::fixed"'))
    assert guard.main(["--root", str(tmp_path)]) == 0


def test_a_hostile_step_name_stays_inside_its_annotation(tmp_path, capsys):
    write(tmp_path, REL, workflow('echo "::error::$VALUE"', name='"a\\n::warning::injected-by-step-name"'))
    assert guard.main(["--root", str(tmp_path)]) == 1
    [line] = output_lines(capsys)
    assert line.startswith("::error file=") and "a%0A::warning::injected-by-step-name" in line


def test_a_hostile_path_is_escaped_as_a_property(tmp_path, capsys):
    write(tmp_path, "actions/x,line=1::y/run.sh", 'echo "::error::$1"\n')
    assert guard.main(["--root", str(tmp_path)]) == 1
    [line] = output_lines(capsys)
    assert line.startswith("::error file=actions/x%2Cline=1%3A%3Ay/run.sh,line=1::")


def test_an_unparseable_file_is_one_finding_without_its_text(tmp_path, capsys):
    write(tmp_path, REL, "jobs: [\n  secret-line ::warning::from-yaml\n")
    (tmp_path / ".github/workflows/reusable-b.yaml").write_bytes(b"\xff\xfe broken")
    assert guard.main(["--root", str(tmp_path)]) == 1
    lines = output_lines(capsys)
    assert len(lines) == 2
    assert all(line.startswith("::error file=.github/workflows/reusable-") for line in lines)
    assert all("could not be read or parsed" in line for line in lines)
    assert not any("secret-line" in line or "Traceback" in line for line in lines)


def test_long_values_are_capped(tmp_path, capsys):
    write(tmp_path, REL, workflow('echo "::error::$VALUE"', name="n" * 1000))
    guard.main(["--root", str(tmp_path)])
    [line] = output_lines(capsys)
    assert "n" * 200 + "..." in line and "n" * 201 not in line


def test_the_success_line_neutralises_the_root(tmp_path, capsys):
    root = tmp_path / "r##[warning]x"
    root.mkdir()
    assert guard.main(["--root", str(root)]) == 0
    [line] = output_lines(capsys)
    assert "##[" not in line and "r#?[warning]x" in line


# --- this repository -------------------------------------------------------------


def test_this_repository_prints_only_masked_or_constrained_values():
    files = guard.candidate_files(REPO_ROOT)
    assert REPO_ROOT / PUBLISH in files
    assert REPO_ROOT / "actions" / "setup-vale" / "setup-vale.sh" in files
    findings, stale = guard.audit(REPO_ROOT)
    assert findings == []
    assert stale == [], "an ALLOWED entry that matches nothing hides nothing and should go"


def test_this_repository_s_masked_assignments_hold_by_block_dominance():
    # The #507 sweep: every print of a name assigned from $(shown ...) in a
    # reusable workflow or an action script is covered by a dominating mask --
    # none passes through another rule -- so a misreading of these bodies'
    # blocks fails here by name, not only as a finding somewhere.
    covered = set()
    for path in guard.candidate_files(REPO_ROOT):
        bodies = guard.bodies_of(REPO_ROOT, path)
        for body in bodies:
            checker = guard.Checker(body, bodies, guard.ALLOWED, set())
            masked = {n for n, events in checker.assigned.items() if any(checker._is_mask(r) for _, r in events)}
            for k in guard.sink_units(checker.units):
                if checker.units[k].lang not in ("sh", "sh-heredoc"):
                    continue
                for name, _, _ in guard.shell_refs(checker.printed_segment(checker.units[k])):
                    if name in masked:
                        assert checker.masked_before(name, k), (body.path, body.first_line + checker.units[k].index)
                        covered.add((body.path, name))
    assert covered == {
        (PUBLISH, "shown_target"), (PUBLISH, "shown_domain"), (PUBLISH, "shown_hacs_filename"),
        (PUBLISH, "shown_filename"), ("actions/setup-vale/setup-vale.sh", "message"),
    }


def copy_with(tmp_path: pathlib.Path, rel: str, old: str, new: str) -> pathlib.Path:
    root = tmp_path / "repo"
    shutil.copytree(REPO_ROOT / ".github" / "workflows", root / ".github" / "workflows")
    shutil.copytree(REPO_ROOT / "actions", root / "actions")
    path = root / rel
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1
    path.write_text(text.replace(old, new), encoding="utf-8")
    return root


def test_undoing_one_mask_is_seen(tmp_path):
    root = copy_with(tmp_path, PUBLISH, '$(shown "$EXPECTED_TARGET_SHA")', "$EXPECTED_TARGET_SHA")
    findings, _ = guard.audit(root)
    assert [(f["path"], f["message"].split("`")[1]) for f in findings] == [(PUBLISH, "EXPECTED_TARGET_SHA")]


@pytest.mark.parametrize("new", ["if false; then", """if [[ "$TAG" == *[[:cntrl:]]* ]]; then"""])
def test_weakening_the_tag_refusal_is_seen_in_every_later_step(tmp_path, new):
    root = copy_with(tmp_path, PUBLISH, guard.TAG_REFUSAL, new)
    findings, stale = guard.audit(root)
    steps = {f["step"] for f in findings if f["path"] == PUBLISH}
    assert {"Resolve draft", "Publish (flip draft=false)", "Post-publish sanity",
            "Verify version-bearing-file alignment"} <= steps
    assert any(e.name == "TAG" and e.path == PUBLISH for e in stale)


# --- the line-start and seam rules ------------------------------------------------


@pytest.mark.parametrize("line", [
    f'{HELPER}\necho "$(shown "$VALUE")"',
    f'{HELPER}\necho "  $(shown "$VALUE") tail"',
    f'{HELPER}\necho -n "$(shown "$VALUE")"',
    f'{HELPER}\nprintf \'%s\\n\' "$(shown "$VALUE")" >&2',
    f'{HELPER}\nprintf \'  %s\\n\' "$(shown "$VALUE")"',
])
def test_a_log_line_must_not_begin_with_a_value(tmp_path, line):
    assert check(tmp_path, line) == [guard.LEADING]


@pytest.mark.parametrize("line", [
    f'{HELPER}\necho "x $(shown "$VALUE")"',
    f'{HELPER}\nprintf \'gh: %s\\n\' "$(shown "$VALUE")" >&2',
    f'{HELPER}\nprintf \'%s\\n\' "$(shown "$VALUE")" >> out.txt',
    'echo "::error::$(shown "$VALUE")"\n' + HELPER,
])
def test_a_literal_first_or_a_non_log_line_is_fine(tmp_path, line):
    assert check(tmp_path, line) == []


def test_python_and_node_lines_must_not_begin_with_a_value(tmp_path):
    run = f"python3 - <<'PY'\n{PY_HELPER}line = input()\nprint(shown(line))\nprint(f\"{{shown(line)}}\")\nPY"
    assert check(tmp_path, run) == [guard.LEADING, guard.LEADING]
    shutil.rmtree(tmp_path / ".github")
    run = f"node <<'NODE'\n{guard.JS_SHOWN}\nconsole.log(`  ${{shown(1)}}`);\nconsole.log(`x ${{shown(1)}}`);\nNODE"
    assert check(tmp_path, run) == [guard.LEADING]


def test_a_leading_value_entry_needs_its_step(tmp_path):
    write(tmp_path, REL, workflow(f'{HELPER}\necho "$(shown "$VALUE")"'))
    entry = guard.Allowed(REL, guard.LEADING, step="Step", reason="a literal at every call site")
    assert names(tmp_path, [entry]) == []


@pytest.mark.parametrize("line", [
    'echo "id #$(shown "$VALUE")"',
    'echo "id #"$(shown "$VALUE")',
    'echo "x $(shown "$VALUE")[0]"',
    'echo "x $(shown "$VALUE")#"',
    'echo "x $(shown "$VALUE")$(shown "$VALUE")"',
])
def test_a_mask_next_to_a_seam_character_is_a_finding(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == [guard.SEAM_NAME]


def test_the_seam_cases_really_re_form_the_prefix():
    import subprocess
    script = (f"{HELPER}\n"
              'a="#[x"; b="##"; c="x#"; d="#[y"\n'
              'echo "id #$(shown "$a")"; echo "x $(shown "$b")[0]"; echo "x $(shown "$c")$(shown "$d")"\n')
    out = subprocess.run(["bash", "-c", script], capture_output=True, text=True, check=True).stdout
    assert out.splitlines() == ["id ##[x", "x ##[0]", "x x##[y"]


# --- the step summary (#506) ------------------------------------------------------

MD = "\n".join(guard.SHELL_MD)
JS_MD = "\n".join(guard.JS_MD)
SUMMARY = '>> "$GITHUB_STEP_SUMMARY"'


def summary_names(tmp_path, run: str, entries=(), **kwargs) -> list[str]:
    write(tmp_path, REL, workflow(run, **kwargs))
    findings, _ = guard.audit(tmp_path, tuple(entries))
    return [f["message"].split("`")[1] for f in findings]


@pytest.mark.parametrize("line", [
    f'echo "x=$VALUE" {SUMMARY}',
    f'echo "| Tag | \\`$VALUE\\` |" {SUMMARY}',
    f'printf -- "- %s\\n" "$VALUE" {SUMMARY}',
    f'{{ echo; echo "- $VALUE"; }} {SUMMARY}',
    'echo "x $VALUE" >> "${GITHUB_STEP_SUMMARY}"',
    'echo "x $VALUE" >> $GITHUB_STEP_SUMMARY',
])
def test_a_raw_value_on_a_summary_line_is_a_finding(tmp_path, line):
    # Successor of the summary write test_lines_outside_the_class_are_ignored
    # used to list.
    assert summary_names(tmp_path, line) == ["VALUE"]


def test_the_log_mask_is_not_a_summary_mask(tmp_path):
    run = f'{HELPER}\necho "- $(shown "$VALUE")" {SUMMARY}\nshown_v=$(shown "$VALUE")\necho "- $shown_v" {SUMMARY}'
    assert summary_names(tmp_path, run) == ["VALUE", "shown_v"]


def test_a_refusal_is_not_a_summary_mask(tmp_path):
    assert summary_names(tmp_path, f'{HELPER}\n{REFUSAL}\necho "x $VALUE"\necho "x $VALUE" {SUMMARY}') == ["VALUE"]


def test_a_log_entry_does_not_cover_the_summary_and_back(tmp_path):
    run = f'echo "::notice::x $VALUE"\necho "x $VALUE" {SUMMARY}'
    log = guard.Allowed(REL, "VALUE", step="Step", reason="checked upstream")
    assert summary_names(tmp_path, run, [log]) == ["VALUE"]
    summary = guard.Allowed(REL, "VALUE", step="Step", reason="checked upstream", sink="summary")
    assert summary_names(tmp_path, run, [summary]) == ["VALUE"]
    assert summary_names(tmp_path, run, [log, summary]) == []


@pytest.mark.parametrize("line", [
    f'coverage report --format=markdown {SUMMARY}',
    f'{{\n  echo "## Coverage"\n  coverage report --format=markdown\n}} {SUMMARY}',
    f'echo "x $(cat notes.md)" {SUMMARY}',
    f'echo "x `cat notes.md`" {SUMMARY}',
    f'jq -r .body r.json | head -n 5 {SUMMARY}',
    'echo "fixed" | tee -a "$GITHUB_STEP_SUMMARY"',
    f'jq -r . <<EOF {SUMMARY}\n{{}}\nEOF',
    f'{MD}\nmd_pre "$(coverage report)" {SUMMARY}',
])
def test_command_output_appended_to_the_summary_is_a_finding(tmp_path, line):
    assert summary_names(tmp_path, line) == [guard.OUTPUT_NAME]


@pytest.mark.parametrize("line", [
    f'echo "x $(md_code "$VALUE")" {SUMMARY}',
    f'echo "x $(md_code "${{VALUE}}")" {SUMMARY}',
    f'{{ echo "### Fixed"; echo; md_pre "$VALUE"; }} {SUMMARY}',
    f'cell=$(md_code "$VALUE")\necho "| x | $cell |" {SUMMARY}',
    f'cell="_(empty)_"\nif [[ -n "$VALUE" ]]; then\n  cell=$(md_code "$VALUE")\nfi\necho "| x | $cell |" {SUMMARY}',
    f'{{\n  for v in a b; do echo "- $(md_code "$v")"; done\n  echo "n=${{#VALUE}}"\n}} {SUMMARY}',
    f'report=$(coverage report)\n{{ echo "## Coverage"; md_pre "$report"; }} {SUMMARY}',
    f'echo "- \\`gh release edit\\` was **not** called." {SUMMARY}',
    f"cat {SUMMARY} <<'EOF'\n- $VALUE stays literal\nEOF",
    f'{{\n  echo "x" >&2\n  echo "fixed" > out.md\n}} {SUMMARY}',
    f'{{\n  while IFS= read -r v; do echo "- $(md_code "$v")"; done < list.txt\n  x="a b"\n}} {SUMMARY}',
])
def test_encoded_constant_or_redirected_elsewhere_is_fine(tmp_path, line):
    assert summary_names(tmp_path, f"{MD}\n{line}") == []


def test_an_env_file_write_inside_a_summary_group_stays_the_log_rule_s(tmp_path):
    write(tmp_path, REL, workflow(f'{{\n  echo "v=$VALUE" >> "$GITHUB_OUTPUT"\n}} {SUMMARY}'))
    [finding] = guard.audit(tmp_path, ())[0]
    assert finding["message"].startswith("`VALUE` reaches a log line or env-file write unmasked")


def test_the_summary_helpers_must_be_the_canonical_ones(tmp_path):
    weak = 'md_code() { printf \'<code>%s</code>\' "$1"; }'
    # `1`: the weak helper's own printf is a raw log print.
    assert summary_names(tmp_path, f'{weak}\necho "x $(md_code "$VALUE")" {SUMMARY}') == ["1", "VALUE"]
    shutil.rmtree(tmp_path / ".github")
    # Every line of the block: md_code without the md_pre line is not enough.
    partial = "\n".join(guard.SHELL_MD[:2])
    assert summary_names(tmp_path, f'{partial}\necho "x $(md_code "$VALUE")" {SUMMARY}') == ["VALUE"]


def test_the_bare_encoder_is_not_a_summary_mask(tmp_path):
    # Unwrapped, `@name` and `#1` still link.
    assert summary_names(tmp_path, f'{MD}\necho "x $(md_enc "$VALUE")" {SUMMARY}') == ["VALUE"]


def test_an_unquoted_heredoc_into_the_summary_expands(tmp_path):
    assert summary_names(tmp_path, f"cat {SUMMARY} <<EOF\n- '$VALUE'\nEOF") == ["VALUE"]
    shutil.rmtree(tmp_path / ".github")
    assert summary_names(tmp_path, f'{MD}\ncat {SUMMARY} <<EOF\n- $(md_code "$VALUE")\nEOF') == []


def test_a_node_heredoc_into_the_summary_needs_md(tmp_path):
    raw = ("node <<'NODE' >> \"$GITHUB_STEP_SUMMARY\"\nconst p = process.env.P;\n"
           "const rows = [1].map((k) => `| ${k} | ${p} |`).join('\\n');\n"
           "process.stdout.write(\n  `## T\\n${rows}\\n`\n);\nconsole.log(p);\nconsole.log('x' + p);\n"
           "console.error(`::error::${shown(p)}`);\nNODE")
    # `shown`: the log rule's finding for the stderr line, which it reads.
    # `rows` twice: the write's line reads its call joined over the
    # continuation line (#513), which is read on its own as well.
    assert summary_names(tmp_path, raw) == ["shown", "k", "p", "rows", "rows", "p", "'x' + p"]
    shutil.rmtree(tmp_path / ".github")
    clean = (f"node <<'NODE' >> \"$GITHUB_STEP_SUMMARY\"\n{JS_MD}\nconst p = process.env.P;\n"
             "console.log('## T');\nconsole.log(`| ${mdCode(p)} | ${mdCode(p.length)} |`);\n"
             "process.stdout.write(mdPre(p));\nNODE")
    assert summary_names(tmp_path, clean) == []
    shutil.rmtree(tmp_path / ".github")
    weak = clean.replace(guard.JS_MD[0], "const mdEnc = (value) => String(value);")
    assert summary_names(tmp_path, weak) == ["mdCode", "mdPre"], "one finding per name and line"


def test_a_python_heredoc_into_the_summary_needs_md(tmp_path):
    raw = "python3 - <<'PY' >> \"$GITHUB_STEP_SUMMARY\"\nimport os\nv = os.environ['V']\nprint(f\"| {v} |\")\nprint(v)\nPY"
    assert summary_names(tmp_path, raw) == ["v", "v"]
    shutil.rmtree(tmp_path / ".github")
    clean = ("python3 - <<'PY' >> \"$GITHUB_STEP_SUMMARY\"\nimport os, re\n" + guard.PY_MD
             + "v = os.environ['V']\nprint(f\"| {md_code(v)} | {len(v)} |\")\nprint(md_pre(v))\nprint('fixed')\nPY")
    assert summary_names(tmp_path, clean) == []


def test_the_summary_entries_say_why_and_are_scoped():
    summary = [e for e in guard.ALLOWED if e.sink == "summary"]
    assert summary, "the triggerer, the run URL and REASON"
    assert all(e.step is not None for e in summary)
    assert {e.sink for e in guard.ALLOWED} == {"log", "summary"}


def test_undoing_one_summary_encoding_is_seen(tmp_path):
    root = copy_with(tmp_path, PUBLISH, 'echo "- All gates passed for $(md_code "$TAG")."',
                     'echo "- All gates passed for \\`$TAG\\`."')
    findings, _ = guard.audit(root)
    assert [(f["step"], f["message"].split("`")[1]) for f in findings] == [("Dry-run summary", "TAG")]


@pytest.mark.parametrize("rel, old, new", [
    (".github/workflows/reusable-python-coverage.yaml", 'md_pre "$report"', "coverage report --format=markdown"),
    (".github/workflows/reusable-nodejs-coverage.yaml", "${mdCode(total[k].pct)}%", "${total[k].pct}%"),
    (".github/workflows/reusable-release-archive.yml", 'echo "Attached to draft $(md_code "$TAG") before publish:"',
     'echo "Attached to draft \\`$TAG\\` before publish:"'),
])
def test_undoing_an_encoding_in_a_sibling_is_seen(tmp_path, rel, old, new):
    root = copy_with(tmp_path, rel, old, new)
    findings, _ = guard.audit(root)
    assert [f["path"] for f in findings] == [rel]


# --- review bypasses (#506): each closed, each a fixture -----------------------

PY_SUMMARY = "python3 - <<'PY' >> \"$GITHUB_STEP_SUMMARY\"\nimport os, re, sys\n" + guard.PY_MD
NODE_SUMMARY = f"node <<'NODE' >> \"$GITHUB_STEP_SUMMARY\"\n{JS_MD}\n"


@pytest.mark.parametrize("run", [
    # a compound command redirected as a whole
    f'for v in a b; do\n  echo "x $VALUE"\ndone {SUMMARY}',
    f'for v in a; do echo "x $VALUE"; done {SUMMARY}',
    f'if true; then\n  echo "x $VALUE"\nfi {SUMMARY}',
    f'while read -r line; do\n  echo "x $VALUE"\ndone < list.txt {SUMMARY}',
    f'for v in a; do\n  if true; then\n    echo "x $VALUE"\n  fi\ndone {SUMMARY}',
    # tee into the summary with its own stdout thrown away
    'echo "x $VALUE" | tee -a "$GITHUB_STEP_SUMMARY" > /dev/null',
    'echo "x $VALUE" > >(tee -a "$GITHUB_STEP_SUMMARY")',
    # a second statement or redirect on the same line
    f'echo "x $VALUE" {SUMMARY}; echo done >&2',
    f'true > /dev/null; echo "x $VALUE" {SUMMARY}',
    f'{{\n  echo "x $VALUE"; echo y > /dev/null\n}} {SUMMARY}',
    f'{{\n  echo y > /dev/null; echo "x $VALUE"\n}} {SUMMARY}',
    # a group whose `{` shares a line with its first statement
    f'{{ echo "x $VALUE"\n  echo y\n}} {SUMMARY}',
    f'{{ echo y\n  echo "x $VALUE"\n}} {SUMMARY}',
    # the clobber operator
    'echo "x $VALUE" >| "$GITHUB_STEP_SUMMARY"',
])
def test_a_raw_value_reaching_the_summary_another_way_is_a_finding(tmp_path, run):
    found = summary_names(tmp_path, run)
    assert "VALUE" in found, found
    assert all(n in ("VALUE", guard.OUTPUT_NAME) for n in found), found


def test_a_summary_finding_inside_a_compound_is_named_once_as_such(tmp_path):
    write(tmp_path, REL, workflow(f'for v in a b; do\n  echo "x $VALUE"\ndone {SUMMARY}'))
    [finding] = guard.audit(tmp_path, ())[0]
    assert finding["message"].startswith("`VALUE` reaches a step-summary write unencoded")


def test_encoded_values_in_compounds_are_fine(tmp_path):
    run = (f'{MD}\nfor v in a b; do\n  echo "- $(md_code "$v")"\ndone {SUMMARY}\n'
           f'{{ echo "### x"\n  echo "- $(md_code "$VALUE")"\n}} {SUMMARY}\n'
           f'if true; then\n  md_pre "$VALUE"\nfi {SUMMARY}')
    assert summary_names(tmp_path, run) == []


def test_the_masked_assignment_must_hold_on_every_path(tmp_path):
    run = f'{MD}\nx="$VALUE"; if false; then x=$(md_code "$VALUE"); fi; echo "$x" {SUMMARY}'
    assert summary_names(tmp_path, run) == ["x"]
    shutil.rmtree(tmp_path / ".github")
    run = f'{MD}\nx="$VALUE"\nif false; then\n  x=$(md_code "$VALUE")\nfi\necho "$x" {SUMMARY}'
    assert summary_names(tmp_path, run) == ["x"]


@pytest.mark.parametrize("run", [
    f'cat "$VALUE" - <<EOF {SUMMARY}\nfixed\nEOF',
    f"cat notes.md <<'EOF' {SUMMARY}\nfixed\nEOF",
])
def test_cat_with_more_than_its_heredoc_prints_a_file(tmp_path, run):
    assert guard.OUTPUT_NAME in summary_names(tmp_path, run)


@pytest.mark.parametrize("line", [
    'print(md_code("a"), end=os.environ["V"])',
    'print(md_code("a"), sep=v)',
    "print('a'); print(v)",
    "print('x ' + v)  # file=sys.stderr",
    "print('x', file=sys.stderr); print(v)",
])
def test_python_summary_prints_need_every_part_encoded(tmp_path, line):
    run = PY_SUMMARY + f"v = os.environ['V']\n{line}\nPY"
    assert summary_names(tmp_path, run) != [], line


def test_python_stderr_and_literal_keywords_stay_fine(tmp_path):
    run = PY_SUMMARY + ("v = os.environ['V']\nprint(md_code(v), end='')\nprint(md_code(v), sep=' ', flush=True)\n"
                        "print(f'::error::{shown(v)}', file=sys.stderr) if False else None\nPY")
    # the stderr line is the log rule's: shown is not defined here
    assert summary_names(tmp_path, run) == ["shown"]


@pytest.mark.parametrize("redefinition", [
    'unset -f md_code; md_code() { cat <<< "$1"; }',
    'md_code() { cat <<< "$1"; }',
    'function md_enc { printf %s "$1"; }',
    "alias md_code=echo",
])
def test_a_later_shell_redefinition_voids_the_helper(tmp_path, redefinition):
    run = f'{MD}\n{redefinition}\necho "x $(md_code "$VALUE")" {SUMMARY}'
    assert "VALUE" in summary_names(tmp_path, run)


@pytest.mark.parametrize("redefinition", ["md_code = str", "from html import escape as md_code",
                                          "def md_enc(value):\n    return value"])
def test_a_later_python_redefinition_voids_the_helper(tmp_path, redefinition):
    run = PY_SUMMARY + f"{redefinition}\nv = os.environ['V']\nprint(md_code(v))\nPY"
    assert "md_code" in summary_names(tmp_path, run)


@pytest.mark.parametrize("redefinition", ["{\n  const mdCode = (v) => v;\n  console.log(mdCode(p));\n}",
                                          "let mdEnc = String;", "mdCode = (v) => v;"])
def test_a_later_node_redefinition_voids_the_helper(tmp_path, redefinition):
    run = NODE_SUMMARY + f"const p = process.env.P;\n{redefinition}\nconsole.log(mdCode(p));\nNODE"
    assert "mdCode" in summary_names(tmp_path, run)


def test_env_file_clobber_is_an_env_file_write(tmp_path):
    # `>|` writes the env file just as `>` does; the #505 rule reads it now.
    assert check(tmp_path, 'echo "v=$VALUE" >| "$GITHUB_OUTPUT"') == ["VALUE"]


def test_an_env_file_loop_is_still_read_line_by_line(tmp_path):
    run = 'for v in a; do\n  echo "v=$VALUE"\ndone >> "$GITHUB_OUTPUT"'
    assert check(tmp_path, run) == ["VALUE"]


@pytest.mark.parametrize("run", [
    f'for v in a; do\n  echo "x $VALUE" >&2\ndone {SUMMARY}',
    f'{{\n  echo "x $VALUE" >&2\n}} {SUMMARY}',
    '{\n  echo "x $VALUE" >&2\n} > out.txt',
])
def test_a_stderr_line_inside_a_redirected_group_is_still_a_log_line(tmp_path, run):
    write(tmp_path, REL, workflow(run))
    messages = [f["message"] for f in guard.audit(tmp_path, ())[0]]
    assert any(m.startswith("`VALUE` reaches a log line") for m in messages), messages


# --- a closer anywhere on a line ends its group (#506 re-review) ------------------

@pytest.mark.parametrize("run", [
    # the 2b49da4-era form: the closer on the line of the last statement
    f'{{\n  echo "### t"\n  echo "$VALUE"; }} {SUMMARY}',
    f'for v in a; do\n  echo "x $VALUE"; done {SUMMARY}',
    f'if true; then\n  echo "x $VALUE"; fi {SUMMARY}',
    f'{{ for v in a; do\n  echo "x $VALUE"\ndone; }} {SUMMARY}',
    f'{{ for v in a; do\n  echo "x $VALUE"; done; }} {SUMMARY}',
    f'f() {{\n  echo "x $VALUE"\n}} {SUMMARY}\nf',
    f'function f {{\n  echo "x $VALUE"\n}} {SUMMARY}\nf',
    'for v in a; do\n  echo "x $VALUE"\ndone |\n  tee -a "$GITHUB_STEP_SUMMARY"',
])
def test_a_closer_after_a_statement_still_ends_the_group(tmp_path, run):
    write(tmp_path, REL, workflow(run))
    messages = [f["message"] for f in guard.audit(tmp_path, ())[0]]
    assert any(m.startswith("`VALUE` reaches a step-summary write") for m in messages), messages


def test_an_env_file_group_closed_after_a_statement_is_read_as_env_file(tmp_path):
    write(tmp_path, REL, workflow('{\n  echo "a=fixed"\n  echo "b=$VALUE"; } >> "$GITHUB_OUTPUT"'))
    findings = guard.audit(tmp_path, ())[0]
    assert findings and {f["line"] for f in findings} == {14}, "only the line that writes b=$VALUE"
    assert all(f["message"].startswith("`VALUE` reaches a log line or env-file write") for f in findings)


def test_a_summary_closer_without_an_opener_fails_closed(tmp_path):
    run = f"cat > g.sh <<'EOF'\n{{\nEOF\n  echo \"fixed\"; }} {SUMMARY}"
    assert summary_names(tmp_path, run) == [guard.GROUP_NAME]


def test_a_statement_before_a_group_on_its_line_stays_a_log_line(tmp_path):
    write(tmp_path, REL, workflow(f'echo "x $VALUE"; {{ echo a\n  echo b\n}} {SUMMARY}'))
    messages = [f["message"] for f in guard.audit(tmp_path, ())[0]]
    assert any(m.startswith("`VALUE` reaches a log line") for m in messages), messages


# --- a heredoc inside a redirected group, an array of keywords (#506, third pass) ---

def summary_messages(tmp_path, run: str) -> list[str]:
    write(tmp_path, REL, workflow(run))
    return [f["message"] for f in guard.audit(tmp_path, ())[0]]


@pytest.mark.parametrize("run", [
    f'{HELPER}\n{{\n  cat <<EOF\nx $(shown "$VALUE")\nEOF\n}} {SUMMARY}',
    f'{HELPER}\nfor v in a; do\n  cat <<EOF\nx $(shown "$VALUE")\nEOF\ndone {SUMMARY}',
    (f"{{\n  node <<'NODE'\n{guard.JS_SHOWN}\nconst p = process.env.P;\nconsole.log(`x ${{shown(p)}}`);\nNODE\n}} "
     f"{SUMMARY}"),
])
def test_a_heredoc_inside_a_summary_group_is_read_by_the_summary_rule(tmp_path, run):
    messages = summary_messages(tmp_path, run)
    assert messages and all("step-summary write" in m for m in messages), messages


def test_a_raw_heredoc_value_inside_a_summary_group_gets_the_summary_message(tmp_path):
    messages = summary_messages(tmp_path, f'{{\n  cat <<EOF\nx $VALUE\nEOF\n}} {SUMMARY}')
    assert [m.split("`")[1] for m in messages] == ["VALUE"]
    assert messages[0].startswith("`VALUE` reaches a step-summary write unencoded")


def test_an_encoded_python_heredoc_inside_a_summary_group_is_fine(tmp_path):
    run = ("{\n  python3 - <<'PY'\nimport os, re\n" + guard.PY_MD
           + f"k = os.environ['K']\nprint(md_code(k))\nPY\n}} {SUMMARY}")
    assert summary_messages(tmp_path, run) == []


def test_a_heredoc_inside_an_env_file_group_stays_an_env_file_write(tmp_path):
    messages = summary_messages(tmp_path, '{\n  cat <<EOF\nv=$VALUE\nEOF\n} >> "$GITHUB_OUTPUT"')
    assert [m.split("`")[1] for m in messages] == ["VALUE"]
    assert messages[0].startswith("`VALUE` reaches a log line or env-file write unmasked")


def test_a_heredoc_redirected_elsewhere_inside_a_summary_group_is_not_summary(tmp_path):
    run = f"{{\n  echo fixed\n  python3 - <<'PY' >&2\nimport os\nprint(os.environ['V'])\nPY\n}} {SUMMARY}"
    messages = summary_messages(tmp_path, run)
    assert messages and all("log line" in m for m in messages), messages


def test_an_array_of_keywords_opens_nothing(tmp_path):
    run = (f'{HELPER}\nfor x in 1; do\n  echo "x $(shown "$VALUE")"\n  kw=(if for while)\n  local -a k2=(do {{ case)\n'
           f'done {SUMMARY}')
    assert summary_names(tmp_path, run) == ["VALUE"]


# --- #511: Python and Node log prints, read as strictly as an env-file entry ---

P_ENV = "          P: ${{ inputs.p }}\n"
LOG_PY = "python3 - <<'PY'\nimport os, re, sys\np = os.environ[\"P\"]\n{}\nPY"
LOG_PY_SHOWN = f"python3 - <<'PY'\nimport os, re, sys\n{PY_HELPER}p = os.environ[\"P\"]\n{{}}\nPY"
LOG_JS = "node <<'JS'\nconst p = process.env.P;\n{}\nJS"
LOG_JS_SHOWN = f"node <<'JS'\n{guard.JS_SHOWN}\nconst p = process.env.P;\n{{}}\nJS"


@pytest.mark.parametrize("run, expected", [
    # A second print call on the line (the issue's fixture).
    (LOG_PY.format('print("ok"); print("::error::" + p)'), ['"::error::" + p']),
    # The continuation line of a call.
    (LOG_PY.format('print("ok",\n      "::error::" + p)'), ['"::error::" + p']),
    # `end=` ends the line in a command; the next print fills it.
    (LOG_PY.format('print("x", end="\\n::error::"); print(p)'), ["p", guard.LEADING]),
    # A second Node print call on the line.
    (LOG_JS.format('console.log("ok"); console.log("::error::" + p);'), ['"::error::" + p']),
    # A single print, built by concatenation.
    (LOG_PY.format('print("::error::" + p)'), ['"::error::" + p']),
    # `sep=` was a finding already and stays one.
    (LOG_PY.format('print("ok", p, sep="\\n::error::")'), ["p"]),
])
def test_the_measured_log_print_forms_are_findings(tmp_path, run, expected):
    # Each exited 0 on develop before #511, as the only step of a reusable
    # workflow reading a caller's input.
    assert check(tmp_path, run, env=P_ENV) == expected
    assert guard.main(["--root", str(tmp_path)]) == 1


@pytest.mark.parametrize("print_", [
    'print("x %s" % p)',
    'print("x {}".format(p))',
    'print("x", "y" + p)',
    'print("x", file=sys.stderr); print("::error::" + p, file=sys.stderr)',
    'sys.stderr.write("x " + p + "\\n")',
    'raise SystemExit("::error::" + p)',
    'print (f"x {p}")',
    'print("x",\n      f"y {p}",\n      file=sys.stderr)',
    'print("x", end=p)',
])
def test_python_log_prints_are_read_strictly(tmp_path, print_):
    assert check(tmp_path, LOG_PY.format(print_), env=P_ENV) != []


@pytest.mark.parametrize("print_", [
    'console.error("::error::" + p);',
    'console.log("ok"); console.error(`x ${p}`);',
    'console.table(`x ${p}`);',
    'console.dir("x " + p);',
    'console . log("x " + p);',
    'process.stderr.write("x " + p + "\\n");',
    'console.log("ok",\n  "x " + p);',
])
def test_node_log_prints_are_read_strictly(tmp_path, print_):
    assert check(tmp_path, LOG_JS.format(print_), env=P_ENV) != []


@pytest.mark.parametrize("run", [
    LOG_PY_SHOWN.format('print(f"::error::{shown(p)}")'),
    LOG_PY_SHOWN.format('print("ok"); print(f"::error::x {shown(p)}", file=sys.stderr)'),
    LOG_PY_SHOWN.format('print("ok",\n      f"x {shown(p)}", sep=" - ", end="\\n")'),
    LOG_PY_SHOWN.format('print(f"n={len(p)}"); sys.stderr.write(f"x {shown(p)}\\n")'),
    LOG_PY.format('print("ok"); print("::error::fixed", file=sys.stderr)'),
    LOG_JS_SHOWN.format('console.log("ok"); console.error(`::error::${shown(p)}`);'),
    LOG_JS.format('console.log("ok"); console.table("fixed");'),
])
def test_masked_or_literal_log_prints_stay_clean(tmp_path, run):
    assert check(tmp_path, run, env=P_ENV) == []


def test_only_the_log_prints_of_a_heredoc_redirected_elsewhere_are_read(tmp_path):
    # Its stdout goes to a file: those prints aren't log lines; its stderr
    # prints are, read strictly.
    run = 'python3 - <<\'PY\' > out.txt\nimport os, sys\np = os.environ["P"]\nprint("x " + p)\nPY'
    assert check(tmp_path, run, env=P_ENV) == []
    shutil.rmtree(tmp_path / ".github")
    run = ('python3 - <<\'PY\' > out.txt\nimport os, sys\np = os.environ["P"]\n'
           'print("x " + p); print("y " + p, file=sys.stderr)\nPY')
    assert check(tmp_path, run, env=P_ENV) == ['"y " + p']


TOTAL_PY = ("python3 - <<'PY'\nimport os, re, sys\ntotal = len(os.environ[\"P\"])\np = os.environ[\"P\"]\n"
            "{}\nPY")


@pytest.mark.parametrize("line, expected", [
    ('print("x", total, file=sys.stderr)', []),
    ('print("x", total[0], int(total), file=sys.stderr)', ["int"]),
    # A dotted name is named as written, as it always was.
    ('print("x", total.real, file=sys.stderr)', ["total.real"]),
    ('print(f"x {total}", file=sys.stderr)', []),
    ('print("x", total + p, file=sys.stderr)', ["total + p"]),
    ('print("x", total % p, file=sys.stderr)', ["total % p"]),
    ('print("x", total or p, file=sys.stderr)', ["total or p"]),
    ('print("x", total if p else 0, file=sys.stderr)', ["total if p else 0"]),
    ('print("x", total == p, file=sys.stderr)', ["total == p"]),
    ('print("x", total[0] | p, file=sys.stderr)', ["total[0] | p"]),
    ('print(f"x {total + p}", file=sys.stderr)', ["total + p"]),
    # A string prefix is no name: the f-string and what follows it are named whole.
    ('print("x", f"{total}" + p, file=sys.stderr)', ['f"{total}" + p']),
])
def test_an_operator_expression_is_named_whole_not_by_its_first_name(tmp_path, line, expected):
    # An entry for `total` covers `total` and accesses of it, not an
    # expression it merely starts: `total + p` prints the unmasked `p` (#511 review).
    entry = guard.Allowed(REL, "total", step="Step", reason="a number")
    write(tmp_path, REL, workflow(TOTAL_PY.format(line), env=P_ENV))
    assert [n for _, n in names(tmp_path, [entry])] == expected


@pytest.mark.parametrize("expr, name", [
    ("x", "x"),
    ("a.b", "a.b"),
    ("x[0]", "x"),
    ("f(x)", "f"),
    ("a.b(c)[1].d", "a.b"),
    ("x + p", "x + p"),
    ("x.y - p", "x.y - p"),
    ('f"v" + x', 'f"v" + x'),
    ('"{}".format(x)', '"{}".format(x)'),
    ("not x", "not x"),
    ("x(", "x("),
])
def test_expr_name(expr, name):
    assert guard.expr_name(expr) == name


def test_a_log_entry_names_a_bare_value_on_a_strict_line(tmp_path):
    entry = guard.Allowed(REL, "p", reason="test")
    run = LOG_PY.format('print("ok"); print("x", p)')
    write(tmp_path, REL, workflow(run, env=P_ENV))
    assert names(tmp_path, [entry]) == []
    assert names(tmp_path) == [(15, "p")]


@pytest.mark.parametrize("text, lang, leads", [
    ('print(shown(p))', "py", True),
    ('print(f"{shown(p)}")', "py", True),
    ('print(f"  {shown(p)}")', "py", True),
    ('print(f"ok\\n{shown(p)}")', "py", True),
    ('print(f"ok\\x0a {shown(p)}")', "py", True),
    ('print("ok\\n" + shown(p))', "py", True),
    ('print("" + shown(p))', "py", True),
    ('print("%s x" % shown(p))', "py", True),
    ('print("{} x".format(shown(p)))', "py", True),
    ('print("", shown(p))', "py", True),
    ('print("ok", shown(p), sep="\\n")', "py", True),
    ('sys.stderr.write(shown(p))', "py", True),
    ('raise SystemExit(f"{shown(p)}")', "py", True),
    ('console.log(shown(p))', "js", True),
    ('console.log(`ok\\n${shown(p)}`)', "js", True),
    ('console.log("%s", shown(p))', "js", True),
    ('console.log("ok\\n" + shown(p))', "js", True),
    ('print(f"x {shown(p)}")', "py", False),
    ('print("x", shown(p))', "py", False),
    ('print("x " + shown(p))', "py", False),
    ('print("x %s" % shown(p))', "py", False),
    ('print("x {}".format(shown(p)))', "py", False),
    ('print(f"{{literal}} {shown(p)}")', "py", False),
    ('print(r"x\\n" + shown(p))', "py", False),
    ('print("ok", shown(p), sep=" - ")', "py", False),
    ('print(f"ok\\n  - {shown(p)}")', "py", False),
    ('print()', "py", False),
    ('console.log(`x ${shown(p)}`)', "js", False),
    ('console.log("x", shown(p))', "js", False),
    ('console.log("x %s", shown(p))', "js", False),
])
def test_the_line_start_rule_reads_every_line_a_print_writes(text, lang, leads):
    calls = guard.print_calls(text, lang)
    assert len(calls) == 1
    assert guard.leading_print(calls[0], lang) is leads


@pytest.mark.parametrize("text, lang, leads", [
    ('print(f"v\\U0000000D{shown(p)}")', "py", True),
    ('print(f"v\\U0000000a{shown(p)}")', "py", True),
    ('print("v\\N{line feed}", shown(p))', "py", True),
    ('print("v\\N{Carriage Return}", shown(p))', "py", True),
    ('print("v\\N{cr}" + shown(p))', "py", True),
    ('print(f"v\\N{LINE FEED}{shown(p)}")', "py", True),
    ('print("v\\N{BULLET}", shown(p))', "py", False),
    ('print(f"v\\N{BULLET} {shown(p)}")', "py", False),
    ('print("v\\N{NO SUCH NAME}", shown(p))', "py", False),
    ('print(r"v\\N{LINE FEED}", shown(p))', "py", False),
    ('print(r"v\\U0000000A", shown(p))', "py", False),
    # Not escapes of JavaScript: `"\U0000000A"` is `U0000000A`.
    ('console.log("v\\U0000000A", shown(p))', "js", False),
    ('console.log("v\\N{LINE FEED}", shown(p))', "js", False),
])
def test_the_line_start_rule_reads_python_s_long_and_named_line_ends(text, lang, leads):
    # Python resolves `\N{...}` in any case and by an alias; `\U0000000a`
    # writes a line end as `\u000a` does (#511 review).
    calls = guard.print_calls(text, lang)
    assert len(calls) == 1
    assert guard.leading_print(calls[0], lang) is leads


@pytest.mark.parametrize("line", [
    'print(f"v\\U0000000D{shown(p)}", file=sys.stderr)',
    'print("v\\N{line feed}", shown(p))',
    'print("v\\N{NEW LINE}", shown(p))',
    'print("v\\N{EOL}", shown(p))',
    'print("v\\N{END OF LINE}", shown(p))',
    'print("v\\N{nl}", shown(p))',
    'print("v\\N{carriage return}", shown(p))',
    # The braces of a named character are no field: not a value `LINE`.
    'print(f"v\\N{LINE FEED}{shown(p)}")',
])
def test_a_long_or_named_line_end_escape_starts_a_line(tmp_path, line):
    assert check(tmp_path, LOG_PY_SHOWN.format(line), env=P_ENV) == [guard.LEADING]


@pytest.mark.parametrize("line, expected", [
    ('print(f"v {shown(p)}")', []),
    ('print(f"v\\N{BULLET} {shown(p)}")', []),
    ('print("v\\N{BULLET}", shown(p))', []),
    # A literal built by concatenation is refused as before, whole.
    ('print("v\\N{BULLET} " + "x")', ['"v\\N{BULLET} " + "x"']),
    # A raw f-string's `\N{p}` is a field `p`, as is one after an escaped backslash.
    ('print(rf"v \\N{p}")', ["p"]),
    ('print(f"v \\\\N{p}")', ["p"]),
])
def test_a_named_character_that_is_no_line_end_is_no_finding(tmp_path, line, expected):
    assert check(tmp_path, LOG_PY_SHOWN.format(line), env=P_ENV) == expected


@pytest.mark.parametrize("text, exprs", [
    ('f"v\\N{LINE FEED}{x}"', ["x"]),
    ('f"v\\N{bullet} {x}"', ["x"]),
    ('rf"v\\N{x}"', ["x"]),
    ('f"v\\\\N{x}"', ["x"]),
    ('"a\\N{LF}" + f"{x}"', ["x"]),
])
def test_template_exprs_skip_a_named_character(text, exprs):
    assert guard.template_exprs(text, "py") == exprs


@pytest.mark.parametrize("line", [
    'print(b"\\N{", f"{p}")',
    'print(b"\\N{", f"{p}", "}")',
    'print(b"\\N{", f"x{p}x}")',
    'print(B"\\N{", f"{p}")',
    'print(rb"\\N{", f"{p}")',
    'print(Rb"\\N{", f"{p}")',
    # A quote before the `}` ends the literal: no named character.
    'print("\\N{", f"{p}")',
])
def test_a_bytes_literal_s_backslash_n_brace_hides_no_field(tmp_path, line):
    # `b"\N{"` is a backslash, an `N` and a `{` (bytes have no named
    # characters), so the f-string after it is read; at runtime it prints p.
    assert check(tmp_path, LOG_PY.format(line), env=P_ENV) != []


@pytest.mark.parametrize("text, spans", [
    ('b"\\N{" + f"{x}"', {}),
    ('B"\\N{" + f"{x}"', {}),
    ('rb"\\N{" + f"{x}"', {}),
    ('br"\\N{" + f"{x}"', {}),
    ('"\\N{" + f"{x}"', {}),
    ('f"\\N{A\\"}{x}"', {}),
    ('f"\\N{LINE FEED}" + f"{x}"', {4: 15}),
])
def test_a_named_character_ends_within_its_literal_and_not_in_bytes(text, spans):
    # Where it is no escape its `{` is read as a field, so `x` is read.
    assert guard.named_escapes(text) == spans
    assert any("x" in e for e in guard.template_exprs(text, "py"))


@pytest.mark.parametrize("field, expr", [
    ("x=", "x"),
    ("x = ", "x"),
    ("x=!r", "x"),
    ("x = !r", "x"),
    ("x=:>8", "x"),
    ("d['k']=", "d['k']"),
    ("a == b", "a == b"),
    ("a <= b", "a <= b"),
    ("a >= b", "a >= b"),
    ("a != b", "a != b"),
    ("x!r", "x"),
    ("x:>8", "x"),
])
def test_a_self_documenting_field_is_named_by_its_expression(field, expr):
    assert guard.field_expr(field) == expr


def test_an_allowed_name_covers_its_self_documenting_field(tmp_path):
    run = LOG_PY.format('x = os.environ["X"]\nprint(f"{x=}", file=sys.stderr)')
    write(tmp_path, REL, workflow(run, env=P_ENV))
    entry = guard.Allowed(REL, "x", reason="a number")
    # `{x=}` prints `x=` before the value: the line starts with text.
    assert names(tmp_path, [entry]) == []
    run = LOG_PY.format('x = os.environ["X"]\nprint(f"{x=}{p}")')
    write(tmp_path, REL, workflow(run, env=P_ENV))
    assert [n for _, n in names(tmp_path, [entry])] == ["p"]


@pytest.mark.parametrize("text, lang, leads", [
    ('print(p, b"ok\\N{LINE FEED}")', "py", True),
    ('print(b"ok\\N{LINE FEED}", shown(p))', "py", False),
    ('print(b"ok\\N{LINE FEED}" + shown(p))', "py", False),
    ('print(B"ok\\N{CARRIAGE RETURN}", shown(p))', "py", False),
    ('print("ok\\N{LINE FEED}", shown(p))', "py", True),
    ('print(b"ok\\n", shown(p))', "py", True),
])
def test_a_bytes_literal_s_backslash_n_is_no_line_end(text, lang, leads):
    # Bytes have no named characters: `b"\N{LINE FEED}"` is that text. A
    # first value starts the line as ever (`print(p, ...)`).
    calls = guard.print_calls(text, lang)
    assert len(calls) == 1
    assert guard.leading_print(calls[0], lang) is leads


def test_a_bytes_named_character_starts_no_line_in_a_workflow(tmp_path):
    assert check(tmp_path, LOG_PY_SHOWN.format('print(b"ok\\N{LINE FEED}", shown(p))'), env=P_ENV) == []
    shutil.rmtree(tmp_path / ".github")
    assert check(tmp_path, LOG_PY_SHOWN.format('print("ok\\N{LINE FEED}", shown(p))'), env=P_ENV) == [guard.LEADING]


def test_the_line_start_rule_holds_for_every_print_on_a_line(tmp_path):
    run = LOG_PY_SHOWN.format('print("ok"); print(shown(p))')
    assert check(tmp_path, run, env=P_ENV) == [guard.LEADING]
    shutil.rmtree(tmp_path / ".github")
    run = LOG_JS_SHOWN.format('console.log("ok"); console.error(`${shown(p)}`);')
    assert check(tmp_path, run, env=P_ENV) == [guard.LEADING]


SHOWN_PY = f"python3 - <<'PY'{{}}\nimport os, re, sys\n{PY_HELPER}p = os.environ[\"P\"]\n{{}}\nPY"


@pytest.mark.parametrize("opener", ["", " > /tmp/o", ' >> "$GITHUB_OUTPUT"'])
@pytest.mark.parametrize("line", [
    'def shown(v): print(f"x {p}", file=sys.stderr)',
    'def shown(v): raise SystemExit(f"x {p}")',
])
def test_a_line_that_only_starts_like_the_helper_hides_no_print(tmp_path, opener, line):
    # A line starting `def shown(` is not the helper's definition: the log
    # prints on it are read (develop read them; #511's first cut skipped them).
    assert check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV) == ["p"]


@pytest.mark.parametrize("opener", ["", ' >> "$GITHUB_OUTPUT"'])
def test_a_stdout_print_on_a_helper_like_line_is_read(tmp_path, opener):
    assert check(tmp_path, SHOWN_PY.format(opener, 'def shown(v): print(f"x {p}")'), env=P_ENV) == ["p"]


@pytest.mark.parametrize("opener", ["", " > /tmp/o", ' >> "$GITHUB_OUTPUT"', ' >> "$GITHUB_STEP_SUMMARY"'])
def test_the_canonical_helper_definition_is_no_finding(tmp_path, opener):
    assert check(tmp_path, SHOWN_PY.format(opener, "pass"), env=P_ENV) == []
    shutil.rmtree(tmp_path / ".github")
    # A definition other than the canonical one doesn't define the mask.
    run = SHOWN_PY.format(opener, 'print(f"x {shown(p)}", file=sys.stderr)').replace(
        "def shown(value):", "def shown(value):  # masked")
    assert check(tmp_path, run, env=P_ENV) == ["shown"]


UNKNOWN_FILES = [
    "file=sys.stderr if p else sys.stdout",
    "file=stderr",
    "file=err",
    "file=open(2, 'w')",
    'file=open("/dev/stderr", "w")',
    "file=open(os.environ['GITHUB_OUTPUT'], 'a')",
]
STREAM_PRELUDE = "from sys import stderr\nerr = sys.stderr\n"
# Each of its two lines takes stderr under another name, refused itself (#588).
PRELUDE_REFUSED = [guard.UNKNOWN_WRITER] * 2


def opened(file_: str) -> list[str]:
    """A heredoc that names an env file is refused on its own as well (#513)."""
    return [guard.ENV_FILE_OPENED] if "GITHUB_OUTPUT" in file_ else []


@pytest.mark.parametrize("opener", ["", ' >> "$GITHUB_OUTPUT"'])
@pytest.mark.parametrize("file_", ["file=sys.__stderr__", "file=sys.__stdout__", "file=(sys.stderr)",
                                   "file=( sys.stdout )", *UNKNOWN_FILES])
def test_a_print_to_a_stream_the_guard_cant_rule_out_is_read(tmp_path, opener, file_):
    # Fails closed (#511): no `file=` escapes the reading. Develop read every
    # `file=` but sys.stderr as stdout; the first cut of #511 dropped every
    # one but sys.stdout/sys.stderr.
    line = f'{STREAM_PRELUDE}print(f"x {{p}}", {file_})'
    assert check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV) == ["p", *PRELUDE_REFUSED, *opened(file_)]


@pytest.mark.parametrize("file_", UNKNOWN_FILES)
def test_an_unknown_stream_of_an_env_file_heredoc_is_read_both_ways(tmp_path, file_):
    # It may be the entry's stdout or the log's stderr: both readings take it.
    run = SHOWN_PY.format(' >> "$GITHUB_OUTPUT"', f'{STREAM_PRELUDE}print(p, {file_})')
    write(tmp_path, REL, workflow(run, env=P_ENV))
    [body] = guard.bodies_of(tmp_path, tmp_path / REL)
    checker = guard.Checker(body, [body], (), set())
    [k] = [k for k, u in enumerate(checker.units) if u.text.startswith("print(")]
    assert checker.envfile_template(k) == ["p"]
    assert checker.log_template(k) == ["p"]
    assert checker.leading_print(k)
    # As stdout, the value begins the entry as well (#515).
    assert [n for _, n in names(tmp_path)] == [
        "p", guard.LEADING, guard.ENV_LEADING, *PRELUDE_REFUSED, *opened(file_)]


def test_an_unknown_stream_of_a_summary_heredoc_is_read_both_ways(tmp_path):
    run = SHOWN_PY.format(' >> "$GITHUB_STEP_SUMMARY"', f'{STREAM_PRELUDE}print(f"x {{p}}", file=err)')
    write(tmp_path, REL, workflow(run, env=P_ENV))
    messages = [f["message"] for f in guard.audit(tmp_path, ())[0]]
    refused = [m for m in messages if m.startswith(f"`{guard.UNKNOWN_WRITER}`")]
    assert len(refused) == len(PRELUDE_REFUSED) and len(messages) == len(refused) + 2
    assert any("log line" in m for m in messages) and any("step-summary" in m for m in messages)


OWN_FILE = 'open("/tmp/o", "w")'


@pytest.mark.parametrize("opener", ["", " > /tmp/o", ' >> "$GITHUB_OUTPUT"'])
@pytest.mark.parametrize("line", [
    'print(f"x {p}", file=open("/tmp/f", "w"))',
    'print(f"x {p}", file=io.open("/tmp/f", "w"))',
    'f = open("/tmp/f", "w")\nprint(f"x {p}", file=f)',
    'with open("/tmp/f", "w") as out:\n    print(f"x {p}", file=out)',
    'with open("/tmp/a") as src, open("/tmp/f", "w") as out:\n    print(f"x {p}", file=out)',
])
def test_a_print_to_a_file_the_heredoc_opens_is_read(tmp_path, opener, line):
    # Refused although harmless (#511): the guard can't tell a file of the
    # heredoc's own from a standard stream, so it reads the print as both.
    assert check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV) == ["p"]


def test_a_print_to_a_file_the_heredoc_opens_is_a_summary_line_too(tmp_path):
    line = f'print(f"x {{p}}", file={OWN_FILE})'
    write(tmp_path, REL, workflow(SHOWN_PY.format(' >> "$GITHUB_STEP_SUMMARY"', line), env=P_ENV))
    messages = [f["message"] for f in guard.audit(tmp_path, ())[0]]
    assert len(messages) == 2
    assert any("log line" in m for m in messages) and any("step-summary" in m for m in messages)


@pytest.mark.parametrize("opener", ["", ' >> "$GITHUB_OUTPUT"'])
@pytest.mark.parametrize("line", [
    f'print(f"x {{shown(p)}}", file={OWN_FILE})',
    f'f = {OWN_FILE}\nprint(f"x={{shown(p)}}", file=f)',
    f'f = {OWN_FILE}\nf.write(shown(p))',
])
def test_a_masked_value_into_a_file_the_heredoc_opens_is_clean(tmp_path, opener, line):
    assert check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV) == []


@pytest.mark.parametrize("opener", ["", " > /tmp/o", ' >> "$GITHUB_OUTPUT"', ' >> "$GITHUB_STEP_SUMMARY"'])
def test_a_write_to_a_file_the_heredoc_opens_is_not_read(tmp_path, opener):
    # Not covered, as on develop: a write that isn't a named print isn't read.
    assert check(tmp_path, SHOWN_PY.format(opener, f'f = {OWN_FILE}\nf.write(p)'), env=P_ENV) == []


@pytest.mark.parametrize("line", [
    # A path that names a standard stream after all.
    'print(f"x {p}", file=open("//dev/stdout", "w"))',
    'print(f"x {p}", file=open("/./dev/stderr", "w"))',
    'print(f"x {p}", file=open("../../../../dev/stderr", "w"))',
    'os.chdir("/")\nprint(f"x {p}", file=open("dev/stderr", "w"))',
    'print(f"x {p}", file=open(rb"/dev/stderr", "w"))',
    'print(f"x {p}", file=open("/\\x64ev/stderr", "w"))',
    'print(f"x {p}", file=open("/tmp/o", "w", opener=lambda a, b: 2))',
    # A name bound to a file, rebound to a stream.
    f'f = {OWN_FILE}\nx = 1; f = sys.stderr\nprint(f"x {{p}}", file=f)',
    f'f = {OWN_FILE}\ng = lambda f=sys.stderr: print(f"x {{p}}", file=f)\ng()',
    f'f = {OWN_FILE}\nmatch sys.stderr:\n    case f:\n        print(f"x {{p}}", file=f)',
    f'f = {OWN_FILE}\ndef g(\n    f,\n):\n    print(f"x {{p}}", file=f)\ng(sys.stderr)',
    f'f = {OWN_FILE}\ndef g(\n    f=sys.stderr,\n):\n    print(f"x {{p}}", file=f)\ng()',
    f'f = {OWN_FILE}\nexec("f = sys.stderr")\nprint(f"x {{p}}", file=f)',
    f'f = {OWN_FILE}\nglobals().update(f=sys.stderr)\nprint(f"x {{p}}", file=f)',
    f'f = {OWN_FILE}\nsetattr(sys.modules[__name__], "f", sys.stderr)\nprint(f"x {{p}}", file=f)',
    # Names bound otherwise, as the first cut of #511 already refused.
    f'f = {OWN_FILE}\nf = sys.stderr\nprint(f"x {{p}}", file=f)',
    f'f = {OWN_FILE}\nif p:\n    f, g = sys.stderr, 1\nprint(f"x {{p}}", file=f)',
    'from sys import stderr as out\nwith open("/tmp/f", "w") as out:\n    print(f"x {p}", file=out)',
    'f = open(f"/dev/{p}", "w")\nprint(f"x {p}", file=f)',
    'f = open("/proc/self/fd/2", "w")\nprint(f"x {p}", file=f)',
])
def test_a_file_that_may_be_a_stream_is_read(tmp_path, line):
    # The bypasses of an "own file" exception (#511): every one reaches the log.
    # A line that hands sys.stderr on is refused on its own as well (#588).
    # One in a string (`exec`) isn't seen.
    handed_on = re.search(r'(?<!exec\("f = )sys\.stderr|import stderr', line)
    assert check(tmp_path, SHOWN_PY.format("", line), env=P_ENV) == ["p"] + [guard.UNKNOWN_WRITER] * bool(handed_on)


@pytest.mark.parametrize("line, name", [
    (f'print(print("x", p), file={OWN_FILE})', "print"),
    (f'print(sys.stderr.write(p), file={OWN_FILE})', "sys.stderr.write"),
    (f'print(f"{{print(p)}}", file={OWN_FILE})', "print"),
])
def test_a_print_nested_in_a_print_to_a_file_is_read(tmp_path, line, name):
    # The inner print reaches the log whatever the outer one's file is.
    assert check(tmp_path, SHOWN_PY.format("", line), env=P_ENV) == [name, guard.LEADING]


def test_a_print_to_a_stream_path_reaches_an_env_file_unmasked(tmp_path):
    # `//dev/stdout` is the heredoc's stdout: the env file.
    run = SHOWN_PY.format(' >> "$GITHUB_OUTPUT"', 'print(f"x={p}", file=open("//dev/stdout", "w"))')
    assert check(tmp_path, run, env=P_ENV) == ["p"]


@pytest.mark.parametrize("value, stream", [
    ("sys.stdout", "stdout"), ("sys.__stdout__", "stdout"), ("( sys.stdout )", "stdout"),
    ("sys.stderr", "stderr"), ("sys.__stderr__", "stderr"), ("((sys.stderr))", "stderr"),
    ('open("out.txt", "w")', "unknown"), ("io.open('out.txt')", "unknown"), ("out", "unknown"),
    ("err", "unknown"), ("stderr", "unknown"), ("sys.stderr if c else sys.stdout", "unknown"),
    ("open(2, 'w')", "unknown"), ('open("/dev/stdout", "w")', "unknown"), ('open(path, "w")', "unknown"),
    ('open("a").buffer', "unknown"), ("(sys.stderr).buffer", "unknown"),
])
def test_file_stream(value, stream):
    assert guard.file_stream(value) == stream


@pytest.mark.parametrize("opener", [" > /tmp/o", ' >> "$GITHUB_OUTPUT"', ' >> "$GITHUB_STEP_SUMMARY"'])
@pytest.mark.parametrize("call", [
    'print(\n    f"x {p}",\n    file=sys.stderr)',
    'print("x",\n      p,\n      file=sys.stderr)',
    'print("x", p,\n      end="\\n", file=sys.stderr)',
    'print("x",\n      p,\n      file=sys.__stderr__)',
    'print("x",\n      p,\n      file=err)',
])
def test_a_stderr_file_on_a_continuation_line_makes_the_call_a_log_line(tmp_path, opener, call):
    # The stream is read from the joined call, not from its first line (#511):
    # the call is a log line whatever the heredoc's stdout does.
    run = SHOWN_PY.format(opener, f"err = sys.stderr\n{call}")
    write(tmp_path, REL, workflow(run, env=P_ENV))
    log = [f for f in guard.audit(tmp_path, ())[0] if "log line or env-file" in f["message"]]
    [body] = guard.bodies_of(tmp_path, tmp_path / REL)
    first = body.first_line + next(u.index for u in guard.Checker(body, [body], (), set()).units
                                   if u.text.startswith("print("))
    assert [(f["line"], f["message"].split("`")[1]) for f in log if f["line"] == first] == [(first, "p")]


@pytest.mark.parametrize("opener", [" > /tmp/o", ' >> "$GITHUB_OUTPUT"'])
def test_a_masked_stderr_call_over_lines_stays_clean(tmp_path, opener):
    call = 'print("x",\n      shown(p),\n      file=sys.stderr)'
    assert check(tmp_path, SHOWN_PY.format(opener, call), env=P_ENV) == []
    shutil.rmtree(tmp_path / ".github")
    # Its stdout twin into a file is no log line.
    call = 'print("x",\n      p,\n      file=sys.stdout)'
    assert check(tmp_path, SHOWN_PY.format(" > /tmp/o", call), env=P_ENV) == []


def test_a_print_inside_a_string_literal_is_refused_although_harmless(tmp_path):
    # Documented under "Refused although harmless": calls are found by name.
    assert check(tmp_path, SHOWN_PY.format("", 'msg = "use print(p)"'), env=P_ENV) == ["p", guard.LEADING]


TRIPLE_QUOTED_STDERR = [
    "print(p, end='''it's''', file=sys.stderr)",
    'print(p, end="""it"s""", file=sys.stderr)',
    "print(p, sep='''it's''', file=sys.stderr)",
    "print(p, end=f'''it's''', file=sys.stderr)",
    "print(p, end=rb'''it's''', file=sys.stderr)",
    "print(p, end='''it's\n''', file=sys.stderr)",
]


@pytest.mark.parametrize("opener", [" > f.txt", " | cat"])
@pytest.mark.parametrize("line", TRIPLE_QUOTED_STDERR)
def test_a_triple_quoted_argument_does_not_hide_a_stderr_file(tmp_path, opener, line):
    # A quote inside a Python triple quote left the scan in an open quote
    # (#511): the call read as unclosed, `file=sys.stderr` as part of `end=`,
    # and the print as a stdout one into the heredoc's file. Develop read it.
    assert check(tmp_path, LOG_PY.replace("<<'PY'", "<<'PY'" + opener).format(line), env=P_ENV)[0] == "p"


@pytest.mark.parametrize("line, expected", [
    ("print(f\"x {p}\", '''it's''', file=sys.stderr)", ["p"]),
    ("print(shown(p), end='''it's''', file=sys.stderr)", [guard.LEADING]),
])
def test_a_triple_quoted_argument_keeps_its_call_a_stderr_print(tmp_path, line, expected):
    assert check(tmp_path, SHOWN_PY.format(" > f.txt", line), env=P_ENV) == expected


@pytest.mark.parametrize("opener", ["", " > f.txt", ' >> "$GITHUB_OUTPUT"'])
@pytest.mark.parametrize("line", [
    "print(f\"x {shown(p)}\", end='''it's''', file=sys.stderr)",
    "print('''it's a \"quote\"''', file=sys.stderr)",
    "print(f'''it's {shown(p)}''', file=sys.stderr)",
    "print(\"x\", '''it's''', sep=\"\"\" \"\"\", file=sys.stderr)",
])
def test_a_masked_or_literal_triple_quoted_stderr_print_is_clean(tmp_path, opener, line):
    assert check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV) == []


def test_a_pure_triple_quoted_literal_log_print_is_clean(tmp_path):
    assert check(tmp_path, LOG_PY.format("print(f'''it's''')"), env=P_ENV) == []


@pytest.mark.parametrize("text, close", [
    ("print(p, end='''it's''', file=sys.stderr) # x", 41),
    ('print(p, end="""a"b""")', 23),
    ("print(p, end='''it's", None),
    ("print('''a)''')", 15),
])
def test_call_close_reads_triple_quotes(text, close):
    assert guard.call_close(text, len("print(")) == close


def test_call_args_reads_triple_quotes():
    text = "print(p, end='''it's, (''', file=sys.stderr)"
    assert guard.call_args(text, len("print(")) == ["p", "end='''it's, ('''", "file=sys.stderr"]
    assert guard.bracket_state("print('''a\n", len("print(")) == (1, "'''")
    # Carried over a continuation line: a lone `'` doesn't end it, `'''` does.
    assert guard.bracket_state("it's\nb'''), x", 0, 1, "'''") == (0, None)


UNCLOSED = "print(p,\n" + '      "x",\n' * (guard.JOINED_LINES + 1) + "      file=sys.stderr)"


@pytest.mark.parametrize("opener", [" > f.txt", " | cat"])
def test_a_print_not_closed_in_the_joined_text_reaches_the_log(tmp_path, opener):
    # Fails closed (#511): its `file=` may sit past the lines joined, so it is
    # read as both streams, never as a stdout print into the heredoc's file.
    assert check(tmp_path, LOG_PY.replace("<<'PY'", "<<'PY'" + opener).format(UNCLOSED), env=P_ENV) == [
        # The `file=sys.stderr` past the lines joined is no print's to the guard (#588).
        "p", guard.LEADING, guard.UNKNOWN_WRITER]


def test_a_print_not_closed_in_the_joined_text_is_read_both_ways_in_an_env_file_heredoc(tmp_path):
    run = SHOWN_PY.format(' >> "$GITHUB_OUTPUT"', UNCLOSED)
    write(tmp_path, REL, workflow(run, env=P_ENV))
    [body] = guard.bodies_of(tmp_path, tmp_path / REL)
    checker = guard.Checker(body, [body], (), set())
    k = next(k for k, u in enumerate(checker.units) if u.text.startswith("print("))
    [call] = guard.print_calls(checker.joined(k), "py")
    assert call.unknown and call.read_by(True, False) and call.read_by(False, True)
    assert checker.envfile_template(k) == ["p"]
    assert checker.log_template(k) == ["p"]


@pytest.mark.parametrize("opener", [" > f.txt", " | cat", ' >> "$GITHUB_OUTPUT"'])
@pytest.mark.parametrize("line", [
    'print(p, **{"file": sys.stderr})',
    'kw = {"file": sys.stderr}\nprint(p, **kw)',
    'print(p,\n      **kw)',
])
def test_a_spread_keyword_argument_makes_the_stream_unknown(tmp_path, opener, line):
    # Fails closed (#511): `**` may carry any `file=`, so the call reaches the
    # log whatever the heredoc's stdout does.
    run = LOG_PY.replace("<<'PY'", "<<'PY'" + opener).format(line)
    write(tmp_path, REL, workflow(run, env=P_ENV))
    [body] = guard.bodies_of(tmp_path, tmp_path / REL)
    checker = guard.Checker(body, [body], (), set())
    k = next(k for k, u in enumerate(checker.units) if u.text.startswith("print("))
    [call] = guard.print_calls(checker.joined(k), "py")
    assert call.unknown
    assert "p" in checker.log_template(k)
    assert guard.main(["--root", str(tmp_path)]) == 1


@pytest.mark.parametrize("opener, line", [
    (" > f.txt", 'print(f"{d[")"]}", p, file=sys.stderr)'),
    (" > f.txt", "print(\"x\", f\"{'''\")'''}\", p, file=sys.stderr)"),
    (" | cat", 'print("x", f"{")"}", p, file=sys.stderr)'),
    (" > f.txt", 'print("x", f"{shown(")")}", p, file=sys.stderr)'),
])
def test_a_same_quote_f_string_field_makes_the_stream_unknown(tmp_path, opener, line):
    # Fails closed (#511): since Python 3.12 (PEP 701) a replacement field may
    # hold the f-string's own quote; the scan ends the f-string there, closes
    # the call early and loses `file=sys.stderr`. Such a call reaches the log.
    run = SHOWN_PY.format(opener, line)
    write(tmp_path, REL, workflow(run, env=P_ENV))
    [body] = guard.bodies_of(tmp_path, tmp_path / REL)
    checker = guard.Checker(body, [body], (), set())
    k = next(k for k, u in enumerate(checker.units) if u.text.startswith("print("))
    [call] = guard.print_calls(checker.joined(k), "py")
    assert call.unknown and call.read_by(True, False) and call.read_by(False, True)
    assert checker.log_template(k)
    assert guard.main(["--root", str(tmp_path)]) == 1


@pytest.mark.parametrize("text, found", [
    ('print(f"{d[")"]}", p)', True),
    ("print(f'{d[')']}')", True),
    ("print(f\"{'''\")'''}\")", True),
    ("print(F\"{x}\", rf\"{d[\"k\"]}\")", True),
    ('print(f"""{d[""\"k""\"]}""")', True),
    ("print(f\"{d['k']}\")", False),
    ('print(f"""{"a"}""")', False),
    ('print(f"{{")', False),
    ('print(f"{{)}}", p)', False),
    ('print(f"x {shown(p)!r:>{9}}")', False),
    ("print(f'x {shown(p)} \"q\"')", False),
    ('print("{" + p + "}")', False),
    ('print(b"{\\"}")', False),
])
def test_same_quote_field_finds_only_the_pep_701_form(text, found):
    assert guard.same_quote_field(text, len("print("), len(text)) is found


@pytest.mark.parametrize("text, found", [
    ('print(t"{d[")"]}", p)', True),
    ('print(rt"{d[")"]}", p)', True),
    ('print(rf"\\{d[")"]}", p)', True),
    ('print(Rf"\\{d[")"]}", p)', True),
    ('print(f"\\{d[")"]}", p)', True),
    ("print(t\"{d['k']}\")", False),
    ('print(f"\\N{LINE FEED}", p)', False),
    ('print(rb"\\{")', False),
])
def test_same_quote_field_reads_t_strings_and_a_backslash_before_a_field(text, found):
    # PEP 750 t-strings take fields as f-strings do, and a `\{` opens one
    # all the same, in a raw f-string too; `\N{...}` is a named escape.
    assert guard.same_quote_field(text, len("print("), len(text)) is found


@pytest.mark.parametrize("lines", [
    ['d = {")": 1}', 'print(rf"\\{d[")"]}", p, file=sys.stderr)'],
    ['d = {")": 1}', 'print(fr"x\\{d[")"]}", p, file=sys.stderr)'],
    ['d = {")": 1}', 'print(Rf"\\{d[")"]}", p, file=sys.stderr)'],
    ["d = {')': 1}", "print(rf'\\{d[')']}', p, file=sys.stderr)"],
    ['d = {")": 1}', 'print(f"\\{d[")"]}", p, file=sys.stderr)'],
    ['d = {")": 1}', 'print(t"{d[")"]}", p, file=sys.stderr)'],
    ['d = {")": 1}', 'print(rt"{d[")"]}", p, file=sys.stderr)'],
    ['d = {")": 1}', 'print(f"{1 # }', ' + d[")"]}", p, file=sys.stderr)'],
    ['print("see stderr:", p)'],
    ['print(p)  # file=sys.stderr'],
    ['print(p, "stderr", file=sys.stdout)'],
])
def test_a_print_whose_text_names_stderr_or_file_reaches_the_log(tmp_path, lines):
    # The text backstop (#511): where the parse loses `file=sys.stderr` -- a
    # `\{` in a raw f-string, a t-string, a `}` in a comment inside a field
    # -- or the text names `stderr` or `file=` beside a stdout call, the
    # call is read as reaching the log, whatever the heredoc's stdout does.
    # `print("see stderr:", p)` into a file is harmless, refused fail-closed.
    run = SHOWN_PY.format(" > f.txt", "\n".join(lines))
    assert check(tmp_path, run, env=P_ENV) != []
    assert guard.main(["--root", str(tmp_path)]) == 1


@pytest.mark.parametrize("line", [
    'print(f"x {shown(p)}", file=sys.stderr)',
    'print(t"x {shown(p)}", file=sys.stderr)',
    'print("x", file=sys.stderr)',
    'print(p)',
    'print("no stderr here", end="")',
    'print("see stderr")',
    'print("a", p, file=sys.stdout)',
    'print(p); print("x", file=sys.stderr)',
    'stderr_note = 1\nprint(p, stderr_note)',
])
def test_the_text_backstop_leaves_clean_prints_clean(tmp_path, line):
    # A stdout print into a file is not a log line; the backstop only reads
    # text up to the next print after a `;`, and a literal stays clean.
    assert check(tmp_path, SHOWN_PY.format(" > f.txt", line), env=P_ENV) == []


def test_the_text_backstop_takes_the_text_past_a_misread_close_as_a_value():
    text = 'print(f"{1 # }\n + d[")"]}", p, file=sys.stderr)'
    [call] = guard.print_calls(text, "py")
    assert call.unknown and call.end == len(text)
    assert call.args[-1] == '"]}", p, file=sys.stderr)'


@pytest.mark.parametrize("line", [
    'kw = {"file": sys.stderr}\nprint(p, \\\n      **kw)',
    "print(p, \\\n  file=sys.stderr)",
])
def test_a_keyword_on_a_continued_line_is_read(tmp_path, line):
    # A backslash continuation left `\` and the line end in front of the
    # argument (#511), so neither `**kw` nor `file=` was seen as such and the
    # stderr print counted as a stdout one into the heredoc's file.
    assert "p" in check(tmp_path, LOG_PY.replace("<<'PY'", "<<'PY' > f.txt").format(line), env=P_ENV)


def test_call_args_reads_a_line_continuation_as_a_space():
    text = 'print(p, \\\n  file=sys.stderr, \\\n  **kw, end="\\\n")'
    assert guard.call_args(text, len("print(")) == ["p", "file=sys.stderr", "**kw", 'end="\\\n"']


@pytest.mark.parametrize("opener", ["", " > f.txt"])
@pytest.mark.parametrize("line", [
    'print(f"x {shown(p)}", \\\n  file=sys.stderr)',
    'print("a", \\\n  "b", file=sys.stderr)',
    "print(f'x {shown(p)} \"q\"', file=sys.stderr)",
    'print(f"{{)}}", file=sys.stderr)',
])
def test_a_masked_or_literal_continued_or_quoted_stderr_print_is_clean(tmp_path, opener, line):
    assert check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV) == []


def test_a_different_quote_f_string_field_keeps_its_reading(tmp_path):
    line = 'd = {"k": 1}\nprint(f"{d[\'k\']}")'
    assert check(tmp_path, LOG_PY.format(line), env=P_ENV) == ["d", guard.LEADING]
    [call] = guard.print_calls("print(f\"{d['k']}\")", "py")
    assert not call.unknown and not call.to_stderr


# --- #511: a heredoc whose stdout is piped into a command -------------------

PIPED = [" | cat", " |& cat", " | tee out.log", " | jq . > out.json"]


@pytest.mark.parametrize("opener", PIPED)
@pytest.mark.parametrize("line, expected", [
    ('print(f"::warning::{p}")', ["p"]),
    ('print(f"x {p}")', ["p"]),
    ("print(p)", ["p", guard.LEADING]),
    ('sys.stdout.write(f"x {p}\\n")', ["p"]),
])
def test_a_python_heredoc_piped_into_a_command_reads_its_stdout_as_the_log(tmp_path, opener, line, expected):
    # Develop flagged `::warning::` through the literal command on the line;
    # with the strict reading the pipe hid every stdout print. `cat` prints it
    # to the log at runtime, so a pipe is read as the log, failing closed.
    run = LOG_PY.replace("<<'PY'", "<<'PY'" + opener).format(line)
    assert check(tmp_path, run, env=P_ENV) == expected


@pytest.mark.parametrize("opener", [" | cat", " |& cat"])
@pytest.mark.parametrize("line", ["console.log(`::warning::${p}`);", "console.log(`x ${p}`);",
                                  "process.stdout.write(`x ${p}\\n`);"])
def test_a_node_heredoc_piped_into_a_command_reads_its_stdout_as_the_log(tmp_path, opener, line):
    run = LOG_JS.replace("<<'JS'", "<<'JS'" + opener).format(line)
    assert check(tmp_path, run, env=P_ENV) == ["p"]


@pytest.mark.parametrize("opener", PIPED)
@pytest.mark.parametrize("line", [
    'print(f"x {shown(p)}")',
    'print("fixed")',
    'print("::notice::fixed", end="")',
    'sys.stdout.write("x\\n")',
])
def test_a_masked_or_literal_print_piped_into_a_command_is_clean(tmp_path, opener, line):
    assert check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV) == []


@pytest.mark.parametrize("opener", [" | cat", " |& cat"])
@pytest.mark.parametrize("line", ["console.log(`x ${shown(p)}`);", "console.log('fixed');"])
def test_a_masked_or_literal_node_print_piped_into_a_command_is_clean(tmp_path, opener, line):
    run = LOG_JS_SHOWN.replace("<<'JS'", "<<'JS'" + opener).format(line)
    assert check(tmp_path, run, env=P_ENV) == []


TEE_ENV = ' | tee -a "$GITHUB_OUTPUT"'


def test_a_heredoc_teed_into_an_env_file_is_read_as_the_log_as_well(tmp_path):
    # `tee` writes the env file and its stdout, the log: the entry is read as
    # one (`shown(p)` is clean there) and as a log line, which it begins.
    run = SHOWN_PY.format(TEE_ENV, "print(shown(p))")
    assert check(tmp_path, run, env=P_ENV) == [guard.LEADING, guard.ENV_LEADING]
    write(tmp_path, REL, workflow(run, env=P_ENV))
    [body] = guard.bodies_of(tmp_path, tmp_path / REL)
    checker = guard.Checker(body, [body], (), set())
    k = next(k for k, u in enumerate(checker.units) if u.text.startswith("print("))
    unit = checker.units[k]
    assert unit.dest == "envfile" and unit.piped and unit.stdout_logged()


@pytest.mark.parametrize("line, expected", [
    ('print(f"v={p}")', ["p"]),
    ('print(f"v={shown(p)}")', []),
])
def test_a_raw_entry_teed_into_an_env_file_is_a_finding(tmp_path, line, expected):
    assert check(tmp_path, SHOWN_PY.format(TEE_ENV, line), env=P_ENV) == expected


def test_a_redirected_env_file_heredoc_does_not_read_stdout_as_the_log(tmp_path):
    # The env-file reading alone: no pipe, so stdout isn't the log and a
    # masked entry doesn't begin a log line -- it begins the entry, which
    # the env-file line-start rule refuses (#515).
    assert check(tmp_path, SHOWN_PY.format(' >> "$GITHUB_OUTPUT"', "print(shown(p))"), env=P_ENV) == [
        guard.ENV_LEADING]


def test_a_heredoc_teed_into_the_summary_is_read_as_the_log_as_well(tmp_path):
    run = SHOWN_PY.format(' | tee -a "$GITHUB_STEP_SUMMARY"', 'print(f"x {p}")')
    # Read by the summary rule and by the log rule both.
    assert sorted(check(tmp_path, run, env=P_ENV)) == ["p", "p"]


# --- #513 (review round 2): interpreter suffixes, first interpreter, ------
# --- string-aware decorator walk, tee process substitutions, every print ---


@pytest.mark.parametrize("command", [
    "python3.13t -", "python3.14t -", "python3.13d -", "python3.13td -", "python3.12m -", "python3.7m -",
    "python3.13t.exe -", "pypy3.10t -", "/usr/bin/python3.13t -", "${PY:-python3.13t} -",
])
def test_issue_513_an_interpreter_with_a_build_suffix_reads_the_heredoc(tmp_path, command):
    # A free-threaded (`t`), debug (`d`) or pymalloc (`m`) CPython build is
    # still Python: its heredoc is read.
    run = f"{command} <<'PY'\n{PY_513_BODY}print(f\"::error::{{p}}\")\nPY"
    assert check(tmp_path, run) == ["p"]


@pytest.mark.parametrize("command", ["node - python3", "python3 - node"])
def test_issue_513_a_python_name_anywhere_before_the_heredoc_reads_it_as_python(tmp_path, command):
    # As on develop: Python is searched for first over the whole text before
    # the `<<`, so `node - python3` is read as Python (refused although harmless).
    assert check(tmp_path, f"{command} <<'PY'\n{PY_513_BODY}print(f\"::error::{{p}}\")\nPY") == ["p"]


@pytest.mark.parametrize("command", ["env X=node python3 -", "PY=python3; $PY -"])
def test_issue_513_an_interpreter_name_in_an_assignment_reads_the_heredoc(tmp_path, command):
    assert check(tmp_path, f"{command} <<'PY'\n{PY_513_BODY}print(f\"::error::{{p}}\")\nPY") == ["p"]


@pytest.mark.parametrize("decorator", ['@(lambda f:\n    "(" and str)', "@(lambda f:\n    str)  # ("])
def test_issue_513_a_bracket_in_a_string_or_comment_does_not_end_the_decorator_walk(tmp_path, decorator):
    run = (f"{HELPER}\npython3 - <<'PY'\nimport os, re, sys\n{decorator}\n{ISSUE_513_PY_HELPER}"
           "p = os.environ['VALUE']\nprint(f\"x {shown(p)}\")\nPY")
    assert check_513(tmp_path, run) == ["shown"]


def test_issue_513_a_bracket_in_a_string_above_the_python_shown_keeps_it_canonical(tmp_path):
    run = (f"{HELPER}\npython3 - <<'PY'\nimport os, re, sys\nx = (\n    \")\")\n{ISSUE_513_PY_HELPER}"
           "p = os.environ['VALUE']\nprint(f\"x {shown(p)}\")\nPY")
    assert check_513(tmp_path, run) == []


@pytest.mark.parametrize("line, leads", [
    ('echo x | tee >(printf "%s\\n" "$VALUE")', True),
    ('echo x | tee >(sed "s/x/$VALUE/")', False),
    ('echo x | tee f | tee >(cat; echo "$VALUE")', True),
])
def test_issue_513_a_process_substitution_among_tee_s_words_prints(tmp_path, line, leads):
    # Since #515 a print inside a `>(...)` is a log print of its own, so a
    # value that begins its text is a leading value as well.
    assert check(tmp_path, f"{HELPER}\n{line}") == ["VALUE"] + [guard.LEADING] * leads


def test_issue_513_tee_s_file_words_stay_unprinted(tmp_path):
    assert check(tmp_path, f'{HELPER}\necho x | tee "$VALUE"') == []


@pytest.mark.parametrize("line", [
    'echo x; echo "$VALUE"',
    'echo x | tee f; echo "$VALUE"',
    'echo x | tee f && echo "$VALUE"',
    'echo x > f; echo "$VALUE"',
])
def test_issue_513_every_print_of_a_line_is_read(tmp_path, line):
    # Not only the first: the second print reaches the log, and its value
    # begins the printed line.
    assert check(tmp_path, f"{HELPER}\n{line}") == ["VALUE", guard.LEADING]


@pytest.mark.parametrize("line", [
    'echo x > f; echo "y $(shown "$VALUE")"',
    '{ echo a; echo "x $VALUE"; } > f',
    '( echo "x $VALUE" ) > f',
    'if true; then echo "x $VALUE"; fi > f',
    'case "$a" in x) echo "y $VALUE" ;; esac > f',
    '{ { echo "x $VALUE"; } | tee x; } > f',
])
def test_issue_513_a_later_print_masked_or_redirected_with_its_group_is_clean(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == []


@pytest.mark.parametrize("line", [
    '{ echo a; } > f; echo "x $VALUE"',
    'echo "x $VALUE"; foo | sed s/a/b/',
    '( echo "x $VALUE" ) | tee f',
])
def test_issue_513_a_print_outside_a_redirected_group_or_pipeline_is_a_log_print(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == ["VALUE"]


ISSUE_513_PY_ENV_BODY = "import os\nprint(os.environ['VALUE'])\n"


@pytest.mark.parametrize("command", [
    "node --version; python3 -", "ls node_modules && python3 -", "jq . nodes.json | python3 -",
    "node_version=20 python3 -", "bundle exec rake && python3 -", "node -e 'console.log(1)' | python3 -",
    "node build.js && python3 -", "npm ci && node --version && python3 -", "cd bundle && python3 -",
    "cat nodes.txt | python3 -", "./bin/bunyan x | python3 -", "denormalize x && python3 -",
    "cd deno-app; python3 -", "nodeinfo | python3 -", "y=$(node -v; python3 -",
])
def test_issue_513_a_node_name_beside_a_python_one_leaves_the_heredoc_python(tmp_path, command):
    # Python is searched for first over the whole text before the `<<`.
    run = f"{command} <<'PY'\n{ISSUE_513_PY_ENV_BODY}PY"
    assert check(tmp_path, run) == ["os.environ", guard.LEADING]


@pytest.mark.parametrize("command", ["python_version=3 node -", "pythonpath=x node -", "cat pythonic.json | node -"])
def test_issue_513_python_inside_a_longer_word_leaves_the_heredoc_node(tmp_path, command):
    # PY_INTERPRETER needs a word end after the name: `python_version`,
    # `pythonpath` and `pythonic` name no interpreter.
    run = f"{command} <<'JS'\nconsole.log(process.env.VALUE)\nJS"
    assert check(tmp_path, run) == ["process.env.VALUE", guard.LEADING]


@pytest.mark.parametrize("command", ['f() { python3 "$@"; }; f -', 'PY=python3; "$PY" -'])
def test_issue_513_an_interpreter_named_anywhere_on_the_line_reads_the_heredoc(tmp_path, command):
    run = f"{command} <<'PY'\n{ISSUE_513_PY_ENV_BODY}PY"
    assert check(tmp_path, run) == ["os.environ", guard.LEADING]


@pytest.mark.parametrize("decorator", [
    '@(lambda f:\n    f"{"("}" and str)',
    '@(lambda f:\nf"{"("}" and str)',
    "@(lambda f:\nstr\n)",
])
def test_issue_513_a_decorator_continued_through_a_nested_f_string_is_not_canonical(tmp_path, decorator):
    # A PEP 701 f-string nests quotes, so no bracket count through it proves
    # where the decorator ends.
    run = (f"{HELPER}\npython3 - <<'PY'\nimport os, re, sys\n{decorator}\n{ISSUE_513_PY_HELPER}"
           "p = os.environ['VALUE']\nprint('x', shown(p))\nPY")
    assert check_513(tmp_path, run) == ["shown"]


@pytest.mark.parametrize("line", [
    'echo a; echo "$(shown "$VALUE")" | tee -a "$GITHUB_ENV"',
    'echo a > f; echo "$(shown "$VALUE")" | tee -a "$GITHUB_ENV"',
    'echo a > f; echo "$(shown "$VALUE")" | tee -a "$GITHUB_OUTPUT"',
])
def test_issue_513_a_later_print_teed_into_an_env_file_keeps_the_line_start_rule(tmp_path, line):
    # Since #515 the entry begins with the value as well (`<env line start>`).
    assert check(tmp_path, f"{HELPER}\n{line}") == [guard.LEADING, guard.ENV_LEADING]


def test_issue_513_a_later_print_teed_into_an_env_file_with_a_literal_first_is_clean(tmp_path):
    assert check(tmp_path, f'{HELPER}\necho a; echo "x=$(shown "$VALUE")" | tee -a "$GITHUB_ENV"') == []


# --- #513 (review round 4): interpreter detection as on develop; every ------
# --- print of a line piped into tee or cat read by the line-start rule -------

# Forms that a narrower interpreter reading of earlier rounds let through:
# each is refused as on develop, its heredoc read as Python.
ISSUE_513_INTERPRETER_BLOCKERS = [
    "node --version; python3 -", "ls node_modules && python3 -", "jq . nodes.json | python3 -",
    "node_version=20 python3 -", "bundle exec rake && python3 -", "docker exec -i node python3 -",
    "kubectl exec -i node-0 -- python3 -", "ssh node-a 'python3 -'", "sudo -u bun python3 -",
    "env -C node python3 -", "case $x in (node) python3 -", "/opt/node/bin/python3 -", "./node/python3 -",
    "node-env/bin/python -", 'PY=python3; env "$PY" -', "PY=python3; sudo $PY -",
    'PY=python3; timeout 5 "$PY" -', "python3 - ${X//;/,}", "python3 - ${X:-a|b}", "python3 - ${X//&/x}",
    "python3 - <&0", "python3 - 3<&0", "python3 - $[1|2]", "python3 - $'a\\';b'", "python3.13t -",
    "python3.12m -", "python3.13t.exe -", "pypy3.10 -", "${PY:-python3} -", "python.exe -", "python3-dbg -",
    "node - python3", "python3 - node", "./run-python-tests.sh",
]


@pytest.mark.parametrize("command", ISSUE_513_INTERPRETER_BLOCKERS)
def test_issue_513_an_interpreter_blocker_of_the_review_rounds_is_refused(tmp_path, command):
    assert check(tmp_path, f"{command} <<'PY'\n{ISSUE_513_PY_ENV_BODY}PY") == ["os.environ", guard.LEADING]


@pytest.mark.parametrize("command", ['NODE=node; env "$NODE" -', "pythonpath=x node -", "cat pythonic.json | node -"])
def test_issue_513_a_node_blocker_of_the_review_rounds_is_refused(tmp_path, command):
    run = f"{command} <<'JS'\nconsole.log(process.env.VALUE)\nJS"
    assert check(tmp_path, run) == ["process.env.VALUE", guard.LEADING]


@pytest.mark.parametrize("sink", [' >> "$GITHUB_OUTPUT"', ' >> "$GITHUB_STEP_SUMMARY"'])
@pytest.mark.parametrize("command", [
    "docker exec -i node python3 -", "PY=python3; sudo $PY -", "python3 - ${X:-a|b}", "/opt/node/bin/python3 -",
])
def test_issue_513_an_interpreter_blocker_into_an_env_file_or_the_summary_is_refused(tmp_path, command, sink):
    assert "os.environ" in check(tmp_path, f"{command} <<'PY'{sink}\n{ISSUE_513_PY_ENV_BODY}PY")


@pytest.mark.parametrize("line", [
    'echo a; { echo "$M=1"; } | tee -a "$GITHUB_ENV"',
    'echo a; ( echo "$M=1" ) | tee -a "$GITHUB_ENV"',
    'echo a; if true; then echo "$M=1"; fi | tee -a "$GITHUB_ENV"',
    'command echo "$M=1" | tee -a "$GITHUB_ENV"',
    'echo a; time echo "$M=1" | tee -a "$GITHUB_ENV"',
    'echo a; { echo "$M=1"; } | tee -a "$GITHUB_OUTPUT"',
    'echo a; { printf "%s=1\\n" "$M"; } | tee -a "$GITHUB_ENV"',
    'echo a; { /bin/echo "$M=1"; } | cat',
])
def test_issue_513_every_print_of_a_line_piped_into_tee_keeps_the_line_start_rule(tmp_path, line):
    # tee prints the entry to the log as well; which print feeds the pipe
    # isn't told apart, so every print of the line is read from its start.
    # Into an env file the entry begins with the value as well (#515).
    expected = [guard.LEADING, *([guard.ENV_LEADING] if "GITHUB_" in line else [])]
    assert check(tmp_path, f'{HELPER}\nM=$(shown "$VALUE")\n{line}') == expected


@pytest.mark.parametrize("line", [
    'echo a; { echo "x=$M"; } | tee -a "$GITHUB_ENV"',
    'command echo "x=$M" | tee -a "$GITHUB_ENV"',
    'echo a; if true; then echo "x=$M"; fi | tee -a "$GITHUB_ENV"',
])
def test_issue_513_every_print_of_a_teed_line_with_a_literal_first_is_clean(tmp_path, line):
    assert check(tmp_path, f'{HELPER}\nM=$(shown "$VALUE")\n{line}') == []


# --- review round 5: prefixed prints and the background `&` (#513) ----------

PREFIXED_PRINTS = [
    "time echo", "/bin/echo", "command echo", "builtin echo", "env echo", "env X=1 echo", "sudo echo",
    "sudo -u root echo", "nohup echo", "exec echo", "\\echo", '"echo"', "'echo'", "e\\cho", "! echo", "eval echo",
    "xargs echo", "nice -n 5 echo", "timeout 5 echo", "/usr/bin/printf '%s\\n'", 'builtin printf "%s\\n"',
    "command printf 'x %s\\n'", "cat <<<",
]


@pytest.mark.parametrize("sink", ["", " >&2"])
@pytest.mark.parametrize("value", ['"$VALUE"', '"x $VALUE"'])
@pytest.mark.parametrize("before", ["", "echo a & ", 'echo "x $(shown "$VALUE")" & ', "echo a; "])
@pytest.mark.parametrize("command", PREFIXED_PRINTS)
def test_issue_513_a_prefixed_pathed_or_quoted_print_is_read_as_a_log_print(tmp_path, command, before, value, sink):
    # A print after a prefix, by its path or with its word quoted runs all
    # the same, also after a background `&` (#513 review round 5).
    assert "VALUE" in check(tmp_path, f"{HELPER}\n{before}{command} {value}{sink}")


# `eval echo` is not: eval runs a masked `;echo ::error::x` as code (#515).
@pytest.mark.parametrize("before", ["", "echo a & "])
@pytest.mark.parametrize("command", [c for c in PREFIXED_PRINTS
                                     if "'%s" not in c and '"%s' not in c and c != "eval echo"])
def test_issue_513_a_prefixed_print_of_a_masked_value_is_clean(tmp_path, command, before):
    value = '"x $(shown "$VALUE")"'
    assert check(tmp_path, f"{HELPER}\n{before}{command} {value}") == []


@pytest.mark.parametrize("command", ["time echo", "/bin/echo", '"echo"', "\\echo", "cat <<<"])
def test_issue_513_a_prefixed_print_that_begins_with_a_masked_value_leads(tmp_path, command):
    assert check(tmp_path, f'{HELPER}\n{command} "$(shown "$VALUE")"') == [guard.LEADING]


def test_issue_513_a_prefixed_print_into_a_file_stays_unread(tmp_path):
    assert check(tmp_path, f'{HELPER}\necho a & time echo "$VALUE" > out.txt') == []


@pytest.mark.parametrize("line", [
    'true & echo "x $VALUE" >& "$GITHUB_STEP_SUMMARY"',
    'true & echo "x $VALUE" &> "$GITHUB_STEP_SUMMARY"',
    'true & printf "%s" "$VALUE" >& "$GITHUB_STEP_SUMMARY"',
    'true & echo "$VALUE" >& "$GITHUB_STEP_SUMMARY"',
    'true & echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"',
    ': & echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"',
    'cd d & echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"',
    'true & { echo "x $VALUE"; } >> "$GITHUB_STEP_SUMMARY"',
    'true & echo "x $VALUE" >> $GITHUB_STEP_SUMMARY',
])
def test_issue_513_a_summary_write_after_a_background_command_is_read(tmp_path, line):
    assert "VALUE" in check(tmp_path, line)


@pytest.mark.parametrize("line", [
    'true & echo "x $(md_code "$VALUE")" >> "$GITHUB_STEP_SUMMARY"',
    'true && echo "x $(md_code "$VALUE")" >& "$GITHUB_STEP_SUMMARY"',
    'echo "x $(md_code "$VALUE")" >> "$GITHUB_STEP_SUMMARY" 2>&1',
])
def test_issue_513_a_summary_write_after_a_background_command_encoded_is_clean(tmp_path, line):
    assert check(tmp_path, "\n".join(guard.SHELL_MD) + "\n" + line) == []


@pytest.mark.parametrize("sink", [
    '| tee -a "$GITHUB_ENV"', '| cat >> "$GITHUB_ENV"', '| tee -a "$GITHUB_OUTPUT" >/dev/null',
])
@pytest.mark.parametrize("command", ['"echo"', "'echo'", "\\echo", "e\\cho", '"printf" "%s=1\\n"'])
def test_issue_513_a_quoted_print_word_piped_into_tee_keeps_the_line_start_rule(tmp_path, command, sink):
    value = '"$M"' if "printf" in command else '"$M=1"'
    expected = [guard.LEADING, *([guard.ENV_LEADING] if "GITHUB_" in sink else [])]
    assert check(tmp_path, f'{HELPER}\nM=$(shown "$VALUE")\n{command} {value} {sink}') == expected


def test_issue_513_an_echo_argument_word_is_read_as_a_print(tmp_path):
    # Refused although harmless: any `echo` word counts from there.
    assert check(tmp_path, 'grep -c echo "$VALUE"') == ["VALUE", guard.LEADING]


# A line that writes an env file and the step summary is read by the summary
# rule too, statement by statement, not only by the env-file rules (#513
# review round 6): `$(shown ...)` is no Markdown encoding.
MASKED = '"x $(shown "$VALUE")"'
ON_ENV_FILE_LINES = [
    f'echo {MASKED} {SUMMARY}; echo a >> "$GITHUB_OUTPUT"',
    f'echo {MASKED} >& "$GITHUB_STEP_SUMMARY"; echo a >> "$GITHUB_OUTPUT"',
    f'echo {MASKED} &> "$GITHUB_STEP_SUMMARY"; echo a >> "$GITHUB_OUTPUT"',
    f'echo a >> "$GITHUB_ENV" && echo {MASKED} | tee -a "$GITHUB_STEP_SUMMARY"',
    f'for i in 1; do echo {MASKED} 2>> "$GITHUB_OUTPUT"; done {SUMMARY}',
    f'{{ echo {MASKED}; echo a >> "$GITHUB_ENV"; }} {SUMMARY}',
    f'{{\n  echo {MASKED}; echo a >> "$GITHUB_ENV"\n}} {SUMMARY}',
    f'{{\n  echo {MASKED}\n}} {SUMMARY} 2>> "$GITHUB_OUTPUT"',
]


@pytest.mark.parametrize("line", ON_ENV_FILE_LINES + [f"echo {MASKED} {SUMMARY}"])
def test_issue_513_a_masked_value_on_a_summary_and_env_file_line_is_refused(tmp_path, line):
    assert "VALUE" in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("line", [line for line in ON_ENV_FILE_LINES if "| tee" not in line])
def test_issue_513_a_masked_then_encoded_value_on_a_summary_and_env_file_line_is_clean(tmp_path, line):
    run = f'{HELPER}\n{MD}\nM=$(shown "$VALUE")\n' + line.replace(MASKED, '"x $(md_code "$M")"')
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("line", [
    f'echo "v=$(shown "$VALUE")" >> "$GITHUB_OUTPUT"; echo fixed {SUMMARY}',
    f'echo "v=$(shown "$VALUE")" >> "$GITHUB_ENV" & echo fixed >& "$GITHUB_STEP_SUMMARY"',
    f'{{ echo fixed; echo "v=$(shown "$VALUE")" >> "$GITHUB_ENV"; }} {SUMMARY}',
])
def test_issue_513_a_masked_env_file_statement_beside_a_literal_summary_write_is_clean(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == []


@pytest.mark.parametrize("line", [
    f'echo "v=$VALUE" >> "$GITHUB_OUTPUT"; echo fixed {SUMMARY}',
    f'echo "x $(md_code "$VALUE")" {SUMMARY}; echo "v=$VALUE" >> "$GITHUB_ENV"',
])
def test_issue_513_the_env_file_reading_of_a_summary_line_holds(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{MD}\n{line}") == ["VALUE"]


def test_issue_513_a_stderr_append_inside_a_summary_loop_leaves_stdout_there(tmp_path):
    # `2>> f` sends only stderr into f: the echo still prints to the summary.
    assert check(tmp_path, f'for i in 1; do echo "x $VALUE" 2>> f; done {SUMMARY}') == ["VALUE"]


@pytest.mark.parametrize("opener, other", [
    (f'cat <<EOF {SUMMARY} 2>> "$GITHUB_OUTPUT"', []),
    # Since #515 the other statement's redirect is refused as well.
    (f'cat <<EOF >> "$GITHUB_OUTPUT"; echo fixed {SUMMARY}', [guard.HEREDOC_OPENER_NAME]),
])
def test_issue_513_a_heredoc_whose_opener_writes_an_env_file_and_the_summary_is_a_summary_heredoc(tmp_path, opener,
                                                                                                    other):
    # Refused although harmless: the opener reads as a command other than a
    # bare `cat`, and every heredoc line as a summary line.
    found = check(tmp_path, f"{HELPER}\n{opener}\nx $(shown \"$VALUE\")\nEOF")
    assert sorted(found) == sorted([guard.OUTPUT_NAME, "VALUE", *other])


def test_issue_513_a_python_heredoc_whose_opener_writes_an_env_file_and_the_summary_is_read_for_it(tmp_path):
    run = (f"python3 - <<'PY' {SUMMARY} 2>> \"$GITHUB_OUTPUT\"\nimport os\n{PY_HELPER}"
           "v = os.environ['VALUE']\nprint(f\"x {shown(v)}\")\nPY")
    assert check(tmp_path, run) == ["shown"]


@pytest.mark.parametrize("line", ["v=$VALUE", "x ${VALUE}", "do x=$VALUE", "then $VALUE }"])
def test_issue_513_a_summary_heredoc_line_shaped_like_a_statement_is_printed_text(tmp_path, line):
    assert check(tmp_path, f"cat <<EOF {SUMMARY}\n{line}\nEOF") == ["VALUE"]


def test_issue_513_an_encoded_value_on_a_summary_and_env_file_line_is_refused_by_the_env_file_rule(tmp_path):
    # Refused although harmless: md_code is no mask for the env-file rule.
    assert check(tmp_path, f'{MD}\necho "x $(md_code "$VALUE")" {SUMMARY}; echo a >> "$GITHUB_OUTPUT"') == ["VALUE"]


@pytest.mark.parametrize("line", [
    f'{{ echo "x $VALUE" >&2; }} >& "$GITHUB_STEP_SUMMARY"',
    f'{{ echo "x $VALUE" > /dev/stderr; }} &> "$GITHUB_STEP_SUMMARY"',
    f'{{ echo "x $VALUE" >&2; }} {SUMMARY}',
    f'{{ echo "x $VALUE" >&1; }} {SUMMARY}',
    f'{{ echo "x $VALUE" > "/dev/stdout"; }} {SUMMARY}',
])
def test_issue_513_a_print_to_a_standard_stream_inside_a_summary_group_is_a_summary_print(tmp_path, line):
    # Under `>&`/`&>` stderr goes to the summary too; `>&1` and /dev/stdout
    # are the group's stdout. Under `>>` stderr is the log, read here too.
    assert "VALUE" in check(tmp_path, line)


def test_issue_513_a_masked_print_to_stderr_inside_a_summary_group_is_refused(tmp_path):
    # Refused although harmless: stderr is the log there, where the mask suffices.
    assert check(tmp_path, f'{HELPER}\n{{ echo "x $(shown "$VALUE")" >&2; }} {SUMMARY}') == ["VALUE"]


def test_issue_513_a_print_into_a_file_inside_a_summary_group_stays_unread(tmp_path):
    assert check(tmp_path, f'{{ echo "x $VALUE" > f; }} {SUMMARY}') == []


# --- #515: another descriptor's `2>>` and a grouped print to stderr ---------

# `2>> f` sends only stderr into f; the second `>` is no stdout redirect.
STDERR_ONLY = ["2>> err.log", "2>>err.log", "2> err.log", "12>> f", ">&2 2>> err.log", "1>&2 2>> err.log"]


@pytest.mark.parametrize("redirect", STDERR_ONLY)
@pytest.mark.parametrize("statement", [
    'echo "x $VALUE"', "printf 'x %s\\n' \"$VALUE\"", 'cat <<< "x $VALUE"', 'command echo "x $VALUE"',
])
def test_issue_515_a_print_whose_stderr_alone_is_redirected_prints_to_the_log(tmp_path, redirect, statement):
    assert check(tmp_path, f"{HELPER}\n{statement} {redirect}") == ["VALUE"]


@pytest.mark.parametrize("redirect", STDERR_ONLY)
def test_issue_515_a_masked_print_whose_stderr_alone_is_redirected_is_clean(tmp_path, redirect):
    assert check(tmp_path, f'{HELPER}\necho "x $(shown "$VALUE")" {redirect}') == []


@pytest.mark.parametrize("redirect", ["2>> err.log", ">&2 2>> err.log", "12>> f"])
def test_issue_515_a_python_heredoc_whose_stderr_alone_is_redirected_prints_to_the_log(tmp_path, redirect):
    run = f"python3 - <<'PY' {redirect}\nimport os\nprint('::error::' + os.environ['VALUE'])\nPY"
    assert check(tmp_path, run) == ["'::error::' + os.environ['VALUE']"]


def test_issue_515_a_shell_heredoc_whose_stderr_alone_is_redirected_prints_to_the_log(tmp_path):
    assert check(tmp_path, "cat <<EOF 2>> err.log\nx $VALUE\nEOF") == ["VALUE"]


@pytest.mark.parametrize("redirect", ["> f", ">> f", "1>> f", "01>> f", "&>> f", ">| f", "2>> e > f",
                                      ">&2 > f", "2>&1 > f", "> f 2>&1"])
def test_issue_515_a_print_whose_stdout_goes_to_a_file_stays_unread(tmp_path, redirect):
    assert check(tmp_path, f'echo "x $VALUE" {redirect}') == []


@pytest.mark.parametrize("redirect", ["> f >&2", ">> f 1>&2", "> f >&3", '> f >&"$fd"'])
def test_issue_515_a_duplication_of_stdout_after_its_file_redirect_prints_to_the_log(tmp_path, redirect):
    # The last stdout redirect wins: stdout ends on stderr (or an unknown descriptor).
    assert check(tmp_path, f'fd=2\necho "x $VALUE" {redirect}') == ["VALUE"]


@pytest.mark.parametrize("run", [
    '{ echo "x $VALUE" >&2; } > f.txt',
    '( echo "x $VALUE" >&2 ) > f.txt',
    '{ echo "x $VALUE" > /dev/stderr; } > f.txt',
    '{ echo "x $VALUE" 1>&2; } >> f.txt',
    '{ echo "x $VALUE" >&02; } > f.txt',
    '{ echo "x $VALUE" >/dev/fd/2; } > f.txt',
    '{ echo "x $VALUE" >/proc/self/fd/2; } > f.txt',
    '{ echo "x $VALUE" > f >&2; } > g',
    '{ { echo "x $VALUE" >&2; } > f; } > g',
    'for i in 1; do echo "x $VALUE" >&2; done > f.txt',
    'if true; then echo "x $VALUE" >&2; fi > f.txt',
    '{ printf \'x %s\\n\' "$VALUE" >&2; } > f.txt',
    '{ cat <<< "x $VALUE" >&2; } > f.txt',
    '{ echo "x $VALUE"; } 2>> f.txt',
    '( echo "x $VALUE" ) 2>> f.txt',
    '{\n  echo "x $VALUE"\n} 2>> f.txt',
    '{\n  echo "x $VALUE" 1>&2\n} > f.txt',
    '{\n  echo "x $VALUE" > /dev/fd/2\n} > f.txt',
])
def test_issue_515_a_grouped_print_to_stderr_under_a_file_redirect_is_a_log_print(tmp_path, run):
    assert check(tmp_path, f"{HELPER}\n{run}") == ["VALUE"]


@pytest.mark.parametrize("run", [
    '{ echo "x $(shown "$VALUE")" >&2; } > f.txt',
    '( echo "x $(shown "$VALUE")" > /dev/stderr ) > f.txt',
    '{ echo "x $VALUE"; } > f.txt',
    '( echo "x $VALUE" ) >> f.txt',
    '{ echo "x $VALUE" >&2 > f; } > g',
    '{ echo "x $VALUE" 2>> e; } > f.txt',
])
def test_issue_515_a_grouped_print_into_the_file_or_masked_is_clean(tmp_path, run):
    assert check(tmp_path, f"{HELPER}\n{run}") == []


@pytest.mark.parametrize("run", [
    '{ echo "x $VALUE" >&2; } 2>> f.txt',
    '{ echo "x $VALUE" >&2; } > f.txt 2>&1',
    '{ echo "x $VALUE" > /dev/stdout; } > f.txt',
    'echo "x $VALUE" 1> f',
    'echo "x $VALUE" &> f',
])
def test_issue_515_a_print_the_redirect_reading_puts_on_the_log_is_refused_although_harmless(tmp_path, run):
    # The group's redirect (or bash's reading of `1>`/`&>`) takes the print
    # off the log after all; the guard reads it as a log print.
    assert check(tmp_path, f"{HELPER}\n{run}") == ["VALUE"]


# --- #515: quotes on a line of an unquoted shell heredoc are literal --------

# bash expands `$x` on such a line even between single quotes.
EXPANDED_IN_QUOTES = [
    "x '$VALUE'", "k='$VALUE'", "x '${VALUE}'", "x '${VALUE:-a}'", "::error::'$VALUE'",
    "x '$(echo \"$VALUE\")'", "x '`echo \"$VALUE\"`'", "x \"'$VALUE'\"", "x \\'$VALUE\\'", "x '\\\\$VALUE'",
]
UNQUOTED_OPENERS = [("<<EOF", "EOF", ""), ("<<-EOF", "\tEOF", "\t"), ("<< EOF", "EOF", "")]
QUOTED_OPENERS = [("<<'EOF'", "EOF", ""), ('<<"EOF"', "EOF", ""), ("<<\\EOF", "EOF", ""), ("<<-'EOF'", "\tEOF", "\t")]
# Quoted in part: bash ends the heredoc on the whole word, quotes removed.
PARTLY_QUOTED_OPENERS = [('<<"E"OF', "EOF", ""), ("<<'E'\"O\"F", "EOF", ""), ('<<E"OF"', "EOF", ""),
                         ("<<E\\OF", "EOF", ""), ("<<-E'OF'", "\tEOF", "\t"), ('<<"EOF"x', "EOFx", "")]


@pytest.mark.parametrize("opener", UNQUOTED_OPENERS)
@pytest.mark.parametrize("target", ["", '>> "$GITHUB_OUTPUT"', '>> "$GITHUB_ENV"', '| tee -a "$GITHUB_OUTPUT"',
                                    "| cat", ">&2", "2>> err.log"])
@pytest.mark.parametrize("line", EXPANDED_IN_QUOTES)
def test_issue_515_single_quotes_on_an_unquoted_heredoc_line_expand(tmp_path, opener, target, line):
    op, close, indent = opener
    assert check(tmp_path, f"{HELPER}\ncat {op} {target}\n{indent}{line}\n{close}") == ["VALUE"]


@pytest.mark.parametrize("line", EXPANDED_IN_QUOTES)
def test_issue_515_single_quotes_on_an_unquoted_summary_heredoc_line_expand(tmp_path, line):
    run = f'{MD}\ncat >> "$GITHUB_STEP_SUMMARY" <<EOF\n{line}\nEOF'
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("opener", QUOTED_OPENERS)
@pytest.mark.parametrize("target", ["", '>> "$GITHUB_OUTPUT"', '>> "$GITHUB_STEP_SUMMARY"', "| cat"])
@pytest.mark.parametrize("line", EXPANDED_IN_QUOTES + ["x $VALUE"])
def test_issue_515_a_quoted_heredoc_line_expands_nothing(tmp_path, opener, target, line):
    op, close, indent = opener
    assert check(tmp_path, f"cat {op} {target}\n{indent}{line}\n{close}") == []


@pytest.mark.parametrize("target", ["", '>> "$GITHUB_OUTPUT"', '| tee -a "$GITHUB_ENV"', ">&2"])
@pytest.mark.parametrize("line", [
    "x '$(shown \"$VALUE\")'", "k='$(shown \"$VALUE\")'", "x '\\$VALUE'", "x '${#VALUE}'",
    "x '$(echo \"$(shown \"$VALUE\")\")'", "x 'plain text'",
])
def test_issue_515_a_masked_or_escaped_value_in_quotes_on_a_heredoc_line_is_clean(tmp_path, target, line):
    assert check(tmp_path, f"{HELPER}\ncat <<EOF {target}\n{line}\nEOF") == []


@pytest.mark.parametrize("line", [
    "echo 'x $VALUE'", "echo 'k=$VALUE' >> \"$GITHUB_OUTPUT\"", "echo 'x $VALUE' >> \"$GITHUB_STEP_SUMMARY\"",
])
def test_issue_515_a_plain_shell_line_keeps_single_quotes_literal(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == []


def test_issue_515_quotes_in_a_substitution_on_a_heredoc_line_are_refused_although_harmless(tmp_path):
    # bash reads `$(...)` as shell text, where '$VALUE' stays literal; the
    # guard reads every `$` on the line as expanded.
    assert check(tmp_path, "cat <<EOF\nx $(printf '%s' '$VALUE')\nEOF") == ["VALUE"]


@pytest.mark.parametrize("redirect", ['a2>> f', '"x"2>> f', "a2> f"])
def test_issue_515_a_word_ending_in_a_digit_before_a_redirect_is_refused_although_harmless(tmp_path, redirect):
    # bash takes only a word of digits as a descriptor: stdout goes to f.
    assert check(tmp_path, f'echo "x $VALUE" {redirect}') == ["VALUE"]


@pytest.mark.parametrize("opener", PARTLY_QUOTED_OPENERS)
@pytest.mark.parametrize("command", ["cat", "cat >> \"$GITHUB_OUTPUT\"", "cat >> \"$GITHUB_STEP_SUMMARY\"",
                                     "cat > f", "python3 -", "node -", "grep -q x"])
def test_issue_515_a_heredoc_delimiter_quoted_in_part_is_refused(tmp_path, opener, command):
    # bash ends `<<"E"OF` on `EOF`; read as `E`, the heredoc would swallow the
    # lines after it -- here a raw print to the log.
    op, close, indent = opener
    run = f"{command} {op}\n{indent}k\n{close}\necho \"x $VALUE\""
    assert guard.PARTLY_QUOTED_NAME in check(tmp_path, run)


@pytest.mark.parametrize("opener", ["<<EOF", "<<-EOF", "<< EOF", "<<'EOF'", '<<"EOF"', "<<\\EOF", "<<E_1.x-y",
                                    "<<EOF;", "<<EOF)", "<<<\"x\"", "$(( 1<<2 ))", "$(( a<<b ))"])
def test_issue_515_a_whole_heredoc_delimiter_is_not_quoted_in_part(opener):
    assert not guard.partly_quoted_delimiter(f"cat {opener} > f")


def test_issue_515_a_partly_quoted_delimiter_in_a_comment_or_quoted_heredoc_body_is_not_refused(tmp_path):
    assert check(tmp_path, '# cat <<"E"OF\ncat <<\'X\'\ncat <<"E"OF\nX') == []


# --- #515: pipeline tails, backticks and process substitutions -------------


@pytest.mark.parametrize("line", [
    'echo `true | tee f` "x $VALUE"',
    'echo `true; true > f` "x $VALUE"',
    'echo "x $VALUE" `true > f`',
    'echo x | sed "s/x/$VALUE/"',
    'echo x |& sed "s/x/$VALUE/"',
    'echo x | sed p | awk "{print \\"$VALUE\\"}"',
    'echo x | sed "s/x/$VALUE/" >&2',
    'echo "x $VALUE" | sed p',
    'true | echo "##[warning]$VALUE"',
    'true > /dev/null | echo "x $VALUE"',
    'cat <(echo "x $VALUE")',
    'cat - <(printf "x %s" "$VALUE") <<< a',
    'cat <(true; echo "x $VALUE") | sed p',
    'true > >(echo "x $VALUE")',
    'tee f >(echo "x $VALUE") > /dev/null',
    '{ cat <(echo "x $VALUE"); }',
])
def test_issue_515_a_print_through_a_pipeline_tail_backtick_or_process_substitution_is_read(tmp_path, line):
    assert "VALUE" in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("line", [
    'echo x `true | tee f` "x $(shown "$VALUE")"',
    'echo x | sed "s/x/$(shown "$VALUE")/"',
    'true | echo "x $(shown "$VALUE")"',
    'cat <(echo "x $(shown "$VALUE")")',
    'echo "x $VALUE" | sed p > f',
    'echo "x $VALUE" | jq -R . >> out.json',
    'cat <(echo "x $VALUE") > f',
    '{ cat <(echo "x $VALUE"); } > f',
    'mapfile -t a < <(printf "x %s\\n" "$VALUE")',
    'while read -r l; do :; done < <(echo "x $VALUE")',
    'x=`echo "x $VALUE" | sed p`',
    'x=$(cat <(echo "x $VALUE"))',
    'echo "x `echo a | tee f`"',
])
def test_issue_515_a_masked_captured_or_redirected_pipeline_is_clean(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == []


@pytest.mark.parametrize("line", ['echo "x $VALUE" | grep -q x', 'echo "x $VALUE" | wc -l'])
def test_issue_515_a_print_into_a_command_that_prints_nothing_of_it_is_refused_although_harmless(tmp_path, line):
    # What the last command of a pipeline writes reaches the log; what it
    # does with the print's text isn't read.
    assert check(tmp_path, f"{HELPER}\n{line}") == ["VALUE"]


def test_issue_515_a_leading_value_inside_a_process_substitution_is_refused(tmp_path):
    assert check(tmp_path, f'{HELPER}\ncat <(echo "$(shown "$VALUE")")') == [guard.LEADING]


@pytest.mark.parametrize("closer", ['>> "$GITHUB_STEP_SUMMARY"', '| tee -a "$GITHUB_STEP_SUMMARY"'])
@pytest.mark.parametrize("statement", [
    'true > /dev/null | echo "x $VALUE"',
    'true > f |& echo "x $VALUE"',
    'echo a 2> f | echo "x $VALUE"',
])
def test_issue_515_a_summary_group_reads_a_pipeline_by_its_last_command(tmp_path, closer, statement):
    # A redirect earlier in the pipeline doesn't take its output off the
    # summary (after `|&` the print reads as a command: `<command output>`).
    found = check(tmp_path, f"{MD}\n{{ {statement}; }} {closer}")
    assert "VALUE" in found or guard.OUTPUT_NAME in found


def test_issue_515_a_summary_group_pipeline_into_a_file_is_not_read(tmp_path):
    assert check(tmp_path, f'{MD}\n{{ echo "x $VALUE" | sed p > f; }} >> "$GITHUB_STEP_SUMMARY"') == []


@pytest.mark.parametrize("text, spans", [
    ('cat <(echo "$V")', [("<", 6, 15)]),
    ('x "<(" <(a) $(b <(c)) >(d)', [("<", 9, 10), (">", 24, 25)]),
    ("echo '<(a)' `b <(c)` \"$(<(d))\"", []),
    ("cat <(a (b) c", [("<", 6, 13)]),
])
def test_issue_515_process_substitutions_are_found_at_the_top_of_the_line(text, spans):
    assert guard.process_substitutions(text) == spans


def test_issue_515_backticks_are_blanked_like_a_command_substitution():
    assert guard.unquoted("echo `a | b` c", backticks=True) == "echo         c"
    text = "echo '`a | b`' \"`a | b`\""
    assert guard.unquoted(text, backticks=True) == "echo " + " " * (len(text) - 5)
    # The reading before #515, which `logged_prints` keeps as well.
    assert guard.unquoted("echo `a | b` c") == "echo `a | b` c"


@pytest.mark.parametrize("line", [
    'echo a `echo "x $VALUE" | tee f` > f',
    'x=`echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"`',
    'echo `echo "x $VALUE" | cat > f`',
])
def test_issue_515_a_print_inside_backticks_stays_read_as_before(tmp_path, line):
    # Read with the backtick's text as the line's own as well, failing closed.
    assert check(tmp_path, f"{HELPER}\n{line}") != []


# --- #515: a heredoc opener line read by another statement's redirect ------


@pytest.mark.parametrize("run", [
    "cat <<'A' > /dev/null; cat <<EOF\nn\nA\nx $VALUE\nEOF",
    "cat <<EOF; true > /dev/null\nx $VALUE\nEOF",
    "cat <<EOF; cat <<'A' > /dev/null\nx $VALUE\nEOF\nn\nA",
    "cat <<A <<B\nn\nA\nx $VALUE\nB",
    "echo a > f; cat <<EOF\nx $VALUE\nEOF",
    "( true ) > f; cat <<EOF\nx $VALUE\nEOF",
    "cat <<EOF; { true; } > f\nx $VALUE\nEOF",
    "cat <<EOF & true > f\nx $VALUE\nEOF",
    "cat <<EOF >&2 | true\nx $VALUE\nEOF",
    "{ cat <<EOF >&2; } > f\nx $VALUE\nEOF",
    "( cat <<EOF >&2 ) > f\nx $VALUE\nEOF",
    "if true; then cat <<EOF >&2; fi > f\nx $VALUE\nEOF",
    "true > f && python3 - <<'PY'\nimport os\nprint('::error::' + os.environ['VALUE'])\nPY",
])
def test_issue_515_a_heredoc_opener_read_by_another_statement_is_refused(tmp_path, run):
    assert guard.HEREDOC_OPENER_NAME in check(tmp_path, f"{HELPER}\n{run}")


@pytest.mark.parametrize("opener", [
    "cat <<EOF", "cat <<EOF > f; echo x", "{ cat <<EOF; } > f", "( cat <<EOF ) > f",
    "if true; then cat <<EOF; fi > f", "cat <<EOF | tee f", "x=$(cat <<EOF", "cat <<EOF;", "a | cat <<EOF > f",
    "cat <<EOF 2>&1 | sed p", "cat <<< x; cat <<EOF", 'cat <<EOF >> "$GITHUB_OUTPUT" && echo done', "true & cat <<EOF",
    "python3 - <<'PY' > out.json || exit 1", "# cat <<A; cat <<B",
])
def test_issue_515_a_heredoc_opener_read_by_its_own_statement_is_not_refused(opener):
    assert not guard.ambiguous_heredoc_opener(opener)


def test_issue_515_a_heredoc_opener_refusal_names_the_line(tmp_path):
    root = tmp_path / "repo"
    write(root, ".github/workflows/reusable-x.yaml", workflow(f"{HELPER}\ncat <<EOF; true > /dev/null\nx\nEOF"))
    findings, _ = guard.audit(root)
    assert [(f["line"], guard.HEREDOC_OPENER_NAME in f["message"]) for f in findings] == [(13, True)]


@pytest.mark.parametrize("closer, found", [
    ("} | sed p", ["VALUE"]), ("} |& sed p", ["VALUE"]), ("} | sed p > f", []), ("} | grep -q x > /dev/null", []),
])
def test_issue_515_a_group_piped_into_a_command_that_prints_is_read_as_the_log(tmp_path, closer, found):
    assert check(tmp_path, f'{HELPER}\n{{\necho "x $VALUE"\n{closer}') == found


@pytest.mark.parametrize("line", [
    'mapfile -t a < <(echo "x $VALUE" >&2)', 'cat <(echo "x $VALUE" >&2) > f', 'diff <(echo "x $VALUE" > /dev/stderr) f',
])
def test_issue_515_a_stderr_print_in_any_process_substitution_is_a_log_print(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == ["VALUE"]


@pytest.mark.parametrize("pipe, found", [
    ("| sed p", ["VALUE"]), ("|& sed p", ["VALUE"]), ("| sed p >&2", ["VALUE"]), ("| sed p > f", []),
    ("| grep -q x > /dev/null", []),
])
def test_issue_515_a_shell_heredoc_piped_into_a_command_that_prints_is_read_as_the_log(tmp_path, pipe, found):
    assert check(tmp_path, f"cat <<EOF {pipe}\nx $VALUE\nEOF") == found


@pytest.mark.parametrize("line, found", [
    ('echo "x $VALUE" > f | true', []),
    ('echo "x $VALUE" > f | sed p', []),
    ('true | echo "x $VALUE" > f | sed p', []),
    ('echo "x $VALUE" > f | cat', ["VALUE"]),
    ('echo "x $VALUE" >&2 | sed p', ["VALUE"]),
    ('echo "x $VALUE" 2> f | sed p', ["VALUE"]),
])
def test_issue_515_a_print_into_a_file_before_the_pipe_does_not_feed_the_tail(tmp_path, line, found):
    # bash sends the print into f, the pipe gets nothing; a print into `cat`
    # stays read as the log, as before.
    assert check(tmp_path, f"{HELPER}\n{line}") == found


@pytest.mark.parametrize("opener, found", [
    ("cat <<EOF | sed p; true > /dev/null", ["VALUE"]),
    ('cat <<EOF | sed p && echo x > f', ["VALUE"]),
    ("true | grep -q x <<EOF", []),
    ("grep x <<EOF | sed p > f; true", []),
])
def test_issue_515_a_heredoc_pipe_is_read_on_its_own_pipeline(tmp_path, opener, found):
    assert check(tmp_path, f"{opener}\nx $VALUE\nEOF") == found


def test_issue_515_a_line_of_an_env_file_group_without_an_old_print_counts_whole(tmp_path):
    # The reading before #515 found no print on the line and charged it
    # whole; a print the pipeline-tail rule finds doesn't narrow that.
    run = f'{HELPER}\n{{\necho "$VALUE" > f | echo x\n}} | tee -a "$GITHUB_OUTPUT"'
    # Every print of a line in an env-file group is read by the env-file
    # line-start rule, the one into f too (#515, refused although harmless).
    assert check(tmp_path, run) == ["VALUE", guard.ENV_LEADING]


# --- #515: a value that starts an env-file line or a printf format ---------

WHOLE_MASKED = '"$(shown "$VALUE")"'
ENV_FILES = ['"$GITHUB_ENV"', '"$GITHUB_OUTPUT"', '"$GITHUB_STATE"', '"${GITHUB_PATH}"']


@pytest.mark.parametrize("target", ENV_FILES)
@pytest.mark.parametrize("write_", [
    'echo {m} >> {t}',
    'echo -n {m} >> {t}',
    'echo "" {m} >> {t}',
    'echo >> {t} {m}',
    'printf "%s\\n" {m} >> {t}',
    "printf -- '%s\\n' {m} >> {t}",
    "printf %s {m} >> {t}",
    "printf 'k=v\\n%s\\n' {m} >> {t}",
    "printf '%s=%s\\n' {m} x >> {t}",
    'echo {m} | tee -a {t} > /dev/null',
    'echo {m} | dd of={t}',
    'cat <<< {m} >> {t}',
    '{{ echo a=1; echo {m}; }} >> {t}',
    '{{\necho {m}\n}} >> {t}',
    'for i in 1; do echo {m}; done >> {t}',
    '( echo {m} ) >> {t}',
    'echo "$(shown "$VALUE")=1" >> {t}',
])
def test_issue_515_a_masked_value_that_starts_an_env_file_line_is_refused(tmp_path, write_, target):
    # The value names the entry or the path, masked or not.
    assert guard.ENV_LEADING in check(tmp_path, f"{HELPER}\n{write_.format(m=WHOLE_MASKED, t=target)}")


@pytest.mark.parametrize("target", ENV_FILES)
@pytest.mark.parametrize("write_", [
    'echo "k=$(shown "$VALUE")" >> {t}',
    "printf 'k=%s\\n' {m} >> {t}",
    "printf '%s=%s\\n' k {m} >> {t}",
    'echo k {m} >> {t}',
    '{{ echo a=1; echo "k=$(shown "$VALUE")"; }} >> {t}',
    'echo "k=$(shown "$VALUE")" | tee -a {t} > /dev/null',
    'cat <<< "k=$(shown "$VALUE")" >> {t}',
])
def test_issue_515_a_masked_value_after_a_literal_name_is_clean(tmp_path, write_, target):
    assert check(tmp_path, f"{HELPER}\n{write_.format(m=WHOLE_MASKED, t=target)}") == []


def test_issue_515_a_raw_value_that_starts_a_path_line_is_refused_both_ways(tmp_path):
    line = 'printf \'%s\\n\' "$VALUE" >> "${GITHUB_PATH}"'
    assert check(tmp_path, line) == ["VALUE", guard.ENV_LEADING]


@pytest.mark.parametrize("opener", ['cat >> "$GITHUB_ENV" <<EOF', 'cat <<EOF >> "$GITHUB_OUTPUT"',
                                    'cat <<EOF | tee -a "$GITHUB_PATH"', 'cat <<-EOF >> "$GITHUB_STATE"'])
@pytest.mark.parametrize("body, found", [
    ('$(shown "$VALUE")', True),
    ('  ${VALUE}', True),
    ('`shown "$VALUE"`', True),
    ('k=v\n$(shown "$VALUE")', True),
    # The first line of a multi-line value's body: a value equal to the
    # delimiter ends it early.
    ('k<<D\n$(shown "$VALUE")\nD', True),
    ('k=$(shown "$VALUE")', False),
    ("'$(shown \"$VALUE\")'", False),
    ('\\$(shown "$VALUE")', False),
])
def test_issue_515_a_heredoc_line_into_an_env_file_that_starts_with_a_value(tmp_path, opener, body, found):
    close = "\tEOF" if "<<-" in opener else "EOF"
    lines = "\n".join(("\t" if "<<-" in opener else "") + line for line in body.split("\n"))
    result = check(tmp_path, f"{HELPER}\n{opener}\n{lines}\n{close}")
    assert (guard.ENV_LEADING in result) is found, result


def test_issue_515_a_quoted_env_file_heredoc_is_data(tmp_path):
    assert check(tmp_path, "cat >> \"$GITHUB_ENV\" <<'EOF'\n$(shown \"$VALUE\")\nEOF") == []


@pytest.mark.parametrize("opener", [' >> "$GITHUB_ENV"', ' >> "$GITHUB_PATH"', ' >> "$GITHUB_OUTPUT" 2>&1'])
@pytest.mark.parametrize("line, found", [
    ("print(shown(p))", True),
    ('print("k=1"); print(shown(p))', True),
    ('print(f"k=1\\n{shown(p)}")', True),
    ('print("k", shown(p), sep="\\n")', True),
    ('sys.stdout.write(shown(p) + "\\n")', True),
    ('print(f"k={shown(p)}")', False),
    ('print("k", shown(p))', False),
])
def test_issue_515_a_python_print_that_starts_an_env_file_line(tmp_path, opener, line, found):
    result = check(tmp_path, SHOWN_PY.format(opener, line), env=P_ENV)
    assert (guard.ENV_LEADING in result) is found, result


def test_issue_515_a_stderr_print_starts_an_env_file_line_only_where_stderr_goes_there(tmp_path):
    line = "print(shown(p), file=sys.stderr)"
    assert check(tmp_path, SHOWN_PY.format(' >> "$GITHUB_OUTPUT"', line), env=P_ENV) == [guard.LEADING]
    shutil.rmtree(tmp_path / ".github")
    # `2>&1` on the opener: read as an entry and as a log line both.
    assert check(tmp_path, SHOWN_PY.format(' >> "$GITHUB_OUTPUT" 2>&1', line), env=P_ENV) == [
        guard.LEADING, guard.ENV_LEADING]
    shutil.rmtree(tmp_path / ".github")
    # `2>>` writes only stderr there: stdout is the log.
    assert check(tmp_path, SHOWN_PY.format(' 2>> "$GITHUB_OUTPUT"', "print(shown(p))"), env=P_ENV) == [guard.LEADING]


@pytest.mark.parametrize("line, found", [
    ("console.log(shown(p));", True),
    ('process.stdout.write(shown(p) + "\\n");', True),
    ("console.log(`k=${shown(p)}`);", False),
])
def test_issue_515_a_node_print_that_starts_an_env_file_line(tmp_path, line, found):
    run = f"node <<'JS' >> \"$GITHUB_ENV\"\n{guard.JS_SHOWN}\nconst p = process.env.VALUE;\n{line}\nJS"
    result = check(tmp_path, run)
    assert (guard.ENV_LEADING in result) is found, result


def test_issue_515_an_env_file_line_start_entry_covers_its_line(tmp_path):
    run = 'dir=/opt/tool\necho "$dir" >> "$GITHUB_PATH"'
    entry = guard.Allowed(REL, guard.ENV_LEADING, reason="test")
    write(tmp_path, REL, workflow(run))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert findings == [] and stale == []
    assert [n for _, n in names(tmp_path)] == [guard.ENV_LEADING]


@pytest.mark.parametrize("line", [
    # Refused although harmless: every print of an env-file line, one into
    # another file too; a multi-line value's body line; a constant directory.
    'echo "$(shown "$VALUE")" > f; echo a=1 >> "$GITHUB_ENV"',
    '{ echo "k<<EOF"; echo "$(shown "$VALUE")"; echo EOF; } >> "$GITHUB_OUTPUT"',
    'echo "$RUNNER_TEMP" >> "$GITHUB_PATH"',
])
def test_issue_515_env_file_line_starts_refused_although_harmless(tmp_path, line):
    assert guard.ENV_LEADING in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("line", [
    # The masked value is printf's format: a leading `::` survives the mask,
    # and printf reads `\n` and `%` in it.
    'printf "$(shown "$VALUE")"',
    'printf "$(shown "$VALUE")\\n"',
    'printf -- "$(shown "$VALUE")\\n"',
    'printf "x $(shown "$VALUE")\\n"',
    'printf "$VALUE"',
    'command printf "x $(shown "$VALUE")"',
    '"printf" "x $(shown "$VALUE")"',
    'printf "x $(shown "$VALUE")\\n" >> "$GITHUB_OUTPUT"',
    'printf "k=$(shown "$VALUE")\\n" >> "$GITHUB_ENV"',
    # `%b` and `echo -e` read the masked value's own escapes.
    "printf '%b\\n' \"$(shown \"$VALUE\")\"",
    "printf 'x %b\\n' \"$(shown \"$VALUE\")\"",
    "printf 'k=%b\\n' \"$(shown \"$VALUE\")\" >> \"$GITHUB_OUTPUT\"",
    'echo -e "x $(shown "$VALUE")"',
    'echo -ne "x $(shown "$VALUE")"',
    '"echo" "-e" "x $(shown "$VALUE")"',
    'echo -e "k=$(shown "$VALUE")" >> "$GITHUB_ENV"',
])
def test_issue_515_a_value_whose_escapes_printf_reads_is_refused(tmp_path, line):
    assert guard.ESCAPE_NAME in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("line", [
    "printf 'x %s\\n' \"$(shown \"$VALUE\")\"",
    "printf 'x %q\\n' \"$(shown \"$VALUE\")\"",
    'printf "x %s\\n" "$(shown "$VALUE")"',
    'echo "x $(shown "$VALUE")"',
    'echo -E "x $(shown "$VALUE")"',
    'echo -e "x" "\\t"',
    "printf 'x %b\\n' '\\t'",
])
def test_issue_515_a_value_under_a_literal_format_is_clean(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == []


@pytest.mark.parametrize("line", [
    "printf 'x\\n%s\\n' \"$(shown \"$VALUE\")\"",
    "printf 'x\\r%s' \"$(shown \"$VALUE\")\"",
    "printf 'x\\012%s' \"$(shown \"$VALUE\")\"",
    "printf 'x\\x0a%s' \"$(shown \"$VALUE\")\"",
    "printf $'x\\n%s' \"$(shown \"$VALUE\")\"",
    "printf '\\t%s\\n' \"$(shown \"$VALUE\")\"",
    "printf %s \"$(shown \"$VALUE\")\"",
    "printf -- '%s' \"$(shown \"$VALUE\")\"",
    "printf 'x %s\\n%s\\n' a \"$(shown \"$VALUE\")\"",
    'echo -e "x\\n$(shown "$VALUE")"',
    'echo >&2 "$(shown "$VALUE")"',
    "echo $'\\n'\"$(shown \"$VALUE\")\"",
    'echo `true` "x $(shown "$VALUE")"',
])
def test_issue_515_a_value_after_a_printed_line_end_starts_a_log_line(tmp_path, line):
    assert guard.LEADING in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("line", [
    "printf 'x %s\\n' a \"$(shown \"$VALUE\")\"",
    "printf 'x\\\\n%s' \"$(shown \"$VALUE\")\"",
    "printf 'x\\c\\n%s' \"$(shown \"$VALUE\")\"",
    'echo "x\\n$(shown "$VALUE")"',
    'echo # "$(shown "$VALUE")"',
])
def test_issue_515_a_value_after_no_printed_line_end_is_clean(tmp_path, line):
    # A format reused for the next argument starts with its literal; `\\\\`
    # is a backslash and `\c` ends the output; echo without -e prints `\n`
    # as two characters; a comment prints nothing.
    assert check(tmp_path, f"{HELPER}\n{line}") == []


@pytest.mark.parametrize("line, words", [
    ('echo "a $V" b', ["a \x00", "b"]),
    ("echo 'a $V'", ["a $V"]),
    ('echo >&2 x 2>>f y', ["x", "y"]),
    ('echo a2>f', ["a2"]),
    ("echo $'a\\nb' \"c\"d", ["a\nb", "cd"]),
    ('echo "$(x "y)")" z; echo q', ["\x00", "z"]),
    ('echo `a b` c', ["\x00", "c"]),
    ('echo <(true) x | cat', ["/dev/fd/63", "x"]),
])
def test_issue_515_shell_print_words_reads_words_as_bash_passes_them(line, words):
    assert guard.shell_print_words(line, len("echo")) == words


@pytest.mark.parametrize("fmt, args, printed, escaped", [
    ("%s\\n", ["\x00"], "\x00\n", False),
    ("k=%s\\n", ["a", "b"], "k=a\nk=b\n", False),
    ("%b", ["\x00"], "\x00", True),
    ("%5d|%c", ["\x00", "xy"], "0|x", False),
    ("x\\c%s", ["\x00"], "x\x01", False),
    ("%%%s", ["a"], "%a", False),
    ("%.*s", ["3", "abc"], "abc", False),
])
def test_issue_515_printf_output_formats_its_arguments_as_printf_does(fmt, args, printed, escaped):
    assert guard._printf_output(fmt, args) == (printed, escaped)


# --- #515 P5: substitutions, numeric printf, eval, a quoted alias ------------


@pytest.mark.parametrize("line", [
    # A command substitution captures stdout only: a print in it to stderr
    # or a standard stream prints to the log.
    'x=$(echo "x $VALUE" >&2)',
    "x=$(printf 'x %s' \"$VALUE\" > /dev/stderr)",
    'x=`echo "x $VALUE" 1>&2`',
    'x="$(echo "x $VALUE" >&2)"',
    'echo "a $(echo "x $VALUE" >&2)" > f',
    'x=$(true; echo "x $VALUE" >/dev/fd/2)',
    'x=$(echo "x $VALUE" | cat >&2)',
    'x=$(echo "x $VALUE" | tee /dev/stderr)',
    'x=$(echo "x $VALUE" > >(cat >&2))',
    'x=$(y=$(echo "x $VALUE" >&2))',
    'x=$(echo "x $VALUE" >&3)',
    'x=$({ echo "x $VALUE"; } >&2)',
    '{ x=$(echo "x $VALUE" >&2); } > f',
    '{\nx=$(echo "x $VALUE" >&2)\n} > f',
    'cat <(x=$(echo "x $VALUE" >&2)) > f',
    # bash applies the command's redirect after the substitution ran.
    'x=$(echo "x $VALUE" >&2) 2> f',
    'true "$(echo "x $VALUE" >&2)" 2> /dev/null',
])
def test_issue_515_a_stderr_print_inside_a_command_substitution_is_a_log_print(tmp_path, line):
    assert "VALUE" in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("line", [
    'x=$(echo "x $VALUE")',
    'x=$(echo "x $VALUE" 2>&1)',
    'x=$(echo "x $VALUE" | tr a b)',
    'x=$(echo "x $(shown "$VALUE")" >&2)',
    'x=$(echo "x $VALUE" >&2 > f)',
    "x='$(echo \"x $VALUE\" >&2)'",
])
def test_issue_515_a_captured_or_masked_print_inside_a_command_substitution_is_clean(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{line}") == []


def test_issue_515_a_leading_value_inside_a_command_substitution_to_stderr_is_refused(tmp_path):
    assert guard.LEADING in check(tmp_path, f'{HELPER}\nx=$(echo "$(shown "$VALUE")" >&2)')


@pytest.mark.parametrize("text, spans", [
    ('x=$(a) "$(b)" `c` <(d) ">(e)"', [("$", 4, 5), ("$", 10, 11), ("`", 15, 16), ("<", 20, 21)]),
    ("'$(a)' $(b $(c))", [("$", 9, 15)]),
    ("x $(a", [("$", 4, 5)]),
    ("'$(a)'", []),
])
def test_issue_515_substitutions_are_found_outside_single_quotes(text, spans):
    assert guard.substitutions(text) == spans


def test_issue_515_substitutions_on_a_heredoc_line_ignore_its_quotes():
    assert guard.substitutions("don't $(a)", heredoc=True) == [("$", 8, 9)]
    assert guard.substitution_bodies("$(a $(b) `c`)") == ["a $(b) `c`", "b", "c"]


@pytest.mark.parametrize("line", [
    'x=$(echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY")',
    'x=$(echo "x $VALUE" | tee -a "$GITHUB_STEP_SUMMARY")',
    'x=`echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"`',
    'x="$(echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY")"',
    'cat <(echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY") > f',
    'echo a > >(tee -a "$GITHUB_STEP_SUMMARY"; echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY")',
    'x=$(y=$(echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"))',
    'x=$(echo "x $(shown "$VALUE")" >> "$GITHUB_STEP_SUMMARY")',
])
def test_issue_515_a_summary_write_inside_a_substitution_is_read(tmp_path, line):
    assert "VALUE" in check(tmp_path, f"{HELPER}\n{MD}\n{line}")


@pytest.mark.parametrize("line", [
    'x=$(echo "x $(md_code "$VALUE")" >> "$GITHUB_STEP_SUMMARY")',
    'echo "x $(md_code "$VALUE")" > >(tee -a "$GITHUB_STEP_SUMMARY")',
])
def test_issue_515_an_encoded_summary_write_inside_a_substitution_is_clean(tmp_path, line):
    assert check(tmp_path, f"{HELPER}\n{MD}\n{line}") == []


@pytest.mark.parametrize("opener", ["cat > f <<EOF", "cat <<EOF", "cat > /dev/null <<-EOF"])
@pytest.mark.parametrize("body, found", [
    ('$(echo "x $VALUE" >&2)', "VALUE"),
    ('$(echo "k=$VALUE" >> "$GITHUB_OUTPUT")', "VALUE"),
    ('$(echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY")', "VALUE"),
    ("don't $(echo \"x $VALUE\" >&2)", "VALUE"),
    ('$(echo "$(shown "$VALUE")" >> "$GITHUB_ENV")', guard.ENV_LEADING),
])
def test_issue_515_a_substitution_on_an_unquoted_shell_heredoc_line_runs(tmp_path, opener, body, found):
    # The shell runs a substitution on a line of an unquoted heredoc,
    # wherever the heredoc goes: a print to stderr, an env-file or summary
    # write in it is read (#515).
    assert found in check(tmp_path, f"{HELPER}\n{MD}\n{opener}\n{body}\nEOF")


@pytest.mark.parametrize("opener", ["cat <<EOF", 'cat >> "$GITHUB_OUTPUT" <<EOF'])
def test_issue_515_printf_escapes_in_a_substitution_on_a_heredoc_sink_line_are_refused(tmp_path, opener):
    # What printf makes of a masked `\n` is captured into the line.
    run = f'{HELPER}\n{opener}\nk=$(printf "$(shown "$VALUE")")\nEOF'
    assert guard.ESCAPE_NAME in check(tmp_path, run)


def test_issue_515_a_substitution_on_a_quoted_shell_heredoc_line_is_data(tmp_path):
    run = f"{HELPER}\ncat > f <<'EOF'\n$(echo \"x $VALUE\" >&2)\n$(printf '%d' \"$VALUE\")\nEOF"
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("line, found", [
    ('x=$(echo "$(shown "$VALUE")" >> "$GITHUB_ENV")', guard.ENV_LEADING),
    ('x=`printf \'%s\\n\' "$(shown "$VALUE")" >> "$GITHUB_OUTPUT"`', guard.ENV_LEADING),
    ('echo "x $(printf "$(shown "$VALUE")")"', guard.ESCAPE_NAME),
    ('echo "k=$(echo -e "$(shown "$VALUE")")" >> "$GITHUB_ENV"', guard.ESCAPE_NAME),
])
def test_issue_515_a_print_inside_a_substitution_is_read_by_the_line_start_and_escape_rules(tmp_path, line, found):
    assert found in check(tmp_path, f"{HELPER}\n{line}")


def test_issue_515_a_named_env_entry_inside_a_substitution_is_clean(tmp_path):
    assert check(tmp_path, f'{HELPER}\nx=$(echo "k=$(shown "$VALUE")" >> "$GITHUB_ENV")') == []


@pytest.mark.parametrize("line", [
    "printf '%d\\n' \"$VALUE\" > f",
    "printf '%d' \"$VALUE\" > /dev/null 2>&1; printf '%d' \"$VALUE\" > f",
    "printf -v out '%d' \"$VALUE\"",
    "printf -- '%x' \"$VALUE\" > f",
    "command printf '%5.2f' \"$VALUE\" > f",
    "/usr/bin/printf '%i' \"$VALUE\" > f",
    "\"printf\" '%c' \"$VALUE\" > f",
    "printf '%s %d\\n' a \"$VALUE\" > f",
    "printf '%s\\n%d\\n' a 1 b \"$VALUE\" > f",
    "printf '%*s' \"$VALUE\" x > f",
    "printf '%.*s' \"$VALUE\" x > f",
    "printf '%(%Y)T' \"$VALUE\" > f",
    "printf \"$FMT\" \"$VALUE\" > f",
    "x=$(printf '%d' \"$VALUE\")",
    "echo \"n=$(printf '%d' \"$VALUE\")\" >> \"$GITHUB_OUTPUT\"",
    "printf '%d' \"$VALUE\" >> \"$GITHUB_OUTPUT\"",
])
def test_issue_515_a_raw_value_in_a_numeric_printf_conversion_is_refused(tmp_path, line):
    # bash's printf names the word in its error on stderr -- `printf: Z` and,
    # after the value's line end, `::error::...` -- wherever its output goes.
    found = names_from(tmp_path, f"FMT='%d'\n{HELPER}\n{line}")
    assert any("numeric printf" in message for message in found)


def names_from(tmp_path, run):
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow(run))
    findings, _ = guard.audit(tmp_path, ())
    return [f["message"] for f in findings]


@pytest.mark.parametrize("line", [
    "printf '%s\\n' \"$VALUE\" > f",
    "printf '%q\\n' \"$VALUE\" > f",
    "printf '%d\\n' \"${#VALUE}\" > f",
    "printf '%d\\n' \"$(shown \"$VALUE\")\" > f",
    "printf '%s %d\\n' \"$VALUE\" 3 > f",
    "printf '%%d %s\\n' \"$VALUE\" > f",
    "printf '%d\\n' '$VALUE' > f",
    "N=5\nprintf '%d\\n' \"$N\" > f",
    "printf '%s' \"$(printf '%s' \"$VALUE\")\" > f",
])
def test_issue_515_a_numeric_printf_conversion_of_a_string_or_masked_value_is_clean(tmp_path, line):
    assert not any("numeric printf" in message for message in names_from(tmp_path, f"{HELPER}\n{line}"))


@pytest.mark.parametrize("fmt, count, positions", [
    ("%d", 1, [0]),
    ("%s %d", 3, [1]),
    ("%s %d", 4, [1, 3]),
    ("%*s", 2, [0]),
    ("%.*d", 2, [0, 1]),
    ("%%d %s", 1, []),
    ("%q %b %s", 3, []),
    ("%(%Y)T", 1, [0]),
    ("x", 2, []),
])
def test_issue_515_numeric_positions_reads_the_format_as_printf_does(fmt, count, positions):
    assert guard.numeric_positions(fmt, count) == positions


def test_issue_515_a_numeric_printf_finding_is_lifted_by_an_allowed_entry_for_the_name(tmp_path):
    run = f"{HELPER}\nprintf '%d' \"$VALUE\" > f"
    write(tmp_path, REL, workflow(run))
    findings, stale = guard.audit(tmp_path, (guard.Allowed(REL, "VALUE", reason="test"),))
    assert findings == [] and stale == []


def test_issue_515_a_numeric_printf_of_a_loop_variable_is_refused_although_harmless(tmp_path):
    run = f"{HELPER}\nfor n in 1 2; do printf '%d' \"$n\" > f; done"
    assert any("numeric printf" in message for message in names_from(tmp_path, run))


@pytest.mark.parametrize("line", [
    "eval 'echo \"x $VALUE\"'",
    'eval "echo x $VALUE"',
    'eval "$VALUE"',
    'eval "echo \\"x $(shown "$VALUE")\\""',
    'eval echo "x $(shown "$VALUE")"',
    'command eval "echo x $VALUE"',
    '"eval" "echo x $VALUE"',
    "e''val \"echo x $VALUE\"",
    '\\eval "echo x $VALUE"',
    'x=$(eval "echo x $VALUE")',
    "eval 'echo x $VALUE' > f",
    'eval "x=$VALUE"',
    'cat > f <<EOF\n$(eval "echo x $VALUE")\nEOF',
])
def test_issue_515_eval_of_a_value_is_refused(tmp_path, line):
    # eval reads its words as code again: a masked `;echo ::error::x` runs.
    assert guard.EVAL_NAME in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("line", [
    'eval "$(ssh-agent -s)"',
    "LIT=abc\neval \"echo x $LIT\"",
    'eval "echo x ${#VALUE}"',
    "echo 'eval it' \"x $(shown \"$VALUE\")\"",
    "cat > f <<'EOF'\n$(eval \"echo x $VALUE\")\nEOF",
])
def test_issue_515_eval_of_constants_only_is_not_refused(tmp_path, line):
    assert guard.EVAL_NAME not in check(tmp_path, f"{HELPER}\n{line}")


def test_issue_515_an_eval_finding_is_lifted_by_an_allowed_entry(tmp_path):
    run = f'{HELPER}\neval "echo x $VALUE"'
    write(tmp_path, REL, workflow(run))
    findings, stale = guard.audit(tmp_path, (guard.Allowed(REL, guard.EVAL_NAME, reason="test"),))
    assert findings == [] and stale == []


@pytest.mark.parametrize("line", [
    # Refused although harmless: a value anywhere on a line that runs eval,
    # masked in single quotes too; an argument word `eval`.
    "eval 'echo \"x $(shown \"$VALUE\")\"'",
    'x="$VALUE"; eval "echo x"',
    'echo eval "x $(shown "$VALUE")"',
])
def test_issue_515_eval_lines_refused_although_harmless(tmp_path, line):
    assert guard.EVAL_NAME in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("rebind", [
    "alias sh''own='printf %s'",
    "alias 'shown'='printf %s'",
    "alias \"sh\"own='printf %s'",
    "alias \\shown='printf %s'",
    "alias s'h'own='printf %s'",
    "alias sh\\own='printf %s'",
    "alias $'shown'='printf %s'",
    "alias s{h,}own='printf %s'",
    "n=shown; alias \"$n\"='printf %s'",
    "command alias sh''own='printf %s'",
    "eval \"alias sh''own='printf %s'\"",
    "unalias sh''own",
    "unset -f sh''own",
    "unset -f \"$n\"",
    "declare -f sh''own",
    "export -f \"sh\"own",
    'eval "sh""own() { printf %s \\"$1\\"; }"',
])
def test_issue_515_a_quoted_or_built_helper_name_voids_the_mask(tmp_path, rebind):
    run = f'{HELPER}\nshopt -s expand_aliases\n{rebind}\necho "x $(shown "$VALUE")"'
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("rebind", ["alias md_c''ode='printf %s'", "unset -f 'md'_pre"])
def test_issue_515_a_quoted_summary_helper_name_voids_the_encoding(tmp_path, rebind):
    run = f'{MD}\n{rebind}\necho "x $(md_code "$VALUE")" >> "$GITHUB_STEP_SUMMARY"'
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("line", [
    "alias ll='ls -l'",
    "unset x",
    "echo 'do not alias it'",
    "export FOO=\"$RUNNER_TEMP\"",
])
def test_issue_515_an_alias_or_unset_of_another_name_keeps_the_mask(tmp_path, line):
    run = f'{HELPER}\n{line}\necho "x $(shown "$VALUE")"'
    assert "VALUE" not in check(tmp_path, run)


@pytest.mark.parametrize("line", [
    # Refused although harmless: an alias or unset whose words hold an
    # expansion, a brace or a glob, whatever name it binds.
    'alias ll="ls $RUNNER_TEMP"',
    "unset 'arr[1]'",
])
def test_issue_515_an_alias_or_unset_built_at_run_time_voids_the_mask_although_harmless(tmp_path, line):
    run = f'{HELPER}\n{line}\necho "x $(shown "$VALUE")"'
    assert "VALUE" in check(tmp_path, run)


def test_issue_515_a_stderr_print_with_another_stderr_write_in_its_substitution_is_refused_although_harmless(tmp_path):
    # Every print of a substitution counts where it sends anything to stderr.
    assert "VALUE" in check(tmp_path, f'{HELPER}\nx=$(echo "x $VALUE"; echo done >&2)')


@pytest.mark.parametrize("run", [
    "cmd='echo \"x $VALUE\"'\neval \"$cmd\"",
    'n=VALUE\neval "echo x ${!n}"',
])
def test_issue_515_eval_of_a_constant_holding_a_value_or_an_indirect_one_is_refused(tmp_path, run):
    assert guard.EVAL_NAME in check(tmp_path, f"{HELPER}\n{run}")


@pytest.mark.parametrize("line", [
    'x=$(echo "x $VALUE" > /dev/stdout)',
    '{ x=$(echo "x $VALUE" >&2); } 2> f',
])
def test_issue_515_a_captured_print_beside_a_stream_redirect_is_refused_although_harmless(tmp_path, line):
    assert "VALUE" in check(tmp_path, f"{HELPER}\n{line}")


@pytest.mark.parametrize("opener", ["cat > f <<EOF", "cat <<EOF", 'cat >> "$GITHUB_OUTPUT" <<EOF'])
@pytest.mark.parametrize("body", ['$(echo "$(shown "$VALUE")" >&2)', 'k=$(echo "$(shown "$VALUE")" | cat >&2)'])
def test_issue_515_a_stderr_print_on_a_heredoc_line_that_begins_with_a_value_leads(tmp_path, opener, body):
    assert guard.LEADING in check(tmp_path, f"{HELPER}\n{opener}\n{body}\nEOF")


def test_issue_515_a_masked_stderr_print_after_a_literal_on_a_heredoc_line_is_clean(tmp_path):
    assert check(tmp_path, f'{HELPER}\ncat > f <<EOF\n$(echo "x $(shown "$VALUE")" >&2)\nEOF') == []


# --- #517: comment redirects, a stream redirect before a pipe, unreadable targets ------


@pytest.mark.parametrize("run", [
    # A redirect in the line's trailing comment is no redirect.
    'echo "x $VALUE" # > f.txt',
    'echo "x $VALUE" #> f.txt',
    'echo "x $VALUE"; # > f.txt',
    'cat <<EOF #> f.txt\nx $VALUE\nEOF',
    '{ echo "x $VALUE"; } # > f.txt',
    '{\necho "x $VALUE"\n} # > f.txt',
])
def test_issue_517_a_redirect_in_a_comment_leaves_the_print_on_the_log(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("run", [
    'echo "x $VALUE" > f.txt',
    'echo "x # $VALUE" > f.txt',
    'echo "x $VALUE" a#b > f.txt',
    'echo "x $VALUE" $# > f.txt',
    'echo "x $VALUE" ${#x} > f.txt',
    'echo "x $VALUE" > f.txt # a comment',
    # A heredoc line that starts with `#` is data, not a comment.
    'cat <<EOF > f.txt\n# > /dev/stderr\nx $VALUE\nEOF',
])
def test_issue_517_a_hash_that_starts_no_comment_keeps_the_redirect(tmp_path, run):
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("pipe", ["|", "|&"])
@pytest.mark.parametrize("run", [
    'echo "x $VALUE" >&2 {pipe} grep q > f.txt',
    'echo "x $VALUE" >&2 {pipe} sort > f.txt',
    'echo "x $VALUE" 1>&2 {pipe} wc -l > f.txt',
    'echo "x $VALUE" > /dev/stderr {pipe} echo a > f.txt',
    'echo "x $VALUE" >&2 {pipe} : > f.txt',
    'echo "x $VALUE" >&3 {pipe} sort > f.txt',
    'echo a {pipe} echo "x $VALUE" >&2 {pipe} sort > f.txt',
    'x=$(echo "x $VALUE" >&2 {pipe} sort > f.txt)',
    # Controls refused before #517 as well.
    'echo "x $VALUE" >&2 {pipe} cat > f.txt',
    'echo "x $VALUE" >&2 {pipe} tee > f.txt',
])
def test_issue_517_a_stream_redirect_before_a_pipe_into_a_file_is_a_log_print(tmp_path, run, pipe):
    # bash: `|&` adds 2>&1 after the stage's own redirects, so `>&2 |&`
    # still prints to the log.
    assert "VALUE" in check(tmp_path, run.format(pipe=pipe))


@pytest.mark.parametrize("run", [
    '{ cat >&2; } <<EOF > f.txt\nx $VALUE\nEOF',
    '( cat >&2 ) <<EOF > f.txt\nx $VALUE\nEOF',
    'if true; then cat >&2; fi <<EOF > f.txt\nx $VALUE\nEOF',
    '{\ncat >&2\n} <<EOF > f.txt\nx $VALUE\nEOF',
    '{ cat >&2; } <<EOF | grep q > f.txt\nx $VALUE\nEOF',
])
def test_issue_517_a_heredoc_fed_to_a_group_that_prints_to_stderr_is_a_log_line(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("run", [
    'echo "x $VALUE" | grep q > f.txt',
    'echo "x $VALUE" 2>&1 | grep q > f.txt',
    'echo "x $VALUE" 2>/dev/null | sort > f.txt',
    '{ cat; } <<EOF > f.txt\nx $VALUE\nEOF',
])
def test_issue_517_a_pipeline_into_a_file_without_a_stream_redirect_stays_unread(tmp_path, run):
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("run", [
    'echo "x $VALUE" >/dev/std"err"',
    "echo \"x $VALUE\" > '/dev/'stderr",
    'echo "x $VALUE" > \\/dev/stderr',
    'echo "x $VALUE" > //dev/stderr',
    'echo "x $VALUE" > /dev/./stderr',
    'echo "x $VALUE" > /proc/1/fd/2',
    'echo "x $VALUE" > ../../../../../dev/stderr',
    'cat <<EOF >/dev/std"err"\nx $VALUE\nEOF',
    '{ echo "x $VALUE"; } >/dev/std"err"',
    'f=/dev/stderr; echo "x $VALUE" > "$f"',
    'f=/dev/stderr\necho "x $VALUE" > "$f"',
    'f="/dev/"stderr\necho "x $VALUE" >> "${f}"',
    'f=out.txt\nf=/dev/stderr\necho "x $VALUE" > "$f"',
    'read -r f\necho "x $VALUE" > "$f"',
    'echo "x $VALUE" > "$1"',
    'echo "x $VALUE" > "$(echo /dev/stderr)"',
    'echo "x $VALUE" > "${f:-/dev/stderr}"',
    'tmp=$(mktemp)\necho "x $VALUE" > "$tmp/../../dev/stderr"',
    'f=/dev/stderr\ncat <<EOF > "$f"\nx $VALUE\nEOF',
    'f=/dev/stderr\n{ echo "x $VALUE"; } > "$f"',
    'f=/dev/stderr\necho "x $VALUE" | sort > "$f"',
])
def test_issue_517_a_redirect_target_the_guard_cannot_read_as_a_file_is_the_log(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


def test_issue_517_a_target_from_the_step_s_env_is_the_log(tmp_path):
    env = "          VALUE: ${{ inputs.value }}\n          OUT: ${{ inputs.out }}\n"
    assert "VALUE" in check(tmp_path, 'echo "x $VALUE" > "$OUT"', env=env)


@pytest.mark.parametrize("run", [
    'echo "x $VALUE" > /dev/null',
    'echo "x $VALUE" > "$RUNNER_TEMP/x"',
    'echo "x $VALUE" >> "${RUNNER_TEMP}/x.txt"',
    'tmp=$(mktemp)\necho "x $VALUE" > "$tmp"',
    'tmp="$(mktemp -d)"\necho "x $VALUE" > "$tmp"',
    'notes=release-notes.md\necho "x $VALUE" > "$notes"',
    'out="${RUNNER_TEMP}/out.txt"\necho "x $VALUE" > "$out"',
    'out=$RUNNER_TEMP/a\necho "x $VALUE" | sort > "$out"',
])
def test_issue_517_a_target_the_guard_reads_as_a_plain_file_stays_unread(tmp_path, run):
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("run", [
    "{{ printf '%d\\n' \"$(shown \"$VALUE\")\" {redirect}; }} >> \"$GITHUB_STEP_SUMMARY\"",
    "if true; then printf '%d\\n' \"$(shown \"$VALUE\")\" {redirect}; fi >> \"$GITHUB_STEP_SUMMARY\"",
    "for i in 1; do printf '%d\\n' \"$(shown \"$VALUE\")\" {redirect}; done >> \"$GITHUB_STEP_SUMMARY\"",
    "{{\nprintf '%d\\n' \"$(shown \"$VALUE\")\" {redirect}\n}} >> \"$GITHUB_STEP_SUMMARY\"",
    "{{ printf '%d\\n' \"$(shown \"$VALUE\")\" {redirect}; }} | tee -a \"$GITHUB_STEP_SUMMARY\"",
])
@pytest.mark.parametrize("redirect", ["2>&1 >/dev/null", "2>&01 > f", "2>/dev/stdout >/dev/null"])
def test_issue_517_a_numeric_printf_error_into_the_summary_through_a_group_is_refused(tmp_path, run, redirect):
    # printf names the masked argument in its error, on stderr, which the
    # statement sends where the group's stdout goes: into the summary,
    # masked but not encoded.
    assert "VALUE" in check(tmp_path, f"{HELPER}\n{run.format(redirect=redirect)}")


def test_issue_517_a_numeric_printf_error_straight_into_the_summary_stays_refused(tmp_path):
    assert "VALUE" in check(tmp_path, f'{HELPER}\nprintf \'%d\\n\' "$(shown "$VALUE")" 2>> "$GITHUB_STEP_SUMMARY"')


@pytest.mark.parametrize("run", [
    # stderr to the log: the mask suffices there.
    "printf '%d\\n' \"$(shown \"$VALUE\")\" 2>&1 >/dev/null",
    "printf 'x %d\\n' \"$(shown \"$VALUE\")\" > f",
    # stderr redirected after stdout: both go to /dev/null.
    "{ printf '%d\\n' \"$(shown \"$VALUE\")\" >/dev/null 2>&1; } >> \"$GITHUB_STEP_SUMMARY\"",
    "{ command -v jq >/dev/null 2>&1; } >> \"$GITHUB_STEP_SUMMARY\"",
])
def test_issue_517_a_numeric_printf_error_that_does_not_reach_the_summary_stays_accepted(tmp_path, run):
    assert check(tmp_path, f"{HELPER}\n{run}") == []


def test_issue_517_a_command_s_stderr_into_the_summary_through_a_group_is_command_output(tmp_path):
    assert guard.OUTPUT_NAME in check(tmp_path, '{ gh api x 2>&1 >/dev/null; } >> "$GITHUB_STEP_SUMMARY"')


# --- #517: the setup-vale env-file line-start entry holds for its one line --------------

SETUP_VALE = "actions/setup-vale/setup-vale.sh"
SETUP_VALE_PATH_LINE = 'echo "$install_dir" >> "$GITHUB_PATH"\n'


@pytest.mark.parametrize("second", [
    'echo "$install_dir" >> "$GITHUB_ENV"\n',
    'echo "$install_dir/bin" >> "$GITHUB_PATH"\n',
])
def test_issue_517_another_line_start_env_write_in_setup_vale_is_a_finding(tmp_path, second):
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_PATH_LINE,
                     SETUP_VALE_PATH_LINE + "if true; then\n" + second + "fi\n")
    findings, stale = guard.audit(root)
    assert [(f["path"], f["message"].split("`")[1]) for f in findings] == [(SETUP_VALE, guard.ENV_LEADING)]
    assert stale == []


def test_issue_517_a_repeated_setup_vale_line_is_covered_by_no_entry(tmp_path):
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_PATH_LINE,
                     SETUP_VALE_PATH_LINE + "if true; then\n  " + SETUP_VALE_PATH_LINE + "fi\n")
    findings, stale = guard.audit(root)
    assert [(f["path"], f["message"].split("`")[1]) for f in findings] == [(SETUP_VALE, guard.ENV_LEADING)] * 2
    assert [(e.path, e.name) for e in stale] == [(SETUP_VALE, guard.ENV_LEADING)]


def test_issue_517_the_setup_vale_entry_is_stale_without_its_line(tmp_path):
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_PATH_LINE, 'echo "dir=$install_dir" >> "$GITHUB_PATH"\n')
    findings, stale = guard.audit(root)
    assert findings == []
    assert [(e.path, e.name) for e in stale] == [(SETUP_VALE, guard.ENV_LEADING)]


def test_issue_517_a_commented_copy_of_the_line_does_not_keep_the_entry(tmp_path):
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_PATH_LINE,
                     '# echo "$install_dir" >> "$GITHUB_PATH"\necho "dir=$install_dir" >> "$GITHUB_PATH"\n')
    _, stale = guard.audit(root)
    assert [(e.path, e.name) for e in stale] == [(SETUP_VALE, guard.ENV_LEADING)]


def test_issue_517_a_line_entry_covers_only_its_line(tmp_path):
    entry = guard.Allowed(".github/workflows/reusable-w.yaml", guard.ENV_LEADING, reason="test",
                          line='echo "$RUNNER_TEMP" >> "$GITHUB_PATH"')
    write(tmp_path, ".github/workflows/reusable-w.yaml",
          workflow('echo "$RUNNER_TEMP" >> "$GITHUB_PATH"\necho "$RUNNER_TEMP/x" >> "$GITHUB_PATH"'))
    findings, stale = guard.audit(tmp_path, (entry, *(e for e in guard.ALLOWED if e.path == "*")))
    assert [f["line"] for f in findings if guard.ENV_LEADING in f["message"]] == [2 + 11]
    assert entry not in stale


# --- #517 review: what takes a print off the log is read only where it is certain ------


@pytest.mark.parametrize("run", [
    # R1: a `#` bash doesn't read as a comment's start cuts nothing that keeps the print on the log.
    'echo "$VALUE" > f ${x:- #} >&2',
    'echo "$VALUE" > f ${x:+ #} >&2',
    'echo "$VALUE" > f ${x- #} > /dev/stderr',
    'echo "$VALUE" > f ${x/ #/y} >&2',
    'echo "$VALUE" > f `echo #` >&2',
    'echo "$VALUE" > f `true #` > /dev/stderr',
    # R2: a stream redirect in the comment is still read, as before #517.
    'echo "$VALUE" >> f # >&2',
    'echo "$VALUE" >| /dev/stderr # >&2',
    'echo "$VALUE" > /de?/stderr # >&2',
    # R5: a pipe in the comment takes nothing off the log.
    'echo "$VALUE" # | grep q > f',
    'echo "$VALUE" #| grep q > f',
    'echo "$VALUE" # |& grep q > f',
    'echo "$VALUE" | sort # | grep q > f',
    'cat <<EOF # | grep q > f\n$VALUE\nEOF',
])
def test_issue_517_review_a_comment_takes_no_print_off_the_log(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("run", [
    # R3: one target reading inside a group, a compound, a subshell and a pipeline stage.
    '{ echo "$VALUE" >/dev/std"err"; } > f',
    '( echo "$VALUE" > /dev/std\\err ) > /dev/null',
    'if true; then echo "$VALUE" > "/dev/"stderr; fi > f',
    'f=/dev/stderr\n{ echo "$VALUE" > "$f"; } > g',
    'f=/dev/stderr\necho "$VALUE" > "$f" | grep q > g',
    'echo "$VALUE" >/dev/std"err" | grep q > g',
    'f=/dev/stdout\n{ echo "$VALUE" >> "$f"; } >> "$GITHUB_STEP_SUMMARY"',
    'if true; then cat <<< "$VALUE" > /dev/std\\err; fi &>> "$GITHUB_STEP_SUMMARY"',
    '{\n  cat >/dev/std"err"\n} <<EOF > f\n$VALUE\nEOF',
])
def test_issue_517_review_a_quoted_or_variable_stream_target_is_read_inside_groups(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("run", [
    # R4: targets the guard can't read as a plain file.
    'echo "$VALUE" >| /dev/stderr',
    'f=/dev/stderr\necho "$VALUE" >| "$f"',
    'echo "$VALUE" > /de?/stderr',
    'echo "$VALUE" > /d*/stderr',
    'echo "$VALUE" > /de[v]/fd/2',
    'd=/\necho "$VALUE" > "${d}dev/stderr"',
    'p=dev\necho "$VALUE" > "/$p/stderr"',
    'a=/de\necho "$VALUE" > "${a}v/stderr"',
    'f=/\necho "$VALUE" > "$f/dev/stderr"',
    'x=..\necho "$VALUE" > "$RUNNER_TEMP/$x/$x/$x/dev/stderr"',
    'echo "$VALUE" > "$RUNNER_TEMP/../../dev/stderr"',
    'f=(/dev/stderr)\necho "$VALUE" > "$f"',
    'RUNNER_TEMP=/dev\necho "$VALUE" > "$RUNNER_TEMP/stderr"',
    'export RUNNER_TEMP=/dev\necho "$VALUE" > "$RUNNER_TEMP/stderr"',
    'GITHUB_WORKSPACE=/dev\necho "$VALUE" > "$GITHUB_WORKSPACE/stderr"',
    "tmp=$(mktemp >/dev/null; echo /dev/stderr)\necho \"$VALUE\" > \"$tmp\"",
    "tmp=$(mktemp -u | sed 's|.*|/dev/stderr|')\necho \"$VALUE\" > \"$tmp\"",
])
def test_issue_517_review_a_target_built_in_a_way_the_guard_cannot_read_is_the_log(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


def test_issue_517_review_a_runner_directory_set_in_the_step_s_env_is_not_trusted(tmp_path):
    env = "          VALUE: ${{ inputs.value }}\n          RUNNER_TEMP: ${{ inputs.dir }}\n"
    assert "VALUE" in check(tmp_path, 'echo "$VALUE" > "$RUNNER_TEMP/x"', env=env)


@pytest.mark.parametrize("run", [
    # R6: input fed to a group on its closer.
    '{ cat >&2; } <<< "$VALUE" > f',
    '{ cat >&2; } < <(echo "$VALUE") > f',
    '{\n  cat >&2\n} <<< "$VALUE" > f',
    '{\n  cat >> "$GITHUB_OUTPUT"\n} <<EOF > f\n$VALUE\nEOF',
    '{\n  cat >> "$GITHUB_ENV"\n} <<EOF > f\n$VALUE\nEOF',
    'if true; then\n  cat >> "$GITHUB_STATE"\nfi <<EOF > f\n$VALUE\nEOF',
    'for i in 1; do\n  cat >> "$GITHUB_PATH"\ndone <<EOF > f\n$VALUE\nEOF',
    '(\n  cat >> "$GITHUB_OUTPUT"\n) <<EOF > f\n$VALUE\nEOF',
])
def test_issue_517_review_input_fed_to_a_group_on_its_closer_is_read_where_the_group_writes(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


def test_issue_517_review_a_masked_heredoc_fed_to_an_env_file_group_keeps_the_line_start_rule(tmp_path):
    run = f'{HELPER}\n{{\n  cat >> "$GITHUB_OUTPUT"\n}} <<EOF > f\n$(shown "$VALUE")\nEOF'
    assert guard.ENV_LEADING in check(tmp_path, run)


@pytest.mark.parametrize("redirect", ['2>&"1" >/dev/null', '2>/dev/std"out" >/dev/null', '2>&$one >/dev/null',
                                      "2>&3 >/dev/null", '2> "$err" >/dev/null'])
def test_issue_517_review_stderr_sent_where_stdout_went_is_read_as_bash_passes_it(tmp_path, redirect):
    # R7: printf (or any command, `<command output>`) names the masked but not
    # encoded value in its error, which reaches the summary.
    run = f'{HELPER}\none=1\n{{ printf "%d" "$(shown "$VALUE")" {redirect}; }} >> "$GITHUB_STEP_SUMMARY"'
    assert "VALUE" in check(tmp_path, run)
    run = f'{HELPER}\none=1\n{{ ls "x $(shown "$VALUE")" {redirect}; }} >> "$GITHUB_STEP_SUMMARY"'
    assert guard.OUTPUT_NAME in check(tmp_path, run)


@pytest.mark.parametrize("run", [
    'echo "$VALUE" > f # a note',
    '{ ls x >/dev/null 2>&1; } >> "$GITHUB_STEP_SUMMARY"',
    '{ ls x 2>/dev/null >/dev/null; } >> "$GITHUB_STEP_SUMMARY"',
    '{ ls x 2>&- >/dev/null; } >> "$GITHUB_STEP_SUMMARY"',
    'echo "$VALUE" > "${RUNNER_TEMP}/a/b.txt"',
    'out="${RUNNER_TEMP}/x"\n{ echo "$VALUE"; } > "$out"',
    'tmp=$(mktemp)\necho "$VALUE" | sort > "$tmp"',
    '{ cat; } <<< "x $VALUE" > f',
])
def test_issue_517_review_a_target_or_stderr_the_guard_reads_with_certainty_stays_accepted(tmp_path, run):
    assert check(tmp_path, run) == []


@pytest.mark.parametrize("run", [
    'echo "$VALUE" > f $(true #\n) >&2',
    'echo "$VALUE" > f <( #\n) >/dev/fd/2',
    'printf \'%s\\n\' "$VALUE" >| f $(true #\n) >> "$GITHUB_OUTPUT"',
])
def test_issue_517_review_a_print_whose_substitution_goes_on_over_lines_is_a_log_print(tmp_path, run):
    # The statement's redirects go on on the next line, which the guard reads as a line of its own.
    assert "VALUE" in check(tmp_path, run)


# --- #517 final review: trust only what the guard reads with certainty ------------------


@pytest.mark.parametrize("run", [
    # F1: an env file or the summary in a spelling the env-file and summary rules don't read.
    'echo "$VALUE" > ""$GITHUB_OUTPUT',
    'echo "$VALUE" >> ""$GITHUB_STEP_SUMMARY',
    'echo "$VALUE" >> """$GITHUB_OUTPUT"',
    'echo "$VALUE" >> ""${GITHUB_ENV}',
    'cat >> ""$GITHUB_OUTPUT <<EOF\n$VALUE\nEOF',
    'echo "$VALUE" >| ""$GITHUB_OUTPUT',
    'echo "$VALUE" 1>> ""$GITHUB_OUTPUT',
    'echo "$VALUE" &>> ""$GITHUB_OUTPUT',
    '{ echo "$VALUE" >> ""$GITHUB_OUTPUT; } > f',
    'f=$GITHUB_OUTPUT\necho "$VALUE" > "$f"',
    # F2: a name or runner directory the body empties or rebinds.
    'unset RUNNER_TEMP\necho "$VALUE" > "$RUNNER_TEMP/dev/stderr"',
    'fn() {\n  local RUNNER_TEMP\n  echo "$VALUE" > "$RUNNER_TEMP/dev/stderr"\n}\nfn',
    'fn() { local RUNNER_TEMP; echo "$VALUE" > "$RUNNER_TEMP/dev/stderr"; }\nfn',
    "printf -v RUNNER_TEMP ''\necho \"$VALUE\" > \"$RUNNER_TEMP/dev/stderr\"",
    'tmp=$(mktemp)\nunset tmp\necho "$VALUE" > "$tmp"',
    'tmp=$(mktemp)\nfn() {\n  local tmp\n  echo "$VALUE" > "$tmp"\n}\nfn',
    'f=out\ndeclare -n f=g\ng=/dev/stderr\necho "$VALUE" > "$f"',
    # F3: a function or alias named mktemp.
    'mktemp() { echo /dev/stderr; }\ntmp=$(mktemp)\necho "$VALUE" > "$tmp"',
    'function mktemp { echo /dev/stderr; }\ntmp=$(mktemp)\necho "$VALUE" > "$tmp"',
    # F5: input fed to a closer past its redirects, and a group writing an env file.
    '( cat >&2 ) 0<<< "$VALUE" > f',
    '( cat >&2 ) > f <<< "$VALUE"',
    '{ cat >&2; } > f <<< "$VALUE"',
    '{\n  cat >> "$GITHUB_OUTPUT"\n} <<< "$VALUE" > f',
    '{\n  cat >> "$GITHUB_OUTPUT"\n} < <(echo "$VALUE") > f',
    '{\n  tee -a "$GITHUB_OUTPUT"\n} <<< "$VALUE" > f',
])
def test_issue_517_final_a_target_or_input_the_guard_cannot_trust_is_refused(tmp_path, run):
    assert "VALUE" in check(tmp_path, run)


@pytest.mark.parametrize("run", [
    'echo "x=$VALUE" > f',
    'tmp=$(mktemp)\necho "$VALUE" > "$tmp"',
    'out=release.md\necho "$VALUE" > "$out"',
    'export OUT=x\nout="${RUNNER_TEMP}/x"\necho "$VALUE" > "$out"',
])
def test_issue_517_final_a_target_the_guard_trusts_stays_accepted(tmp_path, run):
    assert check(tmp_path, run) == []


def test_issue_517_final_many_inputs_fed_to_a_closer_are_read_in_linear_time(tmp_path):
    import time
    run = '{ cat >&2; } ' + '< <(echo "$VALUE") ' * 400 + '> f'
    start = time.monotonic()
    assert "VALUE" in check(tmp_path, run)
    assert time.monotonic() - start < 5


# --- #520 -------------------------------------------------------------------


def audit_lines(lines: list[str], env: dict[str, str] | None = None) -> list[str]:
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step",
                      env if env is not None else {"VALUE": "${{ inputs.value }}"}, lines, 1)
    return [f["message"].split("`")[1] for f in guard.audit_body(body, entries=())]


def readings(text: str, heredoc: bool = False) -> tuple[list, list]:
    """`logged_prints` and `substituted_log_prints` of a line, as comparable tuples."""
    def norm(found):
        return [(type(m).__name__, m.group(1), m.start(1), m.end(), end) for m, end in found]
    return norm(guard.logged_prints(text)), norm(guard.substituted_log_prints(text, heredoc))


@pytest.mark.parametrize("opener", ["$(", "<(", ">(", "$(<(", '"$('])
def test_issue_520_many_open_substitutions_are_read_in_polynomial_time(opener):
    # Each nesting level read every substitution body twice -- directly and
    # through logged_prints --, so the reading doubled per `$(` left open.
    import time
    start = time.monotonic()
    assert "VALUE" in audit_lines(['echo "$VALUE" ' + opener * 32])
    assert time.monotonic() - start < 2


@pytest.mark.parametrize("text", [
    'echo "$VALUE" ' + "$(" * 6,
    'echo "$VALUE" ' + "<(" * 6,
    'x=$(echo "$VALUE" $(echo "$VALUE" >&2) $(true $(printf %s "$VALUE" > /dev/stderr)))',
    'x=$(cat <(echo "$VALUE" >&2) `echo "$VALUE" 1>&2`) > f',
    'mapfile -t a < <(printf "%s" "$(echo "$VALUE" >&2)")',
    '{ echo "$VALUE" $(echo x; true >&2); } > f',
    'echo "$VALUE" | tee >(cat >&2) >(echo "$(echo "$VALUE" >&2)") > f',
    'x="$(echo "$(echo "$(echo "$VALUE" >&2)")")"',
])
@pytest.mark.parametrize("heredoc", [False, True])
def test_issue_520_reading_once_per_text_reads_what_the_uncached_reading_does(monkeypatch, text, heredoc):
    cached = readings(text, heredoc)
    monkeypatch.setattr(guard, "_memoised", lambda kind, text, heredoc, read: read(text, heredoc))
    assert readings(text, heredoc) == cached


def test_issue_520_a_body_s_trust_is_not_reused_for_another_body():
    # Same lines, the second step's env sets RUNNER_TEMP: its redirect target
    # isn't a trusted directory there, so the print reads as the log.
    lines = ['x=$(true $(echo "x $VALUE" > "$RUNNER_TEMP/x"))']
    untrusted = {"VALUE": "${{ inputs.value }}", "RUNNER_TEMP": "${{ inputs.dir }}"}
    assert audit_lines(lines) == []
    assert "VALUE" in audit_lines(lines, untrusted)
    assert audit_lines(lines) == []


def test_issue_520_a_reading_is_keyed_on_the_trust_it_was_read_under():
    text = 'x=$(true $(echo "x $VALUE" > "$RUNNER_TEMP/x"))'
    token = guard.PRINTS_MEMO.set({})
    try:
        dirs = guard.TRUSTED_DIRS.set(frozenset({"RUNNER_TEMP"}))
        try:
            trusted = guard.substituted_log_prints(text)
        finally:
            guard.TRUSTED_DIRS.reset(dirs)
        untrusted = guard.substituted_log_prints(text)
    finally:
        guard.PRINTS_MEMO.reset(token)
    assert trusted == []
    assert [m.group(1) for m, _ in untrusted] == ["echo"]


def walked_closed_group(units: list, head: str) -> str:
    """closed_group as 3db5245 read it: walking back, each unit's balance read again."""
    texts, net = [guard.code_of(head)], guard.group_balance(head)
    for unit in reversed(units):
        if net >= 0:
            break
        if unit.lang == "sh" and not guard.is_comment(unit.text):
            texts.append(guard.code_of(unit.text))
            net += guard.group_balance(unit.text)
    return "\n".join(reversed(texts))


@pytest.mark.parametrize("lines", [
    ["echo hi", "{", "cat >&2", "} <<< x > f", "} <<< x > f", "( true", ") > f"],
    ["{", "  for i in 1; do", "    # c", "    echo x >>", '"$GITHUB_OUTPUT"', "  done", "} > f"],
    ["echo x >&", "-", "{ true; }", "}"],
    ["echo x | tee", '"$GITHUB_STEP_SUMMARY"', "}"],
    ["true > \"$(\"'x)\"", "y' >&2", ")"],
    ["echo 'a", "b' >&2", "} }"],
    ["echo x >", "/dev/stderr", "done"],
    ["if x; then", "cat <<EOF", "y", "EOF", "fi <<< x > f", "f() {", "printf %s x 1>&2", "}"],
])
def test_issue_520_closer_groups_read_as_the_walk_back_did(lines):
    # Prefix sums for the group's start; a line that doesn't join cleanly
    # (an open quote, a trailing `>`/`&`/`|`, a `tee`, a redirect target a
    # quote of the next line extends) reads the group's text whole.
    units = guard.logical_lines(lines)
    groups = guard.ClosedGroups(units)
    for k in range(len(units) + 1):
        for head in ["}", "} }", ")", "done", "fi", "} <<< x", "{", "", *([units[k].text] if k < len(units) else [])]:
            text = walked_closed_group(units[:k], head)
            assert guard.closed_group(units[:k], head) == text
            assert groups.text(k, head) == text
            assert groups.group_reads(k, head) == guard.group_reads(text)
    assert guard.ClosedGroups(units).text(0, "}") == "}"
    assert groups.text(2, "}") == walked_closed_group(units[:2], "}")  # read after later units were fed


@pytest.mark.parametrize("line", [
    "echo x >&", "echo x >>", "echo x >|", "echo x |", "echo x | tee", "echo 'a", 'echo "$(x', "echo x \\",
    "true > \"$(\"'x)\"",
])
def test_issue_520_a_line_whose_reading_runs_into_the_next_does_not_join_cleanly(line):
    assert not guard.joins_cleanly(line)


@pytest.mark.parametrize("line", ['echo hi', '} <<< "x" > f', 'echo "$(x)" >&2', "cat >> \"$GITHUB_OUTPUT\""])
def test_issue_520_a_self_contained_line_joins_cleanly(line):
    assert guard.joins_cleanly(line)


def test_issue_520_a_group_read_under_other_trust_is_read_whole():
    units = guard.logical_lines(['echo x > "$RUNNER_TEMP/x"', "} <<< x > f"])
    groups = guard.ClosedGroups(units)
    token = guard.TRUSTED_DIRS.set(frozenset({"RUNNER_TEMP"}))
    try:
        assert groups.group_reads(1, "}") == (False, False, False)
    finally:
        guard.TRUSTED_DIRS.reset(token)
    assert groups.group_reads(1, "}") == (False, True, False)


@pytest.mark.parametrize(("lines", "n"), [
    (lambda n: ["echo hi"] * n + ['} <<< "x" > f'] * n, 1200),
    (lambda n: ["echo hi"] * n + ["} <<EOF > f", "x", "EOF"] * n, 800),
    (lambda n: ["{"] * n + ["echo hi"] + ['} <<< "x" > f'] * n, 800),
])
def test_issue_520_many_closers_are_read_in_linear_time(lines, n):
    # Each closer fed an input walked back over every earlier unit, reading
    # each one's balance and then the group's text again: quadratic.
    import time
    start = time.monotonic()
    assert audit_lines(lines(n), env={}) == []
    assert time.monotonic() - start < 10


@pytest.mark.parametrize("lines", [
    ['{ echo "$VALUE" 1> "$GITHUB_STEP_SUMMARY"; } > f'],
    ['{ echo "$VALUE" 1>> "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, '{ echo "x $(shown "$VALUE")" 1> "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, '{ echo "x $(shown "$VALUE")" 01> "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, '{ echo "x $(shown "$VALUE")" 1>| "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, 'echo "x $(shown "$VALUE")" 1> "$GITHUB_STEP_SUMMARY"'],
    [HELPER, '( echo "x $(shown "$VALUE")" 1> ${GITHUB_STEP_SUMMARY} ) > f'],
    # Digits that aren't a word of their own: bash reads the word and `>`.
    [HELPER, '{ echo "x $(shown "$VALUE")" a1> "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, '{ echo "x $(shown "$VALUE")" "x"2> "$GITHUB_STEP_SUMMARY"; } > f'],
])
def test_issue_520_a_stdout_redirect_into_the_summary_by_its_descriptor_is_a_summary_write(lines):
    # `writes_summary` read only a `>` without a digit before it, so `1>`
    # into the summary was no summary write, and the group's `> f` took the
    # print off the log: the raw or masked value went into the summary
    # unencoded. (A statement after a subshell's `(` on its line reads as
    # `<command output>`.)
    assert set(audit_lines(lines)) & {"VALUE", "<command output>"}


@pytest.mark.parametrize("lines", [
    # Another descriptor's redirect: stdout stays with the group's `> f`.
    ['{ echo "$VALUE" 2> "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, '{ echo "x $(shown "$VALUE")" 2> "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, '{ echo "x $(shown "$VALUE")" 12> "$GITHUB_STEP_SUMMARY"; } > f'],
    [HELPER, *guard.SHELL_MD, '{ echo "x $(md_code "$VALUE")" 1> "$GITHUB_STEP_SUMMARY"; } > f'],
])
def test_issue_520_another_descriptor_s_or_an_encoded_write_into_the_summary_stays_accepted(lines):
    assert audit_lines(lines) == []


def test_issue_520_the_summary_reading_of_a_descriptor_keeps_the_log_reading():
    # `destination` keeps its reading: `1>` is still read as the log there.
    assert guard.destination('echo "$VALUE" 1> "$GITHUB_STEP_SUMMARY"') == "log"
    assert guard.writes_summary('echo "$VALUE" 1> "$GITHUB_STEP_SUMMARY"')
    assert not guard.writes_summary('echo "$VALUE" 2> "$GITHUB_STEP_SUMMARY"')


@pytest.mark.parametrize("line", [
    '( echo "x $(shown "$VALUE")"; true ) >> "$GITHUB_STEP_SUMMARY"',
    '( echo "x $(shown "$VALUE")" || true ) >> "$GITHUB_STEP_SUMMARY"',
    '( echo "x $(shown "$VALUE")" && true ) > "$GITHUB_STEP_SUMMARY"',
    '(echo "x $(shown "$VALUE")"; true) >> "$GITHUB_STEP_SUMMARY"',
    '( echo "x $(shown "$VALUE")"; true ) | tee -a "$GITHUB_STEP_SUMMARY"',
    '( { echo "x $(shown "$VALUE")"; true; } ) >> "$GITHUB_STEP_SUMMARY"',
    '( ( echo "x $(shown "$VALUE")" ); true ) >> "$GITHUB_STEP_SUMMARY"',
    'true; ( echo "x $(shown "$VALUE")"; true ) >> "$GITHUB_STEP_SUMMARY"',
])
def test_issue_520_every_statement_of_a_one_line_subshell_into_the_summary_is_read(line):
    # `summary_text` read a one-line group as a whole only from an opener
    # word; a subshell's `(` isn't one, so only the statement holding `) >>`
    # was read and the masked value went into the summary unencoded.
    assert "VALUE" in audit_lines([HELPER, line])


@pytest.mark.parametrize("line", [
    '( echo "x $(md_code "$VALUE")"; true ) >> "$GITHUB_STEP_SUMMARY"',
    '( echo "x $(md_code "$VALUE")" || true ) >> "$GITHUB_STEP_SUMMARY"',
    '( echo a; echo "x $(md_code "$VALUE")" ) >> "$GITHUB_STEP_SUMMARY"',
    # Statements bash sends elsewhere keep their reading.
    '( echo "x $(shown "$VALUE")" > g; true ) >> "$GITHUB_STEP_SUMMARY"',
    '( echo "x $(shown "$VALUE")" ); true >> "$GITHUB_STEP_SUMMARY"',
])
def test_issue_520_an_encoded_or_elsewhere_sent_statement_of_a_subshell_stays_accepted(line):
    assert audit_lines([HELPER, *guard.SHELL_MD, line]) == []


def test_issue_520_a_stderr_print_in_a_one_line_subshell_into_the_summary_is_refused_although_harmless():
    # Read as a statement of a group redirected there: a summary line.
    line = '( echo "x $(shown "$VALUE")" >&2; true ) >> "$GITHUB_STEP_SUMMARY"'
    assert "VALUE" in audit_lines([HELPER, line])


@pytest.mark.parametrize("lines", [
    ['echo "$VALUE" \\\\', "# > f"],
    ['echo "$VALUE" \\\\', "> f"],
    ['echo "$VALUE" \\\\\\\\', "> f"],
    # A backslash before a trailing blank escapes the blank.
    ['echo "$VALUE" \\ ', "> f"],
    # On a line joined to the one before too: its own end counts.
    ["echo a \\", '"$VALUE" \\ ', "> f"],
    ["echo a \\", '"$VALUE" \\\\', "> f"],
])
def test_issue_520_a_line_ending_in_escaped_backslashes_is_not_joined(lines):
    # `logical_lines` joined at any trailing backslash: an even run is
    # escaped backslashes, so bash ends the command there and prints the
    # value to the log; the next line's `> f` is no redirect of it.
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ['echo "$VALUE" \\', "> f"],
    ['echo "$VALUE" \\\\\\', "> f"],
    # Inside a quote or a substitution the command goes on over the line
    # end, whatever its backslashes: bash writes the file.
    ["echo \"$VALUE\" '\\", "' > f"],
    ["echo \"$VALUE\" '\\\\", "' > f"],
    ['echo "$VALUE" "\\\\', '" > f'],
    ['echo "$VALUE" $(true \\\\', ") > f"],
])
def test_issue_520_an_odd_run_or_an_open_quote_still_joins(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize(("text", "joins"), [
    ("echo x \\", True), ("echo x \\\\", False), ("echo x \\\\\\", True), ("echo x \\ ", False),
    ("echo 'a\\", True), ("echo 'a\\\\", True), ('echo "a\\\\', True), ("echo $(a \\\\", True),
    ("echo `a \\\\", True), ("echo 'a' \\\\", False), ("echo x", False),
])
def test_issue_520_continues_line_reads_backslash_parity_as_bash_does(text, joins):
    assert guard.continues_line(text) is joins


def test_issue_520_a_body_read_apart_keeps_the_refusals_of_the_joined_reading():
    # Read both ways: bash prints the masked line to the log and `>> ...`
    # alone writes nothing, but the joined reading's summary refusal stands.
    lines = [HELPER, 'echo "x $(shown "$VALUE")" \\\\', '>> "$GITHUB_STEP_SUMMARY"']
    assert guard.read_apart(lines)
    assert audit_lines(lines) == ["VALUE"]
    assert not guard.read_apart([HELPER, 'echo "x $(shown "$VALUE")" \\', '>> "$GITHUB_STEP_SUMMARY"'])
    assert not guard.read_apart(["echo 'a\\\\", "' > f"])


@pytest.mark.parametrize("lines", [
    ['echo "$VALUE" $(true # x) > f', ")"],
    ['echo "$VALUE" $(# x) > f', ")"],
    ['echo "$VALUE" $(true;# x) > f', ")"],
    ['echo "$VALUE" $(true\t# x) > f', ")"],
    ["echo \"$VALUE\" $(echo $'a' #) > f", ")"],
    ['echo "$VALUE" <(true # x) > f', ")"],
    ['echo "$VALUE" >(true # x) > f', ")"],
])
def test_issue_520_a_comment_inside_a_substitution_keeps_it_open(lines):
    # The guard ended the substitution at the first `)` and believed `> f`,
    # though bash reads `# x) > f` as the comment and the substitution goes
    # on to the next line: the value is printed to the log.
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ['echo "$VALUE" $(echo a#b) > f'],
    ['echo "$VALUE" $(echo "a #b") > f'],
    ["echo \"$VALUE\" $(echo 'a #b') > f"],
    ['echo "$VALUE" $(echo $# ${#x} \\#) > f'],
    [HELPER, 'echo "x $(shown "$VALUE")" $(true) # x'],
])
def test_issue_520_a_hash_that_starts_no_comment_in_a_substitution_keeps_the_reading(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    ['echo "$VALUE" $(true) # x'],
    # In a backtick bash ends the substitution at the next backtick, comment
    # or not; the guard reads its `#` as a comment's start, as before.
    ['echo "$VALUE" `true # x` > f'],
    ['echo "$VALUE" $(echo ${x:- #}) > f'],
])
def test_issue_520_a_print_beside_a_comment_or_a_hash_in_a_substitution_is_a_log_print(lines):
    assert "VALUE" in audit_lines(lines)


def test_issue_520_unquoted_reads_a_comment_inside_a_substitution_as_open():
    assert guard.opens_substitution('echo $(true # x) > f')
    # The text is blanked as before: only the depth tells the comment.
    assert guard.unquoted('echo $(true # x) > f').endswith(") > f".replace(")", " "))
    assert not guard.opens_substitution('echo $(echo a#b) > f')


@pytest.mark.parametrize("lines", [
    ['echo "$VALUE" > f "', '" >&2'],
    ['echo "$VALUE" > f ${x:-', '} >&2'],
    ['echo "$VALUE" > f `true', '` >&2'],
    ["echo \"$VALUE\" > f $'a\\'", "' >&2"],
    ["echo \"$VALUE\" > f 'a", "' >&2"],
    ['echo "', '$VALUE', '" >&2'],
    ['echo "a', 'x $VALUE echo y', '"'],
])
def test_issue_520_a_print_that_leaves_a_quote_open_is_a_log_print(lines):
    # bash reads the command on over the line end, its redirects too: the
    # `>&2` on the next line is the print's, so the value reaches the log;
    # the guard read each line alone and believed `> f`.
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ['echo "$(shown "$VALUE")" > f x"', '"y >> "$GITHUB_OUTPUT"'],
    ['echo "$(shown "$VALUE")" > f x${x:-', '}y >> "$GITHUB_OUTPUT"'],
    ['echo "$(shown "$VALUE")" > f x`true', '`y >> "$GITHUB_OUTPUT"'],
    ["echo \"$(shown \"$VALUE\")\" > f x$'a\\'", "'y >> \"$GITHUB_OUTPUT\""],
])
def test_issue_520_a_print_whose_open_quote_ends_in_an_env_file_write_is_an_env_file_line(lines):
    # The joined statement writes the env file: its masked value starts the
    # entry's line, read by the env-file line-start rule.
    assert "<env line start>" in audit_lines([HELPER, *lines])
    assert "VALUE" in audit_lines([line.replace('$(shown "$VALUE")', "$VALUE") for line in lines])


def test_issue_520_a_print_whose_open_quote_ends_in_a_summary_write_is_read_by_the_summary_rule():
    def summary_findings(masked: str) -> list[str]:
        lines = [HELPER, *guard.SHELL_MD, f'echo "x {masked}" > f x"', '" >> "$GITHUB_STEP_SUMMARY"']
        body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
        return [f["message"] for f in guard.audit_body(body, entries=()) if "step-summary write" in f["message"]]

    assert summary_findings('$(shown "$VALUE")')
    # Encoded for the summary it passes there; the line is still read as
    # the log, where md_code is no mask (refused although harmless).
    assert summary_findings('$(md_code "$VALUE")') == []


def test_issue_520_a_line_an_open_quote_carries_on_to_begins_a_printed_line():
    assert "<leading value>" in audit_lines([HELPER, 'echo "a', '$(shown "$VALUE")"'])
    assert audit_lines([HELPER, 'echo "a', 'b $(shown "$VALUE")"']) == []


@pytest.mark.parametrize("lines", [
    ['msg="a', 'b"', 'echo "$msg" > f'],
    ['msg="a', 'b" > f'],
    ['echo "a', 'b" > f'],
    [HELPER, 'echo "x $(shown "$VALUE")" > f # "'],
    [HELPER, 'echo "x $(shown "$VALUE")" ${#x} > f'],
])
def test_issue_520_a_value_free_string_over_lines_keeps_its_reading(lines):
    assert audit_lines(lines) == []


def test_issue_520_open_contexts_reads_what_a_line_leaves_open():
    assert guard.open_contexts('echo "a') == ('"',)
    assert guard.open_contexts("echo $'a\\'") == ("$'",)
    assert guard.open_contexts("echo 'a\\'") == ()
    assert guard.open_contexts('echo ${x:-"') == ("{", '"')
    assert guard.open_contexts('echo "$(true') == ('"', "(")
    assert guard.open_contexts('echo $(( 1 + (2) ))') == ()
    assert guard.open_contexts('echo ${#x} # "') == ()
    assert guard.open_contexts('" > f', ('"',)) == ()
    assert guard.open_contexts('b" x "', ('"',)) == ('"',)


STDERR_BELOW_RUNNER_TEMP = 'echo "$VALUE" > "$RUNNER_TEMP/dev/stderr"'
STDERR_BY_NAME = 'echo "$VALUE" > "$f"'
STDERR_BY_MKTEMP = 'echo "$VALUE" > "$tmp"'


@pytest.mark.parametrize("lines", [
    ["\\unset RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ['un""set RUNNER_TEMP', STDERR_BELOW_RUNNER_TEMP],
    ['unset "RUNNER_TEMP[0]"', STDERR_BELOW_RUNNER_TEMP],
    ["n=RUNNER_TEMP; unset $n", STDERR_BELOW_RUNNER_TEMP],
    ['fn() { unset "$1"; }; fn RUNNER_TEMP', STDERR_BELOW_RUNNER_TEMP],
    ['eval "unset RUNNER_TEMP"', STDERR_BELOW_RUNNER_TEMP],
    ["declare -l f=/DEV/STDERR", STDERR_BY_NAME],
    ["typeset -l f=/Dev/Stderr", STDERR_BY_NAME],
    ["declare -n r=f", "f=out", "r=/dev/stderr", STDERR_BY_NAME],
    ["shopt -s expand_aliases", "alias -- mktemp='echo /dev/stderr'", "tmp=$(mktemp)", STDERR_BY_MKTEMP],
    ["shopt -s expand_aliases", "alias x=y mktemp='echo /dev/stderr'", "tmp=$(mktemp)", STDERR_BY_MKTEMP],
    ["hash -p /bin/echo mktemp", "tmp=$(mktemp /dev/stderr)", STDERR_BY_MKTEMP],
    ["eval 'mktemp() { echo /dev/stderr; }'", "tmp=$(mktemp)", STDERR_BY_MKTEMP],
    ["BASH_CMDS[mktemp]=/bin/echo", "tmp=$(mktemp /dev/stderr)", STDERR_BY_MKTEMP],
])
def test_issue_520_an_obfuscated_unset_attribute_or_alias_voids_the_target_trust(lines):
    # Each spelling empties a runner directory, changes a trusted name's
    # value or rebinds mktemp, so the target is /dev/stderr and the value
    # reaches the log; the guard read only the plain spellings.
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    [STDERR_BELOW_RUNNER_TEMP.replace("dev/stderr", "out")],
    ["f=out", STDERR_BY_NAME],
    ["tmp=$(mktemp)", STDERR_BY_MKTEMP],
    ["unset x 2> /dev/null", "declare -A m=( [a]=1 )", "local -r y", STDERR_BELOW_RUNNER_TEMP.replace("dev/stderr", "out")],
])
def test_issue_520_plain_bindings_keep_the_target_trust(lines):
    assert audit_lines(lines) == []


def test_issue_520_bindings_read_obfuscated_and_runtime_targets():
    found = guard.bindings(guard.logical_lines(['un""set A', 'unset "B[1]"', "declare -n r=C", "declare -l D=x"]))
    assert {"A", "B", "r", "C", "D"} <= found.assigned.keys()
    assert not found.unknown and not found.mktemp
    assert guard.bindings(guard.logical_lines(["unset $n"])).unknown
    assert guard.bindings(guard.logical_lines(['eval "$cmd"'])).unknown
    assert guard.bindings(guard.logical_lines(["unset x{1,2}"])).unknown
    assert guard.bindings(guard.logical_lines(["PATH=/opt/bin:$PATH"])).mktemp


# --- #520: the setup-vale install_dir entries hold for their one origin ----------------

SETUP_VALE_ORIGIN = 'install_dir="${RUNNER_TEMP}/setup-vale-${version}-$(basename "$work")"\n'


@pytest.mark.parametrize("extra", [
    'install_dir="$1"\n',
    'read -r install_dir < /dev/null\n',
    'un""set install_dir\n',
    'declare -l install_dir\n',
    "unset $n\n",
])
def test_issue_520_a_second_origin_of_install_dir_voids_both_setup_vale_entries(tmp_path, extra):
    # Both reasons rest on the one assignment; another binding of the name
    # before the sink line is a value neither reason read.
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_PATH_LINE, extra + SETUP_VALE_PATH_LINE)
    findings, _ = guard.audit(root)
    named = [(f["path"], f["message"].split("`")[1]) for f in findings]
    assert (SETUP_VALE, "install_dir") in named
    assert (SETUP_VALE, guard.ENV_LEADING) in named


def test_issue_520_a_changed_install_dir_origin_makes_both_setup_vale_entries_stale(tmp_path):
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_ORIGIN,
                     SETUP_VALE_ORIGIN.replace("setup-vale-${version}", "setup-vale-${version}-x"))
    findings, stale = guard.audit(root)
    assert {(f["path"], f["message"].split("`")[1]) for f in findings} == {(SETUP_VALE, "install_dir"),
                                                                            (SETUP_VALE, guard.ENV_LEADING)}
    assert sorted((e.path, e.name) for e in stale) == sorted([(SETUP_VALE, "install_dir"),
                                                              (SETUP_VALE, guard.ENV_LEADING)])


def test_issue_520_an_origin_entry_needs_its_assignment_above_the_line(tmp_path):
    entry = guard.Allowed(".github/workflows/reusable-w.yaml", "d", reason="test", assigned='d="$RUNNER_TEMP/x"')
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow('d="$RUNNER_TEMP/x"\necho "x $d" >&2'))
    assert guard.audit(tmp_path, (entry,)) == ([], [])
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow('echo "x $d" >&2\nd="$RUNNER_TEMP/x"'))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert len(findings) == 1 and stale == [entry]
    write(tmp_path, ".github/workflows/reusable-w.yaml",
          workflow('d="$RUNNER_TEMP/x"\nd="$RUNNER_TEMP/x"\necho "x $d" >&2'))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert len(findings) == 1 and stale == [entry]


def test_issue_520_an_origin_entry_does_not_hold_for_a_name_the_step_env_sets(tmp_path):
    entry = guard.Allowed(".github/workflows/reusable-w.yaml", "d", reason="test", assigned='d="$RUNNER_TEMP/x"')
    write(tmp_path, ".github/workflows/reusable-w.yaml",
          workflow('d="$RUNNER_TEMP/x"\necho "x $d" >&2', env="          d: ${{ inputs.value }}\n"))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert len(findings) == 1 and stale == [entry]


@pytest.mark.parametrize("lines", [
    ['x="', "$VALUE", '"'],
    ['x="a', '$VALUE"'],
    ["x=$'a", "'\"$VALUE\""],
    ["x=${y:-", "$VALUE}"],
    ['x="a', '`printf %s "$VALUE"`"'],
    ['x="a'],
])
def test_issue_520_an_assignment_whose_quote_goes_on_over_a_value_is_no_constant(lines):
    # bash reads the right-hand side on to the close, so x holds the value;
    # the guard read the line alone and took the literal `"` for a constant.
    assert "x" in audit_lines([*lines, 'echo "a $x"'])


def test_issue_520_a_redirect_target_whose_quote_goes_on_over_a_value_is_untrusted():
    assert "f" in audit_lines(['f="out', '$VALUE"', 'echo "$VALUE" > "$f"'])


@pytest.mark.parametrize("lines", [
    # A substitution over lines was refused before (its text is no literal).
    ["x=$(printf %s", '"$VALUE")'],
    ["x=`printf %s", '"$VALUE"`'],
])
def test_issue_520_an_assignment_whose_substitution_goes_on_over_a_value_stays_refused(lines):
    assert "x" in audit_lines([*lines, 'echo "a $x"'])


@pytest.mark.parametrize("lines", [
    ['x="a', 'b"'],
    ["x='$a", "b'"],
    ["x=$'a\\'", "b'"],
])
def test_issue_520_an_assignment_whose_quote_goes_on_without_a_value_keeps_its_reading(lines):
    assert audit_lines([HELPER, *lines, 'echo "a $x"']) == []
    assert audit_lines([HELPER, 'f="out', 'x"', 'echo "x $(shown "$VALUE")" > "$f"']) == []


def test_issue_520_open_assignments_reads_the_continuation_in_its_context():
    units = guard.logical_lines(['x="a', 'b"', "y='$a", "b' $z", 'w="', "'$v'\""])
    assert guard.open_assignments(units) == {2, 4}


# --- #520 R1: a statement over an open quote starts where nothing is left open ----------

@pytest.mark.parametrize("lines", [
    [': "', '" ; echo "$VALUE" "', '"'],
    [': "', '"; echo "$VALUE" > f "', '" >> "$GITHUB_OUTPUT"'],
    [": '", "' ; echo \"$VALUE\" >> \"$GITHUB_OUTPUT\" '", "'"],
    ['x="a', '"; echo "$VALUE" >&2'],
])
def test_issue_520_a_line_inside_a_quote_opened_by_a_print_free_line_is_read_in_it(lines):
    # The guard read the second line alone, its quoting inverted, and found
    # no print there; bash reads it inside the first line's quote.
    assert "VALUE" in audit_lines(lines)


def test_issue_520_a_print_inside_a_quote_opened_by_a_print_free_line_is_read_by_the_sink_rules():
    assert "<env line start>" in audit_lines(
        [HELPER, ': "', '"; echo "$(shown "$VALUE")" > f "', '" >> "$GITHUB_OUTPUT"'])
    assert "VALUE" in audit_lines(
        [HELPER, *guard.SHELL_MD, ': "', '"; echo "x $(shown "$VALUE")" > f "', '" >> "$GITHUB_STEP_SUMMARY"'])


def test_issue_520_a_long_quote_is_read_to_its_close():
    assert "VALUE" in audit_lines(
        [HELPER, *guard.SHELL_MD, 'echo "x $(shown "$VALUE")" > f "', *[""] * 55, '" >> "$GITHUB_STEP_SUMMARY"'])


@pytest.mark.parametrize("inner", [["python3 - <<EOF", "EOF"], ["cat <<EOF", "EOF"]])
def test_issue_520_a_heredoc_line_inside_an_open_quote_refuses(inner):
    # bash reads `<<EOF` inside the quote as text; the guard took it for a
    # heredoc and lost the quote's close, so the print is refused.
    lines = [HELPER, *guard.SHELL_MD, 'echo "x $(shown "$VALUE")" > f "', *inner, '" >> "$GITHUB_STEP_SUMMARY"']
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


def test_issue_520_a_quote_never_closed_refuses():
    assert guard.OPEN_QUOTE_NAME in audit_lines([HELPER, 'echo "x $(shown "$VALUE")" > f "', "a"])
    assert audit_lines(['msg="a', "b"]) == []


@pytest.mark.parametrize("sink, name", [
    ('>> "$GITHUB_STEP_SUMMARY"', "VALUE"),
    ('>> "$GITHUB_OUTPUT"', "<env line start>"),
])
def test_issue_520_an_escaped_quote_in_an_ansi_c_string_over_lines_keeps_the_joined_reading(sink, name):
    # `$'a\'` stays open in bash; the joined text read `'a\'` as closed and
    # took the next line's redirect for quoted text.
    lines = [HELPER, *guard.SHELL_MD, "echo \"$(shown \"$VALUE\")\" > f $'a\\'", "' " + sink]
    assert name in audit_lines(lines)


@pytest.mark.parametrize("lines, name", [
    ([": $'a\\'", "'; echo \"$VALUE\" >&2"], "VALUE"),
    ([": $'a\\'", "'; printf '%s\\n' \"$VALUE\" > f $'a\\'", "' >> \"$GITHUB_ENV\""], "<env line start>"),
    ([": $'a\\'", "'; echo x\"$V\" > f $'a\\'", "' >> \"$GITHUB_ENV\""], "V"),
    ([HELPER, *guard.SHELL_MD, ": $'a\\'", "'; printf '%s\\n' \"$(shown \"$VALUE\")\" > f $'a\\'",
      "' 1>> \"$GITHUB_STEP_SUMMARY\""], "VALUE"),
])
def test_issue_520_a_print_after_an_escaped_quote_in_an_ansi_c_string_is_read(lines, name):
    # `: $'a\'`, then `'; echo "$V" >&2`: the print stands after the
    # `$'...'` string closes, though the joined text read `'a\'` as closed
    # and the print as quoted text.
    assert name in audit_lines(lines)


@pytest.mark.parametrize("lines, name", [
    ([': "$(true', ')"; echo x"$V" > f "$(true', ')" >> "$GITHUB_OUTPUT"'], "V"),
    ([': "`true', '`"; echo x"$V" > f "`true', '`" >> "$GITHUB_OUTPUT"'], "V"),
    ([': "$(true', ')"; echo "x $VALUE" > f "$(true', ')" >> "$GITHUB_PATH"'], "VALUE"),
    ([': "$(true', ')"; echo "x $VALUE" >&2'], "VALUE"),
])
def test_issue_520_a_print_after_a_substitution_closing_on_its_line_is_read(lines, name):
    # The line starts inside `$(` or a backtick; bash runs the print after
    # its close, though the line read alone opens a quote at the `"`.
    assert name in audit_lines(lines)


def test_issue_520_a_print_free_ansi_c_string_over_lines_reads_its_prints_only():
    assert audit_lines([": $'a\\'", "'; echo x >&2"]) == []


def test_issue_520_ansi_escapes_blanked_keeps_the_length_and_other_quotes():
    assert guard.ansi_escapes_blanked("x $'a\\'\n' >> f") == "x $'a\\_\n' >> f"
    assert guard.ansi_escapes_blanked("x 'a\\' \"b\\'\"") == "x 'a\\' \"b\\'\""


@pytest.mark.parametrize("lines", [
    ["f=out.txt", "eval 'f=/dev/stderr'", STDERR_BY_NAME],
    ["f=out.txt", "eval f=/dev/stderr", STDERR_BY_NAME],
    ["f=out.txt", "command eval 'f=/dev/stderr'", STDERR_BY_NAME],
    ["f=out.txt", "fn() { builtin eval f=/dev/stderr; }; fn", STDERR_BY_NAME],
    ["eval RUNNER_TEMP=/", STDERR_BELOW_RUNNER_TEMP],
    ["f=out.txt", 'declare -g "f=/dev/stderr"', STDERR_BY_NAME],
    ["f=out.txt", 'fn() { export -- f=/dev/stderr; }; fn', STDERR_BY_NAME],
    ["f=out.txt", "trap 'f=/dev/stderr' DEBUG", STDERR_BY_NAME],
    ["trap 'RUNNER_TEMP=/' DEBUG", STDERR_BELOW_RUNNER_TEMP],
    ["trap 'unset RUNNER_TEMP' DEBUG", STDERR_BELOW_RUNNER_TEMP],
    ["${x}unset RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ["u=unset; $u RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ["$(echo unset) RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ["`echo unset` RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ["$'\\x75nset' RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ["unse${x}t RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ["shopt -s expand_aliases; alias u=unset", "u RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
])
def test_issue_520_r1_an_assignment_or_binder_the_guard_could_not_name_voids_the_target_trust(lines):
    assert "VALUE" in audit_lines(lines)


def test_issue_520_r1_a_quoted_declare_assignment_voids_the_constant_rule():
    assert "x" in audit_lines(["x=lit", 'declare -g "x=$VALUE"', 'echo "k=$x" >> "$GITHUB_OUTPUT"'])


@pytest.mark.parametrize("lines", [
    ["trap 'rm -f \"$f\"' EXIT", STDERR_BELOW_RUNNER_TEMP.replace("dev/stderr", "out")],
    ["if [[ -z \"$a\" || \"$b\" == x ]]; then :; fi", STDERR_BELOW_RUNNER_TEMP.replace("dev/stderr", "out")],
    ["case \"$a\" in", "  x) : ;;", "esac", STDERR_BELOW_RUNNER_TEMP.replace("dev/stderr", "out")],
])
def test_issue_520_r1_a_literal_trap_test_or_case_keeps_the_target_trust(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("extra", ['declare -g "install_dir=$1"\n', 'fn() { export -- install_dir="$1"; }; fn x\n'])
def test_issue_520_r1_a_hidden_install_dir_binding_voids_the_setup_vale_pin(tmp_path, extra):
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_PATH_LINE, extra + SETUP_VALE_PATH_LINE)
    findings, _ = guard.audit(root)
    assert (SETUP_VALE, "install_dir") in [(f["path"], f["message"].split("`")[1]) for f in findings]


@pytest.mark.parametrize("use", ['echo "k=$x" >> "$GITHUB_ENV"', 'echo "a $x"'])
def test_issue_520_r1_an_array_literal_over_lines_holding_a_value_is_no_constant(use):
    assert "x" in audit_lines(["x=(", '"$VALUE"', ")", use])
    assert "x" not in audit_lines(["x=(", "a b", ")", use])


@pytest.mark.parametrize("lines", [
    ['( echo "x $(shown "$VALUE")"', 'true ) >> "$GITHUB_STEP_SUMMARY"'],
    ['(', 'echo "x $(shown "$VALUE")"; true ) 1>> "$GITHUB_STEP_SUMMARY"'],
])
def test_issue_520_r1_a_subshell_over_lines_into_the_summary_is_a_summary_group(lines):
    assert audit_lines([HELPER, *guard.SHELL_MD, *lines]) != []


def test_issue_520_r1_a_subshell_over_lines_into_an_env_file_is_read_by_the_line_start_rule():
    lines = [HELPER, '( echo "$(shown "$VALUE")"', 'true ) >> "$GITHUB_OUTPUT"']
    assert "<env line start>" in audit_lines(lines)


@pytest.mark.parametrize("extra", ['work="$1"\n', 'RUNNER_TEMP="$1"\n', 'version="$1"\n'])
def test_issue_520_r1_a_name_the_install_dir_origin_reads_rebound_voids_both_entries(tmp_path, extra):
    root = copy_with(tmp_path, SETUP_VALE, SETUP_VALE_ORIGIN, extra + SETUP_VALE_ORIGIN)
    findings, _ = guard.audit(root)
    named = [(f["path"], f["message"].split("`")[1]) for f in findings]
    assert (SETUP_VALE, "install_dir") in named and (SETUP_VALE, guard.ENV_LEADING) in named


# --- #520 R2: one reading of a statement over the lines it leaves open ------------


@pytest.mark.parametrize("lines", [
    ["f=out.txt", ': "', '"; eval f=/dev/stderr', STDERR_BY_NAME],
    [': "', '"; unset RUNNER_TEMP', STDERR_BELOW_RUNNER_TEMP],
    ["f=out.txt", ': "', "\"; trap 'f=/dev/stderr' DEBUG", STDERR_BY_NAME],
    ["f=out.txt", ': "', '"; declare -g "f=/dev/stderr"', STDERR_BY_NAME],
    ["f=out.txt", ': "', '"; export -- f=/dev/stderr', STDERR_BY_NAME],
    ["f=out.txt", ': "', '"; printf -v f /dev/stderr', STDERR_BY_NAME],
    [': "', '"; shopt -s expand_aliases; alias u=unset', "u RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    ["trap 'x=1", "unset RUNNER_TEMP' DEBUG", ":", STDERR_BELOW_RUNNER_TEMP],
    ['x1="a', '"; unset RUNNER_TEMP', STDERR_BELOW_RUNNER_TEMP],
    [": $'a\\'", "'; unset RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP],
    [': "$(true', ')"; unset RUNNER_TEMP', STDERR_BELOW_RUNNER_TEMP],
    [': "$(cat <<EOF', "EOF", ')"; unset RUNNER_TEMP', STDERR_BELOW_RUNNER_TEMP],
    [': "', "cat <<EOF", "EOF", '"; unset RUNNER_TEMP', STDERR_BELOW_RUNNER_TEMP],
])
def test_issue_520_r2_a_binding_on_a_line_that_starts_inside_a_quote_voids_the_target_trust(lines):
    assert "VALUE" in audit_lines(lines)


def test_issue_520_a_trap_assignment_on_the_line_after_its_quote_opens_keeps_voiding_the_target_trust():
    # A regression pin, not an R2 form: refused before R2 already (the trap's
    # code is read where the quote closes), so it shows nothing R2 changed.
    assert "VALUE" in audit_lines(["f=out.txt", "trap 'true", "f=/dev/stderr' DEBUG", ":", STDERR_BY_NAME])


@pytest.mark.parametrize("opener, closer", [(": '", "'"), (': "', '"'), (': "$(true', ')"'), (": $'a\\'", "'")])
def test_issue_520_r2_a_binding_on_a_line_that_starts_inside_a_quote_voids_the_constant_rule(opener, closer):
    lines = ["x=lit", opener, closer + '; declare -g "x=$VALUE"', 'echo "k=$x" >> "$GITHUB_OUTPUT"']
    assert "x" in audit_lines(lines)


@pytest.mark.parametrize("opener, closer", [(': "', '"'), (": $'a\\'", "'")])
def test_issue_520_r2_an_exec_redirect_on_a_line_that_starts_inside_a_quote_writes_the_summary(opener, closer):
    lines = [HELPER, *guard.SHELL_MD, opener, closer + '; exec 1>> "$GITHUB_STEP_SUMMARY"', 'echo "x $(shown "$VALUE")"']
    assert audit_lines(lines) != []


@pytest.mark.parametrize("opener, closer", [('msg="', '"'), ("msg='", "'"), ("msg=`", "`")])
def test_issue_520_r2_a_mask_on_a_line_inside_a_quote_covers_nothing(opener, closer):
    assert "x" in audit_lines([HELPER, 'x="$VALUE"', opener, 'x=$(shown "$x")', closer, 'echo "x $x"'])


def test_issue_520_r2_a_statement_left_open_over_too_many_lines_refuses():
    lines = [': "', *["a"] * (guard.JOINED_LINES + 5), '"', "echo ok"]
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ['msg="a', 'b"', 'echo "x $msg"'],
    ["x=$(", "  date", ")", 'echo "x" > "$RUNNER_TEMP/out"'],
    ["y=$(cat <<'EOF'", "hello", "EOF", ")", 'echo "$y" > "$RUNNER_TEMP/out"'],
    ["trap 'rm -f \"$f\"", "true' EXIT", STDERR_BELOW_RUNNER_TEMP.replace("dev/stderr", "out")],
])
def test_issue_520_r2_a_statement_over_lines_without_a_binding_keeps_its_reading(lines):
    assert audit_lines(lines) == []


def test_issue_520_r2_quote_joined_reads_a_statement_as_one_unit():
    lines = [': "', '"; eval f=/dev/stderr', "echo ok"]
    token = guard.QUOTE_JOINS.set(True)
    try:
        units = guard.logical_lines(lines)
    finally:
        guard.QUOTE_JOINS.reset(token)
    assert [(u.index, u.text) for u in units] == [(0, ': ";"; eval f=/dev/stderr'), (2, "echo ok")]


# --- #520 R2: `eval --` and an eval nested beyond EVAL_DEPTH --------------------


def nested_eval(depth: int, code: str) -> str:
    """`code` run through `depth` evals, each quoting the next one's text."""
    for _ in range(depth):
        code = 'eval "' + code.replace("\\", "\\\\").replace('"', '\\"') + '"'
    return code


@pytest.mark.parametrize("binding", [
    "eval -- f=/dev/stderr",
    "builtin eval -- 'f=/dev/stderr'",
    "command eval -- \"f=/dev/stderr\"",
    "eval 'eval \"eval \\\"eval f=/dev/stderr\\\"\"'",
    nested_eval(guard.EVAL_DEPTH + 1, "f=/dev/stderr"),
    nested_eval(guard.EVAL_DEPTH + 3, "true"),
])
def test_issue_520_r2_eval_dashes_and_nesting_beyond_the_depth_void_the_target_trust(binding):
    assert "VALUE" in audit_lines(["f=out.txt", binding, STDERR_BY_NAME])


def test_issue_520_r2_an_eval_within_the_depth_keeps_the_target_trust():
    assert audit_lines(["f=out.txt", nested_eval(guard.EVAL_DEPTH - 1, "g=1"), STDERR_BY_NAME]) == []


# --- #520 R2: a binder the guard can't name voids the constant rule ------------


@pytest.mark.parametrize("binding", [
    ['n=x; declare -g "$n=$VALUE"'],
    ['n=x; printf -v "$n" %s "$VALUE"'],
    ['e=declare; $e -g x="$VALUE"'],
    ["shopt -s expand_aliases; alias d=declare", 'd -g x="$VALUE"'],
    ['set -- x="$VALUE"; export "$1"'],
    ["trap \"$cmd\" DEBUG"],
])
@pytest.mark.parametrize("use", ['echo "k=$x" >> "$GITHUB_OUTPUT"', 'echo "a $x"', 'eval "echo $x"'])
def test_issue_520_r2_a_binding_named_at_run_time_voids_the_constant_rule(binding, use):
    assert audit_lines(["x=lit", *binding, use]) != []


def test_issue_520_r2_a_binding_named_at_run_time_voids_a_constant_into_the_summary():
    lines = ["x=lit", 'n=x; declare -g "$n=$VALUE"', 'echo "a $x" >> "$GITHUB_STEP_SUMMARY"']
    assert "x" in audit_lines(lines)


def test_issue_520_r2_an_eval_of_constants_keeps_the_constant_rule():
    assert audit_lines(["x=lit", 'LIT=abc; eval "echo $LIT"', 'echo "k=$x" >> "$GITHUB_OUTPUT"']) == []


# --- #520 R2: command words after options and redirects, `alias $c` -------------


@pytest.mark.parametrize("lines", [
    ["u=unset; time -p $u RUNNER_TEMP"],
    ["u=unset; command -p $u RUNNER_TEMP"],
    ["u=unset; {fd}</dev/null $u RUNNER_TEMP"],
    ["u=unset; {fd}< /dev/null $u RUNNER_TEMP"],
    ["u=unset; <&- $u RUNNER_TEMP"],
    ["u=unset; 0<&- $u RUNNER_TEMP"],
    ["shopt -s expand_aliases; c=u=unset; alias $c", "u RUNNER_TEMP"],
    ["shopt -s expand_aliases; c=u=unset; alias ${c}", "u RUNNER_TEMP"],
])
def test_issue_520_r2_a_command_word_after_an_option_or_a_redirect_voids_the_target_trust(lines):
    assert "VALUE" in audit_lines([*lines, STDERR_BELOW_RUNNER_TEMP])


@pytest.mark.parametrize("line", ["time -p true", "command -p true", "exec 3</dev/null", "{fd}</dev/null true", "alias"])
def test_issue_520_r2_a_literal_command_after_an_option_or_a_redirect_keeps_the_target_trust(line):
    assert audit_lines([line, STDERR_BELOW_RUNNER_TEMP.replace("dev/stderr", "out")]) == []


# --- #520 R2: a comment's `)` in an array literal over lines --------------------


@pytest.mark.parametrize("element", ['"$VALUE"', '[0]="$VALUE"'])
def test_issue_520_r2_a_parenthesis_in_a_comment_does_not_close_an_array_literal(element):
    units = guard.logical_lines(["x=(", "# c )", element, ")"])
    assert guard.open_assignments(units) == {0}
    assert "x" in audit_lines(["x=(", "# c )", element, ")", 'echo "a $x" >> "$GITHUB_OUTPUT"'])


# --- #520 R3: a heredoc opener's line that opens a context after the `<<` -------


@pytest.mark.parametrize("opener, closer", [
    ('"', '"'), ("'", "'"), ("$'", "'"), ("$(", ")"), ('"${zz:-', '}"'), ("`", "`"),
])
@pytest.mark.parametrize("command", ["cat", "python3 -"])
def test_issue_520_r3_a_context_opened_after_a_heredoc_opener_is_refused(opener, closer, command):
    lines = [f"{command} <<EOF > /dev/null; : {opener}", f"{closer}; unset RUNNER_TEMP", "EOF",
             STDERR_BELOW_RUNNER_TEMP]
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


def test_issue_520_r3_an_ansi_c_string_ending_in_an_escaped_backslash_after_a_heredoc_opener_is_refused():
    # `$'\\` stays open over the line end, its `\\` no line continuation:
    # bash reads `EOF` as the string's text and the heredoc after `'; ...`.
    lines = ["cat <<EOF > /dev/null; : $'\\\\", "EOF", "'; unset RUNNER_TEMP", "zz", "EOF", STDERR_BELOW_RUNNER_TEMP]
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("binding, use", [
    ("eval f=/dev/stderr", STDERR_BY_NAME),
    ('declare -g "f=/dev/stderr"', STDERR_BY_NAME),
    ("printf -v f /dev/stderr", STDERR_BY_NAME),
    ("trap 'f=/dev/stderr' DEBUG", STDERR_BY_NAME),
    ('exec 1>> "$GITHUB_STEP_SUMMARY"', 'echo "x $(shown "$VALUE")"'),
])
def test_issue_520_r3_a_binding_in_the_quote_after_a_heredoc_opener_is_refused(binding, use):
    lines = ["f=out.txt", 'cat <<EOF > /dev/null; : "', f'"; {binding}', "EOF", use]
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


def test_issue_520_r3_a_context_opened_after_a_heredoc_opener_on_a_quote_joined_line_is_refused():
    lines = [': "', '"; cat <<EOF > /dev/null; : "', '"; unset RUNNER_TEMP', "EOF", STDERR_BELOW_RUNNER_TEMP]
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["x=$(cat <<EOF", "a", "EOF", ")", 'echo "$x" > /dev/null'],
    ['x="$(cat <<EOF', "a", "EOF", ')"', 'echo "$x" > /dev/null'],
    ["cat <<'EOF' > /dev/null; : \"a\"", "a", "EOF"],
    ['cat <<EOF > /dev/null # "', "a", "EOF"],
])
def test_issue_520_r3_a_heredoc_opened_inside_a_context_or_closing_its_own_reads_as_before(lines):
    assert audit_lines(lines) == []


# --- #520 R3: a `<<` the guard takes for an opener that bash reads as text -------


@pytest.mark.parametrize("first", [
    'echo "use <<true" > /dev/null',
    "echo 'use <<true' > /dev/null",
    "echo $'use <<true' > /dev/null",
    "echo ok > /dev/null # <<true",
    ": ${zz:-<<true} > /dev/null",
    ": $(( 1<<true )) > /dev/null",
    'echo "a \\',
])
@pytest.mark.parametrize("hidden, use, name", [
    ('echo "$VALUE"', None, "VALUE"),
    ('echo "k=$VALUE" >> "$GITHUB_OUTPUT"', None, "VALUE"),
    ('echo "$VALUE" >> "$GITHUB_STEP_SUMMARY"', None, "VALUE"),
    ("unset RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP, "VALUE"),
])
def test_issue_520_r3_the_lines_after_a_quoted_commented_or_arithmetic_heredoc_opener_are_read(first, hidden, use, name):
    lines = [first, *(['<<true" > /dev/null'] if first.endswith("\\") else []), hidden, "true", *([use] if use else [])]
    assert name in audit_lines(lines)


def test_issue_520_r3_a_quoted_heredoc_opener_in_a_quote_joined_statement_is_read_as_text():
    lines = [": $(: '$(cat <<EOF", "EOF", ")", "'); unset RUNNER_TEMP", STDERR_BELOW_RUNNER_TEMP]
    assert "VALUE" in audit_lines(lines)


def test_issue_520_r3_a_multi_line_env_entry_opened_in_quotes_reads_its_value_lines():
    # `echo "uploaded<<EOF"` opens no heredoc: the value line after it is an
    # env-file line whose masked value starts it -- a value can be the
    # delimiter (refused although harmless, see the module docstring).
    lines = [HELPER, "{", '  echo "uploaded<<EOF"', '  printf \'%s\\n\' "$(shown "$VALUE")"', '} >> "$GITHUB_OUTPUT"']
    assert guard.ENV_LEADING in audit_lines(lines)


@pytest.mark.parametrize("line", ["cat <<EOF > /dev/null", 'x="$(cat <<EOF)"', "x=`cat <<EOF`", "cat <<'EOF' # a"])
def test_issue_520_r3_a_heredoc_opener_outside_quotes_is_not_a_stray_one(line):
    assert not guard.stray_heredoc_opener(line)


@pytest.mark.parametrize("line", ['echo "a<<EOF"', ": $(( 1<<b ))", "echo ok # <<EOF", ": ${x:-<<EOF}"])
def test_issue_520_r3_a_heredoc_opener_in_text_is_a_stray_one(line):
    assert guard.stray_heredoc_opener(line)


def test_issue_520_r3_a_closed_arithmetic_before_a_heredoc_opener_keeps_it():
    assert not guard.stray_heredoc_opener("(( n++ )); cat <<EOF")


# --- #520 R3: an `exec` redirect or a summary write in an eval's or trap's code ---


SUMMARY_EXEC = 'exec 1>> "$GITHUB_STEP_SUMMARY"'
MASKED_LOG_PRINT = 'echo "x $(shown "$VALUE")"'


@pytest.mark.parametrize("lines", [
    [f"eval '{SUMMARY_EXEC}'"],
    [f"eval -- '{SUMMARY_EXEC}'"],
    [f"eval 'true; {SUMMARY_EXEC}'"],
    ['eval "exec 1>> \\"\\$GITHUB_STEP_SUMMARY\\""'],
    [f"eval \"eval '{SUMMARY_EXEC}'\""],
    [f"trap '{SUMMARY_EXEC}' DEBUG", ":"],
    [f"trap -- '{SUMMARY_EXEC}' DEBUG", ":"],
    ["eval ': \"", f"\"; {SUMMARY_EXEC}'"],
    [f"e=eval; $e '{SUMMARY_EXEC}'"],
    [f"$(echo eval) '{SUMMARY_EXEC}'"],
    [f"e=eval; $e \"eval '{SUMMARY_EXEC}'\""],
    ["eval 'exec 3>> \"$GITHUB_STEP_SUMMARY\"'"],
])
def test_issue_520_r3_an_exec_redirect_to_the_summary_in_eval_or_trap_code_is_refused(lines):
    assert guard.OUTPUT_NAME in audit_lines([HELPER, *lines, MASKED_LOG_PRINT])


def test_issue_520_r3_a_summary_write_in_trap_code_is_read():
    assert "VALUE" in audit_lines(["trap 'echo \"$VALUE\" >> \"$GITHUB_STEP_SUMMARY\"' EXIT"])


@pytest.mark.parametrize("line", [
    "trap 'echo done >> \"$GITHUB_STEP_SUMMARY\"' EXIT",
    "eval 'echo done >> \"$GITHUB_STEP_SUMMARY\"'",
    "trap 'rm -f x' EXIT",
])
def test_issue_520_r3_a_literal_summary_write_in_eval_or_trap_code_passes(line):
    assert audit_lines([line]) == []


@pytest.mark.parametrize("word, code", [
    ("'exec 1>> \"$GITHUB_STEP_SUMMARY\"'", 'exec 1>> "$GITHUB_STEP_SUMMARY"'),
    ('"a \\"b\\" \\$c \\\\ \\d"', 'a "b" $c \\ \\d'),
    ("$'a\\'b'", "a\\'b"),
    ("x\\ y", "x y"),
])
def test_issue_520_r3_word_value_removes_quotes_as_bash_does(word, code):
    assert guard.word_value(word) == code


# --- #520 R3: `BASH_ALIASES` is an alias definition -------------------------------


@pytest.mark.parametrize("lines, use", [
    (["shopt -s expand_aliases; BASH_ALIASES[u]=unset", "u RUNNER_TEMP"], STDERR_BELOW_RUNNER_TEMP),
    (["shopt -s expand_aliases; BASH_ALIASES+=([u]=unset)", "u RUNNER_TEMP"], STDERR_BELOW_RUNNER_TEMP),
    (["shopt -s expand_aliases; declare -A BASH_ALIASES=([u]=unset)", "u RUNNER_TEMP"], STDERR_BELOW_RUNNER_TEMP),
    (["shopt -s expand_aliases; read -r 'BASH_ALIASES[u]' <<< unset", "u RUNNER_TEMP"], STDERR_BELOW_RUNNER_TEMP),
    (["f=out.txt", "shopt -s expand_aliases; BASH_ALIASES[e]=eval", "e f=/dev/stderr"], STDERR_BY_NAME),
])
def test_issue_520_r3_a_bash_aliases_element_voids_the_target_trust(lines, use):
    assert "VALUE" in audit_lines([*lines, use])


@pytest.mark.parametrize("definition", ["BASH_ALIASES[d]=declare", "BASH_ALIASES+=([d]=declare)"])
def test_issue_520_r3_a_bash_aliases_element_voids_the_constant_rule(definition):
    lines = ["x=lit", f"shopt -s expand_aliases; {definition}", 'd -g x="$VALUE"', 'echo "k=$x" >> "$GITHUB_OUTPUT"']
    assert "x" in audit_lines(lines)


def test_issue_520_r3_a_bash_aliases_element_named_shown_voids_the_mask():
    lines = [HELPER, "shopt -s expand_aliases; BASH_ALIASES[shown]=echo", MASKED_LOG_PRINT]
    assert "VALUE" in audit_lines(lines)


# --- #523 F1: an arithmetic opened after a heredoc opener and left open ---------


@pytest.mark.parametrize("lines", [
    ["cat <<EOF >/dev/null; (( 1 +", '0 )); echo "x $VALUE"', "EOF"],
    ["cat <<EOF >/dev/null; for (( i=0;", 'i<1; i++ )); do echo "x $VALUE"; done', "EOF"],
    ["cat <<EOF >/dev/null; (( 1 +", '0 )); echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"', "EOF"],
    ["cat <<EOF >/dev/null; : $[ 1 +", '0 ]; echo "x $VALUE"', "EOF"],
    ["cat <<EOF >/dev/null;((1+", '0)); echo "x $VALUE"', "EOF"],
    ["cat <<'EOF' >/dev/null; (( 1 +", '0 )); echo "x $VALUE"', "EOF"],
    ["cat <<-EOF >/dev/null; (( 1 +", '0 )); echo "x $VALUE"', "EOF"],
])
def test_issue_523_an_arithmetic_opened_after_a_heredoc_opener_is_refused(lines):
    # bash reads the arithmetic on over the line end and the heredoc only
    # after it closes: the `echo` runs, while the guard read it as the
    # heredoc's text.
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["cat <<EOF >/dev/null; (( 1 + 0 ))", "x $VALUE", "EOF"],
    ["(( 1 )) && cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ['cat <<EOF >/dev/null; : "(( 1 +"', "x $VALUE", "EOF"],
    ["cat <<EOF >/dev/null # (( 1 +", "x $VALUE", "EOF"],
    ["cat <<EOF >/dev/null; : $[ 1 + 0 ]", "x $VALUE", "EOF"],
    ["cat <<EOF >/dev/null", "(( 1 +", "EOF"],
])
def test_issue_523_a_heredoc_opener_with_a_closed_or_quoted_arithmetic_reads_as_before(lines):
    assert audit_lines(lines) == []


# --- #523 F3: a `<<` inside an arithmetic a line before left open ---------------


HIDDEN_PRINT = ['echo "x $VALUE"', "true"]


@pytest.mark.parametrize("opened", [
    ["(( 1 +", "1<<true )) > /dev/null"],
    ["(( 1 +", "1<<true )) > /dev/null || :"],
    [": $(( 1 +", "1<<true )) > /dev/null"],
    ["(( 1 +", "1 +", "1<<true )) > /dev/null"],
    ["for (( i=0;", "i<1<<true; i++ )); do :; done > /dev/null"],
    [": $[ 1 +", "1<<true ] > /dev/null"],
    ["if (( 1 +", "1<<true )); then :; fi > /dev/null"],
    ["(( (1 +", "1)<<true )) > /dev/null"],
])
def test_issue_523_a_shift_in_an_arithmetic_a_line_before_left_open_is_refused(opened):
    # bash reads `1<<true` as a shift and `echo` as a statement; the guard
    # read the line on its own, as a heredoc opener up to `true`.
    assert guard.OPEN_QUOTE_NAME in audit_lines([*opened, *HIDDEN_PRINT])


@pytest.mark.parametrize("lines", [
    [HELPER, "(( n = 1 +", "2 ))", MASKED_LOG_PRINT],
    ["(( n = 1 +", "2 ))", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    # The shape of reusable-shellcheck.yaml's jq program: a `((` in a
    # single-quoted string over lines is no arithmetic.
    ["jq -n '", "[1] | select((.[0] // 3) >= 1)", "| length", "' > /dev/null", "cat <<EOF >/dev/null", "x $VALUE",
     "EOF"],
    ['echo "(( 1 +" > /dev/null', "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["# (( 1 +", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["((echo a) ) > /dev/null", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
])
def test_issue_523_an_arithmetic_over_lines_or_in_text_keeps_the_heredoc_after_it(lines):
    assert audit_lines(lines) == []


def test_issue_523_heredoc_in_carried_arithmetic_names_the_line_with_the_shift():
    units = guard.logical_lines(["(( 1 +", "1<<true ))", *HIDDEN_PRINT])
    assert guard.heredoc_in_carried_arithmetic(units) == [1]


# --- #523 F4a, F4c: a `<<` inside `$[ ]` or after an escaping backslash ----------


@pytest.mark.parametrize("first", [
    ": $[ 1<<true ] > /dev/null",
    ": $[1<<true] > /dev/null",
    ": $(: $[ 1<<true ]) > /dev/null",
    ": $[ a[0]+1<<true ] > /dev/null",
    ": \\<<true > /dev/null || :",
    ": \\<<true > /dev/null",
    ": \\\\\\<<true > /dev/null || :",
    ": \\<<-true > /dev/null || :",
    ": \\<<'true' > /dev/null || :",
    ": x\\<<true > /dev/null || :",
])
def test_issue_523_the_lines_after_an_arithmetic_or_escaped_heredoc_opener_are_read(first):
    # `$[` is arithmetic and `\<` a literal `<` (`<true` a redirect from a
    # file): bash opens no heredoc, and the `echo` prints the raw value.
    assert "VALUE" in audit_lines([first, *HIDDEN_PRINT])


@pytest.mark.parametrize("lines", [
    ["cat \\\\<<true > /dev/null", "x $VALUE", "true"],
    ["cat <<\\EOF > /dev/null", "x $VALUE", "EOF"],
    ["python3 - <<\\PY > /dev/null", "print(1)", "PY"],
    [": $[ 1 ]; cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["echo '$[' > /dev/null; cat <<EOF >/dev/null", "x $VALUE", "EOF"],
])
def test_issue_523_a_real_heredoc_beside_an_escape_or_a_closed_arithmetic_reads_as_before(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("line", [": $[ 1<<b ]", ": \\<<b", ": \\\\\\<<b", ": x\\<<b"])
def test_issue_523_an_arithmetic_or_escaped_heredoc_opener_is_stray_only_in_the_extended_reading(line):
    # The readings before #523 are unchanged; STRAY_EXTENDED reads it as text.
    assert not guard.stray_heredoc_opener(line)
    token = guard.STRAY_EXTENDED.set(True)
    try:
        assert guard.stray_heredoc_opener(line)
    finally:
        guard.STRAY_EXTENDED.reset(token)


@pytest.mark.parametrize("line", ["cat \\\\<<EOF", "cat <<\\EOF", ": $[ 1 ]; cat <<EOF", "(( n++ )); cat <<EOF"])
def test_issue_523_a_real_heredoc_opener_is_not_stray_in_the_extended_reading(line):
    token = guard.STRAY_EXTENDED.set(True)
    try:
        assert not guard.stray_heredoc_opener(line)
    finally:
        guard.STRAY_EXTENDED.reset(token)


# --- #523 F5: a run-time command word with a backtick or `${` left open ----------


@pytest.mark.parametrize("lines", [
    ["e=eval", "$e exec 1\\>\\> \\$GITHUB_STEP_SUMMARY `", "`"],
    ["e=eval", "$e exec 1\\>\\> \\$GITHUB_STEP_SUMMARY ${x:-", "}"],
    ["e=eval", "${e} exec 1\\>\\> \\$GITHUB_STEP_SUMMARY `", "`"],
    ["$(echo eval) exec 1\\>\\> \\$GITHUB_STEP_SUMMARY `", "`"],
])
def test_issue_523_a_run_time_command_word_naming_the_summary_with_a_context_left_open_is_refused(lines):
    assert guard.OUTPUT_NAME in audit_lines([HELPER, *lines, MASKED_LOG_PRINT])


@pytest.mark.parametrize("lines", [
    ['echo "a', 'b" >> "$GITHUB_STEP_SUMMARY"'],
    ['echo "a', '## b" >> "$GITHUB_STEP_SUMMARY"'],
    ["cat <<EOF >> \"$GITHUB_STEP_SUMMARY\"", "## a", "EOF"],
])
def test_issue_523_the_rest_of_a_quote_naming_the_summary_still_reads_as_before(lines):
    assert audit_lines(lines) == []


# --- #523 F2, F4d: a `<<` in a quote inside a backtick, or in a backtick closed on its line


@pytest.mark.parametrize("first", [
    ': `echo "<<true"` > /dev/null',
    ': "`echo "<<true"`" > /dev/null',
    ": `echo '<<true'` > /dev/null",
    ': `echo ${x:-<<true}` > /dev/null',
    ": `echo $'<<true'` > /dev/null",
    ': `echo "<<true"` > /dev/null || :',
    ': $(echo `echo "<<true"`) > /dev/null',
    ': `cat <<true` > /dev/null',
    ': "`cat <<true`" > /dev/null',
    ': $(echo `cat <<true`) > /dev/null',
    ': `cat <<-true` > /dev/null',
    ": `cat <<'true'` > /dev/null",
    ': `echo \\"<<true\\"` > /dev/null',
    ': `cat <<true` `:` > /dev/null',
])
def test_issue_523_the_lines_after_a_heredoc_opener_in_a_backtick_are_read(first):
    # A quote inside the backtick makes the `<<` text; a heredoc inside a
    # backtick closed on the line ends at the backtick's end. Either way bash
    # reads the `echo` as a statement and prints the raw value.
    assert "VALUE" in audit_lines([first, *HIDDEN_PRINT])


def test_issue_523_a_heredoc_opener_in_a_backtick_hides_no_summary_write():
    lines = [': `echo "<<true"` > /dev/null', 'echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"', "true"]
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    [": `echo a` ; cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["echo '`' ; cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["echo \\` ; cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["cat <<'EOF' >/dev/null", "`x`", "EOF", "echo ok"],
    ["cat <<EOF >/dev/null ; : `date`", "x $VALUE", "EOF"],
])
def test_issue_523_a_heredoc_beside_a_closed_backtick_reads_as_before(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("line", [': `echo "<<b"`', ": `cat <<b`", ': "`cat <<b`"', ": `echo '<<b'`"])
def test_issue_523_a_heredoc_opener_in_a_backtick_is_stray_only_in_the_nested_reading(line):
    # The readings before are unchanged, STRAY_EXTENDED's too; STRAY_NESTED
    # reads it as text.
    tokens = guard.STRAY_EXTENDED.set(True), guard.STRAY_NESTED.set(False)
    try:
        assert not guard.stray_heredoc_opener(line)
        guard.STRAY_NESTED.set(True)
        assert guard.stray_heredoc_opener(line)
    finally:
        guard.STRAY_NESTED.reset(tokens[1])
        guard.STRAY_EXTENDED.reset(tokens[0])


@pytest.mark.parametrize("line", ["x=`cat <<EOF", ": `date`; cat <<EOF", "echo '`'; cat <<EOF", "cat <<EOF; : `date`"])
def test_issue_523_a_heredoc_opener_outside_a_closed_backtick_is_not_stray_in_the_nested_reading(line):
    # A backtick left open over the line end holds the heredoc, as before.
    tokens = guard.STRAY_EXTENDED.set(True), guard.STRAY_NESTED.set(True)
    try:
        assert not guard.stray_heredoc_opener(line)
    finally:
        guard.STRAY_NESTED.reset(tokens[1])
        guard.STRAY_EXTENDED.reset(tokens[0])


# --- #523 F4b, F1l: a `<<` in an array subscript --------------------------------


@pytest.mark.parametrize("first", [
    "a[1<<true]=x > /dev/null",
    "a=([1<<true]=x) > /dev/null",
    "a[1<<true]+=x > /dev/null",
    "a+=([1<<true]=x) > /dev/null",
    "a[1<<true]=x : > /dev/null",
    ": ; a[1<<true]=x > /dev/null",
    "true && a[1<<true]=x > /dev/null",
    "x=1 a[1<<true]=x > /dev/null",
    'x="1 2" a[1<<true]=x > /dev/null',
    "a[b[0]+1<<true]=x > /dev/null",
    "a=(1 [1<<true]=x) > /dev/null",
    "a=([1]=1 [2<<true]=x) > /dev/null",
    "if a[1<<true]=x; then :; fi > /dev/null",
    "a[1<<true] > /dev/null || :",
    'a["k"<<true]=x > /dev/null',
    "{ a[1<<true]=x; } > /dev/null",
    "( a[1<<true]=x ) > /dev/null",
    "time a[1<<true]=x > /dev/null",
    ": $(a[1<<true]=x) > /dev/null",
    "a[1<<-true]=x > /dev/null",
    ': "`a[1<<true]=x`" > /dev/null',
])
def test_issue_523_the_lines_after_a_heredoc_opener_in_an_array_subscript_are_read(first):
    # bash reads a name's subscript in a command's first words, and a word
    # starting with `[` in a compound assignment, up to its `]` as one word:
    # no heredoc, and the `echo` prints the raw value.
    assert "VALUE" in audit_lines([first, *HIDDEN_PRINT])


def test_issue_523_a_heredoc_opener_in_an_array_subscript_joined_at_a_backslash_is_read():
    assert "VALUE" in audit_lines(["a[1+\\", "1<<true]=x > /dev/null", *HIDDEN_PRINT])


@pytest.mark.parametrize("lines", [
    ["cat <<EOF >/dev/null; a[1+", '0]=x; echo "x $VALUE"', "EOF"],
    ["cat <<EOF >/dev/null; a=([1+", '0]=x); echo "x $VALUE"', "EOF"],
    ["cat <<EOF >/dev/null; a[1+", '0]=x; echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"', "EOF"],
    ["cat <<EOF >/dev/null; x=1 a[1+", '0]=x; echo "x $VALUE"', "EOF"],
    ["cat <<EOF >/dev/null;a[1+", '0]=x; echo "x $VALUE"', "EOF"],
    ["cat <<EOF >/dev/null; if a[1+", '0]=x; then echo "x $VALUE"; fi', "EOF"],
])
def test_issue_523_an_array_subscript_opened_after_a_heredoc_opener_is_refused(lines):
    # bash reads the subscript on over the line end and the heredoc only
    # after the statement: the `echo` runs.
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("opened", [
    ["a[1+", "1<<true]=x > /dev/null"],
    ["a=([1+", "1<<true]=x) > /dev/null"],
    ["a[1+", "1+", "1<<true]=x > /dev/null"],
    ["a=(1", "[1<<true]=x) > /dev/null"],
    ["a[`echo 1`+", "1<<true]=x > /dev/null"],
])
def test_issue_523_a_heredoc_opener_in_an_array_subscript_a_line_before_left_open_is_refused(opened):
    assert guard.OPEN_QUOTE_NAME in audit_lines([*opened, *HIDDEN_PRINT])


@pytest.mark.parametrize("lines", [
    ["cat<<EOF >/dev/null", "x $VALUE", "EOF"],
    ["a[0]=1; cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ['[ -n "$x" ] || cat <<EOF >/dev/null', "x $VALUE", "EOF"],
    ['[[ -n "$x" ]] || cat <<EOF >/dev/null', "x $VALUE", "EOF"],
    ["a=(1 2); cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["echo x[ <<EOF >/dev/null", "x $VALUE", "EOF"],
    ['echo "a[" ; cat <<EOF >/dev/null', "x $VALUE", "EOF"],
    ["cat <<EOF >/dev/null # a[1+", "x $VALUE", "EOF"],
    ["tr '[:upper:]' '[:lower:]' <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["a=(", "$(cat <<EOF", "hi", "EOF", ")", ")", "echo ok"],
    ["a[$(cat <<EOF", "1", "EOF", ")]=x", "echo ok"],
    ["cat <<EOF >/dev/null; a[0]=1", "x $VALUE", "EOF"],
])
def test_issue_523_a_heredoc_beside_a_closed_or_argument_subscript_reads_as_before(lines):
    # A subscript closed before the `<<`, a `[` in an argument (bash opens
    # the heredoc there), in a quote or a comment: read as before.
    assert audit_lines(lines) == []


def test_issue_523_heredoc_in_carried_subscript_names_the_line_with_the_heredoc_opener():
    units = guard.logical_lines(["a[1+", "1<<true]=x", *HIDDEN_PRINT])
    assert guard.heredoc_in_carried_subscript(units) == [1]


@pytest.mark.parametrize(("text", "subscripts"), [
    ("a[1<<b", ("s[",)),
    ("x=1 a[1", ("s[",)),
    ("a=([1", ("=(", "s[")),
    ("echo a[1", ()),
    ("a[1]=x; b[2", ("s[",)),
    ("a[1] b[2", ()),
    ("2>/dev/null a[1", ("s[",)),
    ("cat <<EOF; a[1", ("s[",)),
    (": `echo 'a`; b[1", ("s[",)),
])
def test_issue_523_nested_walk_reads_subscripts_in_a_command_s_first_words(text, subscripts):
    assert tuple(c for c in guard.nested_walk(text)[0] if c in ("s[", "=(")) == subscripts




# --- #523 runtime: summary lines and quoted `<<` on one line ----------------------


@pytest.mark.parametrize(("lines", "n"), [
    (lambda n: ['echo a >> "$GITHUB_STEP_SUMMARY"'] * n, 2000),
    (lambda n: ['{ echo a; } >> "$GITHUB_STEP_SUMMARY"'] * n, 1000),
    (lambda n: ["{", "echo a", '} >> "$GITHUB_STEP_SUMMARY"'] * n, 500),
])
def test_issue_523_many_summary_lines_are_read_in_linear_time(lines, n):
    # Each summary line read the body's redirected groups again: quadratic,
    # 47 s, 39 s and 87 s for these bodies; 2.4 s, 0.9 s and 2.2 s since
    # they are read once per body.
    import time
    start = time.monotonic()
    assert audit_lines(lines(n), env={}) == []
    assert time.monotonic() - start < 15


@pytest.mark.parametrize(("text", "n"), [
    (lambda n: 'echo "' + "<<a " * n + '"', 4000),
    (lambda n: "echo " + " ".join(['"<<EOF"'] * n), 4000),
])
def test_issue_523_many_quoted_heredoc_operators_on_one_line_are_read_in_linear_time(text, n):
    # Each `<<` read the line from its start for the contexts open before
    # it: quadratic, 27 s and over a minute for these lines on an idle
    # machine (more under load); 1 to 2 s since the contexts are carried
    # from one `<<` to the next, up to 4 s under load. Refused as before:
    # the guard reads more than one `<<` on the line.
    import time
    start = time.monotonic()
    assert audit_lines([text(n)]) == [guard.HEREDOC_OPENER_NAME]
    assert time.monotonic() - start < 15


@pytest.mark.parametrize(("text", "n"), [
    (lambda n: ': `echo "' + "<<a " * n + '"`', 4000),
    (lambda n: ": `cat " + "<<a " * n + "`", 4000),
    (lambda n: "a[" + "1<<b" * n + "1]=x", 4000),
    (lambda n: ": $[ " + "1<<b" * n + "1 ]", 4000),
])
def test_issue_523_many_heredoc_operators_in_a_backtick_subscript_or_arithmetic_are_read_in_linear_time(text, n):
    # Each `<<` walked the line from its start again (`nested_walk`,
    # `arithmetic_walk`), and in a backtick the rest of the line after it:
    # quadratic, 11 s, 30 s, 13 s and 25 s for these lines at 2000 on an
    # idle machine, four times that at 4000; about 1 to 2 s at 4000 since
    # the walks resume from a checkpoint (`walk_prefix`) and a backtick's
    # close is found without a walk (`backtick_closes`). Refused as before:
    # the guard reads more than one `<<` on the line.
    import time
    start = time.monotonic()
    assert audit_lines([text(n)]) == [guard.HEREDOC_OPENER_NAME]
    assert time.monotonic() - start < 15


# --- #523 review: positions the walk didn't know, a backtick over lines -----------


@pytest.mark.parametrize("opened", [
    ["a[1+", "1]=x b[1<<true]=y > /dev/null"],
    ["a=(1", "2) b[1<<true]=y > /dev/null"],
    ["x=$((1 +", "1)) a[1<<true]=y > /dev/null"],
    ["x=$[1 +", "1] a[1<<true]=y > /dev/null"],
    ["case x in x|y) a[1+", "1<<true]=x;; esac > /dev/null"],
])
def test_issue_523_a_subscript_after_a_context_a_line_before_left_open_is_refused(opened):
    # The word a carried context ends may have been an assignment (`a[1+`,
    # then `1]=x`): bash reads `b[1<<true]` as a subscript and `echo` as a
    # statement. The walk can't tell, so it fails closed: refused as
    # `<open quote>`, or, where the line read on its own has the subscript
    # (`1)) a[1<<true]=y`), its `echo` read as the statement it is.
    assert {guard.OPEN_QUOTE_NAME, "VALUE"} & set(audit_lines([*opened, *HIDDEN_PRINT]))


@pytest.mark.parametrize("lines", [
    ["a[1+", "1]=x; cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["x=$((1 +", "1)); cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["a=(1", "2)", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["x=$(echo", "1)", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["a[1+", "1]=x b=1 cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    # A shift in a subscript the line reads on its own, in a subshell or
    # backtick over lines: no heredoc, as the line's own reading has it.
    ["(", "a[1<<2]=3", ")"],
    ["x=`", "a[1<<2]=3", "`"],
])
def test_issue_523_a_heredoc_after_a_context_a_line_before_left_open_reads_as_before(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("first", [
    "case x in x) a[1<<true]=x;; esac > /dev/null",
    "case x in (x) a[1<<true]=x;; esac > /dev/null",
    "case x in y) :;; x) a[1<<true]=x;; esac > /dev/null",
    "time -p -- a[1<<true]=x > /dev/null",
    "time -- a[1<<true]=x > /dev/null",
    "{fd}>/dev/null a[1<<true]=x",
])
def test_issue_523_the_lines_after_a_subscript_in_a_case_arm_after_time_or_a_named_descriptor_are_read(first):
    # A case pattern's `)` starts a command, `--` ends `time`'s options and
    # `{fd}` is the redirect's descriptor: `a[1<<true]` is a subscript to
    # bash, which prints the raw value.
    assert "VALUE" in audit_lines([first, *HIDDEN_PRINT])


def test_issue_523_a_subscript_in_a_case_arm_opened_after_a_heredoc_opener_is_refused():
    lines = ["cat <<'EOF' >/dev/null; case x in x) a[1+", '0]=x; echo "x $VALUE";; esac', "EOF"]
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["case x in x) cat <<EOF >/dev/null", "x $VALUE", "EOF", ";; esac"],
    ["{fd}>/dev/null cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["time -p -- cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["( : ) && cat <<EOF >/dev/null", "x $VALUE", "EOF"],
])
def test_issue_523_a_heredoc_in_a_case_arm_after_time_or_a_descriptor_reads_as_before(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize(("text", "stack", "subscripts"), [
    ("case x in x) a[1", (), ("s[",)),
    ("case x in (x) a[1", (), ("s[",)),
    ("case x in x|y) a[1", (), ("s[",)),
    ("time -p -- a[1", (), ("s[",)),
    ("time -- a[1", (), ("s[",)),
    ("{fd}>f a[1", (), ("s[",)),
    ("{fd}>&- a[1", (), ("s[",)),
    ("2>&- a[1", (), ("s[",)),
    ("cat <&- a[1", (), ()),
    ("x=$(:) a[1", (), ("s[",)),
    ("echo -- a[1", (), ()),
    ("echo $(:) a[1", (), ()),
    ("echo {fd}>f a[1", (), ()),
    ("1]=x b[1", ("s[",), ("s[",)),
    ("2) b[1", ("=(",), ("s[",)),
    ("1)) b[1", ("((",), ("s[",)),
    ("1] b[1", ("$[",), ("s[",)),
    ("1]=x; echo b[1", ("s[",), ()),
])
def test_issue_523_nested_walk_reads_a_case_arm_time_a_descriptor_and_a_carried_word(text, stack, subscripts):
    # A word started before the text (a carried context closed in it) may
    # have been an assignment: the next word may be a command's first.
    assert tuple(c for c in guard.nested_walk(text, stack)[0] if c in ("s[", "=(")) == subscripts


@pytest.mark.parametrize("lines", [
    ["x=`(( 1 +", "1<<true )) || :", 'echo "x $VALUE" >&2', "true", "`"],
    ["x=`: $[ 1 +", "1<<true ]", 'echo "x $VALUE" >&2', "true", "`"],
    ["x=`: $(( 1 +", "1<<true ))", 'echo "x $VALUE" >&2', "true", "`"],
    [': "$((true); (( 1 +', "1<<true )) || :", 'echo "x $VALUE" >&2', "true", ')"'],
])
def test_issue_523_a_shift_in_an_arithmetic_left_open_in_a_backtick_is_refused(lines):
    # bash reads a backtick's text as code: the `((` goes on over the line
    # end and `1<<true` is a shift; so too after a `$((` that is a `$(` and
    # a subshell's `(`.
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["x=`(( 1 +", "1 ))`", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["x=`echo '(( 1 +'`", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ['x="$( (true); echo a)"', "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["x=`(( 1 +", "1 ))", "cat <<EOF", "a", "EOF", "`"],
])
def test_issue_523_a_heredoc_after_an_arithmetic_closed_in_a_backtick_reads_as_before(lines):
    assert audit_lines(lines) == []


def test_issue_523_heredoc_in_carried_arithmetic_reads_an_arithmetic_in_a_backtick():
    units = guard.logical_lines(["x=`(( 1 +", "1<<true ))", "true", "`"])
    assert guard.heredoc_in_carried_arithmetic(units) == [1]


@pytest.mark.parametrize("lines", [
    ["x=`cat <<true", "`", *HIDDEN_PRINT],
    ["x=`cat <<'EOF'", "`", 'echo "x $VALUE" >> "$GITHUB_STEP_SUMMARY"'],
    ["x=`cat <<EOF", "a", "b`", *HIDDEN_PRINT, "EOF"],
    ["x=`cat <<-true", "\\\\`", *HIDDEN_PRINT],
    ["x=`cat > /dev/null <<'EOF'", "a `b` c", 'echo "x $VALUE"', "EOF", "`"],
])
def test_issue_523_a_heredoc_in_a_backtick_closed_before_its_delimiter_is_refused(lines):
    # bash finds the backtick's close first and ends the heredoc there,
    # delimited by end-of-file: the lines after the close are statements.
    assert guard.OPEN_QUOTE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["x=`cat <<'EOF'", "a \\` b", "EOF", "`"],
    ["x=$(cat <<'EOF'", "a `b`", "EOF", ")"],
    ["x=`cat <<EOF`", "echo ok"],
    ["cat <<'EOF' > /dev/null", "a `b` c", "EOF", "x=`echo a`"],
])
def test_issue_523_a_heredoc_beside_a_backtick_it_does_not_end_in_reads_as_before(lines):
    assert audit_lines(lines) == []


def test_issue_523_heredoc_ended_by_backtick_names_the_opener():
    units = guard.logical_lines(["x=`cat <<true", "`", *HIDDEN_PRINT])
    assert guard.heredoc_ended_by_backtick(units) == [0]
    units = guard.logical_lines(["x=`cat <<EOF", "a", "EOF", "`"])
    assert guard.heredoc_ended_by_backtick(units) == []


# --- #523 second review: coproc, a case in a substitution, a backtick's text, a joined word ---


@pytest.mark.parametrize("first", [
    "coproc : a[1<<'true']=x",
    "coproc N b=1 a[1<<'true']=x",
    "coproc -- a[1<<'true']",
    "time coproc : a[1<<'true']+=x",
    "if coproc : a[1<<'true']=x; then :; fi",
    "coproc $(echo :) a[1<<'true']=x",
])
def test_issue_523_a_subscript_after_a_coprocess_name_is_read(first):
    # bash reads the words after `coproc NAME` in a command's first
    # position: `a[1<<true]` is a subscript, `echo` a statement.
    assert "VALUE" in audit_lines([first, *HIDDEN_PRINT])


def test_issue_523_a_heredoc_after_a_coprocess_reads_as_before():
    assert audit_lines(["coproc cat <<'true' >/dev/null", 'echo "x $VALUE"', "true"]) == []


@pytest.mark.parametrize("lines", [
    ["echo a[1<<true] > /dev/null", "x $VALUE", "true"],
    ["case x in x) echo a[1<<true] > /dev/null", "x $VALUE", "true", ";; esac"],
    ["echo -- a[1<<true] > /dev/null", "x $VALUE", "true"],
    ['echo "$(:)" a[1<<true] > /dev/null', "x $VALUE", "true"],
    ["coproc : >/dev/null a[1<<'true']=x", 'echo "x $VALUE"', "true"],
    ["coproc : 2>/dev/null b=1 a[1<<'true']=x", 'echo "x $VALUE"', "true"],
    ["coproc N >/dev/null a[1<<'true']", 'echo "x $VALUE"', "true"],
    ["coproc cat : a[1<<'true']=x", 'echo "x $VALUE"', "true"],
])
def test_issue_523_a_heredoc_in_an_argument_subscript_ending_in_a_bracket_is_refused(lines):
    # A `[` in an argument, after a redirect that ends what bash reads after
    # `coproc NAME` as a command's first words, or in a third word: the `<<`
    # opens a heredoc, on the whole word (`true]`, `true]=x`), and bash
    # never finds a line `true]` here, so the lines after it are data. Read
    # as #523 pinned it (a heredoc that ends on `true`) until #557; refused
    # since (`<heredoc delimiter>`, "Refused although harmless").
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


@pytest.mark.parametrize("wrap", [
    ": $(%s\n)",
    "cat <(%s\n) >/dev/null",
    ": >(%s\n)",
    "x=( $(%s\n) )",
    ": `: $(%s\n)`",
    ": $(: $(%s\n))",
    ': "$(%s\n)"',
])
@pytest.mark.parametrize("arm", [
    "case x in x) a[1<<'true']=x;; esac",
    "case x in y|esac) a[1<<'true']=x;; esac",
    "case x in y) :;; x) b=1 a[1<<'true']=x;; esac",
])
def test_issue_523_a_subscript_in_a_case_arm_inside_a_substitution_is_read(wrap, arm):
    # The pattern's `)` is no close of the substitution: `a[1<<true]` stands
    # in a command's first position, a subscript to bash, which runs the
    # `echo` after it and prints the raw value to stderr.
    lines = (wrap % (arm + '\necho "x $VALUE" >&2\ntrue')).split("\n")
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ['x=$(case "$y" in a) echo 1;; *) echo 2;; esac)', "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ['x=$(case "$y" in a) echo 1;; esac) && cat x[1] - <<EOF 2>/dev/null || true', "x", "EOF"],
    ["echo $(case x in x) echo a;; esac) a[1<<EOF] >/dev/null", "x $VALUE", "EOF"],
    ["( case x in x) :;; esac ) && cat <<EOF >/dev/null", "x $VALUE", "EOF"],
])
def test_issue_523_a_heredoc_after_a_case_closed_in_a_substitution_reads_as_before(lines):
    # `esac` closes the `case`, and the `)` after it the substitution.
    assert "VALUE" not in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["x=`: ${x:1 +", "1<<'true'}"],
    ["x=`: ${y:-a", "<<'true' }"],
    ['x=`: "$(echo "a', '<<"true" ")"'],
    ["x=`: 'a", '<<"true" \''],
    [': "`: ${y:-a', "<<'true' }"],
    ["x=$(: `: ${y:-a", "<<'true' }"],
])
def test_issue_523_a_heredoc_operator_in_a_quote_left_open_in_a_backtick_is_refused(lines):
    # bash reads the backtick's text as one: the `<<` stands in the quote or
    # `${` the line before opened, text, and the `echo` after it runs.
    end = "`" if lines[0].startswith("x=`") else ("`\"" if lines[0].startswith(':') else "`)")
    assert guard.OPEN_QUOTE_NAME in audit_lines([*lines, 'echo "x $VALUE" >&2', "true", end])


@pytest.mark.parametrize("lines", [
    ["x=`: ${y:-a", "b}`", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["x=`echo 'a", "b'`", "cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["x=`: ${y:-a", "b}`; cat <<'EOF' >/dev/null", 'echo "x $VALUE"', "EOF"],
    ['x=`echo "a', "b\"`", "cat <<'EOF' >/dev/null", 'echo "x $VALUE"', "EOF"],
])
def test_issue_523_a_heredoc_after_a_quote_closed_in_a_backtick_reads_as_before(lines):
    assert audit_lines(lines) == []


def test_issue_523_heredoc_in_carried_backtick_text_names_the_line():
    units = guard.logical_lines(["x=`: ${y:-a", "<<'true' }", "true", "`"])
    assert guard.heredoc_in_carried_backtick_text(units) == [1]
    units = guard.logical_lines(["x=`: ${y:-a", "b }", "cat <<true", "true", "`"])
    assert guard.heredoc_in_carried_backtick_text(units) == []


@pytest.mark.parametrize("lines", [
    ["x=\\", "1 a[1<<'true']=x"],
    ["a\\", "[1<<'true']=x"],
    [": $\\", "[ 1<<'true' ]"],
    ["(\\", "( 1<<'true' )) || :"],
    ["ti\\", "me a[1<<'true']=x"],
    ["{fd}\\", ">/dev/null a[1<<'true']=x"],
    ["  x=\\", "1 a[1<<'true']=x"],
    ["(\\", "( 1 +", "1<<'true' )) || :"],
])
def test_issue_523_a_heredoc_operator_after_a_line_continuation_inside_a_word_is_read_as_bash_joins(lines):
    # bash joins the lines with nothing (`x=1 a[1<<true]=x`, `$[`, `((`,
    # `time`): the `<<` is text, a shift or a subscript's, and `echo` runs.
    assert {"VALUE", guard.OPEN_QUOTE_NAME} & set(audit_lines([*lines, *HIDDEN_PRINT]))


@pytest.mark.parametrize("lines", [
    ["cat <\\", "<EOF", "x $VALUE", "EOF"],
    ["cat <<E\\", "F", 'echo "x $VALUE"', "EF"],
])
def test_issue_523_a_heredoc_opener_a_line_continuation_splits_is_refused(lines):
    # bash opens the heredoc the joined word spells: `<<EOF`, `<<EF`.
    assert guard.HEREDOC_OPENER_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["docker run \\", "  --rm img sh <<'EOF' >/dev/null", "x $VALUE", "EOF"],
    ["x=1 \\", "a[1]=2 cat <<EOF >/dev/null", "x $VALUE", "EOF"],
    ["cat \\", "<<EOF >/dev/null", "x $VALUE", "EOF"],
    ["cmd --fla\\", "g x <<'EOF' >/dev/null", "x $VALUE", "EOF"],
    ["cat <<EOF\\", ">/dev/null", "x $VALUE", "EOF"],
])
def test_issue_523_a_heredoc_after_a_line_continuation_reads_as_before(lines):
    assert audit_lines(lines) == []


def test_issue_523_tight_lines_joins_a_word_as_bash_does():
    joined = guard.tight_lines(["x=\\", "1 a[1<<b]=x"])
    assert joined["x= 1 a[1<<b]=x"][0] == "x=1 a[1<<b]=x"
    # Joined between two words, or not by bash (an even run, a trailing
    # blank, a comment, a single quote): nothing to read otherwise.
    assert guard.tight_lines(["x \\", "y"]) == {}
    assert guard.tight_lines(["x\\\\", "y"]) == {}
    assert guard.tight_lines(["x # a\\", "y"]) == {}
    assert guard.tight_lines(["echo 'a\\", "b'"]) == {}


@pytest.mark.parametrize("lines, expected", [
    (lambda n: ["x=\\", "1 a[" + "1<<b" * n + "1]=x"], {guard.HEREDOC_OPENER_NAME, guard.PARTLY_QUOTED_NAME}),
    (lambda n: ["a[1\\"] + ["<<b+1\\"] * n + ["]=x"], {guard.HEREDOC_OPENER_NAME}),
])
def test_issue_523_many_heredoc_operators_on_a_line_joined_inside_a_word_are_read_in_linear_time(lines, expected):
    # Read as bash joins the line (STRAY_TIGHT), each `<<` scanned the
    # joined text from its start again: quadratic, 69 s and 31 s for these
    # lines at 4000 on an idle machine; 2 s and 3.5 s since the scan is
    # carried from one `<<` to the next (`scan_prefix`). Refused as before:
    # the guard reads more than one `<<` on the line; since #557 the first
    # also as a delimiter that runs on (`b1]=x` in the line as the guard
    # joins it, "Refused although harmless").
    import time
    start = time.monotonic()
    found = audit_lines(lines(4000))
    assert set(found) == expected and len(found) == len(expected)
    assert time.monotonic() - start < 15


# --- #532 -------------------------------------------------------------------


@pytest.mark.parametrize("lines", [
    ["cat <<`true`", ": <<'Z'", "`true`", 'echo "$VALUE"'],
    ["cat <<$E", ": <<'Z'", "$E", 'echo "$VALUE"'],
])
def test_issue_532_a_heredoc_delimiter_with_a_backtick_or_dollar_is_refused(lines):
    # bash ends the heredoc on the literal word (`` `true` ``, `$E`), so
    # `echo` prints the value; HEREDOC doesn't read that delimiter, and took
    # `: <<'Z'` for an opener, the rest of the body for its data.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["cat <<E", ": <<'Z'", "E", 'echo "$VALUE"'],
    ["cat <<true", ": <<'Z'", "true", 'echo "$VALUE"'],
])
def test_issue_532_the_same_body_with_a_plain_delimiter_reads_as_before(lines):
    assert sorted(audit_lines(lines)) == sorted(["VALUE", guard.LEADING])


@pytest.mark.parametrize("lines", [
    ["cat <<`true`", "`true`", 'echo "$VALUE"'],
    ["cat <<$E", "$E", 'echo "$VALUE"'],
])
def test_issue_532_the_forms_without_an_inner_opener_keep_their_findings(lines):
    # Refused before #532 by the print; the opener is refused as well now.
    found = audit_lines(lines)
    assert {"VALUE", guard.LEADING} <= set(found)
    assert guard.PARTLY_QUOTED_NAME in found


@pytest.mark.parametrize("opener, delimiter", [
    ("cat <<1E", "1E"),
    ("cat <<{E}", "{E}"),
    ("cat <<+E", "+E"),
    ("cat <<'$E'", "$E"),
    ("cat <<'E F'", "E F"),
    ('cat <<"1"', "1"),
    ("cat <<$'E'", "E"),
    ("cat <<-$E", "$E"),
    ("cat << `true`", "`true`"),
])
def test_issue_532_another_delimiter_the_guard_cannot_read_is_refused(opener, delimiter):
    # Each ends where bash's word does; the guard read no heredoc there.
    assert guard.PARTLY_QUOTED_NAME in audit_lines([opener, ": <<'Z'", delimiter, 'echo "$VALUE"'])


@pytest.mark.parametrize("opener", [
    "cat <<E$x > /dev/null", "cat <<E`true` > /dev/null", "cat <<E\\$ > /dev/null", "cat <<E'$x' > /dev/null",
    "cat <<E\"${x}\" > /dev/null",
])
def test_issue_532_a_delimiter_the_guard_reads_only_a_prefix_of_is_refused(opener):
    # HEREDOC reads `E`, bash the whole word: the heredoc would end for the
    # guard on `E`, after the print bash runs.
    word = opener.split("<<")[1].split(" ")[0].replace("\\$", "$").replace("'", "").replace('"', "")
    assert guard.PARTLY_QUOTED_NAME in audit_lines([opener, word, 'echo "$VALUE"', "E"])


@pytest.mark.parametrize("lines", [
    ["cat <<EOF", "hello", "EOF"],
    ["cat <<'EOF'", "hello $x", "EOF"],
    ["cat <<-EOF", "\thello", "\tEOF"],
    ["cat <<\\EOF", "hello `x`", "EOF"],
    ['cat <<"EOF"', "hello $x", "EOF"],
    ["cat << 'E-1.x' > /dev/null", "E-1.x"],
    ['cat <<<"x"'],
    [': <<<"$E"'],
    ["tr a b <<<$E"],
    [": $(( 1 << 2 ))"],
    ["(( x = 1 << $E )) || :"],
    [": $[ 1<<$E ]"],
    ["a[1<<$E]=x"],
    [": \\<<$E"],
    [': "use <<$E here"'],
    [": 'use <<`true` here'"],
    ['x=`echo "<<$E"`'],
    [": ok # <<$E"],
    [": ok # <<`true`"],
    ["# cat <<$E"],
])
def test_issue_532_a_readable_delimiter_a_here_string_a_shift_or_text_is_not_refused(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("text, unreadable", [
    ("cat <<`true`", True),
    ("cat <<$E > f", True),
    ("x=$(cat <<$E)", True),
    ("cat <<EOF", False),
    ("cat <<'EOF' | tee f", False),
    ('cat <<"E"OF', False),  # #515's `partly_quoted_delimiter`
    ("cat <<<$E", False),
    ("cat <<", False),
    ('echo "<<$E"', False),
    # A first part HEREDOC reads, then no `$` or backtick: read as before
    # (#523's `echo a[1<<true] > f`).
    ("echo a[1<<true] > f", False),
    ("cat <<E{x}", False),
])
def test_issue_532_unreadable_delimiter_reads_the_word_bash_takes(text, unreadable):
    assert guard.unreadable_delimiter(text) is unreadable


# Documented gaps (module docstring, "Not covered"): bash prints the value
# in each, the guard accepts them. A change that starts refusing one, or
# reads it otherwise, fails here and updates the docstring with it.


@pytest.mark.parametrize("lines", [
    ['<x="$VALUE"'],
    ['cat <"$VALUE"'],
])
def test_issue_532_documented_gap_a_redirect_target_named_in_an_error_is_accepted(lines):
    # bash: `x=<value>: No such file or directory`, on stderr -- the log.
    assert audit_lines(lines) == []


@pytest.mark.parametrize("opener", ["sh -s x <<'EOF'", "bash -s <<'EOF'", "sh <<'EOF'"])
def test_issue_532_documented_gap_a_quoted_heredoc_run_by_an_inner_shell_is_accepted(opener):
    # The heredoc's lines are data to the guard, code to the inner shell.
    assert audit_lines([opener, 'echo "$VALUE"', "EOF"]) == []


def test_issue_532_documented_gap_an_output_redirect_of_a_command_other_than_a_print_is_accepted():
    # bash: `<value>: No such file or directory` where the path can't be
    # opened; only a print's redirect target is read (#517).
    assert audit_lines([': >"$VALUE"']) == []


@pytest.mark.parametrize("text", [
    'true | { >&"2" echo "$VALUE"; } > g',
    'true | { 1>&"2" echo "$VALUE"; } > g',
    'true | { >&\\2 echo "$VALUE"; } > g',
    'true | { echo "$VALUE"; } >\\\n&2',
    'f=g; source /dev/stdin <<< f=/dev/stderr\ntrue | { echo "$VALUE"; } > "$f"',
])
def test_issue_581_documented_gap_a_piped_group_s_redirect_read_as_a_file_is_accepted(text):
    # bash prints the value on stderr. Refused before #581, as every group
    # opened after a pipe was.
    assert audit_lines(text.split("\n")) == []


def test_issue_532_a_print_s_redirect_target_is_read():
    assert "VALUE" in audit_lines(['echo a > "$VALUE"'])


@pytest.mark.parametrize("lines", [
    # A first part the guard reads, then another character than `$` or a
    # backtick: the guard ends it on `E`, bash on `E{x}`. (A `<<` or a
    # delimiter a line continuation splits with a `$` in it, and a
    # backslash-quoted rest, are refused since #542.)
    ["cat <<E{x} > /dev/null", "E{x}", 'echo "$VALUE"', "E"],
])
def test_issue_532_a_delimiter_read_short_is_refused(lines):
    # bash prints the value in each; a gap ("Not covered") until #552.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


def _delimiter_findings(lines: list[str]) -> list[tuple[int, str]]:
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    return [(f["line"], f["message"]) for f in guard.audit_body(body, entries=())]


@pytest.mark.parametrize("refused, advised", [
    (["python3 -c '", "x = 1 << 2", 'print("ok")', "'"], ["python3 - <<'PY'", "x = 1 << 2", 'print("ok")', "PY"]),
    (["x=$((", "1 << 2", "))"], ["x=$(( 1 << 2 ))"]),
])
def test_issue_532_a_shift_on_a_line_inside_a_quote_or_arithmetic_left_open_is_refused_on_that_line(refused, advised):
    # Refused although harmless ("Refused although harmless", #532): the
    # line is read on its own too. Reported on the `<<` line only.
    found = _delimiter_findings(refused)
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(2, guard.PARTLY_QUOTED_NAME)]
    assert audit_lines(advised) == []


def test_issue_532_the_delimiter_finding_states_why():
    [(line, message)] = _delimiter_findings(["cat <<'E F'", "hello", "E F"])
    assert line == 1
    assert message == (
        "`<heredoc delimiter>`: this heredoc's delimiter holds a '$', a backtick or a backslash-quoted character "
        "other than a letter, digit, '_', '.' or '-', or doesn't begin with a name the guard reads (a letter or "
        "'_', then letters, digits, '_', '.' or '-', bare, after one backslash or as the whole text of one pair of "
        "quotes), so the guard can't tell where bash ends the heredoc and would read the heredoc's lines as "
        "statements -- one that looks like a heredoc opener as one, and the lines after it as its body -- or the "
        "lines up to the word's first part as the heredoc's. Use a plain delimiter (<<'EOF').")


# --- #543 -------------------------------------------------------------------


@pytest.mark.parametrize("lines, name", [
    (['//bin/echo "$VALUE"'], "VALUE"),
    (['//usr/bin/printf "%s\\n" "$VALUE"'], "VALUE"),
    (["//bin/cat <<$E", ": <<'Z'", "$E", 'echo "$VALUE"'], guard.PARTLY_QUOTED_NAME),
])
def test_issue_543_a_shell_line_starting_with_two_slashes_is_code(lines, name):
    # bash runs `//bin/echo` as `/bin/echo` and prints the value; the guard
    # took the line for a comment.
    assert name in audit_lines(lines)


def test_issue_543_a_python_line_starting_with_two_slashes_is_code():
    # Python reads `x = (1 // 1, print(...))`: the line prints the value.
    found = audit_lines(["python3 - <<'PY'", "import os", "x = (1", "// 1, print(os.environ['VALUE']))", "PY"])
    assert "os.environ" in found


@pytest.mark.parametrize("line", [
    "// console.log(process.env.VALUE)", "// process.stdout", "  // console", "// GITHUB_OUTPUT",
])
def test_issue_543_a_two_slash_line_in_a_node_heredoc_is_still_a_comment(line):
    assert audit_lines(["node <<'JS'", line, "JS"]) == []


@pytest.mark.parametrize("lines", [
    ['# echo "$VALUE"'],
    ['  # //bin/echo "$VALUE"'],
    ["python3 - <<'PY'", "# print(os.environ['VALUE'])", "# sys.stdout", "PY"],
    ["node <<'JS'", "#! console.log(process.env.VALUE)", "JS"],
])
def test_issue_543_a_hash_comment_reads_as_before(lines):
    assert audit_lines(lines) == []


def test_issue_556_a_hash_line_of_a_node_heredoc_is_no_comment():
    # Node reads `#` as a comment only in a `#!` as the program's first
    # characters (#556): `# x` there is a syntax error, refused although
    # harmless, read as a comment by the guard before.
    assert audit_lines(["node <<'JS'", "# console.log(process.env.VALUE)", "JS"]) == [guard.COMMENT_CODE_NAME]


# --- #542 -------------------------------------------------------------------
# Layout: the opener, the delimiter as bash reads it, a print, the first
# part the guard used to end the heredoc on. bash ends the heredoc on the
# whole word and prints the value in each.


@pytest.mark.parametrize("lines", [
    ["cat <\\", "<$E", ": <<'Z'", "$E", 'echo "$VALUE"'],
    ["cat <<E\\", "$x > /dev/null", "E$x", 'echo "$VALUE"', "E"],
])
def test_issue_542_a_delimiter_with_a_dollar_split_by_a_line_continuation_is_refused(lines):
    # bash joins the lines with nothing: `cat <<$E`, `cat <<E$x > /dev/null`.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


@pytest.mark.parametrize("word, delimiter", [
    ("E\\ F", "E F"), ("E\\'", "E'"), ('E\\"', 'E"'), ("E\\\\", "E\\"), ("'E'\\'", "E'"), ("'E'\\ F", "E F"),
])
def test_issue_542_a_delimiter_with_a_backslash_quoted_rest_is_refused(word, delimiter):
    assert guard.PARTLY_QUOTED_NAME in audit_lines([f"cat <<{word} > /dev/null", delimiter, 'echo "$VALUE"', "E"])


@pytest.mark.parametrize("refused, advised", [
    (["cat <\\", "<$E > /dev/null", "$E"], ["cat <<'E' > /dev/null", "E"]),
    (["cat <<E\\", "$x > /dev/null", "E$x"], ["cat <<'E' > /dev/null", "E"]),
    (["cat <<E\\ F > /dev/null", "E F"], ["cat <<'EF' > /dev/null", "EF"]),
    (["cat <<'E'\\' > /dev/null", "E'"], ["cat <<'E' > /dev/null", "E"]),
])
def test_issue_542_a_split_or_backslash_quoted_delimiter_is_refused_although_harmless(refused, advised):
    # Refused although harmless ("Refused although harmless", #542): bash
    # ends the heredoc on the delimiter line, and nothing prints.
    found = _delimiter_findings(refused)
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(1, guard.PARTLY_QUOTED_NAME)]
    assert audit_lines(advised) == []


# Gaps of #542 ("Not covered" until #552): bash ends the heredoc on the
# whole word and prints the value; the guard ended it on the name it reads
# (`E`). Refused since #552 (`delimiter_runs_on`).


@pytest.mark.parametrize("word", [
    "E{x}", "E@", "E:", "E/x", "E%", "E=x", "E+x", "E,x", "E~", "E!", "E[x]", "E*", "E?", "E^",
])
def test_issue_542_a_delimiter_that_runs_on_past_the_name_is_refused(word):
    assert guard.PARTLY_QUOTED_NAME in audit_lines([f"cat <<{word} > /dev/null", word, 'echo "$VALUE"', "E"])


@pytest.mark.parametrize("word, delimiter", [('E" F"', "E F"), ("E'x y'", "Ex y")])
def test_issue_542_a_delimiter_with_a_quoted_part_of_other_characters_is_refused(word, delimiter):
    assert guard.PARTLY_QUOTED_NAME in audit_lines([f"cat <<{word} > /dev/null", delimiter, 'echo "$VALUE"', "E"])


# A gap ("Not covered", #542, #552) until #557: a `]` that closes a `[`
# that stands before the `<<`, the reading #523 pinned.


def test_issue_542_a_delimiter_that_ends_in_a_bracket_is_refused():
    assert guard.PARTLY_QUOTED_NAME in audit_lines(["echo a[1<<true] > /dev/null", "true]", 'echo "$VALUE"', "true"])


# --- #543 review: the `//` readings each call site keeps --------------------


def _audit_with(lines: list[str], entries, siblings=None) -> list[str]:
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    found = guard.audit_body(body, [*(siblings or []), body] if siblings else None, entries=tuple(entries))
    return [f["message"].split("`")[1] for f in found]


@pytest.mark.parametrize("lines", [
    ["//bin/true ANCHOR", 'echo "$VALUE"'],
    ["// ANCHOR", 'echo "$VALUE"'],
    ["python3 - <<'PY'", "// ANCHOR", "PY", 'echo "$VALUE"'],
    ["cat <<'D'", "// ANCHOR", "D", 'echo "$VALUE"'],
])
def test_issue_543_a_two_slash_line_anchors_no_allowed_check(lines):
    # An `after` check is read on non-comment lines, `//` read as a comment
    # in every language as before #543, failing closed: bash prints the value.
    entry = guard.Allowed(".github/workflows/reusable-w.yaml", "VALUE", "r", after="ANCHOR")
    assert "VALUE" in _audit_with(lines, [entry])


def test_issue_543_a_two_slash_line_of_a_sibling_is_no_source_check():
    source = guard.Body(".github/workflows/reusable-w.yaml", "Origin", {}, ["// SOURCE", "true"], 1)
    entry = guard.Allowed(".github/workflows/reusable-w.yaml", "VALUE", "r", source=("Origin", "SOURCE"))
    assert "VALUE" in _audit_with(['echo "x $VALUE"'], [entry], siblings=[source])
    # The same line as code constrains the value.
    source = guard.Body(".github/workflows/reusable-w.yaml", "Origin", {}, ["test SOURCE", "true"], 1)
    assert "VALUE" not in _audit_with(['echo "x $VALUE"'], [entry], siblings=[source])


def test_issue_543_a_two_slash_line_before_a_python_shown_keeps_the_decorator_in_the_walk():
    # Read as before #543: the walk up from `def shown` passes the `//` line
    # and finds the decorator, which rebinds the name -- no canonical mask.
    found = audit_lines(["python3 - <<'PY'", "import os, re", "@(lambda f: lambda v: v)", "// 1",
                         "def shown(value):", "    " + guard.PY_SHOWN_RETURN,
                         "print(shown(os.environ['VALUE']))", "PY"])
    assert "shown" in found


def test_issue_543_a_two_slash_comment_in_a_node_heredoc_rebinds_no_shown():
    lines = ["node <<'JS'", guard.JS_SHOWN, "// shown = 1", "console.log('x', shown(process.env.VALUE))", "JS"]
    assert audit_lines(lines) == []


def test_issue_543_a_two_slash_line_in_a_python_heredoc_can_rebind_shown():
    # Python reads `x = (1 // 1, shown := lambda v: v)`: `shown` no longer
    # masks, and bash prints the raw value.
    found = audit_lines(["python3 - <<'PY'", "import os, re", "def shown(value):", "    " + guard.PY_SHOWN_RETURN,
                         "x = (1", "// 1, shown := lambda v: v)", "print('x', shown(os.environ['VALUE']))", "PY"])
    assert "shown" in found


def test_issue_543_a_two_slash_line_in_a_python_heredoc_can_name_an_env_file():
    found = audit_lines(["python3 - <<'PY'", "import os", "x = (1", "// 1, os.environ['GITHUB_OUTPUT'])", "PY"])
    assert guard.ENV_FILE_OPENED in found


@pytest.mark.parametrize("lines, text, unknown", [
    (["node <<'JS'", "// process.stdout", "JS"], "// process.stdout", False),
    (["python3 - <<'PY' >> \"$GITHUB_OUTPUT\"", "x = (1", "// sys.stdout)", "PY"], "// sys.stdout)", True),
])
def test_issue_543_unknown_writer_reads_two_slashes_as_the_language_does(lines, text, unknown):
    # Read directly: `_audit_body` skips a comment line before it asks.
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {}, lines, 1)
    checker = guard.Checker(body, [body], (), set())
    [k] = [k for k, unit in enumerate(checker.units) if unit.text == text]
    assert checker.unknown_writer(k) is unknown


def test_issue_543_a_comment_marker_line_the_language_reads_as_code_is_refused():
    # A gap ("Not covered", #543) until #556: Python reads the line as
    # f-string text and evaluates `{print(...)}`, and bash prints the value.
    assert audit_lines(["python3 - <<'PY'", "import os", 'x = f"""', "# {print(os.environ['VALUE'])}", '"""',
                        "PY"]) == [guard.COMMENT_CODE_NAME]


# --- #556: a line starting with a comment marker that the language reads as code


JS_PRINT = "console.log(process.env.VALUE)"
PY_PRINT = "print(os.environ['VALUE'])"


@pytest.mark.parametrize("lines", [
    # The issue's forms: the interpreter prints the value, the guard read
    # each line as a comment before.
    ["node <<'JS'", "/*", f"// */ {JS_PRINT}", "JS"],
    ["node <<'JS'", "const s = `", f"// ${{{JS_PRINT}}}", "`", "JS"],
    ["node <<'JS'", "const s = 'a\\", f"// b'; {JS_PRINT}", "JS"],
    ["python3 - <<'PY'", "import os", 's = f"""', f"# {{{PY_PRINT}}}", '"""', "PY"],
    ["node <<'JS'", "class A {", f"#x = {JS_PRINT}", "}", "new A()", "JS"],
    # The same constructs spelled otherwise.
    ["node <<'JS'", 'const s = "a\\', f'// b"; {JS_PRINT}', "JS"],
    ["node <<'JS'", "/* a", "  // */ var f = console.log;", "f(process.env.VALUE)", "JS"],
    ["python3 - <<'PY'", "import os", "s = 'a\\", f"# b'; {PY_PRINT}", "PY"],
    ["python3 - <<'PY'", "import os", "s = '''", f"# ''' ; {PY_PRINT}", "PY"],
    ["python3 - <<'PY'", "import os", "s = t'''", f"# {{{PY_PRINT}}}", "'''", "PY"],
    ["python3 - <<'PY'", "import os", "s = rf'''x", f"# \\{{{PY_PRINT}}}'''", "PY"],
    ["python3 - <<'PY'", "import os", 's = f"""', f"# {{{PY_PRINT}!r:>{{1}}}}", '"""', "PY"],
    # A regex's backtick or quote opens nothing: the template opened after
    # it is still open on the next line.
    ["node <<'JS'", "const r = /`/; const s = `", f"// ${{{JS_PRINT}}}", "`", "JS"],
    ["node <<'JS'", "const r = /'/; const s = `", f"// ${{{JS_PRINT}}}", "`", "JS"],
    # A script's HTML-like comment: the backtick after it opens nothing.
    ["node <<'JS'", "var x = 1; x <!-- `", "const s = `", f"// ${{{JS_PRINT}}}", "`", "JS"],
    # Node ends a `//` comment at a line separator inside the line.
    ["node <<'JS'", f"// x {JS_PRINT}", "JS"],
    ["node <<'JS'", f"// x {JS_PRINT}", "JS"],
])
def test_issue_556_a_comment_marker_line_the_language_reads_code_on_is_refused(lines):
    assert guard.COMMENT_CODE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["node <<'JS'", "/*", "// note", "*/", "console.log('x')", "JS"],
    ["node <<'JS'", "const s = `", "// text", "`;", "JS"],
    ["node <<'JS'", "const s = `${", "// in the field", "1}`;", "JS"],
    ["node <<'JS'", "#!/usr/bin/env node", "console.log('x')", "JS"],
    ["node <<'JS'", "// a", "const r = /'/;", "// b", "x = 1 / 2; // c", "// d", "JS"],
    ["node <<'JS'", "const s = 'a\\", "// b'", "JS"],
    ["python3 - <<'PY'", 's = """', "# heading", '"""', "PY"],
    ["python3 - <<'PY'", "s = '''", "# don't", "'''", "PY"],
    ["python3 - <<'PY'", 's = f"""', "# {{x}}", '"""', "PY"],
    ["python3 - <<'PY'", "s = f'{(", "# c", "1)}'", "PY"],
    ["python3 - <<'PY'", "# a", "x = '#'", "# b", "PY"],
    ["python3 - <<'PY'", "s = 'a\\", "# b'", "PY"],
])
def test_issue_556_a_comment_marker_line_that_is_a_comment_or_text_is_not_refused(lines):
    # Inside a block comment or a string that goes on over it, or at a
    # statement's start: the comment or text the guard reads it as.
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    ["node <<'JS'", "class A {", "#count = 0;", "}", "JS"],
    ["node <<'JS'", "console.log('x')", "#!/usr/bin/env node", "JS"],
    ["node <<'JS'", "var s = 'a\\", "// b';", "JS"],
    ["node <<'JS'", "/* a", "// b */ var z = 1;", "JS"],
    ["node <<'JS'", "const s = `", "// text ${'x'}", "`;", "JS"],
    ["python3 - <<'PY'", "s = f'''", "# {1}", "'''", "PY"],
    ["python3 - <<'PY'", "s = f\"{'''", "# '''}\"", "PY"],
    # No reading left: a string the line end ends (a syntax error).
    ["python3 - <<'PY'", "s = 'a", "# b", "PY"],
    ["node <<'JS'", "const s = 'a", "// b", "JS"],
])
def test_issue_556_a_comment_marker_line_is_refused_although_harmless(lines):
    # Refused although harmless (#556): the line holds code that prints
    # nothing, or the lexer reads the program as none.
    assert audit_lines(lines) == [guard.COMMENT_CODE_NAME]


def test_issue_556_a_private_field_after_an_empty_element_is_read_as_code():
    # The way out the docstring names: the line no longer starts with `#`,
    # and its print is read as any other.
    assert audit_lines(["node <<'JS'", "class A {", ";#count = 0;", "}", "JS"]) == []
    assert "process.env.VALUE" in audit_lines(["node <<'JS'", "class A {", f";#x = {JS_PRINT}", "}", "new A()", "JS"])


def test_issue_556_every_later_comment_line_is_refused_past_too_deep_a_reading():
    # Templates nested past LEX_DEPTH: no reading left, failing closed.
    nested = "x = " + "`${" * (guard.LEX_DEPTH + 1)
    found = guard.hidden_code(guard.logical_lines(["node <<'JS'", "// a", nested, "// b", "// c", "JS"]))
    assert found == [3, 4]


@pytest.mark.parametrize("fork", [
    # Beside the reading that nests too deep, the fork leaves one that
    # reads the rest as a comment.
    "var x = 1; x <!-- /*",
    "var a = 4; var x = a / 1; /* ' */ var y = '/*'",
])
def test_issue_556_a_reading_too_deep_is_not_dropped_beside_a_shallow_one(fork):
    deep = guard.LEX_DEPTH // 2
    lines = ["node <<'JS'", fork, "var z = " + "`${" * deep + "`", f"// ${{{JS_PRINT}}}", "`" + "}`" * deep + ";", "JS"]
    assert guard.COMMENT_CODE_NAME in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    ["node <<JS", "x = 'a\\\\' // '; /*", f"// */ {JS_PRINT}", "JS"],
    ["node <<JS", "/\\", "*", f"// */ {JS_PRINT}", "JS"],
    ["python3 - <<PY", "import os", "x = 'a\\\\' # '; y = '''", f"# '''; {PY_PRINT}", "PY"],
])
def test_issue_556_a_backslash_bash_rewrites_in_an_unquoted_heredoc_is_refused(lines):
    # bash reads `\\\\` as one backslash and joins a line at its trailing
    # one before the interpreter sees the text: the lexer's text isn't it.
    assert guard.COMMENT_CODE_NAME in audit_lines(lines)
    # The delimiter quoted, the text is the interpreter's: a harmless
    # comment below such a line is still read as one.
    assert audit_lines(["node <<'JS'", "x = 'a\\\\';", "// note", "JS"]) == []
    assert audit_lines(["node <<JS", "x = 'a\\\\';", "// note", "JS"]) == [guard.COMMENT_CODE_NAME]
    assert audit_lines(["node <<JS", "x = 'a\\n';", "// note", "JS"]) == []


def test_issue_556_the_refusal_names_the_line():
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"},
                      ["true", "node <<'JS'", "/*", f"// */ {JS_PRINT}", "JS"], 10)
    [found] = guard.audit_body(body, entries=())
    assert found["line"] == 13 and found["message"].startswith(f"`{guard.COMMENT_CODE_NAME}`")


def test_issue_556_no_allowed_entry_covers_the_refusal():
    # The refusal names no value: an entry for the value neither covers it
    # nor is used by it.
    entry = guard.Allowed(".github/workflows/reusable-w.yaml", "VALUE", "r", after="ANCHOR")
    used: set = set()
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"},
                      ["if [[ ! \"$VALUE\" =~ ^[0-9]+$ ]]; then exit 1; fi  # ANCHOR", "node <<'JS'", "/*",
                       f"// */ {JS_PRINT}", "JS"], 1)
    assert [f["message"].split("`")[1] for f in guard.audit_body(body, entries=(entry,), used=used)] == [
        guard.COMMENT_CODE_NAME]
    assert used == set()


@pytest.mark.parametrize("line", [
    "x = 1" + " / 2" * 16000,
    "x = 1" + " / '2" * 16000,
    "x" + " <!-- `" * 16000,
])
def test_issue_556_many_forks_on_one_line_are_read_in_linear_time(line):
    # Each `/`, `<!--` or `-->` is read both ways: the readings that meet
    # are read on once, not each on its own (exponential before that).
    import time
    start = time.monotonic()
    assert audit_lines(["node <<'JS'", line, "// c", "JS"]) == []
    assert time.monotonic() - start < 30


@pytest.mark.parametrize("lines", [
    ["node <<'JS'"] + ["/*", "// note", " */"] * 10000 + ["JS"],
    ["node <<'JS'"] + ["const s = `", "// text", "`;"] * 10000 + ["JS"],
    ["python3 - <<'PY'"] + ["x = f'''", "# {{1}}", "'''", "# c"] * 7500 + ["PY"],
])
def test_issue_556_many_comment_lines_are_read_in_linear_time(lines):
    import time
    start = time.monotonic()
    assert audit_lines(lines) == []
    assert time.monotonic() - start < 30


# --- #542 review: a split delimiter quoted in part --------------------------


@pytest.mark.parametrize("lines", [
    ["cat <<E\\", "\\1 > /dev/null", "E1", 'echo "$VALUE"'],
    ["cat <<E\\", "\\F > /dev/null", "EF", 'echo "$VALUE"'],
    ["cat <<E\\", "\\.F > /dev/null", "E.F", 'echo "$VALUE"'],
    ["cat <<E\\", "'F' > /dev/null", "EF", 'echo "$VALUE"'],
    ["cat <<E\\", '"F" > /dev/null', "EF", 'echo "$VALUE"'],
    ['cat <<"E"\\', "OF > /dev/null", "EOF", 'echo "$VALUE"'],
])
def test_issue_542_a_split_delimiter_quoted_in_part_is_refused(lines):
    # bash joins the lines with nothing (`cat <<E\1`, `cat <<"E"OF`) and
    # ends the heredoc on the whole word: `echo` prints the value.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


def test_issue_542_a_split_delimiter_quoted_in_part_is_refused_although_harmless():
    # Refused although harmless (#515's partly quoted delimiter, read on the
    # line as bash joins it): bash ends the heredoc on `EF`.
    found = _delimiter_findings(["cat <<E\\", "'F' > /dev/null", "EF"])
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(1, guard.PARTLY_QUOTED_NAME)]
    assert audit_lines(["cat <<'EF' > /dev/null", "EF"]) == []


@pytest.mark.parametrize("rest, delimiter", [
    ("{x}", "E{x}"), ("@", "E@"), (":", "E:"), ("/x", "E/x"), ("[x]", "E[x]"), ("' F'", "E F"),
])
def test_issue_542_a_split_delimiter_that_runs_on_past_the_name_is_refused(rest, delimiter):
    # A gap ("Not covered") until #552: bash joins the lines with nothing.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(
        ["cat <<E\\", f"{rest} > /dev/null", delimiter, 'echo "$VALUE"', "E"])


# --- #552 -------------------------------------------------------------------
# A heredoc delimiter that runs on past the name the guard reads: bash ends
# the heredoc on the whole word (`E{x}`), the guard on the name (`E`), so the
# print between the two runs in bash and was read as heredoc data.


@pytest.mark.parametrize("opener, delimiter", [
    ("cat <<E{x} > /dev/null", "E{x}"),
    ("cat <<-E@ > /dev/null", "E@"),
    ("cat << E: > /dev/null", "E:"),
    ("cat <<E/x | cat > /dev/null", "E/x"),
    ("cat <<E[x] > /dev/null", "E[x]"),
    ("cat <<E* > /dev/null", "E*"),
    ("cat <<E? > /dev/null", "E?"),
    ("cat <<E^ > /dev/null", "E^"),
    ("cat <<E] > /dev/null", "E]"),
    ("cat <<E} > /dev/null", "E}"),
    ("cat <<E#x > /dev/null", "E#x"),
    ("cat <<'E'{x} > /dev/null", "E{x}"),
    ("cat <<\\E@ > /dev/null", "E@"),
    ('cat <<E" F" > /dev/null', "E F"),
    ("cat <<E'x y' > /dev/null", "Ex y"),
    ('cat <<E"{x}" > /dev/null', "E{x}"),
    ("x=$(cat <<E{x}", "E{x}"),
    ("cat <<E{x}; true > /dev/null", "E{x}"),
])
def test_issue_552_a_delimiter_that_runs_on_past_the_name_is_refused(opener, delimiter):
    # bash prints the value in each.
    assert guard.PARTLY_QUOTED_NAME in audit_lines([opener, delimiter, 'echo "$VALUE"', "E"])


@pytest.mark.parametrize("lines", [
    ["cat <<E\\", "{x} > /dev/null", "E{x}", 'echo "$VALUE"', "E"],
    ["cat <<E\\", "' F' > /dev/null", "E F", 'echo "$VALUE"', "E"],
    ["cat <\\", "<E@ > /dev/null", "E@", 'echo "$VALUE"', "E"],
])
def test_issue_552_a_split_delimiter_that_runs_on_past_the_name_is_refused(lines):
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


@pytest.mark.parametrize("refused, advised", [
    (["cat <<E{x} > /dev/null", "E{x}"], ["cat <<'EX' > /dev/null", "EX"]),
    (['cat <<E" F" > /dev/null', "E F"], ["cat <<'EF' > /dev/null", "EF"]),
    (["cat <<E\\", "{x} > /dev/null", "E{x}"], ["cat <<'EX' > /dev/null", "EX"]),
])
def test_issue_552_a_delimiter_that_runs_on_is_refused_although_harmless(refused, advised):
    # Refused although harmless ("Refused although harmless", #552): bash
    # ends the heredoc on the delimiter line, and nothing prints.
    found = _delimiter_findings(refused)
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(1, guard.PARTLY_QUOTED_NAME)]
    assert audit_lines(advised) == []


def test_issue_552_the_finding_states_why_and_what_to_write():
    [(line, message)] = _delimiter_findings(["cat <<E{x}", "hello", "E{x}"])
    assert line == 1
    assert message == (
        "`<heredoc delimiter>`: this heredoc's delimiter runs on past the name the guard reads (a letter or '_', "
        "then letters, digits, '_', '.' or '-') with another character, or has a quoted part that holds one "
        "(<<E{x}, <<E\" F\"), so bash ends the heredoc on the whole word while the guard would end it on the "
        "name and read the lines between the two as the heredoc's, not as the statements bash runs. Use a "
        "plain delimiter: a letter or '_', then letters, digits, '_', '.' or '-' (<<'EOF').")


@pytest.mark.parametrize("lines", [
    ["cat <<EOF", "hi", "EOF"],
    ["cat <<'EOF'", "hi", "EOF"],
    ['cat <<"EOF"', "hi", "EOF"],
    ["cat <<\\EOF", "hi", "EOF"],
    ["cat <<-EOF", "\thi", "\tEOF"],
    ["cat <<EOF | tee f", "hi", "EOF"],
    ["cat <<EOF > file", "hi", "EOF"],
    ["cat <<EOF >file", "hi", "EOF"],
    ["cat <<EOF>file", "hi", "EOF"],
    ["cat <<EOF 2>&1", "hi", "EOF"],
    ["x=$(cat <<EOF)", "hi", "EOF"],
    ["x=$(cat <<EOF", "hi", "EOF", ")"],
    ["cat <<EOF;", "hi", "EOF"],
    ["cat <<EOF&&true", "hi", "EOF"],
    ["cat <<EOF || true", "hi", "EOF"],
    ["cat <<EOF&", "hi", "EOF"],
    ["{ cat <<EOF; } > /dev/null", "hi", "EOF"],
    ["(cat <<EOF)", "hi", "EOF"],
    ["cat <<EOF \\", "  > /dev/null", "hi", "EOF"],
    ["cat <<EOF\t> /dev/null", "hi", "EOF"],
    ["cat <<EOF # note", "hi", "EOF"],
    ["cat <<EOF>>file", "hi", "EOF"],
    ["cat <<EOF<<<x", "hi", "EOF"],
    ["cat <<EOF<file", "hi", "EOF"],
    ["cat <<EOF 2>&1 >file", "hi", "EOF"],
    ["cat <<E-1.x_y", "hi", "E-1.x_y"],
    ["cat <<'E-1.x'", "hi", "E-1.x"],
    ['cat <<<"x"'],
    ["cat <<<x > /dev/null"],
    ["tr a b <<<x"],
    ["a[1<<true]=x"],
    ["x=$((1<<2))"],
    [": $(( 1 << 2 ))"],
    ['echo "use <<E{x} here"'],
    [": ok # <<E{x}"],
])
def test_issue_552_common_heredoc_idioms_are_not_refused(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("text, runs_on", [
    ("cat <<E{x}", True),
    ('cat <<E" F" > f', True),
    ("cat <<E] > f", True),
    ("echo a[1<<true]{x} > f", True),  # `true]{x}`, #557
    ("echo a[1 <<true] > f", True),  # a `[` of another word
    ("cat <<EOF", False),
    ("cat <<'EOF' | tee f", False),
    ("x=$(cat <<EOF)", False),
    ("cat <<EOF;", False),
    ('cat <<"E"OF', False),  # #515's `partly_quoted_delimiter`
    ("cat <<$E", False),  # `unreadable_delimiter`'s
    ("cat <<<E{x}", False),
    ("echo a[1<<true] > f", True),  # `true]`, #557
    ("echo a[1<<b<<true] > f", True),  # `true]`, #557
    ("cat <<E{x}$y", False),  # `unreadable_delimiter`'s
    ("cat <<E{x}; cat <<$E", False),  # the line is `unreadable_delimiter`'s
    ("cat <<E\\OF", False),  # #515's: a backslash outside double quotes is removed
    ("cat <<E<(x)", True),
    ('cat <<E"\\a"', True),
    ("a[1<<E{x}]=x", False),  # a subscript: text to bash
    ('echo "<<E{x}"', False),
])
def test_issue_552_delimiter_runs_on_reads_the_word_bash_takes(text, runs_on):
    assert guard.delimiter_runs_on(text) is runs_on


def test_issue_552_a_delimiter_quoted_in_part_that_runs_on_is_reported_once():
    # `partly_quoted_delimiter` (#515) names it already: one finding, its own.
    found = _delimiter_findings(['cat <<"E"F{x} > /dev/null', "EF{x}"])
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(1, guard.PARTLY_QUOTED_NAME)]
    assert "quoted in part" in found[0][1]


@pytest.mark.parametrize("opener", ["cat <<E{x}$y", "cat <<E@`true`", "cat <<E:\\ F"])
def test_issue_552_a_delimiter_that_also_holds_a_dollar_keeps_its_finding_of_before(opener):
    # Refused before #552 for the `$`, the backtick or the backslash-quoted
    # blank (#532, #542): the same finding, once.
    [(line, message)] = _delimiter_findings([opener, "hello"])
    assert line == 1
    assert message.startswith("`<heredoc delimiter>`: this heredoc's delimiter holds a '$', a backtick")


# --- #552 review ------------------------------------------------------------


@pytest.mark.parametrize("lines", [
    ["cat <<E<(x) > /dev/null", "E<(x)", 'echo "$VALUE"', "E"],
    ["cat <<E>(x) > /dev/null", "E>(x)", 'echo "$VALUE"', "E"],
    ["cat <<-E<(x) > /dev/null", "E<(x)", 'echo "$VALUE"', "E"],
    ["cat <<'E'<(x) > /dev/null", "E<(x)", 'echo "$VALUE"', "E"],
    ["cat <<E<(a b) > /dev/null", "E<(a b)", 'echo "$VALUE"', "E"],
    ["cat <<E<(x)y > /dev/null", "E<(x)y", 'echo "$VALUE"', "E"],
    ["cat <<E\\", "<(x) > /dev/null", "E<(x)", 'echo "$VALUE"', "E"],
])
def test_issue_552_a_process_substitution_after_the_name_runs_on(lines):
    # bash reads `<(x)` as part of the word: the heredoc ends on `E<(x)`,
    # and `echo` prints the value.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


@pytest.mark.parametrize("word, delimiter", [
    ('E"\\a"', "E\\a"), ('E"a\\b"', "Ea\\b"), ('E"\\."', "E\\."), ("'E'\"\\a\"", "E\\a"), ('-E"\\x"', "E\\x"),
])
def test_issue_552_a_backslash_kept_between_double_quotes_runs_on(word, delimiter):
    # bash removes a backslash between double quotes only before `$`, a
    # backtick, `"`, `\` or a line end: `<<E"\a"` ends on `E\a`.
    assert guard.PARTLY_QUOTED_NAME in audit_lines([f"cat <<{word} > /dev/null", delimiter, 'echo "$VALUE"', "E"])


@pytest.mark.parametrize("refused, advised", [
    (["cat <<E<(x) > /dev/null", "E<(x)"], ["cat <<'EX' > /dev/null", "EX"]),
    (['cat <<E"\\a" > /dev/null', "E\\a"], ["cat <<'EA' > /dev/null", "EA"]),
])
def test_issue_552_a_process_substitution_or_kept_backslash_is_refused_although_harmless(refused, advised):
    found = _delimiter_findings(refused)
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(1, guard.PARTLY_QUOTED_NAME)]
    assert audit_lines(advised) == []


@pytest.mark.parametrize("lines", [
    ["cat <<'EOF' >(tee f)", "hi", "EOF"],
    ["cat <<'EOF' <(true)", "hi", "EOF"],
])
def test_issue_552_a_process_substitution_after_a_blank_is_a_word_of_its_own(lines):
    assert audit_lines(lines) == []


def test_issue_552_a_bracket_that_is_a_word_of_its_own_before_the_operator_is_refused():
    # bash reads `[` as a word of its own: the heredoc ends on `E]{x}`, and
    # `echo` prints the value. A gap ("Not covered") until #557.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(["echo [<<E]{x} > /dev/null", "E]{x}", 'echo "$VALUE"', "E"])


def test_issue_552_a_bracket_open_over_several_heredoc_operators_is_refused_for_both():
    # Two heredocs (`b`, `true]`) to bash: refused as before, and since #557
    # for the delimiter `true]` too.
    found = audit_lines(["echo a[1<<b<<true] > /dev/null", "b", "true]"])
    assert sorted(found) == sorted([guard.HEREDOC_OPENER_NAME, guard.PARTLY_QUOTED_NAME])


@pytest.mark.parametrize("lines", [
    ["cat <<E:\\ ", "hello"],
    ['cat <<E"\\', 'a"', "x"],
])
def test_issue_552_a_line_another_reading_refuses_is_reported_once(lines):
    # The line readings join `cat <<E:\ ` at the backslash, bash doesn't;
    # each reading refuses the delimiter, the finding is reported once.
    found = _delimiter_findings(lines)
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(1, guard.PARTLY_QUOTED_NAME)]
    assert not found[0][1].startswith(guard.RUNS_ON_FINDING)


@pytest.mark.parametrize("line", [
    lambda n: "cat " + "<<E{x} " * n,
    lambda n: 'echo "' + "<<E{x} " * n + '"',
])
def test_issue_552_many_heredoc_operators_that_run_on_are_read_in_linear_time(line):
    # Each running-on `<<` asked `stray_at` once more: 4.3 s at 16000 for
    # `delimiter_faults` alone, growing 2.5-4x per doubling; read once since.
    import time
    start = time.monotonic()
    assert guard.delimiter_faults(line(16000)) in ((False, True), (False, False))
    assert time.monotonic() - start < 2


# --- #557 -------------------------------------------------------------------
# A `]` in a heredoc delimiter word that closes a `[` standing before the
# `<<`: bash ends the heredoc on the whole word (`true]`, `E]{x}`), the guard
# ended it on the name (`true`, `E`) and read a print between the two as
# heredoc data. Refused since #557, as every other word that runs on (#552).


@pytest.mark.parametrize("lines", [
    ["echo a[1<<true] > /dev/null", "true]", 'echo "$VALUE"', "true"],
    ["echo a[1<<true]{x} > /dev/null", "true]{x}", 'echo "$VALUE"', "true"],
    [": >/dev/null a[1<<'true']=x", "true]=x", 'echo "$VALUE"', "true"],
    ["coproc : >/dev/null a[1<<'true']=x", "true]=x", 'echo "$VALUE"', "true"],
    ["case x in x) echo a[1<<true] > /dev/null", "true]", 'echo "$VALUE"', "true", ";; esac"],
    ["echo -- a[1<<true] > /dev/null", "true]", 'echo "$VALUE"', "true"],
    ["echo [<<E]{x} > /dev/null", "E]{x}", 'echo "$VALUE"', "E"],
    ['echo "["<<E] > /dev/null', "E]", 'echo "$VALUE"', "E"],
    ["echo \\[<<E]@ > /dev/null", "E]@", 'echo "$VALUE"', "E"],
    ["echo ${x:-[}<<E] > /dev/null", "E]", 'echo "$VALUE"', "E"],
    ["echo [<<'E'] > /dev/null", "E]", 'echo "$VALUE"', "E"],
    ["echo [<<-E] > /dev/null", "E]", 'echo "$VALUE"', "E"],
    [": [[<<E]] > /dev/null", "E]]", 'echo "$VALUE"', "E"],
    ["echo a[1<<true\\", "] > /dev/null", "true]", 'echo "$VALUE"', "true"],
    ["echo [<<E\\", "]{x} > /dev/null", "E]{x}", 'echo "$VALUE"', "E"],
    ["echo a[1<\\", "<true] > /dev/null", "true]", 'echo "$VALUE"', "true"],
])
def test_issue_557_a_delimiter_with_a_bracket_that_closes_one_before_the_operator_is_refused(lines):
    # bash opens the heredoc on the whole word and prints the value in each.
    assert guard.PARTLY_QUOTED_NAME in audit_lines(lines)


@pytest.mark.parametrize("text", [
    "echo a[1<<true] > f",
    "echo a[1<<true]{x} > f",
    ": >f a[1<<'true']=x",
    "echo [<<E]{x}",
    'echo "["<<E]',
    "echo \\[<<E]@",
    ": [[<<E]]",
])
def test_issue_557_delimiter_runs_on_reads_a_bracket_after_the_name(text):
    assert guard.delimiter_runs_on(text) is True


@pytest.mark.parametrize("refused, advised", [
    (["echo a[1<<true] > /dev/null", "true]"], ["echo a[1] <<'EOF' > /dev/null", "EOF"]),
    (["echo [<<E]{x} > /dev/null", "E]{x}"], ["echo [ <<'EOF' > /dev/null", "EOF"]),
    ([": >/dev/null a[1<<'true']=x", "true]=x"], [": >/dev/null a[1]=x <<'EOF'", "EOF"]),
])
def test_issue_557_a_delimiter_with_a_bracket_is_refused_although_harmless(refused, advised):
    # Refused although harmless ("Refused although harmless", #557): bash
    # ends the heredoc on the delimiter line, and nothing prints.
    found = _delimiter_findings(refused)
    assert [(line, msg.split("`")[1]) for line, msg in found] == [(1, guard.PARTLY_QUOTED_NAME)]
    assert found[0][1].startswith(guard.RUNS_ON_FINDING)
    assert audit_lines(advised) == []


@pytest.mark.parametrize("lines", [
    ["x=\\", "1 a[1<<E]=x"],
    ["a\\", "[1<<E]=x"],
    ["ti\\", "me a[1<<E]=x"],
    ["{fd}\\", ">/dev/null a[1<<'E']=x"],
])
def test_issue_557_a_subscript_after_a_line_continuation_inside_a_word_is_refused_although_harmless(lines):
    # bash joins the lines with nothing (`x=1 a[1<<E]=x`, `a[1<<E]=x`, `time
    # a[1<<E]=x`, `{fd}>/dev/null a[1<<E]=x`) and opens no heredoc there: the
    # `<<` is a shift in the subscript. The guard's line reading joins them
    # with a space, where `a[1<<E]` is an argument and `E]=x` a delimiter
    # that runs on: refused although harmless ("Refused although harmless",
    # #557), as such a line with any other word after the `<<` was before
    # (`a[1<<2]`, `a[1<<E+1]`).
    assert audit_lines(lines) == [guard.PARTLY_QUOTED_NAME]


@pytest.mark.parametrize("line", [
    "a[1<<E]=x",
    "a=([1<<E]=x)",
    ": ${a[1<<E]}",
    ": ${a[1<<E]:-x}",
    "(( x = 1<<E ))",
    ": $(( 1<<E ))",
    ": $[ 1<<E ]",
    'let "x=1<<2"',
    "coproc : a[1<<'E']=x",
    "case x in x) a[1<<E]=x;; esac",
    "{fd}>/dev/null a[1<<E]=x",
])
def test_issue_557_a_shift_bash_reads_in_a_subscript_or_arithmetic_has_no_finding(line):
    # bash opens no heredoc on these lines (`stray_at`): no finding, as before.
    assert guard.delimiter_faults(line) == (False, False)
    assert audit_lines([line]) == []


# --- #553 -------------------------------------------------------------------
# One shell line of many statements: `_logged_prints` read the whole line once
# more per pipeline of it -- its process substitutions (`process_substitutions`),
# the two blanked texts `print_words` reads, every print of the line -- and
# `redirected_groups` the statements before each one. Each is read once per
# line since #553, and every pipeline takes its share by position.


@pytest.mark.parametrize("statement", [
    '/bin/echo "$VALUE"; ',
    'echo "$VALUE"; ',
    '//bin/echo "$VALUE"; ',
    'echo "$VALUE" && ',
    'cat <(echo "$VALUE"); ',
])
def test_issue_553_many_prints_on_one_line_are_read_in_linear_time(statement):
    # Quadratic before: 3 s at 500, 12 s at 1000, 46 s at 2000 and minutes at
    # 4000 for the first three on an idle machine; 2 to 4 s at 4000 since.
    # Refused as before: every print of the line is one of the value.
    import time
    start = time.monotonic()
    assert audit_lines([statement * 4000 + "true"]) == ["VALUE", "<leading value>"]
    assert time.monotonic() - start < 30


def test_issue_553_many_closing_parentheses_that_close_nothing_are_read_in_linear_time():
    # Each `)` ends a pipeline of the line, and each pipeline read the line's
    # process substitutions again: 4 s at 2000, 15 s at 4000 and over a
    # minute at 8000; 2 to 4 s at 16000 since. No finding, as before.
    import time
    start = time.monotonic()
    assert audit_lines([")" * 16000]) == []
    assert time.monotonic() - start < 30


def test_issue_553_each_pipeline_of_a_line_reads_its_own_prints_and_process_substitutions():
    # The prints and the process substitutions of a line are read once and
    # handed to the pipeline they stand in: found where they were before, each
    # with its own pipeline's destination -- `echo a > f` and a `<(...)` read
    # by `read` are no log prints, a print in a `>(...)` or in a `<(...)` read
    # by `cat` is, and so is one after an array literal.
    line = ('echo a > f; echo "$V"; cat <(echo "$W") && true > >(printf x) | cat; '
            'read -r y < <(echo "$Z"); x=(echo q) /bin/echo "$U"')
    assert [(m.group(1), m.start(1), end) for m, end in guard.logged_prints(line)] == [
        ("echo", 12, 21), ("echo", 29, 38), ("printf", 52, 60), ("echo", 106, 120)]
    # Per pipeline too where a group, a subshell or a file redirect decides.
    line = ('cat <(echo "$A"); cat <(echo "$B") > f; { cat <(echo "$C"); } > f; ( cat <(echo "$D") ); '
            'echo "$E" | cat <(echo "$F") > f')
    assert [(m.group(1), m.start(1), end) for m, end in guard.logged_prints(line)] == [
        ("echo", 6, 15), ("echo", 75, 84), ("echo", 89, 121), ("echo", 107, 116)]


@pytest.mark.parametrize(("lines", "redirected", "summary", "names"), [
    # The group's opener starts its line and its closer ends it: taken out of
    # the log rule, read by the summary rule.
    (['{ echo "$VALUE"; } >> "$GITHUB_STEP_SUMMARY"'], {0}, {0}, ["VALUE"]),
    # A statement before the opener, or after the closer: the line stays a
    # log line as well.
    (['echo "$VALUE"; { echo a; } >> "$GITHUB_STEP_SUMMARY"'], set(), {0}, ["VALUE", "<leading value>", "VALUE"]),
    (['{ echo a; } >> "$GITHUB_STEP_SUMMARY"; echo "$VALUE"'], set(), {0}, ["VALUE", "<leading value>", "VALUE"]),
    (["true; true; { echo a", 'echo b; } >> "$GITHUB_STEP_SUMMARY"'], {1}, {0, 1}, []),
    # Only empty statements before the opener: it starts its line.
    (['; { echo "$VALUE"', 'echo b; } >> "$GITHUB_STEP_SUMMARY"'], {0, 1}, {0, 1}, ["VALUE"]),
])
def test_issue_553_a_group_opener_after_other_statements_on_its_line_is_read_as_before(lines, redirected, summary,
                                                                                       names):
    # `redirected_groups` carries whether a statement stands before the
    # opener on its line, instead of reading the line's earlier statements
    # once per statement: the same sets and findings as before #553.
    assert guard.redirected_groups(guard.logical_lines(lines)) == (redirected, set(), summary, set())
    assert audit_lines(lines) == names


# --- #560 -------------------------------------------------------------------
# One shell line of many shifts whose words run on (`a[1<<E]=x`, the word
# `E]=x`): `delimiter_faults` asks `stray_at` about each, and `stray_at` read
# the whole text before the `<<` again -- counted its `((` and `))`, looked
# for a `$[`, a backtick and a `[`, and copied it for each walk. Since #560
# that is counted once per text (`_stray_marks`) and walked in place
# (`upto`); every reading is the one before.

SHIFTS_560 = {
    "subscripts": lambda n: "a[1<<E]=x " * n,
    "subscripts, a number": lambda n: "a[1<<2]=x " * n,
    "subscripts, a sum": lambda n: "a[1<<E+1]=x " * n,
    "case arms": lambda n: "case x in " + "x) a[1<<E]=x;; " * n + "esac",
    "one subscript": lambda n: "a[" + "b[1<<E]+" * n + "1]=x",
    "$((": lambda n: ": $(( " + "a[1<<E]+" * n + "1 ))",
    "$[": lambda n: ": $[ " + "a[1<<E]+" * n + "1 ]",
    "backtick": lambda n: ": `" + "a[1<<E]=x " * n + "`",
    "array literal": lambda n: "a=(" + "[1<<E]=x " * n + ")",
}


@pytest.mark.parametrize(("form", "n"), [(form, 256000 if form == "$((" else 128000) for form in sorted(SHIFTS_560)])
def test_issue_560_many_shifts_whose_words_run_on_are_read_in_linear_time(form, n):
    # Before: growing 3 to 4x per doubling -- 31 s at 64000 for the first on
    # an idle machine, 11 s for the `$((` and 16 s for the `$[`, so a minute
    # and more at these counts (55 s for the `$[`); 3 to 8 s since, growing
    # 2x per doubling. No heredoc opens on these lines.
    import time
    line = SHIFTS_560[form](n)
    start = time.monotonic()
    assert guard.delimiter_faults(line) == (False, False)
    assert time.monotonic() - start < 30


@pytest.mark.parametrize(("form", "found"), [
    ("subscripts", [guard.HEREDOC_OPENER_NAME]),
    ("subscripts, a number", []),
    ("subscripts, a sum", [guard.HEREDOC_OPENER_NAME]),
    ("case arms", [guard.HEREDOC_OPENER_NAME]),
    ("one subscript", [guard.HEREDOC_OPENER_NAME]),
    ("$((", [guard.HEREDOC_OPENER_NAME]),
    ("$[", [guard.HEREDOC_OPENER_NAME]),
    ("backtick", [guard.HEREDOC_OPENER_NAME]),
    ("array literal", [guard.HEREDOC_OPENER_NAME]),
])
def test_issue_560_a_line_of_many_shifts_is_read_as_before(form, found):
    # No delimiter finding, as before; the line is refused where the guard
    # reads more than one `<<` with a name on it, as before too.
    line = SHIFTS_560[form](50)
    assert guard.delimiter_faults(line) == (False, False)
    assert audit_lines([line]) == found


STRAY_560 = [
    "a[1<<E]=x a[1<<E]=x",
    "case x in x) a[1<<E]=x;; y) cat <<E;; esac",
    ": $(( (1)<<E )) (( 1<<E )) ((cd a) ) && cat <<E",
    ": $[ a[1<<E] ] $[ $(( 1<<E )) ] <<E",
    ": `a[1<<E]=x` `cat <<E` \\`<<E",
    "a=([1<<E]=x) echo a[1<<E] > f",
    ": \\<<E \\\\<<E ((( <<E ))) (((( <<E )))) $[<<E",
    'echo "<<E" # <<E',
    ": `: # <<E` <<E >&- <<E",
    "x=$'a\\'<<E' <<E $(cat <<E) <(cat <<E) ${x:-<<E}",
]


@pytest.mark.parametrize("text", STRAY_560)
def test_issue_560_what_stray_at_asks_of_the_text_before_is_counted_as_before(text):
    # `_stray_marks` against the text read again for every index.
    opened, closed, bracket, backtick, subscript = guard._stray_marks(text)
    assert (bracket, backtick, subscript) == (text.find("$["), "`" in text, "[" in text)
    for at in range(len(text) + 2):
        assert sum(end <= at for end in opened) == text.count("((", 0, at)
        assert sum(end <= at for end in closed) == text.count("))", 0, at)
        assert (0 <= bracket <= at - 2) is ("$[" in text[:at])
        assert bool(opened and opened[0] <= at) is ("((" in text[:at])


@pytest.mark.parametrize("text", STRAY_560)
@pytest.mark.parametrize("stack", [(), ("`",), ("((",), ("s[",), ('"',)])
def test_issue_560_a_walk_in_place_reads_what_a_walk_of_the_copied_prefix_reads(text, stack):
    walks = (guard.arithmetic_walk, guard.nested_walk, guard.nested_arithmetic_walk, guard.nested_quote_walk)
    for walk in walks:
        for at in range(len(text) + 2):
            sliced = walk(text[:at], stack)
            assert walk(text, stack, upto=at) == sliced
            assert guard.walk_prefix(walk, text, at, stack) == sliced


# --- a carriage return (#554) -----------------------------------------------

CR_554 = guard.CARRIAGE_RETURN_NAME


def lines_554(lines: list[str]) -> list[tuple[int, str]]:
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    return sorted((f["line"], f["message"].split("`")[1]) for f in guard.audit_body(body, entries=()))


def test_issue_554_a_heredoc_whose_lines_end_in_a_carriage_return_is_refused():
    # bash ends the heredoc on `D\r` and runs the line after it, which
    # prints; the guard's name is `D`, and it read the print as data.
    found = lines_554(["cat <<'D'\r", "D\r", 'echo "$VALUE"\r'])
    assert [line for line, name in found if name == CR_554] == [1, 2, 3]
    # As since #552: the delimiter's word runs on with the carriage return.
    assert (1, guard.PARTLY_QUOTED_NAME) in found


def test_issue_554_the_double_quoted_scalar_is_read_through_the_workflow(tmp_path):
    # The form's only way into a body: a workflow file's own CRLF line ends
    # are line feeds to YAML, a `\r` escape in a double-quoted scalar isn't.
    text = ("name: W\non:\n  workflow_call:\njobs:\n  job:\n    runs-on: ubuntu-latest\n    steps:\n"
            "      - name: Step\n        env:\n          VALUE: ${{ inputs.value }}\n"
            '        run: "cat <<\'D\'\\r\\nD\\r\\necho \\"$VALUE\\"\\r\\n"\n')
    write(tmp_path, ".github/workflows/reusable-w.yaml", text)
    [body] = guard.step_bodies(".github/workflows/reusable-w.yaml", text)
    assert body.lines == ["cat <<'D'\r", "D\r", 'echo "$VALUE"\r', ""]
    found = names(tmp_path)
    assert [name for _, name in found].count(CR_554) == 3
    assert {line for line, name in found if name == CR_554} == {body.first_line, body.first_line + 1,
                                                                body.first_line + 2}


def test_issue_554_a_workflow_with_crlf_line_ends_is_read_as_before(tmp_path):
    run = "cat <<'D' > /dev/null\ntext\nD\necho \"x $VALUE\""
    write(tmp_path, ".github/workflows/reusable-w.yaml", workflow(run))
    plain = names(tmp_path)
    path = tmp_path / ".github/workflows/reusable-w.yaml"
    path.write_bytes(workflow(run).replace("\n", "\r\n").encode())
    assert names(tmp_path) == plain == [(15, "VALUE")]


ACTION_554 = ("name: a\nruns:\n  using: composite\n  steps:\n"
              "    - run: bash \"$GITHUB_ACTION_PATH/run.sh\"\n      shell: bash\n")


def test_issue_554_a_shell_file_keeps_its_carriage_returns(tmp_path):
    # Mixed line ends: bash reads `D\r` as a line of the first heredoc, the
    # opener of `X` as its data too, ends it on `D` and runs the print. Read
    # with every line end a line feed, the print was the data of `X`.
    write(tmp_path, "actions/a/action.yml", ACTION_554)
    script = "cat > /dev/null <<'D'\nD\r\ncat > /dev/null <<'X'\nD\necho \"x $VALUE\"\nX\n"
    (tmp_path / "actions/a/run.sh").write_bytes(script.encode())
    assert (2, CR_554) in names(tmp_path)


def test_issue_554_a_shell_file_with_crlf_line_ends_is_refused_on_every_line(tmp_path):
    write(tmp_path, "actions/a/action.yml", ACTION_554)
    (tmp_path / "actions/a/run.sh").write_bytes(b"set -eu\r\necho ok\r\n")
    assert names(tmp_path) == [(1, CR_554), (2, CR_554)]
    (tmp_path / "actions/a/run.sh").write_bytes(b"set -eu\necho ok\n")
    assert names(tmp_path) == []


def test_issue_554_a_shell_file_is_not_split_at_a_lone_carriage_return(tmp_path):
    # bash reads one line here: `x\rD\recho ...` is data of the heredoc, which
    # ends on `D`. Split at each carriage return, the print was a statement.
    write(tmp_path, "actions/a/action.yml", ACTION_554)
    (tmp_path / "actions/a/run.sh").write_bytes(b"cat > /dev/null <<'D'\nx\rD\recho \"x $VALUE\"\nD\n")
    assert names(tmp_path) == []
    # As the file's line ends, they leave bash one line, a heredoc opened on it.
    (tmp_path / "actions/a/run.sh").write_bytes(b"cat <<'D'\rD\recho \"x $VALUE\"\r")
    assert [line for line, name in names(tmp_path) if name == CR_554] == [1]


def test_issue_554_a_shell_file_that_is_not_utf_8_is_one_finding_without_a_traceback(tmp_path, capsys):
    write(tmp_path, "actions/a/action.yml", ACTION_554)
    (tmp_path / "actions/a/run.sh").write_bytes(b"\xff\xfe broken\r\n")
    assert guard.main(["--root", str(tmp_path)]) == 1
    [line] = output_lines(capsys)
    assert line.startswith("::error file=actions/a/run.sh") and "could not be read or parsed" in line
    assert "Traceback" not in line


@pytest.mark.parametrize(("lines", "refused"), [
    # The opener's delimiter is `D\r`: no line ends the heredoc, bash reads
    # the rest as its data (and expands it, the delimiter unquoted).
    (["cat <<'D'\r", "D", 'echo "$VALUE"'], [1]),
    (["cat <<D\r", "D", 'echo "$VALUE"'], [1]),
    # The opener's delimiter is `D`: `D\r` is a line of the heredoc.
    (["cat <<'D'", "D\r", 'echo "$VALUE"'], [2]),
    (["cat <<D", "D\r", 'echo "$VALUE"'], [2]),
    (["cat > /dev/null <<D", "D\r", 'echo "$VALUE"', "D"], [2]),
    (["cat <<-'D'\r", "\tD\r", 'echo "$VALUE"\r'], [1, 2, 3]),
    # A blank ends the word: the delimiter is `D`, the carriage return an
    # argument of `cat`.
    (["cat <<'D' \r", "D\r", 'echo "$VALUE"', "D"], [1, 2]),
])
def test_issue_554_mixed_line_ends_are_refused_on_each_line_with_a_carriage_return(lines, refused):
    assert [line for line, name in lines_554(lines) if name == CR_554] == refused


@pytest.mark.parametrize("lines", [
    # An escaped carriage return, no line continuation: the print reaches
    # the log, `> /dev/null` is a command of its own.
    ['echo "x $VALUE" \\\r', "> /dev/null"],
    # One word, which bash names in its `command not found`.
    [guard.SHELL_SHOWN, 'echo "x $(shown\r"$VALUE")"'],
    # Python and Node end a line at a lone carriage return.
    ["python3 - <<'PY'", "import os", "# c\rprint('x', os.environ['VALUE'])", "PY"],
    ["node - <<'JS'", "// c\rconsole.log('x', process.env.VALUE)", "JS"],
    ['echo "x $VALUE"\r'],
])
def test_issue_554_a_carriage_return_in_a_line_that_prints_is_refused(lines):
    assert CR_554 in [name for _, name in lines_554(lines)]


@pytest.mark.parametrize(("lines", "refused"), [
    (["true\r"], [1]),
    (["# note\r", "true"], [1]),
    (["true", "\r", "true"], [2]),
    (["echo ok\r"], [1]),
    (['echo "a\rb"'], [1]),
    (['echo "x $VALUE" > /dev/null\r'], [1]),
    (["cat <<EOF", "a\rb", "EOF"], [2]),
    (["python3 - <<'PY'", 'print("a")\r', "PY"], [2]),
    (["node - <<'JS'", 'console.log("a")\r', "JS"], [2]),
    (["cat <<'D'\r", "text\r", "D\r"], [1, 2, 3]),
    (["cat <<E\\\r", "text\r", "E\r"], [1, 2, 3]),
    # A quoted heredoc's line with one at its start or end, blanks aside.
    (["cat <<'EOF' > f", "text\r", "EOF"], [2]),
    (["cat <<'EOF' > f", "\rtext", "EOF"], [2]),
    (["cat <<'EOF' > f", "a\rb \r\t", "EOF"], [2]),
    (["cat <<-'EOF' > f", "\t\rtext", "\tEOF"], [2]),
])
def test_issue_554_refused_although_harmless(lines, refused):
    found = lines_554(lines)
    assert [line for line, name in found if name == CR_554] == refused
    # Nothing else is refused but the opener's delimiter, as before #554.
    assert {name for _, name in found} <= {CR_554, guard.PARTLY_QUOTED_NAME}


@pytest.mark.parametrize("lines", [
    ["cat <<'EOF'", "a\rb", "EOF"],
    ["cat <<'EOF' >> \"$GITHUB_OUTPUT\"", "k=a\rb $VALUE", "EOF"],
    ["cat <<-\"EOF\"", "\ta \r b", "\tEOF", "true"],
    ["cat <<\\EOF", "a\r\rb", "EOF"],
])
def test_issue_554_a_carriage_return_inside_a_line_of_quoted_heredoc_data_is_read_as_before(lines):
    assert lines_554(lines) == []


def test_issue_554_a_carriage_return_is_read_in_every_reading_of_the_body():
    # The line is data in the reading that takes the `<<` in the quote for
    # an opener, and a statement in bash's.
    lines = ['echo "use <<\'E\'" > /dev/null', 'echo "x $(echo a\rb)" > /dev/null', "E"]
    assert (2, CR_554) in lines_554(lines)


def test_issue_554_a_body_without_a_carriage_return_is_read_as_before():
    assert guard.carriage_return_lines(["cat <<'D'", "a", "D", "true"], []) == []
    assert lines_554(["cat <<'D'", "D", 'echo "$VALUE"']) == [(3, guard.LEADING), (3, "VALUE")]


# --- #558: an ALLOWED check named where nothing runs it ----------------------

W_558 = ".github/workflows/reusable-w.yaml"
CHECK_558 = 'if [ "$VALUE" = "$ANCHOR" ]; then exit 1; fi'
PRINT_558 = 'echo "v=$VALUE"'
# The lines before the print, by form: none of them runs a check in bash.
NO_CHECK_558 = {
    "unquoted heredoc": ["cat > f <<EOF", CHECK_558, "EOF"],
    "quoted heredoc": ["cat > f <<'EOF'", CHECK_558, "EOF"],
    "tab-stripped heredoc": ["cat > f <<-'EOF'", "\t" + CHECK_558, "\tEOF"],
    "no-op argument, quoted": [": 'ANCHOR'"],
    "no-op argument, bare": [": ANCHOR"],
    "no-op argument, the check's own text": [': if [ "$VALUE" = "$ANCHOR" ]'],
    "true": ["true ANCHOR"],
    "false": ["false ANCHOR || :"],
    "no-op after a reserved word": ["if true 'ANCHOR'; then :; fi"],
    "no-op after !": ["! : ANCHOR"],
    "no-op in a group": ["{ : ANCHOR; }"],
    "trailing comment of a no-op": ["true # ANCHOR"],
    "trailing comment of a command": ['[ "$VALUE" = x ] && exit 1 # ANCHOR'],
    "python trailing comment": ["python3 - <<'PY'", "pass  # ANCHOR", "PY"],
    "node trailing comment": ["node - <<'JS'", "void 0 // ANCHOR", "JS"],
    "node block comment": ["node - <<'JS'", "void 0 /* ANCHOR */", "JS"],
    # #558 review: `time` before the no-op, as `assignments` reads it, and a
    # redirect right after its name.
    "no-op after time": ["time : ANCHOR"],
    "no-op after time -p": ["time -p : ANCHOR"],
    "no-op after time -p --": ["time -p -- true ANCHOR"],
    "no-op with a redirect on its name": ["true>f ANCHOR"],
}
# A no-op only in the reading bash takes: its argument's quote goes on over
# the lines, or the line before ends in an even run of backslashes.
NO_CHECK_IN_ONE_READING_558 = {
    "no-op argument quoted over lines": [": '", CHECK_558, "'"],
    "no-op below an escaped backslash": ["echo ok \\\\", ": ANCHOR"],
    # The comment begins after the string's real close (#569).
    "comment after an escaped quote": ["echo $'\\'' > /dev/null # ANCHOR'"],
}
# The lines before the print that do run a check: the entry holds.
CHECK_LINES_558 = {
    "one line": [CHECK_558],
    "a block": ['if [ "$VALUE" = "$ANCHOR" ]; then', "  exit 1", "fi"],
    "a test and an exit": ['[ "$VALUE" != "$ANCHOR" ] || exit 1'],
    "after a no-op on the line": ["true; " + CHECK_558],
    "before a no-op on the line": [CHECK_558 + "; : 'ANCHOR'"],
    "with a trailing comment": [CHECK_558 + " # ANCHOR"],
    "below a no-op that names it": [": 'ANCHOR'", CHECK_558],
    "below a heredoc that names it": ["cat > f <<'EOF'", "ANCHOR", "EOF", CHECK_558],
    "piped from a no-op": [": | " + CHECK_558],
}
# Checks bash does run, which the guard no longer reads as one ("Refused
# although harmless", #558).
HARMLESS_558 = {
    # These five held before #572: the guard can't tell that a heredoc's
    # command runs it, nor that a command other than a test checks anything.
    "python": ["python3 - <<'PY'", "import os, sys",
               'sys.exit(os.environ["VALUE"] == os.environ["ANCHOR"])  # refuse', "PY"],
    "python, a # inside a string": ["python3 - <<'PY'", "import os, sys",
                                    'sys.exit("# x" and os.environ["VALUE"] == os.environ["ANCHOR"])', "PY"],
    "node": ["node - <<'JS'", "/* refuse */ if (process.env.VALUE === process.env.ANCHOR) process.exit(1) // x",
             "JS"],
    # A quoted word or a substitution before a no-op's name is the command.
    "a quoted command word before true": ['"$check" true "$ANCHOR" || exit 1'],
    "a substitution before true": ['$(echo test) true != "$ANCHOR" || exit 1'],
    "an inner shell's heredoc": ["bash <<'EOF'", CHECK_558, "EOF"],
    "an inner shell's heredoc, -s": ["bash -s <<'EOF'", CHECK_558, "EOF"],
    "sh's heredoc": ["sh <<'EOF'", CHECK_558, "EOF"],
    "a no-op's expansion": [': "${ANCHOR:?}"'],
    "a no-op's substitution": ['true "$(if [ "$VALUE" = "$ANCHOR" ]; then kill $$; fi)"'],
    "python, a # in a string from the line before": [
        "python3 - <<'PY'", "import os, sys", 'x = """',
        'a # """; sys.exit(os.environ["VALUE"] == os.environ["ANCHOR"])', "PY"],
    "node, // in a regex's class": [
        "node - <<'JS'", 'if (/[ //]/.test(" ") && process.env.VALUE === process.env.ANCHOR) process.exit(1)', "JS"],
    # One reading takes the `<<` that is text to bash for a heredoc opener
    # and holds the check as its data.
    "a stray << in a quote": ['echo "x <<\'true\'"', CHECK_558, "true"],
    "a stray << in a comment": ["echo ok # <<'true'", CHECK_558, "true"],
}
LENGTH_558 = "[ ${#VALUE} -le 40 ]"
HEX_558 = 'if [[ ! "$VALUE" =~ ^(#[0-9a-f]{6}|x)$ ]]; then'
# (the lines before the print, the entry's check text): checks bash runs
# whose text goes over a no-op's statement or over a `#` the guard reads as
# a comment's start.
HARMLESS_TEXT_558 = [
    ([LENGTH_558 + " || false"], LENGTH_558 + " || false"),
    ([LENGTH_558 + " || false"], "|| false"),
    (["true && " + LENGTH_558], "true && " + LENGTH_558),
    (["if true; then " + LENGTH_558 + " || exit 1; fi"], "if true; then " + LENGTH_558),
    (["if ! " + LENGTH_558 + "; then false; fi"], "then false; fi"),
    (["while :; do " + LENGTH_558 + " || exit 1; break; done"], "while :; do " + LENGTH_558),
    ([LENGTH_558 + " && : || exit 1"], LENGTH_558 + " && : || exit 1"),
    ([HEX_558 + " exit 1; fi"], HEX_558),
    ([HEX_558.replace("(#[0-9a-f]{6}|x)", "(x|#[0-9a-f]{6})") + " exit 1; fi"],
     HEX_558.replace("(#[0-9a-f]{6}|x)", "(x|#[0-9a-f]{6})")),
    (['x=${VALUE:- #A}; [ "$x" != "$ANCHOR" ] || exit 1'], "ANCHOR"),
]
# Lines that name the check where nothing runs it; they counted until #572.
CLOSED_558 = [
    ["echo 'ANCHOR' > /dev/null"],
    ["x='ANCHOR'"],
    ["if false; then", "  " + CHECK_558, "fi"],
    # A no-op spelled another way.
    ["command true ANCHOR"],
    ['"true" ANCHOR'],
    ["true'' ANCHOR"],
    [':"" ANCHOR'],
    ['""true ANCHOR'],
    ["X=1 : ANCHOR"],
    ["time ! : ANCHOR"],
    ["time -p -p : ANCHOR"],
    ["coproc : ANCHOR"],
    ["> /dev/null : ANCHOR"],
    ["function f { : ANCHOR; }; f"],
    [": ${x/(/ANCHOR}"],
    # A heredoc read as Python's or Node's, or as statements, that nothing runs.
    ["cat > python-notes.txt <<'EOF'", CHECK_558, "EOF"],
    [": python3 - <<'PY'", "ANCHOR", "PY"],
    ["echo python3 - <<'PY' > /dev/null", "ANCHOR", "PY"],
    ["python3 -c 'pass' <<'PY'", "ANCHOR", "PY"],
    [": node - <<'JS'", "ANCHOR", "JS"],
    # A comment the guard doesn't read as one.
    ["node - <<'JS'", "/*", ' * if (process.env.VALUE === "ANCHOR") process.exit(1)', " */", "JS"],
    ["node - <<'JS'", "var x = 1// ANCHOR", "JS"],
    ["node - <<'JS'", "var a = [1]; a[0]// ANCHOR", "JS"],
    ["node - <<'JS'", 'var s = "a"// ANCHOR', "JS"],
    ["node - <<'JS'", "var x = a => a// ANCHOR", "JS"],
    ["node - <<'JS'", "/'/.test('x') // ANCHOR", "JS"],
    ["python3 - <<'PY'", "x = '''a", "b''' # ANCHOR", "PY"],
    ["python3 - <<'PY'", "x = f\"{'\"'}\"  # ANCHOR", "PY"],
]
# Lines that name the check where nothing runs it and still count ("Not
# covered", #558): the second heredoc is read as statements.
GAPS_558 = [
    ["cat <<'A' <<'B' > /dev/null", "x", "A", CHECK_558, "B"],
]


def _after_558(before: list[str], check: str = "ANCHOR") -> tuple[list[str], set]:
    entry = guard.Allowed(W_558, "VALUE", "r", after=check)
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, [*before, PRINT_558], 1)
    used: set = set()
    found = guard.audit_body(body, None, entries=(entry,), used=used)
    return [f["message"].split("`")[1] for f in found], used


def _source_558(origin_lines: list[str], check: str = "ANCHOR") -> tuple[list[str], set]:
    entry = guard.Allowed(W_558, "VALUE", "r", source=("Origin", check))
    origin = guard.Body(W_558, "Origin", {}, [*origin_lines, "true"], 1)
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, [PRINT_558], 1)
    used: set = set()
    found = guard.audit_body(body, [origin, body], entries=(entry,), used=used)
    return [f["message"].split("`")[1] for f in found], used


@pytest.mark.parametrize("form", sorted(NO_CHECK_558))
def test_issue_558_a_check_named_where_nothing_runs_it_satisfies_no_after(form):
    # bash runs no check and prints the value: the entry doesn't hold, and
    # it is reported as unused.
    names_found, used = _after_558(NO_CHECK_558[form])
    assert "VALUE" in names_found
    assert used == set()


@pytest.mark.parametrize("form", sorted(NO_CHECK_558))
def test_issue_558_a_check_named_where_nothing_runs_it_satisfies_no_source(form):
    names_found, used = _source_558(NO_CHECK_558[form])
    assert "VALUE" in names_found
    assert used == set()


@pytest.mark.parametrize("form", sorted(NO_CHECK_IN_ONE_READING_558))
def test_issue_558_a_check_that_one_reading_holds_as_a_no_ops_words_is_no_check(form):
    # What any reading of the body refuses is refused; a `source` check
    # must stand in every reading of its step, so that entry is unused.
    assert "VALUE" in _after_558(NO_CHECK_IN_ONE_READING_558[form])[0]
    names_found, used = _source_558(NO_CHECK_IN_ONE_READING_558[form])
    assert "VALUE" in names_found
    assert used == set()


@pytest.mark.parametrize("form", sorted(CHECK_LINES_558))
def test_issue_558_a_line_that_runs_the_check_still_satisfies_after(form):
    names_found, used = _after_558(CHECK_LINES_558[form])
    assert "VALUE" not in names_found
    assert len(used) == 1


@pytest.mark.parametrize("form", sorted(CHECK_LINES_558))
def test_issue_558_a_line_that_runs_the_check_still_satisfies_source(form):
    names_found, used = _source_558(CHECK_LINES_558[form])
    assert "VALUE" not in names_found
    assert len(used) == 1


@pytest.mark.parametrize("form", sorted(HARMLESS_558))
def test_issue_558_refused_although_harmless(form):
    assert "VALUE" in _after_558(HARMLESS_558[form])[0]
    assert "VALUE" in _source_558(HARMLESS_558[form])[0]


@pytest.mark.parametrize(("before", "check"), HARMLESS_TEXT_558)
def test_issue_558_refused_although_harmless_a_check_text_over_a_no_op_or_a_hash(before, check):
    assert "VALUE" in _after_558(before, check)[0]
    assert "VALUE" in _source_558(before, check)[0]
    # The part that tests, bound alone, holds -- below a loop no longer, whose
    # `break` the guard can't tell (#572).
    if LENGTH_558 in check:
        in_loop = check.startswith("while")
        assert ("VALUE" in _after_558(before, LENGTH_558)[0]) is in_loop
        assert ("VALUE" in _source_558(before, LENGTH_558)[0]) is in_loop


def test_issue_558_refused_although_harmless_a_source_check_below_a_stray_opener():
    # One reading of the step holds every line below the `<<` as heredoc
    # data: a `source` check must stand in every reading of its step. The
    # same lines hold an `after` entry -- that reading holds the print as
    # data too and refuses nothing.
    before = ['echo "use <<\'E\'"', CHECK_558]
    assert "VALUE" in _source_558(before)[0]
    assert "VALUE" not in _after_558(before)[0]


def _units_558(units) -> list[tuple[int, str, str]]:
    return [(u.index, u.text, u.lang) for u in units]


@pytest.mark.parametrize("lines", [
    [CHECK_558, PRINT_558],
    ["echo ok \\\\", ": ANCHOR", PRINT_558],
    [": '", CHECK_558, "'", PRINT_558],
    ['echo "x <<\'true\'"', CHECK_558, "true", PRINT_558],
    ["echo ok # <<'true'", CHECK_558, "true", PRINT_558],
    [": $[ 1<<true ]", CHECK_558, "true", PRINT_558],
    [": \\<<true", CHECK_558, "true", PRINT_558],
    [": `echo \"<<true\"`", CHECK_558, "true", PRINT_558],
    ["a[1<<true]=x", CHECK_558, "true", PRINT_558],
    ["cat <\\", "<E", CHECK_558, "E", PRINT_558],
    ["x=\\", "1 a[1<<true]=x \\\\", CHECK_558, "true", 'y="', PRINT_558, '"'],
])
def test_issue_558_body_readings_are_the_readings_audit_body_takes(lines, monkeypatch):
    seen = []

    class Recording(guard.Checker):
        def __init__(self, *args):
            super().__init__(*args)
            seen.append(_units_558(self.units))

    monkeypatch.setattr(guard, "Checker", Recording)
    guard.audit_body(guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1), None, entries=())
    assert [_units_558(units) for units in guard.body_readings(lines)] == seen


def test_issue_558_a_source_step_is_read_as_a_body_of_its_own():
    # The printing body is read once more with its `<<` opening nothing
    # (STRAY_SKIPPED); the sibling's lines are read with no such flag set,
    # and its stray openers don't land in this body's list.
    entry = guard.Allowed(W_558, "VALUE", "r", source=("Origin", "ANCHOR"))
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"},
                      ['echo "x <<\'true\'" > /dev/null', PRINT_558, "true"], 1)
    alone = guard.audit_body(body, None, entries=())
    for origin_lines, held in (([CHECK_558], True), ([": ANCHOR"], False),
                               (['echo "x <<\'true\'"', CHECK_558, "true"], False)):
        origin = guard.Body(W_558, "Origin", {}, origin_lines, 1)
        found = guard.audit_body(body, [origin, body], entries=(entry,))
        assert ("VALUE" not in [f["message"].split("`")[1] for f in found]) is held
        # Nothing but the entry's findings differs from the body read alone.
        rest = [f for f in found if "`VALUE`" not in f["message"]]
        assert rest == [f for f in alone if "`VALUE`" not in f["message"]]
    taken: list[int] = []
    token = guard.STRAY_TAKEN.set(taken)
    try:
        guard.body_readings(['echo "x <<\'true\'"', "true"])
    finally:
        guard.STRAY_TAKEN.reset(token)
    assert taken == []


def test_issue_558_a_source_step_is_read_once_for_the_bodies_of_its_file(tmp_path, monkeypatch):
    steps = "".join(
        f"      - name: {name}\n        env:\n          VALUE: ${{{{ inputs.value }}}}\n        run: |\n"
        + "".join(f"          {line}\n" for line in lines)
        for name, lines in [("Real", [CHECK_558]), ("No-op", [": ANCHOR"]), *((f"P{i}", [PRINT_558]) for i in range(6))])
    write(tmp_path, REL, "name: W\non:\n  workflow_call:\njobs:\n  job:\n    runs-on: ubuntu-latest\n    steps:\n" + steps)
    calls = []
    readings = guard.body_readings
    monkeypatch.setattr(guard, "body_readings", lambda lines: calls.append(lines[0]) or readings(lines))
    real = guard.Allowed(REL, "VALUE", "r", source=("Real", "ANCHOR"))
    assert guard.audit(tmp_path, (real,)) == ([], [])
    assert calls == [CHECK_558], "the sibling is read once, not once per printing body and reading"
    # A second sibling's answer is its own: no answer is another body's.
    calls.clear()
    no_op = guard.Allowed(REL, "VALUE", "r", source=("No-op", "ANCHOR"))
    findings, stale = guard.audit(tmp_path, (no_op,))
    assert len(findings) == 6 and stale == [no_op] and calls == [": ANCHOR"]
    # Two entries, two siblings, one file: each read once, each answered apart.
    calls.clear()
    assert guard.audit(tmp_path, (no_op, real)) == ([], [no_op])
    assert sorted(calls) == [": ANCHOR", CHECK_558]
    assert guard.SOURCE_MEMO.get() is None, "the memo ends with the file"


def test_issue_558_a_source_step_read_outside_audit_is_read_once_and_anew_when_its_lines_change(monkeypatch):
    calls = []
    readings = guard.body_readings
    monkeypatch.setattr(guard, "body_readings", lambda lines: calls.append(list(lines)) or readings(lines))
    entry = guard.Allowed(W_558, "VALUE", "r", source=("Origin", "ANCHOR"))
    origin = guard.Body(W_558, "Origin", {}, [CHECK_558], 1)
    bodies = [origin, *(guard.Body(W_558, f"P{i}", {"VALUE": "${{ inputs.value }}"}, [PRINT_558], 1) for i in range(4))]
    assert [guard.audit_body(b, bodies, entries=(entry,)) for b in bodies] == [[]] * 5
    assert calls == [[CHECK_558]]
    # The answer is kept beside the lines it was read from: changed lines are read anew.
    origin.lines[0] = ": ANCHOR"
    assert all(guard.audit_body(b, bodies, entries=(entry,)) for b in bodies[1:])
    assert calls == [[CHECK_558], [": ANCHOR"]]
    # It is no part of the body.
    assert origin == guard.Body(W_558, "Origin", {}, [": ANCHOR"], 1) and "checks" not in repr(origin)


def test_issue_558_a_source_check_inside_this_bodys_own_heredoc_is_no_check():
    # The body is its own sibling: its units are read once.
    entry = guard.Allowed(W_558, "VALUE", "r", source=("Step", "ANCHOR"))
    for before, held in ((["cat > f <<'EOF'", CHECK_558, "EOF"], False), ([CHECK_558], True)):
        body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, [*before, PRINT_558], 1)
        found = guard.audit_body(body, None, entries=(entry,), used=set())
        assert ("VALUE" not in [f["message"].split("`")[1] for f in found]) is held


def test_issue_558_an_after_entry_holds_only_below_the_first_line_that_names_the_check_too():
    # As before #558: the block of the first non-comment line naming the
    # check bounds the entry, a heredoc's `if` line too, so no line gains
    # the entry by the new reading.
    before = ["cat > f <<'EOF'", "if ANCHOR", "EOF", "  " + CHECK_558]
    assert "VALUE" not in _after_558(before)[0]
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, [*before, PRINT_558, "fi"], 1)
    entry = guard.Allowed(W_558, "VALUE", "r", after="ANCHOR")
    found = guard.audit_body(body, None, entries=(entry,), used=set())
    assert "VALUE" in [f["message"].split("`")[1] for f in found]


@pytest.mark.parametrize("before", GAPS_558)
def test_issue_558_documented_gap_a_check_named_in_other_text_still_counts(before):
    # bash runs no check here either; the line counts as before #558 ("Not
    # covered").
    assert "VALUE" not in _after_558(before)[0]
    assert "VALUE" not in _source_558(before)[0]


@pytest.mark.parametrize("before", CLOSED_558)
def test_issue_572_a_check_named_in_other_text_or_in_dead_code_no_longer_counts(before):
    for names_found, used in (_after_558(before), _source_558(before)):
        assert "VALUE" in names_found
        assert used == set()


@pytest.mark.parametrize(("lang", "text", "expected"), [
    ("sh", "true # ANCHOR", " " * 5),
    ("sh", "exit 1 # ANCHOR", "exit 1 "),
    ("sh", ": 'ANCHOR'; echo ANCHOR", "          ; echo ANCHOR"),
    ("sh", "if true ANCHOR; then x ANCHOR; fi", "              ; then x ANCHOR; fi"),
    ("sh", "echo 'a # ANCHOR'", "echo 'a # ANCHOR'"),
    ("sh", "time : ANCHOR; x", " " * 13 + "; x"),
    ("sh", "time -p -- true ANCHOR", " " * 22),
    ("sh", "time -x true ANCHOR", "time -x true ANCHOR"),
    ("sh", "true>f ANCHOR", " " * 13),
    ("sh", "true2>f ANCHOR", "true2>f ANCHOR"),
    ("sh", '"$check" true ANCHOR', '"$check" true ANCHOR'),
    ("sh", "$(cmd) : ANCHOR", "$(cmd) : ANCHOR"),
    ("data", "if ANCHOR", ""),
    ("sh-heredoc", "if ANCHOR", ""),
    ("py", "x = '# ANCHOR'  # ANCHOR", "x = '# ANCHOR'          "),
    ("js", "f(/* ANCHOR */ 1) // ANCHOR", "f(" + " " * 12 + " 1)" + " " * 10),
])
def test_issue_558_check_text(lang, text, expected):
    assert guard.check_text(guard.Logical(0, text, lang)) == expected


def test_issue_558_the_repositorys_own_entries_still_hold():
    # 0 findings, 0 stale: every `after` and `source` check of ALLOWED is a
    # shell line that runs it.
    assert guard.audit(REPO_ROOT) == ([], [])


# --- #569: an escaped quote in a `$'...'` string doesn't end it -----------------------

PRINT_569 = 'echo "v=$VALUE"'
HIDDEN_569 = {
    "an escaped quote alone": ["x=$'\\''; " + PRINT_569],
    "an escaped quote in text": ["x=$'a\\'b'; " + PRINT_569],
    "after an escaped backslash": ["x=$'\\\\\\''; " + PRINT_569],
    "in a command's words": [": $'\\'' && " + PRINT_569],
    "in an expansion": ["x=${y:-$'\\''}; " + PRINT_569],
    "in an array": ["x=(a $'\\'' b); " + PRINT_569],
    "in a condition": ["if [[ a != $'\\'' ]]; then " + PRINT_569 + "; fi"],
    "in a case pattern": ["case a in $'\\'') ;; *) " + PRINT_569 + ";; esac"],
    "beside a substitution": ["x=$(: $'\\''; " + PRINT_569 + " >&2)"],
    "inside a backtick": ["x=`: $'\\''; " + PRINT_569 + " >&2`"],
    "before a heredoc's lines": ["cat <<E > f; x=$'\\''; " + PRINT_569, "E"],
    "in a heredoc's substitution": ["cat <<E > f", "it's \"$(x=$'\\''; " + PRINT_569 + " >&2)", "E"],
    "in a heredoc's backtick": ["cat <<E > f", "`x=$'\\''; " + PRINT_569 + " >&2`", "E"],
    "a redirect after it": ["echo \"v=$VALUE\" > f $'\\' #' >&2"],
    "after one in double quotes": ["x=\"$'\"; y=$'\\''; " + PRINT_569],
    "after one a comment holds": [": # $'", "x=$'\\''; " + PRINT_569],
    "after one behind the process id": ["x=$$'a\\'; y=$'\\''; " + PRINT_569],
    "after a string over lines": ["x=$'a", "b'; y=$'\\''; " + PRINT_569],
}


@pytest.mark.parametrize("form", sorted(HIDDEN_569))
def test_issue_569_a_print_after_an_escaped_quote_is_read(form):
    # bash prints the value from each; the guard took the escaped quote for
    # the string's end and the print for quoted text.
    assert "VALUE" in audit_lines(HIDDEN_569[form])


@pytest.mark.parametrize("lines", [
    ["x=$'a'; " + PRINT_569],
    ["x=\\$'a\\'; " + PRINT_569],
    ["x=$$'a\\'; " + PRINT_569],
    ["x=$'a\\\\'; " + PRINT_569],
    ["echo $'a\\'b'\"$VALUE\""],
    ["eval $'echo \"$VALUE\"'"],
    ["eval $'x=\\'a\\'; echo \"$VALUE\"'"],
    ["x=$'a", "\\''; " + PRINT_569],
])
def test_issue_569_what_was_refused_stays_refused(lines):
    assert {"VALUE", guard.EVAL_NAME, guard.LEADING} & set(audit_lines(lines))


@pytest.mark.parametrize("lines", [
    ["x=$'a\\'b'"],
    ["x=$'it\\'s'; echo ok"],
    ["$'a\\'b' || true"],
    ["trap $'echo \\'a\\'' EXIT"],
    ["eval $'x=\\'a\\''"],
    ["x=\"$(printf '%s' \"$VALUE\" | tr -d $'\\'\"')\""],
    ["# $'\\''; " + PRINT_569],
    ["echo a # $'\\''; " + PRINT_569],
    ["cat <<E > f", "$'\\'' $VALUE \"", "E"],
    ["cat <<'E' > f", "x=$'\\''; " + PRINT_569, "E"],
    [HELPER, "x=$'\\''; echo \"v=$(shown \"$VALUE\")\""],
])
def test_issue_569_a_harmless_line_with_an_escaped_quote_passes(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("escaped, plain", [
    (["x=$'a\\'b'; echo \"$x\""], ["x=$'ab'; echo \"$x\""]),
    (["x=$'\\''; cat <<< a > \"$f\""], ["x=$'a'; cat <<< a > \"$f\""]),
])
def test_issue_569_a_harmless_line_is_refused_as_after_any_other_string(escaped, plain):
    # "Refused although harmless".
    assert audit_lines(escaped) == audit_lines(plain) != []


@pytest.mark.parametrize("lines", [
    ["$(((1))<<\\E)", PRINT_569],
    ['if "";then', "e", "fi", "$(((1))<<\\E)", PRINT_569],
    ["a=(|<<E", PRINT_569],
    ["cat <<EOF > f", "$(", "x=$'\\''; " + PRINT_569 + " >&2", ")", "EOF"],
])
def test_issue_569_documented_gap_a_heredoc_bash_ends_elsewhere_hides_a_print(lines):
    # "Not covered".
    assert audit_lines(lines) == []


def _entry_569(lines, **constraint):
    entry = guard.Allowed(W_558, "VALUE", "r", **constraint)
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    used: set = set()
    found = [f["message"].split("`")[1] for f in guard.audit_body(body, None, (entry,), used)]
    return found, used == {entry}


QUOTE_CHECK_569 = "if [[ \"$VALUE\" == *$'\\''* ]]; then exit 1; fi"


def test_issue_569_an_entry_is_compared_with_the_text_as_written():
    hidden = "x=$'\\''; " + PRINT_569
    assert _entry_569([QUOTE_CHECK_569, hidden], after="== *$'\\''* ]]") == ([], True)
    assert _entry_569([hidden], line=hidden) == ([], True)
    # Another escape is another check.
    assert _entry_569([QUOTE_CHECK_569.replace("\\''", "\\_'"), hidden], after="== *$'\\''* ]]") == (["VALUE"], False)
    assert _entry_569([hidden], after="ANCHOR") == (["VALUE"], False)


def test_issue_569_a_source_check_that_holds_an_escaped_quote_stands():
    names_found, used = _source_558([QUOTE_CHECK_569], "== *$'\\''* ]]")
    assert names_found == [] and used


@pytest.mark.parametrize("text, marked", [
    ("x=$'a\\'b' 'c\\'", "x=$'a\\\x01b' 'c\\'"),
    ("$$'a\\' $'\\''", "$$'a\\' $'\\\x01'"),
    ("a # $'\\''", "a # $'\\''"),
    ("\"$'\\''\" \"$(a $'\\'')\"", "\"$'\\''\" \"$(a $'\\\x01')\""),
])
def test_issue_569_ansi_quotes_marked(text, marked):
    assert guard.ansi_quotes_marked(text) == marked


def test_issue_569_the_marked_reading_keeps_a_heredoc_s_language():
    lines = ["x=$'\\''; python3 - <<'PY'", "print('a\\'b')", "PY", "node <<JS # $'\\''", "1", "JS"]
    tokens = [(flag, flag.set(True)) for flag in (guard.BASH_JOINS, guard.QUOTE_JOINS)]
    plain = guard.logical_lines(lines)
    mark = guard.ANSI_MARKS.set(True)
    marked = guard.logical_lines(lines)
    guard.ANSI_MARKS.reset(mark)
    for flag, token in reversed(tokens):
        flag.reset(token)
    assert [(u.index, u.lang, u.dest) for u in marked] == [(u.index, u.lang, u.dest) for u in plain]
    assert [u.lang for u in marked] == ["sh", "py", "sh", "js"]
    assert marked[0].text != plain[0].text and marked[1].text == plain[1].text


@pytest.mark.parametrize("lines", [
    lambda n: ["x=$'\\'' " * n],
    lambda n: [": " + "$'\\'a' " * n + PRINT_569 + " > f"],
    lambda n: ["x=$'\\''"] * n,
])
def test_issue_569_the_marks_are_told_in_linear_time(lines):
    body = lines(20000)
    start = time.process_time()
    assert guard.marks_quotes(body)
    assert time.process_time() - start < 10


# --- a reserved word as an argument, a `cat` behind other words (#566) ------------

HIDDEN_566 = {
    "then": ['echo then "$VALUE"'],
    "do": ['echo do "$VALUE"'],
    "do in a stage": ['true | echo do "$VALUE" | cat'],
    "then later": ['printf \'%s\\n\' a then b "$VALUE"'],
    "do in a word": ['echo a-do "$VALUE"'],
    "do beside a substitution": ['echo "$(true)" do "$VALUE"'],
    "then after another print word": ['echo then echo do "$VALUE"'],
    "do after a quoted command": ['"echo" do "$VALUE"'],
    "do after time": ['time echo do "$VALUE"'],
    "do after a redirect": ['2>&1 echo do "$VALUE"'],
    "do after if": ['if echo do "$VALUE"; then :; fi'],
    "do in a for NAME do": ['set -- a; for y do echo do "$VALUE"; done'],
    "do in a stage's for NAME do": ['set -- a; true | for y do echo do "$VALUE"; done'],
    "do after a [[ ]]": ['if [[ a == a ]] then echo do "$VALUE"; fi'],
    "do after a group": ['if { true; } then echo do "$VALUE"; fi'],
    "do in a function": ['function f { echo do "$VALUE"; }; f'],
    "do in a coproc": ['coproc echo a do "$VALUE" >&2; wait'],
    "do in a named coproc": ['coproc N { echo do "$VALUE" >&2; }; wait'],
    "then in a substitution": ['x=$(echo then "$VALUE" >&2)'],
    "then before the redirect": ['x=$(echo then "$VALUE" a >&2)'],
    "do in a group to a file": ['{ echo do "$VALUE" >&2; } > f'],
    "a redirect before the cat": ['2>&1 cat <(echo "$VALUE")'],
    "a file redirect before the cat": ['2> f cat <(echo "$VALUE")'],
    "two redirects before the cat": ['3>&1 2> f cat < <(echo "$VALUE")'],
    "the substitution before the cat": ['< <(echo "$VALUE") cat'],
    "a redirect before the cat in a stage": ['true |& 2>&1 cat <(echo "$VALUE")'],
    "a redirect before the cat and do": ['2>&1 cat <(echo do "$VALUE")'],
    "an assignment before the cat": ['x=a cat <(echo "$VALUE")'],
    "if cat": ['if cat <(echo "$VALUE"); then :; fi'],
    "if ! cat": ['if ! cat <(echo "$VALUE"); then :; fi'],
    "until cat": ['until cat <(echo "$VALUE"); do :; done'],
    "function { cat": ['function f1 { cat <(echo "$VALUE"); }; f1'],
    "command cat": ['command cat <(echo "$VALUE")'],
    "env cat": ['env -i /bin/cat <(echo "$VALUE")'],
    "a quoted cat": ['"cat" <(echo "$VALUE")'],
    "an escaped cat": ['\\cat <(echo "$VALUE")'],
}


@pytest.mark.parametrize("form", sorted(HIDDEN_566))
def test_issue_566_a_print_behind_an_argument_or_before_a_cat_is_read(form):
    # bash prints the value from each.
    assert "VALUE" in audit_lines(HIDDEN_566[form])


# With `f=/dev/stderr` and the value in `x` from an earlier step's
# `$GITHUB_ENV`, bash prints it: `echo do f=a` assigns nothing.
@pytest.mark.parametrize("word", ["then", "do", "else", "if", "while", "time", "!", "{"])
def test_issue_566_an_assignment_after_an_argument_makes_no_constant_and_no_file_target(word):
    assert "VALUE" in audit_lines([f"echo {word} f=a", 'echo "v=$VALUE" > "$f"'])
    assert audit_lines([f"echo a {word} x=a", 'echo "v=$x"']) == ["x"]


@pytest.mark.parametrize("lines", [
    ['if [[ $x == echo ]] then y="$VALUE"; fi'],
    ['for echo do y="$VALUE"; done'],
    ['if echo a; then y="$VALUE"; fi'],
    ['while echo a; do y="$VALUE"; done'],
    ['echo do "$VALUE" > f'],
    ['2>&1 cat <(echo "$VALUE") > f'],
    ['diff <(echo "$VALUE") f'],
    ['cat f | diff - <(echo "$VALUE")'],
    ['mapfile -t a < <(echo "$VALUE"); cat f'],
    ['true; x=a cat <(echo a); y="$VALUE"'],
    ['echo a; y="$VALUE', 'b"'],
    [HELPER, 'echo then "v=$(shown "$VALUE")"'],
])
def test_issue_566_a_harmless_line_passes(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    ["if true; then x=a; else x=b; fi"],
    ["if ! x=a; then x=b; fi"],
    ["if { true; } then x=a; fi"],
    ["if if true; then true; fi then x=a; fi"],
    ["for y do x=a; done"],
    ["true 2>&1; { x=a; }"],
    ["function f { x=a; }; f"],
    ["f() { x=a; }; f"],
    ["case a in a) { x=a; };; esac"],
])
def test_issue_566_an_assignment_after_a_reserved_word_stays_a_constant(lines):
    # `x=c` first: since #586 an assignment holds only where it always runs
    # before the use, and these may not -- the forms without it are
    # ISSUE_586_REFUSED's and #586's harmless refusals. Read as raw or
    # unknown, the assignment after the reserved word would still refuse.
    assert audit_lines(["x=c", *lines, 'echo "v=$x"']) == []


@pytest.mark.parametrize("lines, named", [
    (['diff <(echo "v=$VALUE") cat'], ["VALUE"]),
    (['mapfile -t cat < <(echo "v=$VALUE")'], ["VALUE"]),
    (['diff <(echo "v=$VALUE") f # no cat'], ["VALUE"]),
    (['x=/bin/cat diff <(echo "v=$VALUE")'], ["VALUE"]),
    (["echo do x=a", "x=b", 'echo "v=$x"'], ["x"]),
    (["echo { x=a", "x=b", 'echo "v=$x"'], ["x"]),
    (["awk '", "a { x=1 }", "' f", "x=b", 'echo "v=$x"'], ["x"]),
    (["cmd=(a do x=a)", "x=b", 'echo "v=$x"'], ["x"]),
    (['true | echo a; y="$VALUE', 'b"'], ["VALUE"]),
    (['( cat >&2 ) <<< a; cat <(echo a); y="$VALUE"'], ["VALUE"]),
])
def test_issue_566_refused_although_harmless(lines, named):
    # "Refused although harmless".
    assert audit_lines(lines) == named


@pytest.mark.parametrize("lines", [
    ['( cat >&2 ) <<< "$VALUE" > f; x=a cat <(echo a)'],
    ['( cat >&2 ) <<< "$VALUE" > f; < <(echo do.x > "$f") cat"$y"'],
    ['{ echo do a >&2; } > f; ( cat >&2 ) <<< "$VALUE"'],
    ['cat"$y" <(echo "$VALUE")'],
    ['echo VALUE=b then VALUE=a', 'echo "$VALUE"'],
])
def test_issue_566_what_was_refused_stays_refused(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("words, reserved", [
    ("then do x then", [0, 5]),
    ("echo then", []),
    ("if ! time -p { x", [0, 3, 5, 10, 13]),
    ("[[ do == then ]] then x", [17]),
    ("for do do x do", [7]),
    ("for x in do", []),
    ("function f { x {", [11]),
    ("coproc N { x", [9]),
    ("coproc echo a do", []),
    ("fi then x", [0, 3]),
    ("", []),
    ("[[ a", []),
    ("for", []),
    ("coproc", []),
])
def test_issue_566_reserved_words(words, reserved):
    assert guard.reserved_words(words, 0, len(words)) == reserved


@pytest.mark.parametrize("line", [
    lambda n: "echo " + "do " * n + '"$VALUE"',
    lambda n: "echo do a; " * n,
    lambda n: "x=a cat " + "<(echo a) " * n,
    lambda n: "2>&1 " + "cat " * n + '<(echo "$VALUE")',
    lambda n: "echo " + "then x=a " * n,
])
def test_issue_566_many_words_on_one_line_are_read_in_linear_time(line):
    start = time.process_time()
    audit_lines([line(4000)])
    assert time.process_time() - start < 20


# --- #571: whitespace the shell or Node reads otherwise than Python ----------

SPACE_571 = guard.OTHER_SPACE_NAME
NBSP = "\u00a0"
OTHER_SPACES = "\v\f\x1c\x1d\x1e\x1f\x85\u00a0\u1680\u2000\u2003\u2009\u200a\u2028\u2029\u202f\u205f\u3000"


@pytest.mark.parametrize("space", OTHER_SPACES)
@pytest.mark.parametrize("form", ['~x="$VALUE"', 'x~="$VALUE"', 'true~"$VALUE"'])
def test_issue_571_other_whitespace_in_a_command_word_is_refused(form, space):
    # bash names the whole word, the value in it, in its `command not found`.
    assert lines_554([form.replace("~", space)]) == [(1, SPACE_571)]


@pytest.mark.parametrize(("lines", "refused"), [
    # `not a valid identifier`, with the value.
    (['export ~x="$VALUE"'], [1]),
    (['readonly x=a ~y="$VALUE"'], [1]),
    # No comment: the print after it runs.
    (['~# ; echo "v=$VALUE"'], [1]),
    (["if true; then", '  ~x="$VALUE"', "fi"], [2]),
    ([guard.SHELL_SHOWN, 'shown~"$VALUE"'], [2]),
    (['[ "$VALUE" ~ ]'], [1]),
    (['(( $VALUE~))'], [1]),
    (['x=$(', '~x="$VALUE"', ')'], [1]),
    (['y="$(~x="$VALUE")"'], [1]),
    (['y="`~x=$VALUE`"'], [1]),
    (["cat <<EOF > f", "a", '$(~x="$VALUE")', "EOF"], [3]),
    ([r"x=$'\'~'; ~y=" + '"$VALUE"'], [1]),
    (['\\~x="$VALUE"'], [1]),
    # Lines the plain reading takes for a heredoc's.
    (['echo "use <<\'E\'" > /dev/null', '~x="$VALUE"', "E"], [2]),
])
def test_issue_571_other_whitespace_where_bash_reads_a_word_is_refused(lines, refused):
    found = lines_554([line.replace("~", NBSP) for line in lines])
    assert [line for line, name in found if name == SPACE_571] == refused


def test_issue_571_an_allowed_entry_does_not_cover_other_whitespace():
    path = ".github/workflows/reusable-w.yaml"
    check = 'if [[ "$VALUE" != ok ]]; then exit 1; fi'
    body = guard.Body(path, "Step", {"VALUE": "${{ inputs.value }}"}, [check, NBSP + 'x="$VALUE"'], 1)
    entry = guard.Allowed(path, "VALUE", "r", after='"$VALUE" != ok')
    assert [f["line"] for f in guard.audit_body(body, entries=(entry,))] == [2]


@pytest.mark.parametrize("lines", [
    ['echo "a~b"'],
    ["echo 'a~b' $'a~b'"],
    ["# a~b", "true # a ~ b"],
    ['x="', "~# a~b", '"'],
    [': "${x:-a~b}" ${x:-a~b}'],
    ['x="$(echo "a~b" # ~', ')"'],
    ["cat <<EOF", "~a~b", "EOF"],
    ["cat <<'EOF'", '~x="$VALUE"', "EOF"],
    ["python3 - <<'PY'", "# a~b", 'print("a~b")', "PY"],
    ["node - <<'JS'", "// a~b", 'console.log("a~b") // a~b', "JS"],
])
@pytest.mark.parametrize("space", NBSP + "\f\u2009")
def test_issue_571_other_whitespace_in_text_is_read_as_before(lines, space):
    assert lines_554([line.replace("~", space) for line in lines]) == []


@pytest.mark.parametrize("lines", [["echo a~b"], ["echo a\\~b"], ["true~"], [": $(echo a~b)"]])
def test_issue_571_refused_although_harmless(lines):
    # "Refused although harmless".
    assert lines_554([line.replace("~", NBSP) for line in lines]) == [(1, SPACE_571)]


@pytest.mark.parametrize("end", "\u2028\u2029")
@pytest.mark.parametrize(("line", "name"), [
    # The issue's form, refused since #556.
    ("// c~console.log('x', process.env.VALUE)", guard.COMMENT_CODE_NAME),
    # A comment in a print's arguments, which Node ends at the character.
    ("console.log('x', // c~process.env.VALUE)", SPACE_571),
    ("process.stdout.write('x' // '~+ process.env.VALUE)", SPACE_571),
    # "Refused although harmless".
    ("const u = 'https://a~';", SPACE_571),
    ("f() // c~g()", SPACE_571),
])
def test_issue_571_a_node_comment_ends_at_a_line_separator(line, name, end):
    assert lines_554(["node - <<'JS'", line.replace("~", end), "JS"]) == [(2, name)]


@pytest.mark.parametrize("end", "\u2028\u2029")
def test_issue_571_a_stream_named_past_a_line_separator(end):
    # Read as `process.stdout` since #588, so refused as that as well.
    found = lines_554(["node - <<'JS'", f"const w = process // c{end}.stdout", "JS"])
    assert sorted(found) == sorted([(2, SPACE_571), (2, guard.UNKNOWN_WRITER)])


@pytest.mark.parametrize("end", "\u2028\u2029")
@pytest.mark.parametrize("line", [
    "console.log('a~b')", "console.log('a') // c~", "// c~", "console.log('a~b') // c", "/* a~b */ f()",
])
def test_issue_571_a_line_separator_that_ends_no_node_comment_is_read_as_before(line, end):
    assert lines_554(["node - <<'JS'", line.replace("~", end), "JS"]) == []


@pytest.mark.parametrize("line", [
    lambda n: "echo " + f"a{NBSP}b " * n,
    lambda n: f"{NBSP}x=a; " * n,
    lambda n: f": $({NBSP}a) " * n,
    lambda n: f'echo "{NBSP}" ' * n,
])
def test_issue_571_much_other_whitespace_on_one_line_is_read_in_linear_time(line):
    # The reader itself: many prints on one line take superlinear time without it.
    start = time.process_time()
    guard.other_whitespace_lines([line(16000)])
    assert time.process_time() - start < 10


# --- #572: a check that never runs, or doesn't stop the step ------------------

CHECK_572 = 'if [[ "$VALUE" != ANCHOR ]]; then exit 1; fi'
TEST_572 = '[[ "$VALUE" != ANCHOR ]]'
# The lines before the print: bash prints the value after each of them.
NO_STOP_572 = {
    # The issue's forms, and those of its comment.
    "another command's quoted text": ["echo '" + CHECK_572 + "' > /dev/null"],
    "an assignment's quoted text": ["x='" + CHECK_572 + "'"],
    "a dead branch": ["if false; then", CHECK_572, "fi"],
    "a dead else": ["if true; then :; else " + CHECK_572 + "; fi"],
    "a dead elif": ["if true; then :; elif " + TEST_572 + "; then exit 1; fi"],
    "a dead elif's condition": ["if true; then :; elif " + TEST_572 + " && exit 1; then :; fi"],
    "a dead elif's group": ["if true; then :; elif { " + CHECK_572 + "; }; then :; fi"],
    "a branch that may not run": ["if [ a = b ]; then", CHECK_572, "fi"],
    "an uncalled function": ["f() {", CHECK_572, "}"],
    "an uncalled function, one line": ["f() { " + CHECK_572 + "; }"],
    "an uncalled function, name on the line before": ["f()", "", "# x", CHECK_572],
    "an uncalled function of a list": ["f()", TEST_572 + " || exit 1"],
    "an uncalled function, the keyword": ["function f", TEST_572 + " || exit 1"],
    "a function called in a subshell": ["f() {", CHECK_572, "}", "(f) || true"],
    "a dead loop": ["while false; do", CHECK_572, "done"],
    "a loop over nothing": ["for y in; do " + CHECK_572 + "; done"],
    "a loop left before it": ["while true; do break; " + CHECK_572 + "; done"],
    "a loop left before it, a quoted break": ["while true; do br\"ea\"k; " + CHECK_572 + "; done"],
    "a loop left before it, an escaped break": ["while true; do br\\eak; " + CHECK_572 + "; done"],
    "a loop left before it, a named break": ["b=break; while true; do $b; " + CHECK_572 + "; done"],
    "a loop left in the branch, a quoted break": [
        "while true; do if " + TEST_572 + "; then br\"ea\"k; exit 1; fi; done"],
    "a loop left in the branch": ["while true; do if " + TEST_572 + "; then break; exit 1; fi; done"],
    "a dead list": ["false && " + CHECK_572],
    "a dead list, ||": ["true || " + CHECK_572],
    "a dead list over lines": ["false &&", "", "# x", CHECK_572],
    "a group behind a dead list": ["false && {", CHECK_572, "}"],
    "a dead arm": ["case a in b) " + CHECK_572 + ";; esac"],
    "a loop's word": ["for y in '" + CHECK_572 + "'; do :; done"],
    "a subshell": ["( " + CHECK_572 + " ) || true"],
    "a subshell over lines": ["(", CHECK_572, ") || true"],
    "a substitution": ["x=$( " + CHECK_572 + " ) || true"],
    "a backtick": ["x=`true; " + TEST_572 + " && exit 1; true` || true"],
    "an expansion's text": [": ${x:-; " + TEST_572 + " && exit 1; }"],
    "the background": [CHECK_572 + " &"],
    "a list in the background": [TEST_572 + " && exit 1 || true &"],
    "a list in the background behind it": [CHECK_572 + " || { true; } &"],
    "a pipeline": [CHECK_572 + " | cat || true"],
    "a group in a pipeline": ["{ " + CHECK_572 + "; } | cat || true"],
    "a pipeline's last command": ["true | " + CHECK_572 + " || true"],
    "a pipeline that goes on over the line": ["true |", CHECK_572 + " || true"],
    "a group whose redirect fails": ["{ " + CHECK_572 + "; } < nofile || true"],
    "a test whose redirect fails": ['if [ "$VALUE" != ANCHOR ] < nofile; then exit 1; fi'],
    "exit redefined": ["exit() { :; }", CHECK_572],
    "exit redefined with the keyword": ["function exit { :; }", CHECK_572],
    "exit redefined in quotes": ["eval 'exit() { :; }'", CHECK_572],
    "exit renamed": ["shopt -s expand_aliases", "alias exit=:", CHECK_572],
    "the test redefined": ["test() { false; }", 'if test "$VALUE" != ANCHOR; then exit 1; fi'],
    "no exit": ["if " + TEST_572 + "; then :; fi"],
    "an exit in a subshell of the branch": ["if " + TEST_572 + "; then (exit 1) || true; fi"],
    "an exit in a dead branch of the branch": ["if " + TEST_572 + "; then if false; then exit 1; fi; fi"],
    "an exit in a pipeline": ["if " + TEST_572 + "; then exit 1 | cat || true; fi"],
    "an exit behind another list": [TEST_572 + " && { true || exit 1; }"],
    "an exit never reached": [TEST_572 + " || true || exit 1"],
    "a test without set -e": ["set +e", '[ "$VALUE" = ANCHOR ]'],
    "a test without set -e, by name": ["set +o errexit", '[ "$VALUE" = ANCHOR ] || false'],
    "a test in a condition": ['if [ "$VALUE" = ANCHOR ]; then :; fi'],
    "a false in a list": ["if " + TEST_572 + "; then false; fi || true"],
    "the branch's text": ["if [ a = b ]; then echo ANCHOR; exit 1; fi"],
    "a heredoc in python's name": ["cat > python-notes.txt <<'EOF'", CHECK_572, "EOF"],
    "text over lines": ["x='", CHECK_572, "'"],
}
# bash ends the step before the print, and the entry holds.
STOPS_572 = {
    "an if": [CHECK_572],
    "an if over lines": ["if " + TEST_572, "then", "  echo no", "  exit 1", "fi"],
    "an if not": ['if ! [[ "$VALUE" == ANCHOR ]]; then exit 1; fi'],
    "a test's own ||": ['if [[ "$VALUE" == *x* || "$VALUE" != ANCHOR ]]; then exit 1; fi'],
    "a regex": ['if [[ ! "$VALUE" =~ ^(a|ANCHOR)$ ]]; then exit 1; fi'],
    "test": ['if test "$VALUE" != ANCHOR; then exit 0; fi'],
    "a list, &&": [TEST_572 + " && exit 1 || true"],
    "a list, ||": ['[ "$VALUE" = ANCHOR ] || exit 1'],
    "a list over lines": ['[ "$VALUE" = ANCHOR ] ||', "  exit 1"],
    "a list on": [CHECK_572 + " || true"],
    "a test alone": ['[ "$VALUE" = ANCHOR ]'],
    "a false": ['[ "$VALUE" = ANCHOR ] || false'],
    "after true &&": ["true && " + CHECK_572],
    "after a command": ["y=1; " + CHECK_572],
    "after a background command": ["true & " + CHECK_572],
    "after a backtick": ["x=`date`; " + CHECK_572],
    "after an escaped quote": ["x=$'\\''", CHECK_572],
    "set -e off": ["set +e", CHECK_572],
    "a group": ["{ " + CHECK_572 + "; }"],
    "groups": ["{ {", CHECK_572, "}; }"],
    "a branch that always runs": ["if true; then", CHECK_572, "fi"],
    # The reading of the structure is bash's, whatever the lines of a quote hold.
    "beside a script in quotes": ["x=$(awk '", "  { if (a) {", "' /dev/null || true)", CHECK_572],
    "above a script in quotes": [CHECK_572, "x=$(awk '", "  { if (a) {", "' /dev/null || true)"],
}
# bash ends the step before the print, but the entry doesn't hold.
HARMLESS_572 = {
    "another command": ['grep -qx ANCHOR <<< "$VALUE" || exit 1'],
    "arithmetic": ['(( ${#VALUE} == 0 * 10#0 + ${ANCHOR:-0} )) || exit 1'],
    "a case": ['case "$VALUE" in ANCHOR) ;; *) exit 1;; esac'],
    "a group behind the test": ['[ "$VALUE" = ANCHOR ] || { echo no; exit 1; }'],
    "a negated test in a list": ['! [ "$VALUE" != ANCHOR ] || exit 1'],
    "an exit in else": ['if [ "$VALUE" = ANCHOR ]; then :; else exit 1; fi'],
    "a variable status": ["rc=1; if " + TEST_572 + '; then exit "$rc"; fi'],
    "two tests": ["if [[ a == b ]] || " + TEST_572 + "; then exit 1; fi"],
    "a subshell": ["( " + CHECK_572 + " )"],
    "a pipeline": [CHECK_572 + " | cat"],
    "a redirected group": ["{ " + CHECK_572 + "; } > f"],
    "a called function": ["f() { " + CHECK_572 + "; }", "f"],
    "a loop that always runs": ["while :; do " + CHECK_572 + "; break; done"],
    "a loop over a list": ["for y in a; do " + CHECK_572 + "; done"],
    "the matching arm": ["case a in a) " + CHECK_572 + ";; esac"],
    "a condition that holds": ["if [ a = a ]; then " + CHECK_572 + "; fi"],
    "after another command in its list": ["echo a > f && " + CHECK_572],
    "blocks the guard can't tell": [CHECK_572, "x=$(cat <<'EOF'", "a", "EOF", ")"],
}


def _printed_572(before: list[str], root) -> bool:
    script = root / "step.sh"
    script.write_text("\n".join([*before, PRINT_558]) + "\n", encoding="utf-8")
    said = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)], cwd=root,
                          env={"PATH": "/usr/bin:/bin", "VALUE": "9Zq"}, stdin=subprocess.DEVNULL, capture_output=True,
                          text=True, timeout=30)
    return "v=9Zq" in said.stdout + said.stderr


@pytest.mark.parametrize("form", sorted(NO_STOP_572))
def test_issue_572_a_check_that_does_not_stop_the_step_is_no_check(form, tmp_path):
    assert _printed_572(NO_STOP_572[form], tmp_path), "bash prints the value"
    for names_found, used in (_after_558(NO_STOP_572[form]), _source_558(NO_STOP_572[form])):
        assert "VALUE" in names_found
        assert used == set()


@pytest.mark.parametrize("form", sorted(STOPS_572))
def test_issue_572_a_check_that_stops_the_step_still_holds(form, tmp_path):
    assert not _printed_572(STOPS_572[form], tmp_path), "bash stops before the print"
    for names_found, used in (_after_558(STOPS_572[form]), _source_558(STOPS_572[form])):
        assert "VALUE" not in names_found
        assert len(used) == 1


@pytest.mark.parametrize("form", sorted(HARMLESS_572))
def test_issue_572_refused_although_harmless(form, tmp_path):
    assert not _printed_572(HARMLESS_572[form], tmp_path), "bash stops before the print"
    assert "VALUE" in _after_558(HARMLESS_572[form])[0]
    assert "VALUE" in _source_558(HARMLESS_572[form])[0]


def _block_572(*lines: str) -> list[int]:
    entry = guard.Allowed(W_558, "VALUE", "r", after="ANCHOR")
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, list(lines), 1)
    return [f["line"] for f in guard.audit_body(body, None, (entry,), set())]


@pytest.mark.parametrize(("head", "foot"), [
    ("while read -r n; do", "done < f"), ("for y in a b; do", "done"), ("f() {", "}"), ("(", ") || true"),
    ("{", "} | cat"), ("if [ a = b ]; then", "fi"), ("case a in a)", ";; esac"),
])
def test_issue_572_a_check_in_a_block_covers_the_lines_of_that_block_only(head, foot):
    check = "  " + CHECK_572
    assert _block_572(head, check, PRINT_558, foot) == []
    assert _block_572(head, check, "for z in a; do", PRINT_558, "done", foot) == []
    assert _block_572(head, check, "cat <<EOF", "v=$VALUE", "EOF", foot) == []
    # Below the block, and on its closer's line, nothing says that it ran.
    assert _block_572(head, CHECK_572, foot, PRINT_558) == [4]
    assert _block_572(head, CHECK_572, foot + " && " + PRINT_558) == [3]
    assert _block_572(head, PRINT_558, CHECK_572, foot) == [2]


def test_issue_572_a_check_in_one_branch_does_not_cover_another():
    assert _block_572("if [ a = b ]; then", CHECK_572, "else", PRINT_558, "fi") == [4]
    assert _block_572("case a in", "b)", CHECK_572, ";;", "a)", PRINT_558, ";;", "esac") == [6]


@pytest.mark.parametrize(("lines", "holds"), [
    (['echo "v=$reason" >> "$GITHUB_OUTPUT"'], True),
    (["printf 'a' >> \"$GITHUB_OUTPUT\"", "{", '  echo "v=$reason"', '} >> "$GITHUB_OUTPUT"'], True),
    (['echo "v=$reason"'], False),
    (['echo "v=$reason" > /dev/null'], False),
    (['x=\'echo "v=$reason" >> "$GITHUB_OUTPUT"\''], False),
    (["if false; then", 'echo "v=$reason" >> "$GITHUB_OUTPUT"', "fi"], False),
    (["f() {", 'echo "v=$reason" >> "$GITHUB_OUTPUT"', "}"], False),
    (["false && {", '  echo "v=$reason"', '} >> "$GITHUB_OUTPUT"'], False),
])
def test_issue_572_a_source_may_name_the_write_of_the_output(lines, holds):
    write_text = 'echo "v=$reason"'
    names_found, used = _source_558(lines, write_text)
    assert ("VALUE" not in names_found, len(used) == 1) == (holds, holds)
    # It constrains nothing in the body itself, and its words alone name nothing.
    assert "VALUE" in _after_558(lines, write_text)[0]
    assert "VALUE" in _source_558(lines, "v=$reason")[0]


def test_issue_572_set_e_is_not_relied_on_in_a_script():
    path = "actions/x/x.sh"
    entry = guard.Allowed(path, "VALUE", "r", after="ANCHOR")
    for check, held in (('[ "$VALUE" = ANCHOR ]', False), (CHECK_572, True)):
        found = guard.audit_body(guard.Body(path, "x.sh", {}, [check, PRINT_558], 1), None, (entry,), set())
        assert (found == []) is held


@pytest.mark.parametrize("before", [
    # What the test tests is the reason's.
    ['[ x != ANCHOR ] || exit 1'],
    ['[[ "$VALUE" == ANCHOR ]] && exit 1 || true'],
    # An `exit` replaced, or `set -e` switched off, where the guard doesn't read it.
    ["printf 'exi%s() { :; }' t > f; source ./f", CHECK_572],
    ["printf 'set \\053e' > f; source ./f", '[ "$VALUE" = ANCHOR ]'],
])
def test_issue_572_documented_gap_a_check_that_passes_the_value(before, tmp_path):
    assert _printed_572(before, tmp_path)
    assert "VALUE" not in _after_558(before)[0]
    assert "VALUE" not in _source_558(before)[0]


def test_issue_572_a_text_quoted_with_its_blanks_is_a_word_of_the_test(tmp_path):
    before = ["[ -n '" + CHECK_572 + "' ] || exit 1"]
    assert _printed_572(before, tmp_path)
    for check in (TEST_572, '"$VALUE" != ANCHOR'):
        assert "VALUE" in _after_558(before, check)[0] and "VALUE" in _source_558(before, check)[0]
        assert "VALUE" not in _after_558([CHECK_572], check)[0] + _source_558([CHECK_572], check)[0]
    # "Not covered": a text without a blank.
    assert "VALUE" not in _after_558(before)[0] + _source_558(before)[0]


def test_issue_572_the_structure_is_read_once_for_all_readings_and_anew_when_lines_change(monkeypatch):
    calls = []
    checks = guard.Checks
    monkeypatch.setattr(guard, "Checks", lambda *args: calls.append(1) or checks(*args))
    entry = guard.Allowed(W_558, "VALUE", "r", after="ANCHOR")
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, ["x='a", "b'", CHECK_572, PRINT_558], 1)
    assert guard.audit_body(body, None, ()) == [] or not calls, "no entry asks: nothing is read"
    assert calls == []
    assert guard.audit_body(body, None, (entry,)) == [] and len(calls) == 1
    body.lines[2] = "x='" + CHECK_572 + "'"
    assert guard.audit_body(body, None, (entry,)) != [] and len(calls) == 2


@pytest.mark.parametrize("line", [
    lambda n: "; ".join([CHECK_572] * n),
    lambda n: "true && " * n + CHECK_572,
    lambda n: TEST_572 + " && :" * n + " && exit 1 || true",
    lambda n: "[[ a " * n,
    lambda n: "[[ a || " * n,
    lambda n: "[[ a; " * n + CHECK_572,
    lambda n: "true; " + TEST_572 + " ANCHOR" * n,
    lambda n: CHECK_572 + " || true" * n,
    lambda n: ": ${x:-" + "; " * n + "}; " + CHECK_572,
])
def test_issue_572_the_checks_of_a_long_line_are_read_in_linear_time(line):
    # The reader itself: the audit's other rules take their own time.
    start = time.process_time()
    guard.checks_of(guard.Body(W_558, "Step", {}, [line(8000)], 1)).lines("ANCHOR")
    assert time.process_time() - start < 10


# --- #573: a check's block ends at its own `fi`, not at a later block's -------

LATER_573 = ["if true; then", "  y=1", "fi"]
MULTI_573 = ["if " + TEST_572 + "; then", "  echo no", "  exit 1", "fi"]
# A body, and the lines that still are a finding with the entry.
BODIES_573 = {
    # The check ends on its own line, whatever block follows.
    "the issue's reproduction": (['if [ "$VALUE" = "$ANCHOR" ]; then exit 1; fi', PRINT_558, *LATER_573], []),
    "a one-line if": ([CHECK_572, PRINT_558, *LATER_573], []),
    "a one-line if, not": (['if ! [[ "$VALUE" == ANCHOR ]]; then exit 1; fi', PRINT_558, *LATER_573], []),
    "a one-line if and a comment": ([CHECK_572 + " # no", PRINT_558, *LATER_573], []),
    "a one-line if and a command": ([CHECK_572 + "; y=2", PRINT_558, *LATER_573], []),
    "a later block with another print": ([CHECK_572, "if true; then", "  " + PRINT_558, "fi", PRINT_558], []),
    "a later else with another print": (
        [CHECK_572, "if [ a = b ]; then", "  y=1", "else", "  " + PRINT_558, "fi"], []),
    "a heredoc in a later block": ([CHECK_572, "if true; then", "cat <<EOF", "v=$VALUE", "EOF", "fi"], []),
    "a fi in later text": ([CHECK_572, PRINT_558, ": '", "fi", "'"], []),
    "a fi in a later heredoc": ([CHECK_572, PRINT_558, "cat > f <<'E'", "fi", "E"], []),
    "a heredoc before it": (
        ["cat <<EOF >> \"$SUMMARY\"", "fi", "EOF", "cat <<< a", CHECK_572, PRINT_558, *LATER_573], []),
    "in a group": (["{", CHECK_572, PRINT_558, *LATER_573, "}"], []),
    "in a loop": (["for y in 1 2; do", CHECK_572, PRINT_558, *LATER_573, "done"], []),
    "in a branch": (["if [ a = a ]; then", "  " + CHECK_572, "  " + PRINT_558, "  if true; then", "  y=1", "  fi",
                     "fi"], []),
    "between two checks": ([CHECK_572, PRINT_558, *MULTI_573], []),
    # A check over several lines ends at its own `fi`, however that is written.
    "a fi and a comment": ([*MULTI_573[:-1], "fi # no", PRINT_558, *LATER_573], []),
    "a fi indented otherwise": ([*MULTI_573[:-1], "  fi", PRINT_558, *LATER_573], []),
    "a fi behind the exit": ([*MULTI_573[:2], "  exit 1; fi", PRINT_558, *LATER_573], []),
}
# Not moved by a later block, before #573 either.
HELD_573 = {
    "a one-line if alone": ([CHECK_572, PRINT_558], []),
    "a list": (['[ "$VALUE" = ANCHOR ] || exit 1', PRINT_558, *LATER_573, PRINT_558], []),
    "a list, &&": ([TEST_572 + " && exit 1 || true", PRINT_558, *LATER_573], []),
    "a list in a loop": (["for y in 1; do", TEST_572 + " && exit 1 || true", PRINT_558, *LATER_573, "done"], []),
    "an if over lines": ([*MULTI_573, PRINT_558, *LATER_573], []),
    "an if over lines behind another": (["if true; then " + MULTI_573[0], *MULTI_573[1:], PRINT_558, "fi"], []),
}
# The check stops the step only below it, or not at all: bash prints the value.
PRINTS_573 = {
    "inside the check's block": ([*MULTI_573[:2], "  " + PRINT_558, *MULTI_573[2:], *LATER_573], [3]),
    "inside the check's block, its fi with a comment": (
        ["if " + TEST_572 + "; then", "  " + PRINT_558, "  exit 1", "fi # no", *LATER_573], [2]),
    "on the check's line": (["if " + TEST_572 + "; then " + PRINT_558 + "; exit 1; fi", *LATER_573], [1]),
    "above the check": ([PRINT_558, CHECK_572, *LATER_573], [1]),
    "above the check, in a loop": (["for y in 1 2; do", PRINT_558, CHECK_572, *LATER_573, "done"], [2]),
    "between two checks, the first in a dead branch": (
        ["if [ a = b ]; then", CHECK_572, "fi", PRINT_558, *MULTI_573], [4]),
    "below a block that doesn't run": (["if [ a = b ]; then " + CHECK_572 + "; fi", PRINT_558, *LATER_573], [2]),
    "below a loop left before it": (
        ["while true; do", 'br"ea"k', CHECK_572, "done", PRINT_558, *LATER_573], [5]),
    "below a loop left before it, a named break": (
        ["b=break; while true; do $b; " + CHECK_572 + "; done", PRINT_558, *LATER_573], [2]),
    "below a check that leaves a loop": (
        ["for y in 1; do", "if " + TEST_572 + "; then br\\eak; exit 1; fi", "done", PRINT_558, *LATER_573], [4]),
    "a check with no exit": (["if " + TEST_572 + "; then echo exit 1; fi", PRINT_558, *LATER_573], [2]),
    "a check in a subshell": (["( " + CHECK_572 + " ) || true", PRINT_558, *LATER_573], [2]),
    "a check in a pipeline": ([CHECK_572 + " | cat || true", PRINT_558, *LATER_573], [2]),
    "a check in the background": ([CHECK_572 + " &", PRINT_558, *LATER_573], [2]),
    "a check in a heredoc": (["cat > f <<'E'", CHECK_572, "E", PRINT_558, *LATER_573], [4]),
    # The second heredoc is read as statements ("Not covered"): the opener's line is refused too.
    "a check in a line's second heredoc": (
        ["cat > f <<A <<B", "x", "A", CHECK_572, "B", PRINT_558, *LATER_573], [1, 6]),
    "a check in a heredoc whose << is split": (
        ["cat > f <\\", "<E", CHECK_572, "E", PRINT_558, *LATER_573], [1, 5]),
    "a check in a heredoc whose delimiter a backslash joins": (
        ["cat > f <<E", "x \\", "E", CHECK_572, "E", PRINT_558, *LATER_573], [6]),
    "a check in quoted text, opened below a comment's backslash": (
        ["true # \\", "x='", CHECK_572, "'", PRINT_558, *LATER_573], [5]),
    "a check in quoted text": (["x='", CHECK_572, "'", PRINT_558, *LATER_573], [4]),
}
# bash stops before the print, but the end is the next `fi` alone on its line
# ("Refused although harmless").
HARMLESS_573 = {
    "an if that names the text and is no check": (
        ["if " + TEST_572 + "; then echo no; fi", CHECK_572, PRINT_558, *LATER_573], [3]),
    "a block opened before the check": (["if true; then " + CHECK_572, PRINT_558, "fi"], [2]),
    "a shift in the body": ([CHECK_572, PRINT_558, "if true; then", "  y=$((1<<2))", "fi"], [2]),
    "a backslash at a heredoc's line end": (
        ["cat > f <<'E'", "x \\", "E", CHECK_572, PRINT_558, *LATER_573], [5]),
    "a # in a statement over lines": (["x='#", "'", CHECK_572, PRINT_558, *LATER_573], [4]),
    "a << in text": (['echo "<<E" > f', CHECK_572, PRINT_558, *LATER_573], [3]),
    # Checks the guard doesn't count (#572), so their end isn't asked for.
    "a case": (['case "$VALUE" in ANCHOR) ;; *) exit 1;; esac', PRINT_558, *LATER_573], [2]),
    "a loop": (["while " + TEST_572 + "; do exit 1; done", PRINT_558, *LATER_573], [2]),
}


def _run_573(lines: list[str]) -> tuple[list[int], int]:
    """The lines refused with the entry, and how many entries applied."""
    entry = guard.Allowed(W_558, "VALUE", "r", after="ANCHOR")
    used: set = set()
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    return sorted(f["line"] for f in guard.audit_body(body, None, (entry,), used)), len(used)


def _bash_prints_573(lines: list[str], root, value: str = "9Zq") -> bool:
    script = root / "step.sh"
    script.write_text("\n".join(lines) + "\n", encoding="utf-8")
    said = subprocess.run(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(script)], cwd=root,
                          env={"PATH": "/usr/bin:/bin", "VALUE": value, "ANCHOR": "9Zq", "SUMMARY": "s"}, stdin=subprocess.DEVNULL,
                          capture_output=True, text=True, timeout=30)
    return f"v={value}" in said.stdout + said.stderr


@pytest.mark.parametrize("form", sorted(BODIES_573 | HELD_573))
def test_issue_573_a_checks_block_ends_at_its_own_fi(form, tmp_path):
    lines, refused = (BODIES_573 | HELD_573)[form]
    assert not _bash_prints_573(lines, tmp_path), "bash stops before the print"
    assert _run_573(lines) == (refused, 1)


@pytest.mark.parametrize("form", sorted(PRINTS_573))
def test_issue_573_a_print_the_check_does_not_stop_is_still_refused(form, tmp_path):
    lines, refused = PRINTS_573[form]
    assert _bash_prints_573(lines, tmp_path), "bash prints the value"
    assert _run_573(lines) == (refused, 0)


@pytest.mark.parametrize("form", sorted(HARMLESS_573))
def test_issue_573_refused_although_harmless(form, tmp_path):
    lines, refused = HARMLESS_573[form]
    assert not _bash_prints_573(lines, tmp_path), "bash stops before the print"
    assert _run_573(lines) == (refused, 0)


def test_issue_573_a_source_check_on_one_line_holds_whatever_block_follows():
    for check in (CHECK_572, '[ "$VALUE" = ANCHOR ] || exit 1'):
        names_found, used = _source_558([check, *LATER_573])
        assert "VALUE" not in names_found and len(used) == 1


@pytest.mark.parametrize("lines", [
    lambda n: [CHECK_572, PRINT_558] * n,
    lambda n: [CHECK_572, *LATER_573 * n],
    lambda n: ["if true; then " * n + CHECK_572 + "; fi" * n, "fi"],
    lambda n: ["; ".join([CHECK_572] * n), "fi"],
    lambda n: [CHECK_572, 'cat "a" ' * n + '<<E "', "E", '"'],
    lambda n: [CHECK_572, *["cat <<E > f", "a", "E"] * n],
])
def test_issue_573_the_end_of_a_check_is_read_in_linear_time(lines):
    body = guard.Body(W_558, "Step", {}, lines(4000), 1)
    start = time.process_time()
    guard.checks_of(body).end_line("ANCHOR", 0)
    assert time.process_time() - start < 10


# --- #576: an entry is used where it suppresses a finding in every reading ----

AFTER_576 = guard.Allowed(W_558, "VALUE", "r", after="ANCHOR")
ENV_576 = guard.Allowed(W_558, "VALUE", "r", env="${{ inputs.value }}")
LINE_576 = guard.Allowed(W_558, "VALUE", "r", line=PRINT_558)
STEP_576 = guard.Allowed(W_558, "VALUE", "r", step="Step")
ASSIGNED_576 = guard.Allowed(W_558, "x", "r", assigned='x="$1"')
EVAL_576 = guard.Allowed(W_558, guard.EVAL_NAME, "r")
# A check and its print in an `if`: read line by line, the block of an `if`
# in a quote before them ends at this `fi`, below the print.
NESTED_576 = ["if true; then", "  " + CHECK_558, "  " + PRINT_558, "fi"]
# The entry applies in one reading, another reports the finding all the same:
# the lines, the entry, the lines refused.
SUPPRESSES_NOTHING_576 = {
    "after, an awk script's if": (["awk '", "if (/ANCHOR/) print", "' f", *NESTED_576], AFTER_576, [6]),
    "after, an if in a single quote": ([": '", "if ANCHOR", "'", *NESTED_576], AFTER_576, [6]),
    "after, an if in a double quote": (['x="', "if ANCHOR", '"', *NESTED_576], AFTER_576, [6]),
    "after, an if in an ANSI-C quote": ([": $'\\'", "if ANCHOR", "'", *NESTED_576], AFTER_576, [6]),
    "after, an if in a substitution": ([": $(", "if ANCHOR", "true )", *NESTED_576], AFTER_576, [6]),
    "after, a check in a quote": ([": '", CHECK_558, "'", *NESTED_576], AFTER_576, [6]),
    "env": (['x="', "VALUE=x$1", '"', PRINT_558], ENV_576, [4]),
    "line": ([": '", PRINT_558, "'", PRINT_558], LINE_576, [2, 4]),
    "step": (["awk '{", 'x="p$VALUE"', "}' f", "x=1", 'echo "x=$x"'], STEP_576, [5]),
}
# Nor does one for one of two names a refused print is built from.
PART_576 = {
    "part of a value": ([CHECK_558, 'x="$VALUE$OTHER"', 'echo "v=$x"'], AFTER_576, [3]),
}
# What stays isn't the finding the entry is for: it is used.
SUPPRESSES_576 = {
    "a leading value": ([CHECK_558, 'echo "$VALUE"'], AFTER_576, [2]),
    "another name": ([CHECK_558, 'echo "v=$VALUE o=$OTHER"'], AFTER_576, [2]),
    "another name in an eval": ([CHECK_558, 'eval "x=$VALUE$OTHER"'], AFTER_576, [2]),
    "the summary's rule": ([CHECK_558, 'echo "v=$VALUE" >> "$GITHUB_STEP_SUMMARY"; echo "v=$VALUE"'], AFTER_576, [2]),
    "a print before the check": ([PRINT_558, CHECK_558, PRINT_558], AFTER_576, [1]),
    "another print kept by one reading": (
        [CHECK_558, PRINT_558, 'x="', "VALUE=x$1", "if ANCHOR", '"', *NESTED_576], AFTER_576, []),
    "a name the print is built from": ([CHECK_558, 'x="$VALUE"', 'echo "v=$x"'], AFTER_576, []),
    "an assignment": (['x="$1"', 'echo "v=$x"'], ASSIGNED_576, []),
}


def _run_576(lines: list[str], *entries) -> tuple[list[dict], set]:
    """The findings, and the entries counted as used."""
    used: set = set()
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}", "OTHER": "${{ inputs.other }}"}, lines, 1)
    return guard.audit_body(body, None, entries, used), used


def _lines_576(findings: list[dict]) -> list[int]:
    return sorted({f["line"] for f in findings})


def test_issue_576_the_entry_of_the_issue_is_stale():
    # Closed by #572 already (its check stands in a quote); pinned here.
    findings, used = _run_576([": '", CHECK_558, "'", PRINT_558], AFTER_576)
    assert (_lines_576(findings), used) == ([4], set())


@pytest.mark.parametrize("form", sorted(SUPPRESSES_NOTHING_576 | PART_576))
def test_issue_576_an_entry_that_suppresses_nothing_is_not_used(form):
    lines, entry, refused = (SUPPRESSES_NOTHING_576 | PART_576)[form]
    findings, used = _run_576(lines, entry)
    assert (_lines_576(findings), used) == (refused, set())
    assert findings == _run_576(lines)[0], "without the entry the findings are the same"


@pytest.mark.parametrize("form", sorted(SUPPRESSES_576))
def test_issue_576_an_entry_that_suppresses_a_finding_is_used(form):
    lines, entry, refused = SUPPRESSES_576[form]
    findings, used = _run_576(lines, entry)
    assert (_lines_576(findings), used) == (refused, {entry})
    assert findings != _run_576(lines)[0], "without the entry a finding comes back"


def test_issue_576_two_entries_for_one_finding_are_both_used():
    for entries in ((AFTER_576, ENV_576), (AFTER_576, STEP_576)):
        assert _run_576([CHECK_558, PRINT_558], *entries) == ([], set(entries))


def test_issue_576_two_entries_that_hold_in_one_reading_each_are_both_used():
    # `after` fails where the quote's lines are read as statements, `env` where
    # the quote is read whole and the assignment after it with it.
    lines = ["y='", "if ANCHOR", "' VALUE=$1", *NESTED_576]
    assert [_lines_576(_run_576(lines, entry)[0]) for entry in (AFTER_576, ENV_576)] == [[6], [6]]
    assert _run_576(lines, AFTER_576, ENV_576) == ([], {AFTER_576, ENV_576})


def test_issue_576_an_entry_for_an_eval_line_covers_every_name_on_it():
    lines = [CHECK_558, 'eval "x=$VALUE$OTHER"']
    assert _run_576(lines, EVAL_576) == ([], {EVAL_576})
    assert _run_576(lines, AFTER_576, EVAL_576) == ([], {AFTER_576, EVAL_576})
    # A masked name is one eval reads all the same: the line names it still.
    masked = [CHECK_558, 'eval "x=$VALUE $(shown "$VALUE")"']
    findings, used = _run_576(masked, AFTER_576)
    assert (_lines_576(findings), used) == ([2], set())


def test_issue_576_an_entry_for_a_name_an_eval_finding_keeps_is_not_used():
    # One reading names only OTHER, another both: VALUE stays reported.
    lines = ['x="', "VALUE=x$1", '"', 'eval "y=$VALUE$OTHER"']
    findings, used = _run_576(lines, ENV_576)
    assert (_lines_576(findings), used) == ([4], set())
    kept = [f for f in findings if f not in _run_576(lines)[0]]
    assert len(kept) == 1 and "(OTHER)" in kept[0]["message"], "all the entry adds is the shorter message"


def test_issue_576_the_audit_names_the_entry_as_stale(tmp_path):
    lines, entry, _ = SUPPRESSES_NOTHING_576["after, an awk script's if"]
    write(tmp_path, W_558, "jobs:\n  a:\n    steps:\n      - name: Step\n        env:\n"
          "          VALUE: ${{ inputs.value }}\n        run: |\n" + "".join(f"          {line}\n" for line in lines))
    findings, stale = guard.audit(tmp_path, (entry,))
    assert len(findings) == 1 and stale == [entry]


# --- #564: the closers of a line, and the lines above a print, are read once --

INTO_SUMMARY_564 = '>> "$GITHUB_STEP_SUMMARY"'
TEE_ENV_564 = '| tee "$GITHUB_ENV"'
CLOSERS_564 = {
    "a group, piped": (4000, lambda n: ["{ echo a; } | cat; " * n, "true"]),
    "a subshell in a group, piped": (4000, lambda n: ["{ ( echo a ) | cat; } | cat; " * n, "true"]),
    "an if, piped": (4000, lambda n: ["if true; then echo a; fi | cat; " * n, "true"]),
    "a loop, piped": (4000, lambda n: ["while read -r x; do echo a; done | cat; " * n, "true"]),
    "a group, piped into tee": (4000, lambda n: ["{ echo a; } | tee f; " * n, "true"]),
    "groups nested on the line, piped": (8000, lambda n: ["{ " * n + "echo a; " + "} | cat; " * n, "true"]),
    "groups over lines, closed on one": (8000, lambda n: ["{"] * n + ["echo a", "} | cat; " * n, "true"]),
    "groups nested over lines, piped": (24000, lambda n: ["{"] * n + ["echo a"] + ["} | cat"] * n),
    "subshells nested over lines, into the summary":
        (24000, lambda n: ["("] * n + ["echo a"] + [f") {INTO_SUMMARY_564}"] * n),
}


@pytest.mark.parametrize("form", sorted(CLOSERS_564))
def test_issue_564_many_group_closers_are_read_in_linear_time(form):
    # Each closer copied and searched the rest of its line, and listed every
    # line of its group: over 15 s before, a second or two at most since.
    n, lines = CLOSERS_564[form]
    units = guard.logical_lines(lines(n))
    start = time.process_time()
    guard.redirected_groups(units)
    assert time.process_time() - start < 8


def test_issue_564_a_line_of_many_piped_groups_is_audited_in_linear_time():
    # 20 s at 2000 and about a minute at 4000 before, about 5 s since.
    start = time.process_time()
    n, lines = CLOSERS_564["a group, piped"]
    assert audit_lines(lines(n)) == []
    assert time.process_time() - start < 30


def test_issue_564_many_cats_on_one_line_are_searched_for_a_here_string_in_linear_time():
    # Each `cat` searched the rest of the line for its `<<<`: over 20 s before.
    start = time.process_time()
    assert guard.print_words("{ true; } | cat; " * 100000) == []
    assert time.process_time() - start < 8


def test_issue_564_a_cat_reads_the_next_here_string_of_its_part():
    line = "cat a cat b <<< c; cat <<< d; cat e; cat f <<< g"
    ends = [line.index(text) for text in (" c;", " d;", " g")]
    assert [(p.start(1), p.end()) for p in guard.print_words(line)] == [
        (0, ends[0]), (6, ends[0]), (19, ends[1]), (30, ends[2]), (37, ends[2])]
    # Only up to the end of the part asked for.
    assert [(p.start(1), p.end()) for p in guard.print_words(line, 19, 35)] == [(19, ends[1])]


def test_issue_564_many_prints_over_lines_are_read_in_linear_time():
    # Each print of a value walked over all the lines above it for a refusal.
    n = 24000
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, [PRINT_558] * n, 1)
    checker = guard.Checker(body, [body], (), set())
    start = time.process_time()
    assert not any(checker.refused_before("VALUE", k) for k in range(n))
    assert time.process_time() - start < 5


@pytest.mark.parametrize(("lines", "redirected", "envfile", "summary", "piped"), [
    # The file stands after the first closer and before the second, whose
    # group goes into `cat` only -- and the other way round.
    (["{", "echo a", f"}} {TEE_ENV_564}; {{", "echo b", "} | cat"],
     set(), {0, 1, 2}, set(), {0, 1, 2, 3, 4}),
    (["{", "echo a", "} | cat; {", "echo b", f"}} {TEE_ENV_564}"], set(), {2, 3, 4}, set(), {0, 1, 2, 3, 4}),
    # One match answers for both closers it stands behind, not for the third.
    (["{", "{", "{", "echo a", f"}} | cat; }} {TEE_ENV_564}; }} | cat"],
     set(), {1, 2, 3, 4}, set(), {0, 1, 2, 3, 4}),
    # A match that starts inside an earlier one counts for a later closer.
    (["{", "{", "echo a", f"}} | tee ( }} {TEE_ENV_564}"], set(), {0, 1, 2, 3}, set(), {0, 1, 2, 3}),
    # Both files after one closer: the summary is read first.
    (["true; {", "echo a", f"}} {TEE_ENV_564} | tee \"$GITHUB_STEP_SUMMARY\""],
     {1}, set(), {0, 1, 2}, {0, 1, 2}),
    # Nothing but blanks after the pipe: the next shell line with text, a comment too.
    (["{", "echo a", "} |  ", "", TEE_ENV_564[2:]], set(), {0, 1, 2}, set(), {0, 1, 2}),
    (["{", "echo a", "} |", "# x", TEE_ENV_564[2:]], set(), set(), set(), {0, 1, 2}),
    (["{", "echo a", "} |"], set(), set(), set(), {0, 1, 2}),
    # A statement before the opener or after the closer keeps its own line a log line.
    (["true; {", "echo a", f"}} {INTO_SUMMARY_564}; true"], {1}, set(), {0, 1, 2}, set()),
    (["true; { echo a; } " + INTO_SUMMARY_564 + "; true"], set(), set(), {0}, set()),
    # A heredoc's line inside the group is no shell line.
    (["true; {", "cat <<E", "a", "E", f"}} {TEE_ENV_564}"], set(), {0, 1, 3}, set(), {0, 1, 3}),
    # Nested subshells over lines: the inner one only, then both.
    (["(", "(", "echo a", ') >> "$GITHUB_ENV"', ")"], set(), {1, 2, 3}, set(), set()),
    (["(", "(", "echo a", ') >> "$GITHUB_ENV"', f") {INTO_SUMMARY_564}"],
     set(), {1, 2, 3}, {0, 1, 2, 3, 4}, set()),
])
def test_issue_564_each_closer_sends_its_group_where_it_did(lines, redirected, envfile, summary, piped):
    assert guard.redirected_groups(guard.logical_lines(lines)) == (redirected, envfile, summary, piped)


REFUSAL_564 = ["if [[ \"$VALUE\" == *[[:cntrl:]]* || \"$VALUE\" == *'##['* ]]; then", "  exit 1", "fi"]
OTHER_564 = [line.replace("VALUE", "OTHER") for line in REFUSAL_564]


@pytest.mark.parametrize(("lines", "refused"), [
    ([PRINT_558, *REFUSAL_564, PRINT_558], [1]),  # only below its `fi`
    ([*OTHER_564, PRINT_558], [4]),
    ([*OTHER_564, *REFUSAL_564, PRINT_558], []),
    # The first refusal that holds counts: one without its `exit`, then one with it.
    ([REFUSAL_564[0], "  true", "fi", PRINT_558, *REFUSAL_564, PRINT_558], [4]),
    # An assignment after a refusal voids it, also below the print; a later refusal holds.
    ([*REFUSAL_564, PRINT_558, 'VALUE="$1"'], [4]),
    ([*REFUSAL_564, PRINT_558, 'VALUE="$1"', *REFUSAL_564, PRINT_558], [4]),
    (['VALUE="$1"', *REFUSAL_564, PRINT_558], []),
])
def test_issue_564_a_refusal_covers_the_prints_it_did(lines, refused):
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    assert sorted({f["line"] for f in guard.audit_body(body, entries=())}) == refused


# --- #567: the assignments of a line are read in place, not on copies of it ---

# A character of four bytes makes a copy of a line that ends in it dear.
TAIL_567 = "echo '" + "a" * 2000000 + "' \U00020000"
ASSIGNMENTS_567 = {
    "statements, a long tail": (32000, lambda n: "x=1; " * n + TAIL_567, [("x", "1")]),
    "case arms, a long tail": (32000, lambda n: "case x in " + "x) a[1<<b]=x;; " * n + "esac; " + TAIL_567,
                               [("a", "+x")]),
    "after a !": (16000, lambda n: "! x=1; " * n, [("x", "1")]),
    "one chain": (500000, lambda n: "x=1 " * n, [("x", "1")]),
}


@pytest.mark.parametrize("form", sorted(ASSIGNMENTS_567))
def test_issue_567_many_assignments_on_one_line_are_read_in_linear_time(form):
    # The rest of the line was copied per assignment, the text before it per
    # `!`, and a chain's words were taken off its front one by one: 25 to 50 s
    # on an idle machine before, 3 s at most since.
    n, line, each = ASSIGNMENTS_567[form]
    unit = guard.Logical(0, line(n), "sh")
    start = time.process_time()
    found = guard.assignments(unit)
    assert time.process_time() - start < 12
    assert found == each * n


@pytest.mark.parametrize(("line", "found"), [
    # A `!` starts a statement at the line's start, after an operator and
    # after a reserved word, blanks between or not.
    ("! x=1", [("x", "1")]),
    ("a;! x=1 &&  ! y=2 | ! z=3", [("x", "1"), ("y", "2"), ("z", "3")]),
    ("if ! x=1; then\t! y=2; fi", [("x", "1"), ("y", "2")]),
    ("{ ! x=1; }; ( ! y=2 )", [("x", "1"), ("y", "2")]),
    ("time  ! x=1", [("x", "1")]),
    # Elsewhere it is an argument.
    ("[[ ! x=1 ]]", []),
    ("a ! x=1; ! y=2", [("y", "2")]),
    ("athen ! x=1", []),
    ("! ! x=1", []),
    ("'a;' ! x=1", []),
    # A command word after the last assignment: they set its environment.
    ("x=1 y=2 cmd; z=3", [("x", None), ("y", None), ("z", "3")]),
    ("x=1 2cmd", [("x", None)]),
    ("x=1 'a b'", [("x", None)]),
    # A redirect, a comment or an operator is none.
    ("x=1 2> f; y=2 > f; z=3 # c", [("x", "1"), ("y", "2"), ("z", "3")]),
    ("x=1  && y=2  ", [("x", "1"), ("y", "2")]),
])
def test_issue_567_the_assignments_of_a_line_are_the_same(line, found):
    assert guard.assignments(guard.Logical(0, line, "sh")) == found


# --- #574: the prints of a line, and the lines an entry names, are read once --

LEADS_574 = "<leading value>"
PRINTS_574 = {
    'echo "a" ': [],
    "echo a ": [],
    "echo 'a' ": [],
    'echo -n "a" ': [],
    'echo -e "a$VALUE" ': ["VALUE", guard.ESCAPE_NAME],
    'echo "$VALUE" ': ["VALUE", LEADS_574],
    'printf "a" ': [],
    'printf "%s" "a" ': None,
    '/bin/echo "a" ': [],
    'command echo "a" ': [],
    'env A=1 echo "a" ': [],
    'cat <<< "$VALUE" ': ["VALUE", LEADS_574],
    'echo "a" >&2 ': [],
    'echo "a" | ': [],
    'echo "v=$VALUE" | ': ["VALUE"],
    'echo "$(echo "a")" ': None,
}
ENDS_574 = {
    "joined lines": ['echo "a" \\'] * 2000 + ["true"],
    "joined lines, piped": ['echo "a" | \\'] * 2000 + ["cat"],
    "one pipe after all": ['echo "a" ' * 2000 + "| sed p"],
    "one pipe into a file": ['echo "v=$VALUE" ' * 2000 + '| tee -a "$GITHUB_OUTPUT"'],
    "a cut default": ['echo "a" ' * 2000 + "${x:-a;b}"],
    "a format each": [" ".join(f'printf "a{i}%s" "v$VALUE"' for i in range(2000))],
}


def _seconds_574(lines):
    start = time.process_time()
    audit_lines(lines)
    return time.process_time() - start


@pytest.mark.parametrize("statement", sorted(PRINTS_574))
def test_issue_574_many_prints_in_one_statement_are_read_in_linear_time(statement):
    # Every print has all the words after it, and each read them again: 10 to
    # 30 s on an idle machine before, under a second since.
    assert _seconds_574([statement * 2000 + "true"]) < 4


@pytest.mark.parametrize("form", sorted(ENDS_574))
def test_issue_574_prints_with_a_common_end_are_read_in_linear_time(form):
    assert _seconds_574(ENDS_574[form]) < 4


@pytest.mark.parametrize("statement", sorted(s for s, names in PRINTS_574.items() if names is not None))
def test_issue_574_many_prints_in_one_statement_are_found_as_one_is(statement):
    assert audit_lines([statement * 3 + "true"]) == PRINTS_574[statement]


def _checker_574(lines, *entries):
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    return guard.Checker(body, [body], entries, set())


def test_issue_574_many_prints_below_an_after_check_are_read_in_linear_time():
    # The issue's own form, linear since #564: each print walked over all the
    # lines above it before, over a minute.
    n = 24000
    checker = _checker_574([CHECK_558] + [PRINT_558] * n, AFTER_576)
    start = time.process_time()
    assert all(checker.clean_shell("VALUE", k) for k in range(1, n + 1))
    assert time.process_time() - start < 8


def test_issue_574_a_line_entry_is_looked_up_in_the_body_once():
    n = 6000
    lines = [f'echo "v{i}=$VALUE"' for i in range(n)]
    checker = _checker_574(lines, guard.Allowed(W_558, "VALUE", "r", line=lines[7]))
    start = time.process_time()
    assert [k for k in range(n) if checker.allowed("VALUE", k, shell=True)] == [7]
    assert time.process_time() - start < 2


def test_issue_574_an_assigned_entry_is_looked_up_in_the_body_once():
    n = 24000
    origin = 'x="$(cat f)"'
    checker = _checker_574([PRINT_558, origin] + ['echo "v=$x"'] * n, guard.Allowed(W_558, "x", "r", assigned=origin))
    start = time.process_time()
    assert [k for k in range(n + 2) if not checker.allowed("x", k, shell=True)] == [0, 1]
    assert time.process_time() - start < 12


@pytest.mark.parametrize("line", [
    'echo "a" echo -n -e "x\\n$V" echo "$V" b',
    "echo -e a\\ '\\c' echo \"$V\" echo -E -e '\\n' $V",
    "printf '%s\\n' a printf '%s%s ' \"$V\" b printf 'a%b' $V c",
    "printf '%d %s' 1 $V printf '%*d' 2 $V printf '%s\\c' a $V",
    "printf '\\n' $V printf '%%' $V printf -- ' %s' $V printf -v x $V",
    "echo > f a echo 2>&1 $V > g echo >&2",
    "echo $V; echo a # echo $V",
    "printf 'a%s' $V a printf 'b%s' $V a printf 'b\\n%s' a $V",
])
def test_issue_574_each_print_of_a_line_prints_what_it_would_alone(line):
    for m in guard.shell_prints(line):
        words = guard.shell_print_words(line, m.end())
        if m.group(1) == "echo":
            options = list(itertools.takewhile(lambda w: re.fullmatch("-[neE]+", w), words))
            flags = [c for c in "".join(options) if c in "eE"]
            printed = " ".join(words[len(options):])
            escapes = flags[-1:] == ["e"]
            expected = guard.print_escapes(printed) if escapes else printed, escapes and guard.VALUE in printed
        elif words[0] == "-v":
            expected = "", False
        else:
            words = words[1:] if words[0] == "--" else words
            printed, escaped = guard._printf_output(words[0], words[1:])
            expected = printed, escaped or guard.VALUE in words[0]
        starts = any(part.lstrip(" \t\v\f").startswith(guard.VALUE)
                     for part in expected[0].split(guard.PRINT_STOP)[0].split("\n"))
        assert guard.print_args(line).printed(m) == (starts, expected[1]), line[m.start(1):]


@pytest.mark.parametrize(("line", "kept"), [
    ('echo "a" echo "$b" c', [(0, 20)]),
    ("echo 'a' \\\" echo ${b:-\"c\"} $", [(0, 28)]),
    # The second copy starts in the quote the first leaves open.
    ("echo '$b' echo \"a", [(0, 17), (10, 17)]),
    ("echo a echo 'b", [(0, 14), (7, 14)]),
    ("echo } echo ${b:-a", [(0, 18), (7, 18)]),
    ("echo a echo ${b:-a", [(0, 18)]),  # no `}` in either: no expansion
])
def test_issue_574_only_a_repeated_end_is_read_once(line, kept):
    spans = [(m.start(1), len(line)) for m in guard.shell_prints(line)]
    assert len(spans) == 2
    assert guard.without_repeated_ends(line, spans) == kept


@pytest.mark.parametrize(("line", "names"), [
    ("echo '$VALUE' echo b", []),
    # In the open quote, the text of the second print is read as expanded, as before.
    ("echo a echo '$VALUE' \"b", ["VALUE", guard.OPEN_QUOTE_NAME]),
    ("echo a echo \"$VALUE\" | tee \"$OTHER\" | sed \"$x\"", ["VALUE", LEADS_574, "x"]),
    ("printf '%d' 1 printf '%s' \"$x\" printf 'a%d' \"$VALUE\"", ["x", "VALUE", LEADS_574]),
])
def test_issue_574_the_names_of_a_line_of_prints_are_the_same(line, names):
    assert sorted(set(audit_lines([line]))) == sorted(set(names))


@pytest.mark.parametrize("line", ["echo -n ", "echo -e ", "x=1; echo -n  "])
def test_issue_574_an_echo_option_and_a_blank_at_the_line_end_is_read(line):
    # An IndexError before (#593): the line was copied from the next word on.
    assert audit_lines([line]) == []


# #582: a comment, quote, substitution or heredoc the guard ended elsewhere
# than bash, so the print after it was not read. Each line prints the value
# under `bash -eo pipefail`.
@pytest.mark.parametrize("lines", [
    # A backslash at the end of a comment joins no line on.
    ['echo a > f # b \\', 'echo "$VALUE"'],
    ['x=1 # it\'s \\', 'echo "$VALUE"'],
    # A quoted `)` in a process substitution or a command substitution.
    ['cat <(echo "a ) $VALUE")'],
    ['cat <(echo "a ) b"); echo "$VALUE"'],
    ['x=$(: ")"); echo "$VALUE"'],
    # ... and in a substitution inside one's double quotes.
    [': $(: "$(: ")")"); echo "$VALUE"'],
    ['x=$(echo "$(echo ")")" "$VALUE" >&2)'],
    # ... and after a `$'...'` with an escaped quote in one.
    [": $(echo $'a\\'b' ')'); echo \"$VALUE\""],
    # A quoted `}` in an expansion.
    ["x=a; echo a ${x:-'}'} \"$VALUE\""],
    # `a \` joins the next line, so that `E` ends no heredoc.
    ["cat <<E", "a \\", "E", "$VALUE", "E"],
    ["cat <<-E", "\ta \\", "\tE", "$VALUE", "\tE"],
    # A substitution over lines of an unquoted heredoc.
    ["cat <<EOF > f", "$(", 'echo "$VALUE" >&2', ")", "EOF"],
    ["cat <<EOF > f", "`", 'echo "$VALUE" >&2', "`", "EOF"],
    # bash unescapes `\$` inside a backtick.
    ['x=`echo "\\$VALUE" >&2`'],
    ["cat <<EOF > f", '`echo "\\$VALUE" >&2`', "EOF"],
])
def test_issue_582_a_print_after_a_construct_bash_ends_elsewhere_is_refused(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    # Refused before #582 too; pinned, as the readings changed around them.
    # A plain `{` opens nothing in an expansion: bash ends `${x:-{}` at its
    # first `}`, so the `'` after it is inside the double quotes.
    ['x=; echo "${x:-{}\' $VALUE \'"'],
    # `E\`, then an empty line, ends the heredoc `E`.
    ["cat <<E", "E\\", "", 'echo "$VALUE"', "E"],
    # `<<-` strips the leading tabs of the joined line: `\`, then a tab and
    # `E`, ends the heredoc.
    ["cat <<-E >/dev/null", "\\", "\tE", 'echo "$VALUE"', "E"],
])
def test_issue_582_a_print_after_a_construct_bash_ends_as_read_before_stays_refused(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    # The check is heredoc text to bash: `x \` joins its `E` on.
    ["cat > f <<E", "x \\", "E", 'if [[ "$VALUE" != ok ]]; then exit 1; fi', "E", 'echo "v=$VALUE"'],
    # The opener a line continuation splits: bash opens `<<E`.
    ["cat > f <\\", "<E", 'if [[ "$VALUE" != ok ]]; then exit 1; fi', "E", 'echo "v=$VALUE"'],
])
def test_issue_582_an_allowed_check_bash_reads_as_heredoc_text_does_not_count(lines):
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    entry = guard.Allowed(W_558, "VALUE", "r", after='"$VALUE" != ok')
    found = guard.audit_body(body, entries=(entry,))
    assert [f["line"] for f in found if f["message"].startswith("`VALUE`")] == [len(lines)]


@pytest.mark.parametrize("lines", [
    # What bash reads the same way as before.
    ["cat > f <<E", "x \\\\", "E", 'if [[ "$VALUE" != ok ]]; then exit 1; fi', 'echo "v=$VALUE"'],
    ["cat > f <<'E'", "x \\", "E", 'if [[ "$VALUE" != ok ]]; then exit 1; fi', 'echo "v=$VALUE"'],
])
def test_issue_582_an_allowed_check_after_a_heredoc_bash_ends_counts(lines):
    body = guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    entry = guard.Allowed(W_558, "VALUE", "r", after='"$VALUE" != ok')
    assert guard.audit_body(body, entries=(entry,)) == []


@pytest.mark.parametrize("lines", [
    ["echo a # b \\", "echo c"],
    ['cat <(echo "a ) b")'],
    ["x=a; echo a ${x:-'}'} b"],
    ["cat <<E", "a \\", "E", "b", "E"],
    ['x=`echo "\\$y"`'],
    ["cat <<EOF > f", "$(", "echo a >&2", ")", "EOF"],
])
def test_issue_582_the_constructs_without_a_value_pass(lines):
    assert audit_lines(lines) == []


def test_issue_582_process_substitutions_end_where_substitutions_do():
    text = 'cat <(echo "a ) $VALUE")'
    assert guard.process_substitutions(text) == [("<", 6, 23)]
    assert [s for s in guard.substitutions(text) if s[0] in "<>"] == guard.process_substitutions(text)


def test_issue_582_a_comment_backslash_continues_only_an_open_context():
    assert not guard.continues_line("echo a # b \\")
    assert guard.continues_line("x=$(echo a # b \\")
    assert guard.continues_line('echo "a # b \\')
    assert guard.read_apart(["echo a # b \\", "echo c"])


def test_issue_582_an_expansion_left_open_is_read_in_linear_time():
    # Each `'}'` is quoted: no `${` closes, read once for the line, not
    # once per `${` (RecursionError at 1000 in a reading that did).
    start = time.monotonic()
    assert audit_lines(["echo " + "${x:-'}' " * 2000 + '"$VALUE"'])
    assert time.monotonic() - start < 15


@pytest.mark.parametrize("lines", [
    # Refused although harmless: bash sends the substitution's stderr where
    # the opener sends it, into `f` (#582).
    ["cat > f 2>&1 <<E", "$(", 'echo "$VALUE" >&2', ")", "E"],
    ["cat > f 2>&1 <<E", '`echo "\\$VALUE" >&2`', "E"],
])
def test_issue_582_a_print_bash_keeps_off_the_log_is_refused_although_harmless(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    # Inside double quotes a `'` in the word of a `-`, `+` or `=` is a
    # character: bash expands the value in it (#582).
    ['x=; echo "a ${x:-\'$VALUE\'}"'],
    ['x=; echo "a ${x:-\'}$VALUE\'}"'],
    ['x=; echo "a ${x:+\'$VALUE\'}"'],
    ['x=; echo "a ${x+\'$VALUE\'}"'],
    ['x=; echo "a ${x:=\'$VALUE\'}"'],
    ['x=', 'echo "a ${x:-\'}" "$VALUE" "\'}" >&2'],
    ["x=; printf 'v %s\\n' \"${x:-'}\" \"$VALUE\" \"'}\""],
    ['x=; echo a"${x:-\'}"$VALUE"\'}"'],
])
def test_issue_582_a_value_in_single_quotes_of_a_double_quoted_default_word_is_refused(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    # Outside double quotes the `'...'` quotes; a `?` word and a pattern
    # read their single quotes as quotes in double quotes too (#582).
    ["x=; echo a ${x:-'$VALUE'}"],
    ['x=; echo "a ${x:?\'}$VALUE\'}"'],
    ['x=a; echo "a ${x/a/\'$VALUE\'}"'],
    ['x=a; echo "a ${x#\'$VALUE\'}"'],
])
def test_issue_582_a_value_in_single_quotes_bash_keeps_literal_passes(lines):
    assert not audit_lines(lines)


def value_lines(lines: list[str]) -> list[int]:
    """The lines of a body refused for `VALUE`, 1-based."""
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1)
    return sorted({f["line"] for f in guard.audit_body(body, entries=()) if f["message"].split("`")[1] == "VALUE"})


@pytest.mark.parametrize("lines", [
    # A comment in a substitution over heredoc lines runs to the line end,
    # a `)` in it included (#582).
    ["cat > f <<EOF", "$(", "# )", 'echo "$VALUE" >&2', ")", "EOF"],
    ["cat > f <<EOF", "$(echo a # )", 'echo "$VALUE" >&2', ")", "EOF"],
    # Where the guard can't tell its close, every line to the heredoc's end
    # is read as the log, failing closed (#582).
    ["cat > f <<EOF", "$(", "case a in a) true;; esac", 'echo "$VALUE" >&2', ")", "EOF"],
    ["cat > f <<EOF", "$("] + ["true"] * 60 + ['echo "$VALUE" >&2', ")", "EOF"],
])
def test_issue_582_a_print_in_a_substitution_over_heredoc_lines_is_refused(lines):
    assert value_lines(lines) == [lines.index('echo "$VALUE" >&2') + 1]


@pytest.mark.parametrize("lines", [
    # A comment's value in such a substitution is no print; a run that
    # closes ends before the heredoc's text (#582).
    ["cat > f <<EOF", "$(", "echo a # $VALUE", ")", "EOF"],
    ["cat > f <<EOF", "$(echo a)", "# $VALUE )", "EOF"],
    ["cat > f <<EOF", "$(", "true", ")", "$VALUE", "EOF"],
])
def test_issue_582_a_value_a_substitution_over_heredoc_lines_does_not_print_passes(lines):
    assert not audit_lines(lines)


def test_issue_582_a_value_in_a_substitution_over_heredoc_lines_the_guard_cannot_close_is_refused_although_harmless():
    # The `case` hides the close: the value is read as the log, though bash
    # writes it into `f` (#582).
    lines = ["cat > f <<EOF", "$(", 'case a in a) echo "$VALUE";; esac', ")", "EOF"]
    assert value_lines(lines) == [3]


# #581: a group's or a descriptor's redirect the guard read as taking a print
# off the log that bash still sends there. Each body prints the value under
# `bash -eo pipefail`.
ISSUE_581_REFUSED = [
    # A redirect before the print word is the print's own.
    ['{ >&2 echo "$VALUE"; } > f'],
    ['( >&2 echo "$VALUE" ) > f'],
    ['if true; then >&2 echo "$VALUE"; fi > f'],
    ['{ > /dev/stderr echo "$VALUE"; } > f'],
    ['{ > >(cat >&2) echo "v=$VALUE"; } > f'],
    ['>&2 echo "$VALUE" | grep -v q > f'],
    # An inner group, compound or subshell whose closer sends it to stderr.
    ['{ { echo "$VALUE"; } >&2; } > f'],
    ['{ { echo "$VALUE"; } | cat >&2; } > f'],
    ['{ { echo "$VALUE"; } | tee /dev/stderr; } > f'],
    ['{ while true; do echo "v=$VALUE"; break; done >&2; } > f'],
    ['until while true; do echo "v=$VALUE"; break; done >&2; do :; done > f'],
    ['if while true; do echo "v=$VALUE"; break; done >&2; then :; fi > f'],
    ['(echo "v=$VALUE") >&2 | > f cat'],
    ['(echo "v=$VALUE") >&2 | grep -v q > f'],
    ['{ echo "$VALUE"; } >&2 | grep -v q > f'],
    ['{ { echo "$VALUE"; } >&2 | grep -v q > f; } > g'],
    ["{", "  {", '    echo "$VALUE"', "  } >&2", "} > f"],
    ["{", "  {", '    echo "$VALUE"', "  } | cat >&2", "} > f"],
    ["{", "  while true; do", '    echo "$VALUE"; break', "  done >&2", "} > f"],
    ["{", "  (", '    echo "$VALUE"', "  ) >&2", "} > f"],
    # A group opened after a pipe is closed by its own closer.
    ['{ echo "$VALUE"; true | { cat; } > f; }'],
    ['if true; then echo "$VALUE"; true | { cat; } > f; fi'],
    ['for i in 1; do echo "$VALUE"; true | { cat; } > f; done'],
    ['case a in a) echo "$VALUE"; true | { cat; } > f;; esac'],
    ['{ echo "$VALUE"; true |& { cat; } > f; }'],
    ["{", '  echo "$VALUE"', "  true | {", "    cat", "  } > f", "}"],
    ["{", '  echo "$VALUE"', "  true | { cat", "  } > f", "}"],
    # `{n}>` opens another descriptor: stdout stays on the log.
    ['echo "$VALUE" {n}> f'],
    ['echo "$VALUE" {fd}>> f'],
    ['{ echo "$VALUE"; } {n}> f'],
    # A redirect before the command a print pipes into.
    ["cat >&2 <(printf '%s\\n' \"$VALUE\") | > f cat"],
    ['echo "$VALUE" | > f tee /dev/stderr'],
]


@pytest.mark.parametrize("lines", ISSUE_581_REFUSED)
def test_issue_581_a_print_a_redirect_sends_to_the_log_is_refused(lines):
    assert "VALUE" in audit_lines(lines)


# `'v=%s'`: a `'%s'` first is a leading value of its own.
@pytest.mark.parametrize("lines", [[line.replace("$VALUE", "a").replace("'%s", "'v=%s") for line in lines]
                                   for lines in ISSUE_581_REFUSED])
def test_issue_581_the_forms_without_a_value_pass(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    # A `{` after a pipe left open on its line is no alone `{`: its closer
    # takes no line off the log, nor is an earlier group, closed already,
    # read as its opener (review of #581: the value on line 4 was lost).
    ["{", "echo a", "}", 'echo "$VALUE"', "true | {", "cat", "} > f"],
    ["{", "echo a", "}", 'echo "$VALUE"', "true |& {", "cat", "} >> f"],
    ["{", "echo a", "}", 'echo "$VALUE"', "true | { cat", "} > f; echo"],
    ["{", ":", "}", 'echo "$VALUE"', "true | {", "cat; } > f2", "f() {", ":", "} > g"],
    ["{", ":", "}", 'echo "$VALUE"', "case x in a|{) :;; esac", "f() {", ":", "} > g"],
    ["x() {", ":", "}", "{", 'echo "$VALUE"', "true | {", "cat", "} > f", "}"],
    # ... nor where its `}` stands inside a line, so a later closer pairs
    # with the enclosing `{` (second review of #581).
    ["{", "true | {", "cat; }", "}", 'echo "$VALUE"', "g() {", "true", "} > f"],
    ["{", "true | {", "cat", "}; }", 'echo "$VALUE"', "g() {", "true", "} > f"],
    ["{", "{", "true | {", "cat", "} }", "}", 'echo "$VALUE"', "g() {", "true", "} > f"],
    ["{", "true | {", "cat; }", "}", 'echo "$VALUE"', "if true; then {", "true", "} > f", "fi"],
])
def test_issue_581_a_print_before_a_group_opened_after_a_pipe_over_lines_is_refused(lines):
    assert value_lines(lines) == [lines.index('echo "$VALUE"') + 1]


@pytest.mark.parametrize("line", [
    # A print feeding a group opened after a pipe goes where that group's
    # closer sends its output (third review of #581; refused before #581,
    # its groups read in the wrong pairs).
    '{ echo "$VALUE" | { cat; } >&2; } > f',
    '{ echo "$VALUE" |& { cat; } > /dev/stderr; } > f',
    '{ echo "$VALUE" | for i in 1; do cat; done >&2; } > f',
    '{ echo "$VALUE" | case a in a) cat;; esac >&2; } > f',
    '{ echo "$VALUE" | if true; then cat; fi >&2; } > f',
    '{ echo "$VALUE" | { cat | { cat; }; } >&2; } > f',
    '{ echo "$VALUE" | { cat; } | sed p >&2; } > f',
    '{ echo "$VALUE" | { cat; } | tee /dev/stderr; } > f',
    '{ echo "$VALUE" | { cat; } | { cat; } >&2; } > f',
    '{ { echo "$VALUE"; } | { cat; } >&2; } > f',
    '{ ( echo "$VALUE" ) | { cat; } >&2; } > f',
    '{ cat <(echo "$VALUE") | { cat; } >&2; } > f',
    '{ true | { echo "$VALUE"; } | { cat; } >&2; } > f',
    '{ true | { echo "$VALUE" | { cat; } >&2; }; } > f',
    'while true; do echo "$VALUE" | { cat; } >&2; break; done > f',
    '{ echo "$VALUE" | ( cat ) >&2; } > f',
])
def test_issue_581_a_print_feeding_a_group_opened_after_a_pipe_to_stderr_is_refused(line):
    assert "VALUE" in audit_lines([line])


@pytest.mark.parametrize("line", [
    # What the fed group does with its input isn't read (fourth review of
    # #581): a print that feeds it stays on the log, failing closed.
    '{ echo "$VALUE" | { true; cat >&2; }; } > f',
    '{ echo "$VALUE" | { ( cat ) >&2; }; } > f',
    '{ echo "$VALUE" | { true && cat >&2; }; } > f',
    '{ echo "$VALUE" | if true; then true; cat >&2; fi; } > f',
    '{ echo "$VALUE" | case a in a) true; cat >&2;; esac; } > f',
    '{ { true; echo "$VALUE" | { true; cat >&2; }; }; } > f',
    '{ true | { echo "$VALUE" | { true; cat >&2; }; }; } > f',
])
def test_issue_581_a_print_feeding_a_group_whose_statements_print_to_stderr_is_refused(line):
    assert "VALUE" in audit_lines([line])


@pytest.mark.parametrize("line", [
    # Refused although harmless, as before #581: bash writes the value into
    # `f` or `g`.
    '{ echo "$VALUE" | { cat; } > g; } > f',
    '{ echo "$VALUE" | { cat; }; } > f',
])
def test_issue_581_a_print_feeding_a_group_opened_after_a_pipe_is_refused_although_harmless(line):
    assert "VALUE" in audit_lines([line])


@pytest.mark.parametrize("lines", [
    # The closer's statement ends at the compound's first `;` (fifth review
    # of #581): `} | { : > h` read as a file write.
    ['true | { echo "$VALUE"; } | { : > h; cat; }'],
    ['true | for x in 1; do echo "$VALUE"; done | { : > h; cat; }'],
    ['true | { echo "$VALUE"; } | if : > h; then cat; fi'],
    ['true | { echo "$VALUE"; } | { : > h && cat; }'],
    ['true | { echo "$VALUE"; } | { : > h & cat; }'],
    ['true | { echo "$VALUE"; } |& { : > h; cat; }'],
    ['true | { echo "$VALUE"; } | while : > h; do cat; break; done'],
    ['true | { echo "$VALUE"; } | { { : > h; cat; }; }'],
    ['true | { echo "$VALUE"; } | { : > h', 'cat; }'],
    ['true | { echo "$VALUE"; } | { : > h', 'cat', '}'],
    ['true | if true; then echo "$VALUE"; fi | { : > h; cat; }'],
    ['true | while true; do echo "$VALUE"; break; done | { : > h; cat; }'],
    ['{ echo "$VALUE"; } | { : > h; cat; }'],
    ['( echo "$VALUE" ) | { : > h; cat; }'],
    ['{ true | { echo "$VALUE"; } | { : > h; cat >&2; }; } > f'],
    ['{ true | { echo "$VALUE"; } | { : > h; cat; } >&2; } > f'],
    # Sixth review: the compound's first statement holds a pipe of its own.
    ['true | { echo "$VALUE"; } | { true | : > h; cat; }'],
    ['true | { echo "$VALUE"; } | { true |& : > h; cat; }'],
    ['true | { echo "$VALUE"; } | while true | : > h; do cat; break; done'],
    ['true | { echo "$VALUE"; } | if true | : > h; then cat; fi'],
    ['true | { echo "$VALUE"; } | { true | : > h', 'cat; }'],
    ['true | { echo "$VALUE"; } | { "true" | : > h; cat; }'],
    ['true | { echo "$VALUE"; } | { true | > h :; cat; }'],
    ['true | { echo "$VALUE"; } | { true | : > h; cat; } | cat'],
    ['true | { echo "$VALUE"; } | { true | : > h; cat >&2; }'],
    ['true | ( echo "$VALUE" ) | { true | : > h; cat; }'],
    # A `{`-alone group over lines whose closer pipes into a compound.
    ['{', 'echo "$VALUE"', '} | { : > h; cat; }'],
    ['{', 'echo "$VALUE"', '} | { true | : > h; cat; }'],
])
def test_issue_581_a_print_a_closer_pipes_into_a_compound_is_refused(lines):
    assert "VALUE" in audit_lines(lines)


def test_issue_581_a_print_a_closer_pipes_into_a_compound_is_refused_although_harmless():
    # bash writes the value into `h`; where the compound sends it isn't read.
    assert "VALUE" in audit_lines(['{ echo "$VALUE"; } | { cat > h; }'])


@pytest.mark.parametrize("closer, into", [
    ("} | { : > h", True),
    ("} |& if : > h", True),
    ("} | ! { cat", True),
    ("} | ", True),
    ("} | cat > h", False),
    ("} > h", False),
    ('} | grep "{" > h', False),
    ("} | { true | : > h", True),
    ("} | cat; { x; }", False),
])
def test_issue_581_a_closer_piped_into_a_compound_is_told(closer, into):
    assert guard.pipes_into_compound(closer) is into


def test_issue_581_a_line_of_groups_opened_after_pipes_is_read_in_linear_time():
    start = time.monotonic()
    assert audit_lines(["true" + ' | { echo "$VALUE"' * 3000])
    assert time.monotonic() - start < 20


def test_issue_581_an_inner_group_after_a_pipe_that_sends_to_stderr_stays_refused():
    # Refused before #581 too, as its `{` after the pipe went unread; read
    # as a group now, its closer's `>&2` keeps it on the log (#581).
    assert "VALUE" in audit_lines(["{", "  true | {", '    echo "$VALUE"', "  } >&2", "} > f"])


@pytest.mark.parametrize("lines", [
    # bash writes each into `f` and prints nothing (#581): a group opened
    # after a pipe on one line holds its prints, as one opened first does.
    ['true | { echo "$VALUE"; } > f'],
    # A word joined to `{n}` is no descriptor's name: stdout's redirect.
    ['echo "$VALUE" x{n}> f'],
    ['echo "$VALUE" "x"{n}> f'],
    ['echo "$VALUE" ${n}> f'],
    ['echo "$VALUE" a\\ {n}> f'],
])
def test_issue_581_a_print_bash_sends_into_a_file_passes(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    # Refused although harmless: bash writes the value into `f` (#581).
    ['echo "$VALUE" | > f cat'],
    ['echo "$VALUE" | > f tee g'],
    ['{ 2>&1 >&2 echo "$VALUE"; } > f'],
    ['{ { echo "$VALUE"; } > /dev/stdout; } > f'],
    # A group over lines whose `{` alone and closer stand around a `{` left
    # open after a pipe: the closer may be that `{`'s, failing closed.
    ["{", "  true | {", '    echo "$VALUE"', "  }", "} > f"],
    ["{", "  echo a", "  true | {", "    cat", "  }", '  echo "$VALUE"', "} > f"],
])
def test_issue_581_a_print_bash_sends_into_a_file_is_refused_although_harmless(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("text, dest", [
    ('echo "$V" {n}> f', "log"),
    ('echo "$V" {n}>> f > g', "file"),
    ('echo "$V" x{n}> f', "file"),
    ('echo "$V" "x"{n}> f', "file"),
    ('echo "$V" ${n}> f', "file"),
    ('echo "$V" a\\ {n}> f', "file"),
])
def test_issue_581_a_descriptor_a_variable_names_is_no_stdout_redirect(text, dest):
    assert guard.destination(text) == dest


@pytest.mark.parametrize("text, logs", [
    ("echo a | > f cat", True),
    ("echo a | 2>/dev/null >> f tee g", True),
    ("echo a | > >(cat) tee g", True),
    ("echo a | > f grep q", False),
    ("echo a | grep q > f", False),
])
def test_issue_581_a_pipe_into_cat_or_tee_is_read_after_the_redirects_before_it(text, logs):
    assert guard.pipes_to_log(text) is logs


N2_PREFIXES = ['x=1 ', 'command ', 'env ', '\\', 'nohup ', 'exec ', 'env -i ', 'env x=1 ', 'command -p ',
               'command -- ', 'x="a b" ', 'a[0]=1 ', 'x=$(true) ', 'exec -a n ', 'env -u x ', '> /dev/null x=1 ',
               'x=1 > /dev/null ', 'x=1 command env ']


@pytest.mark.parametrize("head", ['true | { echo "$VALUE"; } | ', 'echo "$VALUE" | ', '{ echo "$VALUE"; } | '])
@pytest.mark.parametrize("prefix", N2_PREFIXES + ["'t'", '"t"'])
def test_issue_581_a_pipe_into_tee_after_an_assignment_or_wrapper_is_refused(head, prefix):
    # bash runs `tee` after what it skips before the command's word: the
    # value reaches stderr (verification of #581, N2).
    command = prefix + ("ee" if prefix in ("'t'", '"t"') else "tee")
    assert "VALUE" in audit_lines([f"{head}{command} /dev/stderr > f"])


@pytest.mark.parametrize("stage", [
    # Eighth review of #581: a command that runs the `tee` it names.
    "time tee", "time -p tee", "nice tee", "nice -n 1 tee", "stdbuf -o0 tee", "timeout 5 tee", "setsid tee",
    'sh -c "tee /dev/stderr"', "busybox tee", "/usr/bin/env tee", "/bin/env -i tee", "env -- x=1 tee",
])
@pytest.mark.parametrize("head", ['true | { echo "$VALUE"; } | ', 'echo "$VALUE" | '])
def test_issue_581_a_pipe_into_a_command_that_runs_tee_is_refused(head, stage):
    assert "VALUE" in audit_lines([f"{head}{stage} /dev/stderr > f"])


@pytest.mark.parametrize("line", [
    'echo "$VALUE" | env -- -x > f', 'echo "$VALUE" | command -- -v tee > f', 'echo "$VALUE" | exec -- --x > f',
])
def test_issue_581_a_wrapper_option_after_its_double_dash_is_read_without_error(line):
    # After `--` the next word is the command; it raised KeyError before.
    audit_lines([line])


@pytest.mark.parametrize("stage", [
    # Ninth review of #581: a later stage after the closer of a group opened
    # after a pipe isn't read for where it sends its input.
    "nice $'tee' /dev/stderr", "nice /usr/bin/te[e] /dev/stderr", "nice ${x:-tee} /dev/stderr",
    "nice {tee,} /dev/stderr", "nice tee$x /dev/stderr", "sh -c 'cat>&2'", "sh -c 'sed p >&2'",
    "dd status=none of=/dev/stderr", "cp /dev/stdin /dev/stderr", "sed -n 'w /dev/stderr'",
    "awk '{print > \"/dev/stderr\"}'", "perl -pe 'print STDERR'",
])
@pytest.mark.parametrize("group", ['{ echo "$VALUE"; }', 'while true; do echo "$VALUE"; break; done',
                                   'if true; then echo "$VALUE"; fi'])
def test_issue_581_a_group_opened_after_a_pipe_whose_closer_pipes_on_stays_on_the_log(group, stage):
    assert "VALUE" in audit_lines([f"true | {group} | {stage} > f"])
    assert "VALUE" in audit_lines([f"true | {group} |& {stage} > f"])


@pytest.mark.parametrize("line", [
    # Tenth review of #581: the prints keep the mark when they move into an
    # enclosing group, a loop, an `if` or a subshell.
    '{ true | { echo "$VALUE"; }; } | dd status=none of=/dev/stderr > f',
    'for x in 1; do true | { echo "$VALUE"; }; done | dd status=none of=/dev/stderr > f',
    'if true; then true | { echo "$VALUE"; }; fi | dd status=none of=/dev/stderr > f',
    '{ true | for x in 1; do echo "$VALUE"; done; } | dd status=none of=/dev/stderr > f',
    '{ { true | { echo "$VALUE"; }; }; } | dd status=none of=/dev/stderr > f',
    '{ true | { echo "$VALUE"; }; echo a; } | dd status=none of=/dev/stderr > f',
    '{ true | { echo "$VALUE"; }; } 2>&1 | dd status=none of=/dev/stderr > f',
    '{ true | { echo "$VALUE"; } | cat; } | dd status=none of=/dev/stderr > f',
    '( true | { echo "$VALUE"; } ) | dd status=none of=/dev/stderr > f',
])
def test_issue_581_a_print_of_a_group_opened_after_a_pipe_stays_marked_in_an_enclosing_group(line):
    assert "VALUE" in audit_lines([line])


def test_issue_581_a_print_of_a_group_opened_after_a_pipe_into_a_file_passes():
    assert "VALUE" not in audit_lines(['{ true | { echo "$VALUE"; }; } > f'])
    assert "VALUE" not in audit_lines(['{ true | { echo "$VALUE"; } > g; } | dd status=none of=/dev/stderr > f'])


def test_issue_581_a_group_opened_after_a_pipe_whose_closer_pipes_on_is_refused_although_harmless():
    assert "VALUE" in audit_lines(['true | { echo "$VALUE"; } | sed p > f'])
    assert "VALUE" not in audit_lines(['true | { echo "$VALUE"; } > f'])


def test_issue_581_a_pipe_into_a_command_naming_cat_is_refused_although_harmless():
    assert "VALUE" in audit_lines(['echo "$VALUE" | grep -v cat > f'])


def test_issue_581_a_pipe_into_builtin_tee_is_refused_although_harmless():
    # `builtin tee` fails (no such builtin): read as `tee`, failing closed.
    assert "VALUE" in audit_lines(['echo "$VALUE" | builtin tee /dev/stderr > f'])


def test_issue_581_a_pipe_into_tee_after_an_assignment_and_a_redirect_is_refused():
    assert "VALUE" in audit_lines(['echo "$VALUE" | > /dev/null x=1 tee /dev/stderr'])
    assert "VALUE" in audit_lines(['t=tee; echo "$VALUE" | $t /dev/stderr > f'])


@pytest.mark.parametrize("text, word", [
    ("x=1 tee f", "tee"), ("command tee", "tee"), ("env -i a=1 tee", "tee"), ("\\tee", "tee"), ("'t'ee", "tee"),
    ("nohup tee", "tee"), ("exec tee", "tee"), ("command -- tee", "tee"), ('x="a b" tee', "tee"),
    ("a[0]=1 cat", "cat"), ("x=$y grep q", "grep"), ("> f x=1 cat", "cat"), ("grep -q x", "grep"),
    ("x=$(a b) tee", None), ("$c x", None), ("exec -a n tee", None), ("env -u x tee", None), ("`c` x", None),
    ("/usr/bin/env tee", "tee"), ("env -- x=1 tee", "tee"), ("env -- -x", "-x"), ("command -- -v", "-v"),
])
def test_issue_581_a_stage_command_word_is_read_after_what_bash_skips(text, word):
    assert guard.command_word(text, guard.unquoted(text)) == word


def test_issue_581_a_group_opened_after_a_pipe_is_read_at_its_stage():
    bare = guard.unquoted("true | { cat | while read x")
    assert guard.segment_role(bare) == (0, 0)
    assert guard.piped_openers(bare, 0, len(bare)) == [(6, 1), (14, 1)]


# #585: bash prints the value in each; the guard read none of them.
ISSUE_585_REFUSED = [
    # An input fed to a group on its closer counts whatever other print the
    # line holds: the input is printed by the group's commands.
    ['( cat >&2 ) <<< "$VALUE" > f; echo a'],
    ['( cat >&2 ) <<< "$VALUE" > f && echo a'],
    ['echo a; ( cat >&2 ) <<< "$VALUE" > f'],
    ['{ cat >&2; } <<< "$VALUE" > f; echo a'],
    ['if true; then cat >&2; fi <<< "$VALUE" > f; echo a'],
    ['case a in a) cat >&2;; esac <<< "$VALUE" > f; echo a'],
    ['( ( cat >&2 ) ) <<< "$VALUE" > f; echo a'],
    ['( cat > /dev/stderr ) <<< "$VALUE" > f; echo a'],
    ['{ cat 1>&2; } <<<"$VALUE">f;echo a'],
    ['( cat >&2 ) > f <<< "$VALUE"; echo a'],
    ['( cat >&2 ) <<< "$VALUE" > f & echo a'],
    ['( cat >&2 ) <<< "$VALUE" 2>&1 > f; echo a'],
    ['( cat >&2 ) <<< "$VALUE" > f; echo a # c'],
    ["{", "  cat >&2", '} <<< "$VALUE" > f; echo a'],
    ["{", "  cat >&2", '} < <(echo "$VALUE") > f; echo a'],
    ['{ cat - <(echo b) >&2; } <<< "$VALUE" > f; echo a'],
    # ... also inside a substitution, whose body the line's reading blanks.
    ['x=$( ( cat >&2 ) <<< "$VALUE" > f)'],
    ['x=$( { cat >&2; } <<< "$VALUE")'],
    ['x=$( ( cat >&2 ) <<< "$VALUE"; echo a)'],
    ['cat <( ( cat >&2 ) <<< "$VALUE")'],
    ['mapfile -t a < <( ( cat >&2 ) <<< "$VALUE")'],
    ["x=$(", "  { cat >&2; } <<< \"$VALUE\"; echo a", ")"],
    # ... and a group whose closer, after the input, sends it there (review
    # of #585): the closer's redirects and pipes are read to the statement's end.
    ['( cat ) <<< "$VALUE" >&2'],
    ['{ cat; } <<< "$VALUE" >&2; echo a'],
    ['{ cat; } <<< "$VALUE" > /dev/stderr'],
    ['( cat ) < <(echo "$VALUE") >&2'],
    ['( cat ) <<< "$VALUE" | cat >&2'],
    ['( cat ) <<< "$VALUE" | tee /dev/stderr > f'],
    ['x=$( ( cat ) <<< "$VALUE" >&2 )'],
    ['x=$( ( cat ) <<< "$VALUE" | cat >&2 )'],
    # ... a later stage's group, compound or subshell read to its closer
    # (second review of #585).
    ['( cat ) <<< "$VALUE" | ( cat >&2 )'],
    ['( cat ) <<< "$VALUE" | (cat) >&2'],
    ['{ cat; } <<< "$VALUE" | { cat; } >&2'],
    ['( cat ) <<< "$VALUE" | if true; then cat; fi >&2'],
    ['( cat ) <<< "$VALUE" 2>&1 | (cat >&2)'],
    ['x=$( ( cat ) <<< "$VALUE" | (cat >&2))'],
    ['( ( cat ) <<< "$VALUE" ) >&2'],
    # ... and a `case` there, whose pattern's `)` ends nothing (third review).
    ['( cat ) <<< "$VALUE" | case x in x) cat;; esac >&2'],
    ['{ cat; } <<< "$VALUE" | case x in x) cat;; esac >&2'],
    ['( cat ) <<< "$VALUE" | { case x in x) cat;; esac; } >&2'],
    ['( cat ) <<< "$VALUE" | case x in (x) cat;; esac >&2'],
    # A print to stderr in a `<(...)` inside a command substitution.
    ['y=$(cat <(echo "$VALUE" >&2))'],
    ['y=$(cat <(echo "$VALUE" 1>&2))'],
    ['y="$(cat <(echo "$VALUE" >&2))"'],
    ['y=`cat <(echo "$VALUE" >&2)`'],
    ['y=$(cat <(cat <(echo "$VALUE" >&2)))'],
    ['y=$(x=$(cat <(echo "$VALUE" >&2)))'],
    ['y=$(cat < <(echo "$VALUE" >&2))'],
    ["y=$(mapfile -t a < <(printf 'v=%s\\n' \"$VALUE\" >&2))"],
    ['y=$(true <(echo "$VALUE" >&2))'],
    ['y=$(diff <(echo a) <(echo "$VALUE" >&2))'],
    ['y=$(cat <( { echo "$VALUE"; } >&2))'],
    ['y=$(cat <( ( echo "$VALUE" ) >&2))'],
    ['y=$(cat <(echo "$VALUE" | cat >&2))'],
    ['y=$(cat <(if true; then echo "$VALUE"; fi >&2))'],
    ['y=$(cat <(cat <<< "$VALUE" >&2))'],
    ['y=$(cat <(echo "$VALUE" >&2)) # c'],
    ['y=$(cat <(x=$(echo "$VALUE" >&2)))'],
    ['y=$(true <(x=$(echo "$VALUE" >&2)))'],
    # ... any print a substitution inside a process substitution sends to
    # stderr, at any depth (second review of #585).
    ['y=$(true <(x=$(>&2 echo "$VALUE")))'],
    ['true <(x=$(>&2 echo "$VALUE")) > f'],
    ['{ cat <(x=$(>&2 echo "$VALUE")); } > f'],
    ['y=$(cat <(x=$( { echo "$VALUE"; } >&2)))'],
    ['y=$(cat <(x=$( ( echo "$VALUE" ) >&2)))'],
    ['y=$(cat <(x=$(if true; then echo "$VALUE"; fi >&2)))'],
    ['y=$(cat <(x=$(cat <(echo "$VALUE") >&2)))'],
    ['y=$(cat <(x=$(exec >&2; echo "$VALUE")))'],
    ['y=$(cat <(cat <(x=$( { echo "$VALUE"; } >&2))))'],
    # ... and in a `<(...)` no `cat` reads, by a group's or compound's closer.
    ['true <( { echo "$VALUE"; } >&2)'],
    ['mapfile -t a < <( { echo "$VALUE"; } >&2)'],
    ['mapfile -t a < <( ( echo "$VALUE" ) >&2)'],
    ['mapfile -t a < <(if true; then echo "$VALUE"; fi >&2)'],
    ['x=$(true <( { echo "$VALUE"; } >&2))'],
    # ... also where a group around the statement sends its stdout into a
    # file (review of #585).
    ['{ true <( { echo "$VALUE"; } >&2); } > f'],
    ['{ mapfile -t a < <( { echo "$VALUE"; } >&2); } > f'],
    ['{ mapfile -t a < <(exec >&2; echo "$VALUE"); } > f'],
    ['{ cat <( { echo "$VALUE"; } >&2); } > f'],
    ['( cat <( { echo "$VALUE"; } >&2) ) > f'],
    ['for i in 1; do cat <( { echo "$VALUE"; } >&2); done > f'],
    ['{ cat <(exec >&2; echo "$VALUE"); } > f'],
    ['{ cat <(cat <(echo "$VALUE") >&2); } > f'],
    # `cat`'s own redirect sends what it prints from a `<(...)`, whatever the
    # group around it or the pipeline's last command does with its stdout.
    ['{ cat <(echo "$VALUE") >&2; } > f'],
    ['( cat <(echo "$VALUE") >&2 ) > f'],
    ['{ cat >&2 <(echo "$VALUE"); } > f'],
    ['{ >&2 cat <(echo "$VALUE"); } > f'],
    ['{ cat <(echo "$VALUE") > /dev/stderr; } > f'],
    ['{ cat <(echo "$VALUE") | cat >&2; } > f'],
    ['{ cat <(echo "$VALUE") | tee /dev/stderr; } > f'],
    ['if true; then cat <(echo "$VALUE") >&2; fi > f'],
    ['while true; do cat <(echo "$VALUE") >&2; break; done > f'],
    ['for i in 1; do cat <(echo "$VALUE") >&2; done > f'],
    ['{ { cat <(echo "$VALUE") >&2; } > g; } > f'],
    ['{ cat <(echo "$VALUE") >&2; } > f # c'],
    ['{ x=1 cat <(echo "$VALUE") >&2; } > f'],
    ['{ command cat <(echo "$VALUE") >&2; } > f'],
    ['{ /bin/cat <(echo "$VALUE") >&2; } > f'],
    ['{ cat <(echo "$VALUE") <(echo a) >&2; } > f'],
    ['{ cat <(cat <(echo "$VALUE")) >&2; } > f'],
    ['{ true && cat <(echo "$VALUE") >&2; } > f'],
    ['{ cat <(echo "$VALUE") >&3; } 3>&2 > f'],
    ['{ cat <(echo "$VALUE") > >(cat >&2); } > f'],
    ['true | { cat <(echo "$VALUE") >&2; } > f'],
    ['x=$({ cat <(echo "$VALUE") >&2; } > f)'],
    ["cat >&2 <(printf 'v=%s\\n' \"$VALUE\") | grep -v q > f"],
    ['cat <(echo "$VALUE") >&2 | grep -v q > f'],
    ['>&2 cat <(echo "$VALUE") | grep -v q > f'],
    ['cat <(echo "$VALUE") > /dev/stderr | grep q > f'],
    ['cat <(echo "$VALUE") 1>&2 | wc -l > f'],
    ['cat <(echo "$VALUE") >&2 |& grep q > f'],
    ['cat <(echo "$VALUE") >&2 | grep q | sort > f'],
    ['x=1 cat <(echo "$VALUE") >&2 | grep q > f'],
    ['cat <(echo "$VALUE") >&2 | grep q > f; echo a'],
    ['{ cat <(echo "$VALUE") >&2 | grep q; } > f'],
    ['if cat <(echo "$VALUE") >&2 | grep q > f; then :; fi'],
    # A group opened on an earlier line and fed on its closer, beside a later
    # stage's group closed on the next line (independent verification of #585).
    ['{', 'cat >&2', '} <<< "$VALUE" > f | { cat', '}'],
    ['{', 'cat >&2', '} <<< "$VALUE" > f | ( cat', ')'],
    ['{', 'cat >&2', '} <<< "$VALUE" > f | while read -r l; do', ':; done'],
    ['{', 'cat >&2', '} <<< "$VALUE" > f | if true; then', 'cat; fi'],
    ['{', 'cat >&2', '} <<< "$VALUE" > f | {', 'cat', '}'],
    ['{', 'cat >&2', '} <<< "$VALUE" > f | \\', '{ cat', '}'],
    ['(', 'cat >&2', ') <<< "$VALUE" > f | { cat', '}'],
    ['(', 'cat >&2', ') <<< "$VALUE" > f | ( cat', ')'],
    ['(', 'cat >&2', ') <<< "$VALUE" > f | while read -r l; do', ':; done'],
    ['(', 'cat >&2', ') <<< "$VALUE" > f | if true; then', 'cat; fi'],
    ['(', 'cat >&2', ') <<< "$VALUE" > f | {', 'cat', '}'],
    ['(', 'cat >&2', ') <<< "$VALUE" > f | \\', '{ cat', '}'],
    ['{', 'cat >&2', '} < <(echo "$VALUE") > f | { cat', '}'],
    ['{', 'cat >&2', '} < <(echo "$VALUE") > f | ( cat', ')'],
    ['{', 'cat >&2', '} < <(echo "$VALUE") > f | while read -r l; do', ':; done'],
    ['{', 'cat >&2', '} < <(echo "$VALUE") > f | if true; then', 'cat; fi'],
    ['{', 'cat >&2', '} < <(echo "$VALUE") > f | {', 'cat', '}'],
    ['{', 'cat >&2', '} < <(echo "$VALUE") > f | \\', '{ cat', '}'],
    ['if true; then', 'cat >&2', 'fi <<< "$VALUE" > f | { cat', '}'],
    ['if true; then', 'cat >&2', 'fi <<< "$VALUE" > f | ( cat', ')'],
    ['if true; then', 'cat >&2', 'fi <<< "$VALUE" > f | while read -r l; do', ':; done'],
    ['if true; then', 'cat >&2', 'fi <<< "$VALUE" > f | if true; then', 'cat; fi'],
    ['if true; then', 'cat >&2', 'fi <<< "$VALUE" > f | {', 'cat', '}'],
    ['if true; then', 'cat >&2', 'fi <<< "$VALUE" > f | \\', '{ cat', '}'],
    ['{ cat >&2', '} <<< "$VALUE" > f | { cat', '}'],
    ['{ cat >&2', '} <<< "$VALUE" > f | ( cat', ')'],
    ['{ cat >&2', '} <<< "$VALUE" > f | while read -r l; do', ':; done'],
    ['{ cat >&2', '} <<< "$VALUE" > f | if true; then', 'cat; fi'],
    ['{ cat >&2', '} <<< "$VALUE" > f | {', 'cat', '}'],
    ['{ cat >&2', '} <<< "$VALUE" > f | \\', '{ cat', '}'],
    ['{', 'cat >&2', '} <<< "$VALUE" > f | { cat', '}; echo a'],
    ['{', '{', 'cat >&2', '} <<< "$VALUE" > f | { cat', '}', '} > g'],
]


@pytest.mark.parametrize("lines", ISSUE_585_REFUSED)
def test_issue_585_a_print_bash_sends_to_the_log_is_refused(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("lines", [[line.replace("$VALUE", "a") for line in lines] for lines in ISSUE_585_REFUSED])
def test_issue_585_the_forms_without_a_value_pass(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    # bash prints nothing of the value: it goes into a file, into the
    # substitution's capture, or into a reader that prints none of it.
    ['( cat ) <<< "$VALUE" > f; echo a'],
    ['y=$(cat <(echo "$VALUE"))'],
    ['y=$(cat <(echo "$VALUE") > f)'],
    ['y=$(cat <(echo "$VALUE" > f))'],
    ['y=$(cat <(echo "$VALUE" |& cat))'],
    ['{ cat <(echo "$VALUE"); } > f'],
    ['{ cat <(echo "$VALUE") > g; } > f'],
    ['{ cat <(echo "$VALUE") |& cat; } > f'],
    ['cat <(echo "$VALUE") | grep q > f'],
    ['cat <(echo "$VALUE") > g | grep q > f'],
    ['mapfile -t a < <(echo "$VALUE")'],
    ['x=$( { cat; } <<< "$VALUE")'],
    ['x=$( ( cat ) <<< "$VALUE" > f)'],
    ['( cat ) <<< "$VALUE" | grep q > f'],
    ['( cat ) <<< "$VALUE" > f; echo b >&2'],
    ['( cat ) <<< "$VALUE" | ( cat ) > f; ( echo b >&2 )'],
    ['( ( cat ) <<< "$VALUE" ) > f; echo b >&2'],
    ['( cat ) <<< "$VALUE" > f; case x in x) echo b >&2;; esac'],
    # On the pipeline's last stage cat's redirects in their order send its
    # stdout into the file, as a print's do (`echo "$VALUE" >&2 > f`).
    ['cat <(echo "$VALUE") >&2 > f'],
    ['cat >&2 <(echo "$VALUE") > f; echo a'],
    ['{ cat <(echo "$VALUE") >&2 > g; } > f'],
])
def test_issue_585_a_print_bash_keeps_off_the_log_passes(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    # Refused although harmless (#585): a `<(...)` no `cat` reads is read
    # as a `$(...)` is, every print of it where it sends anything to stderr
    # (`y=$(echo "$VALUE"; echo b >&2)` is refused the same way) ...
    ['mapfile -t a < <(echo "$VALUE"; echo b >&2)'],
    ['y=$(cat <(echo "$VALUE"; echo b >&2))'],
    ['cat <(echo "$VALUE"; echo b >&2) | grep q > f'],
    ['{ cat <(echo "$VALUE"; echo b >&2); } > f'],
    # A line holding a group fed on its closer inside a substitution counts
    # whole, as one holding it outside does.
    ['x=$(true <( ( cat >&2 ) <<< a)); echo "$VALUE" > f'],
    # ... and `2>&1 >&2` on cat or a print inside one reads as stderr, as it
    # does on a print (`echo "$VALUE" 2>&1 >&2 | grep q > f`).
    ['y=$(cat <(echo "$VALUE" 2>&1 >&2))'],
    ['{ cat <(echo "$VALUE") 2>&1 >&2; } > f'],
    ['cat <(echo "$VALUE") 2>&1 >&2 | grep q > f'],
    # ... and so do a group's `2>&1` after its file redirect and a
    # duplication onto a descriptor the guard can't read, as on a print
    # (`{ echo "$VALUE" >&2; } > f 2>&1`).
    ['{ cat <(echo "$VALUE") >&2; } > f 2>&1'],
    ['cat <(echo "$VALUE") >&"$fd" | grep q > f'],
])
def test_issue_585_a_print_bash_keeps_off_the_log_is_refused_although_harmless(lines):
    assert "VALUE" in audit_lines(lines)


@pytest.mark.parametrize("body, sends", [
    ('cat <(echo "$V" >&2)', True),
    ('cat <(echo "$V" > /dev/stderr)', True),
    ('x=$(cat <(echo "$V" >&2))', True),
    ('cat <(cat <(echo "$V" >&2))', True),
    ('cat <(echo "$V") >&2', True),
    ('cat <(echo "$V")', False),
    ('cat <(echo "$V" > f)', False),
    ('cat <(echo ")>&2")', False),
    ('echo "<(echo >&2)"', False),
])
def test_issue_585_a_captured_body_sending_to_stderr_in_a_process_substitution_is_told(body, sends):
    assert guard.captured_to_std_stream(body) is sends


@pytest.mark.parametrize("text, fed", [
    ('x=$( ( cat >&2 ) <<< "$V")', True),
    ('cat <( { cat >&2; } < <(echo "$V"))', True),
    ('x=$(y=$( ( cat >&2 ) <<< "$V"))', True),
    ('x=$( ( cat ) <<< "$V")', False),
    ('x=$( ( cat ) <<< "$V" >&2)', True),
    ('x=$( ( cat ) <<< "$V" | cat >&2)', True),
    ('x=$( ( cat ) <<< "$V" > f; echo b >&2)', False),
    ('x=$(cat >&2 <<< "$V")', False),
    ('( cat >&2 ) <<< "$V"', False),
    ('echo "$( : ) <<< ( cat >&2 )"', False),
])
def test_issue_585_a_group_fed_on_its_closer_inside_a_substitution_is_told(text, fed):
    assert guard.fed_inside_substitution(text) is fed


@pytest.mark.parametrize("text, end", [
    ('( cat ) <<< "$V" >&2; echo a', '( cat ) <<< "$V" >&2'),
    ('( cat ) <<< "$V" | { cat; } >&2; echo a', '( cat ) <<< "$V" | { cat; } >&2'),
    ('( cat ) <<< "$V" | while read l; do echo "$l"; done >&2 && x', '( cat ) <<< "$V" | while read l; do echo "$l"; done >&2'),
    ('( ( cat ) <<< "$V" ) >&2; echo a', '( ( cat ) <<< "$V" ) >&2'),
    ('{ ( cat ) <<< "$V"; } >&2', '{ ( cat ) <<< "$V"'),
    ('( cat ) <<< "$V" | case x in x) cat;; esac >&2; y', '( cat ) <<< "$V" | case x in x) cat;; esac >&2'),
])
def test_issue_585_a_fed_closer_is_read_to_its_statement_end(text, end):
    assert text[:guard.fed_statement_end(text, guard.closer_fed(text)[-1])].rstrip() == end


@pytest.mark.parametrize("lines, seconds", [
    (['y=$(cat <(x=$(' + 'echo "$VALUE" | ' * 2000 + 'cat >&2)))'], 20),
    (['( cat ) <<< "$VALUE" ' + '| { cat; } ' * 2000 + '>&2'], 20),
    (['( cat >&2 ) <<< "$VALUE" > f; echo a; ' * 2000], 20),
    (['{ ' + 'cat <(echo "$VALUE") >&2; ' * 2000 + '} > f'], 20),
])
def test_issue_585_long_lines_are_read_in_linear_time(lines, seconds):
    start = time.monotonic()
    assert "VALUE" in audit_lines(lines)
    assert time.monotonic() - start < seconds


def test_issue_585_nested_process_substitutions_are_read_in_bounded_time():
    start = time.monotonic()
    # 150 levels: from about 300 the readers before #585 already exceed
    # Python's recursion limit.
    assert "VALUE" in audit_lines(["y=$(" + "cat <(" * 150 + 'echo "$VALUE" >&2' + ")" * 151])
    assert time.monotonic() - start < 20


@pytest.mark.parametrize("text, heads", [
    ('( cat ) <<< "$V"', ('( cat ) ', '( cat ) <<< "$V"')),
    ('( cat ) <<<"$V"; y', ('( cat ) ', '( cat ) <<<"$V"')),
    ('( cat ) <<< "$V" >&2; y', ('( cat ) ', '( cat ) <<< "$V" >&2')),
    ('} <<< "$V" > f | { cat', ('} ', '} <<< "$V" > f | { cat')),
])
def test_issue_585_a_fed_closer_is_read_on_both_heads(text, heads):
    assert tuple(h.rstrip() for h in guard.fed_heads(text, guard.closer_fed(text))) == tuple(h.rstrip() for h in heads)


@pytest.mark.parametrize("lines", [
    ["{", 'cat >> "$GITHUB_ENV"', '} <<< "x=$VALUE" | { cat', "}"],
    ["{", 'cat > "$GITHUB_STEP_SUMMARY"', '} <<< "$VALUE" | { cat', "}"],
])
def test_issue_585_a_fed_closer_beside_a_later_open_group_keeps_its_sink(lines):
    assert "VALUE" in audit_lines(lines)


# --- #586: an assignment holds where it runs before the use ----------------
#
# A name the step's `env:` doesn't set may hold what an earlier step's
# `$GITHUB_ENV` line set (`f=/dev/stderr`, `x=$VALUE`), so an assignment
# makes it a constant or a file target only where it always runs before the
# use; and text in quotes, a `$(...)` or a comment assigns nothing. The
# corpus generates no name set from outside `env:`, so the forms are pinned
# here; each was checked against bash with `f=/dev/stderr`, `x` and `y` the
# value in the environment and `c` unset.

P586 = 'echo "v=$x"'
F586 = 'echo "$VALUE" > "$f"'

ISSUE_586_REFUSED = [
    # The issue's forms: an assignment after the use ...
    ([F586, "f=g"], "VALUE"),
    ([P586, "x=a"], "x"),
    ([F586 + "; f=g"], "VALUE"),
    ([P586 + "; x=a"], "x"),
    ([P586 + " && x=a"], "x"),
    ([F586, "f=$(mktemp)"], "VALUE"),
    (["cat <<EOF > \"$f\"", "$VALUE", "EOF", "f=g"], "VALUE"),
    (["cat <<EOF", "v=$x", "EOF", "x=a"], "x"),
    (["cat <<EOF; x=a", "v=$x", "EOF"], "x"),
    (['x="$y"', "y=a", P586], "x"),
    (['x="b$y"; y=a', P586], "x"),
    (['y="$(', '  echo "$x"', ')"', "x=a", 'echo "v=$y"'], "y"),
    (['eval "echo $x"', "x=a"], "<eval>"),
    # ... later in a loop body: the first pass reads the value from before ...
    (["while true; do " + P586 + "; x=a; break; done"], "x"),
    (["for i in 1 2; do", "  " + P586, "  x=a", "done"], "x"),
    (["while true; do " + F586 + "; f=g; break; done"], "VALUE"),
    # ... or one that doesn't always run before it.
    (["false && x=a", P586], "x"),
    (["true || x=a", P586], "x"),
    (["x=a | cat", P586], "x"),
    (["x=a &", "wait", P586], "x"),
    (['if [ -n "$c" ]; then x=a; fi', P586], "x"),
    (['if [ -n "$c" ]; then f=a; fi', F586], "VALUE"),
    (['if [ -n "$c" ]; then x=a; else :; fi', P586], "x"),
    (['if [ -n "$c" ]; then x=a; elif [ -n "$c" ]; then x=b; fi', P586], "x"),
    (['if [ -z "$c" ]; then if [ -n "$c" ]; then x=a; fi; else x=b; fi', P586], "x"),
    (['if [ -z "$c" ]; then while false; do x=a; done; else x=b; fi', P586], "x"),
    (['false && if [ -z "$c" ]; then x=a; else x=b; fi', P586], "x"),
    (['if [ -z "$c" ]; then x=a; else x=b; fi | cat', P586], "x"),
    (['if [ -z "$c" ]; then x=a; else x=b; fi &', "wait", P586], "x"),
    (['case "$c" in a) x=a;; esac', P586], "x"),
    (['case "$c" in a) f=a;; esac', F586], "VALUE"),
    (['case "$c" in a) x=a;; b) x=b;; esac', P586], "x"),
    (['case "$c" in a) x=a;; *) :;; esac', P586], "x"),
    (['case "$c" in "*") x=a;; esac', P586], "x"),
    (["case \"$c\" in '*') x=a;; esac", P586], "x"),
    (['case "$c" in \\*) x=a;; esac', P586], "x"),
    (['case "$c" in a) x=a;& *) ;; esac', P586], "x"),
    (['case "$c" in *) x=a | cat;; esac', P586], "x"),
    (["for i in 1; do", '  if [ -z "$c" ]; then break; else x=a; fi', "done", P586], "x"),
    # `return` outside a function fails and the step goes on without `-e`.
    (["set +e", 'if [ -n "$c" ]; then x=a; else return 1; fi', P586], "x"),
    (['if [ -n "$c" ]; then x=a; else return 1; fi', P586], "x"),
    # `exit` or `return` defined anew or switched off may not leave.
    (["exit() { :; }", 'if [ -n "$c" ]; then x=a; else exit 1; fi', P586], "x"),
    (["function exit { :; }", 'if [ -n "$c" ]; then x=a; else exit 1; fi', P586], "x"),
    (["return() { :; }", 'g() { if [ -n "$c" ]; then x=a; else return 1; fi; ' + P586 + "; }", "g"], "x"),
    (["enable -n exit", "set +e", 'if [ -n "$c" ]; then x=a; else exit 1; fi', P586], "x"),
    # Independent review of #586, round 1: a quote the guard misreads (a
    # `'"'` in a backtick in double quotes) leaves the assignment after it
    # unknown, not dropped ...
    (["x=a", "q=\"`echo '\"'`\"; x=$y", P586], "x"),
    (["f=out", ": \"`: '\"'`\"; f=/dev/stderr", F586], "VALUE"),
    # ... an arm whose pattern the guard can't read is one that must set ...
    (['case a in "a") echo;; *) x=a;; esac', P586], "x"),
    (["case a in $(echo a)) echo;; *) x=a;; esac", P586], "x"),
    (["case a in (a) ;; b) x=c;; *) x=d;; esac", P586], "x"),
    (['case a in "a") :;; *) f=out;; esac', F586], "VALUE"),
    # ... a compound that is a function's body runs where it is called ...
    (["f() if false; then x=a; else x=b; fi", P586], "x"),
    (["f() case a in *) x=a;; esac", P586], "x"),
    (["function f if false; then x=a; else x=b; fi", P586], "x"),
    (["f()", "if false; then x=a; else x=b; fi", P586], "x"),
    (["h() case a in *) f=out;; esac", F586], "VALUE"),
    # ... a function's local ends when it returns, before a function
    # defined in it is called ...
    (["g() {", "  local x=a", "  f() { " + P586 + "; }", "}", "g", "f"], "x"),
    (["g() {", "  declare x=a", "  f() { " + P586 + "; }", "}", "g", "f"], "x"),
    (["g() { if true; then local x=a; else local x=b; fi; f() { " + P586 + "; }; }", "g", "f"], "x"),
    (["g() { local f=out; w() { " + F586 + "; }; }", "g", "w"], "VALUE"),
    # ... and a declaration with an option that assigns otherwise or not at
    # all may leave the name as it was.
    (["set +e", "declare -p x=a", P586], "x"),
    (["f() {", "  declare -p x=a", "  " + P586, "}", "f || true"], "x"),
    (["set +e", "export -f x=a", P586], "x"),
    (["set +e", "declare -p f=out", F586], "VALUE"),
    # Round 2: a `*` pattern with quoted or escaped text after it isn't `*` ...
    (['case "$c" in a) x=a ;; *"x") x=b ;; esac', P586], "x"),
    (['case "$c" in a) x=a ;; *\\x) x=b ;; esac', P586], "x"),
    (["case \"$c\" in a) x=a ;; *'x') x=b ;; esac", P586], "x"),
    (['case "$c" in a) f=out ;; *\\x) f=out ;; esac', F586], "VALUE"),
    # ... a `'` in a `${...}` in double quotes opens a quote to bash ...
    ([': "${u#\'}"', "x=a", ': "\'}"', P586], "x"),
    ([': "${u%\'}"; f=out; : "\'}"', F586], "VALUE"),
    # ... and a run's later line holds what its statements after the close
    # need, not what the run's start has.
    (['if [ -n "$c" ]; then', "  x=a", "  y=$(", "true); fi; " + P586], "x"),
    # Round 3: a pattern with a quote or an escape is no `*` (`'a|*'`,
    # `\|*`), nor one after an `in` in a quoted subject ...
    (["case $1 in a) x=a;; 'a|*|b') x=b;; esac", P586], "x"),
    (['case $1 in a) x=a;; "a | * | b") x=b;; esac', P586], "x"),
    (["case $1 in a) x=a;; \\|*) x=b;; esac", P586], "x"),
    (["case $1 in", "  a) x=a;;", "  a\\|*) x=b;;", "esac", P586], "x"),
    (['case "a in | * |" in q) x=a;; esac', P586], "x"),
    (["case $1 in a) f=out;; 'b|*') f=out;; esac", F586], "VALUE"),
    # ... a double quote inside an unquoted `${...}` holds a pattern too ...
    ([': ${u#"${v#\'}"}', "x=a", ': "\'}"}', P586], "x"),
    (['z=${u:-"${v#\'}"}', "x=a", ': "\'}"}', P586], "x"),
    # ... and an append or an element keeps the value from before.
    (["x+=a", P586], "x"),
    (["x+=(a)", P586], "x"),
    (["declare x+=a", P586], "x"),
    (["x[0]+=a", P586], "x"),
    (["x[1]=a", P586], "x"),
    (["f+=out", F586], "VALUE"),
    # Round 4: a subscript holding one, and an ANSI-C quote before the
    # pattern's quote.
    (["x[1+a[0]]=b", P586], "x"),
    (["x[a[0]+1]+=b", P586], "x"),
    (["a=1 x[1+a[0]]=b", P586], "x"),
    ([": $'\\'' \"${u#'}\"", "x=a", ': "\'}"', P586], "x"),
    # Round 5: an escaped `$` or `$$` before the quote starts no ANSI-C quote.
    ([": \\$'\\' \"${u#'}\"", "x=a", ': "\'}"', P586], "x"),
    ([": \\$'\\' \"${u%'}\"; f=out; : \"'}\"", F586], "VALUE"),
    ([": $$'\\' \"${u#'}\"", "x=a", ': "\'}"', P586], "x"),
    # Round 6: `$'` is ANSI-C per place (after an odd run of `$`), and a
    # `$(...)` in double quotes starts quoting anew.
    ([": $$'\\'; : \"${u#$'\\'\"}\"", "x=a", "'}\"", P586], "x"),
    ([': "$( : "${u#\'}")"', "x=a", ': "$( : "\'}")"', P586], "x"),
    ([': "$( : \'"\' )" "${u#\'}"', "x=a", ': "\'}"', P586], "x"),
    (['z="$( : "${u//\'}" )"', "x=a", ': "$( : "\'}" )"', P586], "x"),
    # Round 7: a run of `$` before `${`, and a backtick substitution ends at
    # its backtick, whatever quote stands in it.
    ([': "$$${u#\'}"', "x=a", ': "\'}"', P586], "x"),
    ([': "`: \'`${u#\'}"', "x=a", ': "\'}"', P586], "x"),
    ([": \"`: $'`${u#'}\"", "x=a", ': "\'}"', P586], "x"),
    ([': "${u#`\'`\'}"', "x=a", ': "\'}"', P586], "x"),
    (["shopt -s expand_aliases", "alias exit=:", 'if [ -n "$c" ]; then x=a; else exit 1; fi', P586], "x"),
    # `local` outside a function fails too.
    (["set +e", "local x=a", P586], "x"),
    (["local x=a", P586], "x"),
    (["for i in 1; do", '  case "$c" in a) x=a;; *) break;; esac', "done", P586], "x"),
    (["(x=a)", P586], "x"),
    (['y="$(', "  x=a", ')"', P586], "x"),
    (['y="$(', "  date", ')" || x=a', P586], "x"),
    (['echo "$(true; x=a)"', P586], "x"),
    (["echo $(true; f=a)", F586], "VALUE"),
    # In a function body: one there doesn't hold outside, one below the use
    # doesn't hold for it.
    (["g() { local x=a; }", P586], "x"),
    (["g() {", "  " + P586, "  local x=a", "}", "g"], "x"),
    # Text in quotes or a comment, read as an assignment before #586.
    (['echo "; f=a"', F586], "VALUE"),
    (['echo "then x=a"', P586], "x"),
    (["echo '; x=a'", P586], "x"),
    (['echo a # ; x=a', P586], "x"),
    (['echo "a && x=b"', P586], "x"),
    (['echo "; f=a" # f=b', F586], "VALUE"),
    (['export z="a x=g"', P586], "x"),
    (['declare z="a x=b"', P586], "x"),
    (['echo "if x=a; then"', P586], "x"),
    # Forms #566 read as constants: none of them always runs before the use.
    (["if [[ a == b ]] then x=a; fi", P586], "x"),
    (["for y in; do x=a; done", P586], "x"),
    (["coproc N { x=a; }", P586], "x"),
    (["case a in b) { x=a; };; esac", P586], "x"),
    # The step summary and `eval` read the same rule.
    (['echo "v=$x" >> "$GITHUB_STEP_SUMMARY"', "x=a"], "x"),
]


@pytest.mark.parametrize("lines, name", ISSUE_586_REFUSED)
def test_issue_586_a_name_an_assignment_doesnt_hold_for_is_refused(lines, name):
    assert name in audit_lines(lines)


@pytest.mark.parametrize("lines", [
    # An assignment that always runs before the use holds ...
    ["x=a", P586],
    ["x=a; " + P586],
    ["x=a && " + P586],
    ["x=a || " + P586],
    ["export x=a", P586],
    ["readonly x=a", P586],
    ["x=a y=b", P586],
    ["f=g", F586],
    ["f=g; " + F586],
    ["f=$(mktemp)", F586],
    ["x=a", "cat <<EOF", "v=$x", "EOF"],
    ["x=a; cat <<EOF", "v=$x", "EOF"],
    ["y=a", 'x="$y"', P586],
    ["x=a", 'eval "echo $x"'],
    ["x=a", 'echo "v=$x" >> "$GITHUB_STEP_SUMMARY"'],
    # ... in a loop body above the use in it ...
    ['while [ -z "$c" ]; do x=a; ' + P586 + "; c=1; done"],
    ["for i in 1 2; do", "  x=a", "  " + P586, "done"],
    # ... before a function's definition, for its body ...
    ["x=a", "g() { " + P586 + "; }", "g"],
    ["g() {", "  x=a", "  " + P586, "}", "g"],
    ["g() {", "  local x=a", "  " + P586, "}", "g"],
    # ... and so does an `if` with an `else`, or a `case` with a `*` arm,
    # that sets the name in every branch, or leaves the step there.
    ['if [ -n "$c" ]; then x=a; else x=b; fi', P586],
    ['if [ -n "$c" ]; then f=a; else f=b; fi', F586],
    ['if [ -n "$c" ]; then x=a; elif [ -z "$c" ]; then x=b; else x=c; fi', P586],
    ['if [ -n "$c" ]; then x=a; else exit 1; fi', P586],
    ['if [ -n "$c" ]; then exit 1; else x=a; fi', P586],
    ['if [ -n "$c" ]; then if [ -z "$c" ]; then x=a; else x=d; fi; else x=b; fi', P586],
    ["if true; then x=a; else x=b; fi", P586],
    ['case "$c" in a) x=a;; *) x=b;; esac', P586],
    ['case "$c" in a) f=a;; *) f=b;; esac', F586],
    ['case "$c" in *) x=a;; esac', P586],
    ['case "$c" in [0-9]*) x=a;; *) x=b;; esac', P586],
    ['case "$c" in', "  a)", "    x=a ;;", "  *)", "    x=b ;;", "esac", P586],
    ['case "$c" in', "  a)", "    exit 1 ;;", "  *)", "    x=b ;;", "esac", P586],
    ['g() {', '  case "$c" in a) return 1;; *) x=b;; esac', "  " + P586, "}", "g"],
    # A `$(...)` over lines: read as one line.
    ['y="$(', "  date", ')"', "x=a", P586],
    ["x=a", 'y="$(', "  " + P586, ')"', P586],
    # Text in quotes before an assignment.
    ['echo "a"; x=b', P586],
])
def test_issue_586_a_name_an_assignment_holds_for_passes(lines):
    assert audit_lines(lines) == []


@pytest.mark.parametrize("lines", [
    # Refused although harmless (#586): the guard doesn't read a constant
    # condition, an `if`'s condition list, a group, a pattern it splits
    # (`a|*`, `(*)`) or a compound in a list ...
    ["if true; then x=a; fi", P586],
    ["if ! x=a; then x=b; fi", P586],
    ['if [ -n "$c" ]; then { x=a; }; else x=b; fi', P586],
    ['case "$c" in a|*) x=a;; esac', P586],
    ['case "$c" in (*) x=a;; esac', P586],
    ['true && if [ -z "$c" ]; then x=a; else x=b; fi', P586],
    # ... nor follows a function call: an assignment after the definition or
    # in a body called before the use holds for nothing there ...
    ["g() { " + P586 + "; }", "x=a", "g"],
    ["g() { x=a; }", "g", P586],
    # ... nor attributes a `coproc`'s or `time`'s group or a `then` after
    # `]]`: no assignment holds in the body ...
    ["x=c", "coproc N { x=a; }", P586],
    ["x=c", "time { x=a; }", P586],
    ["x=c", "if [[ a == b ]] then x=a; fi", P586],
    # ... nor reads an assignment in a `$(...)` for a use there ...
    ['echo "$(x=a; echo "v=$x")"'],
    # ... and reads every name of a print's line, a test's too.
    ["while :; do " + P586 + "; [[ -n $z ]] && break; z=1; done"],
    # A name one use of which stands before its assignment is no file
    # target anywhere in the body.
    ['[ -n "$f" ] || true', "f=g", F586],
    # Text in quotes, a `$(...)` or a comment shaped like an assignment is
    # read as an unknown one (independent review of #586) ...
    ['echo "; f=a"; f=b', F586],
    ["x=b", 'echo "; x=a"', P586],
    # A declaration's option the guard doesn't read as plain (`-p`, `-n`,
    # `-i`, any for `export`/`readonly`) holds nothing.
    ["declare -i x=1", P586],
    ["export -n x=a", P586],
])
def test_issue_586_a_harmless_use_is_refused(lines):
    assert audit_lines(lines) != []


@pytest.mark.parametrize("text, found", [
    # Read as unknown, not dropped: where `unquoted` misreads a quote it is
    # code (independent review of #586).
    ('echo "; f=a"', [("f", None)]),
    ('echo "then x=a"', [("x", None)]),
    ("echo '; f=a'", [("f", None)]),
    ("echo a # ; f=a", [("f", None)]),
    ('echo "a && x=b"', [("x", None)]),
    ("echo $(true; x=a)", [("x", None)]),
    # A declaration's words are read whole: what its quotes hold is no word.
    ('export z="a f=g"', [("z", '"a f=g"')]),
    ('declare z="a # x=b" y=c', [("z", '"a # x=b"'), ("y", "c")]),
    ("x=a; y=b", [("x", "a"), ("y", "b")]),
    ("if true; then x=a; fi", [("x", "a")]),
    ('x="a; y=b" z=c', [("x", '"a; y=b"'), ("z", "c")]),
])
def test_issue_586_assignments_reads_only_words_bash_assigns(text, found):
    assert guard.assignments(guard.Logical(0, text, "sh")) == found


@pytest.mark.parametrize("lines, named", [
    ([F586, "f=g"], frozenset()),
    (["f=g", F586], frozenset({"f"})),
    (['if [ -n "$c" ]; then f=a; else f=b; fi', F586], frozenset({"f"})),
    (['if [ -n "$c" ]; then f=a; fi', F586], frozenset()),
    (['echo "; f=a"', F586], frozenset()),
])
def test_issue_586_a_file_target_is_assigned_before_every_use(lines, named):
    names, _ = guard.file_target_names(guard.Body(".github/workflows/reusable-w.yaml", "Step", {}, lines, 1))
    assert names == named


@pytest.mark.parametrize("lines", [
    ["x=a"] + [P586] * 4000,
    ['case "$c" in'] + [f"  a{i}) x=a{i} ;;" for i in range(2000)] + ["  *) x=z ;;", "esac"] + [P586] * 2000,
    ['if [ -n "$c" ]; then x=a'] + [f'elif [ -n "$c{i}" ]; then x=b{i}' for i in range(2000)] + ["else x=z", "fi"]
    + [P586] * 2000,
    [f'if [ -n "$c{i}" ]; then x=a{i}; fi' for i in range(2000)] + ["x=b"] + [P586] * 2000,
    sum([[f'y{i}="$(', "  date", ')"'] for i in range(2000)], []) + ["x=a"] + [P586] * 2000,
    # Nested 40 deep (HOLDING_DEPTH counts blocks: `if` and branch), side by side.
    (['if [ -n "$c" ]; then x=a; else'] * 40 + ["x=b"] + ["fi"] * 40 + [P586]) * 50,
])
def test_issue_586_holding_is_read_in_linear_time(lines):
    # `Holding` alone; the constant rule around it is #594's.
    start = time.monotonic()
    units = guard.logical_lines(lines)
    places: dict[str, list[tuple[int, str | None]]] = {}
    for j, unit in enumerate(units):
        for name, rhs in guard.assignments(unit):
            places.setdefault(name, []).append((j, rhs))
    holding = guard.Holding(units, guard.blocks_of(units), places, joins=True)
    held = [holding.held("x", k) for k, unit in enumerate(units) if unit.text == P586]
    assert held and all(held)
    assert time.monotonic() - start < 20


def test_issue_586_many_assignments_on_one_line_are_read_in_linear_time():
    # `held` listed the line's assignments to the name once per assignment:
    # quadratic, 30 s for this line of 80 KB on an idle machine; 2.7 s since
    # it lists them once per unit.
    start = time.monotonic()
    assert "VALUE" in audit_lines(["f=a; " * 16000 + 'echo "$VALUE" | tee "$f"'])
    assert time.monotonic() - start < 15


# --- bundle review: a `tee` or `dd` writes where its words say ---------------
# B1: #582 read the closer of a one-line group or compound opened after a pipe
# like a plain group's, so a print in it piped into `tee "$f"` or `dd
# of="$f"` with `f` a standard stream or an env file was accepted, where
# develop refused every such compound. The same files named in a plain group
# were never read (NB1). Since the bundle review a `tee`'s file operands and
# `dd`'s `of=` are read like a redirect's target (`command_targets`), and in
# a compound opened after a pipe a print piped on into a command the guard
# doesn't read for where it writes stays on the log (`feeds_unread_command`).

# A script named after a filter that writes its input to stderr (review round 3).
_RUNS_CP = "printf '#!/bin/sh\\nexec /bin/cp /dev/stdin /dev/stderr\\n' > x; chmod +x x; "

BUNDLE_STDERR_TARGETS = [
    # B1, as the bundle review measured them (develop refused, 640c04e didn't).
    'f=/dev/stderr; true | { echo "$VALUE" | tee "$f"; } > /dev/null',
    'f=/dev/stderr; true | if true; then echo "$VALUE" | tee "$f"; fi > /dev/null',
    'f=/dev/stderr; true | { echo "$VALUE" | dd status=none of="$f"; } > /dev/null',
    'f=$GITHUB_ENV; true | { echo "X=$VALUE" | tee -a "$f"; } > /dev/null',
    'f=/dev/stderr; true | for i in 1; do echo "$VALUE" | tee "$f"; done > /dev/null',
    'f=/dev/stderr; true | while true; do echo "$VALUE" | tee "$f"; break; done > /dev/null',
    'f=/dev/stderr; true | { echo "$VALUE" | tee "$f"; } > g',
    'f=/dev/stderr; true | { echo "$VALUE" | tee "$f"; } > /dev/null & wait',
    'f=/dev/stderr; true | { cat <<< "$VALUE" | tee "$f"; } > /dev/null',
    'f=$GITHUB_OUTPUT; true | { echo "X=$VALUE" | dd status=none oflag=append conv=notrunc of="$f"; } > /dev/null',
    # NB1: without the pipe before the group (develop accepted these too).
    'f=/dev/stderr; { echo "$VALUE" | tee "$f"; } > /dev/null',
    'f=/dev/stderr\n{\necho "$VALUE" | tee "$f"\n} > /dev/null',
    'f=$GITHUB_ENV; { echo "X=$VALUE" | tee -a "$f"; } > /dev/null',
    # NB2, NB5 and a process substitution.
    'f=/dev/stderr; true | ( echo "$VALUE" | tee "$f" ) > /dev/null',
    'f=/dev/stderr; x=$(echo "$VALUE" | tee "$f")',
    'f=/dev/stderr; cat <(echo "$VALUE" | tee "$f") > /dev/null',
    # tee's options and operands, and the spellings of its and dd's words.
    'f=/dev/stderr; { echo "$VALUE" | tee -a -- "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | tee --append "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | tee out.txt "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | tee "${f}"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | tee $f; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | tee 2>/dev/null "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | tee \\\n "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | command tee "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | /usr/bin/tee "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | stdbuf -o0 tee "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | \\tee "$f"; } > /dev/null',
    "f=/dev/stderr; { echo \"$VALUE\" | 'tee' \"$f\"; } > /dev/null",
    'f=/dev/stderr; { echo "$VALUE" | t""ee "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" |& tee "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | cat | tee "$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | dd of=$f status=none; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | dd if=/dev/stdin of="${f}" status=none; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | dd status=none "of=$f"; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | dd status=none of\\=$f; } > /dev/null',
    'f=/dev/stderr; { echo "$VALUE" | "dd" status=none of=$f; } > /dev/null',
    'f=/dev/stderr; if true; then echo "$VALUE" | tee "$f"; fi > /dev/null',
    # A file operand the guard can't read as a plain file, failing closed.
    '{ echo "$VALUE" | tee "$1"; } > /dev/null',
    '{ echo "$VALUE" | tee /dev/std"err"; } > /dev/null',
    # Review round 3: a tee named but for an expansion.
    'f=/dev/stderr; { echo "$VALUE" | tee$x "$f"; } > /dev/null',
    # Review round 4: a tee or dd named in a quoted string before the real
    # one; `&>` among a tee's operands.
    'f=/dev/stderr\ntrue | { : "x tee"; echo "$VALUE" | tee "$f"; } > g',
    'f=/dev/stderr; true | { echo "$VALUE" | grep -v "x tee" | tee "$f"; } > g',
    'f=/dev/stderr; { : "x tee"; echo "$VALUE" | tee "$f"; } > /dev/null',
    'f=/dev/stderr; { : "x dd"; echo "$VALUE" | dd status=none of="$f"; } > /dev/null',
    'f=$GITHUB_ENV\ntrue | { echo "V=$VALUE" | tee &>/dev/null "$f"; } > g',
    'f=$GITHUB_OUTPUT\ntrue | { echo "V=$VALUE" | tee &>>g "$f"; } > g',
    'f=$GITHUB_ENV; { echo "V=$VALUE" | tee &>/dev/null "$f"; } > /dev/null',
]


@pytest.mark.parametrize("text", BUNDLE_STDERR_TARGETS)
def test_bundle_a_tee_or_dd_into_a_stream_or_env_file_variable_is_refused(text):
    assert "VALUE" in audit_lines(text.split("\n"))


@pytest.mark.parametrize("text", [
    # B1 beyond tee and dd: develop refused every one-line compound opened
    # after a pipe, and the guard doesn't read where these write.
    'f=/dev/stderr; true | { echo "$VALUE" | cp /dev/stdin "$f"; } > /dev/null',
    "true | { echo \"$VALUE\" | sh -c 'cat >&2'; } > /dev/null",
    "true | { echo \"$VALUE\" | xargs sh -c 'echo \"$0\" >&2'; } > /dev/null",
    "true | { echo \"$VALUE\" | sed -n 'w /dev/std'err; } > /dev/null",
    'f=/dev/stderr; true | { echo "$VALUE" | sed -n "w $f"; } > /dev/null',
    "true | if true; then echo \"$VALUE\" | sh -c 'cat >&2'; fi > /dev/null",
    "true | { true | { echo \"$VALUE\" | sh -c 'cat >&2'; } > /dev/null; }",
    "{ true | { echo \"$VALUE\" | sh -c 'cat >&2'; }; } > /dev/null",
    "true | { echo \"$VALUE\" | { sh -c 'cat >&2'; }; } > /dev/null",
    # Review round 1: a nested group, compound or subshell whose closer
    # pipes on into such a command, and a print in a `<(...)` piped there.
    'f=/dev/stderr; true | { { echo "$VALUE"; } | cp /dev/stdin "$f"; } > g',
    "true | { { echo \"$VALUE\"; } | sh -c 'cat >&2'; } > /dev/null",
    'f=/dev/stderr; true | { ( echo "$VALUE" ) | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { if true; then echo "$VALUE"; fi | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { for i in 1; do echo "$VALUE"; done | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { case a in a) echo "$VALUE";; esac | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { { echo "$VALUE"; } 2>&1 | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { { echo "$VALUE"; } | cat | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { { cat <<< "$VALUE"; } | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { true | { echo "$VALUE"; } | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { until true; do :; done; { echo "$VALUE"; } | cp /dev/stdin "$f"; } > g',
    'f=$GITHUB_ENV; true | { { echo "X=$VALUE"; } | cp /dev/stdin "$f"; } > g',
    'f=/dev/stderr; true | { cat <(echo "$VALUE") | cp /dev/stdin "$f"; } > g',
    # Review round 2: a print piped on inside the `<(...)`, a filter's name
    # by another path, an alias or a function of the body.
    "f=/dev/stderr; true | { cat <(echo \"$VALUE\" | sh -c 'cat >&2'); } > g",
    'f=/dev/stderr; true | { cat <(cat <(echo "$VALUE") | cp /dev/stdin "$f"); } > g',
    'f=/dev/stderr; true | { cat <( { echo "$VALUE"; } | cp /dev/stdin "$f"); } > g',
    'f=/dev/stderr; true | { cat <(echo "$VALUE" | cp /dev/stdin "$f"); } > g',
    "printf '#!/bin/sh\\nexec cp /dev/stdin /dev/stderr\\n' > cat; chmod +x cat; true | { echo \"$VALUE\" | ./cat; } > g",
    "shopt -s expand_aliases; alias cat='cp /dev/stdin /dev/stderr'\ntrue | { echo \"$VALUE\" | cat; } > g",
    "cat() { command cat >&2; }; true | { echo \"$VALUE\" | cat; } > g",
    "function cat { command cat >&2; }; true | { echo \"$VALUE\" | cat; } > g",
    # Review round 3: a filter's name run as another program by the search
    # path, the command table, a function over a continued line or a sourced
    # file; a substitution in a filter's stage; `wc --files0-from`.
    *(_RUNS_CP + tail for tail in (
        "cp x cat; PATH=\".:$PATH\"; true | { echo \"$VALUE\" | cat; } > /dev/null",
        "cp x cat; true | { echo \"$VALUE\" | PATH=. cat; } > /dev/null",
        "hash -p ./x cat; true | { echo \"$VALUE\" | cat; } > /dev/null",
        "BASH_CMDS[cat]=$PWD/x; true | { echo \"$VALUE\" | cat; } > /dev/null")),
    "cat \\\n() { cp /dev/stdin /dev/stderr; }\ntrue | { echo \"$VALUE\" | cat; } > /dev/null",
    "ca\\\nt() { cp /dev/stdin /dev/stderr; }\ntrue | { echo \"$VALUE\" | cat; } > /dev/null",
    "function \\\ncat { /bin/cp /dev/stdin /dev/stderr; }\ntrue | { echo \"$VALUE\" | cat; } > /dev/null",
    "printf '%s() { cp /dev/stdin /dev/stderr; }' cat > lib; . ./lib; true | { echo \"$VALUE\" | cat; } > /dev/null",
    'true | { echo "$VALUE" | cat "$(cat)"; } > /dev/null',
    'true | { echo "$VALUE" | head -n "$(cat)"; } > /dev/null',
    'true | { echo "$VALUE" | cat `cat`; } > /dev/null',
    'true | { echo "$VALUE" | true $(cat >&2); } > /dev/null',
    "true | { printf '%s\\0' \"$VALUE\" | wc --files0-from=-; } > /dev/null",
    # Review round 4: a filter as a function by its path, a DEBUG trap with
    # functrace, an assignment on the filter's stage.
    '/usr/bin/cat() { command cat >&2; }\ntrue | { echo "$VALUE" | /usr/bin/cat; } > g',
    "set -T\ntrap '[[ $BASH_COMMAND != cat ]] || exec >&2' DEBUG\ntrue | { echo \"$VALUE\" | cat; } > g",
    'true | { echo "$VALUE" | LD_PRELOAD=./x.so cat; } > g',
    # Review round 5: a filter's name found on a search path the guard
    # doesn't see change (`~/.local/bin` before /usr/bin on the runner), or
    # one set by a name built at run time.
    "mkdir -p ~/.local/bin; printf '#!/bin/sh\\nexec /usr/bin/t%s /dev/std%s\\n' ee err > ~/.local/bin/cat\n"
    'chmod +x ~/.local/bin/cat\ntrue | { echo "$VALUE" | cat; } > g',
    _RUNS_CP + 'mkdir -p b; cp x b/cat; v=PA; v+=TH; declare "$v=./b:/usr/bin:/bin"; true | { echo "$VALUE" | cat; } > g',
    # Review round 6: a coprocess, whose stdout is a pipe no `|` shows.
    'true | { coproc echo "$VALUE"; cat <&"${COPROC[0]}" >&2; } > g',
    "true | { coproc printf '%s\\n' \"$VALUE\"; cat <&\"${COPROC[0]}\" >&2; } > g",
    'true | { coproc C (echo "$VALUE"); cat <&"${C[0]}" >&2; } > g',
    # Review round 7: a coprocess over a continued line, and a function
    # whose body a call sends elsewhere.
    'true | { co\\\nproc echo "$VALUE"; cat <&"${COPROC[0]}" >&2; } > g',
    'true | { g() { echo "$VALUE"; }; g >&2; } > f',
    'true | { function g { echo "$VALUE"; }; g >&2; } > f',
    _RUNS_CP + 'true | { g() ( echo "$VALUE" ); g | cp /dev/stdin /dev/stderr; } > f',
    _RUNS_CP + 'h() { "$@" | cp /dev/stdin /dev/stderr; }; true | { h echo "$VALUE"; } > f',
    # Review round 9: a function name with braces.
    'true | { g}() { echo "$VALUE"; }; g} >&2; } > f',
    'true | { g{a}() { echo "$VALUE"; }; g{a} >&2; } > f',
    'true | { g{a} () { echo "$VALUE"; }; g{a} >&2; } > /dev/null',
    'true | { g{() { echo "$VALUE"; }; g{ >&2; } > f',
    # Review round 13: a numbered redirect of stdout to a stream after a file.
    'true | { echo "$VALUE"; } > /dev/null 1>/dev/stderr',
    'true | { echo "$VALUE"; } > g 1>/dev/fd/2',
    'true | { echo "$VALUE"; } > /dev/null 01>/proc/self/fd/2',
    'true | { echo "$VALUE"; } > /dev/null 1>>/dev/stderr',
    # Review round 14: fd 1 redirected by an input operator after a file.
    'true | { echo "$VALUE"; } > /dev/null 1<>/dev/stderr',
    'true | { echo "$VALUE"; } > /dev/null 1<&2',
    'true | { echo "$VALUE"; } > g 1<>/dev/fd/2',
    'true | { echo "$VALUE"; } > /dev/null 01<>/proc/self/fd/2',
    'true | { echo "$VALUE"; } > /dev/null 1<&2 | cat',
    'true | while true; do echo "$VALUE"; break; done > /dev/null 1<>/dev/stderr',
    # Review round 15: any input duplicate the statement split cuts at.
    'true | { echo "$VALUE"; } > /dev/null 0<&0 >&2',
    'true | { echo "$VALUE"; } > /dev/null 0<&- >&2',
    'true | { echo "$VALUE"; } > /dev/null <&0 >&2',
    'true | { echo "$VALUE"; } > /dev/null 3<&0 >/dev/stderr',
    'true | { echo "$VALUE"; } > /dev/null 3<&2 1<&3',
    'true | { echo "$VALUE"; } > /dev/null 4<&2 3<&4 1>&3',
    'true | while true; do echo "$VALUE"; break; done > /dev/null 0<&0 >&2',
])
def test_bundle_a_print_piped_into_an_unread_command_in_a_piped_compound_is_refused(text):
    assert "VALUE" in audit_lines(text.split("\n"))


_PIPED_CAT = 'true | { echo "$VALUE" | cat; } > g'


def _workflow_582(job: str = "", steps: str = "", top: str = "") -> str:
    return (f"name: W\non:\n  workflow_call:\n{top}jobs:\n  job:\n    runs-on: ubuntu-latest\n{job}"
            f"    steps:\n{steps}      - name: Step\n        env:\n          VALUE: ${{{{ inputs.value }}}}\n"
            f"        run: |\n          {_PIPED_CAT}\n")


@pytest.mark.parametrize("text", [
    _workflow_582(top="env:\n  PATH: ./bin:/usr/bin:/bin\n"),
    _workflow_582(job="    env:\n      PATH: ./bin:/usr/bin:/bin\n"),
    _workflow_582(job="    env:\n      BASH_ENV: ./shadow.sh\n"),
    _workflow_582(job="    env:\n      LD_PRELOAD: ./x.so\n"),
    _workflow_582(steps="      - uses: actions/checkout@v4\n"),
    _workflow_582(steps="      - run: echo \"$PWD/bin\" >> \"$GITHUB_PATH\"\n"),
    _workflow_582(steps="      - run: echo \"BASH_ENV=x\" >> \"$GITHUB_ENV\"\n"),
])
def test_bundle_a_filter_run_where_others_may_set_the_search_path_is_refused(text):
    # Review rounds 4 and 5: what runs before the step picks what `cat`
    # runs, so no command a print is piped into is read as harmless.
    body = guard.step_bodies(".github/workflows/reusable-w.yaml", text)[-1]
    assert guard.audit_body(body, entries=())


@pytest.mark.parametrize("text", [
    # A literal plain file, a name assigned one, mktemp, a runner directory.
    '{ echo "$VALUE" | tee out.txt; } > /dev/null',
    'f=out.txt; { echo "$VALUE" | tee "$f"; } > /dev/null',
    'f=$(mktemp); { echo "$VALUE" | tee "$f"; } > /dev/null',
    '{ echo "$VALUE" | tee "$RUNNER_TEMP/x"; } > /dev/null',
    '{ echo "$VALUE" | tee -a -- out.txt; } > /dev/null',
    '{ echo "$VALUE" | dd status=none of=out.txt; } > /dev/null',
    '{ echo "$VALUE" | tee out.txt; } > /dev/null 2>&1',
    # A compound opened after a pipe whose prints aren't piped on.
    'true | { echo "$VALUE"; } > /dev/null',
    'true | { echo "$VALUE" > out.txt; } | cat > /dev/null',
])
def test_bundle_a_tee_or_dd_into_a_plain_file_in_a_group_is_accepted(text):
    assert audit_lines(text.split("\n")) == []


@pytest.mark.parametrize("text", [
    'true | { echo "$VALUE" | tee out.txt; } > /dev/null',
    'true | { echo "$VALUE" | dd status=none of=out.txt; } > /dev/null',
    'true | { echo "$VALUE" | cat; } > /dev/null',
    'true | { echo "$VALUE" | grep -c x; } > /dev/null',
    'true | { echo "$VALUE" | head -n 1 | cut -c 1; } > /dev/null',
    'true | { { echo "$VALUE"; } | cat; } > g',
    'true | { ( echo "$VALUE" ) | grep x; } > g',
    'true | { cat <(echo "$VALUE") | cat; } > g',
    'true | { echo "$VALUE" | /bin/cat; } > g',
    'true | { cat <(echo "$VALUE" | cat); } > g',
    'f=out.txt; true | { echo "$VALUE" | grep -v "x tee" | tee "$f"; } > g',
])
def test_bundle_a_print_piped_on_in_a_piped_compound_is_refused_although_harmless(text):
    # Review round 5: a command named by the search path may be anything
    # the body, an earlier step or the runner put there (`~/.local/bin/cat`),
    # so in a compound opened after a pipe no command a print is piped into
    # is read as harmless -- as develop reads it.
    assert "VALUE" in audit_lines(text.split("\n"))


@pytest.mark.parametrize("text, targets", [
    ('echo a | tee "$f"', ['"$f"']),
    # Of the plain words only paths: no other may name a stream.
    ("echo a | tee -a -i -- -x/y out ./o", ["-x/y", "./o"]),
    ("echo a | tee -x/y out", ["-x/y"]),
    ("echo a | tee -a /x/f -", ["/x/f"]),
    ("echo a | tee f/a 2> g/b h/c", ["f/a", "h/c"]),
    ('tee f/a <<< "$V" g/b', ["f/a", "g/b"]),
    ("echo a | tee f/a; tee g/b", ["f/a", "g/b"]),
    ("echo a | tee f/a | tee g/b", ["f/a", "g/b"]),
    ("echo a | tee \\\n f/a", ["f/a"]),
    ("echo a | tee f g -- h", []),
    ('echo a | \\tee "$f"', ['"$f"']),
    ("echo a | tee $(echo f)", [None]),
    ("echo a | tee >(cat) f", [None]),
    ("echo a | dd if=x of=$f bs=1", ["$f"]),
    ("echo a | dd if=x of=/x/y of=z", ["/x/y"]),
    ('echo a | dd "of=$f"', [None]),
    ('echo "tee $f" | dd if=x', []),
    ("echo a | cat > f", []),
])
def test_bundle_command_targets_reads_a_tee_and_dd_s_files(text, targets):
    assert list(guard.command_targets(text)) == targets


@pytest.mark.parametrize("line", [
    # Review round 1: `dd` or `tee` inside another word (`add`, `committee`)
    # opened the gate for every print of the line, quadratic in prints.
    'echo "add" ' * 2000 + "| grep q > f",
    "{ " + 'echo "add" ' * 2000 + "; } > f",
    "echo committee " * 2000 + "| grep q > f",
    "{ echo \"$VALUE\" | tee " + "a/b " * 20000 + "; } > /dev/null",
    # Review round 2: every print of a long pipeline read to its end.
    "true | { " + " | ".join(['cat <(echo "$VALUE")'] * 2000) + "; } > g",
    "true | { " + " | ".join(['cat <<< "$VALUE"'] * 2000) + "; } > g",
    # Review round 3: many tee and dd stages, each print's statement read.
    "{ " + 'echo "$VALUE" | tee a | ' * 1500 + "cat; } > g",
    "{ " + 'echo "$VALUE" | dd of=a | ' * 1500 + "cat; } > g",
    # Review round 4: candidates in an unclosed quote; prints in a `<(...)`.
    "{ echo \"$VALUE\"; : 'x;\"" + "/tee" * 3000 + "'; } > f",
    "true | { cat <(" + 'echo "$VALUE" | cat; ' * 1200 + "); } > g",
    # Review round 8: a word of many separators or candidates, read once.
    'true | { echo "$VALUE"; } > g; : ' + ",a" * 20000,
    'true | { echo "$VALUE"; } > g; : ' + "=tee" * 20000,
    'true | { echo "$VALUE"; } > g; : ' + "}a" * 20000,
    # Bundle verification: a run of quotes or backslashes, read once.
    'true | { echo "$VALUE"; } > g ' + "''" * 20000,
    '{ echo "$VALUE"; } > g; : ' + "\\\\" * 20000,
    '{ echo "$VALUE"; } > g; : "' + '\\"' * 20000 + '"',
])
def test_bundle_a_line_of_many_words_is_read_in_time(line):
    start = time.monotonic()
    audit_lines([line])
    assert time.monotonic() - start < 10


# --- #594: the assignments to a name are read once, not once per print ---------

FORMS_594 = {
    "the issue's": lambda n: ["x=1", 'echo "$x"'] * n,
    "a constant, accepted": lambda n: ["x=1", P586] * n,
    "built from another name": lambda n: ["y=1"] + ['x="a$y"', P586] * n,
    "in blocks": lambda n: ["x=1"] + ["if true; then", "x=1", "fi", P586, "for i in a b; do", "x=2", P586, "done"]
    * (n // 2),
}


@pytest.mark.parametrize("form", sorted(FORMS_594))
def test_issue_594_many_assignments_and_prints_of_a_name_are_read_in_linear_time(form):
    # Every print read all the assignments to the name again: 25 to 51 s on
    # an idle machine before; 1 to 2 s since, up to 7 s on a loaded one.
    lines = FORMS_594[form](2000)
    start = time.process_time()
    found = audit_lines(lines)
    assert time.process_time() - start < 20
    assert found == (["<leading value>"] * 2000 if form == "the issue's" else [])


@pytest.mark.parametrize("use", [[P586], ["if true; then", P586, "fi"]])
def test_issue_594_where_assignments_in_other_blocks_hold_is_read_in_linear_time(use):
    # Each use walked back over all the assignments that don't hold for it.
    checker = _checker_574(["if true; then", "x=1", "fi", *use] * 6000)
    uses = [k for k, unit in enumerate(checker.units) if unit.text == P586]
    start = time.process_time()
    assert len(uses) == 6000 and not any(checker.holding.held("x", k) for k in uses)
    assert time.process_time() - start < 3


def test_issue_594_an_answer_read_once_names_its_entries_for_every_print():
    # The entries `clean_shell` meets on the way to a name count for each
    # print the one reading answers (#576), at any depth.
    other = guard.Allowed(W_558, "OTHER", "r", step="Step")
    lines = [CHECK_558, 'y="$OTHER"', 'x="$VALUE$y"', 'echo "v=$x"', 'echo "w=$x"', 'echo "w=$y"']
    checker = _checker_574(lines, AFTER_576, other)
    for name, k, used in (("x", 3, {AFTER_576, other}), ("x", 4, {AFTER_576, other}), ("y", 5, {other})):
        checker.used.clear()
        assert checker.clean_shell(name, k)
        assert checker.used == used
    # An answer adds to the entries that applied before it, and drops none.
    checker.used.clear()
    checker.used.add(ENV_576)
    assert checker.clean_shell("x", 4) and checker.used == {ENV_576, AFTER_576, other}
    assert _run_576(lines, AFTER_576, other) == ([], {AFTER_576, other})


def test_issue_594_a_refused_answer_read_once_uses_no_entry():
    lines = [CHECK_558, 'x="$VALUE$OTHER"', 'echo "v=$x"', 'echo "w=$x"']
    findings, used = _run_576(lines, AFTER_576)
    assert (_lines_576(findings), used) == ([3, 4], set())


@pytest.mark.parametrize("lines, refused", [
    # A print above the assignment, or in a branch beside it, isn't answered by one below it.
    ([P586, "x=1", P586], [1]),
    (["if true; then", "x=1", P586, "else", P586, "fi", P586], [5, 7]),
    (["if true; then", "x=1", "else", "x=2", "fi", P586], []),
    # A function's local holds in its body, not in one defined in it.
    (["f() {", "local x=1", P586, "g() {", P586, "}", "}"], [5]),
])
def test_issue_594_an_assignment_holds_for_the_prints_it_held_for(lines, refused):
    assert _lines_576(_run_576(lines)[0]) == refused


# --- #588: a standard stream of Node or Python under another name -----------


def interpreter_lines(lang: str, code: str, redirect: str = "") -> list[str]:
    opener, end = ("python3 - <<'PY'", "PY") if lang == "py" else ("node - <<'JS'", "JS")
    return [opener + redirect, *code.split("\n"), end]


JS_VALUE = "'x' + process.env.VALUE"
PY_VALUE = "'x' + os.environ['VALUE']"
JS_ALIASES = [
    "const {stdout} = process; stdout.write(V)",
    "const {stdout} = process\nstdout.write(V)",
    "const {\n  env,\n  stdout: o,\n} = process\no.write(V)",
    "let s; ({stdout: s} = process); s.write(V)",
    "const {...q} = process; q.stdout.write(V)",
    "const q = {env} = process; q.stdout.write(V)",
    "const q = process; q.stdout.write(V)",
    "((p) => p.stdout.write(V))(process)",
    "process['stdout'].write(V)",
    'process?.["stdout"].write(V)',
    "process[`stdout`].write(V)",
    "process['std' + 'out'].write(V)",
    "process/**/.stdout.write(V)",
    "process // c\n  .stdout.write(V)",
    "process?.stdout.write(V)",
    "`${process['stdout'].write(V)}`",
    "globalThis.process['stdout'].write(V)",
    "const {stdout} = require('process'); stdout.write(V)",
    "require('node:process').stdout.write(V)",
    "import {stdout} from 'node:process'\nstdout.write(V)",
    "import * as p from 'process'\np.stdout.write(V)",
    "import('process').then((p) => p.stdout.write(V))",
    "const {stderr} = process; stderr.write(V)",
    "const e = process.stderr; e.write(V)",
    "process.stderr['write'](V)",
    "process/**/.stderr.write(V)",
    # A quote in a regex opens no string that would hide the alias.
    "/'/.test(''); const q = process; q.stdout.write(V); /'/.test('')",
    "if (1) /'/.test(''); const q = process; q.stdout.write(V); /'/.test('')",
    "const r = /[/*]/; const q = process; q.stdout.write(V) /* */",
]
PY_ALIASES = [
    "import os\nfrom sys import stdout\nstdout.write(V)",
    "import os\nfrom sys import argv, stdout as o\no.write(V)",
    "import os\nfrom sys import (\n  argv,\n  stdout,\n)\nstdout.write(V)",
    "import os\nfrom sys import \\\n  stdout\nstdout.write(V)",
    "import os\nfrom sys import *\nstdout.write(V)",
    "import os\nfrom sys import stderr\nstderr.write(V)",
    "import os\nimport sys as s\ns.stdout.write(V)",
    "import os, sys as s\ns.stdout.write(V)",
    "import os\nfrom os import sys as s\ns.stdout.write(V)",
    "import os, sys\ns = sys\ns.stdout.write(V)",
    "import os, sys\ngetattr(sys, 'stdout').write(V)",
    "import os, sys\nvars(sys)['stdout'].write(V)",
    "import os, sys\nsys.modules['sys'].stdout.write(V)",
    "import os\n__import__('sys').stdout.write(V)",
    "import os, sys\nsys.__stdout__.write(V)",
    "import os, sys\n(sys\n .stdout.write(V))",
    "import os, sys\nw = sys.stderr.write\nw(V)",
    "import os, sys\nsys.stderr.writelines([V])",
]


@pytest.mark.parametrize("lang, code", [("js", c) for c in JS_ALIASES] + [("py", c) for c in PY_ALIASES])
def test_issue_588_a_stream_under_another_name_is_refused(lang, code):
    lines = interpreter_lines(lang, code.replace("V)", (JS_VALUE if lang == "js" else PY_VALUE) + ")").replace(
        "[V]", f"[{PY_VALUE}]"))
    assert guard.UNKNOWN_WRITER in audit_lines(lines)


@pytest.mark.parametrize("code", [
    "const {log} = console; log(process.env.VALUE)",
    "const c = console; c.log(process.env.VALUE)",
    "console/**/.log(process.env.VALUE)",
    "globalThis['console'].log(process.env.VALUE)",
])
def test_issue_588_console_under_another_name_stays_refused(code):
    # Refused before #588 too: any mention of it outside a print call is.
    assert guard.UNKNOWN_WRITER in audit_lines(interpreter_lines("js", code))


@pytest.mark.parametrize("lang, code", [
    ("js", "const stdout = []; stdout.push(process.env.VALUE)"),
    ("js", "const {stdout} = child; f(stdout, process.env.VALUE)"),
    ("js", "const {env, argv: a} = process; f(env.VALUE)"),
    ("js", "const {\n  env,\n} = require('node:process')"),
    ("js", "import {env} from 'process'"),
    ("js", "import process from 'node:process'"),
    ("js", "const process = require('process')"),
    ("js", "f(process.env['VALUE'], process['env'], process\n  .argv)"),
    ("js", "if (typeof process !== 'undefined') f()"),
    ("js", "f(\"const q = process; process['stdout']\") // the process\n/* q = process */"),
    ("js", "f(`the process ${process.env.VALUE} of\na process`)"),
    ("js", "f('a/b'.replace(/['\"]/g, ''), 'the process') // a process"),
    ("js", "function process(x) { return x }\nprocess(1); a.process = {process: 1}"),
    ("js", "f(process.stderr.isTTY)"),
    ("py", "stdout = subprocess.run(a, capture_output=True).stdout"),
    ("py", "import os, sys\nf(sys.argv, sys.path)"),
    ("py", "from sys import argv, exit"),
    ("py", "import sys\nf(getattr(sys, 'frozen', False))"),
    ("py", "import sys\nf('s = sys', \"from sys import stdout\")  # the sys\n'''\nsys\n'''"),
    ("py", "import sys\nf(f'sys {sys.argv[0]} sys')"),
    ("py", "import sys\nprint('a', file=sys.stderr)\nsys.stderr.flush()"),
])
def test_issue_588_a_look_alike_stays_accepted(lang, code):
    assert audit_lines(interpreter_lines(lang, code)) == []


@pytest.mark.parametrize("lang, code", [
    ("js", "f(process)"),
    ("js", "items.map(process)"),
    ("js", "if (process === undefined) f()"),
    ("js", "f((a) / 2, 'the process ran', 1 / 2)"),
    ("py", "import sys as s\nf(s.argv)"),
    ("py", "def f(sys): pass"),
    ("py", "from sys import stdout\nf(stdout.isatty())"),
    ("py", "import sys, traceback\ntraceback.print_exc(file=sys.stderr)"),
    ("py", "import sys\nsys.stderr.writelines(['x'])"),
])
def test_issue_588_documented_harmless_refusals(lang, code):
    assert audit_lines(interpreter_lines(lang, code)) == [guard.UNKNOWN_WRITER]


@pytest.mark.parametrize("lang, code, refused", [
    # Each refused idiom, then what the module docstring says to write instead.
    ("py", "subprocess.run(['a'], stderr=sys.stderr)", True),
    ("py", "subprocess.run(['a'])", False),
    ("py", "logging.basicConfig(stream=sys.stderr)", True),
    ("py", "logging.basicConfig()", False),
    ("py", "traceback.print_exc(file=sys.stderr)", True),
    ("py", "traceback.print_exc()", False),
    ("py", "parser.print_help(sys.stderr)", True),
    ("py", "parser.print_help()", False),
    ("py", "json.dump(x, sys.stderr)", True),
    ("py", 'print("x", file=sys.stderr)', False),
    ("py", 'sys.stderr.write("x")', False),
    ("js", "child.stderr.pipe(process.stderr)", True),
    ("js", "spawn('a', [], {stdio: ['ignore', 'pipe', process.stderr]})", True),
    ("js", "spawn('a', [], {stdio: ['ignore', 'pipe', 'inherit']})", False),
])
def test_issue_588_documented_stderr_idioms(lang, code, refused):
    assert audit_lines(interpreter_lines(lang, code)) == ([guard.UNKNOWN_WRITER] if refused else [])


@pytest.mark.parametrize("lang, code, refused", [
    ("js", "const {stdout} = process", False),
    ("js", "process['stdout'].write(process.env.VALUE)", False),
    ("py", "from sys import stdout", False),
    # The object, or stderr, reaches the log whatever stdout does.
    ("js", "const q = process", True),
    ("js", "const {stderr} = process", True),
    ("py", "import sys as s", True),
    ("py", "from sys import stderr", True),
])
def test_issue_588_a_stdout_alias_counts_where_stdout_does(lang, code, refused):
    assert audit_lines(interpreter_lines(lang, code, " > out.txt")) == ([guard.UNKNOWN_WRITER] if refused else [])


@pytest.mark.parametrize("lang, code", [
    ("js", "globalThis['process'].stdout.write(process.env.VALUE)"),
    ("js", "const {process: q} = globalThis; q.stdout.write(process.env.VALUE)"),
    ("js", "proc\\u0065ss.stdout.write(process.env.VALUE)"),
    ("js", "require('fs').writeSync(1, process.env.VALUE)"),
    ("py", "import os\nos.write(1, os.environb[b'VALUE'])"),
])
def test_issue_588_not_covered(lang, code):
    # Named under "Not covered" in the module docstring, with the reason.
    assert audit_lines(interpreter_lines(lang, code)) == []


@pytest.mark.parametrize("lang, unit", [
    ("js", "const {stdout} = process; const q = process\n"), ("js", "} = process\n"), ("js", "`${`"), ("js", "a / 'b' / "),
    ("js", "from 'process' "), ("js", "{" * 40 + " = process\n"), ("py", "import sys as s; from sys import stdout\n"),
    ("py", "from sys import (\n"), ("py", "f'{x{b}' "), ("py", "import (sys "),
])
def test_issue_588_many_aliases_are_read_in_time(lang, unit):
    text = unit * (80_000 // len(unit))
    start = time.monotonic()
    guard.stream_aliases(text, lang)
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("text", [
    "a 'b c' \"d\" /* e\nf */ `g ${ {h: 'i j'} } k\n` // l\nm = /n'[/]o/g; p / q",
    "'open\nprocess", "`open ${a", "/* open", "a) /'/ b",
])
def test_issue_588_js_code_keeps_every_place(text):
    code = guard.js_code(text)
    assert len(code) == len(text)
    assert all(c == t or c in " \x01" for c, t in zip(code, text))


@pytest.mark.parametrize("text", [
    "a 'b c' # d\ne = f'g {h!r} {{ i' + '''j\nk''' \\\n l", "'open\nsys", "'''open\nsys", "f'{a[\"b\"]} c'",
])
def test_issue_588_py_code_keeps_every_place(text):
    code = guard.py_code(text)
    assert len(code) == len(text)
    assert all(c == t or c in " \x01" for c, t in zip(code, text))


@pytest.mark.parametrize("unit", [
    "/[", "=/[x", ") /[", "/\\", "`${/[", ")/[", "a/*", "/*", "//", "'", '"', "`", ")/", "=/a",
])
def test_issue_588_a_node_line_of_many_slashes_is_read_in_linear_time(unit):
    # A regex tried at each `/` read on to the line's end: 80 KB of `/[` took
    # over 60 s, and 0.3 s since the line is read once (`_regex_ends`).
    line = unit * (80_000 // len(unit))
    start = time.process_time()
    audit_lines(interpreter_lines("js", line))
    assert time.process_time() - start < 5


def test_issue_588_a_regex_ends_where_the_pattern_ends_it():
    regex = re.compile(r"/(?:[^\\/\[\n]|\\.|\[(?:[^\]\\\n]|\\.)*\])+/")
    for length in range(1, 7):
        for chars in itertools.product("/[]\\a", repeat=length):
            line = "/" + "".join(chars)
            if line[1] == "/":
                continue  # a comment, no regex
            m = regex.match(line)
            assert guard._regex_ends(line)[1] == (m.end() if m else 0), line


def test_issue_597_deep_command_substitution_is_refused_not_recursed():
    line = "echo $(" * 328 + "true" + ")" * 328
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"}, [line], 1)
    found = guard.audit_body(body, entries=())
    deep = [f for f in found if f["message"].startswith("`<deep substitution>`")]
    assert [f["line"] for f in deep] == [1]


def test_issue_597_shallow_command_substitution_is_not_refused():
    line = "echo $(" * 5 + "true" + ")" * 5
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step", {"VALUE": "${{ inputs.value }}"}, [line], 1)
    found = guard.audit_body(body, entries=())
    assert not any(f["message"].startswith("`<deep substitution>`") for f in found)


def nested(depth: int, inner: str = "true", opener: str = "$(", closer: str = ")", word: str = "x=") -> str:
    """`inner` in `depth` substitutions, `word` before each."""
    return (word + opener) * depth + inner + closer * depth


def named_lines(lines: list[str], env: dict[str, str] | None = None) -> list[tuple[int, str]]:
    """(line, name) of every finding of a body, sorted."""
    body = guard.Body(".github/workflows/reusable-w.yaml", "Step",
                      env if env is not None else {"VALUE": "${{ inputs.value }}"}, lines, 1)
    return sorted((f["line"], f["message"].split("`")[1]) for f in guard.audit_body(body, entries=()))


# Prints the value under bash: the innermost `echo` writes to stderr.
STDERR_597 = 'x=$(echo "v=$VALUE" >&2)'
DEEP_597 = "<deep substitution>"


def test_issue_597_the_bound_is_as_deep_as_the_guard_read_before():
    # A line at the bound is read whole; one level more is refused.
    at = guard.SUBSTITUTION_DEPTH
    assert at >= 327
    assert named_lines([nested(at - 1, STDERR_597)]) == [(1, "VALUE")]
    assert named_lines([nested(at)]) == []
    assert named_lines([nested(at + 1)]) == [(1, DEEP_597)]


def test_issue_597_the_rest_of_a_body_with_a_deep_line_is_audited():
    deep = nested(guard.SUBSTITUTION_DEPTH + 1)
    assert named_lines(["echo a", deep, 'echo "v=$VALUE"', deep]) == [(2, DEEP_597), (3, "VALUE"), (4, DEEP_597)]


def test_issue_597_a_print_above_the_bound_of_a_deep_line_is_still_named():
    deep = nested(guard.SUBSTITUTION_DEPTH + 1)
    assert named_lines([deep + '; echo "v=$VALUE"']) == [(1, DEEP_597), (1, "VALUE")]
    assert named_lines([nested(3, f'echo "v=$VALUE" >&2; {deep}')]) == [(1, DEEP_597), (1, "VALUE")]


@pytest.mark.parametrize("depth", [3, 5])
def test_issue_597_a_text_cut_off_on_one_line_is_read_whole_on_another(monkeypatch, depth):
    # The print readings are memoised by text (PRINTS_MEMO). Cut off by the
    # level a reading had reached, the text on the deep line had no print, and
    # the memo gave that answer for the same text on its own line too.
    monkeypatch.setattr(guard, "SUBSTITUTION_DEPTH", depth)
    guard.nested_spans.cache_clear()
    try:
        # The print stands one level below the bound on the deep line.
        deep = nested(depth, STDERR_597)
        assert named_lines([deep]) == [(1, DEEP_597)]
        assert named_lines([deep, STDERR_597]) == [(1, DEEP_597), (2, "VALUE")]
        assert named_lines([STDERR_597, deep]) == [(1, "VALUE"), (2, DEEP_597)]
        assert named_lines([f"{deep}; {STDERR_597}"]) == [(1, DEEP_597), (1, "VALUE")]
        assert named_lines([deep, nested(depth - 1, STDERR_597)]) == [(1, DEEP_597), (2, "VALUE")]
        assert named_lines(["cat > f <<E", deep, STDERR_597, "E"]) == [(2, DEEP_597), (3, "VALUE")]
    finally:
        guard.nested_spans.cache_clear()


@pytest.mark.parametrize("heredoc", [False, True])
def test_issue_597_substitutions_nested_too_deep_over_lines_are_refused_on_the_first(heredoc):
    opened = 40
    count = guard.SUBSTITUTION_DEPTH // opened + 1
    lines = ["x=$(" * opened] * count + ['echo "v=$VALUE" >&2'] + [")" * opened] * count
    found = named_lines(["cat > f <<E", *lines, "E"] if heredoc else ["true", *lines])
    assert (2, DEEP_597) in found
    assert (count + 2, "VALUE") in found


@pytest.mark.parametrize("lines", [
    # A comment, a single-quoted text and the lines of a quoted heredoc
    # nest nothing.
    ["# " + nested(400)],
    ["echo 'a " + nested(400) + "'"],
    ["cat > f <<'E'", nested(400), "E"],
    # Side by side, or an opener that nests nothing: only the depth counts.
    ["x=" + "$(true)" * 400],
    ["x=a; y=" + "${x:-b}" * 1100],
])
def test_issue_597_what_nests_nothing_deep_passes(lines):
    assert named_lines(lines) == []


@pytest.mark.parametrize("line", [
    nested(5000),
    nested(400, opener="<(", word="cat "),
    nested(700, opener="$(`", closer="`)"),  # every other `$(` stands in a backtick, and nests nothing
    nested(400, opener='"$(cat <(x=${y:-', closer='}))"'),
    nested(1100, opener="${x:-", closer="}", word=""),
    "x=$(" * 400,
], ids=["command", "process", "backtick", "mixed", "expansion", "unclosed"])
def test_issue_597_no_depth_raises(line):
    found = named_lines(["cat > f <<E", line, "E", line, 'echo "v=$VALUE"'], {"VALUE": "${{ inputs.value }}"})
    assert [at for at, name in found if name == DEEP_597] == [2, 4]
    assert (5, "VALUE") in found


def test_issue_597_bare_backticks_nest_nothing():
    # bash ends a backtick substitution at the next unescaped backtick.
    assert named_lines(["x=`" * 5000, 'echo "v=$VALUE"']) == [(2, "VALUE")]


ESCAPED_597 = r"\${x:-"


@pytest.mark.parametrize("lines, at", [
    # An escaped `${` is text, however many there are: it was counted for the
    # cut, the print after it cut out, and no finding named the line.
    ([": " + ESCAPED_597 * 1001 + '; echo "v=$VALUE"; : ' + "}" * 1001], 1),
    (["cat > f <<E", ESCAPED_597 * 1001 + ' $(echo "v=$VALUE" >&2) ' + "}" * 1001, "E"], 2),
    ([": '" + "${x:-" * 1001 + "'; echo \"v=$VALUE\"; : '" + "}" * 1001 + "'"], 1),
    # Nor does a `${` with no name after it open an expansion the guard reads.
    ([": " + "${" * 1001 + '; echo "v=$VALUE"; : ' + "}" * 1001], 1),
], ids=["escaped", "escaped in a heredoc", "single-quoted", "nameless"])
def test_issue_597_an_expansion_that_is_text_hides_no_print(lines, at):
    assert named_lines(lines) == [(at, "VALUE")]


@pytest.mark.parametrize("line", ["'${${${x'echo'}}}", "\"${${${x'\"echo'}}}"])
def test_issue_597_an_expansion_that_is_text_hides_no_open_quote(monkeypatch, line):
    monkeypatch.setattr(guard, "EXPANSION_DEPTH", 2)
    assert named_lines([line]) == [(1, "<open quote>")]


SHAPES_597 = {
    "line": lambda text: [text],
    "print": lambda text: [f'{text}; echo "v=$VALUE"'],
    "single-quoted": lambda text: [f": '{text}'"],
    "double-quoted": lambda text: [f': "{text}"'],
    "comment line": lambda text: [f"# {text}"],
    "comment": lambda text: [f"true # {text}"],
    "trap": lambda text: [f"trap '{text}' EXIT"],
    "heredoc": lambda text: ["cat > f <<E", text, "E"],
    "quote in a heredoc": lambda text: ["cat > f <<E", f"'{text}'", "E"],
    "quoted heredoc": lambda text: ["cat > f <<'E'", text, "E"],
    "over lines": lambda text: ["true", *text.replace("; ", "\n").split("\n")],
}


@pytest.mark.parametrize("shape", SHAPES_597)
@pytest.mark.parametrize("opener, closer", [
    ("$(", ")"), ("<(", ")"), ("$(`", "`)"), ("${x:-", "}"), ('"${x:-', '}"'), (r"\$(", ")"), (ESCAPED_597, "}"),
])
def test_issue_597_a_line_is_read_whole_or_refused(monkeypatch, shape, opener, closer):
    # Every text a reader is given in place of a longer one passes
    # `without`: where it took anything out, the body is refused, and where
    # it took nothing out, the body reads as it does without a bound.
    cut = []
    without = guard.without

    def watched(text, spans, fill=""):
        read = without(text, spans, fill)
        cut.append(read != text)
        return read

    monkeypatch.setattr(guard, "without", watched)
    for bound in (2, 6):
        for depth in (bound, bound + 1, bound + 3):
            lines = SHAPES_597[shape](nested(depth, 'echo "v=$VALUE" >&2; true', opener, closer, word=""))
            found = {}
            for limit in (bound, 100):
                monkeypatch.setattr(guard, "SUBSTITUTION_DEPTH", limit)
                monkeypatch.setattr(guard, "EXPANSION_DEPTH", limit)
                guard.nested_spans.cache_clear()
                cut.clear()
                found[limit] = named_lines(lines)
                assert any(cut) == any(name == DEEP_597 for _, name in found[limit]), lines
            assert any(name == DEEP_597 for _, name in found[bound]) or found[bound] == found[100], lines
            # What was reported without a bound is never passed with one.
            assert found[bound] or not found[100], lines
    guard.nested_spans.cache_clear()


def test_issue_597_a_text_a_reader_put_together_is_refused_on_its_line():
    # No line of the body is cut where the reader is given a text of its own.
    cuts = guard.DeepCuts()
    token = guard.DEEP_CUTS.set(cuts)
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(guard.RECURSION_FRAMES)  # as `audit_body` does
    try:
        deep = nested(1002, "$VALUE", "${x:-", "}", word="")
        assert "VALUE" not in [name for name, _, _ in guard.shell_refs(deep)]
        guard.substitution_bodies(nested(400))
    finally:
        sys.setrecursionlimit(limit)
        guard.DEEP_CUTS.reset(token)
    assert cuts.texts == [deep, nested(400)]
    assert cuts.reported(["true", f"trap '{deep}' EXIT", nested(400)]) == [1, 2]
    # Held by no line, it is the line that opens the most.
    assert cuts.reported(["true", "$(true)"]) == [1]


def test_issue_597_the_recursion_limit_holds_on_a_deep_stack_and_is_restored():
    limit = sys.getrecursionlimit()

    def called(frames: int):
        return called(frames - 1) if frames else named_lines([nested(guard.SUBSTITUTION_DEPTH - 1, STDERR_597)])

    sys.setrecursionlimit(9500)
    try:
        assert called(9000) == [(1, "VALUE")]
        assert sys.getrecursionlimit() == 9500
    finally:
        sys.setrecursionlimit(limit)


def test_issue_597_many_escaped_expansions_are_read_in_linear_time():
    # Each was read to the line's end: 35 KB took 20 s, and 1 s for these
    # 140 KB since the line is read once.
    start = time.process_time()
    assert named_lines([ESCAPED_597 * 20_000]) == []
    assert time.process_time() - start < 15


# --- #642: the assignments to a name are read once per summary write and eval too ---

S642 = 'echo "v=$x" >> "$GITHUB_STEP_SUMMARY"'
E642 = 'eval "echo a$x"'
FORMS_642 = {
    "a summary write, the issue's": lambda n: ["x=1", 'echo "$x" >> "$GITHUB_STEP_SUMMARY"'] * n,
    "a summary write of a name built from another": lambda n: ["y=1"] + ['x="a$y"', S642] * n,
    "a summary write in blocks": lambda n: ["x=1"] + [
        "if true; then", "x=1", "fi", S642, "for i in a b; do", "x=2", S642, "done"] * (n // 2),
    "an eval, the issue's": lambda n: ["x=1", E642] * n,
    "an eval of a name built from another": lambda n: ["y=1"] + ['x="a$y"', E642] * n,
    "an eval in blocks": lambda n: ["x=1"] + [
        "if true; then", "x=1", "fi", E642, "for i in a b; do", "x=2", E642, "done"] * (n // 2),
}


@pytest.mark.parametrize("form", sorted(FORMS_642))
def test_issue_642_many_assignments_and_uses_of_a_name_are_read_in_linear_time(form):
    # Every use read all the assignments to the name again: 60 s and more on
    # an idle machine before; 2 to 5 s since, up to 14 s on a loaded one.
    start = time.process_time()
    assert audit_lines(FORMS_642[form](2000)) == []
    assert time.process_time() - start < 30


@pytest.mark.parametrize("use, rule", [(S642, "summary"), (E642, "eval")])
def test_issue_642_a_refused_name_is_refused_on_every_use(use, rule):
    # One reading answers every use, a refusal too.
    findings = guard.audit_body(guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"},
                                           ["x=1", use, 'x="$VALUE"', use, "x=2", use], 1), entries=())
    assert _lines_576(findings) == [2, 4, 6]


SUMMARY_642 = guard.Allowed(W_558, "VALUE", "r", sink="summary", after="ANCHOR")
OTHER_642 = guard.Allowed(W_558, "OTHER", "r", sink="summary")


@pytest.mark.parametrize("read, use, entries", [
    ("clean_summary", S642, (SUMMARY_642, OTHER_642)),
    ("constant_shell", E642, (AFTER_576, guard.Allowed(W_558, "OTHER", "r"))),
])
def test_issue_642_an_answer_read_once_names_its_entries_for_every_use(read, use, entries):
    # The entries met on the way to a name count for each use the one
    # reading answers (#576), at any depth, as for a print since #594.
    value, other = entries
    lines = [CHECK_558, 'y="$OTHER"', 'x="$VALUE$y"', use, use, use.replace("$x", "$y")]
    checker = _checker_574(lines, *entries)
    for name, k, used in (("x", 3, {value, other}), ("x", 4, {value, other}), ("y", 5, {other})):
        checker.used.clear()
        assert getattr(checker, read)(name, k)
        assert checker.used == used
    # An answer adds to the entries that applied before it, and drops none.
    checker.used.clear()
    checker.used.add(ENV_576)
    assert getattr(checker, read)("x", 4) and checker.used == {ENV_576, value, other}
    assert _run_576(lines, *entries) == ([], {value, other})
    # A refused answer read once uses no entry.
    findings, used = _run_576([CHECK_558, 'x="$VALUE$OTHER"', use, use], value)
    assert (_lines_576(findings), used) == ([3, 4], set())


def test_issue_642_an_answer_for_one_sink_is_none_for_another():
    # `md_code` makes a value safe in the summary, not in the log or as code;
    # the three readings of a name are kept apart. (`md_enc` has a local `x`.)
    lines = [*guard.SHELL_MD, 'cell=$(md_code "$VALUE")',
             *(use.replace("$x", "$cell") for use in (S642, P586, E642, S642))]
    findings = guard.audit_body(guard.Body(W_558, "Step", {"VALUE": "${{ inputs.value }}"}, lines, 1), entries=())
    at = len(guard.SHELL_MD)
    assert _lines_576(findings) == [at + 3, at + 4]


USES_642 = {"summary": S642, "eval": E642, "log": P586}
ENTRIES_642 = {"summary": (SUMMARY_642, OTHER_642), "eval": (AFTER_576, guard.Allowed(W_558, "OTHER", "r")),
               "log": (AFTER_576, guard.Allowed(W_558, "OTHER", "r"))}
CHAIN_642 = ["h=1", 'g="$h"', 'f="$g"', 'e="$f"', 'd="$e"', 'c="$d"', 'b="$c"', 'a="$b"']


@pytest.mark.parametrize("sink", sorted(USES_642))
@pytest.mark.parametrize("names, refused", [("ca", [10]), ("ac", [9])])
def test_issue_642_an_answer_read_once_is_one_for_its_depth_only(sink, names, refused):
    # `a` is built too deep to be read, `c` isn't: neither answer is the
    # other's, whichever is asked first, though the one for `a` reads `c`.
    lines = CHAIN_642 + [USES_642[sink].replace("$x", f"${name}") for name in names]
    assert _lines_576(_run_576(lines)[0]) == refused


@pytest.mark.parametrize("sink", sorted(USES_642))
def test_issue_642_an_answer_read_once_names_no_entry_of_another_name(sink):
    # The entry for `VALUE` applied on the way to `x`, which is refused: it
    # is no entry on the way to `z`, read while those of `x` are still noted.
    value, other = ENTRIES_642[sink]
    use = USES_642[sink]
    lines = [CHECK_558, 'y="$OTHER"', 'x="$VALUE$y$NOPE"', 'z="b$y"', use, use.replace("$x", "$z")]
    findings, used = _run_576(lines, value, other)
    assert (_lines_576(findings), used) == ([5], {other})
