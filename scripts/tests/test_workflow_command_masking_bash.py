"""The masking guard against bash on a generated corpus (#548).

The sibling module pins how the guard reads the forms somebody thought of.
This one asks bash: it generates bodies from a fixed seed (masking_corpus.py,
which states the oracle and what the corpus leaves out), and fails where bash
prints a value from a body the guard accepts and no known gap explains it.

A fix that closes a gap fails `test_a_gap_is_still_open` for it: remove the
entry from GAPS (or MESSAGES) in masking_corpus.py. From then on the corpus
holds the form closed. A fix that closes only some forms of an entry keeps the
entry and narrows its `pattern`.

A false accept reported here that is new is a bug of the guard, not of this
test: fix it, or file it and add an entry that names the issue. Don't pick
another seed. With other seeds, or against another version of the guard:

    python3 scripts/tests/masking_corpus.py --seed 1 --count 20000

Runtime, measured 2026-12-13 on 4 cores: 17 to 21 s for the module, with or
without coverage, 14 s of it the corpus. Cut COUNT if it outgrows 30 s.
bash is required: without it the tests fail, they don't skip.
"""

from __future__ import annotations

import os
import pathlib
import re
import subprocess
import sys
import types

import pytest

import masking_corpus as corpus

# The issue's number, not a seed chosen for its result.
SEED = 548
COUNT = 2000
REPORTED = 20


@pytest.fixture(scope="module")
def guard():
    return corpus.load_guard()


@pytest.fixture
def comparison(guard, tmp_path):
    return corpus.Comparison(guard, tmp_path)


@pytest.fixture(scope="module")
def report(guard, tmp_path_factory):
    return corpus.Comparison(guard, tmp_path_factory.mktemp("corpus")).run(corpus.corpus(SEED, COUNT))


# --- the corpus ------------------------------------------------------------


def test_no_generated_body_prints_a_value_the_guard_accepts(report):
    unexplained = "\n".join(f"{'with' if case.after else 'without'} the after entry: {case.text!r}"
                            for case in report.unexplained[:REPORTED])
    assert not report.unexplained, (
        f"bash prints the value from {len(report.unexplained)} bodies the guard accepts, and no entry of GAPS or "
        f"MESSAGES in masking_corpus.py explains it:\n{unexplained}")


def test_every_generated_body_ends(report):
    # A body that runs on would print later, or never: the grammar's fault.
    assert report.timed_out == []


def test_the_corpus_exercises_the_guard_and_bash(report):
    # Measured for #548: 821, 253 and 645. The floors leave a fix room to move
    # them, and an emptied or broken grammar none.
    counts = report.counts
    assert counts["accepted"] + counts["refused"] == COUNT
    assert counts["accepted, valid"] >= 500, counts
    assert counts["accepted, after"] >= 100, counts
    assert counts["refused, printed"] >= 400, counts


def test_the_corpus_is_the_same_in_every_process():
    program = "import masking_corpus as c; print(repr(c.corpus(%d, %d)))" % (SEED, COUNT)
    for seed in ("0", "1", "4711"):
        said = subprocess.run([sys.executable, "-c", program], cwd=pathlib.Path(corpus.__file__).parent, check=True,
                              env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True, text=True, timeout=60)
        assert said.stdout.strip() == repr(corpus.corpus(SEED, COUNT))


def test_the_corpus_names_no_path_outside_its_directory():
    allowed = {"/dev/null", "/dev/stdout", "/dev/stderr", "/dev/stdin", "/dev/fd/2", "/bin/echo", "/bin/cat",
               "/usr/bin/printf"}
    texts = [case.text for case in corpus.corpus(SEED, COUNT)]
    texts += [entry.example for entry in (*corpus.GAPS, *corpus.MESSAGES)]
    # A `/` inside `${...}` is an operator, not a path, and `=~` no home.
    texts = [re.sub(r"\$\{\w+[^}]*\}|=~", "", text) for text in texts]
    named = {name for text in texts for name in re.findall(r"~|\.\.|/[\w./-]*", text)}
    assert named <= allowed


# --- the known gaps --------------------------------------------------------


@pytest.mark.parametrize("gap", corpus.GAPS, ids=lambda gap: gap.name)
def test_a_gap_is_still_open(comparison, gap):
    closed = f"the gap {gap.name} is closed: remove its entry from GAPS in masking_corpus.py"
    assert comparison.prints(gap.example), f"bash prints nothing from {gap.example!r}"
    assert comparison.findings(gap.example, gap.after) == [], closed


@pytest.mark.parametrize("gap", corpus.GAPS, ids=lambda gap: gap.name)
def test_a_gap_s_rewrite_takes_away_the_form_and_nothing_else(comparison, gap):
    rewritten = gap.rewritten(gap.example)
    if gap.prints:
        assert not comparison.prints(rewritten)
    else:
        assert comparison.prints(rewritten)
        assert comparison.findings(rewritten, gap.after)


