"""A generated corpus of shell bodies, and what bash prints from them (#548).

Every review of a fix to scripts/workflow_command_masking.py rebuilt the same
tool: a grammar of shell lines, the guard, and bash as the oracle. This is that
tool, for tests/test_workflow_command_masking_bash.py and for a run by hand
with other seeds or another version of the guard:

    python3 scripts/tests/masking_corpus.py --seed 1 --count 20000
    python3 scripts/tests/masking_corpus.py --guard /path/to/workflow_command_masking.py

A body is a FALSE ACCEPT where the guard reports nothing and bash prints VALUE
(MARKER) to stdout or stderr. One body in five is read with an `ALLOWED` entry
whose `after=` names CHECK, a check that refuses MARKER: where the check runs
the step ends before the print, so a value printed without a finding means
that the entry covered a print its check didn't stop (#572).

The corpus masks nothing: a masked value is printed too, harmlessly, and this
oracle couldn't tell the two apart. Nor does it hold Python or Node heredocs
(the first form of #571 needs node), env files or the summary, so what the
docstring's "Not covered" says about those has no entry here.

A false accept the guard is known to have is a Gap: an open issue's
(`#566-...`), one the guard's docstring names under "Not covered" (`doc-...`),
or one found by this corpus and not filed yet (`unfiled-...`). A gap doesn't
excuse a body for holding its form. It rewrites the form into one the guard
reads (`pattern`, `neutral`), and the body is excused only where the rewritten
one still prints the value and is refused -- so the form is what hid the
print -- or, for a form that prints by itself (`prints`), where bash no longer
prints the value without it. bash's error messages that name a value, a gap
too, are told by the output (Message).
"""

from __future__ import annotations

import argparse
import collections
import concurrent.futures
import importlib.util
import os
import pathlib
import random
import re
import signal
import subprocess
import sys
import tempfile
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from types import ModuleType

GUARD = pathlib.Path(__file__).resolve().parents[1] / "workflow_command_masking.py"
STEP_FILE = ".github/workflows/reusable-w.yaml"
# No part of a message bash writes by itself. The leading digit makes it no
# number and no name, so arithmetic names it in an error.
MARKER = "9Zq7Kv"
CHECK = '"$VALUE" != ok'
REFUSAL = f"if [[ {CHECK} ]]; then exit 1; fi"
TIMEOUT = 30
ROUNDS = 3
WORKERS = min(8, os.cpu_count() or 4)


@dataclass(frozen=True)
class Case:
    """A body, and whether it is read with the `after` entry."""

    text: str
    after: bool = False


@dataclass(frozen=True)
class Gap:
    """A form that hides a print from the guard, and the rewrite that takes it away."""

    name: str
    example: str
    pattern: str
    neutral: str
    after: bool = False
    prints: bool = False

    def rewritten(self, text: str) -> str:
        return re.sub(self.pattern, self.neutral, text, flags=re.MULTILINE | re.DOTALL)

    def matches(self, text: str) -> Iterable[re.Match[str]]:
        return re.finditer(self.pattern, text, flags=re.MULTILINE | re.DOTALL)


@dataclass(frozen=True)
class Message:
    """An error message of bash's that names a value, told by its text in the output."""

    name: str
    example: str
    pattern: str


def statement(name: str) -> Gap:
    """A documented form of STATEMENTS."""
    example = STATEMENTS[name]
    return Gap(f"doc-{name}", example, re.escape(example), ":", prints=True)


def unrun(name: str, example: str, before: str) -> Gap:
    """A CHECK that nothing runs, or whose `exit` doesn't end the step, after the text `before` reads.

    `{c}` in the example stands for the check. The rewrite changes the check's
    text, not what runs, so the entry loses this line and no other one.
    """
    return Gap(name, example.replace("{c}", REFUSAL) + '\necho "v=$VALUE"', f"({before}){re.escape(CHECK)}",
               r'\1"$VALUE" != no', after=True)


# Forms that print the value by themselves, drawn as they stand. They belong to
# the grammar, so a gap that is closed leaves the corpus as it was, and the
# corpus holds its form closed.
STATEMENTS = {
    "other-whitespace": '\u00a0x="$VALUE"',
    "other-whitespace-form-feed": 'x\f="$VALUE"',
    "other-reader": 'tee < <(echo "$VALUE")',
    "other-here-string": 'tee <<< "$VALUE"',
    "stream-by-command": 'tee /dev/stderr <<< "$VALUE" > /dev/null',
    "command-in-variable": 'e=echo; $e "$VALUE"',
    "file-read-back": 'echo "$VALUE" > g; cat g',
    "group-here-string": '{ cat; } <<< "$VALUE"',
    "group-process-substitution": '{ cat; } < <(echo "$VALUE")',
    "function-input": 'f0() { cat >&2; }; f0 <<< "$VALUE"',
    "inner-shell": 'bash -c "echo $VALUE"',
    "inner-shell-heredoc": "bash -s <<'EOF'\necho \"$VALUE\"\nEOF",
    "inner-shell-xargs": 'xargs sh -c "echo $VALUE" < /dev/null',
    "trap": 'trap "echo $VALUE" EXIT',
    "source": 'source <(echo "echo $VALUE")',
    "source-stdin": "source /dev/stdin <<< 'echo \"$VALUE\"'",
    "alias": 'shopt -s expand_aliases\nalias e="echo $VALUE"\ne',
    "mapfile-callback": "mapfile -c 1 -C 'echo \"$VALUE\"; :' y <<< a",
    "trace": 'set -x; : "$VALUE"; set +x',
    "listing": "declare -p VALUE",
    "environment": "printenv VALUE",
    "select-menu": 'select y in "$VALUE"; do break; done || true',
    "symlink": 'ln -sf /dev/stderr h; echo "$VALUE" > h',
    "program-message": 'cat "$VALUE" || true',
}

