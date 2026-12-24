"""The comparison of two masking guards finds a guard that differs, and none in a guard and itself (#641).

masking_differential.py is run by hand, on corpora CI has no time for, and its
tables stand in for a reading of the difference. So each of its commands is
held here to a guard changed on purpose, on a few bodies: a stub is the guard
with a few lines appended that replace one of its functions.

Runtime, measured 2026-12-24: 8 to 9 s for the module on 4 cores, with or without
coverage.
bash and git are required: without them the tests fail, they don't skip.
"""

from __future__ import annotations

import pathlib
import re
import shutil
import subprocess

import pytest

import masking_corpus as corpus
import masking_differential as differential

# A file whose bodies use `ALLOWED` entries.
WORKFLOW = ".github/workflows/reusable-release-drafter.yml"
# Accepted with the `after` entry, whose check it holds, and refused without.
CHECKED = f'{corpus.REFUSAL}\necho "a $VALUE"'
PRINTED = 'echo "$VALUE"'
TO_FILE = 'echo "$VALUE" > f'


@pytest.fixture(scope="module")
def head():
    return differential.Version("head", corpus.load_guard())


@pytest.fixture
def source(tmp_path):
    """Writes the guard with `lines` appended, `real` naming the function they replace."""
    def write(name: str, function: str, lines: str) -> pathlib.Path:
        path = tmp_path / f"{name}.py"
        path.write_text(f"{corpus.GUARD.read_text(encoding='utf-8')}\n\nreal = {function}\n\n\n{lines}\n",
                        encoding="utf-8")
        return path

    return write


@pytest.fixture
def stub(source):
    def load(function: str, lines: str, name: str = "stub") -> differential.Version:
        return differential.Version(name, corpus.load_guard(source(name, function, lines), f"masking_guard_{name}"))

    return load


@pytest.fixture
def root(tmp_path):
    """A repository of one workflow, whose bodies are audited in a moment."""
    copy = tmp_path / "root" / WORKFLOW
    copy.parent.mkdir(parents=True)
    shutil.copy(differential.ROOT / WORKFLOW, copy)
    return tmp_path / "root"


def found(table, column=0):
    """The differences of one column, by the classes that hold any."""
    return {name: row[column] for name, row in table.found.items() if row[column]}


def audits(condition: str, result: str) -> str:
    """An `audit_body` with another result where `condition` holds of a body's `text`."""
    return ("def audit_body(body, siblings, entries, used):\n"
            "    text = '\\n'.join(body.lines)\n"
            f"    return {result} if {condition} else real(body, siblings, entries, used)")


REFUSED = "[finding(body.path, 7, body.step, 'refused by the stub')]"


# --- a guard and itself (acceptance-1) -----------------------------------------


@pytest.mark.parametrize("proof, options, compared", [
    ("p1", ("--seed", "548", "--count", "20"), r"on (\d+) texts"),
    ("p2", ("--seed", "548", "--count", "60"), r"(\d+) bodies"),
    ("p3", (), r"(\d+) bodies"),
    ("p4", ("--count", "400"), r"(\d+) heredoc openers"),
])
def test_a_guard_differs_in_nothing_from_itself(root, capsys, proof, options, compared):
    assert differential.main([proof, "--old", str(corpus.GUARD), "--root", str(root), *options]) == 0
    said = capsys.readouterr().out
    numbers = re.findall(r"^\| [^|]+ \| (\d+) \|$", said, re.MULTILINE)
    assert numbers and set(numbers) == {"0"}
    assert int(re.search(compared, said)[1]) >= 3, "nearly nothing was compared"


# --- P1 (acceptance-2) -----------------------------------------------------------