@pytest.mark.parametrize("gap", corpus.GAPS, ids=lambda gap: gap.name)
def test_a_false_accept_without_its_gap_is_reported(guard, tmp_path, gap):
    case = corpus.Case(gap.example, gap.after)
    others = [other for other in corpus.GAPS if other is not gap]
    assert corpus.Comparison(guard, tmp_path, gaps=others).run([case]).unexplained == [case]
    known = corpus.Comparison(guard, tmp_path).run([case])
    assert (known.unexplained, dict(known.excused)) == ([], {gap.name: 1})


@pytest.mark.parametrize("message", corpus.MESSAGES, ids=lambda message: message.name)
def test_a_message_that_names_a_value_is_a_gap_still_open(guard, comparison, tmp_path, message):
    closed = f"the gap {message.name} is closed: remove its entry from MESSAGES in masking_corpus.py"
    assert corpus.MARKER in corpus.output(message.example, tmp_path)
    assert comparison.findings(message.example) == [], closed
    case = corpus.Case(message.example)
    assert comparison.run([case]).unexplained == []
    others = [other for other in corpus.MESSAGES if other is not message]
    assert corpus.Comparison(guard, tmp_path, messages=others).run([case]).unexplained == [case]


READ_BACK = next(gap for gap in corpus.GAPS if gap.name == "doc-file-read-back")


@pytest.mark.parametrize("text", [
    'true | { echo "$VALUE"; } > h; cat h',
    'true | { echo "$VALUE"; } > h; tee < h',
    'true | { echo "$VALUE"; } > h; head h',
    'true | { echo "$VALUE"; } > h; cp h /dev/stderr',
    'true | { echo "$VALUE"; } > h; cat h >&2',
    'true | while true; do echo "$VALUE"; break; done > h; cat h',
    'true | { echo "$VALUE"; } > h; cat g h 2>/dev/null || cat h',
])
def test_a_file_read_back_is_excused_in_each_form_the_guard_names(comparison, text):
    # The guard's "Not covered": a file written and then printed (#517, #581).
    assert comparison.findings(text) == []
    assert comparison.excuse(corpus.Case(text)) == READ_BACK.name


@pytest.mark.parametrize("text", [
    'echo x > f; [ "$(head f)" = x ] && echo "$VALUE" | dd status=none of=/dev/stderr > g',
    'echo x > f; read -r l < f; [ "$l" = x ] && echo "$VALUE" | dd status=none of=/dev/stderr > g',
    'echo x > f; cat f | grep -q x && echo "$VALUE" | dd status=none of=/dev/stderr > g',
    'echo x > f; while read -r l; do echo "$VALUE" | dd status=none of=/dev/stderr > g; done <f',
    'echo x > f; [ "$(<f)" = x ] && echo "$VALUE" | dd status=none of=/dev/stderr > g',
    # A read that fails fails after the rewrite too (tenth review of #581).
    'cat f 2>/dev/null || echo "$VALUE" | dd status=none of=/dev/stderr > g',
    'echo x > f; chmod 000 f; cat f 2>/dev/null || echo "$VALUE" | dd status=none of=/dev/stderr > g',
    'mkdir f; head f 2>/dev/null || echo "$VALUE" | dd status=none of=/dev/stderr > g',
])
def test_a_file_read_back_doesnt_excuse_a_print_a_test_on_the_file_guards(comparison, text):
    # The rewrite keeps the file's other content: a condition on it holds,
    # and a print that never went through it stays (#581).
    assert comparison.excuse(corpus.Case(text)) is None


def test_the_gaps_are_told_by_their_names():
    names = [entry.name for entry in (*corpus.GAPS, *corpus.MESSAGES)]
    assert len(set(names)) == len(names)


# --- the oracle ------------------------------------------------------------


@pytest.mark.parametrize("text, printed", [
    ('echo "$VALUE"', True),
    ('echo "$VALUE" >&2', True),
    ('echo "$VALUE" > f', False),
    (f'{corpus.REFUSAL}\necho "$VALUE"', False),
    # A value printed after a message, or with a message's words, is a print.
    ('"$VALUE" || echo "$VALUE"', True),
    ('"$VALUE" || echo "$VALUE" >&2; a', True),
    ('echo "$VALUE: command not found"', True),
])
def test_the_oracle_tells_a_print(comparison, text, printed):
    assert comparison.prints(text) is printed


@pytest.mark.parametrize("refuses, unexplained", [("a a b", 0), ("none", 1)])
def test_a_gap_excuses_only_the_print_it_hides(tmp_path, refuses, unexplained):
    """Holding a gap's form is no excuse: the rewritten body must be refused."""
    reader = types.SimpleNamespace(
        Allowed=lambda *args, **kwargs: None, Body=lambda path, step, env, lines, start: lines,
        audit_body=lambda lines, *args: [{"message": refuses}] if refuses in "\n".join(lines) else [])
    gap = corpus.Gap("then", "", r"\bthen\b", "a")
    compared = corpus.Comparison(reader, tmp_path, gaps=[gap]).run([corpus.Case(': a then b\necho "$VALUE"')])
    assert len(compared.unexplained) == unexplained


def test_without_bash_the_comparison_fails(comparison, monkeypatch):
    def absent(*args, **kwargs):
        raise FileNotFoundError("bash")

    monkeypatch.setattr(corpus.subprocess, "Popen", absent)
    with pytest.raises(FileNotFoundError):
        comparison.run([corpus.Case("true")])