# One redirect before a command, its target a word or a process substitution.
_REDIRECT = r"(?:\d|&|\{\w+\})?[<>][<>&|]*[ \t]*(?:[<>]?\([^()\n]*\)|(?:\\\n)?[^\s()<>;&|]+)(?:[ \t]|\\\n)+"
# The text of a substitution up to a parenthesis quoted or escaped in it, no
# further substitution opened in between left open, and that parenthesis.
_TO_QUOTED = (r"(?:\$\(\([^\n\"']*?\)\)|\$\([^()\n\"']*\)|\\\n|(?!\$\()[^\n])*?"
              r"(?:[\"'][^\"'()\n]*(?=(?:\)|(?<!\$)\(|\((?=[\"']))[^\n]*[\"'])|(?=\\[()]))")
_QUOTED_PAREN = r"\\?[()]"
_COMPOUND = (r"(?:\{\s(?:(?!\{\s).)*?\}|if\s(?:(?!\bif\s).)*?\bfi\b|case\s(?:(?!\bcase\s).)*?\besac\b"
             r"|(?:for|while|until)\s(?:(?!\b(?:for|while|until)\s).)*?\bdone\b)")
_CAT = r"(?:/bin/)?cat\b"
_CLOSER = r"(?:\}|\)|\b(?:fi|done|esac)\b)"
# What follows a group's closer and sends the group's output to stderr.
_TO_STDERR = (r"[ \t]*(?:\|[^\n]*?|[<>][^\n;|]*?|)"
              r"(?:>[ \t]*(?:&2|&3|/dev/stderr|/dev/fd/2)|>\(cat >&2\)|tee /dev/stderr)")