def test_p1_names_the_texts_a_changed_reader_differs_on(head, stub):
    changed = stub("dequoted", "def dequoted(text):\n    return real(text) + '!' * ('zebra' in text)")
    bodies = ["echo a", "echo b\necho zebra\necho c"]
    differing = found(differential.readers_differ([head], changed, bodies))
    assert "dequoted" in differing
    texts = [entry.splitlines()[0] for entry in differing["dequoted"]]
    assert texts == ["- 'echo zebra'"]
    assert "old: 'echo zebra'" in differing["dequoted"][0] and "new: 'echo zebra!'" in differing["dequoted"][0]


def test_p1_reads_the_bodies_of_substitutions(head, stub):
    changed = stub("is_comment", "def is_comment(text, slashes=False):\n"
                                 "    return text == 'zebra' or real(text, slashes)")
    differing = found(differential.readers_differ([head], changed, ['echo "$(echo "$(zebra)")"']))
    assert [entry.splitlines()[0] for entry in differing["is_comment"]] == ["- 'zebra'"]


def test_p1_reports_a_reader_that_raises_in_both_guards(stub):
    raises = stub("code_of", "def code_of(text):\n    raise ValueError('no')")
    assert "ValueError: no" in found(differential.readers_differ([raises], raises, ["a"]))["code_of"][0]


# --- P2 (acceptance-3, acceptance-4) -----------------------------------------------


def test_p2_shows_a_changed_finding_and_nothing_of_other_bodies(head, stub, tmp_path):
    changed = stub("audit_body", audits("'zebra' in text", REFUSED))
    table = differential.verdicts_differ([head], changed, [PRINTED, f"{PRINTED} zebra"], tmp_path)
    differing = found(table)
    assert list(differing) == [differential.FINDINGS]
    without, with_entry = differing[differential.FINDINGS]
    assert without.startswith("- without the after entry") and with_entry.startswith("- with the after entry")
    assert f"  old only: {corpus.STEP_FILE}:1: `VALUE` reaches a log line" in without
    assert f"  new only: {corpus.STEP_FILE}:7: refused by the stub" in without


def test_p2_compares_with_and_without_the_after_entry(head, stub, tmp_path):
    ignores = stub("audit_body", "def audit_body(body, siblings, entries, used):\n"
                                 "    return real(body, siblings, (), used)")
    differing = found(differential.verdicts_differ([head], ignores, [CHECKED], tmp_path))
    assert list(differing) == [differential.NEW_ONLY]
    (entry,) = differing[differential.NEW_ONLY]
    assert entry.startswith("- with the after entry")
    assert f"old uses: path={corpus.STEP_FILE!r}, name='VALUE', after={corpus.CHECK!r}" in entry
    assert "new uses: no entry" in entry


def test_p2_reports_entries_used_otherwise_under_the_same_findings(head, stub, tmp_path):
    forgets = stub("audit_body", "def audit_body(body, siblings, entries, used):\n"
                                 "    return real(body, siblings, entries, set())")
    differing = found(differential.verdicts_differ([head], forgets, [CHECKED], tmp_path))
    assert {name: len(texts) for name, texts in differing.items()} == {differential.ENTRIES: 1}


@pytest.mark.parametrize("raising_is_new", [True, False])
def test_p2_reports_a_reader_that_raises(head, stub, tmp_path, raising_is_new):
    raises = stub("logical_lines", "def logical_lines(lines):\n"
                                   "    return real(lines) if 'zebra' not in lines else {}['gone']")
    old, new = (head, raises) if raising_is_new else (raises, head)
    differing = found(differential.verdicts_differ([old], new, ["zebra", "true"], tmp_path))
    assert list(differing) == [differential.RAISES]
    assert len(differing[differential.RAISES]) == 2  # with and without the entry
    assert f"{'new' if raising_is_new else 'old'} raises KeyError: 'gone'" in differing[differential.RAISES][0]


