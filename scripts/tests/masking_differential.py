"""Versions of the masking guard, compared with each other or one with bash (#641).

For the migration of scripts/workflow_command_masking.py to one shared lexer
(project/plans/masking-guard-shared-lexer.md): every step compares its guard
with a baseline pinned by commit and with the previous step's guard, and puts
the tables printed here in its pull request. Run by hand:

    python3 scripts/tests/masking_differential.py p1 --old <git ref or path>
    python3 scripts/tests/masking_differential.py p2 --old <baseline> --old <previous step>
    python3 scripts/tests/masking_differential.py p3 --old <git ref or path>
    python3 scripts/tests/masking_differential.py p4 --old <git ref or path>
    python3 scripts/tests/masking_differential.py order
    python3 scripts/tests/masking_differential.py ends

p1     what each boundary reader (READERS) returns, on every unique text of
       the corpus and of this repository's bodies: lines, units of every
       reading, bodies of every substitution
p2     findings and used `ALLOWED` entries of every corpus body, with and
       without the `after` entry; bash judges a body only the old guard refuses
p3     findings and used entries of this repository's own bodies, and what
       `audit` reports for the repository
p4     what `logical_lines` reports for a grid of heredoc openers (`grid`)
       under every reading
order  each corpus body audited after others in one process, against the same
       body audited in a process of its own: a guard whose verdict depends on
       what it read before (#645) differs. One guard, no `--old`.
ends   where `nested_walk` and where bash end each substitution `nested_walk`
       opens, on every unique text of the corpus. One guard, no `--old`.

The exit status is 0 without a difference, 1 with one, 2 for a wrong call. A
guard under test that raises is a difference, whatever the old one does.

The corpus, bash as the oracle and what neither covers are masking_corpus.py's.
Repository bodies never go to bash: they would run what they say. p1 calls the
readers on texts, not with every argument their callers pass; a step that
moves a reader called otherwise adds that call to READERS.

A guard is one file here: `--old` takes no module beside it from the commit,
and both guards would import the same one, so a guard whose `import` names a
module next to it, or in scripts/, is refused. An import by a name built at run
time (importlib) isn't seen.

bash reports no offsets, so `ends` asks it with `set -n`, which reads and runs
nothing (`reads`): the end is the first closer up to which bash reads the
substitution, taken out of its text, as complete. So it sees neither a
substitution `nested_walk` doesn't open, nor one it opens where bash reads
text, nor an end in a text bash refuses for its syntax; those last are counted.
A `;` right after a `$(`, `<(` or `>(` is no refusal: it's the guard's, for the
line end of the body, and bash is given that line end.

fork is required (no Windows), and bash for p2 and ends.
"""

from __future__ import annotations

import argparse
import ast
import collections
import concurrent.futures
import dataclasses
import itertools
import multiprocessing
import os
import pathlib
import pickle
import random
import re
import subprocess
import sys
import tempfile
from collections.abc import Callable, Iterable, Iterator, Sequence
from contextvars import Context
from dataclasses import dataclass
from types import ModuleType

import masking_corpus as corpus

ROOT = corpus.GUARD.parents[1]
SOURCE = corpus.GUARD.relative_to(ROOT).as_posix()
GUARDS = corpus.GUARD.parent
# The seeds of #640's review.
SEEDS = (548, 5501, 5502, 5731, 5901)
COUNT = 20000
# `order` audits every body in a process of its own, and twice more in a row.
ORDER_COUNT = 2000
SHUFFLE = 641


@dataclass(frozen=True)
class Version:
    """A guard, and what the tables call it."""

    label: str
    guard: ModuleType


@dataclass(frozen=True)
class Raised:
    """What a guard raised instead of an answer."""

    error: str


@dataclass(frozen=True)
class Verdict:
    """A guard's findings on a body as (path, line, message), and the entries it used, both in an order of their own."""

    findings: tuple[tuple[str, int, str], ...]
    used: tuple


def plain(value: object) -> object:
    """A reader's answer without the classes of its guard's module, which no other version's equal."""
    if isinstance(value, re.Match):
        return "match", value.regs, value.group()
    if dataclasses.is_dataclass(value):
        return type(value).__name__, *((f.name, plain(getattr(value, f.name))) for f in dataclasses.fields(value))
    if isinstance(value, (list, tuple, Iterator)):
        return tuple(plain(item) for item in value)
    return value


def answer(read: Callable[..., object], *args: object) -> object:
    try:
        return plain(read(*args))
    except Exception as error:  # whatever it is, the guard gave no answer
        return Raised(f"{type(error).__name__}: {error}")


class Table:
    """The differences of one proof by class, one column per old guard."""

    def __init__(self, title: str, columns: Sequence[str], classes: Iterable[str]) -> None:
        self.title = title
        self.columns = list(columns)
        self.found: dict[str, list[list[str]]] = {name: [[] for _ in columns] for name in classes}

    def add(self, column: int, name: str, text: str) -> None:
        self.found.setdefault(name, [[] for _ in self.columns])[column].append(text)

    def differences(self) -> int:
        return sum(len(texts) for row in self.found.values() for texts in row)

    def __str__(self) -> str:
        lines = [self.title, "", f"| Difference | {' | '.join(self.columns)} |", "|---|" + "---:|" * len(self.columns)]
        lines += [f"| {name} | {' | '.join(str(len(texts)) for texts in row)} |" for name, row in self.found.items()]
        for name, row in self.found.items():
            for column, texts in zip(self.columns, row):
                if texts:
                    lines += ["", f"{name}, {column}:", *texts]
        return "\n".join(lines)