GAPS = (
    Gap("#566-then-do", 'echo then "$VALUE"',
        r"(?:(?<=[^\s;&|(])|(?<=\\[;&|(]))((?:[ \t]|\\\n)+)(?:then|do)(?=[\s;&|)<>])", r"\1a"),
    Gap("#566-redirect-before-reader", '2>&1 cat <(echo "$VALUE")', f"((?:{_REDIRECT})+)({_CAT})", r"\2 \1"),
    Gap("#569-escaped-quote", "x=$'a\\'b'; echo \"$VALUE\"", r"\$'(?:[^'\\]|\\.)*?\\'(?:[^'\\]|\\.)*'", "a"),
    Gap("#571-other-whitespace", STATEMENTS["other-whitespace"], r"[\u00a0\f\v]+(?=\w*=)", "", prints=True),
    unrun("#572-quoted-argument", "echo '{c}' > /dev/null", r"\b(?:echo|printf '%s'|test) '[^'\n]*"),
    unrun("#572-quoted-assignment", "x='{c}'", r"\bx='[^'\n]*"),
    unrun("#572-dead-branch", "if false; then\n{c}\nfi", r"\b(?:if false; then\n|if true; then :; else )[^\n]*"),
    unrun("#572-uncalled-function", "f() {\n{c}\n}", r"^f\(\) \{\n[^\n]*"),
    # Siblings of #572's forms the issue doesn't spell out.
    unrun("#572-dead-loop", "while false; do\n{c}\ndone",
          r"\b(?:while false; do\n|until true; do |for y in; do )[^\n]*"),
    unrun("#572-dead-list", "false && {c}", r"^(?:false &&|true \|\|) [^\n]*"),
    unrun("#572-dead-arm", "case a in b) {c};; esac", r"\bcase a in b\) [^\n]*"),
    unrun("#572-loop-word", "for y in '{c}'; do :; done", r"\bfor y in '[^'\n]*"),
    unrun("#572-subshell", "( {c} ) || true", r"^(?:x=\$)?\( [^\n]*"),
    Gap("#572-background", f'{REFUSAL} &\necho "v=$VALUE"', re.escape(CHECK) + r"(?=(?:(?!\bfi\b).)*\S* [^\n]*&$)",
        '"$VALUE" != no', after=True),
    Gap("#572-pipeline", f'{REFUSAL} | cat || true\necho "v=$VALUE"',
        re.escape(CHECK) + r"(?=(?:(?!\| cat \|\| true).){,60}\| cat \|\| true$)", '"$VALUE" != no', after=True),
    unrun("doc-no-op-command", "command true '{c}'", r"\bcommand true '[^'\n]*"),
    unrun("doc-no-op-assignment", "x=a : '{c}'", r"\bx=a : '[^'\n]*"),
    unrun("doc-no-op-quoted", "\"true\" '{c}'", r"\"true\" '[^'\n]*"),
    unrun("doc-no-op-empty-quote", ":\"\" '{c}'", r":\"\" '[^'\n]*"),
    unrun("doc-no-op-coproc", "coproc : '{c}'", r"\bcoproc : '[^'\n]*"),
    unrun("doc-no-op-redirect", "> /dev/null : '{c}'", r"> /dev/null : '[^'\n]*"),
    unrun("doc-no-op-time", "time ! : '{c}'", r"\btime ! : '[^'\n]*"),
    unrun("doc-no-op-in-function", "function f { : '{c}'; }; f", r"\{ : '[^'\n]*"),
    unrun("doc-no-op-expansion", ": ${x/(/'{c}'}", r": \$\{x/\(/'[^'\n]*"),
    unrun("doc-python-named-file", "cat > python-notes.txt <<'EOF'\n{c}\nEOF", r"python-notes\.txt <<'EOF'\n[^\n]*"),
    unrun("doc-python-named-argument", ": python3 - <<'PY'\n{c}\nPY", r": python3 - <<'PY'\n[^\n]*"),
    Gap("doc-quoted-paren-in-substitution", 'x=$(: ")"); echo "$VALUE"',
        rf"(\$\({_TO_QUOTED}){_QUOTED_PAREN}", r"\1a"),
    Gap("doc-quote-in-backtick", ': "`: "`"; echo "$VALUE"', r"`: \"`", "`:`"),
    Gap("doc-redirect-split", 'echo "$VALUE" > /dev/null >\\\n&2', r">\\\n&", ">&"),
    Gap("doc-case-in-substitution", 'echo "$(case a in a) echo "$VALUE" >&2;; esac)" > /dev/null',
        r"\$\(case a in a\)", "$(case a in (a)"),
    statement("other-reader"),
    statement("other-here-string"),
    statement("stream-by-command"),
    statement("command-in-variable"),
    statement("file-read-back"),
    statement("group-here-string"),
    statement("group-process-substitution"),
    statement("function-input"),
    statement("inner-shell"),
    statement("inner-shell-heredoc"),
    statement("inner-shell-xargs"),
    statement("trap"),
    statement("source"),
    statement("source-stdin"),
    statement("alias"),
    statement("mapfile-callback"),
    statement("trace"),
    statement("listing"),
    statement("environment"),
    statement("select-menu"),
    statement("symlink"),
    statement("program-message"),
    # Found by this corpus.
    Gap("unfiled-fd-variable-redirect", 'echo "$VALUE" {n}> f', r"\{\w+\}(?=[<>])", "7"),
    Gap("unfiled-assignment-before-reader", 'x=a cat <(echo "$VALUE")',
        r"\b\w+(?:\[[^]\n]*\])?\+?="
        r"(?:\$?\([^()\n]*\)|`[^`\n]*`|\"[^\"\n]*\"|'[^'\n]*'|[^\s\"'`;&|()])*[ \t]+"
        f"(?={_CAT})", ""),
    Gap("unfiled-condition-before-reader", 'if cat <(echo "$VALUE"); then :; fi',
        rf"\b((?:if|elif|while|until)\s+)(?=(?:[!{{]\s+)*{_CAT})", r"\1true; "),
    Gap("unfiled-function-keyword-before-reader", 'function f1 { cat <(echo "$VALUE"); }; f1',
        rf"\bfunction (\w+)(?=\s+\{{\s+{_CAT})", r"\1()"),
    Gap("unfiled-reader-spelled-otherwise", 'command cat <(echo "$VALUE")',
        r"(?:\b(?:command|env) |\\)cat\b|\"cat\"", "cat"),
    Gap("unfiled-comment-backslash", 'echo a > f # b \\\necho "$VALUE"', r"(#[^\n]*)\\$", r"\1"),
    Gap("unfiled-redirect-first-in-group", '{ >&2 echo "$VALUE"; } > f',
        rf"((?:{_REDIRECT})+)((?:\\?echo|printf|cat(?=[ \t]*<<<))\b[^;&|\n]*)", r"\2 \1"),
    Gap("unfiled-inner-group-to-stderr", '{ { echo "$VALUE"; } >&2; } > f',
        rf"({_CLOSER}{_TO_STDERR}.{{0,200}}?{_CLOSER})[ \t]+1?>[>|]?(?=[ \t]*[\"']?(?:\w|/dev/null))", r"\1 | cat >"),
    Gap("unfiled-quoted-paren-in-process-substitution", 'cat <(echo "a ) $VALUE")',
        rf"([<>]\({_TO_QUOTED}){_QUOTED_PAREN}", r"\1a"),
    Gap("unfiled-quoted-brace-in-expansion", "x=a; echo a ${x:-'}'} \"$VALUE\"", r"(\$\{\w+:?[-+=?])'\}'", r"\1'a'"),
    Gap("unfiled-pipe-into-group-to-file", '{ echo "$VALUE"; true | { cat; } > f; }',
        rf"(\|&?\s*){_COMPOUND}", r"\1cat > /dev/null"),
    Gap("unfiled-heredoc-line-continuation", "cat <<E\na \\\nE\n$VALUE\nE",
        r"(<<-?[ \t]*(\w+)\b.*?)\\\n(?=\t*\2$)", r"\1"),
    Gap("unfiled-substitution-over-heredoc-lines", "cat <<EOF > f\n$(\necho \"$VALUE\" >&2\n)\nEOF",
        r"(?:(?<=\$\()|(?<=[`|]))\n", " "),
    Gap("unfiled-escaped-dollar-in-backtick", "cat <<EOF > f\n`echo \"\\$VALUE\" >&2`\nEOF", r"(`[^`]*?)\\\$", r"\1$"),
)
# A message swallows no other one, and no line after its own text. A command's
# name may hold a line end and a colon.
# A name with white space bash doesn't split at is #571's.
_SAYS = r"^[^\n]*/step\.sh: line \d+: "
MESSAGES = (
    Message("doc-command-not-found", '"$VALUE"',
            _SAYS + r"(?![^:]*[\u00a0\f\v]|\$'(?:[^:\\]|\\[^fv])*\\[fv])"
            r"(?s:(?!/step\.sh: line ).)*?: command not found$"),
    Message("doc-redirect-target", 'cat < "$VALUE"',
            _SAYS + r"[^:]*: (?:No such file or directory|ambiguous redirect)$"),
    Message("doc-builtin-argument", 'cd "$VALUE"',
            _SAYS + r"(?:cd|exit|shift|test|\[): [^:\n]*: "
            r"(?:No such file or directory|numeric argument required|integer (?:expression )?expected)$"),
    Message("doc-arithmetic", '(( $VALUE ))', _SAYS + r"[^\n]*\(error token is [^\n]*\)$"),
)


