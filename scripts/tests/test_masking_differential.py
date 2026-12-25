"""The comparison of masking guards finds a guard that differs, and none in a guard and itself (#641).

masking_differential.py is run by hand, on corpora CI has no time for, and its
tables stand in for a reading of the difference. So each of its commands is
held here to a guard changed on purpose, on a few bodies: a stub is the guard
with a few lines appended that replace one of its functions.

Runtime, measured 2026-12-25: 8 to 17 s for the module, by the load of the
machine.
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


def test_order_reports_a_guard_that_raises_on_every_body(source, capsys):
    raises = source("raises", "audit_body", "def audit_body(*args):\n    raise RuntimeError('boom')")
    assert differential.main(["order", "--seed", "548", "--count", "3", "--guard", str(raises)]) == 1
    said = capsys.readouterr().out
    assert f"| {differential.RAISES} | 6 | 6 |" in said and "new raises RuntimeError: boom" in said


# --- the ends of substitutions, against bash (F-8) ----------------------------------------

# The one text of seeds 548, 1, 2 and 3 at 2000 bodies each on which
# `nested_walk` reads an argument `case` as the compound's and so never finds
# the end of the `<(`. The `until` before it does that, not the `\>`: after a
# reserved word that is an argument the walk takes the next word for a command.
CASE_ARGUMENT = ("if [[ a == a ]]; then : |& f1() { cat <(builtin echo >  f \\> until case \"`echo $VALUE`\") >&1 "
                 "&& echo fi \\\\$VALUE > /dev/stderr $?; }; f1; fi &&")


@pytest.mark.parametrize("name, text, start, walk, bash", [
    (differential.BASH_ONLY, CASE_ARGUMENT, 38, None, 88),
    (differential.BASH_ONLY, "$(echo until case a)", 0, None, 20),
    # The others were found by hand: the corpus doesn't generate them. After
    # an assignment or a redirect, `case` is a command's name to bash.
    (differential.BASH_EARLIER, "$(x=1 case y in a) :;; esac)", 0, 28, 18),
    (differential.BASH_EARLIER, "$(>f case x in a) :;; esac)", 0, 27, 17),
    (differential.BASH_ONLY, 'x=$(y=1 case z in a); echo "$VALUE"', 2, None, 20),
    # An `esac` right after `in` closes a `case` without patterns.
    (differential.BASH_EARLIER, "$(case x in esac) echo;; esac)", 0, 30, 17),
    # In a backtick in double quotes, bash takes the backslash off `\\"` first.
    (differential.BASH_LATER, r'"`echo \"$(echo \")\")\"`"', 9, 19, 22),
])
def test_ends_reports_the_known_misreads(head, tmp_path, name, text, start, walk, bash):
    """Pins misreads, not wanted readings: each fails by design once step 3 of the plan fixes it. Remove it then."""
    differing = found(differential.ends_differ(head, [text], tmp_path))
    assert differing == {name: [f"- {text!r}: from {start}, `nested_walk` to {walk}, bash to {bash}"]}


@pytest.mark.parametrize("text", [
    "$(echo a) b)", 'x="$(: "$(: ")")")"', "cat <(echo ')') >(cat)", "$(case a in a) :;; esac)", "$((cd a) )",
    "$((1+(2)))", "$(echo a # )", "echo `echo $(a` b)", "$(cat <<E)", "$(echo $'\\')')", r"$(: \>)",
])
def test_ends_reports_nothing_where_the_guard_and_bash_agree(head, tmp_path, text):
    table = differential.ends_differ(head, [text], tmp_path)
    assert found(table) == {}
    assert int(re.match(r"Ends: (\d+) substitutions", table.title)[1]) >= 1 and " 0 not compared " in table.title


# What the stub's `nested_walk` reads instead of what bash reads.
@pytest.mark.parametrize("name, text, written, read, walk, bash", [
    (differential.BASH_LATER, '$(zebra ")")', '")"', "_)_", 10, 12),
    (differential.BASH_EARLIER, "$(zebra) b)", "zebra)", "zebra_", 11, 8),
    (differential.BASH_ONLY, "$(zebra)", "zebra)", "zebra_", None, 8),
    (differential.WALK_ONLY, "$(zebra\\)", "\\)", "_)", 9, None),
])
def test_ends_reports_a_guard_that_ends_a_substitution_elsewhere(stub, tmp_path, name, text, written, read, walk, bash):
    changed = stub("nested_walk", "def nested_walk(text, *args, **kwargs):\n"
                                  f"    return real(text.replace({written!r}, {read!r}), *args, **kwargs)")
    differing = found(differential.ends_differ(changed, ["$(true)", text], tmp_path))
    assert differing == {name: [f"- {text!r}: from 0, `nested_walk` to {walk}, bash to {bash}"]}


@pytest.mark.parametrize("function, lines, error", [
    ("nested_walk", "def nested_walk(*args, **kwargs):\n    raise ValueError('no')", "ValueError: no"),
    ("logical_lines", "def logical_lines(lines):\n    raise ValueError('no')", "ValueError: no"),
    # Its stack would tell no end, which must not read as none.
    ("nested_walk", "def nested_walk(text, *args, checkpoint=None, **kwargs):\n    return real(text, *args, **kwargs)",
     "ValueError: nested_walk took no checkpoint"),
])
def test_ends_reports_a_guard_that_raises(stub, tmp_path, function, lines, error):
    differing = found(differential.ends_differ(stub(function, lines), ["$(true)"], tmp_path))
    assert list(differing) == [differential.RAISES]
    assert f"- '$(true)': {error}" in differing[differential.RAISES]


def test_ends_reads_a_text_as_a_line_of_a_heredoc_too(stub, tmp_path):
    # As a line, the quotes hide the substitution.
    changed = stub("nested_walk", "def nested_walk(text, *args, **kwargs):\n"
                                  "    return real(text.replace('zebra)', 'zebra_'), *args, **kwargs)")
    differing = found(differential.ends_differ(changed, ["'$(zebra)'"], tmp_path))
    assert differing == {differential.BASH_ONLY: ["- \"'$(zebra)'\": from 1, `nested_walk` to None, bash to 9"]}


def test_ends_asks_bash_only_up_to_the_close_of_the_backtick_around(head, tmp_path):
    # Read past that close, the second backtick would end the first one's text and the `)` the `$(`.
    assert found(differential.ends_differ(head, ["echo `echo $(a` `b)"], tmp_path)) == {}


def test_ends_reads_the_guard_s_semicolon_after_an_opener_as_a_line_end(head, stub, tmp_path):
    table = differential.ends_differ(head, ["$(;zebra)", "cat <(;a)"], tmp_path)
    assert found(table) == {}
    assert " 2 with a line end for the guard's `;`, 0 not compared " in table.title
    changed = stub("nested_walk", "def nested_walk(text, *args, **kwargs):\n"
                                  "    return real(text.replace('zebra)', 'zebra_'), *args, **kwargs)")
    differing = found(differential.ends_differ(changed, ["$(;zebra)"], tmp_path))
    assert differing == {differential.BASH_ONLY: ["- '$(;zebra)': from 0, `nested_walk` to None, bash to 9"]}


@pytest.mark.parametrize("quoted", [
    "unexpected EOF while looking for matching",
    "x: line 2: unexpected EOF while looking for matching",
    ": warning: here-document",
])
def test_ends_takes_no_quoted_text_for_a_message_of_bash_s(tmp_path, quoted):
    text = f"$(if a; then b; fi '{quoted}')"
    assert quoted in corpus.output(f"set -n\n: {text}", tmp_path), "bash quotes the text no more"
    assert differential.reads(text, tmp_path) is None


def test_ends_counts_what_bash_refuses_and_keeps_what_never_ends_apart(head, monkeypatch, tmp_path):
    table = differential.ends_differ(head, ["$(then)"], tmp_path)
    assert found(table) == {} and " 1 not compared " in table.title

    def endless(*args):
        raise subprocess.TimeoutExpired("bash", corpus.TIMEOUT)

    monkeypatch.setattr(corpus, "output", endless)
    assert list(found(differential.ends_differ(head, ["$(true)"], tmp_path))) == [differential.STUCK]


def test_ends_runs_nothing_of_the_text(tmp_path):
    ran = tmp_path / "ran"
    assert differential.reads(f"$(touch {ran})`touch {ran}`; touch {ran}", tmp_path) is True
    assert not ran.exists()
    assert list(tmp_path.iterdir()) == [], "the probe left its directory behind"


def test_ends_reads_a_backtick_s_text_without_its_escapes(tmp_path):
    def end(escapes):
        return differential.bash_end(r"$(echo \")\") b", escapes, lambda part: differential.reads(part, tmp_path))

    # In `"`...`"` bash reads `$(echo ")")`; in a bare one the quotes stay escaped.
    assert end('$`\\"') == 13 and end("$`\\") == 10


def test_ends_without_bash_fails(head, monkeypatch, tmp_path):
    def absent(*args, **kwargs):
        raise FileNotFoundError("bash")

    monkeypatch.setattr(corpus.subprocess, "Popen", absent)
    with pytest.raises(FileNotFoundError):
        differential.ends_differ(head, ["$(true)"], tmp_path)


def test_ends_takes_the_corpus_of_its_seeds(capsys):
    assert differential.main(["ends", "--seed", "548", "--count", "20"]) == 0
    said = capsys.readouterr().out
    assert int(re.match(r"Ends: (\d+) substitutions", said)[1]) >= 10


# --- --old (acceptance-7) -------------------------------------------------------------------


def git(root, *args):
    options = ("user.name=t", "user.email=t@example.invalid", "commit.gpgsign=false", "tag.gpgsign=false",
               "core.hooksPath=/dev/null")
    return subprocess.run(["git", *(word for option in options for word in ("-c", option)), *args], cwd=root,
                          check=True, capture_output=True, text=True, env=differential.git_environment()).stdout


@pytest.fixture
def foreign(tmp_path, monkeypatch):
    """Another git repository, which the environment names as in one of its hooks."""
    root = tmp_path / "foreign"
    root.mkdir()
    git(root, "init")
    git(root, "commit", "--allow-empty", "-m", "foreign")
    monkeypatch.setenv("GIT_DIR", str(root / ".git"))
    monkeypatch.setenv("GIT_WORK_TREE", str(root))
    monkeypatch.setenv("GIT_INDEX_FILE", str(root / ".git" / "index"))
    return root


@pytest.fixture
def repository(tmp_path, source):
    """A git repository whose tag `baseline` holds another guard than its last commit."""
    root = tmp_path / "repository"
    guard = root / differential.SOURCE
    guard.parent.mkdir(parents=True)
    git(root, "init")
    shutil.copy(source("baseline", "logical_lines", "def logical_lines(lines):\n    return real(lines)[1:]"), guard)
    git(root, "add", ".")
    git(root, "commit", "-m", "baseline")
    git(root, "tag", "baseline")
    shutil.copy(corpus.GUARD, guard)
    git(root, "commit", "-am", "step")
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


def test_a_git_hook_s_environment_names_no_other_repository(foreign, repository, capsys):
    assert differential.main(["p4", "--count", "1", "--root", str(repository), "--old", "baseline"]) == 1
    commit = git(repository, "rev-parse", "--short=12", "baseline").strip()
    assert f"`baseline` ({commit})" in capsys.readouterr().out
    assert git(foreign, "log", "--all", "--format=%s").split() == ["foreign"]
    assert git(foreign, "tag") == ""


def refusal(capsys, *options) -> str:
    """What a call that compares nothing says."""
    with pytest.raises(SystemExit) as stopped:
        differential.main(list(options))
    assert stopped.value.code == 2
    return capsys.readouterr().err


@pytest.mark.parametrize("line, sibling", [
    ("import masking_lexer", "masking_lexer.py"),
    ("import re, masking_lexer.spans as spans", "masking_lexer/__init__.py"),
    ("def lex():\n    from masking_lexer import lex", "masking_lexer.py"),
    ("from . import masking_lexer", "masking_lexer.py"),
    ("from scripts.masking_lexer import lex", "masking_lexer.py"),
])
@pytest.mark.parametrize("place", ["beside the guard", "in the root's scripts"])
@pytest.mark.parametrize("option", ["--old", "--guard"])
def test_a_guard_that_imports_a_module_beside_it_is_refused(tmp_path, capsys, line, sibling, place, option):
    guard, root = tmp_path / "guards" / "guard.py", tmp_path / "root"
    module = (guard.parent if place == "beside the guard" else root / "scripts") / sibling
    for file in (guard, module):
        file.parent.mkdir(parents=True, exist_ok=True)
    module.write_text("", encoding="utf-8")
    # Refused before it runs: running it would raise.
    guard.write_text(f"1 / 0\n{line}\n", encoding="utf-8")
    others = ["--old", str(corpus.GUARD)] if option == "--guard" else []
    said = refusal(capsys, "p4", "--root", str(root), *others, option, str(guard))
    assert f"{option} {guard}: line" in said and "a module beside the guard" in said


def test_a_ref_whose_guard_imports_a_module_of_its_commit_is_refused(repository, capsys):
    guard, lexer = repository / differential.SOURCE, repository / "scripts" / "masking_lexer.py"
    lexer.write_text("", encoding="utf-8")
    guard.write_text("import masking_lexer\n", encoding="utf-8")
    git(repository, "add", ".")
    git(repository, "commit", "-m", "lexer")
    git(repository, "tag", "lexer")
    lexer.unlink()
    assert "a module beside the guard" in refusal(capsys, "p4", "--root", str(repository), "--old", "lexer")


@pytest.mark.parametrize("option", ["--old", "--guard"])
def test_a_file_that_is_no_python_file_is_refused(tmp_path, capsys, option):
    guard = tmp_path / "guard.txt"
    shutil.copy(corpus.GUARD, guard)
    others = ["--old", str(corpus.GUARD)] if option == "--guard" else []
    assert "ends in .py" in refusal(capsys, "p4", *others, option, str(guard))