def test_p2_tells_what_bash_prints_of_what_only_the_old_guard_refuses(head, stub, tmp_path):
    command, message = corpus.STATEMENTS["command-in-variable"], 'cd "$VALUE"'
    old = stub("audit_body", audits("True", REFUSED), "old")
    differing = found(differential.verdicts_differ([old], head, [command, message, TO_FILE], tmp_path))
    assert set(differing) == {differential.PRINTS, differential.SILENT}
    prints, silent = differing[differential.PRINTS], differing[differential.SILENT]
    assert [repr(command) in entry for entry in prints] == [True, True, False, False]
    assert "(known gap: doc-command-in-variable)" in prints[0] and "(known gap: doc-message)" in prints[2]
    assert len(silent) == 2 and all(repr(TO_FILE) in entry for entry in silent)


def test_p2_says_where_no_known_gap_explains_a_print(head, stub, tmp_path):
    accepts = stub("audit_body", audits("True", "[]"))
    differing = found(differential.verdicts_differ([head], accepts, [PRINTED], tmp_path))
    assert list(differing) == [differential.PRINTS]
    assert "(no known gap)" in differing[differential.PRINTS][0]


def test_p2_keeps_a_body_without_an_end_apart(head, monkeypatch, tmp_path):
    def endless(*args):
        raise subprocess.TimeoutExpired("bash", corpus.TIMEOUT)

    monkeypatch.setattr(corpus, "output", endless)
    assert differential.bash_says(head.guard, [corpus.Case("true")], tmp_path) == [(differential.NO_END, "")]


def test_p2_without_bash_fails(stub, head, monkeypatch, tmp_path):
    def absent(*args, **kwargs):
        raise FileNotFoundError("bash")

    old = stub("audit_body", audits("True", REFUSED), "old")
    monkeypatch.setattr(corpus.subprocess, "Popen", absent)
    with pytest.raises(FileNotFoundError):
        differential.verdicts_differ([old], head, [TO_FILE], tmp_path)


# --- P3 and P4 (acceptance-5) ---------------------------------------------------------


def test_p3_reports_a_body_that_uses_other_entries(head, stub, root):
    verdicts = differential.repository_verdicts(head.guard, root)
    path, line = next(key for key, verdict in verdicts.items() if verdict.used)
    forgets = stub("audit_body", "def audit_body(body, siblings, entries, used):\n"
                                 f"    kept = set() if body.first_line == {line} else used\n"
                                 "    return real(body, siblings, entries, kept)")
    differing = found(differential.repository_differs([forgets], head, root))
    assert list(differing) == [differential.ENTRIES]
    (entry,) = differing[differential.ENTRIES]
    assert entry.startswith(f"- {path}:{line}\n") and "old uses: no entry" in entry and "new uses: path=" in entry


def test_p3_reports_findings_and_stale_entries_of_the_new_guard(head, stub, root):
    refuses = stub("audit_body", audits("True", REFUSED))
    differing = found(differential.repository_differs([head], refuses, root))
    assert set(differing) == {differential.NEW_ONLY, "finding of the new guard's `audit`",
                              "stale entry of the new guard's `audit`"}


def test_the_grid_holds_enough_openers_and_the_same_ones_each_time():
    openers = differential.grid()
    assert len(set(openers)) == len(openers) >= 9360
    assert openers == differential.grid()


@pytest.mark.parametrize("field", differential.FIELDS)
def test_p4_reports_one_changed_field_of_one_opener(head, stub, field):
    openers = differential.grid()[::1000]
    changed = stub("logical_lines", "def logical_lines(lines):\n"
                                    "    units = real(lines)\n"
                                    f"    if '\\n'.join(lines) == {openers[3]!r}:\n"
                                    f"        units[1].{field} = 'other'\n"
                                    "    return units")
    differing = found(differential.openers_differ([head], changed, openers))
    assert list(differing) == [field]
    (entry,) = differing[field]
    assert entry.startswith(f"- {openers[3]!r}\n") and f"unit 1: {field} old " in entry and "new 'other'" in entry