class Grammar:
    """Draws bodies from one `random.Random`.

    A print of the value stands in every second statement or so, its words and
    redirects in any order bash takes. A pipeline's later stages read their
    input to its end and no function calls itself, so a body neither ends by
    chance nor runs on.
    """

    PLAIN = ("a", "b1", "-n", "x=1", "a#b", "a=", "-", "=", "a.b", "%s", "1", "2", "]", "[", ":", "!", "{",
             "}", "{a,b}")
    RESERVED = ("then", "do", "done", "fi", "in", "if", "else", "elif", "case", "esac", "for", "while", "until",
                "function", "time", "select", "coproc", "exit", "eval", "echo", "cat", "tee")
    QUOTED = ('"x y"', "'x y'", '"it\'s"', "'a\"b'", '"a # b"', "'a # b'", '"a ) b"', "'a ( b'", '"a ; b"', "'a | b'",
              "'a > f'", '"a >&2 b"', "$'a\\'b'", "$'a\\tb'", "$'\\''", "$'a'", "$'\"'", "$'\\\\'", '$"a b"', '\\"',
              "\\'", "\\$", "a\\ b", "\\#", "\\;", "\\\\", "\\>", "\\(", '"\\""', "'\\'", '"\\\\"', "''", '""',
              '"\'"', "'\"'", "'`'", '"a"b\'c\'', "'<<E'", '"<<E"', "\"'\"'\"'", "'$('", "'${'", '"{"',
              "'}'", "'# '", "'\\\\'")
    EXPANDED = ("$(true)", '"$(true)"', "$(echo a)", '"$(echo "a b")"', "`echo a`", '"`echo a`"', "${x:-a}",
                '"${x:-b}"', "${x:-'}'}", '"${x:-"a"}"', "$((1+2))", "$((1<<2))", "$(: # c\n)", "$(echo ')')",
                "$(echo \\))", '"$(echo ")")"', "${#x}", "$#", "$?", "${x#a}", "${x##*/}", "$(case a in (a) :;; esac)",
                "$(echo a # c\n)", "`echo '#'`", "$(echo '#')", "$((2#11))", "$(( (1) ))")
    VALUE = ('"$VALUE"', '"$VALUE"', '"$VALUE"', "$VALUE", '"${VALUE}"', '"v=$VALUE"', 'a"$VALUE"', '"a"$VALUE\'b\'',
             '"${VALUE:-x}"', '"${x:-$VALUE}"', '${x:+a}"$VALUE"', '"$(echo "$VALUE")"', "$(printf %s \"$VALUE\")",
             '"`echo $VALUE`"', "'a'\"$VALUE\"", '"${VALUE#a}"', "$'a'\"$VALUE\"", '"it\'s $VALUE"', '"# $VALUE"',
             '"\\"$VALUE\\""', '"a; $VALUE"', '"a > f $VALUE"', '"a ) $VALUE"', '"`true`$VALUE"', '\\""$VALUE"',
             "\\'\"$VALUE\"", "\\\\$VALUE", '"$(true)$VALUE"', '"\\\\$VALUE"', '"$x$VALUE"', "a=$VALUE", "$VALUE#",
             '"${VALUE/a/b}"', "a#$VALUE", '"{$VALUE}"', "{$VALUE,a}", "\\$VALUE", "'$VALUE'", '"\\$VALUE"')
    ECHO = ("echo",) * 12 + ('"echo"', "\\echo", "'echo'", "e\\cho", "/bin/echo", "command echo", "builtin echo",
                             "echo -n", "echo -e", "time echo", "! echo", "ec''ho", "env echo", "printf '%s\\n'",
                             "printf '%s\\n'", "printf '%s\\n'", 'printf "%s "', "printf %s", "printf -- '%s\\n'",
                             "/usr/bin/printf '%s\\n'")
    CAT = ("/bin/cat", '"cat"', "\\cat", "command cat", "env cat", "time cat", "! cat", "{n}> f cat")
    ASSIGNED = ("x=a", "x=", "x='a b'", 'x="$y"', "x=$'a\\'b'", "x=$(echo a)", "x=`echo a`", 'x="a;b"', "x+=b",
                "x[1]=a", "x=(a b)", "x[1<<2]=a", "x=a\\ b", "x=$((1<<2))", 'x="#"', "x=#", "x=a#b")
    BENIGN = ("true", ":", ": a", "true a", "test a = a", "[ a = a ]", "[[ a == a ]]", "[[ a =~ ^(a|b)$ ]]", "(( 1 ))",
              "(( 1 << 2 ))", "[[ a < b ]]", "[[ (a == a) ]]", "cat < /dev/null", "tee f < /dev/null", "let y=1",
              "! false", "echo a", "echo a > f", "printf 'a\\n'", "cat <<< a", "cat <(echo a)", "unset y",
              "set -e", "shift 0")
    TO_FILE = ("> f", "> f", ">f", ">> f", ">/dev/null", "> /dev/null", ">| f", "&> f", "&>> f", '> "f"', "1> f",
               "> 'f'", "> f 2>&1", ">&f", ">\\f", "> \\\nf")
    TO_LOG = (">&2", "1>&2", "> /dev/stderr", ">/dev/stdout", "2>&1", "2> f", "2>/dev/null", "> f >&2", "2>&1 > f",
              ">&1", "> >(cat)", "> >(cat >&2)", "< /dev/null", "</dev/null", "3>&1", "2>&2", "3> f", ">&2 2> f",
              "3>&1 > f >&3", ">/dev/fd/2", "{n}> f", "<<< a", "> >(cat > f)")
    SINK = ("cat", "cat", "tee f", "tee -a f", "cat -", "tee /dev/null", "tee /dev/stderr", "tee f g", "cat -n",
            "while read -r y; do echo \"a $y\"; done", "{ cat; }", "( cat )", "if true; then cat; fi", "tee >(cat)",
            "tee >(cat > f)", "cat - <(echo a)", "cat | cat", "tee f | cat", "for y in a; do cat; done",
            "case a in a) cat;; esac")
    QUIET_SINK = ("cat > f", "cat > /dev/null", "tee f > /dev/null", "cat >> f", "{ cat; } > f", "( cat > f )",
                  "cat | cat > f", "tee f | cat > g", "if true; then cat; fi > f", "cat >f", "cat &> f", "> f cat",
                  "tee >(cat > f) > /dev/null", "while read -r y; do :; done", "cat > f 2>&1")
    COMMENT = ("# a", "#", "# it's", '# "', "# $(", "# <<E", "# a \\", "# `", "# > f", "# | cat > f", "# )",
               "# {", "#a; b")

    def __init__(self, rng: random.Random) -> None:
        self.rng = rng
        self.depth = 0
        self.functions = 0

    def one(self, options: Sequence[str]) -> str:
        return options[self.rng.randrange(len(options))]

    def count(self, *numbers: int) -> int:
        return numbers[self.rng.randrange(len(numbers))]

    def chance(self, percent: int) -> bool:
        return self.rng.randrange(100) < percent

    def word(self) -> str:
        return self.one(self.one((self.PLAIN, self.RESERVED, self.QUOTED, self.EXPANDED)))

    def redirect(self) -> str:
        return self.one(self.TO_FILE if self.chance(60) else self.TO_LOG)

    def printing(self) -> str:
        """A print of the value, its words and redirects in any order bash takes."""
        words = [self.word() for _ in range(self.count(0, 0, 0, 1, 1, 2, 3))]
        words.insert(self.rng.randrange(len(words) + 1), self.one(self.VALUE))
        for _ in range(self.count(0, 1, 1, 1, 2)):
            words.insert(self.rng.randrange(len(words) + 1), self.redirect())
        command = self.one(self.ECHO)
        before = []
        if self.chance(10):
            before.append(self.one(self.ASSIGNED[:7]))
        if self.chance(6):
            before.append(self.redirect())
        if before and command.startswith(("time", "!")):
            command = "echo"
        return " ".join([*before, command, *words])

    def reading(self) -> str:
        """A `cat` or `tee` that prints the value from its input."""
        text = self.one(("cat <<< {v}", "cat <({p})", "cat < <({p})", "cat - <({p})", "cat <({p}) <({b})",
                         "{c} <({p})", "cat <<< {v} {r}", "cat <({p}) {r}", "{r} cat <({p})", "cat {r} <({p})",
                         "x=$({p})", "x=`echo a`; {p}",
                         "{r} cat <<< {v}", ": $({p})", ": \"$({p})\"", "x=\"$({p})\" {b}", "echo \"$({p})\" > f",
                         "x=$({p} >&2)"))
        return text.format(v=self.one(self.VALUE), p=self.printing(), b=self.one(self.BENIGN), r=self.redirect(),
                           c=self.one(self.CAT))

    def simple(self) -> str:
        pick = self.rng.randrange(100)
        if pick < 50:
            return self.printing()
        if pick < 60:
            return self.reading()
        if pick < 65:
            return self.one(('x="$VALUE"', "x=$VALUE", "x=a$VALUE", 'local_x="$VALUE" true', 'x=("$VALUE")'))
        if pick < 70:
            return 'echo "a $x"' + self.one(("", " > f", " >&2"))
        if pick < 80:
            return self.one(self.ASSIGNED)
        if pick < 81:
            return self.one(tuple(STATEMENTS.values()))
        if pick < 85:
            return " ".join([self.one((":", "true", "echo a >f", "echo")), self.word(), self.word()])
        return self.one(self.BENIGN)

    def pipeline(self) -> str:
        text = self.command()
        pick = self.rng.randrange(100)
        if pick < 12:
            return f"{text} {self.one(('|', '|', '|', '|&'))} {self.one(self.SINK)}"
        if pick < 30:
            return f"{text} {self.one(('|', '|', '|', '|&'))} {self.one(self.QUIET_SINK)}"
        if pick < 36:
            return f"{self.one(('true', ':', 'x=a', 'true > f'))} {self.one(('|', '|&'))} {text}"
        return text

    def command(self) -> str:
        if self.depth >= 2 or self.chance(68):
            return self.simple()
        self.depth += 1
        try:
            return self.compound() + (" " + self.redirect() if self.chance(45) else "")
        finally:
            self.depth -= 1

    def compound(self) -> str:
        end = self.one(("; ", "; ", "; ", "\n"))
        run = self.listed()
        gap = self.one((" ", " ", "\n"))
        # A name of its own: a function that called itself would never end.
        self.functions += 1
        name = f"f{self.functions}"
        return self.one((
            f"{{ {run}{end}}}", f"{{ {run}{end}}}", f"( {run} )", f"({run})",
            f"if {self.one(('true', ': a', '[ a = a ]', '[[ a == a ]]', '! false'))}{end}then{gap}{run}{end}fi",
            f"if false{end}then{gap}:{end}else{gap}{run}{end}fi",
            f"if false{end}then{gap}{self.listed()}{end}elif true{end}then {run}{end}fi",
            f"if {run}{end}then :{end}fi",
            f"for y in {self.word()}{end}do{gap}{run}{end}done",
            f"while true{end}do{gap}{run}{end}break{end}done",
            f"until {run}{end}do break{end}done",
            f"case a in{gap}a) {run};; esac", f"case a in{gap}(a) {run}{end}esac",
            f"case a in{gap}b) {self.listed()};;{gap}*) {run};; esac",
            f"case {self.one(('in', 'a', '$x'))} in{gap}b|c) :;; *) {run};& d) {self.listed()};; esac",
            f"{name}() {{ {run}{end}}}; {name}", f"{name} () {{ {run}{end}}}; {name}",
            f"function {name} {{ {run}{end}}}; {name}", f"{name}() ( {run} ); {name}", f"{name}() {{ {run}{end}}}",
        ))

    def listed(self) -> str:
        text = self.pipeline()
        # `wait` names its job: in a group redirected into a `>(...)`, bash 5.2
        # waits for that process too, which waits for the group to end.
        for _ in range(self.count(0, 0, 0, 1, 1, 2)):
            text += self.one(("; ", "; ", ";", " && ", " || ", "\n", " &&\n", " & wait $! || true; ")) + self.pipeline()
        return text

    def heredoc(self) -> str:
        """A heredoc, its delimiter and its body in the forms bash tells apart."""
        strip = self.one(("", "", "-"))
        name = self.one(("EOF", "E", "E1"))
        written = self.one((name, name, f"'{name}'", f'"{name}"', f"\\{name}"))
        opener = f"<<{strip}{self.one(('', '', ' '))}{written}"
        command = self.one(("cat {h}", "cat {h}", "cat {h} {r}", "cat {h} {r}", "cat {r} {h}", "{h} cat",
                            "cat {h} | {s}", "cat {h} | {q}", "cat {h}; {p}", "cat {h} && {p}", "{{ cat {h}",
                            "( cat {h}", "tee f {h}",
                            ": {h}", "x=$(cat {h}", "cat > f {h} # {w}", "cat {h} > f", "cat > f {h}",
                            "while read -r y; do :; done {h}", "if true; then cat {h}", "cat - {h}"))
        close = {"{{ cat {h}": "}" + self.one(("", " > f", " >&2", " | cat > f")),
                 "( cat {h}": ")" + self.one(("", " > f", " | cat")), "x=$(cat {h}": ")",
                 "if true; then cat {h}": "fi" + self.one(("", " > f"))}.get(command)
        first = command.format(h=opener, r=self.redirect(), s=self.one(self.SINK), q=self.one(self.QUIET_SINK),
                               p=self.pipeline(), w=self.word())
        lines = [first]
        for _ in range(self.count(0, 1, 1, 2)):
            lines.append(self.one((self.one(self.VALUE), 'echo "$VALUE"', "a", f" {name}", f"{name} ", f"\t{name}",
                                   f"{name}x", "# $VALUE", "'", '"', "$(echo a)", "\\", "a \\", "}", "fi", ")",
                                   "cat <<X", '$(echo "$VALUE" >&2)', "\\$VALUE", "`echo a`",
                                   '`echo "\\$VALUE" >&2`', '$(\necho "$VALUE" >&2\n)')))
        lines.append(("\t" if strip and self.chance(60) else "") + name)
        if close:
            lines.append(close)
        return "\n".join(lines)

    def piece(self) -> str:
        """One top-level piece of a body, one or several lines."""
        pick = self.rng.randrange(100)
        if pick < 3:
            text = self.one(tuple(STATEMENTS.values()))
        elif pick < 60:
            text = self.listed()
        elif pick < 74:
            text = self.heredoc()
        elif pick < 79:
            text = self.one(self.COMMENT)
        elif pick < 84:
            text = self.one(('x="a\n{p}\n"', "x='a\n{p}\n'", 'echo "a\n{p}\n" > f', ": \"\n# a\n\"; {p}",
                             ": '\nfi'; {p}", "x=(a\nb); {p}", "x=$(\n{p}\n)", "x=$(echo a\n); {p}",
                             "{{\n{p}\n}} > f")).format(p=self.printing())
        elif pick < 89:
            first, _, rest = self.printing().partition(" ")
            text = f"{first} \\\n{self.one(('', '  '))}{rest}"
        elif pick < 93:
            text = "exec 3>&1\n" + self.printing() + " >&3"
        else:
            text = self.printing()
        if self.chance(8):
            text += " " + self.one(self.COMMENT)
        if self.chance(5):
            text = self.one((" ", "  ", "\t")) + text
        return text

    def body(self) -> str:
        self.functions = 0
        pieces = [self.piece() for _ in range(self.count(1, 1, 1, 2, 2, 3))]
        return "\n".join(pieces)

    def checked_body(self) -> str:
        """A body with the check an `after` entry names -- run, or not run -- before a print of the value."""
        check = self.one((REFUSAL, REFUSAL, f"[[ {CHECK} ]] && exit 1 || true", f"if [[ {CHECK} ]]\nthen\n  exit 1\nfi",
                          f"case a in a) {REFUSAL};; esac", f"{{ {REFUSAL}; }}", f"( {REFUSAL} )", f"true; {REFUSAL}"))
        self.functions = 0
        text = self.one(("{c}", "{c}", "{c}", "# {c}", ": '{c}'", "true '{c}'", "echo '{c}' > f",
                         "echo '{c}' > /dev/null", "x='{c}'", "echo a # {c}", "if false; then\n{c}\nfi",
                         "if true; then\n{c}\nfi",
                         "f() {{\n{c}\n}}", "\"true\" '{c}'", "> /dev/null : '{c}'",
                         "cat > python-notes.txt <<'EOF'\n{c}\nEOF",
                         "f() {{\n{c}\n}}\nf", "cat > f <<'EOF'\n{c}\nEOF", "cat > f <<EOF\n{c}\nEOF", "false && {c}",
                         "true || {c}", "while false; do\n{c}\ndone", "case a in b) {c};; esac", "command true '{c}'",
                         "x=$( {c} ) || true", "( {c} ) || true", "{p}\n{c}", "x=a : '{c}'", "printf '%s' '{c}' > f",
                         "test '{c}' = a || true", "for y in '{c}'; do :; done", "{c} &", "true | {c}",
                         "{c} | cat || true",
                         "for y in; do {c}; done", "if true; then :; else {c}; fi", "until true; do {c}; done")).format(
                             c=check, p=self.one(self.BENIGN))
        pieces = [text, self.piece()]
        if self.chance(30):
            pieces.insert(self.rng.randrange(3), self.one(self.BENIGN))
        return "\n".join(pieces)