# --- processes ---------------------------------------------------------------

# What the forked workers of `spread` call, and on what: neither is pickled.
_job: tuple[Callable, Sequence] | None = None


def _run(index: int) -> object:
    assert _job is not None
    return _job[0](_job[1][index])


def spread(read: Callable, items: Sequence) -> list:
    """`read(item)` for each item, in order, on every core."""
    global _job
    _job = read, items
    try:
        with multiprocessing.get_context("fork").Pool(corpus.WORKERS) as pool:
            return pool.map(_run, range(len(items)), chunksize=max(1, min(200, len(items) // (corpus.WORKERS * 8))))
    finally:
        _job = None


def apart(read: Callable, item: object) -> object:
    """`read(item)` in a forked child: what the guard remembers of it ends with the child."""
    ours, theirs = os.pipe()
    child = os.fork()
    if child == 0:
        try:
            with os.fdopen(theirs, "wb") as pipe:
                pickle.dump(read(item), pipe)
        finally:
            os._exit(0)
    os.close(theirs)
    try:
        with os.fdopen(ours, "rb") as pipe:
            return pickle.load(pipe)
    finally:
        os.waitpid(child, 0)


# --- P1: reader against reader -------------------------------------------------

# What a line before may have left open.
STACKS = ((), ('"',), ("(",), ("`",), ("((",), ("s[",))


def starts(pattern: str, text: str) -> list[int]:
    return [match.start() for match in re.finditer(pattern, text)]


def ends(pattern: str, text: str) -> list[int]:
    return [match.end() for match in re.finditer(pattern, text)]


def _nested_walk(g: ModuleType, t: str) -> list:
    out: list = []
    for stack in STACKS:
        escaped: list[int] = []
        spaces: list[int] = []
        marked = t if stack else g.OTHER_SPACE.sub(g.OTHER_SPACE_MARK, t)
        out += [g.nested_walk(t, stack), g.nested_walk(t, stack, counted=g.BACKTICK_CONTEXTS),
                g.nested_walk(marked, stack, escaped=escaped, spaces=spaces), escaped, spaces]
    return out + [g.nested_walk(t, (), at) for at in starts("<<", t)]


def _walk_prefix(g: ModuleType, t: str) -> list:
    walks = g.arithmetic_walk, g.nested_walk, g.nested_arithmetic_walk, g.nested_quote_walk
    return [g.walk_prefix(walk, t, at, stack) for walk in walks for stack in STACKS for at in starts("<<", t)]


def _stray_at(g: ModuleType, t: str) -> list:
    """Under each of its dialects but STRAY_TIGHT, which reads joined lines: `_body_readings` takes it."""
    def read(*flags: str) -> list[bool]:
        for flag in flags:
            getattr(g, flag).set(True)
        return [g.stray_at(t, at, stack) for stack in STACKS for at in starts("<<", t)]

    return [Context().run(read, *flags) for flags in ((), ("STRAY_EXTENDED",), ("STRAY_EXTENDED", "STRAY_NESTED"))]


def _double_quoted(g: ModuleType, t: str) -> list:
    out: list = []
    for at in ends('"', t):
        word: list[str] = []
        out.append((g._double_quoted(t, at, word), word))
    return out


def _read_command_words(g: ModuleType, t: str) -> object:
    found = g.Bindings()
    found.read_command_words(t)
    return found


def _read_words(g: ModuleType, t: str) -> object:
    found = g.Bindings()
    found.read_words(g.shell_words(t))
    return found


# The functions the plan's inventory names, by name, each called on one text
# as its callers call it. A regex the inventory names is read through them.
READERS: dict[str, Callable[[ModuleType, str], object]] = {
    # quote, comment, substitution and heredoc ends
    "_unquoted": lambda g, t: [g._unquoted(t, fill, ticks) for fill in (" ", "x") for ticks in (False, True)],
    "opens_substitution": lambda g, t: g.opens_substitution(t),
    "delimiter_faults": lambda g, t: g.delimiter_faults(t),
    "stray_at": _stray_at,
    "_stray_marks": lambda g, t: g._stray_marks(t),
    "open_at_end": lambda g, t: g.open_at_end(t),
    "context_walk": lambda g, t: [g.context_walk(t, stack) for stack in STACKS],
    "context_scan": lambda g, t: [g.context_scan(t, stack) for stack in STACKS],
    "open_contexts": lambda g, t: [g.open_contexts(t, stack) for stack in STACKS],
    "arithmetic_walk": lambda g, t: [g.arithmetic_walk(t, stack) for stack in STACKS],
    "walk_prefix": _walk_prefix,
    "nested_walk": _nested_walk,
    "nested_arithmetic_walk": lambda g, t: [g.nested_arithmetic_walk(t, stack) for stack in STACKS],
    "nested_quote_walk": lambda g, t: [g.nested_quote_walk(t, stack) for stack in STACKS],
    "ansi_escapes_blanked": lambda g, t: g.ansi_escapes_blanked(t),
    "_backticks": lambda g, t: g._backticks(t),
    "backtick_closes": lambda g, t: [g.backtick_closes(t, at) for at in [0, *ends("<<|`", t)]],
    "continues_line": lambda g, t: g.continues_line(t),
    "real_heredoc": lambda g, t: [g.real_heredoc(t, stack) for stack in STACKS],
    "substitutions": lambda g, t: [g.substitutions(t, heredoc) for heredoc in (False, True)],
    "process_substitutions": lambda g, t: g.process_substitutions(t),
    "_skip_balanced": lambda g, t: [g._skip_balanced(t, at, t[at - 1], {"(": ")", "{": "}", "[": "]"}[t[at - 1]])
                                    for at in ends(r"[$<>]\(|\$[{\[]", t)],
    "_backtick_end": lambda g, t: [g._backtick_end(t, at) for at in starts("`", t)],
    "_brace_end": lambda g, t: [g._brace_end(t, at) for at in starts(r"\$\{", t)],
    "_expansion_end": lambda g, t: [g._expansion_end(t, at) for at in starts(r"\$", t)],
    "expansions": lambda g, t: [g.expansions(t, g.SHELL_MASKED, heredoc, 0, len(t), {}) for heredoc in (False, True)],
    "shell_refs": lambda g, t: [g.shell_refs(t, heredoc=heredoc) for heredoc in (False, True)],
    "_outside_single_quotes": lambda g, t: g.Checker._outside_single_quotes(t),
    "quote_in_expansion_pattern": lambda g, t: g.quote_in_expansion_pattern(t),
    "_flat_quote_in_pattern": lambda g, t: [g._flat_quote_in_pattern(t, *ansi)
                                            for ansi in ((True, True), (False, False), (False, True))],
    "_nested_quote_in_pattern": lambda g, t: g._nested_quote_in_pattern(t),
    "_print_word": lambda g, t: [g._print_word(t, at) for at in [0, *ends(r"\b(?:echo|printf)\b", t)]],
    "_double_quoted": _double_quoted,
    "word_value": lambda g, t: [g.word_value(word) for word in g.shell_words(t)],
    "_ansi_close": lambda g, t: [g._ansi_close(t[at:]) for at in ends(r"\$'", t)],
    "code_of": lambda g, t: g.code_of(t),
    "is_comment": lambda g, t: [g.is_comment(t, slashes) for slashes in (False, True)],
    "dequoted": lambda g, t: g.dequoted(t),
    # command words
    "command_word": lambda g, t: g.command_word(t, g.unquoted(t)),
    "names_tee_or_cat": lambda g, t: g.names_tee_or_cat(t),
    "pipes_to_log": lambda g, t: [g.pipes_to_log(t, ticks) for ticks in (False, True)],
    "print_words": lambda g, t: [g.print_words(t, assigning=assigning) for assigning in (False, True)],
    "reserved_words": lambda g, t: g.reserved_words(g.unquoted(t, "x"), 0, len(t)),
    "segment_role": lambda g, t: g.segment_role(g.unquoted(t)),
    "piped_openers": lambda g, t: g.piped_openers(g.unquoted(t), 0, len(t)),
    "pipes_into_compound": lambda g, t: [g.pipes_into_compound(t, ticks) for ticks in (False, True)],
    "cat_stages": lambda g, t: g.cat_stages(t, g.unquoted(t), 0, len(t)),
    "statement_head": lambda g, t: g.Checker.statement_head(t),
    "read_words": _read_words,
    "read_command_words": _read_command_words,
    "statement_codes": lambda g, t: g.statement_codes(t),
    "runs_eval": lambda g, t: g.runs_eval(g.Logical(0, t, "sh")),
    "placed_targets": lambda g, t: g.placed_targets(t),
    "closer_fed": lambda g, t: g.closer_fed(t),
    "check_text": lambda g, t: g.check_text(g.Logical(0, t, "sh")),
    # redirect targets
    "destination": lambda g, t: [g.destination(t, ticks, extended) for ticks in (False, True)
                                 for extended in (False, True)],
    "writes_summary": lambda g, t: [g.writes_summary(t, ticks, numbered) for ticks in (False, True)
                                    for numbered in (False, True)],
    "redirects_to_std_stream": lambda g, t: g.redirects_to_std_stream(t),
    "stderr_to_stdout": lambda g, t: g.stderr_to_stdout(t, len(t)),
    "without_redirects": lambda g, t: g.without_redirects(g.shell_words(t)),
    "fd_variables_blanked": lambda g, t: g.fd_variables_blanked(t, g.unquoted(t)),
    "closer_streams": lambda g, t: [g.closer_streams(t, ticks, extended) for ticks in (False, True)
                                    for extended in (False, True)],
    "heredoc_reading": lambda g, t: [g.heredoc_reading(t, match, extended) for match in g.HEREDOC.finditer(t)
                                     for extended in (False, True)],
}


def _readings(g: ModuleType, t: str) -> list:
    return g.body_readings(t.split("\n"))


# Those that read a whole body: its lines, or the units of every reading of it.
BODY_READERS: dict[str, Callable[[ModuleType, str], object]] = {
    "logical_lines": _readings,
    "substitution_bodies": lambda g, t: sorted(texts_of(g, t)),
    "heredoc_substitution_runs": lambda g, t: [g.heredoc_substitution_runs(units) for units in _readings(g, t)],
    "_reads_on_open": lambda g, t: [g._reads_on_open(units, k, code) for units in _readings(g, t)
                                    for k, unit in enumerate(units) if unit.lang == "sh"
                                    for code in (g.code_of, str)],
}


def texts_of(guard: ModuleType, body: str) -> set[str]:
    """A body's lines, the units of its every reading and the bodies of every substitution in them."""
    texts = {*body.split("\n"), *(unit.text for units in _readings(guard, body) for unit in units)}
    return texts | {inner for text in texts for heredoc in (False, True)
                    for inner in guard.substitution_bodies(text, heredoc)}


ANY = "bodies and texts on which any reader differs"


def readers_differ(olds: Sequence[Version], new: Version, bodies: Sequence[str]) -> Table:
    def texts(body: str) -> set[str]:
        found = set(body.split("\n"))
        for version in (*olds, new):
            try:
                found |= texts_of(version.guard, body)
            except Exception:  # told by BODY_READERS below, on the same body
                continue
        return found

    def compare(item: tuple[bool, str]) -> list[tuple[int, str, str]]:
        whole, text = item
        out = []
        for name, read in (BODY_READERS if whole else READERS).items():
            after = answer(read, new.guard, text)
            for column, old in enumerate(olds):
                before = answer(read, old.guard, text)
                if before != after or isinstance(after, Raised):
                    out.append((column, name, f"- {text!r}\n  old: {before!r}\n  new: {after!r}"))
        return out

    # The order of a set of strings changes from one process to the next.
    unique = sorted(set().union(*spread(texts, bodies)))
    items = [(True, body) for body in bodies] + [(False, text) for text in unique]
    table = Table(f"P1: {len(BODY_READERS)} readers on {len(bodies)} bodies, {len(READERS)} on {len(unique)} texts; "
                  f"{new.label} against", [old.label for old in olds], [ANY])
    for (_, text), found in zip(items, spread(compare, items)):
        for column in sorted({column for column, _, _ in found}):
            names = [name for at, name, _ in found if at == column]
            table.add(column, ANY, f"- {text!r}: {', '.join(names)}")
        for column, name, answers in found:
            table.add(column, name, answers)
    return table


# --- P2: verdict against verdict ---------------------------------------------------

PRINTS = "refused only by the old guard, bash prints the value"
SILENT = "refused only by the old guard, bash prints nothing"
NO_END = f"refused only by the old guard, no end within {corpus.TIMEOUT} s"
NEW_ONLY = "refused only by the new guard"
FINDINGS = "refused by both, findings differ"
ENTRIES = "only the used entries differ"
RAISES = "a guard raises"


def verdict(findings: Iterable[dict], used: Iterable) -> Verdict:
    return Verdict(tuple(sorted((f["path"], f["line"], f["message"]) for f in findings)),
                   tuple(sorted((plain(entry) for entry in used), key=repr)))


def judged(guard: ModuleType, case: corpus.Case) -> Verdict | Raised:
    # The directory is bash's, which this doesn't ask.
    comparison = corpus.Comparison(guard, pathlib.Path())
    try:
        return verdict(*comparison.audit(case.text, case.after))
    except Exception as error:
        return Raised(f"{type(error).__name__}: {error}")


def differs_as(old: Verdict | Raised, new: Verdict | Raised) -> str | None:
    """The class of a difference; None where there is none."""
    if isinstance(old, Raised) or isinstance(new, Raised):
        return RAISES
    if old == new:
        return None
    if old.findings == new.findings:
        return ENTRIES
    if old.findings and new.findings:
        return FINDINGS
    return NEW_ONLY if new.findings else PRINTS


def entry_shown(entry: tuple) -> str:
    return ", ".join(f"{name}={value!r}" for name, value in entry[1:] if value and name != "reason")


def difference(old: Verdict | Raised, new: Verdict | Raised) -> str:
    """What each side has that the other doesn't, and the entries each used."""
    lines = []
    for side, mine, other in (("old", old, new), ("new", new, old)):
        if isinstance(mine, Raised):
            lines.append(f"  {side} raises {mine.error}")
            continue
        theirs = collections.Counter(() if isinstance(other, Raised) else other.findings)
        for path, line, message in (collections.Counter(mine.findings) - theirs).elements():
            lines.append(f"  {side} only: {path}:{line}: {message}")
        lines.append(f"  {side} uses: {'; '.join(entry_shown(entry) for entry in mine.used) or 'no entry'}")
    return "\n".join(lines)


def case_shown(case: corpus.Case) -> str:
    return f"- {'with' if case.after else 'without'} the after entry: {case.text!r}"


def both_ways(bodies: Iterable[str]) -> list[corpus.Case]:
    return [corpus.Case(body, after) for body in bodies for after in (False, True)]


def verdicts_differ(olds: Sequence[Version], new: Version, bodies: Sequence[str], root: pathlib.Path) -> Table:
    """`root` is where bash runs the bodies only an old guard refuses."""
    def compare(case: corpus.Case) -> list[tuple[int, str, str]]:
        after = judged(new.guard, case)
        found = ((column, before, differs_as(before, after))
                 for column, before in enumerate(judged(old.guard, case) for old in olds))
        return [(column, name, difference(before, after)) for column, before, name in found if name]

    cases = both_ways(bodies)
    table = Table(f"P2: {len(bodies)} bodies, each with and without the `after` entry; {new.label} against",
                  [old.label for old in olds], (PRINTS, SILENT, NO_END, NEW_ONLY, FINDINGS, ENTRIES, RAISES))
    found = [(case, *one) for case, several in zip(cases, spread(compare, cases)) for one in several]
    asked = list(dict.fromkeys(case for case, _, name, _ in found if name == PRINTS))
    says = dict(zip(asked, bash_says(new.guard, asked, root)))
    for case, column, name, text in found:
        name, note = says[case] if name == PRINTS else (name, "")
        table.add(column, name, f"{case_shown(case)}{note}\n{text}")
    return table


def bash_says(guard: ModuleType, cases: Sequence[corpus.Case], root: pathlib.Path) -> list[tuple[str, str]]:
    """The class of each body, and the known gap that explains why `guard` accepts one that prints."""
    comparison = corpus.Comparison(guard, root)
    out = []
    with concurrent.futures.ThreadPoolExecutor(corpus.WORKERS) as pool:
        outputs = [pool.submit(corpus.output, case.text, root) for case in cases]
        for case, future in zip(cases, outputs):
            try:
                said = future.result()
            except subprocess.TimeoutExpired:
                out.append((NO_END, ""))
                continue
            if corpus.MARKER not in said:
                out.append((SILENT, ""))
                continue
            gap = comparison.excuse(case) if comparison.printed(said) else "doc-message"
            out.append((PRINTS, f" (known gap: {gap})" if gap else " (no known gap)"))
    return out


# --- P3: this repository -------------------------------------------------------------


def repository_bodies(guard: ModuleType, root: pathlib.Path) -> list[list]:
    """The bodies the guard audits, file by file: a body is read with its siblings."""
    return [guard.bodies_of(root, path) for path in guard.candidate_files(root)]


def repository_verdicts(guard: ModuleType, root: pathlib.Path) -> dict[tuple[str, int], Verdict | Raised]:
    out: dict[tuple[str, int], Verdict | Raised] = {}
    for bodies in repository_bodies(guard, root):
        for body in bodies:
            used: set = set()
            try:
                out[body.path, body.first_line] = verdict(guard.audit_body(body, bodies, guard.ALLOWED, used), used)
            except Exception as error:
                out[body.path, body.first_line] = Raised(f"{type(error).__name__}: {error}")
    return out


def repository_differs(olds: Sequence[Version], new: Version, root: pathlib.Path) -> Table:
    *before, after = spread(lambda version: repository_verdicts(version.guard, root), [*olds, new])
    old_only = "refused only by the old guard"  # not asked of bash
    reported = "finding of the new guard's `audit`"
    unused = "stale entry of the new guard's `audit`"
    table = Table(f"P3: {len(after)} bodies of the repository; {new.label} against", [old.label for old in olds],
                  (old_only, NEW_ONLY, FINDINGS, ENTRIES, RAISES, reported, unused))
    absent = Raised("nothing: it reads no such body")
    # The same in each column: the plan asks for no finding and no stale entry.
    # What `audit` raises on a body, `after` holds already.
    findings, stale = ([], []) if any(isinstance(one, Raised) for one in after.values()) else new.guard.audit(root)
    for column, verdicts in enumerate(before):
        for key in sorted({*verdicts, *after}):
            old, now = verdicts.get(key, absent), after.get(key, absent)
            if name := differs_as(old, now):
                table.add(column, old_only if name == PRINTS else name, f"- {key[0]}:{key[1]}\n{difference(old, now)}")
        for f in findings:
            table.add(column, reported, f"- {f['path']}:{f['line']}: {f['message']}")
        for entry in stale:
            table.add(column, unused, f"- {entry_shown(plain(entry))}")
    return table


# --- P4: heredoc openers -----------------------------------------------------------------

UNITS = "readings or units, their number"
FIELDS = ("lang", "dest", "origin", "expands", "piped", "fd_logged", "summary")
COMMANDS = ("cat", "tee f", "bash -s", "python", "python3", "python3.12 -", "/usr/bin/python3 -u", "env python3",
            "pypy3", "node", "node --input-type=module -", "deno run -", "bun run -")
OPENERS = ("<<EOF", "<< EOF", "<<'EOF'", "<< 'EOF'", '<<"EOF"', "<<\\EOF", "<<-EOF", "<<- EOF", "<<-'EOF'", '<<-"EOF"',
           "<<-\\EOF", '<<E"OF"')
REDIRECTS = ("", "> f", "> /dev/null", ">&2", '>> "$GITHUB_OUTPUT"', '> "$GITHUB_ENV"', '2>> "$GITHUB_OUTPUT"',
             '>> "$GITHUB_STEP_SUMMARY"', '>> "$GITHUB_STEP_SUMMARY" 2>> "$GITHUB_OUTPUT"', "| cat",
             '| tee -a "$GITHUB_OUTPUT"', "2>&1 | tee f")
# The opener's line, and the line after the heredoc that closes what it opens.
POSITIONS = (("{c} {h} {r}", ""), ("{c} {r} {h}", ""), ("{h} {c} {r}", ""), ("x=$({c} {h} {r}", ")"),
             ("{{ {c} {h}", "}} {r}"), ("true && {c} {h} {r}", ""), ("echo 'a <<B'; {c} {h} {r}", ""),
             ("{c} \\\n  {h} {r}", ""))


def grid() -> list[str]:
    """A body for each heredoc opener: command by delimiter by redirect by position, the same ones on every run.

    A tab stands before the first `EOF`, so `<<-` ends there and `<<` doesn't.
    """
    out = []
    for c, h, r, (line, close) in itertools.product(COMMANDS, OPENERS, REDIRECTS, POSITIONS):
        lines = [line.format(c=c, h=h, r=r), "a $x", "\tEOF", "EOF", close.format(r=r), "echo b"]
        out.append("\n".join(text.rstrip(" ") for text in lines if text))
    return out


def openers_differ(olds: Sequence[Version], new: Version, bodies: Sequence[str]) -> Table:
    def units(version: Version, body: str) -> object:
        """Per reading and unit, the values of FIELDS."""
        return answer(lambda: [[[getattr(unit, name) for name in FIELDS] for unit in reading]
                               for reading in _readings(version.guard, body)])

    def compare(body: str) -> list[tuple[int, list[str], str]]:
        after = units(new, body)
        out = []
        for column, old in enumerate(olds):
            before = units(old, body)
            if isinstance(before, Raised) or isinstance(after, Raised):
                out.append((column, [RAISES], f"- {body!r}\n  old: {before!r}\n  new: {after!r}"))
            elif before != after:
                names, lines = fields_differ(before, after)
                out.append((column, names, "\n".join([f"- {body!r}", *lines])))
        return out

    table = Table(f"P4: {len(bodies)} heredoc openers of {len(grid())}; {new.label} against",
                  [old.label for old in olds], (*FIELDS, UNITS, RAISES))
    for found in spread(compare, bodies):
        for column, names, text in found:
            for name in names:
                table.add(column, name, text)
    return table


def fields_differ(before: tuple, after: tuple) -> tuple[list[str], list[str]]:
    """The fields that differ, and where."""
    if [len(units) for units in before] != [len(units) for units in after]:
        return [UNITS], [f"  units per reading: old {[len(u) for u in before]}, new {[len(u) for u in after]}"]
    names: dict[str, None] = {}
    lines = []
    for r, (old_units, new_units) in enumerate(zip(before, after)):
        for k, (old, new) in enumerate(zip(old_units, new_units)):
            for name, was, now in zip(FIELDS, old, new):
                if was != now:
                    names[name] = None
                    lines.append(f"  reading {r}, unit {k}: {name} old {was!r}, new {now!r}")
    return list(names), lines


# --- the order of reads --------------------------------------------------------------------


def order_differs(new: Version, bodies: Sequence[str]) -> Table:
    """Each body audited after others, in two shuffled orders, against the same body audited first.

    The second order is the first reversed, so of any two bodies each is read
    once after the other. The guard must not have read anything in this
    process yet: every audit runs in a child of it. A body it raises on is a
    difference too: alone and after others it gives no verdict to compare.
    """
    def cold(case: corpus.Case) -> object:
        return apart(lambda one: judged(new.guard, one), case)

    def warm(order: list[int]) -> object:
        return apart(lambda all_: [judged(new.guard, cases[i]) for i in all_], order)

    cases = both_ways(bodies)
    order = list(range(len(cases)))
    random.Random(SHUFFLE).shuffle(order)
    orders = order, order[::-1]
    columns = ["shuffled", "shuffled, reversed"]
    name = "verdict differs from the one in a process of its own"
    table = Table(f"Order: {len(bodies)} bodies, each with and without the `after` entry; {new.label}", columns,
                  [name, RAISES])
    alone = spread(cold, cases)
    for column, (indexes, verdicts) in enumerate(zip(orders, spread(warm, orders))):
        for i, after_others in zip(indexes, verdicts):
            raised = isinstance(alone[i], Raised) or isinstance(after_others, Raised)
            if raised or after_others != alone[i]:
                table.add(column, RAISES if raised else name,
                          f"{case_shown(cases[i])}\n  (old: read alone, new: read after others)\n"
                          f"{difference(alone[i], after_others)}")
    return table


# --- the ends of substitutions, against bash --------------------------------------------------

BASH_LATER = "both end it, bash later"
BASH_EARLIER = "both end it, bash earlier"
BASH_ONLY = "only bash ends it"
WALK_ONLY = "only `nested_walk` ends it"
STUCK = f"bash reads no end within {corpus.TIMEOUT} s"
REFUSES = "bash refuses the text"  # not compared, so no class of the table
# How bash's messages start, after the script's path and the line. Their rest
# may quote the text read, and with it any of these words.
# Of a text that ends inside something it opened:
STILL_OPEN = re.compile(r"unexpected EOF while looking for matching|syntax error: unexpected end of file")
# Of a heredoc its text doesn't end, which leaves the text complete:
WARNING = re.compile(r"warning: (?:command substitution: \d+ unterminated )?here-document")
# The opener and the `;` the guard joins the next line on with, where bash reads a line end.
JOINED = re.compile(r"([$<>]\();")


@dataclass(frozen=True)
class Substitution:
    """A `$(`, `$((`, `<(`, `>(` or backtick `nested_walk` opens at `start`.

    `stop` is just past its closer, None where the walk finds none; `limit`
    where the backtick around it ends, or the text; `escapes` the characters a
    backslash is taken from before that backtick's text is read.
    """

    start: int
    stop: int | None
    limit: int
    escapes: str


class Trace:
    """Handed to `nested_walk` as its checkpoint: keeps the offset and the stack of every step, not of one."""

    state = None

    def __init__(self, text: str) -> None:
        self.window = (0, len(text))
        self.steps: list[tuple[int, tuple[str, ...]]] = []

    @property
    def saved(self) -> None:
        return None

    @saved.setter
    def saved(self, state: tuple) -> None:
        self.steps.append(state[:2])


def walked(guard: ModuleType, text: str, entry: tuple[str, ...] = ()) -> list[Substitution]:
    """The substitutions `nested_walk` opens in a text, and where it ends them, told by its stack between two steps."""
    trace = Trace(text)
    left = guard.nested_walk(text, entry, checkpoint=trace)[0]
    if text and not trace.steps:
        raise ValueError("nested_walk took no checkpoint")
    starts_: list[tuple[int, int | None, str]] = []  # start, the backtick around it, escapes
    stops: dict[int, int] = {}
    # Per context open: the number of its substitution, None for another's.
    open_: list[int | None] = [None] * len(entry)
    for (at, before), (then, after) in itertools.pairwise([*trace.steps, (len(text), left)]):
        if len(after) > len(before):
            opens = text[at] == "`" or text[at:at + 2] in ("$(", "<(", ">(")
            around = next((n for n in reversed(open_) if n is not None and text[starts_[n][0]] == "`"), None)
            open_.append(len(starts_) if opens else None)
            if opens:
                starts_.append((at, around, '$`\\"' if before and before[-1] == '"' else "$`\\"))
        elif len(after) < len(before):
            # A backtick closes what is open inside it too: that has no end.
            if (closed := open_[len(after)]) is not None:
                stops[closed] = then
            del open_[len(after):]
    out = []
    for n, (start, around, _) in enumerate(starts_):
        limit = len(text) if around is None else stops.get(around, len(text) + 1) - 1
        out.append(Substitution(start, stops.get(n), limit, "" if around is None else starts_[around][2]))
    return out


def reads(text: str, root: pathlib.Path) -> bool | None:
    """Whether bash reads a word as complete; None where it refuses it. Under `set -n` it runs nothing of it."""
    with tempfile.TemporaryDirectory(dir=root) as own:  # one per question would add up
        said = corpus.output(f"set -n\n: {text}", pathlib.Path(own))
    if not said.strip():
        return True
    messages = re.findall(rf"^{re.escape(own)}/[^/\n]+/step\.sh: line \d+: (.*)$", said, re.MULTILINE)
    errors = [message for message in messages if not WARNING.match(message)]
    if messages and not errors:
        return True
    return False if any(STILL_OPEN.match(error) for error in errors) else None


def bash_end(text: str, escapes: str, complete: Callable[[str], bool | None]) -> int | None | str:
    """Just past the closer bash ends the substitution at the start of `text` with; REFUSES where bash refuses it."""
    refused = False
    text = JOINED.sub(r"\1\n", text, count=1) if JOINED.match(text) else text  # as long as before
    for stop in ends("`" if text[0] == "`" else r"\)", text):
        if stop == 1:
            continue  # the backtick that opens it
        part = re.sub(rf"\\([{re.escape(escapes)}])", r"\1", text[:stop]) if escapes else text[:stop]
        if whole := complete(part):
            return stop
        refused = refused or whole is None
    return REFUSES if refused else None


def ends_differ(new: Version, bodies: Sequence[str], root: pathlib.Path) -> Table:
    """Each text is read as a line and as one of an unquoted heredoc. `root` is where bash reads."""
    guard = new.guard
    entries = (), (guard.HEREDOC_CONTEXT,)

    def texts(body: str) -> set[str] | Raised:
        try:
            return texts_of(guard, body)
        except Exception as error:
            return Raised(f"{type(error).__name__}: {error}")

    def spans(text: str) -> list[Substitution] | Raised:
        try:
            return sorted({span for entry in entries for span in walked(guard, text, entry)}, key=repr)
        except Exception as error:
            return Raised(f"{type(error).__name__}: {error}")

    known: dict[str, bool | None] = {}  # each forked worker's own

    def complete(part: str) -> bool | None:
        if part not in known:
            known[part] = reads(part, root)
        return known[part]

    def asked(question: tuple[str, str]) -> int | None | str:
        try:
            return bash_end(*question, complete)
        except subprocess.TimeoutExpired:
            return STUCK

    read = spread(texts, bodies)
    unique = sorted(set().union(*(found for found in read if not isinstance(found, Raised))))
    walks = list(zip(unique, spread(spans, unique)))
    rows = [(text, span, (text[span.start:span.limit], span.escapes))
            for text, found in walks if not isinstance(found, Raised) for span in found]
    questions = sorted({question for _, _, question in rows})
    says = dict(zip(questions, spread(asked, questions)))
    refused = sum(says[question] == REFUSES for _, _, question in rows)
    joined = sum(JOINED.match(question[0]) is not None for _, _, question in rows)
    table = Table(f"Ends: {len(rows)} substitutions in {len(unique)} texts of {len(bodies)} bodies, {len(questions)} "
                  f"asked of bash, {joined} with a line end for the guard's `;`, {refused} not compared as bash "
                  f"refuses their text; {new.label} against", ["bash"],
                  (BASH_LATER, BASH_EARLIER, BASH_ONLY, WALK_ONLY, STUCK, RAISES))
    for text, found in [*zip(bodies, read), *walks]:
        if isinstance(found, Raised):
            table.add(0, RAISES, f"- {text!r}: {found.error}")
    for text, span, question in rows:
        end = says[question]
        if end == REFUSES:
            continue
        if end == STUCK:
            table.add(0, STUCK, f"- {text!r}: from {span.start}")
            continue
        stop = None if end is None else span.start + end
        if stop != span.stop:
            name = (BASH_ONLY if span.stop is None else WALK_ONLY if stop is None
                    else BASH_LATER if stop > span.stop else BASH_EARLIER)
            table.add(0, name, f"- {text!r}: from {span.start}, `nested_walk` to {span.stop}, bash to {stop}")
    return table


# --- the command line ------------------------------------------------------------------------


class Unusable(Exception):
    """A guard the tool can't compare, and why."""


def git_environment() -> dict[str, str]:
    """The environment without git's own variables: in a git hook, GIT_DIR names a repository `-C` doesn't outrank."""
    return {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}


def git(root: pathlib.Path, *args: str) -> bytes:
    return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True,
                          env=git_environment()).stdout


def modules(files: Iterable[pathlib.PurePath]) -> set[str]:
    """The names a directory with these entries lets a guard import: its `.py` files and packages."""
    return {file.stem if file.suffix == ".py" else file.name for file in files}


def load(given: str, source: pathlib.Path, name: str, beside: set[str]) -> ModuleType:
    """The guard at `source` as the module `name`; Unusable, before any of it runs, where it imports one of `beside`."""
    if source.suffix != ".py":
        raise Unusable(f"{given}: a guard's file name ends in .py")
    try:
        tree = ast.parse(source.read_bytes())
    except (OSError, SyntaxError, ValueError) as error:
        raise Unusable(f"{given}: {error}") from error
    beside = beside | modules(source.parent.iterdir())
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            named = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            named = ["." * node.level + (node.module or "")]
        else:
            continue
        for module in named:
            # `` before the dot of a relative import; `scripts` for `scripts.lexer`.
            if module.split(".")[0] in beside | {"", GUARDS.name}:
                raise Unusable(f"{given}: line {node.lineno} imports `{module}`, a module beside the guard. "
                               "Every guard of a run would share one version of it, which would hide its differences")
    return corpus.load_guard(source, name)


def old_version(given: str, number: int, root: pathlib.Path, temp: pathlib.Path, beside: set[str]) -> Version:
    """The guard at a path, or else at a git ref of the repository `root`, named by its commit."""
    source, label = pathlib.Path(given), f"`{given}`"
    if not source.is_file():
        commit = git(root, "rev-parse", "--verify", "--end-of-options", f"{given}^{{commit}}").decode().strip()
        source, label = temp / f"old{number}.py", f"`{given}` ({commit[:12]})"
        source.write_bytes(git(root, "show", f"{commit}:{SOURCE}"))
        # What stood beside it in that commit, which may be gone by now.
        names = git(root, "ls-tree", "-z", "--name-only", "--full-tree", commit, f"{GUARDS.name}/").decode()
        beside = beside | modules(pathlib.PurePosixPath(name) for name in names.split("\0") if name)
    return Version(label, load(f"--old {given}", source, f"masking_guard_old{number}", beside))


def positive(text: str) -> int:
    number = int(text)
    if number < 1:
        raise argparse.ArgumentTypeError("nothing would be compared")
    return number


def arguments(argv: Sequence[str] | None) -> tuple[argparse.ArgumentParser, argparse.Namespace]:
    parser = argparse.ArgumentParser(description="Compare versions of the masking guard, or one with bash.")
    proofs = parser.add_subparsers(dest="proof", required=True)
    for name, text in (("p1", "reader against reader"), ("p2", "verdict against verdict, bash as the judge"),
                       ("p3", "this repository's bodies"), ("p4", "what is read of a grid of heredoc openers"),
                       ("order", "one guard's verdicts, read in shuffled order"),
                       ("ends", "one guard's ends of substitutions against bash's")):
        proof = proofs.add_parser(name, help=text, description=text)
        proof.add_argument("--guard", type=pathlib.Path, default=corpus.GUARD, help="the guard under test")
        if name not in ("order", "ends"):
            proof.add_argument("--old", action="append", required=True, metavar="REF_OR_PATH",
                               help="a guard to compare with, a file before a ref of the same name; may be given more "
                                    "than once")
            proof.add_argument("--root", type=pathlib.Path, default=ROOT,
                               help="the repository refs and repository bodies are read from")
        if name in ("p1", "p2", "order", "ends"):
            proof.add_argument("--seed", type=int, action="append", help=f"may be repeated (default: {SEEDS})")
            proof.add_argument("--count", type=positive, default=ORDER_COUNT if name == "order" else COUNT,
                               help="bodies per seed (default: %(default)s)")
        if name == "p4":
            proof.add_argument("--count", type=positive, help="openers, spread over the grid (default: all)")
    return parser, parser.parse_args(argv)


def main(argv: Sequence[str] | None = None) -> int:
    parser, args = arguments(argv)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as directory:
        temp = pathlib.Path(directory)
        named = args.guard.relative_to(ROOT) if args.guard.is_relative_to(ROOT) else args.guard
        beside = {name for root in {ROOT, getattr(args, "root", ROOT)} if (root / GUARDS.name).is_dir()
                  for name in modules((root / GUARDS.name).iterdir())}
        try:
            # First and under its own name: coverage measures a file by the name
            # its first module has, and `--old` may name the same file.
            new = Version(f"`{named}`", load(f"--guard {args.guard}", args.guard, "workflow_command_masking", beside))
            olds = [old_version(given, n, args.root, temp, beside)
                    for n, given in enumerate(getattr(args, "old", ()), 1)]
        except subprocess.CalledProcessError as error:
            parser.error(f"--old names no file and no commit with {SOURCE}: {error.stderr.decode().strip()}")
        except Unusable as error:
            parser.error(str(error))
        bodies = list(dict.fromkeys(case.text for seed in args.seed or SEEDS
                                    for case in corpus.corpus(seed, args.count))) if "seed" in args else []
        if args.proof == "p1":
            bodies += ["\n".join(body.lines) for several in repository_bodies(new.guard, args.root) for body in several]
            table = readers_differ(olds, new, list(dict.fromkeys(bodies)))
        elif args.proof == "p2":
            table = verdicts_differ(olds, new, bodies, temp)
        elif args.proof == "p3":
            table = repository_differs(olds, new, args.root)
        elif args.proof == "p4":
            openers = grid()
            table = openers_differ(olds, new, openers[::max(1, len(openers) // (args.count or len(openers)))])
        elif args.proof == "ends":
            table = ends_differ(new, bodies, temp)
        else:
            table = order_differs(new, bodies)
    print(table)
    return 1 if table.differences() else 0


if __name__ == "__main__":
    sys.exit(main())