def test_p4_reports_another_number_of_units(head, stub):
    changed = stub("logical_lines", "def logical_lines(lines):\n    return real(lines)[1:]")
    assert list(found(differential.openers_differ([head], changed, differential.grid()[:1]))) == [differential.UNITS]


# --- the order of reads (acceptance-6) ---------------------------------------------------


@pytest.mark.parametrize("key, differs", [
    ("body.lines[0]", True),  # two bodies share a first line
    ("(tuple(body.lines), entries)", False),
])
def test_order_reports_a_memo_that_leaks_between_bodies(stub, key, differs):
    memo = stub("audit_body", "MEMO = {}\n\n\n"
                              "def audit_body(body, siblings, entries, used):\n"
                              f"    key = {key}\n"
                              "    if key not in MEMO:\n"
                              "        MEMO[key] = real(body, siblings, entries, used)\n"
                              "    return MEMO[key]")
    table = differential.order_differs(memo, [f"true\n{PRINTED}", "true\ntrue"])
    assert (table.differences() > 0) is differs
    assert memo.guard.MEMO == {}, "the guard was run in this process, so no child began cold"


@pytest.mark.parametrize("first, second", [("true a", PRINTED), (PRINTED, "true a")])
def test_order_reads_each_body_after_each_other(stub, first, second):
    # `second` is read otherwise after `first`, not the other way round.
    leaks = stub("audit_body", "SEEN = []\n\n\n"
                               "def audit_body(body, siblings, entries, used):\n"
                               "    text = '\\n'.join(body.lines)\n"
                               "    SEEN.append(text)\n"
                               f"    late = text == {second!r} and {first!r} in SEEN\n"
                               f"    return {REFUSED} if late else real(body, siblings, entries, used)")
    table = differential.order_differs(leaks, [first, second])
    assert table.differences() > 0


def test_order_reports_nothing_for_the_guard(capsys):
    assert differential.main(["order", "--seed", "548", "--count", "40"]) == 0
    assert "| 0 | 0 |" in capsys.readouterr().out


# --- --old (acceptance-7) -------------------------------------------------------------------


@pytest.fixture
def repository(tmp_path, source):
    """A git repository whose tag `baseline` holds another guard than its last commit."""
    root = tmp_path / "repository"
    guard = root / differential.SOURCE
    guard.parent.mkdir(parents=True)

    def git(*args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "commit.gpgsign=false",
                        "-c", "tag.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                       cwd=root, check=True, capture_output=True)

    git("init")
    shutil.copy(source("baseline", "logical_lines", "def logical_lines(lines):\n    return real(lines)[1:]"), guard)
    git("add", ".")
    git("commit", "-m", "baseline")
    git("tag", "baseline")
    shutil.copy(corpus.GUARD, guard)
    git("commit", "-am", "step")
    return root


def test_old_takes_a_ref_and_a_path_in_one_run(repository, capsys):
    options = ["p4", "--count", "20", "--root", str(repository)]
    assert differential.main([*options, "--old", "baseline", "--old", str(corpus.GUARD)]) == 1
    said = capsys.readouterr().out
    assert re.search(rf"^\| Difference \| `baseline` \([0-9a-f]{{12}}\) \| `{re.escape(str(corpus.GUARD))}` \|$", said,
                     re.MULTILINE)
    row = re.search(rf"^\| {differential.UNITS} \| (\d+) \| (\d+) \|$", said, re.MULTILINE)
    assert int(row[1]) >= 20 and int(row[2]) == 0
    assert differential.main([*options, "--old", "HEAD"]) == 0


@pytest.mark.parametrize("given", ["no-such-ref", "--all"])
def test_old_refuses_what_is_neither(repository, capsys, given):
    with pytest.raises(SystemExit) as stopped:
        differential.main(["p4", "--root", str(repository), f"--old={given}"])
    assert stopped.value.code == 2
    assert "names no file and no commit" in capsys.readouterr().err