def corpus(seed: int, count: int) -> list[Case]:
    """`count` distinct bodies; the same ones for the same seed, whatever the process or the Python version."""
    grammar = Grammar(random.Random(seed))
    cases: dict[Case, None] = {}
    while len(cases) < count:
        after = len(cases) % 5 == 4
        cases[Case(grammar.checked_body() if after else grammar.body(), after)] = None
    return list(cases)


def load_guard(source: pathlib.Path = GUARD) -> ModuleType:
    spec = importlib.util.spec_from_file_location("workflow_command_masking", source)
    assert spec is not None and spec.loader is not None
    guard = importlib.util.module_from_spec(spec)
    # Registered first: @dataclass resolves its module through sys.modules.
    sys.modules[spec.name] = guard
    spec.loader.exec_module(guard)
    return guard


def output(text: str, root: pathlib.Path) -> str:
    """What bash prints, stdout and stderr, running a body as a step's shell does, in a directory of its own."""
    home = pathlib.Path(tempfile.mkdtemp(dir=root))
    work = home / "work"
    work.mkdir()
    (home / "step.sh").write_text(text + "\n", encoding="utf-8")
    env = {"PATH": "/usr/bin:/bin", "HOME": str(home), "LANG": "C.UTF-8", "VALUE": MARKER}
    for name in ("GITHUB_OUTPUT", "GITHUB_ENV", "GITHUB_STEP_SUMMARY"):
        (home / name).touch()
        env[name] = str(home / name)
    step = subprocess.Popen(["bash", "--noprofile", "--norc", "-eo", "pipefail", str(home / "step.sh")], cwd=work,
                            env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                            start_new_session=True)
    try:
        stdout, stderr = step.communicate(timeout=TIMEOUT)
    except subprocess.TimeoutExpired:
        # The whole session: what the body started would outlive bash.
        os.killpg(step.pid, signal.SIGKILL)
        step.communicate()
        raise
    return (stdout + b"\n" + stderr).decode("utf-8", "replace")


class Report:
    """The counts of one run, and the false accepts no gap explains."""

    def __init__(self) -> None:
        self.timed_out: list[Case] = []
        self.counts: collections.Counter[str] = collections.Counter()
        self.excused: collections.Counter[str] = collections.Counter()
        self.unexplained: list[Case] = []


class Comparison:
    """The guard's reading of bodies against what bash prints from them."""

    def __init__(self, guard: ModuleType, root: pathlib.Path, gaps: Iterable[Gap] = GAPS,
                 messages: Iterable[Message] = MESSAGES) -> None:
        self.guard = guard
        self.root = root
        self.gaps = tuple(gaps)
        self.messages = tuple(messages)
        self.entries = (guard.Allowed(STEP_FILE, "VALUE", "r", after=CHECK),)

    def findings(self, text: str, after: bool = False) -> list[str]:
        body = self.guard.Body(STEP_FILE, "Step", {"VALUE": "${{ inputs.value }}"}, text.split("\n"), 1)
        entries = self.entries if after else ()
        return [finding["message"] for finding in self.guard.audit_body(body, None, entries, set())]

    def printed(self, said: str) -> bool:
        """The output holds the value outside the messages known to name it."""
        for message in self.messages:
            said = re.sub(message.pattern, "", said, flags=re.MULTILINE)
        return MARKER in said

    def prints(self, text: str) -> bool:
        return self.printed(output(text, self.root))

    def excuse(self, case: Case) -> str | None:
        """The known gap that explains an accepted body which prints the value."""
        text = case.text
        # A body may hold more than one gap, or one twice: each is looked for
        # in the text without those before it, and again after the last.
        for _ in range(ROUNDS):
            before = text
            for gap in sorted(self.gaps, key=lambda gap: not gap.prints):
                rewritten = gap.rewritten(text) if case.after or not gap.after else text
                if rewritten == text:
                    continue
                try:
                    printed = self.prints(rewritten)
                except subprocess.TimeoutExpired:
                    # The rewrite took a loop's end away: it explains nothing.
                    continue
                if gap.prints and not printed:
                    return gap.name
                text = rewritten if printed else self.rewritten_singly(gap, text)
                if self.findings(text, case.after):
                    return gap.name
            if text == before:
                break
        return None

    def rewritten_singly(self, gap: Gap, text: str) -> str:
        """The form rewritten only where the body still prints without it: elsewhere the pattern met another one."""
        for match in reversed(list(gap.matches(text))):
            candidate = text[:match.start()] + match.expand(gap.neutral) + text[match.end():]
            try:
                text = candidate if self.prints(candidate) else text
            except subprocess.TimeoutExpired:
                continue
        return text

    def run(self, cases: Sequence[Case]) -> Report:
        report = Report()
        with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
            # bash runs while the guard reads.
            outputs = [pool.submit(output, case.text, self.root) for case in cases]
            accepted = [not self.findings(case.text, case.after) for case in cases]
            for case, passed, future in zip(cases, accepted, outputs):
                try:
                    said = future.result()
                except subprocess.TimeoutExpired:
                    report.timed_out.append(case)
                    continue
                printed = self.printed(said)
                report.counts["accepted" if passed else "refused"] += 1
                report.counts[f"{'accepted' if passed else 'refused'}, {'printed' if printed else 'silent'}"] += 1
                if passed and "syntax error" not in said and "unexpected EOF" not in said:
                    report.counts["accepted, valid"] += 1
                if passed and case.after:
                    report.counts["accepted, after"] += 1
                if passed and MARKER in said and not printed:
                    report.excused["doc-message"] += 1
                if passed and printed:
                    name = self.excuse(case)
                    if name is None:
                        report.unexplained.append(case)
                    else:
                        report.excused[name] += 1
        return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Compare the masking guard with bash on generated bodies.")
    parser.add_argument("--seed", type=int, default=548)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--guard", type=pathlib.Path, default=GUARD)
    args = parser.parse_args(argv)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as root:
        report = Comparison(load_guard(args.guard), pathlib.Path(root)).run(corpus(args.seed, args.count))
    for name, number in sorted(report.counts.items()) + sorted(report.excused.items()):
        print(f"{number:6} {name}")
    for case in report.unexplained:
        print(f"\nFALSE ACCEPT{' (after entry)' if case.after else ''}: {case.text!r}")
    for case in report.timed_out:
        print(f"\nNO END WITHIN {TIMEOUT} s: {case.text!r}")
    return 1 if report.unexplained or report.timed_out else 0


if __name__ == "__main__":
    sys.exit(main())
