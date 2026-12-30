#!/usr/bin/env python3
"""Refuse a log line, env-file or step-summary write that carries an unchecked value.

The runner reads every line a step prints as a possible workflow command, in
two syntaxes (actions/runner, src/Runner.Common/ActionCommand.cs, read from
source, not measured on a runner):

  * `::<command> <props>::<data>` -- only when the line, after leading
    whitespace, STARTS with `::` (TryParseV2);
  * `##[<command> <props>]<data>` -- ANYWHERE in the line (TryParse, which
    runs when the first one does not match).

So a value that a caller (`inputs.*`), a draft or API response, or repository
content controls starts a command of its own if it carries a line end followed
by `::warning::...`, or `##[warning]...` without any line end at all. Written
as `name=$value` to `$GITHUB_OUTPUT`, a line end adds an output entry. #491
masked one such line in reusable-release-publish.yml; #492 found the rest of
the class in it and in its siblings. This script refuses the class.

Predicate: EVERY line of a `run:` body that

  * emits a workflow command (it carries `::<command>::` or
    `::<command> <params>::`),
  * writes to `$GITHUB_OUTPUT`, `$GITHUB_ENV`, `$GITHUB_STATE` or
    `$GITHUB_PATH` (`>`, `>>`, `>|`, `>&`, `&>`, `tee`, `dd of=`) -- a `{
    ...; } >> "$GITHUB_OUTPUT"` group and a heredoc written there count line
    by line; a heredoc ends only on a line that is exactly its delimiter
    (after stripping leading tabs for `<<-`), as in bash, so `  PY` or `PY `
    is a line of it -- or
  * prints to the log: a shell `echo`/`printf` statement whose output is not
    redirected to a file nor piped into commands the last of which sends its
    own stdout into one (`| tee out.log`, `|& cat` print it to the log, #513;
    `| sed p`, `| grep x` too, and a print at the end of a pipeline, `true |
    echo "$V"`: what the last command writes reaches the log, #515) --
    but for a print in an earlier stage that sends its own stdout to stderr,
    another descriptor or a standard stream, which prints to the log
    whatever the last command does (`echo "$V" >&2 | grep q > f`, `|&` too:
    bash adds its `2>&1` after the stage's own redirects, #517) --, also
    inside a process substitution -- a `>(...)`, or a `<(...)` read by `cat`
    (`cat <(echo "$V")`, #515, whatever stands before the `cat` or the
    substitution: `2>&1 cat <(...)`, `< <(...) cat`, `if cat <(...)`, `env
    cat <(...)`, #566; read by cat's own redirect, as a print's, inside a
    group into a file and before a pipe into one, `{ cat <(echo "$V") >&2;
    } > f`, `cat >&2 <(echo "$V") | grep q > f`, #585), and in a `<(...)`
    no `cat` reads every print where its body sends anything to stderr, as
    in a `$(...)` below (`mapfile -t a < <( { echo "$V"; } >&2)`, #585) --
    or next to a backtick substitution, the
    line read both with it blanked like a `$(...)` (`` echo `true | tee f`
    "$V" ``) and with its text as the line's own, as before (#515) -- one after a
    prefix, by its path or with its word quoted or escaped too (`time echo`,
    `command echo`, `env X=1 echo`, `sudo -u u echo`, `xargs echo`,
    `/bin/echo`, `"echo"`, `\\echo`, `e\\cho`), and a `cat <<<` here-string,
    failing closed: every word of the pipeline that is `echo` or `printf`
    once its quotes, backslashes and path are removed is read as a print
    from there (#513), to its statement's end, which a `then` or `do` is only
    where bash reads it as a reserved word, not as an argument (`echo then
    "$V"`, #566) -- every such
    statement of the line, not only the first, each read by its own
    pipeline's redirects and those of a group, compound or subshell the line
    closes around it (`echo x > f; echo "$V"`, `echo x | tee f && echo
    "$V"`; `{ echo "$V"; } > f` is a file's, #513, but not a print in it
    that sends its own stdout to stderr, another descriptor or a standard
    stream: `{ echo "$V" >&2; } > f`, `( echo "$V" > /dev/stderr ) > f`,
    #515, before its word too, `{ >&2 echo "$V"; } > f`, nor one in an inner
    group, compound or subshell whose closer sends it there, `{ { echo "$V";
    } >&2; } > f`, `{ ( echo "$V" ) >&2 | grep q > f; } > g`, over lines
    too, #581; a group opened after a pipe, `true | { cat; } > f`, holds the
    prints after its opener; those of the stages that feed it stay on the
    log, as what it does with its input isn't read, `{ echo "$V" | { cat;
    } >&2; } > f`, and so does a print in it piped on into any command
    (`true | { echo "$V" | cp /dev/stdin "$f"; } > f`, `| sh -c 'cat >&2'`,
    `| cat`: what a command named by the search path runs, and where it
    writes, is not read) -- or that a group, compound or subshell in it
    pipes on (`true | { { echo "$V"; } | cp /dev/stdin "$f"; } > g`), or
    that a `<(...)` in it feeds a statement piped on or pipes on itself
    (`true | { cat <(echo "$V") | cp ...; } > g`, `true | { cat <(echo "$V"
    | cp ...); } > g`), or that the line starts a `coproc`, whose stdout is
    a pipe no `|` shows, or defines a function, which prints where it is
    called (`g() { echo "$V"; }; g >&2`), as every print of such a compound
    did before #581 read it (bundle review B1 and its seven rounds); and over
    lines a `{` left open after a pipe keeps the closers after it from
    taking the lines before it off the log, #581;
    `{n}> f` opens another descriptor and leaves stdout where it is, #581)
    --, the words of the
    commands it pipes into counting with it, but for a `tee`'s, which name
    files, up to a process substitution among them, whose commands print
    (`| tee >(echo "$V")`, #513) (`| cat - <(printf "%s" "$V")`; in a group
    redirected to an env file `echo a | sed "s/a/$V/"` too), also in a `{`
    ... `}` group whose
    closer pipes it into `tee` or `cat`, opened on a line of its own or not
    -- likewise a line
    of a shell heredoc (`cat <<EOF | tee out.log`; a line of one that starts
    with `#` is data, not a comment, #513; one fed to a group, compound or
    subshell on its closer whose commands send their own stdout to stderr,
    another descriptor or a standard stream, `{ cat >&2; } <<EOF > f`, the
    group opened on an earlier line too, #517; one fed to a group whose
    commands write an env file is read as an env-file heredoc, and one fed
    to a group that writes the summary as a summary heredoc as well, `{`,
    `cat >> "$GITHUB_OUTPUT"`, `} <<EOF > f`, #517 -- and a line with a
    here-string or a `< <(...)` fed to a closer -- after `}`, `done`, `fi`,
    `esac` or a subshell's `)` and its redirects, `( cat >&2 ) > f <<<
    "$V"` -- of a group that does any of these is a log line, read whole by
    the log rule, every input of the line counting, #517, whatever other
    print the line holds, `( cat >&2 ) <<< "$V" > f; echo a`, inside a
    substitution too, `x=$( ( cat >&2 ) <<< "$V")`, and where the closer's
    own redirects or pipes after the input send its output to stderr, `(
    cat ) <<< "$V" >&2`, `{ cat; } <<< "$V" | cat >&2`, #585) --,
    a Python
    `print(...)`, `raise SystemExit(...)` or `sys.stdout/stderr.write(...)`, a
    Node `console.*(...)` or `process.stdout/stderr.write(...)` -- stdout
    counting when the heredoc's own stdout is not redirected or is piped into
    a command (`| cat`, `|& cat`, `| tee out.log`, also `| tee -a
    "$GITHUB_OUTPUT"` or the summary, which tee writes and the log both),
    also where the heredoc is opened inside a group whose closer pipes it
    (`} | tee -a "$GITHUB_OUTPUT"`; the `{` on the heredoc's line or a line
    of its own), or where its opener writes only another
    file descriptor into an env file (`2>> "$GITHUB_OUTPUT"`, #513); a stdout
    print into a plain file is not read. A redirect to `/dev/stdout`,
    `/dev/stderr`, `/dev/fd/1` or `2`, `/proc/self/fd/1` or `2`, or into a
    process substitution (`> >(cat)`) is the log, not a file (#513), in
    shell and on a heredoc's opener alike -- and so is, since #517, every
    stdout target (after `>`, `>>`, `>|`, also on a statement inside a
    group, compound or subshell and on a pipeline stage, `to_std_stream`)
    -- and, on such a statement, every file a `tee` writes and the `of=`
    of a `dd` (`{ echo "$V" | tee "$f"; } > f` with `f=/dev/stderr` or
    `f=$GITHUB_ENV`, `| dd of="$f"`; `tee` and `dd` by their word with its
    quotes and backslashes removed, `\\tee`, `"dd"`, `sudo tee`, see "Not
    covered"; `&>` among its operands a redirect; a word that names one but
    for an expansion (`tee$x`) or holds a quoted space, a word
    cut by a `(` or a quoted
    `of=` fails closed, bundle review B1, `command_targets`) --
    the guard can't read as a plain file with certainty (`unreadable_target`):
    one with a glob character (`/de?/stderr`) or a leading `~`; a literal, read with its
    quotes and backslashes removed and `//` and `/./` collapsed
    (`/dev/std"err"`, `\\/dev/stderr`, `//dev/stderr`), below `/dev` but
    `/dev/null`, below `/proc` or climbing there by `..`; and one with an
    expansion unless the whole word is an env file or the summary in the
    spelling the env-file and summary rules read (`"$GITHUB_OUTPUT"`, one
    quote at most on either side; `""$GITHUB_OUTPUT` is unreadable), or one
    plain `$name` or `${name}` of a name the body assigns only `$(mktemp
    ...)` (options and literal arguments, no command list, and no function
    or alias `mktemp` in the body in the spellings the guard reads, see
    "Not covered") or a literal plain path -- not an env file's or the
    summary's variable (`f=$GITHUB_OUTPUT`), an assignment of which holds
    for every shell line that expands the name (#586, as for the constant
    rule) -- and never empties or rebinds
    otherwise in the spellings the guard reads (`unset`, `local x`,
    `declare -n`, `printf -v`, `read` -- quoted, escaped, subscripted, under
    an attribute that changes the value, a quoted binder assignment
    (`declare -g "f=..."`), an assignment in the text of an `eval` or a
    trap, and none named at run time, by a command word built at run time
    (`$u`, `${x}unset`) or through an alias, #520; see "Not covered"), or
    the word starts with
    `$RUNNER_TEMP/`, `$GITHUB_WORKSPACE/`, `$GITHUB_ACTION_PATH/` or
    `$RUNNER_TOOL_CACHE/` -- one neither the body (`unset` and `local`
    included, in those spellings) nor the step's `env:` sets -- followed by
    a literal rest without `..`:
    `f=/dev/stderr` then `> "$f"`, `> "$OUT"` from `env:`, `> "/$p/x"`,
    `f=(/dev/stderr)`, `> "$1"`, `> "$(cmd)"`. What takes a line off the log
    -- a file redirect, a pipe -- is read only on the line without its
    trailing comment, what keeps it there on the whole line (#517): `echo
    "$V" # > f` and `echo "$V" # | grep q > f` print to the log, `echo "$V"
    > f # >&2` is read as before; so is a redirect of another
    file descriptor (`2>> err.log`, `2> f`: the second `>` of `2>>` is no
    stdout redirect, #515) and a duplication of stdout after the last file
    redirect (`> f >&2`), on a print, a here-string, a group's closer and a
    heredoc's opener. Such a print is read as strictly as an env-file line
    (below, #511): every print call on the line, every argument that is not
    one plain string literal, `end=`, `sep=` and the continuation lines of
    the call, which tell its stream as well (`file=sys.stderr` on one makes
    the call a log print, whatever the heredoc's stdout does; a comment in
    the call -- Python's `#`, Node's `//` and `/* */` -- is skipped, so a `)`
    in it doesn't end the call, #513) --
  * is a line of a Python or Node heredoc whose stdout goes to one of the
    env files above (#507): redirected there (`>`, `>>`, `>|`, `>&`), piped into
    `tee` with the file among its arguments (`tee -a`, `tee --append`, `tee
    -ai --`, `tee -a /dev/null "$GITHUB_OUTPUT"`) or into `dd ... of=`, or
    opened without a stdout redirect of its own inside a group or compound
    redirected there -- every line of it,
    read as strictly as a step-summary line (below): every print call on
    the line (`print (` and every `console` method included), every
    argument of a stdout print that is not one plain string literal,
    Python's `end=` and `sep=`, the continuation lines of a call not closed
    on its line (up to JOINED_LINES of them), and every f-string or template-literal part outside a
    stderr print -- a field nested in a format spec too (`{len(p):{p}}`: `p`
    sets the fill, a line end included, and the width; #513) -- must be
    `shown(...)` -- with the canonical definition in
    that heredoc -- or `len(...)`, or a name on ALLOWED. So `"v=" + p`,
    `"v=%s" % p` and `.format(p)` are findings there; its stderr prints are
    log lines, read as above, unless the line that opens the heredoc sends
    stderr into an env file as well (`2>>`, `&>`/`&>>` or `>&` there, or
    `2>&1`, `2>&01`, `2>/dev/stdout`, `2>/dev/fd/1`, `2>/proc/self/fd/1` or
    `|&` with stdout going there): then they are read as strictly as its
    stdout prints --

and interpolates a value. Each interpolated name must be one of the list
below -- the same list for a log line and an env-file write, in shell and in
a Python or Node heredoc alike, since what an env file must not get from a
value is a line end, and the mask turns every one into `?`:

  * masked at the print by the canonical helper, which turns control
    characters into `?` and every `##[` into `#?[`: `$(shown "$name")` in
    shell, `shown(...)` in a Python or Node heredoc -- and only where the body
    or heredoc defines `shown` exactly that way (SHELL_SHOWN, PY_SHOWN and
    PY_SHOWN_RETURN, JS_SHOWN) -- in Python with PY_SHOWN_RETURN as the
    first line of the body that isn't blank or a comment, and no decorator
    above the `def` (one continued over bracketed or backslash-joined lines
    too: `@(lambda f:`, `    str)`, its brackets counted outside strings and
    comments: `    "(" and str)`, `    str)  # (`, and none proven through a
    line with a quote: `    f"{"("}" and str)`) -- and nothing else there binds the
    name (#513): in shell no other definition (wherever `shown()` or
    `function shown` stands after a blank or an operator: `a) shown() {`,
    `then shown() {`, `! shown() {`, `time shown() {`), `unset`, `alias` or `declare -f`/`export -f` of
    `shown` -- its name quoted or escaped too, as bash removes the quotes
    (`alias sh''own=...`, `alias "sh"own=...`, `alias \\shown=...`, `eval
    "sh""own() ..."`), and any `alias`, `unalias`, `unset` or `-f` whose
    words hold an expansion, a brace or a glob (`alias s{h,}own=...`,
    `unset -f "$n"`), which can build the name at run time (#515), and no
    mention of `BASH_ALIASES`, whose elements are the aliases
    (`BASH_ALIASES[shown]=echo`, #520); in a Python or Node heredoc no mention of `shown` other than a
    call of it (`shown = str`, `shown: T = ...`, `shown := ...`, `import ...
    as shown`, `from ... import shown`, `for shown in`, `with ... as shown`,
    a second `def shown`, `let`/`var shown`, `function shown`, a parameter).
    Only those exact lines are the helper's own: a line that merely starts
    `def shown(` is read like any other, prints and all;
  * assigned from such a masked expansion (`x=$(shown "$x")`) by a
    statement that dominates the print (#507): the block holding the
    assignment -- an `if` branch, a loop body, a `case` arm, a `{ ...; }`
    group, a `( ... )` subshell, a function body, or the body itself --
    also encloses the print, and walking back from the print to it meets no
    assignment to the name that isn't masked (one on the print's own line
    counts as met). "The print" is the statement that expands the name --
    each one, where several on the line do -- not the line: in `true; while
    ...; do echo "$x"` the echo sits in the loop, in `f() { echo "$x"; }` in
    the function body; a heredoc's lines belong to every statement of the
    line that opens it. A masked assignment in a block that doesn't enclose
    the print is passed over, not counted. The assignment must be a
    statement of its own, run unconditionally where it stands: not after
    `&&` or `||` -- also not at the start of a line after one that ends in
    `&&`, `||`, `|` or `|&` --, not in a pipeline or in the background, not a
    prefix of a command (`x=$(shown "$x") cmd` sets x for cmd only), not
    after a `(` on the same line (see the constant rule), not to an element
    (`x[1]=$(shown "$x")` sets one element, `$x` is `x[0]`: it is an
    unmasked assignment -- also through `declare`/`typeset x[0]=...`, and
    with a nested subscript, `x[${a[0]}]=...`), and the last assignment
    to the name on its line. Since a function body runs where
    the function is called, not where it stands, a print inside one the
    mask is outside of is not covered, and an unmasked assignment to the
    name inside a function body the print is outside of voids every mask of
    the name for that print (a `local` one included). Nor is a print covered
    that an unmasked assignment follows inside a loop enclosing the print
    but not the mask (the next pass prints it). Blocks are read statement by
    statement from their keywords (`if`/`then`/`elif`/`else`/`fi`, `for`/`while`/`until`/`select`
    ... `done`, `case`/`;;`/`esac`, `{`/`}`, `(`/`)`); in a `case` a `)`
    ends a pattern only where something stands before it on its segment --
    a pattern is never empty, so a `)` alone closes what the guard didn't
    see open, as at top level (see below); and a line that leaves a `$(`,
    `<(` or `>(` open -- a substitution over lines -- leaves the body
    unattributed wherever its `)` stands (`x=$(shown "$x"))` closing it
    reads like a pattern, #513). A function body is
    the compound command after `f()`, `f ()` or `function f` [`()`] --
    before an empty `()` any single word is a function's name (`x@y()`,
    `a/b()`, `f+()`), since bash takes it as one --
    wherever it opens (same line or a later one) and whatever it is (`{
    ...; }`, `( ... )`, `if`, a loop, `case`). Where a closer has no
    matching opener, a block stays open -- a quoted string over several
    lines can read that way -- or a function definition has a
    body the guard doesn't read, no block is attributed in that body and no
    masked assignment covers anything there (errs towards a finding);
  * refused earlier in the same body by the canonical check
    `if [[ "$name" == *[[:cntrl:]]* || "$name" == *'##['* ]]; then`, whose
    then-branch holds an `exit` statement at its own level (not in a comment,
    a string, a subshell, a nested block or an else-branch), and with no
    assignment to the name anywhere after the check (a loop could reach one
    before the print);
  * constant by construction: every assignment in the body, or the step's
    `env:` value, is a literal -- or a string built only from literals and
    names that pass this list themselves (a message assembled from a refused
    tag) --, and for a name the step's `env:` doesn't set, one of them holds
    where the name is used (#586, `Holding.held`): an earlier step's
    `$GITHUB_ENV` line may have set it, so where the body hasn't set it yet
    it holds that value. An assignment holds where it always runs before
    the use -- an earlier line or statement, not after `&&`/`||`, in a
    pipeline or in the background, not a prefix of a command, not in a
    backtick -- in blocks that all enclose the use; or an `if` with an
    `else`, or a `case` with a `*` arm, holds before the use, every branch
    of which sets the name or leaves (`exit`, `return` in a function body).
    A loop body's assignment holds for its lines below it, not for those
    above it (the first pass reads the value from before); a function's
    body is read where it stands, so an assignment before the definition
    holds for it, one after it or inside another body doesn't. Where the
    blocks can't be attributed nothing holds, but a `$(` or a quote over
    lines is read as one line (`joined_runs`). Text in quotes, in a
    `$(...)` or in a comment shaped like an assignment (`echo "; f=a"`,
    `echo "then x=a"`, #586) is no literal and holds nothing: it is read as
    an assignment of unknown value, so a quote the guard misreads fails
    closed. A command substitution never is constant, nor a target of `read` (every
    name-shaped word after it, an option's argument too), `mapfile`,
    `readarray`, `getopts`, `let`, `for` or `select`, nor an assignment in a
    `( ... )` subshell (it doesn't reach a print outside it; one after a
    `(` on the same line -- inside a case arm's `(pattern)` too, as in
    `case a in (x=lit) ...` -- is never read as a literal, while one after
    the pattern's closing `)`, as in `(a) mode=fast ;;`, is a statement of
    the arm and is), nor assignment words before a command (`a=1 x=lit cmd`
    sets x for cmd only); `x+=...`, `x[0]=...` and `x[${a[0]}]=...` count as
    assignments (after `declare` or `typeset` too), and
    so does a second assignment word (`a=1 x="$v"`), one after `typeset`,
    `time`, `elif`, `while`, `until` or a case pattern's `)` (`a) x="$v"
    ;;`); `(( x==1 ))` is arithmetic, not one. Since #520 no name is
    constant in a body where any name may be set at run time
    (a binder's target or a command word built at run
    time, `declare -g "$n=..."`, `printf -v "$n"`, `$e -g x=...`, an
    `alias` definition or any mention of `BASH_ALIASES`, a trap of code
    built at run time, an `eval` or a trap nested deeper than EVAL_DEPTH;
    `Bindings.rebound`);
  * numeric by construction: `${#name}`, `${#name[@]}`, `len(...)`;
  * on ALLOWED below, whose every entry states why the value is constrained.

Four rules hold per line, whatever its names:

  * a log line must not BEGIN with an interpolated value: the runner trims
    leading whitespace before it looks for `::`, and no mask touches `::`. A
    literal with a non-space character must come first (`echo "x $v"`,
    `printf 'gh: %s'`, `print(f"  - {v}")`); the few lines that start with a
    value are on ALLOWED under the name `<leading value>`, with the reason.
    In shell it holds for every print of the line whose output reaches the
    log, and on a line where anything pipes into `tee` or `cat` -- which
    print it to the log, an env-file or summary write too -- for every
    `echo`/`printf` word of the line, after a prefix (`command echo`, `time
    echo`), quoted or escaped (`"echo"`, `\\echo`) or inside a group,
    subshell or compound (`echo a; { echo "$x=1"; } | tee -a
    "$GITHUB_ENV"`) as well, failing closed (#513). A shell print is read
    as bash passes its words (`PrintArgs`, #515): quotes removed, an
    expansion as a value, a redirect dropped with its target wherever it
    stands (`echo >&2 "$v"`), and as `echo` -- its words joined by a space
    -- or `printf` prints them: the format after `--`, quoted or not
    (`printf %s "$v"`), the arguments formatted in, so the rule holds after
    every line end the format or an `echo -e` holds as well (`printf
    'x\\n%s'`, `\\r`, an octal or hex escape), and a `\\t` counts as space
    (the reading before #515 holds alongside it).
    In a Python or Node heredoc this holds for every log print call on the
    line (#511), each taken to start a line, and after every line end the
    printed text holds: a line-end escape in a literal (`f"ok\\n{v}"`;
    Python's `\\U0000000a` too, and a `\\N{...}` whose name Python resolves
    to a line end, in any case or by an alias: `\\N{nl}`, `\\N{cr}`), a
    `sep=` that holds one, a value joined by `+` to a literal that ends in
    one; the parts formatted in by `%`, `.format(...)` or a Node `console`
    `%s` count as values;
  * `$(shown "...")` must not sit directly next to a literal `#` or `[` or
    another `$(shown "...")`, quotes in between included -- `'#'` followed by
    a masked `#[x` re-forms `##[` (`<mask seam>`);
  * a line written to `$GITHUB_ENV`, `$GITHUB_OUTPUT`, `$GITHUB_STATE` or
    `$GITHUB_PATH` must not BEGIN with an interpolated value, masked or not
    (`<env line start>`, #515): the runner takes the text before the first
    `=` (or `<<`) as the entry's name and a `$GITHUB_PATH` line whole as a
    directory, so even a masked value there names the entry (`BASH_ENV=...`,
    `NODE_OPTIONS=...`, another output) or the path, and a value that is a
    whole line can end a multi-line `name<<EOF` value early. Read as the
    log rule reads a print, after every line end it writes (`printf
    'k=v\\n%s\\n'`), for every `echo`/`printf`/`cat <<<` of a shell line that
    writes an env file anywhere (a redirect, `tee`, `dd of=`) or stands in a
    group or compound redirected or piped to one, for every line of an
    unquoted shell heredoc written there (one that starts with `$` or a
    backtick after leading whitespace), and for every print call of a
    Python or Node heredoc that writes there (stdout, and stderr where the
    opener sends it there too). `echo "k=$(shown "$v")"` passes; the lines
    that begin with a constrained value are on ALLOWED under that name;
  * printf and `echo -e` must not read backslash escapes in an interpolated
    value, masked or not (`<escape expansion>`, #515): a value in printf's
    format (`printf "$(shown "$v")"`, `printf -- "x $v\\n"`), a `%b`
    conversion of a value (`printf 'x %b' "$(shown "$v")"`) or an `echo -e`
    of one -- on every `echo`/`printf` word of a log or env-file line. The
    mask turns a line end into `?`, but a `\\n` -- a backslash and a letter
    -- is no control character, and printf turns it into a line end after
    the mask. Pass the value to `%s` under a literal format.

A substitution runs where its line does (#515). A print inside a `$(...)`
or backtick substitution whose body sends anything to stderr, another
descriptor or a standard stream (`x=$(echo "$V" >&2)`, ``x=`printf '%s' "$V"
> /dev/stderr` ``, `x=$(echo "$V" | cat >&2)`), also inside a process
substitution of the body (`x=$(cat <(echo "$V" >&2))`, #585), is a log print, with the
line-start rule, also inside a group redirected into a file and beside a
redirect of the command it stands in, which bash applies only after the
substitution ran (`x=$(echo "$V" >&2) 2> f`, `true "$(...)" 2> f`); a summary
write inside any substitution (`x=$(echo "$V" >> "$GITHUB_STEP_SUMMARY")`,
`` `... | tee -a "$GITHUB_STEP_SUMMARY"` ``, `cat <(echo "$V" >> ...)`) is
read by the summary rule as a line of its own; a print inside one that
writes an env file itself by the env-file line-start rule (`x=$(echo
"$(shown "$V")" >> "$GITHUB_ENV")`); and printf's or `echo -e`'s escapes
in a value inside any substitution of a sink line by the escape rule (`echo
"x $(printf "$(shown "$V")")"`: the line end lands in the captured text).
On a line of an unquoted shell heredoc, which the shell expands wherever the
heredoc goes (`cat > f <<EOF`), a substitution that prints to stderr or
writes an env file makes the line a log or env-file line, read whole --
such a print to stderr by the line-start rule too --, and one that writes
the summary a summary line; a `$(` or backtick such a line leaves open
goes on over the heredoc's lines to its close, each of them read so
(`$(`, then `echo "$V" >&2`, then `)`, #582), a comment in it running to
its line's end (`$(echo a # )`); where the guard can't tell the close --
a `case` in it or more than JOINED_LINES lines -- every line to the
heredoc's end is read so. Inside double quotes the word of a `${x:-...}`,
`${x+...}` or `${x=...}` expands with its single quotes as characters
(`"${x:-'$V'}"`, #582). In a backtick substitution
a `\\$` is a `$`, as bash reads it there (`` x=`echo "\\$V" >&2` ``,
#582). A `${...}`, a `$(...)` and a `<(...)` or `>(...)` end at the
closer outside their quotes (`${x:-'}'}`, `<(echo "a ) $V")`, `$(:
")")`, #582), a `$(...)` in their double quotes read to its own closer
(`$(: "$(: ")")")`). A backslash at
the end of a comment is the comment's (`echo a > f # b \\`): the next
line is a statement of its own (#582). In a heredoc the shell expands,
a line ending in a line continuation joins the next one, so that one is
no delimiter (`a \\`, then `E`, #582); in a body with a heredoc opener a
line continuation splits (`cat <\\`, then `<E`), no ALLOWED entry's check
counts (#582).

Two rules hold on every shell line, whatever its output does (#515):

  * a value must not be an argument of a numeric conversion of bash's
    printf -- `%d`, `%i`, `%o`, `%u`, `%x`, `%X`, `%e`, `%f`, `%g`, `%a`,
    `%c`, a `*` width or precision, `%(...)T` and any conversion but `%s`,
    `%q` and `%b` -- unless masked, refused before or constrained as above:
    printf names a word it can't read as a number in its error, on stderr,
    so `printf '%d' "$V" > f` prints `printf: Z` and, after the value's line
    end, `::error::...` to the log. Every printf word of the line counts
    (`printf -v` too), and of every substitution on it or on a line of an
    unquoted shell heredoc; a format that holds a value makes every
    argument one, failing closed;
  * a line that runs `eval` -- a word that is `eval` once its quotes,
    backslashes and path are removed, on the line or in a substitution of
    it or of an unquoted shell heredoc's line -- must not hold a value
    anywhere (`<eval>`): eval reads its words as shell code again, so a
    `;`, a quote or `$(...)` in a value runs, masked, refused before or
    not, and a value in single quotes expands there (`eval 'echo "x $V"'`).
    Only names constant by construction pass -- read with their single
    quotes expanded too (`cmd='echo "$V"'; eval "$cmd"`) -- or numeric ones;
    an indirect expansion (`${!n}`) is refused; a line on ALLOWED under
    `<eval>` passes with its reason.

A line of a Python or Node heredoc whose delimiter is unquoted (`<<PY`, not
`<<'PY'`, `<<"PY"` or `<<\\PY`) must not hold `$` or a backtick, wherever the
heredoc's output goes (`<unquoted heredoc>`): the shell expands both before
the interpreter reads the line, so a value lands in the code itself, which
the Python or Node reading doesn't see.

A line of a shell heredoc whose delimiter is unquoted is read as bash
expands it: a quote there is a literal character, so `'$v'`, `'${v}'`,
`'$(cmd "$v")'` and a backtick between single quotes expand, on a log, an
env-file and a summary line alike (`cat >> "$GITHUB_OUTPUT" <<EOF`, then
`k='$v'`, #515); only a backslash keeps a `$` literal there (`\\$v`). The
lines of one with a quoted delimiter (`<<'EOF'`, `<<"EOF"`, `<<\\EOF`) expand
nothing and are data.

A heredoc opener whose delimiter is quoted in part (`<<"E"OF`, `<<P"Y"`,
`<<E\\OF`), each part letters, digits, `_`, `.` and `-`, is refused
(`<heredoc delimiter>`, #515), whatever the heredoc feeds: bash ends it on
the whole word with its quotes removed (`EOF`, `PY`), the guard would read
only the first part (`E`, `P`) and every line after the heredoc as its body
-- as data, unread, after a quoted first part. One whose backslash quotes
another character (`<<E\\ F`, `<<'E'\\'`) is refused by the check that
follows (#542). So, on the opener's line, is one whose delimiter holds a
`$`, a backtick (`<<$E`, ``<<`true` ``, `<<E$x`, `<<'$E'`) or a
backslash-quoted character other than a letter, digit, `_`, `.` or `-`
(`<<E\\ F`, `<<E\\'`, `<<E\\\\`, `<<'E'\\'`, #542), or doesn't begin with a
name the guard reads -- a letter or `_`, then letters, digits, `_`, `.` or
`-`, bare, after one backslash or as the whole text of one pair of quotes
(`<<1E`, `<<{E}`, `<<!`, `<<'E F'`), #532: bash ends it on the word as
written, the guard reads no heredoc there or one that ends on its first
part (`E`), and so the heredoc's lines as statements -- one that looks like
an opener (`: <<'Z'`) as a heredoc of its own, the lines after it as that
one's body. A `<<` that is text or a shift to bash (`stray_at`) opens
nothing and isn't read so. So is such a delimiter a line continuation
splits from its `<<` or in itself, read on the line as bash joins it
(STRAY_TIGHT; `cat <\\`, then `<$E`; `cat <<E\\`, then `$x`; #542). So,
#552, is one whose word runs on past the name the guard reads: by
another character than a letter, digit, `_`, `.`, `-`, a quote or a
backslash (`<<E{x}`, `<<E@`, `<<E:`, `<<E/x`, `<<E[x]`, `<<E*`, `<<E?`,
`<<E^`, `<<E]`), by a `<(` or `>(` (`<<E<(x)`, `<<E>(x)`), or by a
quoted part that holds another character than a letter, digit, `_`, `.`
or `-` (`<<E" F"`, `<<E'x y'`; `<<E"\\a"`, whose backslash bash keeps
between double quotes): bash ends the heredoc on the whole word (`E{x}`,
`E<(x)`, `E F`, `E\\a`), the guard on the name (`E`), and so read a line
between the two (`E{x}`, then `echo "$V"`, then `E`) as heredoc data
where bash runs it. A blank or one of `|&;()<>` ends the word, in bash as
in that reading, but for a `<` or `>` right before a `(`: a process
substitution, which goes on with the word (`<<EOF)`, `<<EOF;`,
`<<EOF&&`, `<<EOF|tee f`, `<<EOF>f`, `<<EOF>>f`, `<<EOF 2>&1` and
`<<EOF<<<x` end on `EOF`). So, #557, is a word whose name a `]` follows,
also one that closes a `[` the text before the `<<` left open: `echo
a[1<<true] > f` ends on `true]` in bash, `echo [<<E]{x}` on `E]{x}`, `:
>f a[1<<'true']=x` on `true]=x`, the guard's name on `true` and `E` (#523
read them so until #557). A `<<` inside a subscript or arithmetic bash
reads as a shift (`a[1<<E]=x`, `a=([1<<E]=x)`, `${a[1<<E]}`, `$[ 1<<E
]`) opens nothing and isn't read so (`stray_at`).

A line that opens more than one heredoc, or where the heredoc's
destination would be read from another statement's redirect, is refused
(`<heredoc opener>`, #515), whatever the heredoc feeds: a heredoc is read by
its opener's whole line, so `cat <<EOF; true > /dev/null` would read as a
heredoc into a file, though its lines go to the log, and of `cat <<'A' >
/dev/null; cat <<EOF` (`cmd <<A <<B`) only the first would be read, the
lines of the later one as shell statements. Refused are: a second `<<` on
the line; another statement -- after `;`, `&&`, `||`, `&` or a subshell's
`(`/`)` -- whose redirect changes how the heredoc is read, but for the
closer of a group, compound or subshell the heredoc is opened in (`{ cat
<<EOF; } > f`, `if ...; then cat <<EOF; fi > f`, `( cat <<EOF ) > f` are
read as before) where the heredoc's command doesn't redirect its stdout
itself (`{ cat <<EOF >&2; } > f` is refused); and a heredoc's command that
pipes into another but sends its own stdout elsewhere (`cat <<EOF >&2 |
true`). A line whose first `<<` stands inside a quote or a `${...}`,
after a `#` that starts a comment or inside an arithmetic `((` (`echo
"use <<EOF"`, `echo ok # <<EOF`, `: $(( 1<<b ))`) opens no heredoc in
bash, whose lines up to the delimiter are statements: since #520 such a
body is read once more with that `<<` opening nothing (STRAY_SKIPPED), and
what either reading refuses is refused. So is, each in a reading of its own
taken in addition (STRAY_EXTENDED, STRAY_NESTED, #523), a body whose `<<`
stands inside a `$[` (`: $[ 1<<true ]`), after an odd run of backslashes
(`: \\<<true`: the word `<` and a redirect from the file `true`), inside a
quote or a `${` within a backtick (``: `echo "<<true"` > /dev/null``),
inside a backtick closed on the same line (``: `cat <<true` ``, whose
heredoc bash ends at the backtick's end, delimited by end-of-file), or
inside the array subscript of a name the guard reads in a command's first
position or of a word in a compound assignment (`a[1<<true]=x`,
`a=([1<<true]=x)`, also with `+=`; `echo a[1<<true]` opens a heredoc, as in
bash). A command's first position is read from the words before it: a
line's or statement's start, after an assignment, a redirect (`2>f`,
`{fd}>f`), a reserved word that starts a command (`if`, `then`, `!`,
`time`, `time -p --` ...), after `coproc NAME` up to a redirect (`coproc :
a[1<<true]=x`, `coproc N b=1 a[1<<true]=x`: bash reads NAME as the
coprocess's name), and a case pattern's `)` -- inside a `$(`, `<(` or
`>(` too, where a `case` the substitution opened and no `esac` closed yet
makes a `)` the pattern's, not the substitution's close (`: $(case x in
x) a[1<<true]=x;; esac`, then `)`); failing closed, also
after a word started in a context a line before left open (`a[1+`, then
`1]=x b[1<<true]=y`: the guard can't tell whether it was an assignment),
after a `)` that closes a subshell or nothing the guard saw open, and
after a reserved word that stands as an argument (`: coproc a[1<<A]=x`,
which bash reads as a heredoc). A line whose `<<` stands inside an
arithmetic `((`, `$((` or `$[` -- one in a backtick too, read as code --
or an array subscript that a line before left open (`(( 1 +`, then
`1<<true )) || :`; ``x=`(( 1 +``, then `1<<true ))`; `a[1+`, then
`1<<true]=x`; `a[1+`, then `1]=x b[1<<true]=y`) is refused as `<open
quote>` (`heredoc_in_carried_arithmetic`, `heredoc_in_carried_subscript`),
so is one whose `<<` stands inside a quote or `${` that a line before left
open inside a backtick (``x=`: ${y:-a``, then `<<true }`; ``x=`: "$(echo
"a``, then `<<true ")"`: bash reads the backtick's text as one, the readings
before #523 only its close; `heredoc_in_carried_backtick_text`), and so is
a line that opens a heredoc in a backtick it leaves open, where
a line before the delimiter closes the backtick (``x=`cat <<EOF``, then
`` ` ``: bash ends the heredoc at the close, delimited by end-of-file, and
reads the lines after it as statements; `heredoc_ended_by_backtick`).
And a heredoc opener's line that opens a quote, a `${`, a `$(`, a
backtick, a `$'`, an arithmetic `((`, `$((` or `$[` or an array subscript
after its `<<` and leaves it open over the line end (`cat <<EOF > /dev/null; : "`, `cat <<EOF > /dev/null; (( 1 +`, `for ((
i=0;`, `a[1+`) is refused as `<open quote>`: bash reads the lines up to the
close as that text and the heredoc's only after them, the guard the lines
after the opener as the heredoc's. A line continuation inside a word
(`x=\\`, then `1 a[1<<true]=x`; `a\\`, then `[1<<true]=x`; `ti\\`, then
`me a[1<<true]=x`) is joined by bash with nothing, by the guard's line
readings with a space, which splits the word: where the body holds one,
it is read once more (STRAY_TIGHT, `tight_lines`) with each `<<` that is
text in the line as bash joins it opening nothing, and the carried
readings above taken on those lines -- the line readings themselves
unchanged; and a `<<` or delimiter such a join splits (`cat <\\`, then
`<EOF`; `cat <<E\\`, then `F`) is refused as `<heredoc opener>`
(`split_heredoc_openers`) -- and where the joined delimiter holds a `$`
(`cat <\\`, then `<$E`; `cat <<E\\`, then `$x`) or is quoted in part
(`cat <<E\\`, then `\\F` or `'F'`; `cat <<"E"\\`, then `OF`) as `<heredoc
delimiter>`, its word read on the line as bash joins it (#542, above), as
is a joined delimiter that runs on past the name (`cat <<E\\`, then `{x}`,
`@`, `:`, `/x`, `[x]` or `' F'`, #552).
That reading finds a line by its text as the guard joins it, so another
line of exactly the same text is read joined too -- in that reading only,
and towards more findings, failing closed.

An escaped quote in an ANSI-C string (`x=$'\\''; echo "$VALUE"`, `$'a\\'b'`)
doesn't end the string, though the line readings take `$'a\\'` for a plain
`'a\\'` and what follows for quoted text. A body that holds one is read once
more, as bash reads it, with these quotes marked (ANSI_MARKS,
`ansi_quotes_marked`, #569), so every rule reads the string up to its real
close and the rest of the line as the statements they are; what that reading
refuses is refused, the readings above unchanged. The string is told where
bash tells it: not in a `'...'` or `"..."` (but in a `$(...)` or a `${x#...}`
inside one), not in a comment, not after `\\$` or `$$` (the process id, then
a plain quote), and in a heredoc's text only inside its substitutions.

A line with a carriage return is refused (`<carriage return>`, #554),
wherever the guard reads the line as code: a shell line -- each physical
line of a statement that runs over several --, a line of a heredoc whose
delimiter is unquoted, and a line of a Python or Node heredoc. bash takes a
carriage return for a character of the word it stands in, not for a blank
or a line end: `cat <<'D'\\r` ends on a line that is exactly `D\\r`, not on
`D`; `echo "$V" \\`, a carriage return, then `> f` is a print to the log
and a second command, no line continuation; `shown\\r"$V"` is no call of
the helper but one word, which bash names in its `command not found`; and
Python and Node end a line at a lone carriage return (`# c\\rprint(v)`
prints). The guard's readings split words and strip lines at any
whitespace, a carriage return included, so none of them can be relied on
to read such a line as bash does. A workflow file with CRLF line endings
isn't concerned: YAML reads a block scalar's line breaks as line feeds. A
carriage return reaches a body through a double-quoted scalar (`run:
"...\\r\\n..."`) or a shell file beside an action, whose carriage returns
are read as the file holds them: bash doesn't run a file with CRLF line
endings as written either, and in one with mixed line endings ends a
heredoc on another line than a reading with every line end a line feed
would. Read as the data it is, and not refused: a carriage return inside a
line of a heredoc whose delimiter is quoted and that feeds neither Python
nor Node (`cat <<'EOF'`, then `a\\rb`), unless it stands at the line's start
or end, blanks aside, where the guard's line readings would strip it.

Any other whitespace than a blank, a tab and a line end -- a vertical tab, a
form feed, a no-break space (U+00A0), U+2028, every character Python's `\\s`
matches -- is a character of the word it stands in to bash, in every locale
tried, where the guard's readings strip it, split at it or end a word at it
(#571). So a no-break space before `x="$V"` makes a command word of it, which
bash names with the value in its `command not found`; `export`, a blank, a
no-break space and `x="$V"` a name `export` refuses, with the value; and a
no-break space before `# ; echo "$V"` no comment. A shell statement that
holds one outside its quotes and its comments is refused (`<other
whitespace>`, `other_whitespace_lines`), also inside a `$(...)`, a backtick
or arithmetic -- in a quote, or in an unquoted heredoc's text -- and after a
backslash. Read as before: one in a quote, a comment, the text of a
`${x:-...}` or of a heredoc, where a blank is as plain a character.
In a Node heredoc U+2028 and U+2029 end a `//` comment, which the guard reads
to the line's end (`console.log('a', // c`, a U+2028, then `v)`): a line
with text after one that follows a `//` is refused as `<other whitespace>`
too, a comment-marker line as `<comment marker>` (#556, below). Python ends
no line at any of them.

The step summary is a third sink with its own rule (#506). GitHub renders
`$GITHUB_STEP_SUMMARY` as Markdown, so a controlled value there can add a
link, an image, a heading, a mention or a table cell. Every line whose output
reaches it -- a statement redirected (`>`, `>>`, `>|`, `>&`, and `1>`, `1>>`
or `>` after digits that aren't a word of their own, `a1>`, #520) or `tee`d there,
also through `> >(tee ...)` and whatever else the line holds; a statement of
a `{ ...; } >> "$GITHUB_STEP_SUMMARY"` group, of a subshell on one line (`(
...; ... ) >> ...`, every statement back to its `(`, #520), a function body (`f() {`,
`function f {`) or a `for`/`while`/`until`/`if` compound redirected or piped
into `tee` there as a whole, its opening line included, unless it sends its
own stdout into a file (to stderr or a standard stream it may still reach
the summary: `>&2` under a closer's `>&`, `> /dev/stdout`, `> >(cat)`, #513,
or a target the guard can't read as a plain file, `> "$f"`, #517) -- read
on the code, a redirect in a trailing comment taking nothing out (#517) --
and its stderr not where stdout went before (`printf '%d' "$(shown "$v")"
2>&1 >/dev/null` in a group, `if` or `for` redirected there writes printf's
error, the masked but not encoded value in it, into the summary, #517; the
target read as bash passes it, `2>&"1"`, `2>/dev/std"out"`, and failing
closed a duplication onto a descriptor other than 2, `2>&3`, `2>&$fd`, and a
target the guard can't read as a plain file but a stderr path)
-- statements split at `;`, `&&`, `||` and a background
`&` (`true & echo "$v" >> ...`, #513), openers and closers count anywhere at
statement level (`echo "$v"; } >> ...` ends its group), and a closer redirected there whose
opener the guard can't find is itself a finding (`<summary group>`); a line
that writes an env file as well is read by both rules, the summary rule
taking the statements that write the summary, and a heredoc whose opener's
line writes the summary anywhere as a summary heredoc, whatever else it
writes (`echo "x $(shown "$v")" >> "$GITHUB_STEP_SUMMARY"; echo a >>
"$GITHUB_OUTPUT"`, `for ...; do echo "$v" 2>> "$GITHUB_OUTPUT"; done >>
...`, #513); the code of an `eval` or a trap that names the summary, read
as a line of its own (`eval 'exec 1>> "$GITHUB_STEP_SUMMARY"'`, `trap 'echo
"$v" >> ...' EXIT`, #520, see the summary's harmless refusals below); a line of a heredoc written there by a bare `cat` -- read as
printed text whatever its shape (`v=$v`, `do $v`, `x ${v}`, #513) --, or a
Python or Node heredoc whose
stdout goes there (their stderr prints are read as log lines, though `2>&1`
on the opener sends them into the summary too; that isn't read) -- also one opened
inside such a group without a stdout redirect of its own -- may interpolate
only names that are:

  * encoded and wrapped at the print by the canonical helper, which turns a
    control character into a question mark and every ASCII punctuation
    character into its numeric HTML entity -- `@` followed by an empty HTML
    comment -- inside `<code>` or `<pre>`: `$(md_code "$name")`,
    or `md_code "$name"` / `md_pre "$name"` as a statement of their own, in
    shell; `md_code(...)` / `md_pre(...)` in Python, `mdCode(...)` /
    `mdPre(...)` in Node -- and only where the body or heredoc defines all of
    the helper's lines exactly that way (SHELL_MD, PY_MD, JS_MD), and nothing
    else in it defines, unsets, aliases or rebinds a helper's name;
  * assigned from `$(md_code "$name")`, a constant or such names at EVERY
    assignment in the body -- the last one by line can sit in a branch that
    doesn't run --, one of which holds where the name is used (#586, as for
    the constant rule);
  * constant or numeric by construction, as above;
  * on ALLOWED with `sink="summary"`.

`$(shown ...)`, a refusal and a log-sink ALLOWED entry don't count there: none
of them touches Markdown. Nor does the bare encoder `md_enc`: unwrapped,
`@name` and `#1` still link. A statement on such a line must be `echo`,
`printf`, `md_code`/`md_pre` or one that prints nothing (`for`, `[[`, an
assignment, ...); any other command, a pipeline, and a command substitution
other than the helper are a finding named `<command output>`, since what a
command prints is controlled text the guard can't read. In a Python or Node
heredoc, every print call on a line counts (`print (` with a space, and every
`console` method -- all but `error`, `warn`, `trace` and `assert` write to
stdout), with the continuation lines of a call not closed on its line (up
to JOINED_LINES, #513): every argument of a stdout print that is not one
plain string literal, Python's `end=` and `sep=`, and every f-string or template-literal
part on the line outside a stderr print must be a call of the helper. Whether
a print goes to stderr is read from its name or its `file=` argument, never
from other text on the line. An env-file heredoc is read the same way, with
`shown(...)` as the helper, and so are the log prints of any heredoc (#511).

A name with no assignment in the body and no `env:` entry -- a runner
variable, a positional parameter -- is a finding unless ALLOWED names it. An
ALLOWED entry that no line needs is reported too, and an entry bound to a check
(`after`, `source`) only holds while that check runs and stops the step, so the
list can't keep a reason after its check is gone.

A comment line starts with `#`; with `//` only in a Node heredoc (#543): in
bash `//bin/echo "$V"` runs `/bin/echo`, in Python a line starting with `//`
goes on with a floor division (`x = (1`, then `// 1, print(v))`), so both are
read as code. An `after` check is read with `//` starting a comment in
every language, as before #543, failing closed: such a line anchors no
check; and a `source` check is matched on a sibling step's raw lines, whose
language isn't read there: a line that starts with `//` is no check either.
The reading is line by line, by a line's first characters; a line the
language reads code on although it starts with its comment marker is refused
as `<comment marker>` (#556, `hidden_code`): one on which a block comment, a
string continued at a backslash, a template literal or a triple-quoted
string that a line before left open ends and code follows (`/*`, then `//
*/ console.log(v)`; `'a\\`, then `// b'; console.log(v)`; `'''`, then `#
'''; print(v)`), one inside a template literal's `${...}` or an f-string's
or t-string's field (`` ` ``, then `// ${console.log(v)}`; `f'''`, then `#
{print(v)}`), one past a line terminator Node reads inside the line
(U+2028, U+2029), and a Node line starting with `#` other than a `#!` as
the heredoc's first characters (a private field: `#x = console.log(v)`).
The heredoc's text is read for it with the language's strings, comments
and fields -- every reading of a Node `/` (a regex or a division) and of a
`<!--` or `-->` (a comment in a script, not in a module) kept --, and such
a line inside a block comment or a string that goes on over it (`/*`, `//
note`, `*/`; `'''`, `# heading`, `'''`) is read as the comment or text it
is. The lines are read as before otherwise, so no ALLOWED entry applies
where it didn't.

The check of an `after` or a `source` is one the guard reads as run and as
stopping the step (#572, `Checks`): naming it where nothing runs it, or where
its `exit` ends something else, constrains nothing. What counts is a list of
shapes, and whatever isn't one of them doesn't:

  * `if <test>; then ... exit ...; fi`, on one line or over several, also
    `if ! <test>`: `exit` with a literal number or none, as a statement of
    the `then` branch itself;
  * `<test> || exit 1` or `<test> && exit 1`, with nothing but `:`, `true`
    and `false` as further commands of the list;
  * at the top level of a step whose body never switches `set -e` off, where
    a failing command ends the step: a test that ends its list (`[ ... ]`
    alone), `false` in place of the `exit`, and the `if` after `: |`.

A <test> is one `[[ ... ]]`, `[ ... ]` or `test ...`, and the entry's text
holds a part of it. The check is the first command of its list, or `true &&`
stands before it; it is in no pipeline and not in the background; and each
block around it either holds the line the entry is for as well (a loop's
body: `while read -r n; do`, the check, the print) or always runs (`{ ...;
}`, `if true; then`). A body that defines `exit`, `test`, `[`, `true`,
`false`, `:`, `echo` or `printf`, reads aliases or calls `enable -` holds no
check, nor does one whose blocks the guard can't tell (`Blocks.ok`). The
structure is read once, on the statements as bash joins them over the lines
of a quote (`checks_of`).

A `source` check must run whenever its step does, or, where the reason is the
text a step writes, `source` names the write: an `echo` or `printf` into an
env file, by its text from the command word on.

Besides, as before (#558, `check_text`), the text must stand in each reading
of the body on a line other than a heredoc's the guard reads as neither
Python's nor Node's, outside a trailing comment and outside the statement of
a `:`, `true` or `false` (`: '<check>'`, `if true <check>; then`, `time -p :
<check>`, `true>f <check>`). An `after` entry holds below the block of the
first such line, and below the block of the first non-comment line that names
the check at all. The block of a check that counts ends at its own `fi`, on
one line too (`if <test>; then exit 1; fi`), whatever blocks follow (#573);
that of another `if` line naming the text ends at the next line that is a
`fi` alone, indented like it. A `source` check must stand on a line as above
in every reading `audit_body` takes of the sibling step (`body_readings`: the
sibling read as a body of its own, once for all the steps that name it), and
on one of its raw lines.

An entry, of whatever kind, counts as used where a finding it applies to is
reported by no reading `audit_body` takes of the body (#576, `Uses`). One
that applies in one reading while another reports the finding all the same,
or that frees one of two names a refused print is built from, suppresses
nothing and is stale. Two entries for one finding both count.

Selector: every `run:` step of every `.github/workflows/reusable-*.y*ml` and
of every composite action under `actions/` (its `action.y*ml` and the `*.sh`
scripts beside it; files under a directory named exactly `test` are fixtures
and skipped -- `tests/` is scanned), found by walking the files, not from a
list -- a message added to any of them is checked without anyone opting it in.

Not covered (each would need a parser this script doesn't have):

  * on a print's own command, stdout duplicated by an input operator
    (`echo "$V" > f 1<&2`, `1<> /dev/stderr`) or a numbered stdout redirect
    to a stream after a file one (`echo "$V" > /dev/null 1>/dev/stderr`; a
    piped group's closer reads both, bundle review rounds 13 and 14), an `exec >&2` inside a group sent to a file (`{ exec
    >&2; echo "$V"; } > f`), and a trace bash writes of every command
    (`SHELLOPTS: xtrace` in an `env:`, `shell: bash -x {0}`, `set -x` or a
    DEBUG trap on an earlier line), and a print word an earlier line
    redefines (`echo() { ...; }`, `alias echo='>&2 echo'`) in a group piped
    on and sent to a file (`true | { echo "$V" 1<&2; } > f`) -- read the
    same before the bundle review of #582 (rounds 5 and 8). Before #581 a
    group opened after a pipe was refused as a whole, harmless or not, which
    refused these forms too; #581 reads such a group's redirect, and these
    forms are left to the shared shell reader this guard lacks.
    Left to it as well, and refused before #581 for the same reason: a
    quoted or escaped descriptor on a redirect before the print word in such
    a group (`true | { >&"2" echo "$V"; } > g`, `1>&"2"`, `>&\\2`), a
    redirect of its closer that a line continuation splits (`true | { echo
    "$V"; } >\\<newline>&2`), and its target set anew by a sourced
    here-string after an assignment the guard reads (`f=g; source /dev/stdin
    <<< f=/dev/stderr`, then `true | { echo "$V"; } > "$f"`).
  * what another command prints -- `jq`, `git`, `gh`, `vale`, a script run
    from a file, the output of a `$(...)` substitution (its variables are
    checked, its output is not; #492 found `du` echoing a file name that way)
    -- and a print inside a `<(...)` read by a command other than `cat`
    (`diff <(echo "$V") f`, `done < <(printf ...)`): it is that command's
    input, and what the command prints isn't read, nor a heredoc fed to a
    command other than `cat` at the end of a pipeline (`true | grep x
    <<EOF`). A print, or a line of an unquoted shell heredoc, piped into
    another command is read as a log line where the last command of its
    pipeline doesn't redirect its stdout (`cat <<EOF | sed p`, #515, below);
  * a substitution inside a substitution's text that the guard doesn't
    find as one: in a `case` pattern inside a `$(...)` (`$(case x in a)
    ...`), whose `)` ends the body early, the rest is read as the line's
    (`echo "$(case a in a) echo "$V" >&2;; esac)" > /dev/null`: the stderr
    print is read as the line's text, which goes to a file) -- telling a
    pattern's `)` from the substitution's close needs reading the `case`'s
    words; and a heredoc opened inside a substitution (`x=$(cat <<EOF`), whose
    lines are read as the heredoc's own, not the substitution's (#515);
  * a duplication to stderr before the command word whose target is quoted
    or escaped (`>&"2" echo "$V"`, `>&'2'`, `>&\\2`, `1>&"2"`, in
    `x=$(...)` or a group too): bash removes the quoting before it
    duplicates, the reader of a leading redirect takes the target as written
    and finds no stderr redirect -- the same duplication after the command
    word (`echo "$V" >&"2"`) is read (review of #585; base identical);
  * a `$(` run on the lines of an unquoted shell heredoc that ends before
    bash's close, so the fail-closed reading to the heredoc's end doesn't
    apply: a heredoc opened inside the run (`$(cat <<X`, then `)`, `X`,
    `echo "$V" >&2)`), a `)` in a parameter expansion's word (`$(echo
    ${x:-)} "$V" >&2)`) and a `)` after an escaped quote in `$'...'`
    (`$(echo $'\\')'`, then `echo "$V" >&2`, `)`) -- the run is read by a
    lighter reader than a line of code, where the same forms are refused
    (#582);
  * a `{` alone on its line closed by a `}` inside a line (`{`, `cat; }`),
    in a body with a later group over lines into a file: the lines of such
    groups are paired by counting `}` at a line's start and `{` alone, so
    the later closer pairs with an earlier `{` and the lines between are
    read as the file's (`{`, `true |`, `{`, `cat; }`, `}`, `echo "$V"`, `g()
    {`, `true`, `} > f`) -- a `{` left open after a pipe on its own line
    refuses instead (#581); pairing them needs the statement reading of a
    shared lexer;
  * a leading value the line-start rule can't see: an `echo` whose first word
    is built by a command substitution or a variable holding the whole
    message, and a call site of a helper such as fork-guard's or setup-vale's
    `finish` (both on ALLOWED, read by hand); nor is the rule applied to a
    line of a shell heredoc whose destination is the log (`cat <<EOF`, then
    `$(shown "$V") x`, then `EOF`; #513): a shell heredoc often feeds a
    command's stdin (`while read`, `grep`), where a line-start rule would
    refuse harmless input, and telling the two apart needs knowing what the
    command prints;
  * a refusal that isn't at body level: the canonical `if` inside a function
    that is never called or only called through `$(...)`, inside `( ... )`,
    or inside `if false; then` -- the guard reads it as if it always ran;
    likewise a `break` (or `continue`, `return`) before its `exit`;
  * `##[` re-forming across a seam the seam rule doesn't see: a value masked
    into a variable first (`$shown_x`) and printed next to `#`, `[` or another
    masked value, or a seam built across two `printf` arguments
    (`printf '%s#' ...`);
  * line ends produced after masking by a command other than bash's own
    printf and `echo -e` (#515, above): `echo` under `shopt -s xpg_echo`,
    `/usr/bin/printf` run through `xargs` or `find -printf` with a value
    on its input, `awk`'s or `sed`'s escapes;
  * on an env-file line (#515, above): a value after a literal that is a
    prefix of a multi-line value's delimiter (`echo "k<<EOF"`, then `echo
    "E$(shown "$V")"`: `OF` ends the value early) -- the runner's
    multi-line state isn't tracked, only a value at a line's start is
    refused -- and a `$GITHUB_PATH` line with a fixed prefix (`echo
    "/opt/$(shown "$V")"`, which `/opt/../tmp` leaves a path the value
    picks), read as before; nor an env file written by a command whose
    stdout `exec >> "$GITHUB_ENV"` redirected earlier;
  * an error message other than printf's that names a value, on stderr --
    the log -- whatever the command's output does: `[[ "$V" -eq 1 ]]`,
    `test "$V" -gt 0`, `$(( V ))`, `let`, `declare -i`, `exit "$V"`, `shift
    "$V"`, `read -t "$V"`, `seq "$V"`, `cd "$V"`, a command named by a value
    (`"$V"` alone: `command not found`), a redirect to or from a file a
    value names on a command other than a print -- an input redirect (`cat
    <"$V"`, `<x="$V"`: `x=<value>: No such file or directory`) and an
    output redirect of any other command (`: >"$V"`, `true > "$V"`, `date
    >> "$V"`, `true 2> "$V"`), #532; only a print's redirect target is read
    (`echo a > "$V"`, `echo a 2> "$V"`, #517) -- and every other program's
    (#515): only bash's printf, by its numeric conversions, is read;
  * shell code built from a value other than through `eval`: `bash -c "$V"`,
    `sh -c`, `source <(echo "$V")`, `trap "echo $V" EXIT`, `xargs sh -c`,
    an alias whose text holds one (`alias x="echo $V"`, refused only where
    it voids a mask, see above), and a quoted heredoc fed to an inner shell
    (`sh -s x <<'EOF'`, `bash -s <<'EOF'`, `sh <<'EOF'`, #532): its lines
    are data to the guard, code to the shell, which runs them, `echo "$V"`
    too -- telling which command is a shell is the interpreter reading,
    left as it is;
  * a comment-marker line of a Node heredoc whose text isn't JavaScript the
    lexer reads (#556): JSX, where the interpreter takes it, holds
    text in which a quote or backtick opens nothing (`<p>`</p>`), but the
    lexer reads one there as opening a string, which a later line's real
    opener then closes to it (`` const s = ` ``, then `// ${console.log(v)}`:
    read as a comment);
  * an ALLOWED entry's check (#558, #572) on a line of the second heredoc of
    one opener line (`cat <<'A' <<'B'`), which the guard reads as
    statements: it counts, though nothing runs it -- the opener's line is
    refused as `<heredoc opener>` all the same;
  * what an ALLOWED entry's check tests (#572): that the test refuses the
    values the reason says (and not the others: `&&` for `||`), that the
    value isn't set anew below the check, and that a test with the entry's
    text in one of its words reads the value (`[ x != 'ANCHOR' ] || exit 1`)
    is the reason's, read by hand -- only a text with blanks that stand all
    inside a quote (`[ -n '<check>' ] || exit 1`) is read as a word, no
    check;
  * a check whose `exit` is replaced by code the guard doesn't read (#572):
    a function `exit` defined in a file the body `source`s or by an `eval`
    of a variable, `set +e` the same way, or a step whose `shell:` doesn't
    set `-e` where the check rests on it (`[ ... ]` alone);
  * whether the step a `source` names runs, and runs first (#572): its job,
    its place in it, its `if:` and `continue-on-error:`, a reading step with
    `if: always()`, and an `exit 0` below the line that writes the output are
    the reason's, read by hand;
  * prints the selector doesn't see: `tee` or `cat` reading a file (also one
    a group piped on wrote, `true | { echo "$V"; } > g; cat g`, refused
    before #581 only because every such group was), a
    here-string fed to a command other than `cat` (`tr a b <<<"$V"`; a
    `cat <<<"$V"` is read as a print, #513), `set -x` tracing, an EXIT trap or a function that prints and is
    called elsewhere (an `eval` defining one too; a function's `local` is
    gone where they run, #586), `logger`;
  * `exit` redefined from outside the body: an earlier step's `$GITHUB_ENV`
    setting `BASH_ENV` or an exported function `BASH_FUNC_exit%%`, so that
    a branch ending in `exit` may go on (#586, `Holding.leaves` reads only
    the body's own `exit()`, `enable` and aliases);
  * a canonical `shown` that is defined only after its first use (the guard
    checks that the body or heredoc defines it, not where), and one rebound
    in a way that doesn't name it, quotes and backslashes removed: through
    `source`, or `eval` of a variable that holds the definition (shell),
    `globals()`, `exec` or `setattr` (Python), `globalThis[...]` or `eval`
    (Node) -- nor a rebinding of a helper the canonical `shown` calls
    (`re.sub = lambda a, b, c: c`, `String.prototype.replace = ...`): the
    guard reads the definition's text, not what its calls resolve to;
  * on a log line, what block dominance doesn't read (#507): a command run
    between the mask and the print that reassigns the name in a way the
    guard doesn't see as an assignment (a script `source`d from a file)
    isn't read -- an assignment in an `eval`'s or a trap's text, `printf
    -v`, `coproc NAME`, `: "${x:=$V}"` and one through a nameref
    (`declare -n`) stop the walk back (#520), and `wait -p` and `exec
    {fd}>...` assign a number. A loop that runs zero times, a branch that
    doesn't run or a function that is never called needs no path reading:
    a mask in one covers only prints in the same block, which then don't
    run either; but a mask that an `exit`, `return`, `break` or `continue`
    skips is still read as run, which is harmless only because the same
    jump skips every print it covers. Blocks are told by keywords at the
    start of a statement, not by a parser: a keyword at the start of a
    line inside a quoted string over lines can open or close one (a body
    left unbalanced by it refuses, see above; one that happens to balance is
    read with the wrong blocks), and so can one inside a backtick
    substitution over lines -- since #520 the body is read once more with
    each statement on over the lines it leaves open as one unit
    (`quote_joined`), where such a line is text, and what that reading
    refuses is refused; a `$(...)` over lines refuses (see above). The
    summary rule reads every assignment instead;
  * `shell: python` steps and other non-bash `shell:` values;
  * in the step summary: a heredoc that opens the summary file by a path
    it doesn't get by naming `GITHUB_STEP_SUMMARY` (see the env-file entry
    below), and a summary written by a script run from a file --
    scripts/docs_freshness.py, scripts/branch_protection_audit.py and
    scripts/required_check_triggers.py encode theirs with PY_MD's helpers,
    held by their own tests, not by this guard; a helper redefined through
    `eval` or `source` (shell), `exec` or an import machinery call (Python)
    or `require`/`eval` (Node); and a `case` compound redirected there (its
    arms read as commands, so that one errs towards a finding);
  * a heredoc fed to an interpreter the guard doesn't name -- only
    `python*`, `pypy*`, `node`, `deno` and `bun` are read (`ruby`, `perl`,
    `php`, `uv run -` without the word `python`): with a quoted delimiter
    its lines are data, with an unquoted one shell text; nor a delimiter
    that starts with a digit or holds a character other than a letter, a
    digit, `_`, `-` or `.`;
  * in an env-file or summary heredoc or a log print, a bare name on a
    continuation line of a print call more than JOINED_LINES lines below
    its start; in an
    env-file heredoc, a stderr print in
    a heredoc whose stderr reaches the env file other than through a
    redirect on the line that opens it -- through a redirect of an enclosing
    group or compound (`{ ...; } >> "$GITHUB_OUTPUT" 2>&1`), an earlier
    `exec 2>> "$GITHUB_OUTPUT"`, another file descriptor (`3>>"$GITHUB_OUTPUT"
    2>&3`) or a process substitution (`2> >(tee -a "$GITHUB_OUTPUT")`): read
    as a log line only;
  * stderr written other than by a named print, which is read neither as a
    log line nor, in a heredoc whose stderr goes to an env file, as an entry
    (#513): in Python `logging.warning(p)`, `warnings.warn(p)`, an uncaught
    `raise ValueError(p)` (its traceback), `assert False, p`, `sys.exit(p)`,
    `os.write(2, ...)`, a print under a name built at run time (`say =
    vars(builtins)["pr" + "int"]`), and every print after `sys.stderr =
    sys.stdout`; in Node `throw new Error(p)`, `process.emitWarning(p)` and
    `fs.writeSync(2, ...)`. The set is open-ended: telling it apart needs a
    Python and a JavaScript parser. An alias that names `print`, `console`,
    `sys.stderr` or `process.stderr` is refused as `<unknown writer>`
    instead (`say = print`, `functools.partial(print, file=sys.stderr)`,
    `console["error"]`, `const e = console.error`, `w = sys.stderr.write`,
    `process.stderr.write.bind(process.stderr)`, #588, see below);
  * an interpreter fed by a pipe (`cat <<PY | python3 -`): the heredoc is
    `cat`'s, read as data or shell text, and the interpreter's own stdout is
    not followed; nor a redirect written before the command (`<<'PY' python3
    - >> "$GITHUB_OUTPUT"`), since the interpreter is named only before the
    `<<`;
  * an env file or the summary written by a command other than a
    redirect, `tee` or `dd of=` (`cp /dev/stdin "$GITHUB_OUTPUT"`,
    `sponge`, `install`), or by a `tee` whose arguments before the file
    hold a quoted word with a space;
  * an assignment on a later line of a `( ... )` subshell, in a body whose
    blocks the guard can't attribute: read as an ordinary one, so a literal
    there can make the name constant (one on the line of its `(` never
    does);
  * `: "${x:=$V}"`, `printf -v`, `eval` of a command's output (`eval
    "$(cmd)"`; one of a value is refused, see `<eval>` above), `${!n}`,
    `declare -n`, an alias or a
    variable holding `$GITHUB_OUTPUT` or `$GITHUB_STEP_SUMMARY`, a command
    prefix held in a variable, `node -e` / `python -c` one-liners, and
    `${!m[@]}`: the keys of an associative array (`m["$V"]=1`) aren't read
    as a reference to anything (#513);
  * in a Node heredoc, a regex literal holding `'` or `[ /*]`: print calls
    are read by quote and comment tracking, not a parser, so the literal
    opens a string or a comment and the names after it on the call are
    lost -- the line stays refused, named by the text from the literal on,
    not by those names (#513);
  * a Python or Node heredoc that opens an env file or the summary itself
    by a path it gets other than by naming the variable: a line that names
    `GITHUB_ENV`, `GITHUB_OUTPUT`, `GITHUB_STATE`, `GITHUB_PATH` or
    `GITHUB_STEP_SUMMARY` is refused (`<env file opened>`, #513), but a
    name built at run time (`os.environ["GITHUB_" + k]`), a path passed in
    from shell under another name, or one into the runner's file-commands
    directory isn't seen, and what such a heredoc writes is not read;
  * an env-file entry in the multi-line form (`name<<DELIM`, value lines,
    `DELIM`): a masked value has no line end, but a value line that equals
    the delimiter ends the entry early, so the lines after it become entries
    of their own. The guard doesn't check that the delimiter is one a value
    can't guess (the one step that writes such an entry today, in
    reusable-release-archive.yml, ends it with a kernel UUID), in shell or
    in a heredoc;
  * an array literal that spans lines (`kw=(` ... `)`): its words on the
    later lines read as statements, so a keyword there opens or closes a
    group (one closed on its own line is blanked);
  * a write to a standard stream the Python or Node reading doesn't see by
    name. A line that names `print` or `console` outside a print call the
    strict reading names (`console['log'](p)`, `out = print`, `const log =
    console.log`) is refused on every heredoc, and one that names
    `sys.stdout`, `sys.__stdout__` or `process.stdout` outside one
    (`sys.stdout.writelines([p])`, `sys.stdout.buffer.write(...)`,
    `json.dump(p, sys.stdout)`, `out = sys.stdout`) where the heredoc's
    stdout reaches the log, an env file or the summary (`<unknown writer>`,
    #513). So is, since #588, the line that takes such a stream under another
    name (`const {stdout} = process`, `process['stdout']`, `process/**/
    .stdout`, `from sys import stdout`, `getattr(sys, "stdout")`), and on
    every heredoc one that does so with stderr or with the object itself
    (`const q = process`, `require('process')` bound to another name,
    `import sys as s`, `s = sys`, `f(sys)`, `process[name]`) -- the line that
    makes the name, not the prints through it (`stream_aliases`). Not
    covered, as only running the code or following values tells it: a
    stream reached by its descriptor (`os.write(1, ...)`, `fs.writeSync(1,
    ...)`, `Deno.stdout`), a library that prints (`pprint.pprint`,
    `input(prompt)`, `sys.displayhook(p)`), a child process that inherits
    stdout, a name built at run time or written with an escape
    (`eval("pro" + "cess")`, `proc\\u0065ss`), and the object taken from
    another one that holds it (`globalThis["process"]`, `const {process: q}
    = globalThis`, `subprocess.sys`). Nor, for the same reason, the object
    or a stream reached by another call or spelling: in Node
    ``require(`process`)``, `require(('process'))`, `const r = require;
    r('process')`, ``import(`node:process`)``,
    `createRequire(...)('process')`, `process.valueOf()['stdout']`,
    `process.__lookupGetter__('stdout')()` and `process._rawDebug(p)`; in
    Python `import_module(name='sys')`, `__import__(r'sys')`, `i =
    __import__; i('sys')`, `from sys import modules as m`, `from sys import
    __dict__ as d`, `globals()['sys']` and
    `pkgutil.resolve_name('sys:stdout')`. Nor an alias in code that
    `js_code` or `py_code` takes for a regex or a string (between the `/` of
    `const x = 1. / 2; ...; const y = 3 / 1`, or the quotes of `export
    default /'/; ...; const t = '/'` and, since Python 3.12, of `x =
    f"{'"'}"; ...; y = ' '`), or a name an unquoted heredoc splits by a
    backslash at the line end (`pro\\` then `cess`, `import s\\` then `ys
    as s`), which the shell joins. A print's `file=` is read (#511): `sys.stdout` and
    `sys.__stdout__` are stdout, `sys.stderr` and `sys.__stderr__` stderr (in
    parentheses too); any other `file=` is read as stdout and as stderr both,
    so it reaches the log and, in an env-file or summary heredoc, that sink
    as well -- and so is a call whose `)` isn't found in its joined lines,
    one with a `**` argument, or one with an f-string or t-string (PEP 750,
    read like an f-string) whose replacement field holds its own quote
    (`f"{d[")"]}"`, legal since Python 3.12), whose `file=` the guard can't
    see (the `**` argument itself is read as a value, as it may carry `end=`
    or `sep=`). A text backstop fails closed where that reading and the
    text disagree: a print whose text -- from its name to its parsed `)`,
    or on to the end of its joined lines where anything but a `;` and the
    next print follows that `)` -- names `stderr` or a `file=` its parse
    doesn't read as `file=sys.stderr` is read as stdout and as stderr both
    (`sys.stderr.write` and `SystemExit` are stderr by name), and text past
    the `)` is read as one more argument, a value. An
    argument after a backslash line continuation is read as written, so
    `file=` or `**` there counts. Not covered there: `sys.stderr` rebound
    (`sys.stderr = open(...)`; a rebinding of `sys.stdout` names it, and is
    refused where the heredoc's stdout reaches a sink, see above), and a
    write to a file the heredoc opens that isn't a named print
    (`f = open(...)` then `f.write(p)`), which isn't read at all;
  * for the constant rule and the file-target trust, which branch runs:
    since #586 an assignment holds for a use only where it always runs
    before it (see the constant rule), so a pipeline (`true | N=1`), the
    background (`N=1 &`), a branch, a loop body below the use and a
    function body no longer make a name constant or a file target, nor
    does a function's `local` for a function defined in it, a declaration
    with an option other than plain attributes (`declare -p x=a`, `export
    -f x=a`), an append or an element (`x+=a`, `x[1]=a`; `x[0]=a` too, fail
    closed), or a compound that is a function's body (`f() if ...`); an
    `if false` with an `else` that assigns too, or a `case` with a `*` arm,
    holds whichever branch runs. What the guard doesn't read refuses
    although harmless (#586): a constant condition (`if true; then x=a;
    fi`), an `if`'s condition list (`if ! x=a; then`), an assignment in a
    group (`{ x=a; }`) or in a `$(...)` for a use inside it, an assignment
    after text `unquoted` misreads (a `'"'` in a backtick in double
    quotes), a pattern the guard can't read (`a|*)`, `(*)`, `"a")`,
    `$(...)`, `"a"|*)`: any quote, escape or expansion in it), a compound in a list (`true &&
    if ...`), a compound deeper than HOLDING_DEPTH blocks, a function body
    called after an assignment that follows its definition (calls aren't
    followed), any body with a `'` in a `${...}` in double quotes (bash
    opens a quote there after `#`, `%`, `/`, `^` or `,`, the guard doesn't:
    `: "${u#'}"`), a body whose blocks aren't attributed (`coproc N { ...; }`,
    `time { ...; }`, `then` right after `]]`), a name a test on a print's
    line reads (every name of the line counts) and a file target one use
    of which stands before its assignment (no file target anywhere in the
    body);
  * a redirect target that is a standard stream by a route the guard
    doesn't read as one (#517): a relative literal path after a `cd` or
    `pushd` into `/dev`, `/dev/fd` or `/` (`cd /dev; echo "$V" > stderr`), a
    literal path that a symlink makes one (`ln -s /dev/stderr f`, or
    repository content holding one), a name the guard reads as a plain file
    that is reassigned in a way it doesn't read as an assignment (`source`,
    `: "${f:=/dev/stderr}"`; `printf -v` and `-vf`, a quoted `read` target,
    a nameref to it, `declare -n r=f` then `r=/dev/stderr`, a quoted
    `declare -g "f=..."`, and the text of an `eval` or a trap are read
    since #520, see `Bindings`; one assigned only in a branch that doesn't
    run, `if false; then f=out; fi`, no longer holds since #586, see the
    constant rule), and an env-file or summary variable the body rebinds
    (`GITHUB_OUTPUT=/dev/stderr`);
  * a trusted name, runner directory or `mktemp` emptied or rebound by
    code the body doesn't hold (#517, #520): a script `source`d from a file
    or named by `BASH_ENV` in the step's `env:`, a function or alias that a
    `source`d file defines, and a program named `mktemp` put on the search
    path other than by an assignment to `PATH` in the body or the step's
    `env:` (a symlink into a directory already on it) -- the words the body
    itself holds are read with their quotes and backslashes removed, and a
    target or definition built at run time voids the trust (`Bindings`,
    #520);
  * a stream written by a command rather than a redirect (#517) -- but a
    `tee`'s files and a `dd`'s `of=` on a print's own statement, read since
    the bundle review: `tee /dev/stderr <<< "$V"` (no print word feeds the
    tee, also in a `<(...)` or a `$(...)`: `cat <(tee /dev/stderr <<<
    "$V") > f`, `f=/dev/stderr; { tee "$f" <<< "$V"; } > g`), `| cp
    /dev/stdin "$f"` and `| sh -c 'tee "$0"' "$f"` outside a compound
    opened after a pipe (`{ echo "$V" | cp /dev/stdin "$f"; } > g`; in a
    subshell or a `$(...)` opened after one too, `true | ( echo "$V" | cp
    /dev/stdin "$f" ) > g`), a `tee` the print's statement doesn't reach --
    on the next line after a trailing `|` (`echo "$V" |`, then `tee "$f"`,
    in a group into a file), after a `<&0` (`| tee <&0 "$f"`, whose `&`
    ends the statement there) or spelled other than by quotes and
    backslashes -- by a backtick (`` | `echo tee` "$f" ``), in ANSI-C or
    locale quoting (`$'tee'`, `$"dd"`), by a brace expansion (`t{e,}e`,
    `dd {of=$f,if=x}`), by an expansion inside the word (`t${x}ee`) or
    split by a line continuation across the step's
    lines, which `logical_lines` joins by a space (`t\\` then `ee`) --, `|
    xargs ... sh -c '... >&2'`, a file written and then
    printed (`echo "$V" > f; cat f`, `tee < f`, `cp f /dev/stderr` -- from a
    group or a pipe alike, `true | { echo "$V"; } > f; cat f`, #581), and a
    function that prints to stderr fed a heredoc, a here-string or a pipe at
    its call (`fn() { cat >&2; }`, then `fn <<EOF > f`): what a command or a
    function called elsewhere does with its input isn't read;
  * a redirect whose descriptor an array element names (`echo "$V"
    {a[0]}> f`): bash opens another descriptor and leaves stdout on the log,
    the guard reads `}>` as stdout's redirect into a file (#581; FD_VARIABLE
    takes a plain name only);
  * the lines after a heredoc bash ends on its opener's own line, or never
    opens (#569): one in a `$((` that bash, finding no arithmetic there,
    reads as a substitution with a `((` command in it (`$(((1))<<\\E)`,
    then `echo "$VALUE"`: the substitution's `)` ends the heredoc), and one
    on a line that is a syntax error (`a=(|<<E`, then `echo "$VALUE"`,
    which bash runs without `-e` only). The guard reads the lines up to the
    delimiter, or to the body's end, as the heredoc's; a plain
    `$((1<<2))` and a `$(cat <<'E')`, whose lines bash does read as the
    heredoc's, stand in the same places;
  * a `$'...'` string with an escaped quote in a substitution over the
    lines of a heredoc (`cat <<EOF > f`, then `$(`, then `x=$'\\'';
    echo "$VALUE" >&2`, then `)`, #569): each line of a heredoc is read by
    itself, from the heredoc's text, so this print is hidden without the
    string as well (#582);
  * a here-string or `< <(...)` fed to a group on its closer that writes an
    env file or the summary (`{`, `cat >> "$GITHUB_OUTPUT"`, `} <<<
    "$(shown "$V")" > f`): read by the log rule only, so a masked value
    passes, though neither the env-file line-start nor the summary's
    encoding rule is applied to it; and one fed to a group without any
    redirect, whose output goes to the log (`{ cat; } <<< "$V"`, `{ cat;
    } < <(echo "$V")`, `( cat ) <<< "$V"`): read as before #517, unread,
    since `while read ...; done <<< "$V"` reads the same way (#517) -- one
    whose closer's redirect or pipe sends it to stderr is read (`( cat )
    <<< "$V" >&2`, `| { cat; } >&2`, #585), but not one an enclosing group
    sends there (`{ ( cat ) <<< "$V"; } >&2`) or a `cat` prints from a
    `<(...)` (`cat <( ( cat ) <<< "$V" ) >&2`), nor where the closer's pipe,
    or a group a later stage opens, goes on on the next line (`( cat ) <<<
    "$V" |`, then `cat >&2`; `| { cat`, then `} >&2`), nor one whose group
    prints to stderr only from a substitution in it (`{ x=$(cat >&2); } <<<
    "$V" > f`): the closer's statement is read on its line, and a group's
    commands by their own redirects (#585);
  * an env file or the summary named in a spelling ENV_FILE and
    SUMMARY_FILE don't read on a group's closer or a `tee` (`} >>
    ""$GITHUB_STEP_SUMMARY`, `| tee -a ""$GITHUB_STEP_SUMMARY`): read as
    the log, not as that file, so a masked but not encoded value passes into
    the summary (#517); on a print's own redirect (`>>
    ""$GITHUB_STEP_SUMMARY`, `2>> ""$GITHUB_STEP_SUMMARY`) it is a target
    the guard can't read as a plain file, whose name is charged to the
    print, and refused;
  * a masked or refused name rebound at run time (#520): a binder whose
    target or command word is built at run time (`declare -g "$n=$V"`,
    `$e -g x="$V"`) voids every constant and the redirect target trust
    (`Bindings.unknown`, `Bindings.rebound`), but not a mask or a refusal
    before the print: which name it sets is the value of `$n` or `$e` when
    the line runs, and refusing it would mean refusing every such binder in
    a body that masks;
  * a `"` inside a backtick inside `"..."` (#520): the line's own reading
    takes the quote for the string's end, and the statement after it is
    read as part of the string (`: "`: "`"; unset RUNNER_TEMP`, `: "`:
    "`"; echo "$V"`), so neither a binding nor a print there is read. A
    quoted `(` or `)` inside a `$(...)`, `<(...)` or `>(...)` (`: $(:
    ")"); echo "$V"`), also in a `$(...)` inside its double quotes (`: $(:
    "$(: ")")"); echo "$V"`), and a quoted `}` inside a `${...}` are read
    with their quotes since #582;
  * a backtick substitution inside another one (`` x=`y=\\`echo \\\\\\$V
    >&2\\`` ``, #582): bash unescapes its text once per level, so the inner
    one runs as a substitution of its own; the line readings take its
    escaped backticks for text and read no print there -- only the escapes
    of one level are read (`` x=`echo "\\$V" >&2` ``), and reading the
    inner levels would need the substitution readers to unescape each body;
  * the callback code of `mapfile` or `readarray` (`-C "f=/dev/stderr; :"`,
    #520): run per line read, like an `eval`'s, but not read as code --
    neither its bindings nor its prints; the callback is a string bash runs
    as code, and only refusing every `-C` would close it;
  * the menu `select` prints to stderr (#520): its words (`select x in
    "$V"`) reach the log whatever the loop's stdout redirect -- they are
    read as a loop's words, not as a print;
  * the `basename` of setup-vale's pinned `install_dir` assignment
    (SETUP_VALE_INSTALL_DIR): the pin holds the assignment's text, not
    what `basename` runs -- a function, `hash -p`, `BASH_CMDS` or a `PATH`
    set before the line could print any name (#520);
  * `source /dev/stdin <<< "$V"`, `. /dev/fd/0 <<< "$V"`: code read from
    the input, like a sourced file -- its bindings (`<<< 'f=/dev/stderr'`)
    and its prints (`<<< 'echo "x $V"'`) both; what runs is the input's
    text when the line runs;
  * a variable listing: bare `env` and `printenv`, `printenv NAME`, and
    `declare`, `typeset`, `export`, `readonly` and `set` without a name to
    set (`-p`, `-x`, none; `local -p` too) print variables the line doesn't
    name, so no name is there to check. `env` and `printenv` print a value
    as it is, line ends included; the others quote it (`$'Z\\n::error::Q'`)
    but keep a `##[` (`declare -p V` prints `declare -x V="a ##[error]x"`).
    Written to the summary, `env` and `printenv` are `<command output>`,
    the others pass; written to an env file (`env >> "$GITHUB_OUTPUT"`),
    each value line becomes an entry;
  * an alias or a `BASH_ALIASES` name on the mask path spelled in ANSI-C
    quoting (`alias $'sh\\x6fwn=echo'`, `declare
    $'BASH_ALIAS\\x45S[shown]=echo'`, also through `read -r`, `printf -v`
    or `eval $'...'`; #520): it rebinds `shown` unseen, as the guard reads
    the name only in its plain spelling -- the name is what bash makes of
    the `$'...'` escapes;
  * a time bound for one constructed line: reading is linear in the number
    of statements on a line that print (`/bin/echo "$VALUE"; ` 4000 times:
    a few seconds, #553 -- the line's process substitutions, its prints and
    the statements before each one are read once per line, not once per
    pipeline of it), in the number of groups that close on a line, piped on
    or written to a file, and in how deep they nest, on one line or over
    lines (`{ echo a; } | cat; ` 4000 times: a few seconds, #564 -- what
    follows each closer is searched in one pass over the line, `LineRest`),
    in the number of `<<` on a line where they stand in a quote, a backtick,
    an array subscript or a `$[` read flat (`echo "`, then `<<a ` 2000 times, then
    `"`: under a second) -- on a line joined at a continuation inside a
    word too, read as bash joins it with the scan carried from one `<<` to
    the next (`scan_prefix`: `x=\\`, then `1 a[` and `1<<b` 2000 times: about
    a second) -- and in the number of summary writes (2000 lines
    `echo a >> "$GITHUB_STEP_SUMMARY"`: about a second), but not every line
    is: a `<<` inside a backtick followed by a comment and then only an
    escaped backtick (``: `cat <<a <<a ... # \\` ``) is read in time
    quadratic in the `<<` count, as `nested_stray` walks the rest of the line
    once per `<<` (tens of seconds at 2000; since #532 `<<$a` as well, read
    so by `unreadable_delimiter`); and, as before #523, so is a `$[`
    nested thousands of `(` deep. The shifts of a line whose words run on
    (`a[1<<b]=x ` thousands of times, also as case arms, nested in one
    subscript, in a `$((`, a `$[`, a backtick or an array literal) are
    read in linear time since #560 (`delimiter_faults`: under 8 s at
    64000, 10 s to over a minute before): `stray_at` counts what the text
    before a `<<` holds once per text (`_stray_marks`), and the walks read
    that text in place, not a copy of it per `<<` (`walk_prefix`). A line
    of many case arms (`case x in x) a[1<<b]=x;; x) ...`, then `esac`) is
    read in linear time as a whole since #567 (some 5 s at 4000 arms, 35 s at
    32000): `assignments` copied the rest of the line once per assignment on
    it, and all the text before each `!`, and reads both in place now. A `$((`
    holding many parenthesised shifts (`: $(( (1) + (1)<<b + (1)<<b ... 1 ))`)
    is read in linear time (seconds at 8000, under a minute at 64000). Neither
    is read once per `(` or `)` by `process_substitutions` any more, nor is a
    line of thousands of `)` that close nothing, read in linear time since
    #553.
    Lines of one statement each are read in linear time too, prints of a
    value included (`echo "v=$VALUE"` 32000 times, #564: `refused_before`
    walked over all the lines above each print before), under an entry with
    `after`, `source`, `line` or `assigned` as well (under half a minute at
    32000, #574: a `line` and an `assigned` were looked up in the whole body
    once per print). So are many prints in one statement of a line (`echo
    "a" ` 64000 times, also `printf "%s" "a" `, with options, after a prefix,
    piped, in a substitution or over joined lines: 10 to 30 s; 3 to 8 s at
    1000 before, four times that per doubling, #574), where every print has
    all the words after it: each word is read once (`PrintArgs`), and so is
    the text several prints end in (`without_repeated_ends`). Still read
    once per print, in quadratic time as before, are the prints of one
    statement that ends in an open quote (`echo "a" ` 2000 times, then `"b`:
    10 s -- a copy of the text starts in the quote the one before left open),
    those that each hold a redirect before a common pipe (`echo "a" >&2 `
    2000 times, then `| sed p > f`: 5 s), printfs whose formats all differ in
    their conversions (4 s at 2000) and a `${` or `$(` each print leaves open
    (`echo ${V:-a;` 2000 times: 7 s). A body where one name is assigned on
    many lines and printed on many is read in linear time since #594 (`x=1`,
    then `echo "$x"`, 4000 times: some 2 s, 47 s at 2000 before; the
    assignments in `if` or loop blocks, or masked, `x="$(shown "$VALUE")"`:
    under 10 s): the assignments to a name are read once (`built`), and so
    is where they hold (`Holding.holds_from`), not once per print. So is a
    body where the name is used on many lines that write the step summary
    (`x=1`, then `echo "$x" >> "$GITHUB_STEP_SUMMARY"`, `clean_summary`) or
    run `eval` (`eval "echo a$x"`, `constant_shell`), since #642: some 5 s
    at 4000 each, 17 s at 1000 and over a minute at 2000 before;
  * a comment inside a backtick that ends in a backslash (``x=`x=a #
    c\\``, then `a[1<<"true"]=x`; ``x=`# x=\\``, then `1 a[1<<"true"]=x`):
    bash ends the comment at the line end and reads the next line as a
    statement of its own, where the `<<` is a subscript's text; the guard
    joins the two lines at the backslash and takes the `<<` for a heredoc
    opener, as before #523 -- the joins bash makes are read from the line's
    end, not from what a backtick's text holds;
  * a redirect a line continuation inside a word splits, on a line that
    opens no heredoc (`echo "x $V" > /dev/null >\\`, then `&2`; `&\\`, then
    `>/dev/stderr`): bash joins the operator with nothing and prints to
    stderr, the line readings join with a space (`logical_lines`) and read a
    file named `&2`. The reading as bash joins (STRAY_TIGHT, #523) decides
    only where a `<<` is text, the carried readings and a split heredoc
    opener or redirect on a heredoc's line (`<heredoc opener>`); reading
    every rule on the bash join would mean a second line reading, and
    refusing such a print a finding of a kind of its own;
  * `actions/**/*.bash` and extension-less scripts;
  * `${{ ... }}` expressions in a `run:` body (a neighbouring class), and the
    non-reusable workflows.

Refused although harmless (the log rule's block dominance and the env-file
heredoc reading err towards a finding, #507):

  * a mask that runs before the print without enclosing it: in a function
    called before the print, in a `{ ...; }` group, in an `if` or `while`
    condition with the print after the compound, on the print's own line
    (`x=$(shown "$V"); echo "x $x"`) or on the line that opens a heredoc
    the value is printed in -- mask on a line of its own, in a block that
    encloses the print, instead;
  * every masked assignment in a body whose blocks the guard can't attribute
    -- also one with a `$(`, `<(` or `>(` left open on a line, a substitution
    over lines (#513): any `y=$(` or `done < <(` whose `)` stands on a later
    line voids every mask in the body, even one outside the substitution
    (`x=$(shown "$V")` on a line of its own, then `y=$(`, `date`, `)`, then
    `echo "x $x"`) -- keep a substitution on one line;
  * a mask after a subshell's `(` on the same line (`( x=$(shown "$V");
    echo "x $x" )`): an assignment after a `(` on the same line is read as
    unknown -- open the subshell on a line of its own instead -- and a raw
    assignment in a subshell the print is outside of (`x=lit; ( x="$V" );
    echo "x $x"`) still stops the walk back and voids the constant rule,
    though it can't reach the print;
  * in an env-file heredoc, and in a log print of any heredoc (#511), a
    print argument built from literals or from `shown(...)` by
    concatenation, `%` or `.format(...)` (`"v=" + shown(p)`,
    `"n=" + str(len(p))`) -- put `shown(...)` in an f-string or template
    literal instead; the finding names the whole expression, not a value
    an ALLOWED entry would name (`expr_name`: an operator expression such
    as `total + p` is named whole, also in an f-string field, so an entry
    for `total` doesn't cover the `p` in it) -- and an f-string or template part
    outside any print on such a line (`msg = f"v={p}"`), as on a summary
    line; in an env-file heredoc so is a value encoded for the entry,
    `print(f"matrix={json.dumps(m)}")` or ``console.log(`matrix=${JSON.stringify(m)}`)``,
    though JSON escapes every line end -- mask it as well, or add the name to ALLOWED;
  * a print into a file the heredoc opens itself (#511): `file=` an
    `open(...)` of any path, or a name bound to one (`f = open("out.txt",
    "w")`, `with open(...) as f`), is read as stdout and stderr both -- as a
    log line, and in an env-file or summary heredoc as an entry or summary
    line as well, since its path, its opener or a rebinding of the name can
    make it a standard stream (`open("//dev/stdout", "w")`) -- write to the
    file with `f.write(...)` of a masked value, or mask the printed value;
  * a print call's text inside a string literal (`msg = "use print(p)"`):
    print calls are found by name, not by a parser, so it reads as a print
    of `p` -- on a log line, and in an env-file or summary heredoc;
  * on a shell line where anything pipes into `tee` or `cat`, a print that
    begins with a value but doesn't feed that pipe (`echo "$(shown "$V")" >
    f; echo a | tee -a "$GITHUB_ENV"`): every `echo`/`printf` word of such
    a line is read by the line-start rule (#513) -- put it on a line of its
    own;
  * a log print that follows one on its line ending without a line end
    (`print("x", end=""); print(shown(p))`): every print call is taken to
    start a line, so a value first in it is a `<leading value>`;
  * a stdout print whose text names `stderr` or a second `file=` without
    a `file=sys.stderr` argument (#511, the text backstop): `print("see
    stderr:", p)` or `print(p)  # file=sys.stderr` with the heredoc's stdout
    into a file reads as a log print of `p`, and a print with anything but
    `;` and the next print after its `)` on the line takes that text as a
    value as well -- keep the word out of the call's line, or mask the value;
  * a mention of `print`, `console` or a stdout object outside a print
    call the strict reading names that writes nothing (`sys.stdout.flush()`,
    `"print"` in a string, an inline comment naming one), a heredoc line
    that names an env-file variable only in text (`print("set
    GITHUB_OUTPUT")`), and a mention of `shown` other than a call in a
    Python or Node heredoc (`"shown"` in a string, `f(shown=1)`) or an
    `export -f shown` in shell (#513) -- reword, or add `<unknown writer>`
    or `<env file opened>` to ALLOWED with the reason;
  * a line that takes a standard stream, `process` or `sys` under another
    name and prints nothing through it (#588): `import sys as s` for
    `s.argv`, `from sys import stdout` for `stdout.isatty()`, `from sys
    import stderr` for `print("x", file=stderr)`, `f(process)`
    and `def f(sys)`, also where `process` or `sys` is a name of the
    heredoc's own passed on (`items.map(process)`), `process ===
    undefined`, and stderr handed to a library or written a constant other
    than by `write(` (`traceback.print_exc(file=sys.stderr)`,
    `sys.stderr.writelines(["x"])`; a print's `file=sys.stderr` more than
    JOINED_LINES lines below its `(` too) -- use the plain `sys.argv`,
    `process.env`, or `<unknown writer>` on ALLOWED with the reason. Common
    idioms among them: `subprocess.run(..., stderr=sys.stderr)`,
    `logging.basicConfig(stream=sys.stderr)` and
    `traceback.print_exc(file=sys.stderr)` go without the argument, as
    stderr is the default; `stdio: [..., process.stderr]` and
    `child.stderr.pipe(process.stderr)` become `stdio: [..., 'inherit']`;
    `parser.print_help(sys.stderr)` and `json.dump(x, sys.stderr)` have no
    such form and need the ALLOWED entry, or `parser.print_help()` on stdout.
    `print("x", file=sys.stderr)` and `sys.stderr.write("x")` stay accepted.
    Refused as well:
    such a word in a string or comment past a `/` the guard can't tell for a
    division or a regex, or past a quote it can't close (`js_code`);
  * a stderr print of a heredoc whose opener names `2>&1` or `|&` anywhere,
    also where stderr stays on the log (`2>&1 >> "$GITHUB_OUTPUT"`): read as
    an env-file entry and as a log line both;
  * a `$` or backtick the shell leaves alone in an unquoted Python or Node
    heredoc (`\\$`, a `$` before a space or a quote): every one is refused --
    quote the delimiter;
  * a heredoc opener whose delimiter is quoted in part (`<<P"Y"`, #515,
    above): refused, though bash reads it as the quoted delimiter `PY` --
    quote the whole delimiter;
  * a stdout print of a Python or Node heredoc piped into a command that
    doesn't print it (#511): `| jq . > out.json`, `| sort >> "$GITHUB_OUTPUT"`,
    `| wc -l` (a pipe later on the opener's line, `python3 - <<'PY' && a |
    b`, is refused as `<heredoc opener>` since #515, see above): the guard
    doesn't follow a pipeline's output, so every pipe is read
    as reaching the log -- mask the value, or redirect the heredoc's own
    stdout (`python3 - <<'PY' > out.json`); likewise a shell print piped into
    `cat` or `tee` that writes elsewhere after all (`| cat > f`, `| cat >
    g`, `| tee f > g`, `| tee f | sort > g`) or among whose `tee` words a
    quoted `">("` stands (`| tee ">(" f`: read as a process substitution),
    a print after an `exec` that sends stdout to a file (`exec > f; echo
    "$V"`: read as a log print), and a line with a redirect to a standard
    stream or a process substitution beside one to a file (`> /dev/stderr > f`, `> >(cat > f)`,
    #513), and a name in the words of a command a print pipes into, other
    than a `tee`'s, that it doesn't print (`| tee f | grep -q "$p"`), or in
    the redirect target of a `tee` or `cat` it pipes into (`echo x | cat >
    "$p"`: charged to the print, #513), or among a `tee`'s words after a
    process substitution (`| tee >(cat) "$p"`);
  * an `echo` or `printf` word that isn't the command of its pipeline
    (`grep -c echo "$V"`, `git commit -m echo -m "$V"`), and a `cat` word
    with a `<<<` after it on its pipeline that isn't cat's: every such word
    is read as a print from there, so the words after it are printed text
    (#513) -- quote the word with other text (`"echo it"`), or mask the value;
  * `shown()` or `function shown` named inside quoted text in a shell body
    (`echo "call shown() first"`): read as another definition of `shown`,
    so it voids the mask of the whole body (#513) -- reword the text;
  * a decorator walk over foreign lines: walking up from a canonical `def
    shown`, lines are read one by one and the walk stops only at a line at
    most as indented as the `def` where the brackets of the lines walked
    balance and none of them holds a quote (#513), so a string literal or a
    bracket left open on any line between the `def` and an `@` at the start
    of an earlier line -- a decorator of another function (`@staticmethod`,
    `def f():`, `    return 'a'`), a line of a triple-quoted string --
    voids the definition -- define `shown` above every decorator, or put a
    plain statement without quotes or brackets right above the `def`;
  * a heredoc read as the code of an interpreter it isn't fed to: the text
    before the `<<` is searched for an interpreter's name anywhere, Python
    first, so a heredoc fed to a command whose name holds one
    (`./run-python-tests.sh <<EOT`, #513 c8) is read as that interpreter's
    code, and one fed to `node - python3` as Python -- kept as the guard
    has always read it, because every narrower reading tried in review
    lost real interpreters (#513): with an unquoted delimiter such a
    heredoc's `$` lines are refused, with a quoted one its prints are read
    as Python or Node -- rename the script, or keep the interpreter's name
    off the line.

Refused although harmless (the log rule's redirect reading and the reading
of an unquoted shell heredoc err towards a finding, #515):

  * a substitution over lines of an unquoted heredoc, or a backtick's `\\$`
    on one, whose print bash sends where the opener's redirects send
    stderr (`cat > f 2>&1 <<E`, then `$(`, `echo "$V" >&2`, `)`; then
    `` `echo "\\$V" >&2` ``, #582): read as a log line, as such a
    substitution on one line always was;
  * a line with a value in a substitution over lines of an unquoted heredoc
    whose close the guard can't tell -- a `case` in it, or more than
    JOINED_LINES lines -- printed or not (`cat > f <<E`, then `$(`, `case a
    in a) echo "$V";; esac`, `)`, #582): read as a log line, failing closed;
  * a print piped into a `cat` or `tee` with a redirect before its word
    that writes elsewhere after all (`| > f cat`, `| > f tee g`, #581): read
    as one with the redirect after the word (`| cat > f`, above); a print
    piped into a command whose word bash expands (`| "$GREP" -q x > f`,
    `| x=$(true) grep q > f`) or after a wrapper's option the guard doesn't
    know (`| exec -a n grep q > f`, `| env -u x grep q > f`), or one with
    a word `tee` or `cat` anywhere (`| grep -v cat > f`): read as a pipe
    into `tee` or `cat`, failing closed (#581); and a print
    in a group into a file whose command, before or after the print word,
    sends stdout to stderr after sending stderr where stdout goes (`{ 2>&1
    >&2 echo "$V"; } > f`, #581): read as a print to stderr;
  * a print that feeds a group, compound or subshell opened after a pipe
    inside a group into a file (`{ echo "$V" | { cat; }; } > f`): what the
    fed group does with its input isn't read, so the print stays on the log
    (#581), as it was read before; and a group, loop or subshell whose
    closer pipes into a compound command (`{ echo "$V"; } | { cat > f; }`,
    `done | if ...`): its statement ends at the compound's first `;` or
    pipe, so where the compound sends the group's output isn't read and its
    prints stay on the log, on one line or over lines (`{`, `echo "$V"`,
    `} | { cat > f; }`) (#581, fifth and sixth review); and a group or
    compound opened after a pipe whose closer pipes on (`true | { echo "$V";
    } | sed p > f`): the later stages aren't read for where they send its
    output (`| dd of=/dev/stderr`, `| sh -c 'cat >&2'`), so its prints stay on
    the log, as before #581 read such a group -- and so does an enclosing
    group's closer that pipes on (`{ true | { echo "$V"; }; } | sed p > f`,
    ninth and tenth review);
  * a group's closer that sends the group to `/dev/stdout` or `/dev/fd/1`
    inside a group into a file (`{ { echo "$V"; } > /dev/stdout; } > f`):
    read as a standard stream, so the enclosing group's file redirect takes
    its prints off the log no more than a print's own `> /dev/stdout` (#581);
  * a group over lines into a file with a `{` left open after a pipe on a
    line inside it (`{`, `true | {`, `echo "$V"`, `}`, `} > f`): its closer
    may be that `{`'s, as lines are counted by a `}` at their start, so it
    takes no line off the log (#581);

  * a print whose stdout bash sends to a file or nowhere through a redirect
    the guard reads as the log: `1> f`, `&> f`, `>& f` and `>&-` (`1>> f`,
    `>> f` and `&>> f` are read as files) -- on a print, on a group's closer
    and on a heredoc's opener alike;
  * a word that ends in a digit right before a `>>` or `>` (`echo "$V"
    a2>> f`, `echo "$V" "x"2>> f`): read as a redirect of descriptor 2, so
    the print is read as a log print, though bash takes only a word of
    digits as a descriptor and writes stdout -- with the word `a2` -- into
    the file; put a space before the `>>`;
  * a single-quoted string inside a `$(...)` or backtick substitution on a
    line of an unquoted shell heredoc (`x $(printf '%s' '$V')`): bash reads
    the substitution as shell text, where the quotes hold again and `$V`
    stays literal, but the guard reads every `$` on the line as expanded --
    put the substitution's command in a variable or a function, or quote
    the delimiter;
  * a print inside a group, compound or subshell redirected into a file
    that sends its own stdout to stderr, another descriptor or a standard
    stream, where the group's redirect takes that off the log as well (`{
    echo "$V" >&2; } 2>> f`, `{ echo "$V" >&2; } > f 2>&1`, `} &> f`; a
    `cat` that prints a `<(...)` likewise, `{ cat <(echo "$V") >&2; } > f
    2>&1`, #585),
    duplicates onto a descriptor that isn't open (`>&3`) or prints to the
    group's stdout after all (`> /dev/stdout`, `> >(cat)` under `} > f`):
    every such print is read as a log print -- write the file directly
    instead (`echo "$V" > f`), or mask the value;
  * a heredoc opened inside a `{`-alone group redirected into a plain file
    whose opener redirects another descriptor (`{`, `python3 - <<'PY' 2>>
    err.log`, ..., `} > f`): a heredoc is read by its own opener, as one
    without any redirect there always was;
  * a heredoc opener refused as `<heredoc opener>` (above) whose heredoc
    bash would send where the guard reads it after all, or whose other
    statement's redirect only makes the reading stricter: `cat <<EOF >>
    "$GITHUB_OUTPUT"; echo a >> "$GITHUB_STEP_SUMMARY"`, `cat <<EOF > f |
    cat`, `python3 - <<'PY' && a | b`, `cmd <<A <<B` read correctly by
    chance, a second `<<` in quoted text or in arithmetic (`echo "<<EOF"`,
    `$(( a<<b ))`) -- open one heredoc per line, as the only statement
    there; since #520 a heredoc opener's line that leaves a context it
    opened after the `<<` open, whatever the lines up to the close hold
    (a quote, a `${`, a `$(`, a backtick or a `$'`; since #523 an
    arithmetic `((`, `$((` or `$[` and an array subscript too);
    and, read as text (STRAY_SKIPPED, above), a quoted `<<` whose next
    lines read as statements: a multi-line env-file entry's opener `echo
    "name<<EOF"` reads its value lines as env-file lines, so a value at
    their start is refused (see the env-file line-start rule below);
  * a `<<` bash opens a heredoc at that the guard reads in an array
    subscript, where it can't place a command's first position and fails
    closed (#523, above): a name with a subscript after a word that ends a
    context a line before left open (`: "a`, then `b" a[1<<EOF]`; `: x=$[1
    +`, then `1] a[1<<EOF]`), after a `)` that closes a subshell or nothing
    it saw open, or after a reserved word that is an argument (`: "a"
    coproc a[1<<EOF]=x`). The line is refused as `<open quote>` where the
    subscript's context came from a line before, and otherwise the
    heredoc's lines are read as statements too, what they print refused --
    write the name without the subscript or on a statement of its own; and
    a heredoc in a backtick left open whose lines hold a backtick that
    closes it is refused as `<open quote>` whatever they print -- use
    `$(...)`;
  * a print piped into commands that don't print its text, the last of
    which leaves its stdout on the log (`echo "$V" | grep -q x`, `| wc -l`,
    `| sha256sum --check -`): what the last command of a pipeline writes
    reaches the log, and what it does with the print's text isn't read, so
    the print is read as a log print (not one that sends its own stdout into
    a file before the pipe, `echo "$V" > f | true`; but one piped into `tee`
    or `cat` is read so, as before) -- also in a group whose closer pipes
    so (`} | grep -q x`) -- mask the value, or redirect the last command's
    stdout (`| jq . > out.json`).

Refused although harmless (the redirect target and pipeline-stage readings
err towards a finding, #517):

  * a stdout redirect whose target the guard can't read as a plain file
    though bash writes one: an expansion of a name the step's `env:` sets
    or the body assigns from anything but `$(mktemp ...)` or a literal plain
    path (`out=$(dirname "$p")/x`, `read -r out`, `out="$dir/x"`), of one
    assigned nowhere, a name joined into a word (`> "$dir/x"`, `>
    "${out}.bak"`), a runner directory the body or `env:` sets, a `$name`
    inside single quotes (`> '$f'`, a literal file name), a glob character
    bash wouldn't expand (`> "a[1].txt"`), a path that climbs out with `..`
    towards a `dev` or `proc` directory that doesn't exist, and any other
    path below `/dev` but `/dev/null` (`> /dev/tty`) -- also inside a group,
    compound or subshell and on a pipeline stage -- the print is read as a
    log print, and the target's names are charged to it (`echo x > "$V"`
    is refused by `V`: bash names a target it can't open in its error, on
    stderr) -- assign the target a literal or `$(mktemp)` on a line of its
    own and redirect to the whole name (`> "$out"`), or build it from
    `$RUNNER_TEMP/` and literals;
  * a line whose trailing comment holds a pipe or a stream redirect (`echo
    "$V" > f # | cat`, `> f # >&2`), or a `#` the guard takes for a comment's
    start though bash doesn't (`> f ${x:- #}`): what takes the line off the
    log is read only before that `#`, so the print is read as a log print --
    keep such text out of the comment; and a print on a line that leaves a
    `$(`, `<(` or `>(` open, whatever its redirects (`echo "$V" > f
    "$(`, then `date`, then `)"`): read as a log print -- keep the
    substitution on one line; since #520 that includes a substitution in
    which a `#` starts a word outside its quotes, read as a comment to the
    line end that hides the substitution's `)`, also where bash doesn't
    take it for one (`echo "$V" $(echo ${x:- #}) > f`) -- quote the `#`;
    and, since #520, a print on a line that leaves a quote, a `${`, a
    backtick or a `$'...'` open (`echo "$(md_code "$V")" > f "`, then `" >>
    "$GITHUB_STEP_SUMMARY"`), whose statement bash reads on over the line
    end (`open_contexts`, `quote_continuations`; what is open is carried
    over every shell line from the body's start, so a line inside a quote
    a print-free line opened, `: "`, then `" ; echo "$V" > f "`, is read in
    that quote, and the statement counts where its joined text holds an
    `echo` or `printf` word anywhere): read as a log print whatever its
    redirects, and read joined with the lines up to the close as well, by
    the env-file, summary and line-start rules -- also where the joined
    text holds a statement after the close (`"; echo a >> "$GITHUB_OUTPUT"`);
    the lines it goes on over are read whole as the print's text, a `$name`
    in a single-quoted string over lines too, and by their own reading as
    before; and one whose close the guard doesn't find -- the body ends
    first, or a line inside the quote reads as a heredoc's opener (`cat
    <<EOF`), whose lines the guard takes from the quote -- is refused as
    `<open quote>`; and every rule reads the body once more as bash reads
    it, each statement on over the lines it leaves open as one unit
    (`quote_joined`, #520), so a line that starts inside a quote is never
    read as a statement of its own there -- `: "`, then `"; eval
    f=/dev/stderr` binds `f`, `: "`, then `"; exec 1>>
    "$GITHUB_STEP_SUMMARY"` writes the summary -- end the string on the
    print's line (a `$'\\n'` or
    `printf '%s\\n'` for a line end), or move the print off the string;
  * a print in a pipeline stage before the last, or a group a heredoc is
    fed to on its closer, that sends its own stdout to stderr, another
    descriptor or a standard stream and then into a file after all (`echo
    "$V" >&2 > g | grep q > f`, `{ cat >&2 > g; } <<EOF > f`), and so a
    `cat` that prints a `<(...)` (`cat <(echo "$V") 2>&1 >&2 | grep q > f`,
    #585): every such print is read as a log print, as one in a group
    always was.

Refused although harmless (the env-file line-start and the escape rules
err towards a finding, #515):

  * every print of an env-file line, or of a line inside a group or
    compound redirected to an env file, is read by the env-file line-start
    rule, also one whose stdout goes to another file (`echo "$(shown "$V")"
    > f; echo a >> "$GITHUB_ENV"`) -- put it on a line of its own;
  * a value at the start of a body line of a multi-line `name<<EOF` value
    (`{ echo "k<<EOF"; echo "$(shown "$V")"; echo EOF; }`): data, unless
    it is the delimiter, which a value can be -- put a literal first, or
    add the line to ALLOWED with a delimiter no value can know;
  * a value at the start of an env-file line that a check constrains (`echo
    "$dir" >> "$GITHUB_PATH"`): refused, masked or not, as on a log line --
    on ALLOWED under `<env line start>` with the reason, bound to that one
    line (`line=`, #517);
  * on every `echo`/`printf` word of a log or env-file line, a value in
    printf's format or an `echo -e` argument whatever reaches the sink
    (`printf "$fmt" > f; echo x`), a `%b` conversion when any argument of
    the printf holds a value; and an escape the line-start reading takes as
    a line end that isn't one (`\\e`, `\\x41`, `\\101`), a `%c` of a value at
    a line's start (one character) or a `%.*s` whose precision cuts it
    short, on a log line a numeric conversion there too (`printf '%d\\n'
    "$n"`, as before #515), and a backtick substitution that starts an
    echo's text (`` echo `cmd` x ``), as one that starts with `$(...)`
    always was.

Refused although harmless (the substitution, numeric printf, eval and
rebinding rules err towards a finding, #515):

  * every print inside a `$(...)` or backtick substitution whose body
    sends anything to stderr, another descriptor or a standard stream, also
    one that only captures (`x=$(echo "$V"; echo done >&2)`, `x=$(echo "$V"
    > /dev/stdout)`, `$(echo "$V" >&1)`), or that a group around it sends
    into a file after all (`{ x=$(echo "$V" >&2); } 2> f`) -- and so every
    print inside a `<(...)` no `cat` reads, or inside one in such a body,
    where it sends anything there, whatever a group around the line's
    statement does with its stdout (`mapfile -t a < <(echo "$V"; echo b
    >&2)`, `x=$(cat <(echo "$V"; echo b >&2))`, `{ cat <(echo "$V"; echo
    b >&2); } > f`, #585) -- print the message outside the substitution;
  * a summary write inside a substitution read as a summary line of its own
    -- a pipeline into `tee` there is `<command output>`, as on a line of its
    own -- and a line of an unquoted shell heredoc whose substitution prints
    to stderr or writes an env file or the summary, read whole, every name
    on it;
  * a value in a numeric printf conversion whose error doesn't reach the
    log after all: the printf's own `2>` or `2>&1` into a file, or one
    coreutils' `/usr/bin/printf` prints quoted (`'Z\\n::...'`), and one
    that a check proves a number
    (`[[ $n =~ ^[0-9]+$ ]]`), a loop variable or a `read` target there (`for
    n in 1 2; do printf '%d' "$n"`), a `%c` or `%(...)T` of a value, and
    every argument of a printf whose format holds a value -- add the name to
    ALLOWED with the check, or print it with `%s`;
  * on a line that runs `eval`, a value anywhere on it -- outside eval's
    words (`x="$V"; eval "echo x"`), masked inside single quotes (`eval
    'echo "x $(shown "$V")"'`), or after an argument word `eval` (`echo eval
    "$V"`) -- put eval on a line of its own with constants only, or add the
    line to ALLOWED under `<eval>`;
  * an `alias`, `unalias`, `unset` or `-f` whose words hold an expansion, a
    brace or a glob (`alias ll="ls $dir"`, `unset 'arr[1]'`), and quoted
    text that, its quotes removed, reads as a definition or rebinding of a
    helper: each voids the helper for the whole body, as a rebinding does.

Refused although harmless (the line-joining reading errs towards a finding,
#520):

  * a line ending in an even run of backslashes, or in a backslash before
    trailing blanks, outside a quote or a substitution (`echo "x $(shown
    "$V")" \\\\`, then `>> "$GITHUB_STEP_SUMMARY"`): its body is read apart,
    as bash runs it, and joined at the backslash, as before #520, and what
    either reading refuses is refused -- here the joined reading's summary
    write -- end the line without the backslashes, or join it with an odd
    run;
  * an assignment whose right-hand side leaves a quote, a `${`, a `$(`, a
    backtick, a `$'...'` or an array literal's `(` open over a continuation
    line that holds an
    expansion, or whose close isn't found (`open_assignments`): bash reads
    the value on to the close (`x="`, then `$V`, then `"` holds the value),
    so every assignment of that line is read as unknown -- neither a
    constant, a mask nor a file target -- also where the expansion is
    harmless (`msg="a`, then `$(shown "$V")"`) -- build the text on one
    line, or join the lines with `$'\\n'`. One without an expansion
    (`msg="a`, then `b"`; `x='$a`, then `b'`) is read as before;
  * a statement that leaves a quote, a `${`, a `$(`, a backtick or a
    `$'...'` open over more than JOINED_LINES lines (`quote_joined`, #520):
    refused as `<open quote>`, whatever it holds, since reading it as one
    unit grows with its length -- build the text on lines of its own (a
    heredoc's lines don't count: a heredoc opener ends the joining).

Refused although harmless (the reading of an escaped quote in a `$'...'`
string errs towards a finding, #569):

  * a line after such a string that is refused after any other string, though
    it prints no value or none unmasked: each entry of these lists, and the
    log rule's line start, holds there too now (`x=$'a\\'b'; echo "$x"`
    reads as `x=$'ab'; echo "$x"` does, `<leading value>`; `x=$'\\''; cat
    <<< a > "$f"` as `x=$'a'; cat <<< a > "$f"`, whose target the guard
    can't name). Nothing is refused for holding the string.

Refused although harmless (the reading of a reserved word and of the `cat`
that reads a process substitution errs towards a finding, #566):

  * a print inside a `<(...)` on a pipeline stage where `cat` is a word but
    not the command: an argument, a variable, a word of the line's trailing
    comment or the end of a path (`diff <(echo "$V") cat`, `mapfile -t cat <
    <(echo "$V")`, `diff <(echo "$V") f # no cat`, `x=/bin/cat diff
    <(...)`): which word a prefix (`env -i`, `sudo -u u`) runs isn't told --
    name the file `./cat.txt`, or the variable something else;
  * an assignment after a reserved word that is an argument (`echo do x=a`,
    `echo { x=a`), also on a line inside a quote or an array literal that
    reads so: bash assigns nothing there, and the name is read as assigned
    an unknown value, so it is no constant and no file target (`echo do
    x=a`, then `x=b`, `echo "$x"`) -- quote the argument;
  * a name outside every print on a line that leaves a quote open after a
    print (`true | echo a; y="$V`, then `b"`), where the line's only log
    prints stand in a process substitution or at a pipeline's end, or that
    feeds an input to a group on its closer whose commands print to stderr,
    whatever print it holds, inside a substitution too (`( cat >&2 ) <<< a;
    echo b; y="$V"`, `x=$(true <( ( cat >&2 ) <<< a)); echo "$V" > f`, #585):
    the line counts whole, as one without a log print does -- put the
    statement on a line of its own.

Refused although harmless (the redirect target trust errs towards a
finding, #520):

  * a binding whose target the guard can't name (`unset "$n"`, `local -n
    ref=$1`, `declare -n ref` without a target, `read "$name"`, `unset
    x{1,2}`), any `eval` or trap whose code expands outside single quotes
    (`eval "$cmd"`, `trap "$cmd" EXIT`), any `alias` definition or mention
    of `BASH_ALIASES` (`BASH_ALIASES[u]=unset`, an alias too, #520), and a
    command word with an expansion or a backtick (`"$tool" --version`,
    `$SUDO apt-get ...`; `[[ ... ]]`, `(( ... ))` operands and a case
    pattern are no command words): every
    name and runner directory of the body is read as unreadable -- a word
    `unset`, `declare`, `read`, ... anywhere on a statement counts, its
    quotes and backslashes removed, also as another command's argument
    (`echo unset "$x"`) -- name the target literally, or keep the redirect
    target out of such a body;
  * an attribute on a declaration of a name (`local -i n`, `declare -a f`,
    `typeset -l f`), whatever it does to a path: the name is no file target;
  * on a log or env-file line, a name a binder, `read`, `printf -v`, or an
    `eval`'s or a trap's assignment sets besides its plain assignments
    (`local x` with no value, `trap 'x=1' EXIT`, `f() { export -- x=lit;
    }`; `export -- x=lit` at a line's start reads as a plain one): read as
    an unknown assignment there, so it is no constant and stops the walk
    back to a mask -- assign it on a line of its own;
  * an `alias` whose words name `mktemp` anywhere (`alias t='mktemp -d'`),
    `hash -p` of any name, an `eval` whose text names `mktemp`, and an
    assignment to `PATH` or `BASH_CMDS` in the body (a prefix `PATH=...
    cmd` too) or `PATH` in the step's `env:`: no `$(mktemp)` name of the
    body is a file target -- assign it a literal path instead.

Refused although harmless (the summary rule errs towards a finding):

  * a heredoc in an inner group with a target of its own, inside a group
    redirected to the summary (`{ { cat <<EOF ... EOF } > /tmp/f; } >>
    "$GITHUB_STEP_SUMMARY"`, or an inner `>> "$GITHUB_OUTPUT"`): its lines
    are read as summary lines, because the heredoc takes its destination
    from its own start line and the outer group, not from the inner group;
  * a subshell over lines redirected to the summary or an env file (`(
    echo "x $(md_code "$V")"`, then `true ) >> "$GITHUB_STEP_SUMMARY"`,
    #520): every line from its `(` to its `)` is read as a line of a group
    written there, the `(` line's statement as a command (`<command
    output>`, a `(` alone too, and the `)` line's) -- write a `{ ... }`
    group over lines instead (`{`, then `echo "x $(md_code "$V")"`, then `}
    >> "$GITHUB_STEP_SUMMARY"`); and a `)` the guard can't pair (a case
    pattern's) closes the latest `(` left open, so a `case` on the `(` line
    (`( case a in a) echo ...;; esac`, then `) >> ...`) is refused by that
    line's statement, read as a command, whatever the `)` closes;
  * an array assignment inside a group or compound redirected to the summary
    (`for n in a; do kw=(if for); echo "- $(md_code "$n")"; done >> ...`):
    the statement reads as a command and is refused as `<command output>`;
  * a heredoc whose opener's line writes an env file as well as the summary
    (`cat <<EOF >> "$GITHUB_STEP_SUMMARY" 2>> "$GITHUB_OUTPUT"`, `cat <<EOF
    >> "$GITHUB_OUTPUT"; echo x >> "$GITHUB_STEP_SUMMARY"`, #513): the
    opener reads as a command other than a bare `cat` (`<command output>`),
    and every line of the heredoc as a summary line, though only one
    statement writes there -- put the other write on a line of its own;
  * on a line that writes an env file and the summary, a value encoded for
    the summary but not masked (`echo "x $(md_code "$V")" >>
    "$GITHUB_STEP_SUMMARY"; echo a >> "$GITHUB_OUTPUT"`): the env-file rule
    reads every print of the line and doesn't take `md_code` as a mask --
    encode a masked value (`m=$(shown "$V")` on a line of its own, then
    `$(md_code "$m")`), or put the writes on lines of their own;
  * a statement inside a group or compound redirected to the summary that
    sends its stderr where stdout went and then its stdout into a file
    (`echo "x $(shown "$V")" 2>&1 >/dev/null`, #517), or stderr onto a
    descriptor other than 2 or a target the guard can't read (`2>&3`, `2>
    "$err"`): read as a summary write, whatever reaches stderr -- redirect
    stderr after stdout (`>/dev/null 2>&1`), or encode the value;
  * a print to stderr inside a group or compound redirected to the summary
    by `>>` (`{ echo "x $(shown "$V")" >&2; } >> "$GITHUB_STEP_SUMMARY"`,
    #513): its text reaches the log, where the mask suffices, but it is
    read as a summary line, whatever the closer's redirect -- print it
    outside the group;
  * a statement of a one-line subshell redirected to the summary (#520) is
    read as one of a group there, so a print to stderr in it (`( echo "x
    $(shown "$V")" >&2; true ) >> "$GITHUB_STEP_SUMMARY"`) is a summary line
    and a command (`( cat f; true ) >> ...`) `<command output>`, as in a
    group (above); the statement that holds the `)` and the `(` both (`(
    md_pre "$V" ) >> ...`) reads as `<command output>`, as before #520,
    also through `1>`; and a `)` with a summary write after it in its
    statement that no `(` before it on the line opened -- a `case`
    pattern's (`echo "x $(shown "$V")"; case $x in a) echo b >> ...;;
    esac`) -- reads every statement back to the line's start as a summary
    write -- put the subshell on lines of its own (`(`, ..., `) >> ...`), or
    print outside it;
  * a line that runs an `eval` or a trap, or a command word built at run
    time (`$e '...'`), and names `GITHUB_STEP_SUMMARY` (#520): the code of
    every `eval` and trap that names it is read as a summary line of its own
    (`eval 'exec 1>> "$GITHUB_STEP_SUMMARY"'` is `<command output>`, as the
    `exec` on a line of its own, `trap 'echo "$V" >> ...' EXIT` names `V`),
    and one the guard reads no summary write in, or a statement that names
    the file but writes it by no redirect the guard reads and runs an
    `eval` or a trap whose code it doesn't find to name it, or a command
    word built at run time (`$e '...'`), is refused as `<command output>`
    -- write the summary outside `eval` and trap code.

Refused although harmless (the additional readings of a `<<` as text and the
summary rule's reading of a command word built at run time err towards a
finding, #523):

  * a `<<` after an odd run of backslashes (`: \\<<true > /dev/null`): the
    lines up to `true` are read as statements as well, also where bash
    never runs them -- no file `true` exists, the redirect fails and `bash
    -e` ends the step there (with `|| :` after it, or a file of that name,
    bash runs them) -- quote the `<<` where it is text (`'<<'`);
  * a statement whose command word is built at run time, that names
    `GITHUB_STEP_SUMMARY` and leaves a backtick or a `${` open over its line
    end (`e=true`, then ``$e GITHUB_STEP_SUMMARY ` ``, then `` ` ``):
    refused as `<command output>` whatever the word is when the line runs,
    also where it writes nothing there -- close the context on the line, or
    name the command literally.

Refused although harmless (the reading of a heredoc delimiter the guard
can't read errs towards a finding, #532):

  * a `<<` on a line of its own inside a quote (also one in a backtick) or
    an arithmetic expansion a line before left open: a multi-line inline
    script with a shift (`python3 -c "`, then `x = 1 << 2`; also in `'`,
    `node -e '`, `awk '`, `jq -r '`), quoted text (`echo "usage:`, then
    `prog <<1>>"`; `msg="a`, then `use <<$HOME b"`), an arithmetic over
    lines (`x=$((`, then `1 << 2`, then `))`; `(( x = 1`, then `<< 2 )) ||
    :`): the line is read on its own as well, where the `<<` stands outside
    them, and the finding is reported on that line only, not on the one
    that opened the quote or the arithmetic -- feed the script to the
    interpreter as a quoted heredoc (`python3 - <<'PY'`), or keep the
    expression or the text on the line that opens it (`x=$(( 1 << 2 ))`);
  * a delimiter bash reads that is quoted text with a blank (`<<"END OF
    FILE"`) or doesn't begin with a name (`<<!`) -- use a plain delimiter
    (`<<'EOF'`).

Refused although harmless (the reading of a heredoc delimiter on the line as
bash joins it, and of a backslash-quoted character in it, errs towards a
finding, #542):

  * a delimiter with a `$` or a backtick that a line continuation splits
    from its `<<` or in itself (`cat <\\`, then `<$E > f`; `cat <<E\\`, then
    `$x > f`), one such a split leaves quoted in part (`cat <<E\\`, then
    `'F' > f`), and one with a backslash-quoted character other than a
    letter, digit, `_`, `.` or `-` (`<<E\\ F`, `<<'E'\\'`), also where a
    line that is exactly the word bash reads (`$E`, `E$x`, `EF`, `E F`,
    `E'`) ends the heredoc -- use a plain delimiter on the `<<`'s line
    (`<<'EOF'`).

Refused although harmless (the reading of a heredoc delimiter that runs on
past the name the guard reads errs towards a finding, #552):

  * a delimiter that runs on past the name with another character, or with
    a quoted part that holds one (`<<E{x}`, `<<E@`, `<<E:`, `<<E/x`,
    `<<E[x]`, `<<E*`, `<<E?`, `<<E^`, `<<E]`, `<<E<(x)`, `<<E" F"`,
    `<<E'x y'`, `<<E"\\a"`) or one a line continuation splits (`cat
    <<E\\`, then `{x} > f`), also where nothing after the opener prints
    (`cat <<E{x} > f`, then `E{x}`) -- use a plain delimiter, a letter or
    `_`, then letters, digits, `_`, `.` or `-` (`<<'EOF'`).

Refused although harmless (the reading of a `]` in a heredoc delimiter, and
of a word a line continuation splits as joined with a blank, errs towards a
finding, #557):

  * a delimiter whose name a `]` follows, also one that closes a `[` before
    the `<<` (`echo a[1<<true] > f`, `echo [<<E]{x} > f`, `: >f
    a[1<<'true']=x`), also where nothing after the opener prints (`echo
    a[1<<true] > f`, then `true]`) -- close the subscript before the `<<`
    and use a plain delimiter (`echo a[1] <<'EOF' > f`);
  * a subscript after a line continuation inside a word (`x=\\`, then `1
    a[1<<E]=x`; `a\\`, then `[1<<E]=x`; `ti\\`, then `me a[1<<E]=x`;
    `{fd}\\`, then `>/dev/null a[1<<'E']=x`): bash joins the lines with
    nothing, reads a shift in the subscript and opens no heredoc; the
    guard's line reading joins them with a blank, where the subscript is
    an argument and `E]=x` a delimiter that runs on -- as such a line with a
    word other than a name and a `]` after the `<<` (`a[1<<2]=x`,
    `a[1<<E+1]=x`) was before #557 -- keep the word on one line.

Refused although harmless (the reading of an ALLOWED entry's check line errs
towards a finding, #558):

  * a check that an inner shell runs from a heredoc: `bash <<'EOF'`, then
    `if [[ ! "$V" =~ ^[0-9]+$ ]]; then exit 1; fi`, then `EOF` ends the
    step under `set -e` before the print, and `bash -s <<'EOF'` and `sh
    <<'EOF'` do the same; a heredoc that feeds neither Python nor Node is
    text to the guard, whichever command reads it. Write the check as a
    line of the step;
  * a check that the words of a no-op run: `: "${V:?}"` ends the step where
    V is unset or empty, and so does `true "$(if [[ ! "$V" =~ ^[0-9]+$ ]];
    then kill $$; fi)"` -- the statement of a `:`, `true` or `false` is
    dropped whole, up to the next `;`, `&&`, `||`, `|`, `&`, `(` or `)`
    outside quotes; a check after one of those is read (`true; if ...`);
  * a check whose text, as the entry spells it, goes over a no-op's
    statement: `[ ${#V} -le 40 ] || false` (under `set -e`) bound as that
    whole line or as `|| false`, `true && [ ... ]`, `if true; then [ ...
    ]`, `then false; fi`, `while :; do [ ... ]`, `[ ... ] && : || exit 1`.
    Bind the entry to the part that tests (`[ ${#V} -le 40 ]`);
  * a check on a line with a `#` the guard reads as a comment's start and
    bash doesn't, the check's text going over it or standing after it: in a
    regex (`if [[ ! "$V" =~ ^(#[0-9a-f]{6}|x)$ ]]; then`, `^(x|#...)$`)
    or in an expansion (`x=${V:- #A}; [ ... ] || exit 1`);
  * a check in a body of which one reading takes a `<<` that is text to
    bash for a heredoc opener, the check among the lines up to its
    delimiter: `echo "x <<'true'"`, the check, then `true`, and `echo ok #
    <<'true'` likewise -- that reading holds the check as heredoc data,
    and what any reading refuses is refused. A `source` check needs every
    reading of its step, so there the delimiter needn't follow: `echo "use
    <<'E'"`, then the check.

Refused although harmless (an ALLOWED entry's check counts only in the shapes
named above, so any other errs towards a finding, #572):

  * a check in a Python or Node heredoc (`python3 - <<'PY'`, then
    `sys.exit(...)`): the guard can't tell whether the opener's command runs
    the heredoc (`: python3 - <<'PY'`), nor whether the line is a string's, a
    comment's or an uncalled function's;
  * a check by any other command: `grep -q ... || exit 1`, `"$check" "$V" ||
    exit 1`, `(( n < 5 )) || exit 1`, `case "$V" in ... exit 1;; esac`,
    `: "${V:?}"`, a `[` or `test` with a redirect;
  * one that stops the step another way: `<test> || { echo no; exit 1; }`,
    `<test> || fail`, an `exit "$rc"`, the `exit` in an `else`, an `elif` or a
    block inside the branch, `! <test> || exit 1`, two tests in one list
    (`[[ a ]] || [[ b ]]`; inside one `[[ ... ]]` it counts), and an `exit` in a
    subshell or a pipeline, though `set -e` ends the step there (`( <check>
    )`, `<check> | cat`), or in a group with a redirect;
  * one in a block that runs, but not by the guard's reading: a function that
    is called (`f() { <check>; }`, then `f`), a `for` over a literal list, a
    `while true`, the matching arm of a `case`, a branch whose condition holds;
  * one after another command in its list (`cmd && <check>`, `cmd | <check>`)
    and right after a case pattern or a `(` on its line;
  * one on a line the guard reads with a backtick or a `${` open before it;
  * every check of a body whose blocks the guard can't tell, as for a mask
    (#507), and of one that names `expand_aliases` or `posix`.
  * one below an `if` line that names the check's text and is no such check
    (`if <test>; then echo no; fi`, then the check, the print and a later `if`
    block), or that opens another block around it (`if true; then <check>`,
    then the print and the `fi`): the entry holds below the next line that is
    a `fi` alone, indented like that line, whichever block it closes (#573).
    So it does in a body with a `<<` other than a `<<<` or one heredoc opened
    plainly on its line (`cat <<'A' <<'B'`, `$((1<<2))`, `echo "<<E"`), and
    in one with a heredoc's line that ends in a backslash or a statement
    over several lines that holds a `#`.
    Bind the entry to a text that only the check holds, on a line of its own.
  Write the check as an `if` of its own at the step's top level.

Refused although harmless (the reading of a carriage return errs towards a
finding, #554):

  * a carriage return in a line that prints no value: at the end of a
    statement or a comment (`true\\r`, `# note\\r`, `echo ok\\r`: bash runs
    `true\\r`, a command it doesn't find, and prints `ok\\r`), alone on a
    line, inside a quote
    (`echo "a\\rb"`), in a line of an unquoted heredoc (`cat <<EOF`, then
    `a\\rb`) or of a Python or Node heredoc (`print("a")\\r`), also where
    every line of the body ends in one, and a heredoc so ends on its
    delimiter and the carriage return (`cat <<'D'\\r`, then `text\\r`, then
    `D\\r`; `cat <<E\\`, a carriage return, then `E\\r`: the opener's line
    is a `<heredoc delimiter>` as well, whose word runs on, #552, or holds
    a backslash-quoted character, #542), and so every line of a shell
    file beside an action that has CRLF line endings, and a step another
    shell runs (`shell: pwsh`), whose body the guard reads as bash's --
    write line feeds only; for a carriage return in the output, `printf 'a\\rb\\n'`;
  * a carriage return at the start or the end, blanks aside, of a line of a
    heredoc whose delimiter is quoted (`cat <<'EOF' > f`, then `text\\r`),
    which is data to bash -- keep it inside the line, or write the file
    with `printf`.

Refused although harmless (the reading of other whitespace errs towards a
finding, #571):

  * a shell statement with whitespace other than a blank or a tab outside
    quotes that names no value there (with a no-break space for the `~`:
    `echo a~b`, `echo a\\~b`, `true~`, `: $(echo a~b)`): whether bash reads
    it as a word's character without harm depends on the word -- `export
    a~b="$V"` prints --, so none is told apart. Write a blank, or quote the
    text (`echo "a~b"`);
  * a line of a Node heredoc with a `//` that is no comment, or a comment
    that code without a print follows, before a U+2028 or U+2029 and more
    text (`const u = 'https://a'`, a U+2028, then `;`; `f() // c`, a U+2028,
    then `g()`). Write `\\u2028` in a string, and the code after the comment
    on a line of its own.

Refused although harmless (the reading of nested text ends at a depth, #597):

  * a shell line, or a line of an unquoted heredoc, that nests more than
    SUBSTITUTION_DEPTH substitutions (`$(...)`, `$((...))`, backticks,
    `<(...)`, `>(...)`, counted together) or more than EXPANSION_DEPTH
    `${...}` in each other, on one line or over lines the guard joins (the
    finding is on the first), whatever stands in them: what is nested deeper
    isn't read, so the line is a `<deep substitution>`. What stands less
    deep on it, and every other line, is read as ever. Split the line into
    statements of their own.

Refused although harmless (the reading of a line that starts with a comment
marker errs towards a finding, #556):

  * a Node line starting with `#` that is code that prints nothing: a
    private field or method of a class body (`#count = 0;`, `#bump() {`),
    and a `#` line that is no code -- `# note`, a `#!` anywhere but as the
    heredoc's first characters --, a syntax error: Node runs nothing. Start the line with the class body's empty
    element (`;#count = 0;`) or put the member after another on its line;
  * a comment-marker line on which a construct a line before left open
    ends and code that prints nothing follows (`var s = 'a\\`, then `//
    b';`; `/* a`, then `// b */ var z = 1;`; `s = f"{'''`, then `# '''}"`),
    and one inside a template literal's `${...}` or an f-string's or a
    t-string's field that holds no print (`` ` ``, then `// text
    ${name}`; `f'''`, then `# {value}`). Close the construct on its own
    line, or start the line with something other than the marker;
  * every comment-marker line of a heredoc below a line the lexer reads as
    no program -- a string or regex the line end ends --, on which a
    reading nests more than LEX_DEPTH deep, or past which a Node heredoc's
    readings are more than LEX_STATES: Python or Node refuses such a
    program whole, or the guard can't tell which reading it is;
  * in a heredoc whose delimiter is unquoted (`<<JS`), every comment-marker
    line from the first line on that holds an escape bash rewrites before
    the interpreter reads it (`\\\\`, or a backslash at the line end, which
    joins the next line). Quote the delimiter (`<<'JS'`).

Reads only. Exits non-zero on any finding, and on any file it can't read or
parse.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from bisect import bisect_left, bisect_right
from collections.abc import Callable, Iterator
from contextvars import Context, ContextVar
from dataclasses import dataclass, field, replace
from functools import lru_cache
from itertools import accumulate
from pathlib import Path

import yaml

# `::error::`, `::error title=x::`, `::add-mask::`, `::<token>::` (resume).
COMMAND = re.compile(r"::[A-Za-z0-9][A-Za-z0-9_-]*(?:\s[^:\n]*)?::")
# `>`, `>>`, the clobbering `>|` and `>&` (bash reads `>&word` with a word
# that isn't a number or `-` as `&>word`: stdout and stderr) into the file;
# `tee` with any options or other files before it (`tee -a`, `tee --append`,
# `tee -ai --`, `tee -a /dev/null "$GITHUB_OUTPUT"`); `dd ... of=`.
TEE_TO = r"""\btee\b(?:\s+[^\s|;&<>]+)*?\s+|\btee\s*"""
ENV_FILE = re.compile(
    r"""(?:(?:>>|>&|>\|?)\s*|""" + TEE_TO + r"""|\bdd\b[^|;&\n]*?\bof=)"""
    r"""["']?\$\{?GITHUB_(?:OUTPUT|ENV|STATE|PATH)\b\}?["']?""")
# The same for the step summary (`>&` too: stdout and stderr, as above).
SUMMARY_FILE = re.compile(
    r"""(?:(?:>>|>&|>\|?)\s*|""" + TEE_TO + r"""|\bdd\b[^|;&\n]*?\bof=)["']?\$\{?GITHUB_STEP_SUMMARY\b\}?["']?""")
# A pipe, not `||` and not the `|` of `>|`.
PIPE = re.compile(r"(?<![|>])\|(?!\|)")
# A stdout redirect elsewhere: `> f`, `>> f`, `>| f`, `>&2`, `&> f` -- not
# the second `>` of another descriptor's `2>> f`, which leaves stdout where
# it was (#513).
STDOUT_ELSEWHERE = re.compile(r"(?<![0-9<>])>>?\|?|(?<![0-9])>&\s*2|&>")
SUMMARY_TEE = re.compile(r"""(?:""" + TEE_TO + r"""|\bdd\b[^|;&\n]*?\bof=)["']?\$\{?GITHUB_STEP_SUMMARY\b""")
# `<<EOF`, `<<-EOF`, `<<'EOF'`, `<<"EOF"`, `<<\EOF`; a delimiter may hold `-` and `.`.
# Groups: 1 a backslash, 2 a quote, 3 the delimiter; quoted when 1 or 2 is set.
HEREDOC = re.compile(r"""(?<!<)<<-?\s*(\\?)(['"]?)([A-Za-z_][A-Za-z0-9_.-]*)\2""")
# The interpreters whose heredoc is read as Python or as JavaScript.
PY_INTERPRETER = re.compile(r"\b(?:python|pypy)[0-9.]*\b")
JS_INTERPRETER = re.compile(r"\b(?:node|deno|bun)\b")
# `$name`, `${name...}`, `$1`; `${{` is an expression, `${#` a length.
SHELL_REF = re.compile(r"\$(?:\{(?!\{)(#?)([A-Za-z_][A-Za-z0-9_]*|[0-9])([^}]*)\}|([A-Za-z_][A-Za-z0-9_]*|[0-9]))")
# The operator of a `${name...}` whose word is expanded as text: `-`, `+`,
# `=`, each also after a `:` -- not `?`, whose word is an error message, nor a
# pattern's.
DEFAULT_WORD = re.compile(r":?[-+=]")
# `$(shown "$x")`, `$(shown "${x}")`, `$(shown "$1")`.
SHELL_MASKED = re.compile(r"""\$\(shown "\$\{?([A-Za-z_][A-Za-z0-9_]*|[0-9])\}?"\)""")
MASKED_ASSIGNMENT = re.compile(r"""^"?\$\(shown "\$\{?([A-Za-z_][A-Za-z0-9_]*|[0-9])\}?"\)"?$""")
SHELL_SHOWN = """shown() { local v="${1//[[:cntrl:]]/?}"; printf '%s' "${v//\\#\\#\\[/#?[}"; }"""
# The canonical definition line itself, nothing on it after the colon: a line that
# only starts `def shown(` can hold a print of its own (`def shown(v): print(...)`).
PY_SHOWN = re.compile(r"^\s*def shown\(value\):\s*$")
# Any mention of `shown` in a Python or Node heredoc that is not a call of it
# -- an assignment, an annotation, a walrus, an import, a loop or `with`
# target, a parameter, a second definition -- outside the canonical lines:
# the heredoc's canonical definition then proves nothing (#513).
PY_SHOWN_NAME = re.compile(r"\bshown\b(?!\s*\()|\b(?:def|class)\s+shown\b")
JS_SHOWN_NAME = re.compile(r"\bshown\b(?!\s*\()|\bfunction\b\s*\*?\s*shown\b")
PY_SHOWN_RETURN = """return re.sub(r"[\\x00-\\x1f\\x7f-\\x9f]", "?", str(value)).replace("##[", "#?[")"""
JS_SHOWN = ("const shown = (value) => String(value).replace(/[\\u0000-\\u001f\\u007f-\\u009f]/g, '?')"
            ".replace(/##\\[/g, '#?[');")
REFUSAL = re.compile(
    r"""^\s*if\s+\[\[\s+"\$\{?([A-Za-z_][A-Za-z0-9_]*)\}?"\s+==\s+\*\[\[:cntrl:\]\]\*\s+\|\|\s+"""
    r""""\$\{?\1\}?"\s+==\s+\*'##\['\*\s+\]\];\s*then\s*$""")
EXIT_STATEMENT = re.compile(r"^exit(?:\s+[0-9]+)?\s*$")
# Also after a group's `{ `, a subshell's `(` (`{ x="$v"; }` assigns x) or a
# case pattern's `)` (`a) x="$v" ;;`) -- each only where it stands outside
# quotes, see `assignments` -- and after `time`. Not after `((`: `(( x==1 ))`
# is arithmetic, not an assignment.
STATEMENT_START = (r"(?:^|[;&|]\s*|\b(?:then|do|else|elif|if|while|until|time)\s+|!\s+|(?<!\$)\{\s+"
                   r"|(?<![$<>(])\((?!\()\s*|\)\s*)")
RHS = r"""("(?:[^"\\]|\\.)*"|'[^']*'|\$\((?:[^()]|\([^()]*\))*\)|[^\s;]*)"""
# An element's subscript: brackets nested one deep, so a nested one
# (`x[${a[0]}]=`) is read whole, not cut at its inner `]`; spaces inside count
# (`x[1 + 1]=`, #513).
SUBSCRIPT = r"\[(?:[^\[\]]|\[[^\[\]]*\])*\]"
# `x=`, `x+=`, `x[0]=`, `x[${a[0]}]=`.
TARGET = r"([A-Za-z_][A-Za-z0-9_]*)(?:" + SUBSCRIPT + r")?(\+?)="
ASSIGNMENT = re.compile(
    STATEMENT_START + r"(?:(?:local|readonly|export|declare|typeset)(?:\s+-\w+)*\s+)?" + TARGET + RHS)
# A further assignment word after one (`a=1 x="$v"`).
CHAINED = re.compile(r"\s+" + TARGET + RHS)
# A command word after the last of them (`a=1 x="$v" cmd`), not a redirect or
# a comment.
COMMAND_WORD = re.compile(r"\s*(?![0-9]*[<>]|#)[^\s;&|()]")
# Where a `!` may start a statement, up to that `!`: at the line's start,
# after an operator or after a reserved word.
BANG_START = re.compile(r"(?:^|[;&|(){]|\b(?:then|do|else|elif|if|while|until|time))\s*(?=!)")
DECLARE_LIST = re.compile(r"""^\s*(?:local|readonly|declare|export|typeset)\b""")
# `declare x=...`, `typeset x+=...`, `declare x[0]=...` (group 2: the subscript).
DECLARED = re.compile(r"""\s([A-Za-z_][A-Za-z0-9_]*)(""" + SUBSCRIPT + r""")?(\+?)=("(?:[^"\\]|\\.)*"|'[^']*'|[^\s;]*)""")
# Commands whose words name variables they set: every name-shaped word after
# them is taken as a target (an option's argument too -- `read -p prompt`).
READERS = ("read", "mapfile", "readarray", "getopts", "let")
LOOP_OR_READ = re.compile(r"""\b(?:(?:for|select)\s+([A-Za-z_][A-Za-z0-9_]*)\s+in\b|read\s+(?:-[A-Za-z]+\s+(?:''\s+)?)*([A-Za-z_][A-Za-z0-9_]*)|mapfile\s+(?:-\w+\s+)*([A-Za-z_][A-Za-z0-9_]*))""")
# An `echo`/`printf` that starts a statement -- after a case pattern's `)` too
# (`b) echo "x $x" ;;`), and after a subshell's `(` (`( echo "x $x" )`, #513).
SHELL_PRINT = re.compile(r"(?:^\s*|[;&|()]\s*|\b(?:then|do|else|if|!)\s+|\{\s+)(echo|printf)\b(?!\s+-v\b)")
# Where a print's statement ends. Not at a pipe: what the commands after it
# print reaches the same sink (`{ echo a | sed "s/a/$V/"; } >> "$GITHUB_OUTPUT"`).
# A `then` or `do` ends it only where bash reads it as a reserved word
# (`reserved_words`, #566), not as an argument (`echo then "$V"`).
STATEMENT_END = re.compile(r";|&&|\|\||\bthen\b|\bdo\b")
# A pipe into `tee` and tee's words up to the next pipe: they name the files
# tee writes, which it doesn't print (`| tee "$f"`, #513) -- up to a process
# substitution, whose commands print to the log (`| tee >(cat; echo "$V")`),
# so it and the words after it count (read on the text: `unquoted` blanks it).
TEE_SEGMENT = re.compile(r"(?<![|>])\|(?!\|)&?\s*(?:[^\s|;&<>]*/)?tee(?![\w.-])[^|]*")
PROCESS_SUBSTITUTION = re.compile(r"[<>]\(")
# How a Python or Node print is read, on every sink (step summary, env file,
# log -- #511): a space before the call's `(` too, and every `console` method
# -- all but STDERR_PRINTS write to stdout.
PY_STRICT_PRINT = re.compile(r"\b(print|SystemExit|sys\.stdout\.write|sys\.stderr\.write)\s*\(")
JS_STRICT_PRINT = re.compile(r"\b(console\s*\.\s*[A-Za-z]+|process\.stdout\.write|process\.stderr\.write)\s*\(")
STDERR_PRINTS = {"SystemExit", "sys.stderr.write", "console.error", "console.warn", "console.trace", "console.assert",
                 "process.stderr.write"}
# A heredoc command that sends its stderr into an env file as well: `2>>`,
# `&>`/`&>>` or `>&` there, or -- its stdout going there -- `2>&1` (`2>&01`
# too: bash reads a file descriptor as a number), `2>/dev/stdout`,
# `2>/dev/fd/1`, `2>/proc/self/fd/1` or `|&` (read wherever it stands, so
# `2>&1 >> "$GITHUB_OUTPUT"`, which keeps stderr on the log, errs towards a
# finding). `2>&1` or `>&2` alone, with no env file on the line, never
# reaches this: the heredoc's stdout isn't an env file then.
STDERR_TO_ENV_FILE = re.compile(
    r"""(?:(?<![0-9])0*2>>?\|?|&>>?|(?<![0-9])>&)\s*["']?\$\{?GITHUB_(?:OUTPUT|ENV|STATE|PATH)\b"""
    r"""|(?<![0-9])0*2>&\s*0*1\b"""
    r"""|(?<![0-9])0*2>>?\|?\s*["']?/(?:dev/stdout\b|dev/fd/0*1\b|proc/self/fd/0*1\b)"""
    r"""|\|&""")
# A redirect of stderr (`2>&...`, `2> ...`, `2>> ...`, `2>| ...`), read by
# `stderr_to_stdout` with its target word.
STDERR_REDIRECT = re.compile(r"(?<![0-9&<>])0*2(?P<op>>&|>>?)")
# The most continuation lines an env-file heredoc's print call is joined over.
JOINED_LINES = 50
# The depth `canonical_shown` reads a line above a `def` from, so a closing
# bracket never ends `bracket_state` early: what is left is the line's net count.
WALK_DEPTH = 1 << 20
CAP = 200
LEADING = "<leading value>"
# A print whose statement goes on over an open quote that isn't closed (#520).
OPEN_QUOTE_NAME = "<open quote>"
# A line written to an env file that begins with a value, masked or not (#515).
ENV_LEADING = "<env line start>"
# A value whose backslash escapes printf or `echo -e` reads (#515).
ESCAPE_NAME = "<escape expansion>"
SEAM_NAME = "<mask seam>"
# A masked value next to a literal '#' or '[' -- or next to another masked
# value -- can re-form '##[' across the seam: '#' + shown('#[x'), shown('##')
# + '[', shown('x#') + shown('#[y').
SEAM = re.compile(r"""#["']*\$\(shown "|\$\(shown "[^"]*"\)["']*(?:[#\[]|\$\(shown ")""")

# The step summary is Markdown, rendered by GitHub (#506). Its canonical
# helpers encode, then wrap. A control character -- C0, DEL, C1, U+2028 or
# U+2029, matched as bytes in bash so the runner's locale doesn't matter --
# becomes a question mark, which is punctuation and so written `&#63;`. Every
# ASCII punctuation character becomes its numeric HTML entity (`&#NN;`); `@`
# becomes `&#64;<!-- -->`, because GitHub autolinks an e-mail address inside
# <code> even with its `@` and `.` as entities, and the empty comment splits
# it. The result sits inside <code>...</code> (one line) or <pre>...</pre>
# (line ends kept, a CR before one dropped). Encoded text holds no character
# Markdown, HTML or an autolink reads, and inside <code>/<pre> GitHub links no
# `@name` or `#1` either; measured on the /markdown endpoint (gfm), not on a
# rendered summary. md_enc alone is not a mask: unwrapped, `@name` and `#1`
# still link. What passes all three helpers unchanged: bidi controls and
# zero-width characters (they can make a value inside <code> read differently,
# not add Markdown), and, in bash only, bytes that are not valid UTF-8 (Node
# and Python see decoded strings). Bash encodes with one pattern substitution
# per punctuation character over the whole value (each match becomes control
# markers around its code, the markers then `&#`, `;` and the comment), not
# with a per-character loop: measured with bash 5.3.9 on a loaded machine,
# 40 000 characters of code-like text take 0.27 s (the loop took 15.5 s);
# 40 000 characters of nothing but punctuation still take about 3 s, since
# bash's substitution slows with the number of matches. It walks the
# punctuation codes by brace expansion (`{33..47} ...`), so it needs brace
# expansion on: under `set +B` it aborts (`printf: {91..96}: invalid number`).
# No step sets +B today.
SHELL_MD = (
    """md_enc() { local LC_ALL=C; local s="${1//[[:cntrl:]]/?}" c n x; """
    """s="${s//$'\\xc2'[$'\\x80'-$'\\x9f']/?}"; s="${s//$'\\xe2\\x80'[$'\\xa8\\xa9']/?}"; """
    """for n in {33..47} {58..64} {91..96} {123..126}; do printf -v x '%x' "$n"; printf -v c '%b' "\\\\x$x"; """
    """s=${s//"$c"/$'\\x01'$n$'\\x02'}; done; s=${s//$'\\x01'64$'\\x02'/$'\\x01'64$'\\x02\\x03'}; """
    """s=${s//$'\\x01'/'&#'}; s=${s//$'\\x02'/';'}; s=${s//$'\\x03'/'<!-- -->'}; printf '%s' "$s"; }""",
    """md_code() { printf '<code>%s</code>' "$(md_enc "$1")"; }""",
    """md_pre() { local line; printf '<pre>'; while IFS= read -r line; do md_enc "${line%$'\\r'}"; printf '\\n'; """
    """done <<< "$1"; printf '</pre>\\n'; }""",
)
JS_MD = (
    "const mdEnc = (value) => String(value).replace(/[\\u0000-\\u001f\\u007f-\\u009f\\u2028\\u2029]/g, '?')"
    ".replace(/[\\x21-\\x2f\\x3a-\\x40\\x5b-\\x60\\x7b-\\x7e]/g, "
    "(c) => (c === '@' ? '&#64;<!-- -->' : `&#${c.charCodeAt(0)};`));",
    "const mdCode = (value) => `<code>${mdEnc(value)}</code>`;",
    "const mdPre = (value) => `<pre>${String(value).replace(/\\r\\n/g, '\\n').split('\\n').map(mdEnc).join('\\n')}"
    "\\n</pre>`;",
)
PY_MD = '''def md_enc(value):
    return re.sub(r"[\\x21-\\x2f\\x3a-\\x40\\x5b-\\x60\\x7b-\\x7e]",
                  lambda m: "&#64;<!-- -->" if m.group() == "@" else f"&#{ord(m.group())};",
                  re.sub(r"[\\x00-\\x1f\\x7f-\\x9f\\u2028\\u2029]", "?", str(value)))


def md_code(value):
    return f"<code>{md_enc(value)}</code>"


def md_pre(value):
    lines = str(value).replace("\\r\\n", "\\n").split("\\n")
    return "<pre>" + "\\n".join(md_enc(line) for line in lines) + "\\n</pre>"
'''
NAME = r"([A-Za-z_][A-Za-z0-9_]*|[0-9])"
# `$(md_code "$x")`, `$(md_code "${x}")` inside a printed string.
SHELL_MD_CODE = re.compile(r"""\$\(md_code "\$\{?""" + NAME + r"""\}?"\)""")
# `md_code "$x"` or `md_pre "$x"` as a statement of its own.
MD_STATEMENT = re.compile(r"""^md_(?:code|pre) "\$\{?""" + NAME + r"""\}?"$""")
# Substitutions whose names are reported on their own: a log mask, the bare
# encoder or a non-canonical md_code is not a summary mask, and saying so names
# the value.
NAMED_SUBSTITUTION = re.compile(r"""\$\((?:shown|md_enc|md_code) "\$\{?""" + NAME + r"""\}?"\)""")
# A helper defined, aliased, unset or rebound anywhere but in its canonical
# lines: the body's canonical definition then proves nothing.
SHELL_MD_REBIND = re.compile(
    r"""(?:^|[;&|{(]\s*)(?:function\s+md_(?:enc|code|pre)\b|md_(?:enc|code|pre)\s*\(\s*\))"""
    r"""|\b(?:unset|alias|unalias|declare\s+-f|readonly\s+-f|export\s+-f)\b[^;&|]*\bmd_(?:enc|code|pre)\b"""
    r"""|\bBASH_ALIASES\b""")
# The log mask the same way: `shown` defined, aliased, unset or rebound
# anywhere but on its canonical line (#513) -- a definition wherever the word
# stands after a blank or an operator, not only at a statement's start (`a)
# shown() {`, `then shown() {`, `! shown() {`, `time shown() {`), failing closed.
# Both read any mention of `BASH_ALIASES` as an alias definition (#520): its
# elements are the aliases (`BASH_ALIASES[shown]=echo`), keyed at run time too.
SHELL_SHOWN_REBIND = re.compile(
    r"""\bfunction\s+shown\b|(?<![^\s;&|{}()!`])shown\s*\(\s*\)"""
    r"""|\b(?:unset|alias|unalias|declare\s+-f|readonly\s+-f|export\s+-f)\b[^;&|]*\bshown\b"""
    r"""|\bBASH_ALIASES\b""")
# An alias, `unalias`, `unset` or a function attribute (`declare -f`, ...)
# whose arguments name what they bind at run time -- an expansion, a backtick,
# a brace or a glob (`alias s{h,}own=...`, `unset "$n"`) -- read on the text
# with its quotes and backslashes removed (#515), as a command word: at a
# statement's start, after a keyword or a prefix.
RUNTIME_REBIND = re.compile(
    r"""(?:^\s*|[;&|(){}!`]\s*|\b(?:then|do|else|elif|time|command|builtin|eval)\s+)"""
    r"""(?:alias|unalias|unset|(?:declare|typeset|readonly|export)\s+-[A-Za-z]*f[A-Za-z]*)\b[^;&|]*?[$`{}*?\[]""")


def dequoted(text: str) -> str:
    """A shell text with its quotes and backslashes removed, as bash reads a word: `sh''own`, `"sh"own`, `\\shown`."""
    return re.sub(r"""\$(?=['"])|["'\\]""", "", text)


def rebinds(text: str, pattern: re.Pattern) -> bool:
    """A shell line defines, aliases, unsets or rebinds a helper `pattern` names (#513, #515).

    Read on the text and on it with its quotes and backslashes removed, since
    bash removes them from the name (`alias sh''own=...`, `alias "sh"own=...`,
    `alias \\shown=...`, `unset -f 'sh'own`, `eval "sh""own() { :; }"`), and
    failing closed on one whose name is built at run time (`RUNTIME_REBIND`).
    """
    plain = dequoted(text)
    return bool(pattern.search(text) or pattern.search(plain) or RUNTIME_REBIND.search(plain))


# Python and Node: any mention of a helper's name that is not a call of it.
PY_MD_NAME = re.compile(r"\bmd_(?:enc|code|pre)\b(?!\s*\()|\bdef\s+md_(?:enc|code|pre)\b")
JS_MD_NAME = re.compile(r"\bmd(?:Enc|Code|Pre)\b(?!\s*\()")
# Statements that write nothing to stdout, or only start a block.
SILENT = {"fi", "done", "esac", "}", "{", "[[", "[", "test", "true", "false", ":", "exit", "return", "break",
          "continue", "local", "declare", "readonly", "export", "set", "shift", "unset", "read", "mapfile", "cd"}
KEYWORDS = ("then", "else", "elif", "do", "if", "while", "until", "!", "{", "}")
OUTPUT_NAME = "<command output>"
JS_MD_CALL = ("mdCode", "mdPre")
PY_MD_CALL = ("md_code", "md_pre")


@dataclass(frozen=True)
class Allowed:
    """A value the guard cannot see is constrained, and why it is.

    `step` is the step's `name:` (None: every step of the file). `env` limits
    the entry to steps whose `env:` maps the name to exactly that expression.
    `after` limits it to lines below the `if` block whose `if` line contains
    that text -- the check that constrains the value. `source` names the
    (step, line) of the file that constrains the value at its origin, another
    step that writes the output this one reads: its check, or the `echo` that
    writes the output. Both must name a check that runs before the line and
    stops the step, in one of the shapes `Checks` reads (#572) -- `source`
    in every reading of its step (#558); either makes the entry stale when
    its line is gone, so the reason can't outlive the check. `line` limits the entry to the one shell line
    that is exactly that text, leading and trailing blanks aside, and not a
    comment -- where the body holds two such lines, it covers neither (#517):
    a reason read by hand for one line covers no other line of the file, and
    the entry is stale when that line is gone, changed or repeated.
    `assigned` binds the value's origin as well (#520): the exact text of
    the one assignment the reason relies on, leading and trailing blanks
    aside, and the entry covers a line only where that assignment is the
    body's one binding of the name, on a line above it -- no other
    assignment, `read`, `for`, `unset` or `declare` of it in any spelling the
    guard reads (`Bindings`: quoted, `declare -g "x=..."`, in an `eval`'s or
    a trap's text too), no binding it can't name a target of (`unset $n`, a
    command word built at run time, an alias), and the step's `env:` not
    setting it -- so a second origin (an
    extra `install_dir="$1"`) is a finding, and the entry is stale when the
    assignment is gone or changed. `reads` binds one level further: every
    name the pinned assignment reads (`$version`, `${RUNNER_TEMP}`) may be
    bound in the body only by one of those exact lines -- or not at all --
    and not by the step's `env:`, so `work="$1"` or `RUNNER_TEMP="$1"`
    before the pinned line is a finding too; what those lines' own values
    hold (`$INPUT_VERSION`, `${versions[0]}`) is the reason's, read by hand. Without it the entry binds the line, not
    the value's origin: what the line's value holds is the reason's, read by
    hand.
    `sink` is the channel the reason holds for:
    "log" (log lines and env files) or "summary" (`$GITHUB_STEP_SUMMARY`) --
    a value safe on a command channel is not safe in Markdown, so an entry
    never covers both.
    """

    path: str
    name: str
    reason: str
    step: str | None = None
    env: str | None = None
    after: str | None = None
    source: tuple[str, str] | None = None
    line: str | None = None
    sink: str = "log"
    assigned: str | None = None
    reads: tuple[str, ...] = ()


PUBLISH = ".github/workflows/reusable-release-publish.yml"
ARCHIVE = ".github/workflows/reusable-release-archive.yml"
DRAFTER = ".github/workflows/reusable-release-drafter.yml"
REFRESH = ".github/workflows/reusable-release-cd-refresh-master.yml"
TAG_REFUSAL = """if [[ "$TAG" == *[[:cntrl:]]* || "$TAG" == *'##['* ]]; then"""
SHA_CHECK = 'if [[ ! "$sha" =~ ^[0-9a-f]{40}$ ]]; then'
DRAFT_TAG = "${{ steps.draft.outputs.tag }}"
# The one assignment both setup-vale `install_dir` reasons rest on (#520),
# and the only lines that may bind the names it reads: `version` (refused
# unless it matches VERSION_RE after the last of them) and `work` (mktemp).
SETUP_VALE_INSTALL_DIR = 'install_dir="${RUNNER_TEMP}/setup-vale-${version}-$(basename "$work")"'
SETUP_VALE_INSTALL_DIR_READS = ('version=""', 'version="$INPUT_VERSION"', 'version="${versions[0]}"', 'work=""',
                                'work="$(mktemp -d "${RUNNER_TEMP}/setup-vale.XXXXXXXX")"')
TARGET_SHA = "${{ steps.align.outputs.target_sha || steps.draft.outputs.target_sha }}"
EXPECTED_CHECK = 'if [[ ! "$expected" =~ ^[0-9a-f]{40}$ ]]; then'

# The whole jq statement that prints the digest check's findings, as the guard
# joins a quote over lines (`;` at each line end). The escapes are in it.
ACTIONLINT_FINDINGS = (
    r"""jq -r ';  def clean: gsub("[[:cntrl:]]"; "?") | gsub("##\\["; "#?[");"""
    r""";  def data: clean | gsub("%"; "%25");"""
    r""";  def prop: data | gsub(":"; "%3A") | gsub(","; "%2C");"""
    r""";  .[]"""
    r""";  | "./\(.path | clean):\(.line): \(.uses | clean) is not pinned to a commit digest","""
    r""";    "::error file=\(.path | prop),line=\(.line),title=Unpinned action::"""
    r'''\(.uses | data) is not pinned to a commit digest";' "$findings"''')

ALLOWED: tuple[Allowed, ...] = (
    # reusable-release-publish.yml
    Allowed(PUBLISH, "TAG", env=DRAFT_TAG, source=("Resolve draft", TAG_REFUSAL),
            reason="Resolve draft refuses a tag with a control character or '##[' before it writes this output (#492)"),
    Allowed(PUBLISH, "tag", env=DRAFT_TAG, source=("Resolve draft", TAG_REFUSAL),
            reason="Python reads TAG, the same refused output (#492)"),
    Allowed(PUBLISH, "expected_prefix", step="Verify version-bearing-file alignment", env=DRAFT_TAG,
            source=("Resolve draft", TAG_REFUSAL), reason="a literal prefix plus the refused tag"),
    Allowed(PUBLISH, "TARGET_SHA", env=TARGET_SHA, source=("Resolve draft", SHA_CHECK),
            reason="the draft's target_sha passes ^[0-9a-f]{40}$ before it is written; align's is `git rev-parse HEAD`"),
    Allowed(PUBLISH, "sha", step="Verify version-bearing-file alignment", env=TARGET_SHA,
            source=("Resolve draft", SHA_CHECK), reason="Python reads TARGET_SHA, constrained as above"),
    Allowed(PUBLISH, "DRAFT_TARGET", env="${{ steps.draft.outputs.target_sha }}", source=("Resolve draft", SHA_CHECK),
            reason="passes ^[0-9a-f]{40}$ in Resolve draft before it is written"),
    Allowed(PUBLISH, "expected", step="Check the draft target against the expected commit",
            after=EXPECTED_CHECK, reason="refused above unless it is a 40-hex SHA"),
    Allowed(PUBLISH, "expected", step="Publish (flip draft=false)",
            source=("Check the draft target against the expected commit", EXPECTED_CHECK),
            reason="the same input, lowercased; the check step refuses it unless 40-hex and runs earlier in this job "
                   "whenever it is set"),
    Allowed(PUBLISH, "actual", step="Publish (flip draft=false)",
            reason="resolve_commit output: a lowercased 40-hex string or `git rev-parse --verify` output"),
    Allowed(PUBLISH, "total", step="Resolve draft", reason="`jq 'length'`, a number"),
    Allowed(PUBLISH, "sha", step="Resolve draft",
            reason="resolve_commit output, confirmed a commit by `git cat-file -e`; checked against "
                   "^[0-9a-f]{40}$ before the output write"),
    Allowed(PUBLISH, "new_sha", step="Align version-bearing files (primary path)", reason="`git rev-parse HEAD`"),
    Allowed(PUBLISH, "published_at", step="Publish (flip draft=false)", reason="`date -Is`"),
    Allowed(PUBLISH, "is_draft", step="Post-publish sanity", reason="`--jq .isDraft`, a JSON boolean"),
    Allowed(PUBLISH, "count", step="Detect project type and load version-bearing files",
            reason="`jq '.entries | length'`, a number"),
    Allowed(PUBLISH, "source", step="Detect project type and load version-bearing files",
            reason="`.source` of vbf.json, which the Python above sets to one of five literals"),
    Allowed(PUBLISH, "VALE_RESULT", step="Check the release notes with Vale", env="${{ steps.vale.outputs.result }}",
            reason="actions/setup-vale writes one of its fixed result words"),
    *(Allowed(PUBLISH, "ref", step=step,
              reason="resolve_commit's `echo \"${ref,,}\"`: runs only after ref matched ^[0-9a-fA-F]{40}$, and the "
                     "function is only called inside $(...)")
      for step in ("Resolve draft", "Publish (flip draft=false)")),
    Allowed(PUBLISH, "drafts", step="Resolve draft",
            reason="the draft list from `gh api`, piped only into jq, whose output lists each tagName with control "
                   "characters and '##[' masked (#515: a pipeline's last command prints to the log)"),
    Allowed(PUBLISH, "out", step="Attach HACS zip-release asset",
            reason="only passed to du; the line keeps the size field of du's first line"),
    # reusable-release-archive.yml
    Allowed(ARCHIVE, "TAG", env="${{ needs.resolve.outputs.tag }}", source=("Resolve draft", TAG_REFUSAL),
            reason="the resolve job refuses a tag with a control character or '##[' before it writes this output (#492)"),
    Allowed(ARCHIVE, "sha", step="Resolve draft", after='if [[ "$sha" != "$GITHUB_SHA" ]]; then',
            reason="equal to GITHUB_SHA below this check"),
    Allowed(ARCHIVE, "total", step="Resolve draft", reason="`jq 'length'`, a number"),
    Allowed(ARCHIVE, "artifact", step="Resolve draft", reason="a literal prefix plus a kernel UUID"),
    Allowed(ARCHIVE, "BUILT_SHA", env="${{ needs.resolve.outputs.target_sha }}",
            reason="equal to GITHUB_SHA, checked in the resolve job before it is written"),
    Allowed(ARCHIVE, "delimiter", step="Attach to the draft", reason="a literal prefix plus a kernel UUID"),
    Allowed(ARCHIVE, "files", step="Attach to the draft",
            reason="asset names the build job refused unless they match ^[A-Za-z0-9_+-][A-Za-z0-9._+-]*$"),
    Allowed(ARCHIVE, "dupes", step="Match assets", after='if [[ -n "$bad" ]]; then',
            reason="names that passed the ^[A-Za-z0-9_+-][A-Za-z0-9._+-]*$ check above"),
    # reusable-release-drafter.yml
    Allowed(DRAFTER, "CAPTURED_TAG", env="${{ steps.capture.outputs.captured_tag }}",
            source=("Capture project-context block",
                    """if [[ "$captured_tag" == *[[:cntrl:]]* || "$captured_tag" == *'##['* ]]; then"""),
            reason="the capture step skips a tag with a control character or '##[' before it writes this output (#492)"),
    Allowed(DRAFTER, "new_tag", step="Restore project-context block",
            after='if [[ "$new_tag" != "$CAPTURED_TAG" ]]; then', reason="equal to CAPTURED_TAG below this check"),
    # reusable-release-cd-refresh-master.yml
    Allowed(REFRESH, "rule_types", step="Determine the write strategy from the target's protection",
            reason="ruleset rule types, GitHub's own enum words joined by `jq join(\",\")`"),
    Allowed(REFRESH, "SOURCE_SHA", step="Refresh the presentation branch",
            reason="`git rev-parse --verify` output, a commit SHA"),
    # reusable-nodejs-coverage.yaml
    Allowed(".github/workflows/reusable-nodejs-coverage.yaml", "threshold", step="Enforce coverage threshold",
            reason="`Number(process.env.FAIL_UNDER)`, a number"),
    # reusable-release-drafter-autolabel.yml
    Allowed(".github/workflows/reusable-release-drafter-autolabel.yml", "label",
            reason="iterates the literal array type_labels"),
    Allowed(".github/workflows/reusable-release-drafter-autolabel.yml", "PR_NUMBER",
            after='if [[ ! "$PR_NUMBER" =~ ^[1-9][0-9]*$ ]]; then', reason="refused unless numeric"),
    # reusable-fork-guard.yaml
    Allowed(".github/workflows/reusable-fork-guard.yaml", "EVENT_NAME", env="${{ github.event_name }}",
            reason="an event name GitHub sets"),
    Allowed(".github/workflows/reusable-fork-guard.yaml", "2", step="Refuse protected-path changes from a fork",
            reason="finish()'s description; its call sites pass literals and counts (read by hand, NOT checked by "
                   "this guard)"),
    Allowed(".github/workflows/reusable-fork-guard.yaml", "resume", step="Refuse protected-path changes from a fork",
            reason="`openssl rand -hex 16`"),
    Allowed(".github/workflows/reusable-fork-guard.yaml", "path", step="Refuse protected-path changes from a fork",
            reason="printed with `printf %q` between ::stop-commands:: and its resume token, so no command is "
                   "processed"),
    # reusable-actionlint.yaml
    Allowed(".github/workflows/reusable-actionlint.yaml", "findings", step="Refuse actions without a commit digest",
            line=ACTIONLINT_FINDINGS,
            reason="a file jq reads; its paths and `uses:` texts are repository content, which the program's `clean`, "
                   "`data` and `prop` escape before they print. `line` pins that program, so a changed escape makes "
                   "this entry stale; what it does is read by hand, NOT checked by this guard, and held by "
                   "scripts/tests/test_reusable_actionlint.py "
                   "(test_repository_content_cannot_start_a_workflow_command and "
                   "test_control_characters_in_a_file_name_are_defused)"),
    # reusable-pr-lint.yaml
    Allowed(".github/workflows/reusable-pr-lint.yaml", "count", reason="`wc -l`, a number"),
    Allowed(".github/workflows/reusable-pr-lint.yaml", "n", after='if ! [[ "${n}" =~ ^[0-9]{1,9}$ ]]; then',
            reason="refused unless 1-9 digits"),
    Allowed(".github/workflows/reusable-pr-lint.yaml", "unreadable",
            reason="built only from n, refused unless 1-9 digits"),
    # reusable-pre-commit.yaml
    Allowed(".github/workflows/reusable-pre-commit.yaml", "key", step="Compute the hook-environment cache key",
            reason="no caller input: os-release, the installed pre-commit version, setup-python's path, a hashFiles digest"),
    # actions/setup-vale
    Allowed("actions/setup-vale/setup-vale.sh", "result",
            reason="finish()'s first argument; a literal result word at every call site (read by hand, NOT checked "
                   "by this guard)"),
    Allowed("actions/setup-vale/setup-vale.sh", "version", reason="refused unless it matches VERSION_RE, ^[0-9]+\\.[0-9]+\\.[0-9]+$"),
    Allowed("actions/setup-vale/setup-vale.sh", "sha256",
            reason="refused unless 64 hex digits: SHA_RE on the input, [0-9a-f]{64} on the version file's line"),
    Allowed("actions/setup-vale/setup-vale.sh", "install_dir", assigned=SETUP_VALE_INSTALL_DIR,
            reads=SETUP_VALE_INSTALL_DIR_READS,
            reason="RUNNER_TEMP plus the validated version plus a mktemp basename"),
    # Log lines that begin with a value (the leading-value rule).
    *(Allowed(PUBLISH, LEADING, step=step,
              reason="resolve_commit's `echo \"${ref,,}\"`, only ever called inside $(...), never printed")
      for step in ("Resolve draft", "Publish (flip draft=false)")),
    Allowed(".github/workflows/reusable-fork-guard.yaml", LEADING, step="Refuse protected-path changes from a fork",
            reason="finish()'s `echo \"$2\"`: every success description starts with a literal (read by hand, NOT "
                   "checked by this guard)"),
    Allowed("actions/setup-vale/setup-vale.sh", LEADING,
            reason="finish()'s `echo \"$message\"`: the one exit-0 message starts with a literal (read by hand, "
                   "NOT checked by this guard)"),
    # Env-file lines that begin with a value (the env-file line-start rule, #515).
    Allowed(ARCHIVE, ENV_LEADING, step="Attach to the draft",
            reason="the multi-line `uploaded` output's lines: asset names the build job refused unless they match "
                   "^[A-Za-z0-9_+-][A-Za-z0-9._+-]*$, then the closing delimiter, a literal prefix plus a kernel UUID "
                   "drawn in this step, which no asset name can know"),
    Allowed("actions/setup-vale/setup-vale.sh", ENV_LEADING, line='echo "$install_dir" >> "$GITHUB_PATH"',
            assigned=SETUP_VALE_INSTALL_DIR, reads=SETUP_VALE_INSTALL_DIR_READS, reason="RUNNER_TEMP plus the version refused unless it matches VERSION_RE plus a mktemp basename"),
    # Set by the runner, the same for every caller.
    *(Allowed("*", name, reason="set by the runner") for name in (
        "GITHUB_REPOSITORY", "GITHUB_SHA", "GITHUB_RUN_ID", "GITHUB_SERVER_URL",
        "RUNNER_OS", "RUNNER_ARCH", "RUNNER_TEMP", "GITHUB_ACTION_PATH",
    )),
    # Step-summary Markdown (#506): values left as Markdown on purpose.
    *(Allowed(PUBLISH, name, step="Disclose target state in job summary", sink="summary",
              reason="the login of the user who triggered the run, set by the runner; written after '@' so the "
                     "summary links the triggerer on purpose")
      for name in ("GITHUB_TRIGGERING_ACTOR", "GITHUB_ACTOR")),
    *(Allowed(PUBLISH, name, step="Disclose target state in job summary", sink="summary",
              reason="set by the runner; the run URL is built from them so that it autolinks")
      for name in ("GITHUB_SERVER_URL", "GITHUB_REPOSITORY", "GITHUB_RUN_ID")),
    Allowed(REFRESH, "REASON", step="Refuse: no permitted write path", env="${{ steps.strategy.outputs.reason }}",
            source=("Determine the write strategy from the target's protection", 'echo "reason=$reason"'),
            sink="summary",
            reason="the strategy step assigns reason only from literals, one with intended backticks (read by hand, "
                   "NOT checked by this guard)"),
)


@dataclass
class Body:
    path: str
    step: str
    env: dict[str, str]
    lines: list[str]
    first_line: int
    # Which `source` checks the lines hold, by check text, beside the lines
    # that answer was read from (`source_check`, #558): no part of the body.
    checks: tuple[list[str], dict[str, bool]] | None = field(default=None, compare=False, repr=False)
    # Its checks that run and stop the step, kept the same way (`checks_of`, #572).
    structure: tuple[list[str], Checks] | None = field(default=None, compare=False, repr=False)



def finding(path: str, line: int, step: str, message: str) -> dict:
    return {"path": path, "line": line, "step": step, "message": message}


# --- reading the files -------------------------------------------------------


def mapping_get(node: yaml.Node, key: str) -> yaml.Node | None:
    if not isinstance(node, yaml.MappingNode):
        return None
    for key_node, value_node in node.value:
        if isinstance(key_node, yaml.ScalarNode) and key_node.value == key:
            return value_node
    return None


def scalar(node: yaml.Node | None) -> str | None:
    return node.value if isinstance(node, yaml.ScalarNode) else None


def step_bodies(rel: str, text: str) -> list[Body]:
    root = yaml.compose(text)
    if root is None:
        return []
    step_lists = []
    jobs = mapping_get(root, "jobs")
    if isinstance(jobs, yaml.MappingNode):
        step_lists += [mapping_get(job, "steps") for _, job in jobs.value]
    runs = mapping_get(root, "runs")
    if runs is not None:
        step_lists.append(mapping_get(runs, "steps"))
    bodies = []
    for steps in step_lists:
        if not isinstance(steps, yaml.SequenceNode):
            continue
        for index, step in enumerate(steps.value):
            run = mapping_get(step, "run")
            if scalar(run) is None:
                continue
            env_node = mapping_get(step, "env")
            env = {}
            if isinstance(env_node, yaml.MappingNode):
                env = {k.value: (scalar(v) or "") for k, v in env_node.value if isinstance(k, yaml.ScalarNode)}
            name = scalar(mapping_get(step, "name")) or scalar(mapping_get(step, "id")) or f"step {index + 1}"
            # A block scalar's content starts on the line after `run: |`.
            first = run.start_mark.line + (2 if run.style in ("|", ">") else 1)
            bodies.append(Body(rel, name, env, run.value.split("\n"), first))
    return bodies


def candidate_files(root: Path) -> list[Path]:
    files = []
    workflows = root / ".github" / "workflows"
    if workflows.is_dir():
        files += [p for p in workflows.glob("reusable-*") if p.suffix in (".yml", ".yaml")]
    actions = root / "actions"
    if actions.is_dir():
        files += [p for p in actions.rglob("action.y*ml") if p.suffix in (".yml", ".yaml")]
        # A composite action keeps its shell beside action.yml; that is where
        # its messages are. A directory named exactly `test` holds fixtures.
        files += [p for p in actions.rglob("*.sh") if "test" not in p.relative_to(actions).parts]
    return sorted(files)


def bodies_of(root: Path, path: Path) -> list[Body]:
    rel = path.relative_to(root).as_posix()
    if path.suffix == ".sh":
        # The file's own carriage returns kept, as bash reads them (#554):
        # `read_text` would make a line feed of each, and of a CRLF one.
        return [Body(rel, path.name, {}, path.read_bytes().decode("utf-8").split("\n"), 1)]
    return step_bodies(rel, path.read_text(encoding="utf-8"))


# --- one run body --------------------------------------------------------------


@dataclass
class Logical:
    """A statement-ish unit: physical lines joined at a trailing backslash."""

    index: int  # first physical line, 0-based within the body
    text: str
    lang: str  # sh, py, js, data
    dest: str = "log"  # where a heredoc's stdout goes: log, file, envfile, summary, pipe
    origin: int = -1  # a heredoc line: the unit of the command that opened it
    expands: bool = False  # a heredoc line the shell expands: its delimiter is unquoted
    piped: bool = False  # a heredoc line whose opener has a pipe: its stdout may reach the log
    # An env-file heredoc line whose opener writes only another file
    # descriptor there (`2>> "$GITHUB_OUTPUT"`): its stdout is the log (#513).
    fd_logged: bool = False
    # A heredoc line whose opener writes the step summary as well as the
    # destination above (`>> "$GITHUB_STEP_SUMMARY" 2>> "$GITHUB_OUTPUT"`):
    # the summary rule reads it too (#513).
    summary: bool = False
    # A statement `quote_joined` stopped joining after JOINED_LINES lines
    # with a quote, `${`, `$(`, backtick or `$'` still open (#520).
    long: bool = False

    def stdout_logged(self) -> bool:
        """A Python or Node heredoc line's stdout prints are read as log lines (#511).

        Where the heredoc's stdout is the log, and -- failing closed -- where
        its opener pipes it into a command, whatever that command does with
        it: `| cat` and `| tee` print it to the log, and the guard doesn't
        follow a pipeline's output (`| tee -a "$GITHUB_OUTPUT"` is read as an
        env-file heredoc as well, `| jq . > out.json` as the log all the same).
        So does one whose opener writes only stderr or another file descriptor
        into an env file (`2>> "$GITHUB_OUTPUT"`), its stdout left on the log
        (#513).
        """
        return self.dest == "log" or self.piped or self.fd_logged


def unquoted(text: str, fill: str = " ", backticks: bool = False) -> str:
    """The text with quoted strings and `$(...)` blanked, for finding `|` and `>`.

    `fill` is the character they are blanked with: a space by default, a
    word character where word boundaries must survive (`"a"#` is one word).
    With `backticks`, a backtick substitution outside quotes is blanked like
    a `$(...)` too (#515): its `|`, `;` and `>` are its commands', so ``echo
    `true | tee f` "$V"`` is a print to the log, as `echo $(true | tee f)
    "$V"` is. `logged_prints` reads a line both ways, failing closed: a line
    read with a backtick's text as its own -- the reading before #515 --
    keeps every print it found.
    """
    return _unquoted(text, fill, backticks)[0]


def opens_substitution(text: str) -> bool:
    """The line leaves a `$(`, `<(` or `>(` open: the substitution goes on over lines (#513)."""
    return _unquoted(text, " ")[1] > 0


@lru_cache(maxsize=1 << 16)
def _unquoted(text: str, fill: str, backticks: bool = False) -> tuple[str, int]:
    """`unquoted`, and the depth of `$(...)` left open at the end of the text.

    A `#` that starts a word inside a `$(`, `<(` or `>(` -- outside the
    quotes there -- starts a comment that runs to the line end, a `)` in it
    included (#520): the substitution stays open, so the depth returned is
    the one at that `#` and the line reads as one that leaves it open (`echo
    "$V" $(true # x) > f`, then `)`: `> f` is comment text, not the print's
    redirect). The text is blanked as before: what the rest of the line
    holds is still read where that refuses (a summary write there).
    """
    out = []
    # One entry per open substitution: the quote open in it, and the `(`
    # opened in it and not yet closed.
    i, quote, levels, commented = 0, None, [], 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'" and not (levels and levels[-1][0] == "'"):
            out.append(fill * len(text[i:i + 2]))
            i += 2
            continue
        if quote == "`":
            # A backtick substitution outside quotes, up to the next unescaped
            # backtick or the end of the line (#515).
            quote = None if c == "`" else quote
            out.append(fill)
        elif quote == "'":
            quote = None if c == "'" else quote
            out.append(fill)
        elif levels:
            # Quotes inside the substitution are tracked: a `(` or `)` in one
            # is text, as bash reads it (`<(echo "a ) $V")`, `$(: ")")`,
            # #582), a `$(` in its double quotes opens one of its own
            # (`$(: "$(: ")")")`), a backslash escapes in a `$'...'` there,
            # and a `#` there starts no comment.
            top = levels[-1]
            opens = False
            if commented:
                pass
            elif top[0] in ("'", "$'"):
                top[0] = None if c == "'" else top[0]
                c = ""
            elif top[0] == '"':
                top[0] = None if c == '"' else top[0]
                opens = text.startswith("$(", i)
                c = ""
            elif c in "'\"":
                top[0] = "$'" if c == "'" and ansi_c_opens(text, i) else c
            elif c == "#" and text[i - 1] in " \t;&|()":
                commented = len(levels)
            else:
                opens = text.startswith(("$(", "<(", ">("), i)
            if opens:
                levels.append([None, 0])
                out.append(fill * 2)
                i += 2
                continue
            if c == "(":
                top[1] += 1
            elif c == ")" and top[1]:
                top[1] -= 1
            elif c == ")":
                levels.pop()
            out.append(fill)
        elif text.startswith(("$(", "<(", ">("), i):
            levels.append([None, 0])
            out.append(fill * 2)
            i += 2
            continue
        elif quote == '"':
            quote = None if c == '"' else quote
            out.append(fill)
        elif c in "'\"" or (c == "`" and backticks):
            quote = c
            out.append(fill)
        else:
            out.append(c)
        i += 1
    return "".join(out), commented or len(levels)


# A stdout redirect whose target is the log after all: a standard stream by
# its path, or a process substitution (`> >(cat)`), whose output the guard
# doesn't follow (#513).
LOG_TARGET = re.compile(r"""\s*(?:["']?(?:/dev/std(?:out|err)|/dev/fd/0*[12]|/proc/self/fd/0*[12])\b|>\()""")


# A redirect of stdout into a file: `>`, `>>`, `>|`, and `1>>`, `01>>`, `&>>`
# -- not one of another descriptor (`2>> f`, `2> f`, `12>> f`), whose second
# `>` is no stdout redirect of its own (#515). (`1> f` and `&> f` stay read as
# the log, as before.)
STDOUT_REDIRECT = re.compile(r"(?<![0-9&<>])(?:&(?=>>)|0*1(?=>>))?(?P<op>>>?)(?!&)\s*")
# A redirect whose descriptor a variable names (`{n}> f`, `{fd}>> f`): bash
# opens a new descriptor onto the file and stores its number in the name, and
# stdout stays where it was (#581). Only a word of its own is one -- `x{n}> f`
# and `"x"{n}> f` are a word and a stdout redirect, `${n}> f` an expansion
# and one. Read on `unquoted(text, "x")`, where a quote stays part of its word.
FD_VARIABLE = re.compile(r"(?:^|(?<=[\s;&|()]))\{[A-Za-z_][A-Za-z0-9_]*\}(?=[<>])")


def fd_variables_blanked(text: str, bare: str) -> str:
    """`bare`, the line's unquoted text, with each FD_VARIABLE written as digits: another descriptor's redirect (#581).

    A blank before the `{` that a backslash escapes joins it to the word
    before (`a\\ {n}> f`): read as stdout's, failing closed.
    """
    words = unquoted(text, "x")
    out = bare
    for m in FD_VARIABLE.finditer(words):
        i = m.start()
        if i >= 2 and words[i - 1] in " \t" and words[i - 2] == "\\":
            continue
        if bare[i:m.end()] != m.group():
            continue  # inside text the line's reading blanked: not its redirect
        out = out[:i] + "9" * (m.end() - i) + out[m.end():]
    return out
# A duplication of stdout onto another descriptor (`>&2`, `1>&2`, `>&3`,
# `>&"$fd"`) -- not `>&-`, which closes it, nor `>& file`, bash's `&> file`,
# nor another descriptor's (`2>&1`). Read on unquoted text, where a quoted
# target is blank: it counts.
STDOUT_DUP = re.compile(r"(?<![0-9])(?:0*1)?>&(?!\s*-)(?!\s*[A-Za-z_./])")


# A redirect's target word: plain characters, escapes and quoted pieces up to
# the next blank or operator (`/dev/std"err"`, `"$f"`, `"${RUNNER_TEMP}"/x`),
# after the `|` of `>|`.
TARGET_WORD = re.compile(r"""\|?\s*(?P<word>(?:[^\s;&|()<>"'\\]|\\.|"(?:[^"\\]|\\.)*"|'[^']*')+)""")
# A target word, its double quotes removed, that is one plain `$name` or
# `${name}`, or one that starts with one followed by `/`.
WHOLE_NAME = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))")
LEADING_NAME = re.compile(r"\$(?:\{([A-Za-z_][A-Za-z0-9_]*)\}|([A-Za-z_][A-Za-z0-9_]*))(?=/)")
# The runner's own directories: a target that starts with one, then `/` and a
# literal rest that doesn't climb out with `..`, is a path below it.
RUNNER_DIRS = frozenset({"RUNNER_TEMP", "GITHUB_WORKSPACE", "GITHUB_ACTION_PATH", "RUNNER_TOOL_CACHE"})
# The runner's env files and the summary, as a whole target word in the one
# spelling ENV_FILE and SUMMARY_FILE read (at most one quote on either side,
# `"$GITHUB_OUTPUT"`, `${GITHUB_ENV}`): that file, which the env-file and
# summary rules read on the line. Any other spelling (`""$GITHUB_OUTPUT`) is
# a target neither rule sees, read as unreadable (#517).
RUNNER_FILE = re.compile(r"""["']?\$\{?GITHUB_(?:OUTPUT|ENV|STATE|PATH|STEP_SUMMARY)\b\}?["']?""")
# What a stdout redirect target may expand and still be read as a file
# (#517), set by `audit_body` for the body it reads (`file_target_names`):
# the names the body assigns only a path that can't be a standard stream,
# and the runner directories neither the body nor the step's `env:` sets.
# Outside it neither is, and every expanded target is read as the log.
FILE_TARGETS: ContextVar[frozenset[str]] = ContextVar("FILE_TARGETS", default=frozenset())
TRUSTED_DIRS: ContextVar[frozenset[str]] = ContextVar("TRUSTED_DIRS", default=frozenset())
# A stdout redirect with a target word: `>`, `>>`, `>|`, `1>`, `1>>`, `&>`,
# `&>>` -- not another descriptor's (`2> f`), a duplication (`>&2`) or a
# process substitution (`> >(cat)`).
STDOUT_TARGET = re.compile(r"(?<![0-9&<>])(?:&|0*1)?>>?(?![&(>])")


def stream_path(path: str) -> bool:
    """A literal path, its quotes and backslashes removed, may name a standard stream, a descriptor or a device (#517).

    Read after collapsing `//` and `/./`: anything below `/dev` or `/proc`
    but `/dev/null`, and any path that climbs out with `..` towards a `dev`
    or `proc` directory (`../../dev/stderr` from the workspace is
    `/dev/stderr`), failing closed.
    """
    parts = [p for p in path.split("/") if p not in ("", ".")]
    if path.startswith("/") and parts and parts[0] in ("dev", "proc") and parts != ["dev", "null"]:
        return True
    return ".." in parts and any(p in ("dev", "proc") for p in parts)


def unreadable_target(word: str, files: frozenset[str] | None = None, dirs: frozenset[str] | None = None,
                      runner_files: bool = True) -> bool:
    """A redirect's target word may be a standard stream, read as the log (#517).

    The guard believes a plain file only where it can read the word with
    certainty, as bash passes it:

      * a word with a glob character (`*`, `?`, `[`) or a leading `~` is
        unreadable: bash may expand it (`/de?/stderr`);
      * a word without an expansion is read as a path, its quotes and
        backslashes removed (`/dev/std"err"`, `\\/dev/stderr`: `stream_path`);
      * a word that is one plain `$name` or `${name}`, double-quoted or not,
        is a file where `files` (FILE_TARGETS by default) holds the name;
        and, with `runner_files`, a word that names an env file or the
        summary exactly as ENV_FILE and SUMMARY_FILE read it (RUNNER_FILE),
        so the env-file or summary rule reads the line -- not on an
        assignment's right-hand side (`f=$GITHUB_OUTPUT`), whose name the
        rules don't follow;
      * a word that starts with a plain expansion of a runner directory in
        `dirs` (TRUSTED_DIRS by default), then `/` and a literal rest without
        a `..` component, is a file below it (`"${RUNNER_TEMP}/x"`);
      * any other word with an expansion -- a name joined into a word
        (`"/$p/stderr"`, `"$f/x"`), `$1`, `${f:-x}`, `$(cmd)`, a backtick, a
        `$` next to a single quote or a backslash -- is unreadable.
    """
    files = FILE_TARGETS.get() if files is None else files
    dirs = TRUSTED_DIRS.get() if dirs is None else dirs
    if runner_files and RUNNER_FILE.fullmatch(word):
        return False
    if re.search(r"[*?\[]", word) or word.startswith("~"):
        return True
    if not re.search(r"[$`]", word):
        return stream_path(re.sub(r"""\\(.)|["']""", r"\1", word))
    if re.search(r"['\\`]", word):
        return True
    plain = word.replace('"', "")
    whole = WHOLE_NAME.fullmatch(plain)
    if whole:
        return (whole.group(1) or whole.group(2)) not in files
    lead = LEADING_NAME.match(plain)
    if lead and (lead.group(1) or lead.group(2)) in dirs:
        rest = plain[lead.end():]
        return "$" in rest or ".." in rest.split("/")
    return True


def destination(text: str, backticks: bool = False, extended: bool = True) -> str:
    """Where a shell line's stdout goes: log, file, envfile, summary or pipe.

    A redirect to `/dev/stdout`, `/dev/stderr`, `/dev/fd/1` or `2`,
    `/proc/self/fd/1` or `2`, or into a process substitution `>(...)` is the
    log (#513), failing closed: one such redirect makes the line a log line,
    whatever other redirect it holds. Another descriptor's redirect (`2>>
    f`) leaves stdout on the log, and so does a duplication of stdout after
    the last file redirect (`> f >&2`, #515).

    Since #517 what takes the line off the log -- a file redirect, a pipe --
    is read only on the line without its trailing comment (`code_of`), and
    what keeps it there -- a stream target, a target the guard can't read as
    a plain file (`unreadable_target`), a duplication of stdout after the
    last file redirect -- on the whole line, as before: `echo "$V" # > f`
    and `echo "$V" # | grep q > f` print to the log, and a `#` the guard
    takes for a comment's start though bash doesn't (`${x:- #}`, a
    backtick's) can only make the reading stricter. A line that leaves a
    `$(`, `<(` or `>(` open is read as the log: the statement goes on, its
    redirects too, on the next line (`echo "$V" > f $(true #`, then `) >&2`)
    -- also one whose substitution a comment keeps open (`echo "$V" $(true
    # x) > f`, then `)`, #520: `_unquoted`) -- and, since #520, one that
    leaves a quote, a `${`, a backtick or a `$'...'` open (`echo "$V" > f
    "`, then `" >&2`: `open_contexts`).
    A redirect whose descriptor a variable names (`{n}> f`) opens another
    descriptor and leaves stdout where it is (#581, `fd_variables_blanked`).
    `backticks`: as in `unquoted`; `extended=False` is the reading before
    #517.
    """
    bare = unquoted(text, backticks=backticks)
    if ENV_FILE.search(text):
        return "envfile"
    if writes_summary(text, backticks, numbered=False):
        return "summary"
    if not extended:
        redirects = list(STDOUT_REDIRECT.finditer(bare))
        if PIPE.search(bare):
            return "pipe"
        if any(LOG_TARGET.match(text, m.end("op")) for m in redirects):
            return "log"
        if redirects and any(m.start() > redirects[-1].start() for m in STDOUT_DUP.finditer(bare)):
            return "log"
        for m in redirects:
            if ENV_FILE.search(text[m.start():]):
                return "envfile"
            return "file"
        return "log"
    # A `{name}>` opens another descriptor, no stdout redirect (#581).
    redirects = list(STDOUT_REDIRECT.finditer(fd_variables_blanked(text, bare)))
    if opens_substitution(text):
        return "log"  # a substitution over lines: what follows on the next line is the statement's too
    if open_contexts(text):
        return "log"  # likewise a quote, `${`, backtick or `$'` left open (#520)
    code = len(code_of(text))
    if PIPE.search(bare, 0, code):
        return "pipe"
    if PIPE.search(bare):
        return "log"  # a pipe in the comment only: no pipe, but no file redirect believed either
    if any(LOG_TARGET.match(text, m.end("op")) for m in redirects):
        return "log"
    if any(unreadable_target(w.group("word")) for m in redirects if (w := TARGET_WORD.match(text, m.end("op")))):
        return "log"
    files = [m for m in redirects if m.start() < code]
    # The last stdout redirect wins: `> f >&2` prints to the log (#515).
    if not files or any(m.start() > files[-1].start() for m in STDOUT_DUP.finditer(bare)):
        return "log"
    if ENV_FILE.search(text[files[0].start():]):
        return "envfile"
    return "file"


# A `>` with the digits right before it: a descriptor's redirect where the
# digits are a word of their own (`2>`, ` 01>`), else stdout's (`a2>`).
DIGITS_BEFORE = re.compile(r"(?<![0-9<])([0-9]*)>")
# What may stand right before a descriptor's digits: they start a word there.
WORD_START = frozenset(" \t;&|()")


def writes_summary(text: str, backticks: bool = False, numbered: bool = True) -> bool:
    """A shell line writes the step summary somewhere: a redirect there or a `tee`/`dd` into it.

    `destination` names one sink per line and an env file comes first, so a
    line that writes both reads as an env-file line there; the summary rule
    asks this instead, so such a line is read by both (#513). A pipeline into
    the summary still ends there.

    A stdout redirect spelled with its descriptor (`1> "$GITHUB_STEP_SUMMARY"`,
    `01>`, #520) writes there too, as does one after digits that aren't a
    word of their own (`a1>`, `"x"2>`: bash reads the word and a plain `>`);
    only another descriptor's (`2> "$GITHUB_STEP_SUMMARY"`) doesn't, as
    before. `numbered=False` is the reading before #520, which `destination`
    keeps: a line it read as the log stays read so, and the summary rule
    reads it as well.
    """
    if SUMMARY_TEE.search(text):
        return True
    bare = unquoted(text, backticks=backticks)
    if not numbered:
        return any(SUMMARY_FILE.match(text, m.start()) for m in re.finditer(r"(?<![0-9<])>", bare))
    for m in DIGITS_BEFORE.finditer(bare):
        digits = m.group(1)
        if digits and (m.start() == 0 or text[m.start() - 1] in WORD_START) and int(digits) != 1:
            continue  # another descriptor's redirect: stdout stays where it was
        if SUMMARY_FILE.match(text, m.end() - 1):
            return True
    return False


# A redirect operator at the start of a command, its descriptor too (`> f
# cat`, `2>&1 tee`, `{n}> f cat`): read on unquoted text, up to its target.
LEADING_REDIRECT = re.compile(r"\s*(?:[0-9]+|\{[A-Za-z_][A-Za-z0-9_]*\})?(?:&>>|&>|>>|>\||>&|<&|<>|<<<|<<-?|>|<)")


# A word of a command as bash splits it, quotes and backslashes kept.
STAGE_WORD = re.compile(r"""\s*((?:[^\s;&|()<>"'\\]|\\.|"(?:[^"\\]|\\.)*"|'[^']*')+)""")
# An assignment before a command's word (`x=1 tee`, `a[0]=1`, `x+=1`).
STAGE_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])?\+?=")
# Commands that run the command their words name, with the options each
# takes without an argument: a stage's command is read after them (#581).
COMMAND_WRAPPERS = {"command": {"-p"}, "builtin": set(), "exec": {"-c", "-l", "-cl", "-lc"},
                    "env": {"-i", "-", "--ignore-environment"}, "nohup": set()}


def command_word(text: str, bare: str) -> str | None:
    """The word of the command a pipeline stage runs, read as bash reads it (#581).

    After the redirects that stand before it (`> f cat`: `cat`), the
    assignments (`x=1 tee`) and the commands that run the next word as the
    command (`command`, `builtin`, `exec`, `env`, `nohup`, `COMMAND_WRAPPERS`,
    with their options that take no argument and `--`), its quotes and
    backslashes removed (`\\tee`, `'t'ee`: `tee`). `bare` is `text`
    unquoted, offsets kept. A redirect target is read as TARGET_WORD reads
    it, a process substitution (`> >(cat) tee`) as the blank `unquoted`
    leaves for it. None -- read as the log by `pipes_to_log` -- where the
    word isn't read so: a target that isn't, a word bash expands (`$cmd`,
    `x=$(...)`), a wrapper's option the guard doesn't know (`exec -a n`,
    `env -u x`).
    """
    i = 0
    wrapper: str | None = None
    options = True  # a wrapper's options not yet ended by `--`
    while True:
        if m := LEADING_REDIRECT.match(bare, i):
            target = TARGET_WORD.match(text, m.end())
            if target is not None:
                i = target.end()
            elif re.match(r"\s*[<>]\(", text[m.end():]) and not bare[m.end():m.end() + 2].strip():
                i = m.end()  # the substitution is blank in `bare`: the next word is the command's
            else:
                return None
            continue
        w = STAGE_WORD.match(text, i)
        if w is None:
            words = bare[i:].split()
            return words[0] if words else ""
        raw = w.group(1)
        if "`" in raw or text[w.end():w.end() + 1] == "(":
            return None
        if STAGE_ASSIGNMENT.match(raw) and wrapper in (None, "env"):
            i = w.end()
            continue
        if "$" in raw:
            return None
        word = re.sub(r"""\\(.)|["']""", r"\1", raw)
        if wrapper is not None and options and word.startswith("-"):
            if word == "--":
                options = False
            elif word not in COMMAND_WRAPPERS[wrapper]:
                return None
            i = w.end()
            continue
        if word.rsplit("/", 1)[-1] in COMMAND_WRAPPERS:
            wrapper, options = word.rsplit("/", 1)[-1], True
            i = w.end()
            continue
        return word


def names_tee_or_cat(text: str) -> bool:
    """A word of a pipeline stage, its quotes and backslashes removed, names `tee` or `cat` (#581).

    A stage whose command runs another command it names (`time tee`, `nice
    -n 1 tee`, `stdbuf -o0 tee`, `timeout 5 tee`, `sh -c "tee f"`, `busybox
    tee`) -- read as one into `tee` or `cat` wherever the word stands,
    failing closed (`| grep -v cat > f` too).
    """
    for w in STAGE_WORD.finditer(text):
        for word in re.sub(r"""\\(.)|["']""", r"\1", w.group(1)).split():
            if word.rsplit("/", 1)[-1] in ("tee", "cat"):
                return True
    return False


def pipes_to_log(text: str, backticks: bool = False) -> bool:
    """A shell line pipes into `tee` or `cat`, which print what they read to the log (#513).

    Failing closed: wherever `tee` writes besides, and whatever follows `cat`
    (`| cat > f` is read as the log too) -- or stands before it (`| > f cat`,
    `| > f tee /dev/stderr`, #581): the command's word is read after the
    redirects, assignments and wrappers before it (`| x=1 tee`, `| command
    tee`, `| \\tee`, `command_word`), and a stage whose command word the
    guard can't read that way is read as the log -- as is one that names
    `tee` or `cat` anywhere (`| nice tee`, `| sh -c "tee f"`,
    `names_tee_or_cat`).
    """
    segments = statements_of(text, backticks)
    for i, (_, _, separator) in enumerate(segments[:-1]):
        if separator != "|":
            continue
        j = i + 1
        if j + 1 < len(segments) and not segments[j][1].strip() and segments[j][2] == "&":
            j += 1  # `|&`, which `statements_of` splits into `|` and `&`
        word = command_word(segments[j][0], segments[j][1])
        if word is None or word.rsplit("/", 1)[-1] in ("tee", "cat") or names_tee_or_cat(segments[j][0]):
            return True
    return False


# A stdout redirect into an env file of a file descriptor other than stdout
# (`2>> "$GITHUB_OUTPUT"`): stdout stays where the rest of the line sends it.
OTHER_FD_TO_ENV_FILE = re.compile(
    r"""(?<![0-9&>])0*(?:[02-9]|[1-9][0-9]+)>>?\|?\s*["']?\$\{?GITHUB_(?:OUTPUT|ENV|STATE|PATH)\b\}?["']?""")


# A heredoc opener's whole delimiter word, quoted in part or not (`<<P"Y"`,
# `<<"E"OF`, `<<E\OF`, `<<'E'"O"F`).
HEREDOC_WORD = re.compile(
    r"""(?<!<)(<<-?\s*)((?:[A-Za-z0-9_.-]|\\[A-Za-z0-9_.-]|'[A-Za-z0-9_.-]*'|"[A-Za-z0-9_.-]*")+)""")
PARTLY_QUOTED_NAME = "<heredoc delimiter>"
# The start of the finding of a delimiter that runs on past the name (#552).
RUNS_ON_FINDING = f"`{PARTLY_QUOTED_NAME}`: this heredoc's delimiter runs on"


def partly_quoted_delimiter(text: str) -> bool:
    """A heredoc opener on the line whose delimiter word HEREDOC reads only in part (#515).

    bash takes the whole word after `<<`, its quotes and backslashes removed,
    as the delimiter, quoted when any part of it is: `<<"E"OF` ends on `EOF`,
    `<<P"Y"` on `PY`. HEREDOC reads the first part only (`E`, `P`), so such a
    heredoc would never end, and every line after it would be read as its
    data -- refused instead (`<heredoc delimiter>`).
    """
    for m in HEREDOC_WORD.finditer(text):
        first = re.match(r"""(\\?)(['"]?)[A-Za-z_][A-Za-z0-9_.-]*\2""", m.group(2))
        if first is not None and first.end() < len(m.group(2)):
            return True
    return False


# A `<<` and its blanks, but none of a here-string's `<<<`.
HEREDOC_OPERATOR = re.compile(r"(?<!<)<<(?!<)-?[ \t]*")


def unreadable_delimiter(text: str) -> bool:
    """A heredoc opener on the line whose delimiter word HEREDOC reads none of, or that holds `$` or a backtick (#532).

    bash takes the word after `<<` up to a blank or `|&;()<>` outside a
    quote (but a `<(` or `>(`, #552) as the delimiter, as written:
    ``<<`true` `` ends on `` `true` ``,
    `<<$E` on `$E`, `<<1E` on `1E`, `<<E$x` on `E$x`. HEREDOC reads no
    heredoc there, or one that ends on the first part (`E`), so the guard
    reads the heredoc's lines as statements -- and one of them that looks
    like an opener (`: <<'Z'`) as a heredoc of its own, the lines after it
    as its data -- refused instead (`<heredoc delimiter>`). So is a word
    with a backslash-quoted character other than a letter, digit, `_`, `.`
    or `-` (`<<E\\ F` ends on `E F`, `<<'E'\\'` on `E'`, #542). A `<<` that
    is text or a shift to bash (`stray_at`, read as under STRAY_EXTENDED and
    STRAY_NESTED) opens nothing and isn't read. A word HEREDOC reads a first
    part of, followed by another character than `$`, a backtick or such a
    backslash, is read as before: in part quoted by
    `partly_quoted_delimiter` (#515), and otherwise as running on past the
    name by `delimiter_runs_on` (`<<E{x}`, #552; `echo a[1<<true] > f`,
    #557).
    """
    return delimiter_faults(text)[0]


def delimiter_runs_on(text: str) -> bool:
    """A heredoc opener on the line whose delimiter runs on past the name HEREDOC reads (#552).

    bash takes the word after `<<` up to a blank or `|&;()<>` outside a
    quote, but for a `<(` or `>(`, a process substitution that goes on with
    the word, as the delimiter: `<<E{x}` ends on `E{x}`, `<<E<(x)` on
    `E<(x)`, `<<E" F"` on `E F`.
    HEREDOC reads the name (`E`) only, so the heredoc would end for the
    guard on `E`, and a line between the two that bash runs as a statement
    (`echo "$V"`) is read as its data -- refused instead (`<heredoc
    delimiter>`). Running on is a character after the name other than a
    letter, digit, `_`, `.`, `-`, a quote or a backslash outside a quote, a
    `<(` or `>(`, or inside one a character other than a letter, digit,
    `_`, `.`, `-` and the closing quote -- a backslash before a letter
    between double quotes too, which bash keeps (`<<E"\\a"` ends on
    `E\\a`); a `$`, a backtick or a backslash-quoted other character
    first is `unreadable_delimiter`'s, a quoted part of letters, digits,
    `_`, `.` and `-` `partly_quoted_delimiter`'s (#515). A `]` runs on as
    well, also one that closes a `[` the text before the `<<` left open
    (`echo a[1<<true] > f` ends on `true]`, `echo [<<E]{x}` on `E]{x}`,
    #557). Not read so: a `<<` that is text or a shift to bash (`stray_at`:
    `a[1<<E]=x`, `$[ 1<<E ]`).
    """
    unreadable, runs_on = delimiter_faults(text)
    return runs_on and not unreadable


# The characters of a name HEREDOC reads, and those that end a word in bash
# outside a quote (the line's end besides).
NAME_CHARACTER = re.compile(r"[A-Za-z0-9_.-]")
WORD_END = " \t|&;()<>"


def delimiter_faults(text: str) -> tuple[bool, bool]:
    """Whether a heredoc opener on the line is `unreadable_delimiter`'s, and whether one runs on past its name (#552).

    Each read as their docstrings state, on the `<<`s that aren't text or a
    shift to bash (`stray_at`); the line's reading stops at the first
    unreadable one.
    """
    if "<<" not in text:
        return False, False
    # The rest of a word, read on from (offset, open quote): whether it holds
    # a `$`, a backtick or a backslash-quoted character other than a letter,
    # digit, `_`, `.` or `-` (#542), and whether, up to there, it runs on
    # past the name (#552). Kept for the line, so each is read once, not once
    # per `<<` whose word runs over it.
    seen: dict[tuple[int, str | None], tuple[bool, bool]] = {}
    runs_on_found = False
    tokens = STRAY_EXTENDED.set(True), STRAY_NESTED.set(True)
    try:
        for m in HEREDOC_OPERATOR.finditer(text):
            read = HEREDOC.match(text, m.start())
            if read is None:
                if m.end() == len(text) or text[m.end()] in WORD_END:
                    continue  # no word
                held, runs_on = True, False
            else:
                i, quote = read.end(), None
                end: tuple[bool, bool] | None = None
                walked: list[tuple[tuple[int, str | None], bool]] = []
                while end is None:
                    if (i, quote) in seen:
                        end = seen[i, quote]
                        break
                    state, on = (i, quote), False
                    c = text[i] if i < len(text) else ""
                    if not c:
                        end = False, False  # the line's end
                    elif c in "$`":
                        end = True, False
                    elif quote == "'":
                        if c == "'":
                            quote = None
                        else:
                            on = NAME_CHARACTER.fullmatch(c) is None
                    elif c == "\\":
                        if not re.fullmatch(r"[A-Za-z0-9_.-]?", text[i + 1:i + 2]):
                            end = True, False
                        elif quote == '"' and i + 1 < len(text):
                            # Kept between double quotes: `<<E"\a"` ends on
                            # `E\a`.
                            on = True
                        i += 1
                    elif quote == '"':
                        if c == '"':
                            quote = None
                        else:
                            on = NAME_CHARACTER.fullmatch(c) is None
                    elif c in "'\"":
                        quote = c
                    elif c in WORD_END:
                        # A `<(` or `>(` goes on with the word, a process
                        # substitution: `<<E<(x)` ends on `E<(x)`.
                        on = c in "<>" and text[i + 1:i + 2] == "("
                        end = False, False
                    else:
                        on = NAME_CHARACTER.fullmatch(c) is None
                    walked.append((state, on))
                    i += 1
                held, runs_on = end
                for state, on in reversed(walked):
                    runs_on = runs_on or on
                    seen[state] = held, runs_on
                if not held and (not runs_on or runs_on_found):
                    continue  # read already: only an unreadable one counts on
            if stray_at(text, m.start(), (), scan_prefix(text, m.start())):
                continue
            if held:
                return True, runs_on_found
            runs_on_found = True
    finally:
        STRAY_NESTED.reset(tokens[1])
        STRAY_EXTENDED.reset(tokens[0])
    return False, runs_on_found


def heredoc_reading(text: str, match: re.Match, extended: bool = True) -> tuple[str, bool, bool, bool]:
    """How a heredoc opened by `match` on the shell line `text` is read: destination, piped, fd_logged, summary.

    Read from the whole line, its other statements' redirects included, not
    from the heredoc's own statement; `ambiguous_heredoc_opener` refuses a
    line where the two differ (#515), compared in the reading before #517
    (`extended=False`, see `destination`), so a line refused as ambiguous
    stays refused.
    """
    rest = text[:match.start()] + text[match.end():]
    dest = destination(rest, extended=extended)
    piped = PIPE.search(unquoted(text[:match.start()] + " " + text[match.end():])) is not None
    fd_logged = dest == "envfile" and destination(OTHER_FD_TO_ENV_FILE.sub(" ", rest), extended=extended) == "log"
    return dest, piped, fd_logged, writes_summary(rest)


def heredoc_on_closer(text: str, match: re.Match) -> bool:
    """The heredoc opened by `match` is fed to a group, compound or subshell on its closer (#517).

    `} <<EOF`, `done <<EOF`, `fi <<EOF`, `) <<EOF`: the heredoc's command is
    the closer, its lines the input of the commands inside.
    """
    return fed_on_closer(text, match.start())


def closer_inputs(text: str) -> list[int]:
    """Offsets of every here-string (`<<<`) and input process substitution (`< <(...)`, `<(...)`) on a line (#517)."""
    found = [m.start() for m in re.finditer(r"<<<", unquoted(text))]
    return found + [start - 2 for kind, start, _ in process_substitutions(text) if kind == "<"]


def fed_on_closer(text: str, at: int) -> bool:
    """What stands at offset `at` -- a heredoc, a here-string, `< <(...)` -- is the input of a closer (#517)."""
    return at in closer_fed(text, [at])


# The first word of a statement or pipeline stage, up to an operator.
FIRST_WORD = re.compile(r"\s*([^\s<>;&|()]*)")


def closer_fed(text: str, inputs: list[int] | None = None) -> list[int]:
    """The offsets among `inputs` (`closer_inputs` by default) whose input feeds a closer (#517).

    Its stage -- after the last `;`, `&&`, `||`, `&`, `(`, `)` or pipe before
    it -- starts with `}`, `done`, `fi` or `esac`, or follows a subshell's `)`
    (`( cat >&2 ) > f <<< "$V"`: what stands between the `)` and the input
    can only be the subshell's redirects). One pass over the line for all
    of them, so a line of many inputs stays linear.
    """
    inputs = closer_inputs(text) if inputs is None else inputs
    if not inputs:
        return []
    bare = unquoted(text)
    seps = sorted([(m.end(), m.group()) for m in PIPELINE_SPLIT.finditer(bare)]
                  + [(m.end(), "|") for m in PIPE.finditer(bare)])
    ends = [end for end, _ in seps]
    out = []
    for at in inputs:
        i = bisect_right(ends, at) - 1
        start, sep = seps[i] if i >= 0 else (0, "")
        if sep == ")" or FIRST_WORD.match(bare, start, at).group(1) in CLOSERS:
            out.append(at)
    return out


def fed_statement_end(text: str, at: int) -> int:
    """Where the statement of an input fed to a closer at offset `at` ends: its group is read to there (#585).

    The closer's redirects and pipes after the input are the group's too
    (`( cat ) <<< "$V" >&2`, `{ cat; } < <(echo "$V") | cat >&2`): read
    only up to the input, a redirect after it went unread. A group,
    compound or subshell a later stage opens is read to its closer, its
    `;` inside it (`| ( cat >&2 )`, `| { cat; } >&2`, `| while read l; do
    ...; done >&2`, `| case x in x) cat;; esac >&2`, reviews of #585);
    failing closed, so is a subshell the input stands in (`( ( cat ) <<< "$V"
    ) >&2`): a `)` no `(` after the input opened -- that subshell's, or a
    `case` pattern's -- ends nothing.
    """
    bare = unquoted(text)
    depth, parens, start = 0, 0, at
    for m in PIPELINE_SPLIT.finditer(bare, at):
        opens, closes = segment_role(bare[start:m.start()])
        depth += opens - closes + sum(count for _, count in piped_openers(bare, start, m.start()))
        if m.group() == "(":
            parens += 1
        elif m.group() == ")":
            parens = max(parens - 1, 0)
        elif depth <= 0 and not parens:
            return m.start()
        start = m.end()
    return len(text)


def fed_heads(text: str, fed: list[int] | set[int]) -> tuple[str, ...]:
    """The heads of a shell line its closer's group is read on: to the last input, and to its statement's end (#585).

    Each reading ORs both, so none reads narrower than to the input alone:
    a group a later stage opens and closes on the next line (`} <<< "$V" >
    f | { cat`, then `}`) balances the closer in the longer head, and the
    walk back to the opener on an earlier line would stop there (review of
    #585).
    """
    at = max(fed)
    return text[:at], text[:fed_statement_end(text, at)]


def fed_inside_substitution(text: str) -> bool:
    """An input fed to a group on its closer inside a substitution of a shell line, whose group reads (#585).

    `x=$( ( cat >&2 ) <<< "$V")`, `cat <( { cat >&2; } <<< "$V")`: the
    line's own reading blanks the substitution, so its closer and input are
    read in its body -- each body, nested ones too, by `closer_fed`, and its
    group by `group_reads` on the body's code before the input, failing
    closed: the whole body before it, not only the group.
    """
    if "<<<" not in text and "<(" not in text:
        return False
    for body in substitution_bodies(text):
        fed = closer_fed(body)
        if fed and any(any(group_reads(code_of(head))) for head in fed_heads(body, fed)):
            return True
    return False


def closed_group(units: list[Logical], head: str) -> str:
    """The text of the group a line's `head` closes, back to its opener, comments removed (#517).

    Read statement by statement from `head` back over the shell lines before
    it, counting openers and closers (`segment_role`) and a subshell's `(`
    and `)`; failing closed, every earlier shell line counts where the
    opener isn't found. See `ClosedGroups` for reading many in a body.
    """
    groups = ClosedGroups(units)
    return groups.text(len(units), head)


def group_balance(text: str) -> int:
    """Groups and subshells a shell line opens, less those it closes (`closed_group`)."""
    net = 0
    for _, bare, sep in statements_of(code_of(text)):
        opens, closes = segment_role(bare)
        net += opens - closes + {"(": 1, ")": -1}.get(sep, 0)
    return net


def group_reads(text: str) -> tuple[bool, bool, bool]:
    """What a closed group's text does: writes an env file, prints to stderr or a standard stream, writes the summary."""
    return bool(ENV_FILE.search(text)), to_std_stream(text), writes_summary(text)


def joins_cleanly(code: str) -> bool:
    """`group_reads` of this shell line's code, a line end and more text reads the line as it reads it alone (#520).

    So for a group of such lines the reading is the OR of each line's. The
    line leaves no quote, `$(` or escape open (`unquoted`); ends in no `>`,
    `&` or `|`, nor its unquoted text in a `&` (`STDOUT_DUP`), where the
    blanks a pattern reads after one would run on into the next line; holds
    no `tee` (`TEE_TO` reads words over line ends) and no redirect target
    word a quote on the next line would extend. Failing closed, any other
    line is read in the group's text as a whole.
    """
    if "\n" in code or "tee" in code:
        return False
    bare = unquoted(code)
    if unquoted(code + "\nx") != bare + "\nx":
        return False
    if code.rstrip().endswith((">", "&", "|")) or bare.rstrip().endswith("&"):
        return False
    for m in STDOUT_TARGET.finditer(bare):
        alone, joined = TARGET_WORD.match(code, m.end()), TARGET_WORD.match(code + "\n'\"", m.end())
        if (alone.span() if alone else None) != (joined.span() if joined else None):
            return False
    return True


class ClosedGroups:
    """`closed_group` for many closers of one list of units, each unit read once (#520).

    A closer fed an input (`} <<< "x" > f`) read its group by walking back
    over every earlier unit and reading each one's balance again, and the
    group's text -- every earlier shell line where no opener is found -- was
    read whole once more: time quadratic in the number of such closers. Here
    each unit's balance, code and `group_reads` are read once, as the units
    are fed (they only grow, `logical_lines` appends to them); a group's
    start is found on the prefix sums of the balances, and where every line
    before its head `joins_cleanly` its reading is the OR of its lines'.
    A line's reading depends on the body's trusted file targets and
    directories (`FILE_TARGETS`, `TRUSTED_DIRS`): where its lines were fed
    under other trust than it is read under, a group is read whole.
    """

    def __init__(self, units: list[Logical]) -> None:
        self.units = units
        self.trust: tuple[frozenset[str], frozenset[str]] | None = None  # the lines' trust
        self.mixed = False  # lines read under different trust
        self.fed = 0
        self.net = [0]  # net[i]: the balance of the shell lines in units[:i]
        self.counted = [0]  # shell lines (not comments) in units[:i]
        self.codes: list[str] = []  # the code of each such line, in order
        self.unclean = [0]  # such lines in units[:i] that don't join cleanly
        self.reads: list[list[int]] = [[0], [0], [0]]  # such lines in units[:i] whose code reads true, per reading
        # The strict suffix minima of net[1:fed + 1]: indices, their values increasing.
        self.minima: list[int] = []
        self.minima_net: list[int] = []

    def feed(self, k: int) -> None:
        while self.fed < k:
            unit = self.units[self.fed]
            shell = unit.lang == "sh" and not is_comment(unit.text)
            balance = group_balance(unit.text) if shell else 0
            clean, reads = True, (False, False, False)
            if shell:
                code = code_of(unit.text)
                self.codes.append(code)
                clean, reads = joins_cleanly(code), group_reads(code)
                trust = (FILE_TARGETS.get(), TRUSTED_DIRS.get())
                self.mixed = self.mixed or self.trust not in (None, trust)
                self.trust = trust
            self.fed += 1
            net = self.net[-1] + balance
            self.net.append(net)
            self.counted.append(self.counted[-1] + shell)
            self.unclean.append(self.unclean[-1] + (not clean))
            for found, read in zip(self.reads, reads):
                found.append(found[-1] + read)
            while self.minima_net and self.minima_net[-1] >= net:
                self.minima.pop()
                self.minima_net.pop()
            self.minima.append(self.fed)
            self.minima_net.append(net)

    def start(self, k: int, head: str) -> int:
        """The first unit of the group `head` closes after units[:k]: the opener's, 0 where none is found."""
        self.feed(k)
        # The walk back stops before unit t-1 where the head and the shell
        # lines in units[t:k] no longer close more than they open:
        # balance(head) + net[k] - net[t] >= 0, the last such t in 1..k.
        target = self.net[k] + group_balance(head)
        if k < self.fed:
            # Read after a later unit was fed: walk the prefix sums back.
            return next((t for t in range(k, 0, -1) if self.net[t] <= target), 0)
        # That t is a strict suffix minimum of net[1:k + 1].
        at = bisect_right(self.minima_net, target) - 1
        return self.minima[at] if at >= 0 else 0

    def text(self, k: int, head: str) -> str:
        """`closed_group(units[:k], head)`."""
        t = self.start(k, head)
        return "\n".join([*self.codes[self.counted[t]:self.counted[k]], code_of(head)])

    def group_reads(self, k: int, head: str) -> tuple[bool, bool, bool]:
        """`group_reads(closed_group(units[:k], head))`."""
        t = self.start(k, head)
        if self.unclean[k] != self.unclean[t] or self.mixed \
                or self.trust not in (None, (FILE_TARGETS.get(), TRUSTED_DIRS.get())):
            return group_reads(self.text(k, head))
        env, std, summary = group_reads(code_of(head))
        envs, stds, summaries = self.reads
        return env or envs[k] != envs[t], std or stds[k] != stds[t], summary or summaries[k] != summaries[t]


HEREDOC_OPENER_NAME = "<heredoc opener>"
# A stdout redirect of a command, to a file, a descriptor or a standard stream
# (`> f`, `>> f`, `>| f`, `1> f`, `&> f`, `>& f`, `>&2`, `1>&2`) -- not another
# descriptor's (`2> f`, `2>&1`).
OWN_STDOUT_REDIRECT = re.compile(r"(?<![0-9&<>])(?:0*1)?>(?!\()|&>")


def ambiguous_heredoc_opener(text: str) -> bool:
    """A shell line whose heredoc the guard can't tell the destination of (#515, `<heredoc opener>`).

    * It opens more than one heredoc (`cat <<'A' > /dev/null; cat <<EOF`,
      `cmd <<A <<B`): bash reads their bodies one after the other, the
      guard only the first, and the lines of every later one as shell
      statements.
    * Another statement on it -- after `;`, `&&`, `||`, `&` or a subshell's
      `(`/`)` -- carries a redirect that changes how the heredoc is read
      (`cat <<EOF; true > /dev/null`, `echo a > f; cat <<EOF`): a heredoc
      is read by its opener's whole line. A closer that ends a group or
      subshell the heredoc is opened in (`{ cat <<EOF; } > f`, `if ...; then
      cat <<EOF; fi > f`) is the heredoc's own and doesn't count -- unless
      the heredoc's command redirects its stdout itself and the closer's
      redirect changes that reading (`{ cat <<EOF >&2; } > f`).
    * The heredoc's command pipes into another command but sends its own
      stdout elsewhere (`cat <<EOF >&2 | true`, `cat <<EOF > f | cat`): the
      line is read by its pipe.

    `<<<` and a line that is a comment don't open a heredoc.
    """
    if text.lstrip().startswith("#"):
        return False
    matches = list(HEREDOC.finditer(text))
    if len(matches) != 1:
        return len(matches) > 1
    match = matches[0]
    blank = text[:match.start()] + " " * len(match.group()) + text[match.end():]
    bare = ARRAY_LITERAL.sub(lambda m: " " * len(m.group()), unquoted(blank))
    pipelines, start = [], 0
    for m in PIPELINE_SPLIT.finditer(bare):
        pipelines.append((start, m.start(), m.group()))
        start = m.end()
    pipelines.append((start, len(bare), ""))
    own = next(n for n, (a, b, _) in enumerate(pipelines) if a <= match.start() <= b)
    # The heredoc's command, and whether a pipe follows it.
    a, b, _ = pipelines[own]
    pipes = [m for m in PIPE.finditer(bare, a, b)]
    after = next((m for m in pipes if m.start() >= match.start()), None)
    head = max((m.end() for m in pipes if m.end() <= match.start()), default=a)
    if after is not None and OWN_STDOUT_REDIRECT.search(bare, head, after.start()):
        return True
    # Every other statement blanked, but a closer of a group or subshell the
    # heredoc is opened in: does the heredoc read the same?
    keep = {own}
    depth = 0
    for n in range(own + 1, len(pipelines)):
        separator = pipelines[n - 1][2]
        if separator == "(":
            depth += 1
        elif separator == ")":
            if depth:
                depth -= 1
            else:
                keep.add(n)  # the redirect of a subshell the heredoc is in
        opens, closes = segment_role(bare[pipelines[n][0]:pipelines[n][1]])
        if closes > depth:
            keep.add(n)
        depth = max(depth - closes, 0) + opens
    reading = heredoc_reading(text, match, extended=False)

    def without(kept: set[int]) -> tuple[str, bool, bool, bool]:
        alone = list(text)
        for n, (a, b, _) in enumerate(pipelines):
            if n not in kept:
                alone[a:b] = " " * (b - a)
        alone_text = "".join(alone)
        return heredoc_reading(alone_text, HEREDOC.search(alone_text), extended=False)

    if without(keep) != reading:
        return True
    # A stdout redirect of the heredoc's own command beats a closer's (`{ cat
    # <<EOF >&2; } > f` prints to the log).
    own_end = after.start() if after is not None else pipelines[own][1]
    return bool(OWN_STDOUT_REDIRECT.search(bare, head, own_end)) and without({own}) != reading


def stray_at(text: str, at: int, stack: tuple[str, ...] = (),
             scanned: tuple[tuple[str, ...], int | None] | None = None) -> bool:
    """A `<<` at text[at], read on from the contexts `stack`, is text to bash, no heredoc opener (#520).

    Inside a quote or a `${...}` (`echo "use <<EOF"`, `: ${x:-<<EOF}`),
    after a `#` that starts a comment (`echo ok # <<EOF`), or inside an
    arithmetic `((` the text before it leaves open (`: $(( 1<<b ))`, a
    shift). Under STRAY_EXTENDED (#523) so too inside a `$[` the text
    before it leaves open (`: $[ 1<<b ]`, read by `arithmetic_walk`), and
    after an odd run of backslashes, which escapes its first `<`: `: \\<<b`
    is the word `<` and a redirect from the file `b`, `\\\\<<b` a heredoc.
    `scanned` is `context_scan(text[:at], stack)` where the caller has it.

    Read in time that grows with the text since the `<<` before it, not
    with the whole text before it (#560): what the text before the `<<`
    holds is counted once per text (`_stray_marks`), and the walks go on
    from the `<<` before (`walk_prefix`).
    """
    contexts, cut = context_scan(text[:at], stack) if scanned is None else scanned
    opened, closed, bracket, _, _ = _stray_marks(text)
    # `text.count("((", 0, at) > text.count("))", 0, at)`.
    if cut is not None or bool(contexts and contexts[-1] in STRAY_HEREDOC_CONTEXTS) \
            or bisect_right(opened, at) > bisect_right(closed, at):
        return True
    if not STRAY_EXTENDED.get():
        return False
    run = at
    while run > 0 and text[run - 1] == "\\":
        run -= 1
    if (at - run) % 2 == 1:
        return True
    # A `$[` or a `((` in text[:at].
    if (0 <= bracket <= at - 2 or bool(opened and opened[0] <= at)) \
            and arithmetic_depth(walk_prefix(arithmetic_walk, text, at, stack)[0]) > 0:
        return True
    if STRAY_NESTED.get() and nested_stray(text, at, stack):
        return True
    tight = STRAY_TIGHT.get()
    if tight is None or text not in tight:
        return False
    # Read as bash joins the line at a backslash before its end, with
    # nothing (`x=\`, then `1 a[1<<true]=x`): where the `<<` stands there.
    joined, where = tight[text]
    if where[at] is None or where[at + 1] != where[at] + 1:
        return False
    token = STRAY_TIGHT.set(None)
    try:
        return stray_at(joined, where[at], stack, scan_prefix(joined, where[at], stack))
    finally:
        STRAY_TIGHT.reset(token)


@lru_cache(maxsize=256)
def _stray_marks(text: str) -> tuple[tuple[int, ...], tuple[int, ...], int, bool, bool]:
    """What `stray_at` and `nested_stray` ask of a whole text, read once per text, not once per `<<` (#560).

    Where each `((` and each `))` ends, as `str.count` counts them from the
    text's start -- from left to right, none overlapping another, so those
    that end at or before an index are the ones `text.count(pair, 0, index)`
    counts --, where the first `$[` starts (-1 without one), and whether the
    text holds a backtick and a `[`. Told from the text alone.
    """
    ends: list[tuple[int, ...]] = []
    for pair in ("((", "))"):
        found, p = [], text.find(pair)
        while p >= 0:
            found.append(p + 2)
            p = text.find(pair, p + 2)
        ends.append(tuple(found))
    return ends[0], ends[1], text.find("$["), "`" in text, "[" in text


@lru_cache(maxsize=256)
def _scan_checkpoints(text: str, stack: tuple[str, ...]) -> tuple[list[int], list[tuple[tuple[str, ...], int | None]]]:
    """The `<<` a text's scan reached so far (`scan_prefix`), ascending, and `context_scan` up to each."""
    return [], []


def scan_prefix(text: str, at: int, stack: tuple[str, ...] = ()) -> tuple[tuple[str, ...], int | None]:
    """`context_scan(text[:at], stack)` as `stray_at` reads it, for a `<<` at text[at], resumed from an earlier `<<` (#523).

    Read on from the latest `<<` of the same text an earlier call scanned
    up to, as `real_heredoc` carries the scan along a line: a `<<` is a
    no-op to the scan, so the text up to one and the text from it on read
    as the whole; after a comment nothing more is read (`cut` stays set,
    the contexts those at the comment). So a line of many `<<`, read as
    bash joins it (STRAY_TIGHT), is scanned once, not once per `<<`.
    """
    lengths, states = _scan_checkpoints(text, stack)
    k = bisect_right(lengths, at)
    done, scanned = (lengths[k - 1], states[k - 1]) if k else (0, (stack, None))
    if scanned[1] is None and done < at:
        scanned = context_scan(text[done:at], scanned[0])
    if not k or lengths[k - 1] != at:
        lengths.insert(k, at)
        states.insert(k, scanned)
    return scanned


def nested_stray(text: str, at: int, stack: tuple[str, ...] = ()) -> bool:
    """A `<<` at text[at] is text to bash in a way only `nested_walk` reads (#523, under STRAY_NESTED).

    * Its innermost context is text: a quote or `${` inside a backtick
      (``: `echo "<<true"` ``), an array subscript (`a[1<<true]=x`,
      `a=([1<<true]=x)`).
    * It stands in a backtick that closes later on the same text (``: `cat
      <<true` ``): bash reads the backtick's text up to its close first and
      ends the heredoc there, delimited by end-of-file, so the lines after
      it are statements. A backtick left open over the line end goes on as
      before (`x=\\`cat <<EOF`, the heredoc, then `` ` ``).
    """
    if not stack and not any(_stray_marks(text)[3:]):
        return False  # neither a backtick nor a `[` in the text
    opened = walk_prefix(nested_walk, text, at, stack)[0]
    if opened and opened[-1] in NESTED_TEXT_CONTEXTS:
        return True
    if "`" not in opened:
        return False
    if backtick_closes(text, at):
        return True  # read without walking the rest of the line (`backtick_closes`)
    _, before, low = nested_walk(text[at:], opened, counted=BACKTICK_CONTEXTS)
    return low < before


def stray_heredoc_opener(text: str, match: re.Match | None = None) -> bool:
    """A shell line's heredoc opener `match` (its first `<<` by default) is text to bash (`stray_at`, #520).

    The guard reads the lines up to its delimiter as the heredoc's, bash as
    statements: where `logical_lines` takes such an opener (STRAY_TAKEN),
    `audit_body` reads the body once more without it (STRAY_SKIPPED).
    """
    match = HEREDOC.search(text) if match is None else match
    return match is not None and stray_at(text, match.start())


# Whether `logical_lines` skips a `<<` that is text to bash (`stray_at`) and
# reads the lines after it as statements, as bash does. `audit_body` reads a
# body so as well where a reading took one for an opener (STRAY_TAKEN, the
# first lines of the units it opened at), and refuses what either reading
# refuses (#520).
STRAY_SKIPPED: ContextVar[bool] = ContextVar("STRAY_SKIPPED", default=False)
STRAY_TAKEN: ContextVar[list[int] | None] = ContextVar("STRAY_TAKEN", default=None)
# Whether `stray_at` reads the `<<` of #523 as text too: one inside a `$[`
# and one after an odd run of backslashes. A reading of its own, taken in
# addition to the readings before (`extended_strays`), so none of theirs
# changes; what any reading refuses is refused.
STRAY_EXTENDED: ContextVar[bool] = ContextVar("STRAY_EXTENDED", default=False)
# Whether `stray_at` reads the `<<` `nested_stray` tells as text too: one in
# a quote inside a backtick, in a backtick closed on its line, or in an array
# subscript (#523). A reading of its own, after STRAY_EXTENDED's
# (`nested_strays`), so no reading before changes.
STRAY_NESTED: ContextVar[bool] = ContextVar("STRAY_NESTED", default=False)
# Whether `stray_at` reads a shell line `logical_lines` joined at a
# backslash before a line end -- with a space, as before #520 -- as bash
# joins it too, with nothing, where that joins two words into one (`x=\`,
# then `1 a[1<<true]=x` is `x=1 a[1<<true]=x`, an assignment and a subscript):
# per such line, its text as bash joins it and where each of its characters
# stands there (`tight_lines`). A reading of its own, after STRAY_NESTED's
# (`audit_body`), so no reading before changes (#523).
STRAY_TIGHT: ContextVar[dict[str, tuple[str, list[int | None]]] | None] = ContextVar("STRAY_TIGHT", default=None)


def tight_lines(lines: list[str]) -> dict[str, tuple[str, list[int | None]]]:
    """The shell lines `logical_lines` joins at a backslash in a word, each as bash joins it (STRAY_TIGHT, #523).

    Keyed by the text `logical_lines` (and `quote_joined`) builds from a
    physical line on -- the backslash dropped, a space, the next line
    stripped, under either reading of the joins --; the value is the text
    as bash builds it -- the backslash and the line end dropped, nothing
    else -- and for each character of the key its index there (None for
    the space). Only where a join is bash's (an odd run of backslashes at
    the very line end, outside a comment, a `'` and a `$'`) and one at
    least joins two words into one: no blank before the backslash or at
    the next line's start (`x=\\`, then `1`; `a\\`, then `[1<<true]=x`;
    `ti\\`, then `me`). Where every join stands between two words, bash
    and the guard split the line the same.
    """
    out: dict[str, tuple[str, list[int | None]]] = {}
    # Where a unit of either reading starts: the body's first line, one
    # after a line that ends in no odd run of backslashes, after a comment.
    starts = [i for i in range(len(lines))
              if i == 0 or (len(lines[i - 1]) - len(lines[i - 1].rstrip("\\"))) % 2 == 0
              or lines[i - 1].lstrip().startswith("#")]
    for joins in (False, True):
        token = BASH_JOINS.set(joins)
        try:
            for start in starts:
                i, text = start, lines[start]
                parts, where = [text], list(range(len(text)))
                length, contexts = len(text), ()
                bash, inner = True, False
                while joins_next(text, lines[i]) and i + 1 < len(lines) and not text.lstrip().startswith("#"):
                    line = lines[i]
                    contexts, cut = context_scan(line, contexts)
                    if not line.endswith("\\") or (len(line) - len(line.rstrip("\\"))) % 2 == 0 \
                            or cut is not None or (contexts and contexts[-1] in ("'", "$'")):
                        bash = False
                        break
                    following = lines[i + 1]
                    inner = inner or (line[:-1][-1:] not in ("", " ", "\t")
                                      and following[:1] not in ("", " ", "\t"))
                    i += 1
                    text = text.rstrip()[:-1] + " " + lines[i].strip()
                    lead = len(following) - len(following.lstrip())
                    where[-1] = None  # the backslash, a space in the guard's text
                    where.extend(length - 1 + lead + j for j in range(len(following.strip())))
                    parts[-1] = parts[-1][:-1]
                    parts.append(following)
                    length += len(following) - 1
                if i > start and bash and inner and len(where) == len(text):
                    out.setdefault(text, ("".join(parts), where + [length]))
        finally:
            BASH_JOINS.reset(token)
    return out


def opens_after_heredoc(text: str) -> bool:
    """A heredoc opener's line that leaves a quote, `${`, `$(`, backtick, `$'` or arithmetic open it opened after the `<<` (#520).

    bash reads the heredoc's lines only after the statement ends, so the
    lines up to the close are the quote's text, and the heredoc starts after
    them (`cat <<EOF > /dev/null; : "`, then `"; unset RUNNER_TEMP`, then
    `EOF`); the guard reads them as the heredoc's. Refused as `<open quote>`,
    failing closed. A context the `<<` stands in goes on as before (`x=$(cat
    <<EOF`, the heredoc, then `)`). So too (#523) an arithmetic `((`,
    `$((` or `$[` opened after the `<<` and left open (`cat <<EOF
    >/dev/null; (( 1 +`, also `for (( i=0;`), read by `arithmetic_walk`:
    bash reads the lines up to its close as the arithmetic's. And an array
    subscript opened after the `<<` and left open (`cat <<EOF >/dev/null;
    a[1+`, also `a=([1+`), read by `nested_walk`: bash reads it on over the
    line end as one word (#523).
    """
    match = HEREDOC.search(text)
    if match is None:
        return False
    contexts, _, low = context_walk(text[match.start():], open_contexts(text[:match.start()]))
    if len(contexts) > low:
        return True
    if "((" in text or "$[" in text:
        arithmetic, _, low = arithmetic_walk(text, (), match.start())
        if arithmetic_depth(arithmetic) > low:
            return True
    if "[" not in text[match.start():]:
        return False
    subscripts, _, low = nested_walk(text, (), match.start())
    return subscript_depth(subscripts) > low


def heredoc_in_carried_arithmetic(units: list[Logical]) -> list[int]:
    """The shell units holding a `<<` inside an arithmetic `((`, `$((` or `$[` a line before left open (#523).

    bash reads such an arithmetic on over the line end, and a `<<` in it is
    a shift (`(( 1 +`, then `1<<true ))`); the guard reads that line on its
    own, takes the `<<` for a heredoc opener and the lines up to `true` for
    the heredoc's. Refused as `<open quote>`, failing closed: the shell
    units are read one after the other, what each leaves open carried on
    (`arithmetic_walk`, quote-aware, so a `((` in a quote over lines -- a
    jq program in a single-quoted string -- is no arithmetic); a heredoc's
    own lines are skipped. The units are read by `nested_walk` as well,
    which reads a backtick's text as code: an arithmetic opened inside a
    backtick left open over lines (``x=`(( 1 +``, then `1<<true )) || :`,
    then `` ` ``) is refused so too. A `<<` in an arithmetic opened on its
    own line is `stray_at`'s.
    """
    out: list[int] = []
    stack: tuple[str, ...] = ()
    # Read by `nested_walk` too, which reads a backtick's text as code: an
    # arithmetic opened inside a backtick left open over lines (``x=`(( 1
    # +``, then `1<<true )) || :`, then `` ` ``), and a `$((` read as a `$(`
    # and a subshell's `(` (`: "$((true); (( 1 +`).
    nested: tuple[str, ...] | None = () if any(
        ("((" in unit.text or "$[" in unit.text) for unit in units if unit.lang == "sh") else None
    for k, unit in enumerate(units):
        if unit.lang != "sh":
            continue
        # The fewest arithmetic contexts open from the line's start to the
        # `<<`: one carried from a line before is open there still.
        if arithmetic_depth(stack) and any(walk_prefix(arithmetic_walk, unit.text, m.start(), stack)[2] > 0
                                           for m in HEREDOC.finditer(unit.text)):
            out.append(k)
        elif nested is not None and arithmetic_depth(nested) \
                and any(walk_prefix(nested_arithmetic_walk, unit.text, m.start(), nested)[2] > 0
                        for m in HEREDOC.finditer(unit.text)):
            out.append(k)
        stack = arithmetic_walk(unit.text, stack)[0]
        if nested is not None:
            nested = nested_walk(unit.text, nested)[0]
    return out


def heredoc_in_carried_backtick_text(units: list[Logical]) -> list[int]:
    """The shell units holding a `<<` inside a quote or `${` a line before left open inside a backtick (#523).

    bash finds a backtick's close before it reads its text, so the text is
    read as one, over line ends too, and a `<<` in a quote or `${` it holds
    is text (``x=`: ${y:-a``, then `<<true }`, then `` ` ``; ``x=`: "$(echo
    "a``, then `<<true ")"`); the guard reads that line on its own, takes the
    `<<` for a heredoc opener and the lines up to `true` for the heredoc's.
    Outside a backtick the readings before #523 read such a quote on over
    the line end (`quote_joined`); inside one they read only its close.
    Refused as `<open quote>`, failing closed, where a quote or `${` carried
    in stays open from the line's start to the `<<`, the innermost context
    there is text and a backtick is open -- read as
    `heredoc_in_carried_arithmetic` reads the units (`nested_walk`, carried
    from line to line). A `<<` in an arithmetic or a subscript carried in is
    that function's or `heredoc_in_carried_subscript`'s.
    """
    if not any("`" in unit.text for unit in units if unit.lang == "sh") \
            or not any(HEREDOC.search(unit.text) for unit in units if unit.lang == "sh"):
        return []
    out: list[int] = []
    stack: tuple[str, ...] = ()
    for k, unit in enumerate(units):
        if unit.lang != "sh":
            continue
        if "`" in stack and any(c in STRAY_HEREDOC_CONTEXTS for c in stack):
            for m in HEREDOC.finditer(unit.text):
                opened, _, low = walk_prefix(nested_quote_walk, unit.text, m.start(), stack)
                if low > 0 and "`" in opened and opened[-1] in NESTED_TEXT_CONTEXTS:
                    out.append(k)
                    break
        stack = nested_walk(unit.text, stack)[0]
    return out


def heredoc_in_carried_subscript(units: list[Logical]) -> list[int]:
    """The shell units holding a `<<` inside an array subscript a line before left open (#523).

    bash reads a subscript on over the line end as one word, and a `<<` in
    it is text (`a[1+`, then `1<<true]=x`); the guard reads that line on its
    own, takes the `<<` for a heredoc opener and the lines up to `true` for
    the heredoc's. So too a subscript opened in a compound assignment a
    line before left open (`a=(1`, then `[1<<true]=x)`), and a subscript
    opened on the line after a word that ends what a line before left open
    (`a[1+`, then `1]=x b[1<<true]=y`; `x=$[1 +`, then `1] a[1<<true]=y`):
    whether that word was an assignment, `nested_walk` can't tell, and reads
    the next as a command's first, failing closed. Refused as `<open
    quote>`, failing closed, read as `heredoc_in_carried_arithmetic` reads
    the arithmetic (`nested_walk`, quote-aware). A `<<` in a subscript
    opened on a line that starts with nothing left open is `nested_stray`'s.
    """
    if not any("[" in unit.text for unit in units if unit.lang == "sh") \
            or not any(HEREDOC.search(unit.text) for unit in units if unit.lang == "sh"):
        return []
    out: list[int] = []
    stack: tuple[str, ...] = ()
    for k, unit in enumerate(units):
        if unit.lang != "sh":
            continue
        # A subscript carried in, or one the line opens where the carried
        # contexts make the walk read a command's first position that the
        # line read on its own (`nested_stray`) doesn't.
        carried = any(c in ("s[", "=(") for c in stack)
        if stack and any(subscript_depth(walk_prefix(nested_walk, unit.text, m.start(), stack)[0])
                         and (carried or not subscript_depth(walk_prefix(nested_walk, unit.text, m.start())[0]))
                         for m in HEREDOC.finditer(unit.text)):
            out.append(k)
        stack = nested_walk(unit.text, stack)[0]
    return out


def heredoc_ended_by_backtick(units: list[Logical]) -> list[int]:
    """The shell units opening a heredoc in a backtick left open over the line end, closed on a heredoc line (#523).

    bash finds a backtick's close before it reads its text, so a heredoc
    opened in it ends at that close, delimited by end-of-file, and the
    lines after the close are statements (``x=`cat <<EOF``, then `` ` ``,
    then `echo "$v"` and `EOF`); the guard reads them as the heredoc's, up
    to its delimiter. Refused as `<open quote>`, failing closed, where a
    line the guard reads as the heredoc's holds a backtick that closes
    (`backtick_closes`) and a backtick is open at the end of the opener's
    line -- read as `heredoc_in_carried_subscript` reads the units
    (`nested_walk`, carried from line to line). A backtick closed on the
    opener's own line is `nested_stray`'s; one closed after the delimiter
    ends the heredoc first, as the guard reads it (``x=`cat <<EOF``, the
    heredoc, then `` ` ``).
    """
    if not any("`" in unit.text for unit in units) \
            or not any(HEREDOC.search(unit.text) for unit in units if unit.lang == "sh"):
        return []
    closing = {unit.origin for unit in units
               if unit.lang != "sh" and unit.origin >= 0 and backtick_closes(unit.text, 0)}
    out: list[int] = []
    stack: tuple[str, ...] = ()
    for k, unit in enumerate(units):
        if unit.lang != "sh":
            continue
        stack = nested_walk(unit.text, stack)[0]
        if k in closing and "`" in stack:
            out.append(k)
    return out


def tight_units(units: list[Logical]) -> list[Logical]:
    """`units`, each shell unit's text as bash joins it where STRAY_TIGHT holds it (`tight_lines`, #523)."""
    tight = STRAY_TIGHT.get()
    if not tight:
        return units
    return [replace(unit, text=tight[unit.text][0]) if unit.lang == "sh" and unit.text in tight else unit
            for unit in units]


def split_heredoc_openers(units: list[Logical]) -> list[int]:
    """The shell units whose heredoc opener or redirect a line continuation inside a word splits, under STRAY_TIGHT (#523).

    bash joins a line at a backslash before its end with nothing, the guard
    with a space (`logical_lines`): `cat <\\`, then `<EOF`, opens a heredoc
    in bash and none in the guard's reading; `cat <<E\\`, then `F`, one
    delimited by `EF`, not `E`; `cat <<EOF >/dev/null >\\`, then `&2`, sends
    the heredoc to stderr, where the guard reads a file named `&2`. Refused
    as `<heredoc opener>`, failing closed, where a `<<` bash reads as an
    opener (`stray_at`) or its delimiter spans such a join (`tight_lines`),
    or the line opens a heredoc and such a join splits a redirect operator
    (`>` and `&2`, `2` and `>&1`, `{fd}` and `>f`).
    """
    tight = STRAY_TIGHT.get()
    if not tight:
        return []
    out: list[int] = []
    for k, unit in enumerate(units):
        if unit.lang != "sh" or unit.text not in tight:
            continue
        joined, where = tight[unit.text]
        back = {p: t for t, p in enumerate(where[:-1]) if p is not None}
        token = STRAY_TIGHT.set(None)
        try:
            # Where a join puts two characters side by side that the guard's
            # reading has a space between: a redirect operator split there.
            joins = [joined[p - 1:p + 1] for p in back if p - 1 in back and back[p - 1] != back[p] - 1]
            redirect = any((a in "<>&|" or a.isdigit() or a == "}") and b in "<>&|" for a, b in joins)
            for m in HEREDOC.finditer(joined):
                split = redirect or any(p not in back or (p > m.start() and back.get(p - 1, -2) != back[p] - 1)
                                        for p in range(m.start(), m.end()))
                if split and not stray_at(joined, m.start(), (), scan_prefix(joined, m.start())):
                    out.append(k)
                    break
        finally:
            STRAY_TIGHT.reset(token)
    return out


def heredoc_pipe_logs(text: str) -> bool:
    """The heredoc opened on `text` pipes into commands the last of which leaves its stdout on the log (#515).

    Read on the heredoc's own pipeline (`cat <<EOF | sed p; true > f` is
    sed's to the log), and only where the heredoc's command feeds a pipe: as
    the last command (`true | grep -q x <<EOF`) its lines are that command's
    input, as on a line of its own.
    """
    match = HEREDOC.search(text)
    if match is None:
        return False
    blank = text[:match.start()] + " " * len(match.group()) + text[match.end():]
    bare = unquoted(blank)
    start = max((m.end() for m in PIPELINE_SPLIT.finditer(bare, 0, match.start())), default=0)
    stop = next((m.start() for m in PIPELINE_SPLIT.finditer(bare, match.end())), len(bare))
    return PIPE.search(bare, match.end(), stop) is not None and reaches_log(blank[start:stop])


def open_at_end(text: str) -> bool:
    """A shell line leaves a quote, a backtick or a `$(`, `<(` or `>(` open: the command goes on (#520).

    Read as `_unquoted` reads (a backslash escapes the next character outside
    single quotes), backticks counted.
    """
    i, quote, depth = 0, None, 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote in ("`", "'"):
            quote = None if c == quote else quote
        elif depth:
            depth += {"(": 1, ")": -1}.get(c, 0)
        elif text.startswith(("$(", "<(", ">("), i):
            depth = 1
            i += 1
        elif quote == '"':
            quote = None if c == '"' else quote
        elif c in "'\"`":
            quote = c
        i += 1
    return quote is not None or depth > 0


def open_contexts(text: str, stack: tuple[str, ...] = ()) -> tuple[str, ...]:
    """What a shell line leaves open at its end, read on from `stack` (#520).

    The contexts, innermost last: `"`, `'`, `$'` (ANSI-C quoting, where a
    backslash escapes the next character, `$'a\\'` stays open), a backtick,
    `{` for a `${` and `(` for a `$(`, `<(` or `>(` (a `(` inside one
    deepens it). A `#` that starts a word outside every context -- or
    inside a substitution, outside its quotes (as `_unquoted` reads it) --
    starts a comment to the line end; inside a `${` it is text (`${#x}`).
    Unlike `open_at_end`, which tells `logical_lines` where to join, this
    tells where bash goes on reading the command on the next physical line:
    `stack` is what the lines before left open, so a quote opened there is
    closed by the first `"` here.
    """
    return context_scan(text, stack)[0]


def context_scan(text: str, stack: tuple[str, ...] = ()) -> tuple[tuple[str, ...], int | None]:
    """`open_contexts`, and where the comment that ends the line's code starts (None without one)."""
    open_, cut, _ = context_walk(text, stack)
    return open_, cut


def context_walk(text: str, stack: tuple[str, ...] = ()) -> tuple[tuple[str, ...], int | None, int]:
    """`context_scan`, and the fewest contexts open at any point of the text (`stack`'s own count at most)."""
    open_ = list(stack)
    low = len(open_)
    i = 0
    while i < len(text):
        c = text[i]
        top = open_[-1] if open_ else None
        if top == "'":
            if c == "'":
                open_.pop()
                low = min(low, len(open_))
            i += 1
            continue
        if c == "\\":
            i += 2
            continue
        if top == "$'":
            if c == "'":
                open_.pop()
        elif top == "`":
            if c == "`":
                open_.pop()
        elif top == '"':
            if c == '"':
                open_.pop()
            elif c == "`":
                open_.append("`")
            elif text.startswith(("$(", "${"), i):
                open_.append(text[i + 1])
                i += 1
        elif c == "#" and top != "{" and (i == 0 or text[i - 1] in " \t;&|()"):
            return tuple(open_), i, low  # a comment to the line end: what is open stays open
        elif text.startswith("$'", i):
            open_.append("$'")
            i += 1
        elif text.startswith(("$(", "<(", ">(", "${"), i):
            open_.append(text[i + 1])
            i += 1
        elif c in "'\"`":
            open_.append(c)
        elif top == "(" and c in "()":
            if c == "(":
                open_.append("(")
            else:
                open_.pop()
        elif top == "{" and c == "}":
            open_.pop()
        low = min(low, len(open_))
        i += 1
    return tuple(open_), None, low


# What `arithmetic_walk` reads as arithmetic: a `((` or `$((` (`for ((` too)
# and a `$[` (#523). bash reads either as one word up to its close, over line
# ends too, and a `<<` in it is a shift.
ARITHMETIC_CONTEXTS = frozenset({"((", "$["})


def arithmetic_depth(stack: tuple[str, ...]) -> int:
    """How many arithmetic contexts (ARITHMETIC_CONTEXTS) `stack` holds open (#523)."""
    return sum(1 for c in stack if c in ARITHMETIC_CONTEXTS)


# How far past an index `arithmetic_walk` and `nested_walk` look to read
# it (`>&-` and the character after it, at most five), with room to spare.
WALK_LOOKAHEAD = 8


class WalkCheckpoint:
    """A walker's state at the start of a step, to read a longer prefix of the same text on from (#523).

    Taken where every step before it looked only at characters inside the
    prefix then read -- at least WALK_LOOKAHEAD before its end --, so each of
    those steps reads a longer prefix the same: a walk resumed from it ends
    as a walk from the text's start does. `state` is the one the walk starts
    from (None: the text's start), `window` where it may take a new one,
    `saved` the one it took.
    """

    __slots__ = ("state", "window", "saved")

    def __init__(self, state: tuple | None, window: tuple[int, int]) -> None:
        self.state = state
        self.window = window
        self.saved: tuple | None = None


@lru_cache(maxsize=256)
def _walk_checkpoints(walk: Callable, text: str, stack: tuple[str, ...]) -> tuple[list[int], list[tuple]]:
    """The checkpoints taken on a text so far: the shortest prefix each holds for, ascending, and their states."""
    return [], []


def walk_prefix(walk: Callable, text: str, at: int, stack: tuple[str, ...] = ()) -> tuple[tuple[str, ...], int, int]:
    """`walk(text[:at], stack)` for `arithmetic_walk` or `nested_walk`, resumed from an earlier call's checkpoint (#523).

    A caller asks for the prefix up to each `<<` of a line in turn, and
    once per reading: read from the line's start each time, that is
    quadratic in the `<<` count. Each call resumes from the latest
    checkpoint that holds for its prefix and keeps the one it takes, and
    reads the prefix in place (`upto`), no copy of it (#560).
    """
    lengths, states = _walk_checkpoints(walk, text, stack)
    k = bisect_right(lengths, at)
    checkpoint = WalkCheckpoint(states[k - 1] if k else None, (at - 2 * WALK_LOOKAHEAD, at - WALK_LOOKAHEAD))
    out = walk(text, stack, checkpoint=checkpoint, upto=at)
    if checkpoint.saved is not None and (not k or lengths[k - 1] != at):
        lengths.insert(k, at)
        states.insert(k, checkpoint.saved)
    return out


@lru_cache(maxsize=256)
def _backticks(text: str) -> tuple[list[int], list[int], list[bool]]:
    """The backticks of a text, where the run of backslashes before each starts, and whether one from each on is unescaped."""
    ticks, starts = [], []
    for q, c in enumerate(text):
        if c == "`":
            r = q
            while r > 0 and text[r - 1] == "\\":
                r -= 1
            ticks.append(q)
            starts.append(r)
    unescaped = [False] * (len(ticks) + 1)
    for k in range(len(ticks) - 1, -1, -1):
        unescaped[k] = unescaped[k + 1] or (ticks[k] - starts[k]) % 2 == 0
    return ticks, starts, unescaped


def backtick_closes(text: str, at: int) -> bool:
    """A backtick at or after text[at] that an even run of backslashes from `at` on precedes (#523).

    Where one is, `nested_walk` from text[at] on, with a backtick open,
    closes it: it steps over a backslash and the character after it, and
    otherwise only over characters that are no backslash or backtick (`$(`,
    `$((`, `>&-` ...) or up to a backtick (a comment's), so it reaches each
    backtick but an escaped one, and the first it reaches closes the
    backtick open. Where none is, `nested_stray` walks the rest of the line.
    """
    ticks, starts, unescaped = _backticks(text)
    k = bisect_left(ticks, at)
    if k == len(ticks):
        return False
    return (ticks[k] - max(starts[k], at)) % 2 == 0 or unescaped[k + 1]


def arithmetic_walk(text: str, stack: tuple[str, ...] = (),
                    mark: int | None = None,
                    checkpoint: WalkCheckpoint | None = None,
                    upto: int | None = None) -> tuple[tuple[str, ...], int, int]:
    """The contexts a shell text leaves open, arithmetic among them, read on from `stack` (#523).

    Read as `context_walk` reads quotes and substitutions, and besides: a
    `((` (also `$((`) and a `$[` open an arithmetic context (ARITHMETIC_CONTEXTS),
    inside which a `(` or `[` deepens it, a `#` is text and a `<<` a shift; a
    `))` closes a `((`, a `]` a `$[`. A `((` closed by a single `)` was two
    subshell parentheses (`((cd a) )`): no arithmetic. Inside a backtick
    only its close is read, as `context_walk` reads it.

    Returns the contexts open at the end, the arithmetic depth (the count of
    ARITHMETIC_CONTEXTS open) at text[mark] (at the start without a mark),
    and the fewest arithmetic contexts open at any point from the mark on.
    Without a mark, `checkpoint` resumes the walk (`walk_prefix`). `upto`
    reads `text[:upto]`, without copying it (#560): no step looks at a
    character from text[upto] on.
    """
    open_ = list(stack)
    n = len(text) if upto is None else min(upto, len(text))

    def depth() -> int:
        return arithmetic_depth(tuple(open_))

    at_mark = depth()
    low = at_mark
    marked = mark is None or mark <= 0
    i = 0
    if checkpoint is not None and checkpoint.state is not None:
        i, saved, at_mark, low = checkpoint.state
        open_[:] = saved
    while i < n:
        if checkpoint is not None and checkpoint.window[0] <= i <= checkpoint.window[1]:
            checkpoint.saved = (i, tuple(open_), at_mark, low)
        if not marked and i >= mark:
            marked = True
            at_mark = low = depth()
        c = text[i]
        top = open_[-1] if open_ else None
        step = 1
        if top in ("'", "$'"):
            if c == "\\" and top == "$'":
                step = 2
            elif c == "'":
                open_.pop()
        elif c == "\\":
            step = 2
        elif top == "`":
            if c == "`":
                open_.pop()
        elif top in ARITHMETIC_CONTEXTS or top in ("a(", "a["):
            if text.startswith(("$((", "$["), i, n):
                open_.append("((" if text[i + 1] == "(" else "$[")
                step = 3 if text[i + 1] == "(" else 2
            elif text.startswith(("$(", "${"), i, n):
                open_.append(text[i + 1])
                step = 2
            elif c in "'\"`":
                open_.append(c)
            elif c == "(":
                open_.append("a(")
            elif c == ")":
                if top == "a(":
                    open_.pop()
                elif top == "((":
                    open_.pop()
                    if text.startswith("))", i, n):
                        step = 2
                    elif open_ and open_[-1] == "(":
                        open_.append("(")  # `$((cd a) )`: a subshell in a substitution
            elif c == "[":
                open_.append("a[")
            elif c == "]" and top in ("a[", "$["):
                open_.pop()
        elif top == '"':
            if c == '"':
                open_.pop()
            elif c == "`":
                open_.append("`")
            elif text.startswith("$((", i, n):
                open_.append("((")
                step = 3
            elif text.startswith("$[", i, n):
                open_.append("$[")
                step = 2
            elif text.startswith(("$(", "${"), i, n):
                open_.append(text[i + 1])
                step = 2
        elif c == "#" and top != "{" and (i == 0 or text[i - 1] in " \t;&|()"):
            break  # a comment to the line end: what is open stays open
        elif text.startswith("$'", i, n):
            open_.append("$'")
            step = 2
        elif text.startswith("$((", i, n):
            open_.append("((")
            step = 3
        elif text.startswith("$[", i, n):
            open_.append("$[")
            step = 2
        elif text.startswith(("$(", "<(", ">(", "${"), i, n):
            open_.append(text[i + 1])
            step = 2
        elif c in "'\"`":
            open_.append(c)
        elif text.startswith("((", i, n) and top in (None, "("):
            open_.append("((")
            step = 2
        elif top == "(" and c in "()":
            if c == "(":
                open_.append("(")
            else:
                open_.pop()
        elif top == "{" and c == "}":
            open_.pop()
        i += step
        if marked:
            low = min(low, depth())
    if not marked:
        at_mark = low = depth()
    return tuple(open_), at_mark, low


# What `nested_walk` reads (#523): an array subscript, `s[`, and an array's
# compound assignment, `=(` (`a=(`, `a+=(`, a `declare`'s argument too).
SUBSCRIPT_CONTEXTS = frozenset({"s["})
BACKTICK_CONTEXTS = frozenset({"`"})
# The contexts `nested_walk` reads as text, in which a `<<` opens no heredoc:
# quotes, `${`, arithmetic and an array subscript.
NESTED_TEXT_CONTEXTS = frozenset({"'", '"', "$'", "{", "((", "$[", "a(", "a[", "s["})
# The contexts it reads as code: a `$(`, `<(`, `>(` or subshell, a backtick
# and a compound assignment's word list.
NESTED_CODE_CONTEXTS = frozenset({"(", "`", "=("})
# The text of a heredoc whose delimiter is unquoted, as a walk's `stack`
# (#569): quotes are text there, `"` too, and a `$(`, a `${`, an arithmetic
# or a backtick opens what it opens in a `"..."`.
HEREDOC_CONTEXT = "<<"
# Whitespace to Python -- `\s`, `split`, `strip` -- that bash reads as a
# character of a word: a vertical tab, a form feed, a no-break space, ...
# (#571). Its blanks are the space and the tab, in every locale checked; a
# carriage return has a rule of its own (`carriage_return_lines`).
OTHER_SPACE = re.compile(r"[^\S \t\r\n]")
# What stands for one in the text `other_whitespace_lines` reads: a
# noncharacter, no whitespace to any reading and no part of a name.
OTHER_SPACE_MARK = "\uffff"
# The contexts in which a blank is as plain a character as any: quotes, the
# text of a `${...}` and a heredoc's.
SPACED_TEXT_CONTEXTS = frozenset({"'", '"', "$'", "{", HEREDOC_CONTEXT})
# A word bash reads as an assignment (`a=x`, `a+=x`, `a[1]=x`), and the words
# after which the next one is a command's first: an assignment keeps it so.
ASSIGNMENT_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(?:\[.*\])?\+?=", re.S)
NAME_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
COMMAND_STARTERS = frozenset({"!", "{", "coproc", "do", "elif", "else", "if", "then", "time", "until", "while"})
# A redirect operator at a word's start (`>`, `>>`, `<<-`, `<&`, `>|`, ...).
# Its own name: `REDIRECT_OPERATOR` below is another pattern.
WALK_REDIRECT_OPERATOR = re.compile(r"<<<|<<-?|<>|<&-?|>&-?|>>|>\||<|>")
# A redirect's descriptor written right before its operator: a number or a
# `{name}` bash assigns one to (`2>f`, `{fd}>f`).
REDIRECT_DESCRIPTOR = re.compile(r"[0-9]+|\{[A-Za-z_][A-Za-z0-9_]*\}")


def subscript_depth(stack: tuple[str, ...]) -> int:
    """How many array subscripts (SUBSCRIPT_CONTEXTS) `stack` holds open (#523)."""
    return sum(1 for c in stack if c in SUBSCRIPT_CONTEXTS)


def nested_walk(text: str, stack: tuple[str, ...] = (), mark: int | None = None,
                counted: frozenset[str] = SUBSCRIPT_CONTEXTS,
                checkpoint: WalkCheckpoint | None = None, upto: int | None = None,
                escaped: list[int] | None = None,
                spaces: list[int] | None = None) -> tuple[tuple[str, ...], int, int]:
    """The contexts a shell text leaves open, read inside backticks and array subscripts too, on from `stack` (#523).

    Read as `arithmetic_walk` reads quotes, substitutions and arithmetic,
    and besides:

    * a backtick's text is read as code -- its quotes, substitutions and
      subscripts -- and the first backtick not escaped closes it, whatever
      is open inside (bash finds a backtick's close before it reads its
      text: ``: `echo 'a`' `` leaves a `'` open);
    * a word that is a name in a command's first position -- at its start,
      after `;`, `&`, `|`, `(`, a reserved word that starts one (`if`,
      `then`, `do`, `!`, `{`, `time`, `time -p --` ...), `coproc NAME` up
      to a redirect, a case pattern's `)` -- one inside a `$(`, `<(` or
      `>(` that opened a `case` no `esac` closed yet is the pattern's, no
      close (`$(case x in x) a[...]=x;; esac)`; an `esac` right after a
      pattern's `|` is a pattern) -- or an assignment, redirects skipped
      (`2>f`, `{fd}>f`, `>&-`) --
      and, failing closed where the walk can't tell, after a word started
      before the text (in a context `stack` carried in: `1]=x` read on
      from `s[`), after a `)` that closes a subshell or nothing the walk
      saw open, and after a reserved word that is an argument (`: if`)
      -- opens an array subscript, `s[`, at its `[` (`a[1<<true]=x`, also
      without `=`), bash reads up to the matching `]` as one word, over line
      ends too; so does a word starting with `[` inside a compound
      assignment's `(` (`a=([1<<true]=x)`, `declare a=(`). Inside a subscript
      a `[` deepens it and a `#` is text. A name in another place is no
      subscript: `echo a[1<<true]` opens a heredoc.

    Returns the contexts open at the end, the count of the contexts in
    `counted` (the subscripts by default) open at text[mark] (at the start
    without a mark), and the fewest of them open at any point from the mark
    on. Without a mark, `checkpoint` resumes the walk (`walk_prefix`): one
    taken on a walk with the same `counted`, as each walk `walk_prefix`
    resumes counts the same (`nested_arithmetic_walk` the arithmetic).
    `upto` reads `text[:upto]`, without copying it (#560): no step looks at
    a character from text[upto] on. `escaped` collects where each escaped
    quote of a `$'...'` string stands (`ansi_quotes_marked`, #569); with it,
    `$$` is read as the process id, so the quote of `$$'a'` is a plain one.
    `spaces` collects where each OTHER_SPACE_MARK stands that is neither in
    a comment nor in a text a blank is as plain in (SPACED_TEXT_CONTEXTS);
    one after an escaping backslash is collected too
    (`other_whitespace_lines`, #571).
    """
    open_ = list(stack)
    n = len(text) if upto is None else min(upto, len(text))
    count = sum(1 for c in open_ if c in counted)
    # Per code context opened: the state of the level it was opened in.
    levels: dict[int, tuple[bool, int | None, bool, int, str]] = {}
    # The command position, where the current word starts (-1: before the
    # text) and whether it is a redirect's, the level's word before (`last`)
    # and the `case` compounds it opened and hasn't closed with `esac`.
    cmd, redirect, pending, last, cases = True, False, False, "", 0
    word: int | None = -1 if open_ and open_[-1] not in NESTED_CODE_CONTEXTS else None

    def push(context: str) -> None:
        nonlocal count, cmd, word, redirect, pending, cases, last
        if context in NESTED_CODE_CONTEXTS:
            levels[len(open_)] = (cmd, word, redirect, cases, last)
            cmd, word, redirect, pending, cases, last = True, None, False, False, 0, ""
        open_.append(context)
        count += context in counted

    def pop(to: int) -> None:
        nonlocal count, cmd, word, redirect, cases, last
        while len(open_) > to:
            context = open_.pop()
            count -= context in counted
            if context in NESTED_CODE_CONTEXTS:
                # A context carried in from before the text: what it was
                # opened in is unknown, read as a word that may keep the
                # command position (`end`), failing closed.
                cmd, word, redirect, cases, last = levels.pop(len(open_), (True, -1, False, 0, ""))

    def start(i: int) -> None:
        nonlocal word, redirect, pending
        if word is None:
            word, redirect, pending = i, pending, False

    def end(i: int) -> None:
        nonlocal cmd, word, redirect, last, cases
        if word is None:
            return
        spelled = text[max(word, 0):i]
        if cmd and not redirect and word >= 0:
            # A `case` opened and an `esac` closing it, each a command's first
            # word; one after a pattern's `|` is a pattern (`y|esac)`).
            if spelled == "case":
                cases += 1
            elif spelled == "esac" and cases and last != "|":
                cases -= 1
        if redirect or word < 0 or ASSIGNMENT_WORD.match(spelled):
            # A redirect's word or an assignment: the next is in the same
            # place. So too, failing closed, a word started before the text
            # (`a[1+`, then `1]=x b[...`): whether it was an assignment, the
            # walk can't tell.
            if last.startswith("coproc ") and not redirect:
                spelled = last  # `coproc N b=1 a[...]=x`
        elif spelled in COMMAND_STARTERS or (spelled == "-p" and last == "time") \
                or (spelled == "--" and cmd and last in ("time", "-p")):
            cmd = True  # `time -p -- a[...]=x`: `--` ends `time`'s options
        elif last == "coproc":
            # bash reads the words after `coproc NAME` in a command's first
            # position too, up to a redirect (`coproc : a[...]=x`, `coproc N
            # b=1 a[...]=x`; not `coproc : >f a[...]=x`): NAME may name the
            # coprocess.
            cmd, spelled = True, "coproc " + spelled
        else:
            cmd = False
        last, word, redirect = spelled, None, False

    at_mark = low = count
    marked = mark is None or mark <= 0
    i = 0
    if checkpoint is not None and checkpoint.state is not None:
        i, saved, count, saved_levels, cmd, redirect, pending, last, word, cases, at_mark, low = checkpoint.state
        open_[:] = saved
        levels.update(saved_levels)
    while i < n:
        if checkpoint is not None and checkpoint.window[0] <= i <= checkpoint.window[1]:
            checkpoint.saved = (i, tuple(open_), count, dict(levels), cmd, redirect, pending, last, word, cases,
                                at_mark, low)
        if not marked and i >= mark:
            marked = True
            at_mark = low = count
        c = text[i]
        top = open_[-1] if open_ else None
        step = 1
        if spaces is not None and top not in SPACED_TEXT_CONTEXTS \
                and text.startswith(OTHER_SPACE_MARK, i + (c == "\\"), n):
            spaces.append(i)
        if c == "\\" and (top != "'" or "`" in open_):
            if top is None or top in NESTED_CODE_CONTEXTS:
                start(i)
            step = 2
            if escaped is not None and top == "$'" and text.startswith("'", i + 1, n):
                escaped.append(i + 1)
        elif escaped is not None and top not in ("'", "$'") and text.startswith("$$", i, n):
            if top is None or top in NESTED_CODE_CONTEXTS:
                start(i)
            step = 2
        elif c == "`" and "`" in open_:
            pop(len(open_) - 1 - open_[::-1].index("`"))  # the first backtick closes it
        elif top in ("'", "$'"):
            if c == "'":
                pop(len(open_) - 1)
        elif top is not None and top not in NESTED_CODE_CONTEXTS:
            text_only = top in ('"', HEREDOC_CONTEXT)
            if not text_only and c == "'":
                push("'")
            elif not text_only and text.startswith("$'", i, n):
                push("$'")
                step = 2
            elif c == '"' and top == '"':
                pop(len(open_) - 1)
            elif c == '"' and top != HEREDOC_CONTEXT:
                push('"')
            elif c == "`":
                push("`")
            elif text.startswith(("$((", "$["), i, n):
                push("((" if text[i + 1] == "(" else "$[")
                step = 3 if text[i + 1] == "(" else 2
            elif text.startswith(("$(", "${"), i, n):
                push(text[i + 1])
                step = 2
            elif top == "{":
                if c == "}":
                    pop(len(open_) - 1)
            elif top == "s[":
                if c == "[":
                    push("s[")
                elif c == "]":
                    pop(len(open_) - 1)
            elif not text_only:  # arithmetic, read as `arithmetic_walk` reads it
                if c == "(":
                    push("a(")
                elif c == ")" and top in ("a(", "(("):
                    pop(len(open_) - 1)
                    if top == "((":
                        if text.startswith("))", i, n):
                            step = 2
                        else:
                            push("(")  # `((cd a) )`: two subshells
                elif c == "[":
                    push("a[")
                elif c == "]" and top in ("a[", "$["):
                    pop(len(open_) - 1)
        elif c in " \t":
            end(i)
        elif c == "#" and word is None:
            if "`" not in open_:
                break  # a comment to the line end: what is open stays open
            close = text.find("`", i, n)  # in a backtick, a comment ends at its close
            if close < 0:
                break
            step = close - i
        elif text.startswith(("&>", "<(", ">("), i, n) or c in "<>":
            if c in "<>" and text.startswith("(", i + 1, n):
                start(i)
                push("(")  # a process substitution: a word
                step = 2
            else:
                if word is not None and not (word >= 0 and REDIRECT_DESCRIPTOR.fullmatch(text, word, i)):
                    end(i)  # a word before it, not its descriptor (`a<b`, not `2>` or `{fd}>`)
                if last.startswith("coproc "):
                    cmd = False  # a redirect ends what `coproc NAME` reads as a command's first words
                operator = WALK_REDIRECT_OPERATOR.match(text, i + (c == "&"), n)
                step = (c == "&") + (len(operator.group()) if operator else 1)
                word, last = None, ""
                if operator is not None and operator.group() in ("<&-", ">&-") \
                        and (i + step == n or text[i + step] in " \t"):
                    pending = False  # a close (`>&-`): no target word follows
                elif i + step < n and text[i + step] not in " \t":
                    word, redirect, pending = i + step, True, False
                else:
                    pending = True
        elif c in ";&|\n":
            end(i)
            cmd, pending = True, False
            if c == "|":
                last = "|"
        elif c == "(":
            if word is not None and word >= 0 and ASSIGNMENT_WORD.fullmatch(text[word:i]):
                push("=(")  # a compound assignment: the word goes on after its `)`
            elif word is None and text.startswith("((", i, n):
                start(i)
                push("((")
                step = 2
            else:
                end(i)
                push("(")
        elif c == ")":
            end(i)
            if cases and top == "(":
                # A pattern's `)` of a `case` this level opened, not its close
                # (`$(case x in x) a[...]=x;; esac)`).
                cmd = True
            elif top in ("(", "=("):
                pop(len(open_) - 1)
                if top == "(" and word is None:
                    # A subshell's or a case pattern's `(x)` close, no word's:
                    # a word after it is a command's first or a syntax error.
                    cmd = True
            else:
                cmd = True  # a case pattern's `x)`, or a close of what the walk didn't see open
        elif text.startswith(("$((", "$["), i, n):
            start(i)
            push("((" if text[i + 1] == "(" else "$[")
            step = 3 if text[i + 1] == "(" else 2
        elif text.startswith(("$(", "${"), i, n):
            start(i)
            push(text[i + 1])
            step = 2
        elif text.startswith("$'", i, n):
            start(i)
            push("$'")
            step = 2
        elif c in "'\"`":
            start(i)
            push(c)
        elif c == "[" and ((top == "=(" and word is None)
                           or (top != "=(" and cmd and word is not None and word >= 0
                               and not redirect and NAME_WORD.fullmatch(text[word:i]))):
            start(i)
            push("s[")
        else:
            start(i)
        i += step
        if marked:
            low = min(low, count)
    if not marked:
        at_mark = low = count
    return tuple(open_), at_mark, low


def nested_arithmetic_walk(text: str, stack: tuple[str, ...] = (), mark: int | None = None,
                           checkpoint: WalkCheckpoint | None = None,
                           upto: int | None = None) -> tuple[tuple[str, ...], int, int]:
    """`nested_walk` with the arithmetic contexts (ARITHMETIC_CONTEXTS) counted, a walk of its own to `walk_prefix` (#523)."""
    return nested_walk(text, stack, mark, ARITHMETIC_CONTEXTS, checkpoint, upto)


def nested_quote_walk(text: str, stack: tuple[str, ...] = (), mark: int | None = None,
                      checkpoint: WalkCheckpoint | None = None,
                      upto: int | None = None) -> tuple[tuple[str, ...], int, int]:
    """`nested_walk` with the quotes and `${` (STRAY_HEREDOC_CONTEXTS) counted, a walk of its own to `walk_prefix` (#523)."""
    return nested_walk(text, stack, mark, STRAY_HEREDOC_CONTEXTS, checkpoint, upto)


def ansi_escapes_blanked(text: str) -> str:
    """The text with each escaped quote inside a `$'...'` string replaced by `_` (#520).

    `unquoted` reads `$'a\\'` as `'a\\'`, a single-quoted string closed by
    the escaped quote, though bash goes on to the next unescaped one: on
    this text the two agree, so a redirect after the real close is no longer
    read as quoted. Contexts are told as `open_contexts` tells them.
    """
    out = list(text)
    open_: list[str] = []
    i = 0
    while i < len(text):
        c = text[i]
        top = open_[-1] if open_ else None
        if top == "'":
            if c == "'":
                open_.pop()
        elif c == "\\":
            if top == "$'" and text[i + 1:i + 2] == "'":
                out[i + 1] = "_"
            i += 2
            continue
        elif top == "$'":
            if c == "'":
                open_.pop()
        elif top == "`":
            if c == "`":
                open_.pop()
        elif top == '"':
            if c == '"':
                open_.pop()
            elif c == "`":
                open_.append("`")
            elif text.startswith(("$(", "${"), i):
                open_.append(text[i + 1])
                i += 1
        elif text.startswith("$'", i):
            open_.append("$'")
            i += 1
        elif text.startswith(("$(", "<(", ">(", "${"), i):
            open_.append(text[i + 1])
            i += 1
        elif c in "'\"`":
            open_.append(c)
        elif top == "(" and c in "()":
            if c == "(":
                open_.append("(")
            else:
                open_.pop()
        elif top == "{" and c == "}":
            open_.pop()
        i += 1
    return "".join(out)


# What `ansi_quotes_marked` writes for the escaped quote of a `$'...'` string:
# a control character no block scalar of a workflow can hold, so the text as
# written can be told again (`as_written`).
ANSI_QUOTE = "\x01"


def ansi_quotes_marked(text: str, stack: tuple[str, ...] = ()) -> str:
    """The text with each escaped quote inside a `$'...'` string replaced by ANSI_QUOTE (#569).

    As `ansi_escapes_blanked`, on contexts told as bash tells them
    (`nested_walk`): a comment opens none, a backtick's text is code, and
    the quote of `$$'a'` is a plain one. `stack`: what the text stands in.
    """
    if "$'" not in text or "\\'" not in text:
        return text
    escaped: list[int] = []
    nested_walk(text, stack, escaped=escaped)
    out = list(text)
    for i in escaped:
        out[i] = ANSI_QUOTE
    return "".join(out)


def as_written(text: str) -> str:
    """The text of a unit read under ANSI_MARKS with each marked quote put back; any other text as it is (#569)."""
    return text.replace(ANSI_QUOTE, "'") if ANSI_MARKS.get() else text


def continues_line(text: str, line: str | None = None) -> bool:
    """bash reads the next physical line as part of this one's command, joined at its trailing backslash (#520).

    A line ending in an odd run of backslashes outside quotes ends in a
    line continuation (`echo x \\`); an even run (`echo "$V" \\\\`) is
    escaped backslashes, and a backslash before trailing blanks escapes a
    blank: bash ends the command at the line end there. A line that leaves
    a quote, a backtick or a substitution open (`echo 'a\\`) goes on over
    the line end whatever its backslashes: it is joined, as before #520.
    A backslash in a comment is the comment's text (`echo a > f # b \\`):
    the line goes on only where what the comment follows is left open
    (`context_scan`, #582).
    `line`: the last physical line of `text` as it stands, where `text` is
    lines joined already (whose last line `logical_lines` strips): its own
    end tells the backslashes and blanks, `text` what is left open.
    """
    line = text if line is None else line
    if not line.rstrip().endswith("\\"):
        return False
    # A comment ends at its line's end: only one on this line holds the backslash.
    if "#" in line:
        stack, cut = context_scan(text)
        if cut is not None:
            return bool(stack)
    if (len(line) - len(line.rstrip("\\"))) % 2 == 1:
        return True
    return open_at_end(text)


# Whether `logical_lines` joins lines where bash does (`continues_line`), or
# at every trailing backslash, the reading before #520. `audit_body` reads a
# body both ways where they differ and refuses what either refuses.
BASH_JOINS: ContextVar[bool] = ContextVar("BASH_JOINS", default=False)


def joins_next(text: str, line: str) -> bool:
    """`logical_lines` joins the next physical line to `text`, which ends in `line`: as bash does under BASH_JOINS, else at any trailing backslash."""
    return continues_line(text, line) if BASH_JOINS.get() else text.rstrip().endswith("\\")


def read_apart(lines: list[str]) -> bool:
    """bash ends a command at a line end the reading before #520 joined across (`echo "$V" \\\\`, then `> f`)."""
    if not any(line.rstrip().endswith("\\") and ((len(line) - len(line.rstrip("\\"))) % 2 == 0
                                                or context_scan(line)[1] is not None) for line in lines):
        # every trailing backslash ends an odd run at the line's very end, in
        # no comment (#582): joined both ways
        return False
    joined = [(u.index, u.text) for u in logical_lines(lines)]
    token = BASH_JOINS.set(True)
    try:
        return joined != [(u.index, u.text) for u in logical_lines(lines)]
    finally:
        BASH_JOINS.reset(token)


# Whether `logical_lines` reads a statement on over the line end of an open
# quote, `${`, `$(`, backtick or `$'` as one unit (`quote_joined`), as bash
# reads it. `audit_body` reads a body so as well where that differs, and
# refuses what either reading refuses (#520).
QUOTE_JOINS: ContextVar[bool] = ContextVar("QUOTE_JOINS", default=False)
QUOTED_CONTEXTS = frozenset({'"', "'", "$'"})
# Whether `logical_lines` marks the escaped quotes of a shell unit's `$'...'`
# strings (`ansi_quotes_marked`). Every reader of a unit's text but the
# context walks takes `$'a\'` for a `'...'` string that the escaped quote
# closes, so what follows on the line has its quoting inverted (`x=$'\'';
# echo "$VALUE"`); on the marked text they all read the string to its close.
# `audit_body` reads a body so as well, under QUOTE_JOINS, where that marks
# anything, and refuses what any reading refuses (#569).
ANSI_MARKS: ContextVar[bool] = ContextVar("ANSI_MARKS", default=False)
# Where a `<<` is text, not a heredoc opener: a quote and a `${...}` (#520).
STRAY_HEREDOC_CONTEXTS = QUOTED_CONTEXTS | {"{"}


def real_heredoc(piece: str, stack: tuple[str, ...]) -> re.Match | None:
    """The first heredoc opener of a line read on from the contexts `stack`: one that stands outside a quote (#520).

    Inside a `$(` or a backtick left open over the line end a `<<` opens a
    heredoc (`x=$(cat <<EOF`); inside a quote it is text (`: "`, then `cat
    <<EOF`). Under STRAY_SKIPPED, one in a `${...}`, a comment or arithmetic
    on the same line is text too (`stray_at`); under STRAY_EXTENDED one in a
    `$[` or after an odd run of backslashes, and under STRAY_NESTED one in a
    quote or `${` inside a backtick (``: `echo "<<true"` ``), in a backtick
    closed on the same line (``: `cat <<true` ``) or in an array subscript
    (#523). One inside a `((`, `$((`, `$[` or subscript opened on an earlier
    line is still taken for an opener here; `_audit_body` refuses that line
    (`heredoc_in_carried_arithmetic`, `heredoc_in_carried_subscript`).
    """
    skipped = STRAY_SKIPPED.get()
    # `context_scan(piece[:m.start()], stack)`, carried along the line from
    # one `<<` to the next instead of read from the line start for each
    # (#523): a `<<` is a no-op to the scan, so the text up to one and the
    # text from it on read as the whole; after a comment nothing more is read.
    scanned: tuple[tuple[str, ...], int | None] = (stack, None)
    done = 0
    for m in HEREDOC.finditer(piece):
        if scanned[1] is None:
            scanned = context_scan(piece[done:m.start()], scanned[0])
            done = m.start()
        if skipped:
            if not stray_at(piece, m.start(), stack, scanned):
                return m
            continue
        contexts = scanned[0]
        if not contexts or contexts[-1] not in QUOTED_CONTEXTS:
            return m
    return None


@dataclass
class Joined:
    """A statement `quote_joined` read: its last physical line, its text and heredoc opener, what it leaves open, and whether it ran past JOINED_LINES."""

    end: int
    text: str
    match: re.Match | None
    stack: tuple[str, ...]
    long: bool = False


def quote_joined(lines: list[str], i: int, text: str, match: re.Match | None) -> Joined:
    """A shell statement read on over the line ends of what its lines leave open, as one unit (#520).

    `text` is the unit that ends on physical line i, `match` its heredoc
    opener as `logical_lines` reads it. While the text leaves a quote, a
    `${`, a `$(`, a backtick or a `$'` open (`open_contexts`), the next
    physical line is joined to it after a `;` -- a statement's end inside a
    substitution's or an `eval`'s or trap's code, text inside a quote; a
    `\\n` escape inside a `$'...'` string -- its comment cut off where the
    line's code ends in one, and its own trailing backslashes joined as
    `logical_lines` joins them. So no rule reads a line that starts inside a
    quote as a statement of its own: `: "`, then `"; eval f=/dev/stderr` is
    the statement `: "; "; eval f=/dev/stderr`, and `trap 'x=1`, then
    `unset RUNNER_TEMP' DEBUG` the trap of `x=1;unset RUNNER_TEMP`. Joining
    stops at a heredoc opener outside a quote, and the lines after it are
    read as the heredoc's, as before (`stack` is what is left open there,
    which `logical_lines` reads the line after the heredoc on in). That is
    bash's reading only where what is open at the line's end was open at the
    `<<` already (`x=$(cat <<EOF`): where the line opens a context after the
    `<<` (`cat <<EOF; : "`), bash reads the lines up to its close as the
    context's text and the heredoc only after them, and the unit is refused
    as `<open quote>` (`opens_after_heredoc`), not read on. A `<<` inside a
    quote is text: on a line joined on, the unit's heredoc opener is the
    first one outside a quote (`real_heredoc`) -- under STRAY_SKIPPED
    outside a `${...}`, a comment and arithmetic too, and under
    STRAY_EXTENDED and STRAY_NESTED outside what they read as text (#523)
    (`stray_at`), on the unit's first line as well, where `match` is
    otherwise the first `<<` as
    the line's own reading takes it. A joined unit's `$'...'` strings are
    read with their escaped quotes blanked (`ansi_escapes_blanked`), so `:
    $'a\\'`, then `'; unset X` reads as bash reads it too. Each physical line is read once, carried
    on from the contexts before it. Joining stops after JOINED_LINES lines
    too, which keeps the rules' reading of a unit bounded (a chain of `$(`
    over lines nests deeper on each): such a statement is `long`, refused
    as `<open quote>`, failing closed.
    """
    # Under ANSI_MARKS `logical_lines` marks the escaped quotes of the whole unit.
    blanked = str if ANSI_MARKS.get() else ansi_escapes_blanked
    if match is not None:
        # A heredoc opener the unit's own reading takes: read as before.
        return Joined(i, text, match, open_contexts(text))
    stack, cut = context_scan(text)
    joined = 0
    piece = text
    while stack and i + 1 < len(lines):
        if joined >= JOINED_LINES:
            return Joined(i, blanked(text), None, stack, long=True)
        if cut is not None:
            text = text[:len(text) - len(piece) + cut]
        i += 1
        piece = lines[i]
        while joins_next(piece, lines[i]) and i + 1 < len(lines):
            i += 1
            piece = piece.rstrip()[:-1] + " " + lines[i].strip()
        # Inside a `$'...'` string a line end is its `\n` escape, so the
        # string stays one word (`x=$'a`, then `b'`).
        text += ("\\n" if stack[-1] == "$'" else ";") + piece
        joined += 1
        found = real_heredoc(piece, stack)
        stack, cut = context_scan(piece, stack)
        if found is not None:
            at = len(text) - len(piece) + found.start()
            text = blanked(text)
            return Joined(i, text, HEREDOC.search(text, at), stack)
    return Joined(i, blanked(text) if joined else text, None, stack)


def logical_lines(lines: list[str]) -> list[Logical]:
    out: list[Logical] = []
    groups = ClosedGroups(out)  # reads `out` as it grows
    i = 0
    # The delimiter, the heredoc's lang and destination, its opener's unit,
    # whether the shell expands it, whether it strips leading tabs (`<<-`),
    # whether its opener pipes its stdout into a command, whether only
    # another file descriptor than stdout goes to an env file and whether its
    # opener's line writes the step summary.
    heredoc: tuple[str, str, str, int, bool, bool, bool, bool, bool] | None = None
    # Under QUOTE_JOINS, what a statement left open where a heredoc stopped
    # its joining: the next shell line after the heredoc reads on in it.
    carry: tuple[str, ...] = ()
    # In a heredoc the shell expands, the text a line continuation joins on
    # to the next line (None: the line before ends none).
    continued: str | None = None
    while i < len(lines):
        if heredoc is not None:
            delimiter, lang, dest, origin, expands, tabs, piped, fd_logged, summary = heredoc
            # bash ends a heredoc only on a line that IS the delimiter -- no
            # leading or trailing space -- after stripping leading tabs for
            # `<<-` (and only tabs). `  PY` or `PY ` is a line of the heredoc.
            # Where the delimiter is unquoted, a line ending in an odd run of
            # backslashes joins the next line on, and bash compares the two
            # joined, its leading tabs stripped after the join: `a \\`, then
            # `E`, is no end of the heredoc `E`; `E\\`, then an empty line, is,
            # and so is `\\`, then a tab and `E`, for `<<-E` (#582).
            whole = lines[i] if continued is None else continued + lines[i]
            whole = whole.lstrip("\t") if tabs else whole
            continued = None
            if whole == delimiter:
                heredoc = None
            else:
                if expands and (len(whole) - len(whole.rstrip("\\"))) % 2 == 1:
                    continued = whole[:-1]
                text = lines[i]
                if ANSI_MARKS.get() and lang == "sh-heredoc":
                    text = ansi_quotes_marked(text, (HEREDOC_CONTEXT,))  # in its `$(...)` and backticks (#569)
                if lang == "sh-heredoc":
                    text = cut_deep(text, i, heredoc=True)
                out.append(Logical(i, text, lang, dest, origin, expands, piped, fd_logged, summary))
            i += 1
            continue
        start, text = i, lines[i]
        while joins_next(text, lines[i]) and i + 1 < len(lines) and not text.lstrip().startswith("#"):
            i += 1
            text = text.rstrip()[:-1] + " " + lines[i].strip()
        # Under STRAY_SKIPPED a `<<` that is text to bash opens nothing (#520).
        match = real_heredoc(text, ()) if STRAY_SKIPPED.get() else HEREDOC.search(text)
        if QUOTE_JOINS.get() and (carry or not text.lstrip().startswith("#")):
            if carry:
                # Read on in what a line before a heredoc left open (`: "$(cat
                # <<EOF`, the heredoc, then `)"; unset X`): its openers first,
                # after a `:` command word -- the statement's own is before
                # the heredoc (`x=$(cat <<EOF`, then `)` reads `: $()`).
                text = ": " + "".join(CONTEXT_OPENER[c] for c in carry) + text
                match = real_heredoc(text, ())
            read = quote_joined(lines, i, text, match)
            # A `long` statement is refused: the lines after it start afresh.
            i, text, match, carry = read.end, read.text, read.match, () if read.long else read.stack
            if ANSI_MARKS.get():
                # As long as before, so `match` stands where it stood.
                text = ansi_quotes_marked(text)
            out.append(Logical(start, cut_deep(text, start), "sh", long=read.long))
        else:
            out.append(Logical(start, cut_deep(text, start), "sh"))
        if match and not text.lstrip().startswith("#") and (taken := STRAY_TAKEN.get()) is not None \
                and not STRAY_SKIPPED.get() and stray_heredoc_opener(text, match):
            taken.append(start)  # a `<<` bash reads as text, taken for an opener (#520)
        if match and not text.lstrip().startswith("#"):
            command = text[:match.start()]
            dest, piped, fd_logged, summary = heredoc_reading(text, match)
            if heredoc_on_closer(text, match):
                # Fed to a group, compound or subshell on its closer, the
                # group opened on an earlier line too (#517): whose commands
                # write an env file, the heredoc is read as one written there
                # (`cat >> "$GITHUB_OUTPUT"`, then `} <<EOF > f`); whose
                # commands send their own stdout to stderr, another
                # descriptor or a standard stream, as one printed to the log
                # whatever the closer's redirect (`{ cat >&2; } <<EOF > f`);
                # and whose commands write the summary, as a summary heredoc.
                env, std, writes = groups.group_reads(len(out), text[:match.start()])
                if dest != "envfile" and env:
                    dest = "envfile"
                elif dest in ("file", "pipe") and std:
                    dest = "log"
                summary = summary or writes
            # Quoted delimiter: text the shell leaves alone. Unquoted: the
            # shell expands it -- in a Python or Node heredoc too, before the
            # interpreter reads it (see UNQUOTED_NAME).
            expands = not (match.group(1) or match.group(2))
            if PY_INTERPRETER.search(command):
                lang = "py"
            elif JS_INTERPRETER.search(command):
                lang = "js"
            else:
                # An unquoted one reads like any other shell line.
                lang = "sh-heredoc" if expands else "data"
            # The whole line, not the heredoc's own statement: the summary
            # rule errs towards a finding (#513).
            heredoc = (match.group(3), lang, dest, len(out) - 1, expands, match.group(0).startswith("<<-"), piped,
                       fd_logged, summary)
        i += 1
    return out


CARRIAGE_RETURN_NAME = "<carriage return>"


def carriage_return_lines(lines: list[str], units: list[Logical]) -> list[int]:
    """The physical lines with a carriage return that the reading `units` takes as code (#554).

    bash reads a carriage return as a character of its word -- `<<'D'\\r`
    ends on `D\\r`, a backslash before one escapes it and joins no line --
    and Python and Node as a line end; the guard's readings strip it and
    split at it as at a blank. So a line with one is refused wherever it is
    code: a shell line, a line of an unquoted heredoc, a line of a Python or
    Node heredoc. A line of a quoted heredoc that feeds neither (`data`) is
    left to bash as the text it is, where no strip of the line drops the
    carriage return -- one at the line's start or end, blanks aside, is
    refused as well, so that no text the guard joins from lines (`strip`,
    `tight_lines`) is that of a line with one. A heredoc's closing line
    holds none: it is the name HEREDOC reads.
    """
    if not any("\r" in line for line in lines):
        return []
    data = {unit.index for unit in units if unit.lang == "data"}
    return [i for i, line in enumerate(lines)
            if "\r" in line and not (i in data and line.strip().count("\r") == line.count("\r"))]


OTHER_SPACE_NAME = "<other whitespace>"


def other_whitespace_lines(lines: list[str]) -> list[int]:
    """The lines holding whitespace the shell or Node reads otherwise than the guard's readings do (#571).

    The first physical line of each shell statement with one of OTHER_SPACE
    where bash reads it as a character of a word and the readings as a
    blank: outside quotes, comments and the text of a `${...}`, and in an
    unquoted heredoc's `$(...)`, backticks and arithmetic. In a quote a
    blank is as plain a character as it is, so the readings err on neither.
    And each line of a Node heredoc on which a `//` comment ends at one of
    Node's line ends (`ends_comment`). The lines are read as bash reads them -- joined where
    bash joins them, with the escaped quotes of `$'...'` marked and no `<<`
    that is text taken for an opener --, OTHER_SPACE_MARK in the place of
    each, so nothing strips one or splits at it.
    """
    if not any(OTHER_SPACE.search(line) for line in lines):
        return []
    return Context().run(_other_whitespace_lines, lines, DEEP_CUTS.get())


def ends_comment(line: str) -> bool:
    """A line of a Node heredoc holds a U+2028 or U+2029 after a `//`, and text after that (#571).

    Node's `//` comment ends there, the guard's (`comment_end`) at the line
    end, so it would not read the rest of a print's arguments. A line the
    guard skips as a comment is `hidden_code`'s.
    """
    text = line.rstrip()
    end = max(text.rfind("\u2028"), text.rfind("\u2029"))
    return 0 <= text.find("//") < end and not is_comment(line, True)


def _other_whitespace_lines(lines: list[str], cuts: DeepCuts | None) -> list[int]:
    """`other_whitespace_lines`, in a context of its own, what nests too deep noted in the caller's `cuts`."""
    DEEP_CUTS.set(cuts)
    for flag in (BASH_JOINS, QUOTE_JOINS, ANSI_MARKS, STRAY_SKIPPED, STRAY_EXTENDED, STRAY_NESTED):
        flag.set(True)
    out = []
    for unit in logical_lines([OTHER_SPACE.sub(OTHER_SPACE_MARK, line) for line in lines]):
        found: list[int] = []
        if unit.lang in ("sh", "sh-heredoc") and OTHER_SPACE_MARK in unit.text:
            nested_walk(unit.text, () if unit.lang == "sh" else (HEREDOC_CONTEXT,), escaped=[], spaces=found)
        if found or unit.lang == "js" and ends_comment(lines[unit.index]):
            out.append(unit.index)
    return out


def indent_of(text: str) -> int:
    return len(text) - len(text.lstrip())


def block_end(lines: list[Logical], at: int) -> int:
    """Index of the `fi` closing the `if` at lines[at], or `at` itself."""
    if not re.match(r"^\s*if\b", lines[at].text):
        return at
    indent = indent_of(lines[at].text)
    for j in range(at + 1, len(lines)):
        text = lines[j].text
        if text.strip() == "fi" and indent_of(text) == indent:
            return j
    return at


def refuses(lines: list[Logical], at: int) -> bool:
    """The then-branch of the `if` at lines[at] holds an `exit` at its own level."""
    indent = indent_of(lines[at].text)
    branch = []
    for j in range(at + 1, len(lines)):
        text = lines[j].text
        if text.strip() and indent_of(text) <= indent:
            break
        if text.strip():
            branch.append(text)
    if not branch:
        return False
    level = indent_of(branch[0])
    return any(indent_of(t) == level and EXIT_STATEMENT.match(t.strip()) for t in branch)


def assignments(unit: Logical) -> list[tuple[str, str | None]]:
    """(name, right-hand side or None when unknown) assigned on a shell line.

    `x+=...` is reported with a leading `+`, so it is never a mask or a
    plain assignment and an appended raw value keeps the name unclean. So is
    an indexed one (`x[1]=...`, `declare x[1]=...`, `x[${a[0]}]=...`): it
    sets one element, and `$x` is `x[0]`, so `x[1]=$(shown "$x")` masks
    nothing; it still counts for the constant rule. One after a reserved
    word that is an argument (`echo do x=a`) is unknown (#566). A line read
    alone: one
    whose right-hand side goes on over an expansion on the next lines is
    read as unknown by the callers (`open_assignments`, #520).
    """
    if unit.lang != "sh" or unit.text.lstrip().startswith("#"):
        return []
    found: list[tuple[str, str | None]] = []
    text = unit.text.strip()
    # Where bash reads a word: an assignment's name in quotes, in a `$(...)`
    # or in a comment is text, not an assignment of this line (#586: `echo
    # "; f=a"`, `echo "then x=a"`, `echo a # ; f=a`). It is kept as unknown,
    # not dropped: where `unquoted` reads a quote otherwise than bash (a `'"'`
    # in a backtick in double quotes) the text is code, and an unknown
    # assignment there leaves the name no constant and no file target.
    code = code_of(text)
    blank = unquoted(code, "\x00")

    def word(at: int) -> bool:
        return at < len(code) and blank[at] != "\x00"

    if DECLARE_LIST.match(text):
        for m in DECLARED.finditer(" " + text):
            found.append((m.group(1), ("+" if m.group(2) or m.group(3) else "") + m.group(4)
                          if word(m.start(1) - 1) else None))
    else:
        bare = unquoted(text, "x")
        # The line is read in place, not copied per assignment (#567).
        bangs: set[int] | None = None  # where a `!` may start a statement
        ends: list[int] | None = None  # where the line's commands end, and the reserved words of each
        reserved: dict[int, set[int]] = {}
        for m in ASSIGNMENT.finditer(text):
            if not word(m.start(1)):
                found.append((m.group(1), None))
                continue
            opener = m.group(0)[0]
            if opener in "({)!" and bare[m.start()] != opener:
                continue  # inside quotes or a `$(...)`: no statement starts there
            if opener == "!":
                if bangs is None:
                    bangs = {b.end() for b in BANG_START.finditer(bare)}
                if m.start() not in bangs:
                    continue  # `[[ ! x=1 ]]` tests a string
            argument = False
            if (opener.isalpha() or opener in "{!") and WORD_OPENER.match(m.group(0)) and bare[m.start()] == opener:
                # A reserved word only where a command may start: `echo do
                # f=a` assigns nothing (#566). Kept, as unknown: the name is
                # neither constant nor a file target by it.
                if ends is None:
                    ends = [s.start() for s in COMMAND_SPLIT.finditer(bare)]
                i = bisect_left(ends, m.start())
                if i not in reserved:
                    reserved[i] = set(reserved_words(bare, ends[i - 1] + 1 if i else 0,
                                                     ends[i] if i < len(ends) else len(bare)))
                argument = m.start() not in reserved[i]
            chain = [m]
            while (more := CHAINED.match(text, chain[-1].end())) is not None:
                chain.append(more)
            # An assignment in a one-line subshell (or a `(pattern)` of a case
            # arm) is unknown: it doesn't reach the shell outside the
            # subshell, so it neither masks nor makes the name constant.
            # Assignment words before a command set its environment only
            # (`a=1 x="$v" cmd`): unknown too.
            prefix = COMMAND_WORD.match(bare, chain[-1].end()) is not None
            for c in chain:
                indexed = text[c.end(1)] == "["
                rhs = ("+" if c.group(2) or indexed else "") + c.group(3)
                found.append((c.group(1), None if opener == "(" or prefix or argument else rhs))
    for m in LOOP_OR_READ.finditer(text):
        name = m.group(1) or m.group(2) or m.group(3)
        found.append((name, None))
    for statement, _, _ in statements_of(text):
        words = shell_words(statement)
        first = 0  # the command's first word
        while first < len(words) and (words[first] in KEYWORDS or words[first] == "time"
                                      or re.match(TARGET, words[first])):
            first += 1
        words = words[first:]
        if len(words) > 1 and words[0] in ("for", "select") and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", words[1]):
            found.append((words[1], None))  # `for x; do` and `for x do` too: x runs through "$@"
        if words and words[0] in READERS:
            for word in words[1:]:
                target = re.match(r"""^["']?([A-Za-z_][A-Za-z0-9_]*)\b""", word)
                if target and (words[0] == "let" or re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", word)):
                    found.append((target.group(1), None))
    return found


def shell_words(text: str) -> list[str]:
    """The words of a shell statement, quoted strings kept whole."""
    bare = unquoted(text, "x")
    return [text[m.start():m.end()] for m in re.finditer(r"\S+", bare)]


def is_literal(rhs: str | None) -> bool:
    if rhs is None:
        return False
    return "$" not in rhs and not re.search(r"(?<!\\)`", rhs)


def is_comment(text: str, slashes: bool = False) -> bool:
    """A comment line: `#` starts one, `//` only where `slashes` holds -- a JavaScript unit's (#543).

    In bash `//bin/echo` is a path, in Python a line starting with `//` goes
    on with a floor division: both are code.
    """
    return text.lstrip().startswith(("#", "//") if slashes else "#")


def is_comment_unit(unit: Logical) -> bool:
    """A comment line: a shell heredoc's line is data the shell expands, `#` and all (#513)."""
    return unit.lang != "sh-heredoc" and is_comment(unit.text, unit.lang == "js")


# The commands that take any words and do nothing with them (#558).
NO_OP = (":", "true", "false")


def check_text(unit: Logical) -> str:
    """The part of a unit's text that runs: where an ALLOWED entry's check is looked for (#558).

    The first narrowing, in each reading of the body; whether the text is a
    check that runs and stops the step is `Checks`' to tell (#572), which
    counts none in a heredoc.

    A check named where nothing runs it constrains nothing. So nothing of a
    heredoc's line that `logical_lines` reads as neither Python's nor Node's
    -- quoted (`data`) or not (`sh-heredoc`), bash hands it to a command as
    text --; a Python or
    Node heredoc's line without its comments (`comment_end`, outside the
    string literals closed on the line); and a shell line without its
    trailing comment (`code_of`) and without every statement (`statements_of`)
    whose command word, after the reserved words that may stand before one
    (KEYWORDS, and `time` with its `-p` and `--` as `assignments` reads it),
    is a NO_OP: `: '<check>'`, `if true <check>; then`, `time : <check>`,
    also one with a redirect right after it (`true>f <check>`). The word is
    read with quoted text filled, not blanked, so a quoted word before a
    no-op's name is the command (`"$check" true "$V" || exit 1` runs
    `$check`). The statement is dropped whole, a substitution among its
    words too. What is left keeps its place in the text, so a check that
    goes over the end of a statement that runs (`if ...; then`) is still
    found; one whose text goes over a no-op's statement (`[ ... ] ||
    false`, `if true; then [ ... ]`) no longer is ("Refused although
    harmless").
    """
    if unit.lang in ("py", "js"):
        text, out, i = unit.text, [], 0
        while i < len(text):
            if (skip := comment_end(text, i, unit.lang)) is not None:
                out.append(" " * (skip - i))
                i = skip
                continue
            quote = quote_open(text, i)
            end = _literal_end(text, i + len(quote), quote) if quote else i + 1
            out.append(text[i:end])
            i = end
        return "".join(out)
    if unit.lang != "sh":
        return ""
    code = code_of(unit.text)
    filled = unquoted(code, "x")
    out, at = [], 0
    for statement, _, separator in statements_of(code):
        words = filled[at:at + len(statement)].split()
        at += len(statement) + len(separator)
        while words and words[0] in KEYWORDS:
            words.pop(0)
        if words and words[0] == "time":
            words.pop(0)
            for option in ("-p", "--"):
                if words and words[0] == option:
                    words.pop(0)
        out.append(" " * len(statement) if words and re.split("[<>]", words[0], maxsplit=1)[0] in NO_OP else statement)
        out.append(separator)
    return "".join(out)


COMMENT_CODE_NAME = "<comment marker>"
DEEP_SUBSTITUTION_NAME = "<deep substitution>"

# The readings of a Node heredoc's text up to a line's start that the lexer
# keeps apart; past this, its later comment lines are refused (#556).
LEX_STATES = 32
# A reading nested deeper than this -- templates in templates, f-strings in
# f-strings -- may be the program's, but the lexer doesn't follow it: the
# later comment lines are refused, whatever the other readings say (#556).
LEX_DEPTH = 64
# Substitutions -- `$(...)`, backticks, `<(...)`, `>(...)` -- nested deeper
# than this are not read (`DeepCuts`): the line is refused. As many `$(` as
# the guard read before the bound, up to a RecursionError (#597).
SUBSTITUTION_DEPTH = 327
# `${...}` nested in each other deeper than this are not read (`DeepCuts`):
# the line is refused, also where the guard read a deeper one that holds no
# substitution before the bound: refused although harmless (#597).
EXPANSION_DEPTH = 1000
# The frames `audit_body` reads a body in, on top of its caller's: the readers
# of nested text recurse, a few frames a level, and the two bounds above must
# be reached first (#597).
RECURSION_FRAMES = 10000
# What bash rewrites in a heredoc whose delimiter is unquoted before the
# interpreter reads it: an escaped backslash, `$` or backtick, and a
# backslash at the line end, which joins the next line (#556).
HEREDOC_ESCAPE = re.compile(r"\\[\\$`]|\\$")

JS_CODE_STOP = re.compile(r"""[/'"`{}<#-]""")
JS_QUOTE_STOP = {"'": re.compile(r"[\\']"), '"': re.compile(r'[\\"]')}
JS_TEMPLATE_STOP = re.compile(r"[\\`$]")
JS_REGEX_STOP = re.compile(r"[\\/\[]")
JS_CLASS_STOP = re.compile(r"[\\\]]")
# Node ends a `//` comment at these as at a line end, the guard's lines don't.
JS_LINE_END = re.compile(r"[\u2028\u2029]")
PY_CODE_STOP = re.compile(r"""[#'"]""")
PY_FIELD_STOP = re.compile(r"""[#'"{}()\[\]:]""")
PY_SPEC_STOP = re.compile(r"[{}]")
PY_PREFIX = re.compile(r"(?:^|\W)([A-Za-z]{0,2})$")


@lru_cache(maxsize=None)
def _py_string_stop(quote: str, interpolated: bool) -> re.Pattern:
    return re.compile("[\\\\" + re.escape(quote) + ("{}" if interpolated else "") + "]")


def _js_line(text: str, s: int, e: int, stack: tuple[str, ...]) -> tuple[list[tuple[str, ...]] | None, bool]:
    """The readings of a Node heredoc's text after its line text[s:e], from one reading at its start (#556).

    And whether that line holds code in any of them: a character other
    than a blank outside a comment, string, template literal's text or
    regex. A frame of `stack` is `c` (code), `s<n>` (a template literal's
    `${...}`, n braces deep), a quote or backtick (its literal), `*` (a
    block comment), `/` (a regex) or `[` (a regex's class). Where a `/` can
    start a regex or divide, a `<!--` or a `-->` start a comment or not (a
    script's or a module's), both readings are taken. A reading that ends
    a string or regex at the line end is no program's: it is dropped. One
    nested more than LEX_DEPTH deep may be the program's: no readings
    (None) then, whatever the others read.
    """
    ends: list[tuple[str, ...]] = []
    code = False
    # The readings a fork left to take, each (place, stack) once: two that
    # meet there read the rest of the line alike.
    work, seen = [(s, stack)], {(s, stack)}
    # Where a comment may stand on the line: a `#!` only as the heredoc's
    # first characters; and where a line terminator of Node's ends one.
    line = text[s:e]
    hashbang = s + len(line) - len(line.lstrip()) if s == 0 else -1
    terminators = [m.start() for m in JS_LINE_END.finditer(line)]

    def fork(at: int, st: tuple[str, ...]) -> None:
        if (at, st) not in seen:
            seen.add((at, st))
            work.append((at, st))

    while work:
        i, st = work.pop()
        while True:
            if len(st) > LEX_DEPTH:
                return None, True
            top = st[-1]
            if top == "c" or top[0] == "s":
                m = JS_CODE_STOP.search(text, i, e)
                j = m.start() if m else e
                code = code or bool(text[i:j].strip())
                if m is None:
                    ends.append(st)
                    break
                c = text[j]
                if c == "/" and text.startswith("/*", j):
                    st, i = st + ("*",), j + 2
                    continue
                comment = (c == "/" and text.startswith("//", j)) or (j == hashbang and text.startswith("#!", j))
                if c == "<" and text.startswith("<!--", j) or c == "-" and text.startswith("-->", j):
                    fork(j + 1, st)  # a module's: an operator
                    code = True
                    comment = True
                if comment:
                    # A comment to the line end -- or to a line terminator
                    # Node reads in the line, where code goes on.
                    at = bisect_left(terminators, j - s)
                    if at == len(terminators):
                        ends.append(st)
                        break
                    i = s + terminators[at] + 1
                    continue
                code = True
                if c == "/":
                    fork(j + 1, st)  # a division
                    fork(j + 1, st + ("/",))  # a regex
                    break
                if c in "'\"`":
                    st = st + (c,)
                elif c == "{" and top != "c":
                    st = st[:-1] + (f"s{int(top[1:]) + 1}",)
                elif c == "}" and top != "c":
                    st = st[:-1] if top == "s0" else st[:-1] + (f"s{int(top[1:]) - 1}",)
                i = j + 1
            elif top in "'\"":
                m = JS_QUOTE_STOP[top].search(text, i, e)
                if m is None:
                    break  # a string the line end ends: no program's
                j = m.start()
                if text[j] == "\\":
                    if j + 1 >= e:
                        ends.append(st)  # continued on the next line
                        break
                    i = j + 2
                    continue
                st, i = st[:-1], j + 1
            elif top == "`":
                m = JS_TEMPLATE_STOP.search(text, i, e)
                if m is None:
                    ends.append(st)
                    break
                j = m.start()
                if text[j] == "\\":
                    if j + 1 >= e:
                        ends.append(st)
                        break
                    i = j + 2
                elif text[j] == "`":
                    st, i = st[:-1], j + 1
                elif text.startswith("${", j):
                    st, i, code = st + ("s0",), j + 2, True
                else:
                    i = j + 1
            elif top == "*":
                j = text.find("*/", i, e)
                if j < 0:
                    ends.append(st)
                    break
                st, i = st[:-1], j + 2
            else:  # a regex, or its class
                m = (JS_REGEX_STOP if top == "/" else JS_CLASS_STOP).search(text, i, e)
                if m is None or text[m.start()] == "\\" and m.start() + 1 >= e:
                    break  # a regex the line end ends: no program's
                j = m.start()
                if text[j] == "\\":
                    i = j + 2
                elif text[j] == "[":
                    st, i = st + ("[",), j + 1
                else:
                    st, i = st[:-1], j + 1
    return ends, code


def _py_line(text: str, s: int, e: int, stack: tuple[tuple, ...]) -> tuple[list[tuple[tuple, ...]] | None, bool]:
    """`_js_line` for a Python heredoc (#556).

    A frame is `("c",)` (code), `("q", quote, interpolated)` (a string
    literal, an f- or t-string's interpolated), `("f", n)` (a replacement
    field, n brackets deep) or `("p",)` (its format spec, which may hold
    fields). As Python 3.12 reads them (PEP 701): a field may hold a string
    of its own quote, a comment and a line end, in a string of either kind.
    A string that isn't triple-quoted, ended by a line end outside a field,
    is no program's.
    """
    st, i, code = stack, s, False
    while True:
        if len(st) > LEX_DEPTH:
            return None, True
        top = st[-1]
        if top[0] in "cf":
            m = (PY_CODE_STOP if top[0] == "c" else PY_FIELD_STOP).search(text, i, e)
            j = m.start() if m else e
            code = code or bool(text[i:j].strip())
            if m is None or text[j] == "#":
                return [st], code
            code, c = True, text[j]
            if c in "'\"":
                prefix = PY_PREFIX.search(text, max(0, j - 3), j)
                letters = set(prefix.group(1).lower()) if prefix else set()
                interpolated = bool(letters) and letters <= set("rbuft") and bool(letters & {"f", "t"})
                quote = c * 3 if text.startswith(c * 3, j) else c
                st, i = st + (("q", quote, interpolated),), j + len(quote)
                continue
            depth = top[1]
            if c in "{([":
                st = st[:-1] + (("f", depth + 1),)
            elif c in ")]" or c == "}" and depth:
                st = st[:-1] + (("f", max(depth - 1, 0)),)
            elif c == "}":
                st = st[:-1]
            elif not depth:  # `:` -- the format spec
                st = st + (("p",),)
            i = j + 1
        elif top[0] == "q":
            _, quote, interpolated = top
            m = _py_string_stop(quote[0], interpolated).search(text, i, e)
            if m is None:
                return ([st] if len(quote) == 3 else []), code
            j, c = m.start(), text[m.start()]
            if c == "\\":
                if interpolated and text.startswith("{", j + 1):
                    i = j + 1  # the `{` opens a field all the same
                elif j + 1 >= e:
                    return [st], code  # continued on the next line
                else:
                    i = j + 2
            elif c == quote[0]:
                if text.startswith(quote, j):
                    st, i = st[:-1], j + len(quote)
                else:
                    i = j + 1
            elif text.startswith(c * 2, j):
                i = j + 2  # `{{`, `}}`: text
            elif c == "{":
                st, i, code = st + (("f", 0),), j + 1, True
            else:
                i = j + 1
        else:  # a format spec
            m = PY_SPEC_STOP.search(text, i, e)
            if m is None:
                return [st], code
            j = m.start()
            code = True
            st, i = (st + (("f", 0),) if text[j] == "{" else st[:-2]), j + 1


def hidden_code(units: list[Logical]) -> list[int]:
    """The units of a Python or Node heredoc the guard skips as a comment, on which the language reads code (#556).

    The guard reads a comment line by its first characters (`is_comment`):
    `#`, and in a Node heredoc `//` and `#`. The language reads such a line
    as code where a line before left a construct open that the line closes
    or holds code in: a block comment (`/*`, then `// */ console.log(v)`),
    a template literal (`` ` ``, then `// ${console.log(v)}`), a string
    continued at a backslash (`'a\\`, then `// b'; console.log(v)`), a
    triple-quoted f-string or a field of any f-string (`f'''`, then `#
    {print(v)}`); and Node reads a `#` as code wherever it isn't a first
    line's `#!` (a private field: `#x = console.log(v)`). So the heredoc's
    text is read with the language's strings and comments (`_py_line`,
    `_js_line`, every reading of a Node `/` kept), and such a line that
    holds code in a reading is refused -- one inside a block comment or a
    string that goes on over it (`/*`, `// note`, `*/`) is not. Where no
    reading is left -- a string or regex the line end ends --, one nests
    more than LEX_DEPTH deep, they are more than LEX_STATES, or bash
    rewrites a backslash of the line first (HEREDOC_ESCAPE, in a heredoc
    whose delimiter is unquoted), that line and every later such line of
    the heredoc are refused, failing closed.
    """
    out: list[int] = []
    k = 0
    while k < len(units):
        unit, end = units[k], k + 1
        if unit.lang in ("py", "js"):
            while end < len(units) and units[end].lang == unit.lang and units[end].origin == unit.origin:
                end += 1
            js = unit.lang == "js"
            skipped = [is_comment(u.text, js) for u in units[k:end]]
            if any(skipped):
                text = "\n".join(u.text for u in units[k:end])
                scan = _js_line if js else _py_line
                states: set[tuple] = {("c",) if js else (("c",),)}
                s, lost = 0, False
                for n in range(end - k):
                    e = s + len(units[k + n].text)
                    lost = lost or unit.expands and bool(HEREDOC_ESCAPE.search(units[k + n].text))
                    if not lost:
                        after: set[tuple] = set()
                        code = deep = False
                        for state in states:
                            ends, held = scan(text, s, e, state)
                            deep = deep or ends is None
                            after.update(ends or ())
                            code = code or held
                        lost = deep or not after or len(after) > LEX_STATES
                        states = after
                    if skipped[n] and (lost or code):
                        out.append(k + n)
                    s = e + 1
        k = end
    return out


TO_STDERR = re.compile(r"(?<![0-9])>&\s*2|&>|/dev/std(?:err|out)")
# A standard stream or another descriptor by its path, or a process
# substitution: read on the text, quoted or not (`> "/dev/stderr"`).
STREAM_PATH = re.compile(r"/dev/std(?:out|err)\b|/dev/fd/[0-9]|/proc/self/fd/[0-9]|>\(")


# A word that may name `tee` or `dd` once bash removes its quotes and
# backslashes (`tee`, `\\tee`, `t""ee`, `'dd'`, `/usr/bin/tee`) -- a word of
# its own, not one inside another (`add`, `committee`), so that a line of
# many such words isn't read once per print (bundle review): what
# `command_targets` starts at, and SENT_ELSEWHERE looks for. A match starts
# at the letters, never inside a run of quotes before them, so such a run
# is read once, not once per character (bundle verification).
TEE_OR_DD = r"""(?:(?<=["'\\])|(?<![\w.-]))(?:t["'\\\n]*e["'\\\n]*e|d["'\\\n]*d)["'\\]*(?![\w.-])"""
# What a text `redirects_to_std_stream` says yes to, or `destination` calls
# a file's, holds (#574).
REDIRECTED = re.compile(r">|/dev/|/proc/")
# What a text `to_std_stream` says yes to holds: a `tee` or `dd` among its
# commands too, whose files are read (B1).
SENT_ELSEWHERE = re.compile(r">|/dev/|/proc/|" + TEE_OR_DD)
TEE_OR_DD_WORD = re.compile(TEE_OR_DD)


# Plain words -- no quote, escape, expansion, glob or operator -- each after
# blanks on the line, and ending where a word ends.
PLAIN_WORDS = re.compile(r"(?:[ \t]+[\w.+,:@%^=/-]+(?![^\s;&|()<>]))*")
# A plain word with a `/` among such words.
PLAIN_PATH = re.compile(r"(?<!\S)[^\s/]*/\S*")
# A plain word without a `/`: never a standard stream (`stream_path`).
PLAIN_NAME = re.compile(r"[\w.+,:@%^=-]+")
# A shell word -- plain characters, escapes, quoted pieces -- or one operator
# character or line end, in order: the tokens `command_targets` reads.
SHELL_TOKEN = re.compile(r"""(?:[^\s;&|()<>"'\\]|\\.|"(?:[^"\\]|\\.)*"|'[^']*')+|[;&|()<>\n]""")


def command_targets(text: str) -> Iterator[str | None]:
    """The files a `tee` or `dd` on a shell statement writes, as words (bundle review B1): `placed_targets` without places."""
    return (word for _, word in placed_targets(text))


def placed_targets(text: str) -> Iterator[tuple[int, str | None]]:
    """(offset in `text`, word) of each file a `tee` or `dd` on a shell statement writes (bundle review B1).

    `tee` writes its input to every file operand, `dd` to its `of=`
    operand: a standard stream or an env file named there is a write as
    much as a redirect to it is (`f=/dev/stderr`, then `| tee "$f"` or `|
    dd of="$f"`). Every word that names `tee` or `dd` with its quotes and
    backslashes removed and by any path (`\\tee`, `"dd"`, `/usr/bin/tee`,
    `sudo tee`: wherever it stands, failing closed) starts one; its operands
    are the words up to the end of the command -- `tee`'s options skipped up
    to `--`, a redirect's target skipped, a line continued by a backslash
    read on; of the plain words (no quote, escape or expansion) only those
    with a `/`, as no other may name a stream. A word the guard can't read yields None, failing closed: one
    cut by a `(` (`$(cmd)`, `<(...)`), a quoted or escaped `of=` (`"of=$f"`),
    and a word that names `tee` or `dd` but for an expansion (`tee$x`).
    """
    # A line continuation joins words, as in bash; offsets are given in the
    # text as it was.
    cuts = [m.start() - 2 * i for i, m in enumerate(re.finditer(r"\\\n", text))]
    text = text.replace("\\\n", "")

    def placed(word: str | None, at: int) -> tuple[int, str | None]:
        return at + 2 * bisect_right(cuts, at), word

    at = 0  # read up to here: each word is read once, whatever the number of commands
    # The last candidate's end, word start, token and name: a word of many
    # candidates (`/tee/tee/...`, `=tee=tee...`) is walked back and read
    # once (rounds 4 and 8).
    last_end, last_start, last_first, last_name = -1, -1, None, ""
    while candidate := TEE_OR_DD_WORD.search(text, at):
        # The candidate as a whole shell word: a path before it (`/usr/bin/tee`).
        start = candidate.start()
        while start > 0 and start != last_end and text[start - 1] not in " \t\n;&|()<>":
            start -= 1
        if start == last_end:  # no separator back to the last candidate, whose last character is none
            start, first, name, again = last_start, last_first, last_name, True
        else:
            first = SHELL_TOKEN.match(text, start)
            name = "" if first is None else re.sub(r"""\\(.)|["']""", r"\1", first.group()).rsplit("/", 1)[-1]
            again = False
        last_end, last_start, last_first, last_name = candidate.end(), start, first, name
        at = candidate.end()
        if first is None:
            continue
        if name not in ("tee", "dd"):
            # Read on from the candidate, not from the word: a word that
            # starts inside a quoted string (`"x tee"; ... | tee "$f"`)
            # pairs its quotes wrongly and runs over the next command
            # (review round 4).
            if not again and re.sub(r"\$(?:\{[^}]*\}|\w+|.)|`[^`]*`", "", name) in ("tee", "dd"):
                yield placed(None, start)  # `tee$x`: a command the guard can't read
            continue
        if re.search(r"[\s;&|()<>]", first.group()):
            # A quoted space or operator in the command word itself: one read
            # from inside a quoted string (`"x tee""`), failing closed.
            yield placed(None, start)
            continue
        at = max(first.end(), candidate.end())
        options = True
        redirect = False  # in a redirect: its operator read, its target word next
        while True:
            if not redirect:
                # A run of plain words, read at once: on a line of many words
                # the reading stays linear (bundle review).
                run = PLAIN_WORDS.match(text, at)
                if run.end() > at:
                    at = run.end()
                    # Only a path among them may name a stream (`stream_path`):
                    # read as tee's file even where it is an option's
                    # (`-x/y`), failing closed.
                    paths = PLAIN_PATH.finditer(text, run.start(), run.end())
                    if name == "tee":
                        options = options and " -- " not in f" {run.group()} "
                        yield from (placed(path.group(), path.start()) for path in paths)
                    else:
                        yield from (placed(path.group()[3:], path.start()) for path in paths
                                    if path.group().startswith("of="))
            token = SHELL_TOKEN.search(text, at)
            if token is None:
                break
            raw = token.group()
            at = token.end()
            if redirect:
                if raw in ("<", ">", "&", "|"):
                    continue
                redirect = False
                if raw not in (";", "&", "|", "(", ")", "<", ">", "\n"):
                    continue  # the redirect's target
            if raw == "&" and text[at:at + 1] == ">":
                redirect = True  # `&>`, `&>>`: a redirect of both, not the command's end
                continue
            if raw in (";", "&", "|", ")", "\n"):
                break
            if raw == "(" or text[at:at + 1] == "(" and raw not in ("<", ">"):
                yield placed(None, token.start())  # a substitution or process substitution cuts the word
                break
            if raw in ("<", ">"):
                redirect = True
                continue
            word = re.sub(r"""\\(.)|["']""", r"\1", raw)
            if name == "tee":
                if options and word == "--":
                    options = False
                elif not (options and word.startswith("-") and word != "-"):
                    yield placed(raw, token.start())
            elif word.startswith("of="):
                yield placed(raw[3:] if raw.startswith("of=") else None, token.start())


def to_std_stream(text: str) -> bool:
    """A shell statement sends its own stdout to stderr, another descriptor or a standard stream (#515).

    `>&2`, `1>&2`, `>&02`, `>&3`, `>&"$fd"`, `> /dev/stderr`, `>/dev/fd/2`,
    `> >(cat)`: a group's file redirect doesn't take such a print off the
    log. Failing closed: a path counts wherever it stands on the statement,
    and so does a stdout target the guard can't read as a plain file, read
    as `destination` reads one (`>/dev/std"err"`, `> "$f"` with
    `f=/dev/stderr`, `>| /dev/stderr`, `1> /de?/stderr`, #517).
    """
    return redirects_to_std_stream(text) or any(unread_target(word) for word in command_targets(text))


def unread_target(word: str | None) -> bool:
    """A file of `command_targets` the guard can't read as a plain file."""
    return word is None or not PLAIN_NAME.fullmatch(word) and unreadable_target(word)


def redirects_to_std_stream(text: str) -> bool:
    """`to_std_stream` but for the files of a `tee` or `dd`."""
    bare = unquoted(text)
    return bool(STDOUT_DUP.search(bare) or STREAM_PATH.search(text) or any(
        unreadable_target(w.group("word")) for m in STDOUT_TARGET.finditer(bare)
        if (w := TARGET_WORD.match(text, m.end()))))


def stderr_to_stdout(text: str, before: int) -> bool:
    """A redirect of stderr before offset `before` of `text` sends it where stdout goes (#517).

    `2>&1`, `2>&01`, `2>/dev/stdout`, `2>/dev/fd/1`, `2>/proc/self/fd/1`,
    read on the target word as bash passes it (`2>&"1"`, `2>/dev/std"out"`)
    -- and, failing closed, a duplication onto any descriptor but 2 or a
    closing `-` (`2>&3`, `2>&$fd`), and a file target the guard can't read
    as a plain file (`unreadable_target`) but a literal stderr path.
    """
    bare = unquoted(text)
    for m in STDERR_REDIRECT.finditer(bare, 0, before):
        w = TARGET_WORD.match(text, m.end())
        word = w.group("word") if w else ""
        plain = re.sub(r"""\\(.)|["']""", r"\1", word)
        if m.group("op") == ">&":
            if re.search(r"[$`]", word) or not re.fullmatch(r"0*2|-", plain):
                return True
        elif unreadable_target(word) and not re.fullmatch(r"/+dev/+(?:stderr|fd/+0*2)|/+proc/+self/+fd/+0*2", plain):
            return True
    return False


OPENERS = {"{", "for", "while", "until", "select", "if", "case"}
CLOSERS = {"}", "done", "fi", "esac"}


# Statement boundaries in unquoted text: `;`, `&&`, `||`, a pipe (not the `|`
# of `>|`), a background `&` (not `2>&1` or `&>`), and `(` / `)`.
STATEMENT_SPLIT = re.compile(r";|&&|\|\||(?<!>)\|(?!\|)|(?<![>&])&(?![>&])|[()]")
GROUP_NAME = "<summary group>"
# A line of a Python or Node heredoc with an unquoted delimiter that holds `$`
# or a backtick: the shell expands it before the interpreter reads the line,
# and the Python or Node reading doesn't see that expansion.
UNQUOTED_NAME = "<unquoted heredoc>"
# A Python or Node heredoc line that writes to a standard stream other than
# through a named print (#513): `sys.stdout.writelines(...)`,
# `json.dump(x, sys.stdout)`, `console['log'](...)`, `print` passed as a value.
UNKNOWN_WRITER = "<unknown writer>"
# What such a line names: stdout objects (read where the heredoc's stdout
# reaches a sink), and a print or `console` (either stream: read on every
# heredoc). A reference inside a print call the strict reading names is that
# call's own.
PY_STDOUT_REF = re.compile(r"\bsys\s*\.\s*(?:__)?stdout(?:__)?\b")
JS_STDOUT_REF = re.compile(r"\bprocess\s*\.\s*stdout\b")
PY_PRINT_REF = re.compile(r"\bprint\b")
JS_PRINT_REF = re.compile(r"\bconsole\b")
# The objects those streams hang off, reached under another name (#588): what
# a heredoc's code (`js_code`, `py_code`) does with `process` or `sys` other
# than read a plain member of it. `require('process')` is the same object.
JS_PROCESS = re.compile(r"""(?<![\w$#'"])(?:process(?![\w$'"])"""
                        r"""|(?:require|getBuiltinModule)\s*\(\s*(['"])(?:node:)?process\1\s*\))""")
JS_MEMBER = re.compile(r"""\s*(?:(?:\?\.|\.)\s*([\w$]+)|(?:\?\.)?\s*\[\s*(['"])([\w$]+)\2\s*\])""")
JS_PROCESS_IMPORT = re.compile(r"""\bfrom\s*(['"])(?:node:)?process\1|\bimport\s*\(\s*(['"])(?:node:)?process\2""")
# Not a read of the object: a function or method of that name called, the name
# bound (`process = ...`, `process => ...`, `import process from`).
JS_PROCESS_BOUND = re.compile(r"\s*(?:\(|=(?!=)|from\b)")
JS_KEY = re.compile(r"\s*:")
JS_OWN_IMPORT = re.compile(r"\s*(?:process|\*\s*as\s+process)\s*")
PLAIN_NAMES = re.compile(r"[\w$\s,:]*")
PY_SYS = re.compile(r"""(?<![\w'"])sys(?![\w'"])""")
PY_MEMBER = re.compile(r"\s*\.\s*(\w+)")
PY_SYS_BOUND = re.compile(r"\s*(?:=(?!=)|import\b)")
PY_GETATTR = re.compile(r"""\s*,\s*(['"])(\w+)\1\s*[,)]""")
PY_SYS_IMPORT = re.compile(r"\bfrom\s+sys\s+import\b\s*(\([^()]*\)|[^\n;]*)")
PY_IMPORTED = re.compile(r"\bimport\b\s*(?:\([^()]*\)|[^\n;]*)")
PY_RENAMED = re.compile(r"\s+as\s+(?!sys\b)")
PY_SYS_BY_NAME = re.compile(r"""\b(?:(?:import_module|__import__)\s*\(|modules\s*\[|modules\s*\.\s*get\s*\()"""
                            r"""\s*(['"])sys\1""")
STDOUT_NAME = re.compile(r"\b(?:stdout|__stdout__)\b")
STDERR_NAME = re.compile(r"\b(?:stderr|__stderr__)\b")
# What a mention of stderr outside a print may do: read a property that writes
# nothing, or rebind it (see "Not covered").
STDERR_HARMLESS = re.compile(
    r"\s*(?:=(?!=)|\.\s*(?:isTTY|columns|rows|fd|hasColors|getColorDepth|getWindowSize"
    r"|flush|isatty|fileno|encoding|errors|closed|name|mode|reconfigure|line_buffering)\b)")
# The tokens `js_code` and `py_code` tell apart from code.
JS_LITERAL = re.compile(
    r"""//[^\n\u2028\u2029]*|/\*|'(?:[^'\\\n]|\\.)*'|"(?:[^"\\\n]|\\.)*"|[`{}/'"]""", re.S)
# In a `/ ... /` that may be a regex or two divisions: what the text after it
# is read differently for.
JS_UNSURE = re.compile(r"['\"`{}*]|//")
JS_TEMPLATE_TEXT = re.compile(r"(?:[^\\`$]|\\.|\$(?!\{))*(`|\$\{)", re.S)
# A `/` after one of these words, or after `)`, `}`, `++` or `--`, may start a
# regex or divide.
JS_BEFORE_REGEX = re.compile(r"(?:^|[^\w$])(?:return|typeof|case|in|of|do|else|void|delete|throw|new|await|yield"
                             r"|instanceof)$")
PY_LITERAL = re.compile(
    r"""#[^\n]*|\\\n|([A-Za-z]{0,2})(\'\'\'(?:[^\\]|\\.)*?\'\'\'|\"\"\"(?:[^\\]|\\.)*?\"\"\"|'(?!'')(?:[^'\\\n]|\\.)*'"""
    r"""|"(?!"")(?:[^"\\\n]|\\.)*")|['"]""", re.S)
PY_FIELD = re.compile(r"\{\{|\{[^{}]*(?:\{[^{}]*\}[^{}]*)*\}")
KEPT_LITERAL = re.compile(r"\w+|node:process")
BLANKED = re.compile(r"[^\n]")
# A Python or Node heredoc line that names an env file or the step summary
# (#513): it can open the file itself (`open(os.environ["GITHUB_ENV"], "a")`,
# `fs.appendFileSync(process.env.GITHUB_OUTPUT, ...)`), and what it writes
# there is no print the guard reads.
ENV_FILE_OPENED = "<env file opened>"
ENV_FILE_NAMED = re.compile(r"\bGITHUB_(?:ENV|OUTPUT|STATE|PATH|STEP_SUMMARY)\b")


def _blank_literal(token: str) -> str:
    """A string literal with its text blanked, unless that is one plain word (`['stdout']`, `require('process')`)."""
    if KEPT_LITERAL.fullmatch(token[1:-1]):
        return token
    return token[0] + BLANKED.sub("\x01", token[1:-1]) + token[-1]


def _regex_ends(line: str) -> list[int]:
    """For each place in a line, just past the `/` that ends a regex literal whose text goes on there, or 0 for none.

    Read once from the line's end, so that a line of many `/` that end no
    regex takes linear time: a match tried at each of them would read on to
    the line's end every time.
    """
    ends = [0] * (len(line) + 2)
    bracket = after_next = 0  # the same within `[...]`, for the next place and the one past it
    for i in range(len(line) - 1, -1, -1):
        char = line[i]
        inside = after_next if char == "\\" else ends[i + 1] if char == "]" else bracket
        ends[i] = i + 1 if char == "/" else ends[i + 2] if char == "\\" else bracket if char == "[" else ends[i + 1]
        bracket, after_next = inside, bracket
    return ends


def js_code(text: str) -> str:
    """A Node heredoc's text, as long, with its comments, regexes and the text of its literals blanked (#588).

    No parser: strings, template literals and comments are told by their
    delimiters, a regex by the character before its `/`. Failing closed,
    everything from a place on is left as written, so read as code, where a
    literal or comment isn't closed or a `/` that may divide or start a regex
    has a quote, brace or comment mark before the next `/`.
    """
    out: list[str] = []
    at, before = 0, ""  # read to here; the last code character before it
    templates: list[int] = []  # for each `${` open, how many `{` in it are
    last_close = text.rfind("*/")
    line_start = line_end = 0  # the line `ends` is read from
    ends: list[int] = []
    unsure_at = -1  # the first JS_UNSURE past the last `/` asked for

    def regex_end(start: int) -> int:
        """Just past the regex literal the `/` at `start` opens if it opens one, or 0."""
        nonlocal line_start, line_end, ends
        if start >= line_end:
            line_start = text.rfind("\n", 0, start) + 1
            line_end = text.find("\n", start)
            line_end = len(text) if line_end < 0 else line_end
            ends = _regex_ends(text[line_start:line_end])
        end = ends[start + 1 - line_start]
        return end and line_start + end

    def reads_apart(start: int, end: int) -> bool:
        """The text between holds what a regex and a division read differently."""
        nonlocal unsure_at
        if unsure_at < start:
            m = JS_UNSURE.search(text, start)
            unsure_at = m.start() if m else len(text)
        return unsure_at < end and not (text[unsure_at] == "/" and unsure_at + 2 > end)

    def template(start: int) -> int | None:
        """Blanks a template literal's text from `start`; where code goes on after it."""
        nonlocal before
        m = JS_TEMPLATE_TEXT.match(text, start)
        if m is None:
            return None
        out.append(BLANKED.sub("\x01", text[start:m.start(1)]) + m.group(1))
        if m.group(1) == "`":
            before = "`"
        else:
            templates.append(0)
            before = "{"
        return m.end()

    while (m := JS_LITERAL.search(text, at)) is not None:
        token = m.group()
        out.append(text[at:m.start()])
        before = (out[-1].rstrip() or before)[-1:]
        after: int | None = m.end()
        if token == "/*":
            if last_close >= m.end():
                after = text.index("*/", m.end()) + 2
                token = text[m.start():after]
            else:
                token, after = "/", m.start() + 1  # closed nowhere: no comment
        if token.startswith(("//", "/*")):
            out.append(BLANKED.sub(" ", token))
        elif len(token) > 1:
            out.append(_blank_literal(token))
            before = token[-1]
        elif token in "'\"":
            after = None
        elif token == "`":
            out.append(token)
            after = template(m.end())
            if after is None:
                out.pop()
        elif token == "/":
            end = regex_end(m.start())
            unsure = before in tuple(")}") or text[max(0, m.start() - 40):m.start()].rstrip().endswith(("++", "--")) \
                or JS_BEFORE_REGEX.search(text[max(0, m.start() - 40):m.start()].rstrip()) is not None
            if not end or not unsure and (before.isalnum() or before in tuple("_$]'\"`/")):
                out.append(token)
                before = "*" if end else "/"
            elif not unsure:
                out.append("/" + "\x01" * (end - m.start() - 2) + "/")
                after, before = end, "/"
            elif reads_apart(m.start() + 1, end - 1):
                after = None
            else:
                out.append(token)
                before = "*"
        elif token == "}" and templates and not templates[-1]:
            templates.pop()
            out.append(token)
            after = template(m.end())
            if after is None:
                out.pop()
        else:
            if templates:
                templates[-1] += 1 if token == "{" else -1
            out.append(token)
            before = token
        if after is None:
            at = m.start()
            break
        at = after
    out.append(text[at:])
    return "".join(out)


def py_code(text: str) -> str:
    """`js_code` for a Python heredoc: comments, line continuations and the text of its strings blanked (#588).

    The replacement fields of an f- or t-string are kept as code; one with a
    `{` the pattern doesn't close is kept whole.
    """
    out: list[str] = []
    at = 0
    while (m := PY_LITERAL.search(text, at)) is not None:
        token, literal = m.group(), m.group(2)
        out.append(text[at:m.start()])
        at = m.end()
        if literal is None:
            if token in "'\"":
                at = m.start()
                break
            out.append(" " * len(token))
            continue
        out.append(m.group(1))
        if not set(m.group(1).lower()) & {"f", "t"}:
            out.append(_blank_literal(literal))
            continue
        last = 0
        for field in PY_FIELD.finditer(literal):
            if field.group() == "{{":
                continue
            out.append(BLANKED.sub("\x01", literal[last:field.start()]) + field.group())
            last = field.end()
        rest = literal[last:]
        out.append(rest if "{" in rest.replace("{{", "") else BLANKED.sub("\x01", rest))
    out.append(text[at:])
    return "".join(out)


def _code_before(code: str, at: int) -> int:
    """Just past the last character before `at` that is no whitespace."""
    while at and code[at - 1].isspace():
        at -= 1
    return at


def _names_kind(names: str) -> str | None:
    """Which stream a list of plain names takes from `process` or `sys`: `any` where it isn't one, None for neither."""
    if PLAIN_NAMES.fullmatch(names) is None or re.search(r"\bdefault\b", names) or STDERR_NAME.search(names):
        return "any"
    return "stdout" if STDOUT_NAME.search(names) else None


def _destructured(code: str, at: int) -> str | None:
    """The names in `const {...} = ` right before `at`, or None where no such declaration stands there."""
    at = _code_before(code, at)
    if not code.endswith("=", 0, at):
        return None
    at = _code_before(code, at - 1)
    if not code.endswith("}", 0, at):
        return None
    start = code.rfind("{", 0, at)
    end = _code_before(code, max(start, 0))
    # Without the keyword it is an expression, whose value is the object
    # (`q = {env} = process`).
    if start < 0 or re.search(r"(?<![\w$.])(?:const|let|var)$", code[max(0, end - 6):end]) is None:
        return None
    return code[start + 1:at - 1]


def _js_aliases(text: str) -> list[tuple[int, str]]:
    code = js_code(text)
    out: list[tuple[int, str]] = []
    for m in JS_PROCESS.finditer(code):
        start, end = m.span()
        before = _code_before(code, start)
        if m.group(1) is None:
            if code.endswith(".", 0, before) and not code.endswith("...", 0, before) and re.search(
                    r"(?<![\w$.])(?:globalThis|global)\s*\??\.$", code[max(0, before - 40):before]) is None:
                continue  # another object's member
            if JS_PROCESS_BOUND.match(code, end) \
                    or JS_KEY.match(code, end) and code.endswith(("{", ","), 0, before):
                continue  # a call, a binding or an object's key
        member = JS_MEMBER.match(code, end)
        if member is not None:
            name = member.group(1) or member.group(3)
            if name == "stdout":
                exact = text[start:member.end()]
                if JS_STDOUT_REF.fullmatch(exact) is None or "\n" in exact:
                    out.append((start, "stdout"))  # else JS_STDOUT_REF reads it
            elif name == "stderr":
                if not STDERR_HARMLESS.match(code, member.end()):
                    out.append((start, "stderr"))
            continue
        if not re.match(r"\s*(?:\?\.\s*)?\[", code[end:end + 40]):
            words = code[max(0, before - 12):before]
            if re.search(r"(?<![\w$.])typeof$", words):
                continue
            if m.group(1) is not None and re.search(r"(?<![\w$.])process\s*=$", words):
                continue  # bound to its own name, which the guard reads
            names = _destructured(code, start)
            if names is not None:
                kind = _names_kind(names)
                if kind is not None:
                    out.append((start, kind))
                continue
        out.append((start, "any"))
    for m in JS_PROCESS_IMPORT.finditer(code):
        kind: str | None = "any"
        start = code.rfind("import", max(0, m.start() - 2000), m.start())
        if m.group(1) is not None and start >= 0:
            clause = code[start + len("import"):m.start()].strip()
            if JS_OWN_IMPORT.fullmatch(clause):
                kind = None
            elif clause.startswith("{") and clause.endswith("}"):
                kind = _names_kind(clause[1:-1])
        if kind is not None:
            out.append((m.start(), kind))
    return out


def _py_aliases(text: str) -> list[tuple[int, str]]:
    code = py_code(text)
    out: list[tuple[int, str]] = []
    imports = [m.span() for m in PY_IMPORTED.finditer(code)]
    starts = [start for start, _ in imports]
    for m in PY_SYS.finditer(code):
        start, end = m.span()
        i = bisect_right(starts, start) - 1
        if i >= 0 and start < imports[i][1]:
            if PY_RENAMED.match(code, end):
                out.append((start, "any"))
            continue
        before = _code_before(code, start)
        if code.endswith(".", 0, before) and not re.search(r"\bos\s*\.$", code[max(0, before - 12):before]):
            continue  # another object's attribute
        if PY_SYS_BOUND.match(code, end):
            continue  # a binding or keyword of that name, or `from sys import`
        member = PY_MEMBER.match(code, end)
        name = member.group(1) if member else None
        if member is None:
            wanted = PY_GETATTR.match(code, end)
            if wanted is not None and re.search(r"\bgetattr\s*\($", code[max(0, before - 12):before]):
                kind = _names_kind(wanted.group(2))
                if kind is not None:
                    out.append((start, kind))
                continue
            out.append((start, "any"))
        elif name in ("stdout", "__stdout__"):
            exact = text[start:member.end()]
            if PY_STDOUT_REF.fullmatch(exact) is None or "\n" in exact:
                out.append((start, "stdout"))  # else PY_STDOUT_REF reads it
        elif name in ("stderr", "__stderr__"):
            if not STDERR_HARMLESS.match(code, member.end()):
                out.append((start, "stderr"))
        elif name in ("__dict__", "__getattribute__"):
            out.append((start, "any"))
    for m in PY_SYS_IMPORT.finditer(code):
        kind = _names_kind(m.group(1).strip("()"))
        if kind is not None:
            out.append((m.start(), kind))
    return out + [(m.start(), "any") for m in PY_SYS_BY_NAME.finditer(code)]


@lru_cache(maxsize=256)
def stream_aliases(text: str, lang: str) -> tuple[tuple[int, str], ...]:
    """Where a Python or Node heredoc's text takes a standard stream, or the object it hangs off, under another name (#588).

    (offset, kind): `stdout` for that stream alone, `stderr` for a mention of
    `process.stderr` or `sys.stderr` (a print call may account for it), `any`
    for `process` or `sys` itself, from which either can be reached. The
    statement that makes the name is refused, not what is written through it:
    following a name through a program needs a parser.
    """
    return tuple(_py_aliases(text) if lang == "py" else _js_aliases(text))


# `name=(...)`, `name+=(...)`: an array literal, whose words are data.
ARRAY_LITERAL = re.compile(r"\b[A-Za-z_][A-Za-z0-9_]*\+?=\([^()]*\)")


def statements_of(text: str, backticks: bool = False) -> list[tuple[str, str, str]]:
    """(text, unquoted text, separator after it) for every statement-level segment.

    An array literal closed on the same line is blanked first, so `kw=(if fi)`
    neither splits a statement nor opens or closes a group.
    """
    bare = ARRAY_LITERAL.sub(lambda m: " " * len(m.group()), unquoted(text, backticks=backticks))
    out, start = [], 0
    for m in STATEMENT_SPLIT.finditer(bare):
        out.append((text[start:m.start()], bare[start:m.start()], m.group()))
        start = m.end()
    out.append((text[start:], bare[start:], ""))
    return out


def segment_role(bare: str) -> tuple[int, int]:
    """(groups opened, groups closed) by a statement-level segment: `{ for x` opens two."""
    words = bare.split()
    opens = closes = 0
    while words:
        if words[0] in ("then", "else", "elif", "do", "!"):
            words.pop(0)
        elif words[0] in OPENERS:
            opens += 1
            words.pop(0)
        elif words[0] == "function" and "{" in words[1:3]:
            opens += 1
            words = words[words.index("{", 1) + 1:]
        elif words[0] in CLOSERS and not opens:
            closes += 1
            words.pop(0)
        else:
            break
    return opens, closes


def piped_openers(bare: str, a: int, b: int) -> list[tuple[int, int]]:
    """(start, groups opened) of each stage of the pipeline `bare[a:b]` after its first that opens one (#581).

    `segment_role` reads a segment from its start, so `true | { cat` opens
    nothing there: the `{` stands after the pipe. Here every later stage is
    read by its own leading words (`true | { cat`, `true | while read x`).
    """
    out = []
    for m in PIPE.finditer(bare, a, b):
        start = m.end() + (bare[m.end():m.end() + 1] == "&")  # `|&`
        stop = PIPE.search(bare, start, b)
        opens, _ = segment_role(bare[start:stop.start() if stop else b])
        if opens:
            out.append((start, opens))
    return out


# What on a line sends a print's output where no pipe or redirect at its
# statement shows (`_logged_prints`): a coproc, spelled over continued lines
# too, or a function definition, whose name may hold braces (`g{a}()`,
# round 9).
HIDDEN_OUTPUT = re.compile(
    r"(?<![\w.-])c\s*o\s*p\s*r\s*o\s*c(?![\w.-])|(?<![\w.-])function\s|(?<![^\s;&|()<>])[^\s;&|()<>]+\s*\(\s*\)")


def command_start(pipes: list[int], a: int, at: int) -> int:
    """Where the command of a print at `at` starts in its pipeline from `a`: after the last pipe before it (#581).

    `pipes`: where each pipe of the pipeline ends, in order, read once per
    pipeline. The redirects and words before the print's own word are its
    command's too (`>&2 echo "$V"`, `> >(cat >&2) echo "$V"`).
    """
    i = bisect_right(pipes, at)
    return pipes[i - 1] if i else a


# Where a command ends on a line for `assignments`: at an operator, and at a
# backtick, whose substitution's text stands on the line.
COMMAND_SPLIT = re.compile(r"[;&|()`]")
# An ASSIGNMENT match that starts with a reserved word.
WORD_OPENER = re.compile(r"(?:then|do|else|elif|if|while|until|time|!|\{)\s")


def reserved_words(words: str, a: int, b: int) -> list[int]:
    """Where a reserved word stands in the command `words[a:b]`, as bash reads it: where a command may start (#566).

    `words` is a line's `unquoted(text, "x")`, the part read one without an
    operator. bash reads `then`, `do`, `{`, `!`, `time`, ... as themselves
    only before the command's first word -- after another one of them, a
    closer (`fi then`), a `[[ ... ]]`, the NAME of a `for NAME do`, a
    `function NAME` or a `coproc NAME {` too -- and as an argument
    after it (`echo then`, `time echo do`).
    """
    found: list[int] = []
    tokens = SHELL_WORD.finditer(words, a, b)
    ahead: list[re.Match] = []  # words read ahead and given back
    while (m := ahead.pop() if ahead else next(tokens, None)) is not None:
        word = m.group()
        if word in KEYWORDS or word in CLOSERS or word in ("time", "-p", "--"):
            found.append(m.start())
        elif word == "[[":
            while (m := next(tokens, None)) is not None and m.group() != "]]":
                pass
        elif word in ("for", "select"):
            next(tokens, None)
            m = next(tokens, None)
            if m is None or m.group() != "do":
                break
            ahead.append(m)
        elif word == "function":
            next(tokens, None)
        elif word == "coproc":
            name, then = next(tokens, None), next(tokens, None)
            ahead += [w for w in (then, name) if w is not None]
            if then is not None and (then.group() in OPENERS or then.group() == "[["):
                ahead.pop()  # `coproc NAME {`
        else:
            break
    return found


# Where a shell line splits into pipelines: `;`, `&&`, `||`, a background
# `&` (not the `&` of `|&`, `2>&1` or `&>`) and a subshell's `(` / `)`.
PIPELINE_SPLIT = re.compile(r";|&&|\|\||(?<![>&|])&(?![>&])|[()]")


def reaches_log(text: str, backticks: bool = False, tails: bool = True) -> bool:
    """A shell pipeline's stdout reaches the log: not redirected, piped into `tee` or `cat`, or out of its last command.

    What the last command of a pipeline writes to stdout reaches the log
    unless that command redirects it (#515): `echo x | sed "s/x/$V/"` prints
    sed's arguments, `echo "$V" | sed p` the value, `true | echo "$V"` the
    print at the end. Failing closed: what the commands after a print do
    with its text isn't read, so `echo "$V" | grep -q x` reads as a log print
    too. `tails=False` is the reading before #515, without that rule (nor
    #517's in `destination`).
    """
    dest = destination(text, backticks, tails)
    return dest == "log" or (dest == "pipe" and (
        pipes_to_log(text, backticks) or (tails and destination(last_command(text, backticks), backticks) == "log")))


NUMBERED_STDOUT = re.compile(r"(?<![0-9&<>$\w])0*1(<>|<&|>)")
# A closer the statement split ends at a `<` whose `&` it took for a
# background operator (`} > /dev/null 0<&0 >&2`): what follows is lost.
CUT_DUPLICATE = re.compile(r"(?<![<>&])\d*<\s*\Z")


def closer_streams(closer: str, backticks: bool = False, extended: bool = True) -> bool:
    """A group's closer sends the group's output to stderr or a standard stream: no enclosing group's file redirect takes it off the log (#581).

    `closer` is the closer's pipeline, from the closer on (`} >&2`, `) >&2 |
    grep q > f`, `done | cat >&2`). Its first stage sends it there,
    whatever the pipe after it does, where its last stdout redirect is no
    file (`} >&2`, `} > f >&2`, not `} >&2 > f`); or its pipeline reaches the
    log and names such a stream anywhere (`} | cat >&2`, `} | tee
    /dev/stderr`), failing closed.
    """
    if not SENT_ELSEWHERE.search(closer):
        return False
    # Any redirect of fd 1 is stdout's as `>` is (`} > /dev/null
    # 1>/dev/stderr`, bundle review round 13; `1<>`, `1<&2`, round 14),
    # which `destination` doesn't read as one. A closer the statement split
    # ends at a `<` (CUT_DUPLICATE) lost what followed: failing closed, a
    # stream (round 15).
    closer = NUMBERED_STDOUT.sub(lambda m: ">&" if m[1] == "<&" else ">", CUT_DUPLICATE.sub(" >&2", closer))
    pipe = PIPE.search(unquoted(closer, backticks=backticks))
    first = closer[:pipe.start()] if pipe else closer
    if to_std_stream(first) and destination(first, backticks, extended) != "file":
        return True
    return to_std_stream(closer) and reaches_log(closer, backticks, extended)


def pipes_into_compound(closer: str, backticks: bool = False) -> bool:
    """A group's closer pipes into a compound command whose end its statement doesn't reach (#581).

    `closer` is the text of the closer's statement only, up to the next `;`,
    `&&`, `||`, `&` or parenthesis: in `} | { : > h; cat; }` it is `} | {
    : > h`, whose last command reads as a file write although the group's
    `cat` prints to the log. What the compound does with the group's output
    isn't read: failing closed, the group's prints stay on the log -- as they
    do for a pipe that ends the statement (`} |` then `( cat )`).
    """
    pipes = list(PIPE.finditer(unquoted(code_of(closer), backticks=backticks)))
    # Any stage after the closer: the compound's own first statement may
    # hold a pipe (`} | { true | : > h`).
    for k, pipe in enumerate(pipes):
        stop = pipes[k + 1].start() if k + 1 < len(pipes) else len(closer)
        words = closer[pipe.end():stop].removeprefix("&").split()
        while words and words[0] in ("!", "time"):
            words = words[1:]
        if not words or words[0] in OPENERS or words[0].startswith(("{", "(")):
            return True
    return False


def last_command(text: str, backticks: bool = False) -> str:
    """The last command of a shell pipeline: the text after its last `|` (or `|&`).

    The last pipe of the line's code, not of its trailing comment (#517):
    `echo "$V" | sort # | grep q > f` ends in `sort`. The command keeps the
    comment, which `destination` reads as it reads one.
    """
    pipes = list(PIPE.finditer(unquoted(code_of(text), backticks=backticks)))
    return text[pipes[-1].end():].removeprefix("&") if pipes else text


@dataclass(frozen=True)
class PrintWord:
    """A print found by `print_words`, read like a SHELL_PRINT match: `group(1)`, `start(1)`, `end()`."""

    word: str
    begin: int
    stop: int

    def group(self, _: int = 0) -> str:
        return self.word

    def start(self, _: int = 0) -> int:
        return self.begin

    def end(self, _: int = 0) -> int:
        return self.stop


# A shell word in `unquoted(text, "x")`, where a quoted string, an escape and a
# `$(...)` are blanked with word characters, so `"echo"` and `e\cho` stay one word.
SHELL_WORD = re.compile(r"[^\s;&|()<>]+")
HERE_STRING = re.compile(r"<<<")
ASSIGNING_OPTION = re.compile(r"\s+-v\b")


def print_words(text: str, a: int = 0, b: int | None = None, assigning: bool = False) -> list[PrintWord]:
    """Every word of `text[a:b]` that runs `echo`, `printf` or a `cat <<<` here-string, failing closed (#513).

    Read word by word, not by command position, so a prefix doesn't hide one
    (`time`, `!`, `command`, `builtin`, `env X=1`, `sudo -u u`, `nohup`,
    `exec`, `eval`, `xargs`, `nice`, `timeout 5`): a word that, with its
    quotes and backslashes removed and its path cut off, is `echo` or
    `printf` (`/bin/echo`, `"echo"`, `'echo'`, `\\echo`, `e\\cho`) is read as
    a print from there -- an argument word `echo` too. A `printf -v` assigns
    and prints nothing (read with `assigning`). A `cat` word followed by `<<<` on the segment prints
    the here-string: read as an `echo` of the text after the `<<<`.
    """
    b = len(text) if b is None else b
    words, bare = _print_word_texts(text)
    out = []
    # The `<<<` found last, and where the search for it started: it answers for
    # every `cat` before it, and none found for one is none for the next (#564).
    here, read = None, a
    for w in SHELL_WORD.finditer(words, a, b):
        plain = re.sub(r"""\$(?=['"])""", "", text[w.start():w.end()])
        plain = re.sub(r"\\(.)", r"\1", plain).replace('"', "").replace("'", "")
        name = plain.rsplit("/", 1)[-1]
        if name == "printf" and not assigning and ASSIGNING_OPTION.match(text, w.end(), b):
            continue
        if name in ("echo", "printf"):
            out.append(PrintWord(name, w.start(), w.end()))
        elif name == "cat":
            if read == a or (here and here.start() < w.end()):
                here, read = HERE_STRING.search(bare, w.end(), b), w.end()
            if here:
                out.append(PrintWord("echo", w.start(), here.end()))
    return out


@lru_cache(maxsize=256)
def _print_word_texts(text: str) -> tuple[str, str]:
    """The two blanked texts `print_words` reads its words and its `<<<` in, read once per text (#553).

    `_logged_prints` asks `print_words` once per pipeline of a line, each
    time for a part of the same text: blanked anew per part, a line of N
    statements was read N times whole -- quadratic.
    """
    return (ARRAY_LITERAL.sub(lambda m: " " * len(m.group()), unquoted(text, "x")),
            ARRAY_LITERAL.sub(lambda m: " " * len(m.group()), unquoted(text)))


def process_substitutions(text: str) -> list[tuple[str, int, int]]:
    """(`<` or `>`, start, end) of the body of every `<(...)` / `>(...)` at the top of a shell line (#515).

    Not one in quotes, a backtick substitution or a `$(...)`, whose output
    is captured. An unclosed one runs to the end of the line. Each ends where
    `substitutions` ends it, at the `)` that closes it outside its quotes:
    `cat <(echo "a ) $V")` (#582).
    """
    return [(kind, start, end) for kind, start, end in substitutions(text) if kind in "<>"]


# The prints `logged_prints` and `substituted_log_prints` read, per text,
# for one outermost call of either (#520). Each reads the body of every
# substitution of a line through both -- `substituted_log_prints` directly
# and through `logged_prints`, `_logged_prints` a process substitution's
# once per backtick reading --, so without it every nesting level doubled
# the reading: `echo "$V" $($($(...` took time exponential in the number of
# `$(` or `<(` left open. Scoped to the outermost call -- in `audit_body`
# to all readings of the body, as none of their flags reaches the reading
# (#523) -- and keyed on the trusted file targets and directories
# `audit_body` sets for the body (`FILE_TARGETS`, `TRUSTED_DIRS`), which the
# reading depends on: nothing read for one body is reused for another.
PRINTS_MEMO: ContextVar[dict | None] = ContextVar("PRINTS_MEMO", default=None)


def _memoised(kind: str, text: str, heredoc: bool, read: Callable[[str, bool], list]) -> list:
    """`read(text, heredoc)`, read once per outermost call (see `PRINTS_MEMO`); a fresh list each time."""
    memo = PRINTS_MEMO.get()
    if memo is None:
        token = PRINTS_MEMO.set({})
        try:
            return _memoised(kind, text, heredoc, read)
        finally:
            PRINTS_MEMO.reset(token)
    key = (kind, text, heredoc, FILE_TARGETS.get(), TRUSTED_DIRS.get())
    if key not in memo:
        memo[key] = read(_depth_read_once(text, heredoc, memo.setdefault("within", set())), heredoc)
    return list(memo[key])


def _depth_read_once(text: str, heredoc: bool, within: set[str]) -> str:
    """`read_to_depth`, not measured again for a body of a text read so (#597).

    `within` holds those bodies: none nests too deep. Without it, a line of
    many substitutions would be measured once more at each of its levels.
    What is read is so a function of the text alone -- cut off in the text,
    not by the level a reading has reached --, and the memo's answer for a
    text the same wherever it stands.
    """
    if not may_nest_deep(text) or (not heredoc and text in within):
        return text
    read = read_to_depth(text, heredoc)
    within.update(read[a:b] for a, b in nested_spans(text, heredoc)[0])
    return read


def logged_prints(text: str) -> list[tuple[re.Match | PrintWord, int]]:
    """(match, end) of every `echo`/`printf` statement of a shell line whose output reaches the log (#513).

    Every print of the line counts, not only the first (`echo x > f; echo
    "$V"`), each read with its own pipeline's destination -- the line split
    at `;`, `&&`, `||`, `&`, `(` and `)` -- and with the redirect of every
    group, compound or subshell on the line that encloses it (`{ echo "$V";
    } > f` is a file's). Failing closed: a print whose enclosing group the
    line doesn't close is read by its own pipeline alone. A print is a
    SHELL_PRINT match or a `print_words` word -- after a prefix, by its
    path, quoted or a `cat <<<` (#513) --, each of a pipeline. `end` is where
    its statement ends (`match.start(1)` is where it starts). A print inside a
    process substitution counts too, read the same way within it (#515): in
    a `>(...)` its stdout is the line's, in a `<(...)` read by `cat` on a
    pipeline that reaches the log it is what cat prints (`cat <(echo "$V")`),
    the `cat` any word of the pipeline's stage (`cat_stages`, #566); a
    `<(...)` read by another command (`mapfile -t a < <(printf ...)`) is
    that command's input, not read -- but for every print in it where its
    body sends anything to stderr or a standard stream, as in a `$(...)`
    (`<(echo "$V" >&2)`, `<( { echo "$V"; } >&2)`, `captured_to_std_stream`,
    #585). A print cat prints is read with cat's stage and its redirects,
    in a group as on a pipeline whose last command writes a file (`{ cat
    <(echo "$V") >&2; } > f`, `cat >&2 <(...) | grep q > f`, #585).

    The line is read twice, failing closed (#515): with a backtick
    substitution's text as the line's own, as before, and with it blanked
    like a `$(...)` (`` echo `true | tee f` "$V" ``: its pipe is not the
    print's, `` echo `true > f` "$V" ``: nor its redirect). A print either
    reading finds is logged, to the later of its two ends.

    A print inside a `$(...)` or backtick substitution that sends its own
    stdout to stderr or a standard stream counts as well
    (`substituted_log_prints`, #515).
    """
    return _memoised("log", text, False, _read_logged_prints)


def _read_logged_prints(text: str, heredoc: bool) -> list[tuple[re.Match | PrintWord, int]]:
    """`logged_prints` itself, read through `_memoised` (`heredoc` is unused)."""
    merged: dict[int, tuple[re.Match | PrintWord, int]] = {}
    for backticks in (False, True):
        for m, end in _logged_prints(text, backticks):
            if m.start(1) not in merged or merged[m.start(1)][1] < end:
                merged[m.start(1)] = (m, end)
    for m, end in substituted_log_prints(text):
        merged.setdefault(m.start(1), (m, end))
    return [merged[i] for i in sorted(merged)]


def substitutions(text: str, heredoc: bool = False) -> list[tuple[str, int, int]]:
    """(kind, start, end) of the body of every outermost substitution of a shell line (#515).

    `kind` is `$` for a `$(...)` (a `$((...))` too, failing closed), a
    backtick for a backtick substitution -- both inside double quotes as
    well -- and `<` or `>` for a process substitution outside quotes. Not one
    in single quotes, but on a line of an unquoted heredoc (`heredoc`),
    where a quote outside a substitution is a literal character. An unclosed
    one runs to the end of the line.
    """
    out = []
    i, quote = 0, None
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote == "'":
            quote = None if c == "'" else quote
        elif text.startswith("$(", i) or (quote is None and text.startswith(("<(", ">("), i)):
            stop = _skip_balanced(text, i + 2, "(", ")")
            closed = text[stop - 1:stop] == ")" and stop > i + 2
            out.append((c if c in "<>" else "$", i + 2, stop - 1 if closed else stop))
            i = stop
            continue
        elif c == "`":
            stop = _backtick_end(text, i)
            closed = text[stop - 1:stop] == "`" and stop - 1 > i
            out.append(("`", i + 1, stop - 1 if closed else stop))
            i = stop
            continue
        elif quote == '"':
            quote = None if c == '"' else quote
        elif c in "'\"" and not heredoc:
            quote = c
        i += 1
    return out


BACKTICK_ESCAPE = re.compile(r"\\([$`\\])")


def backtick_unescaped(text: str) -> str:
    """Text of a backtick substitution as bash reads its command: `\\$`, `\\`` and `\\\\` stand for the character (#582)."""
    return BACKTICK_ESCAPE.sub(r"\1", text)


def backtick_bodies(text: str, offset: int = 0) -> list[tuple[int, int]]:
    """(start, end) of the body of every backtick substitution of a shell line, nested ones included (#582)."""
    out = []
    stack = [("", read_to_depth(text), offset)]
    while stack:
        kind, part, at = stack.pop()
        if kind == "`":
            out.append((at, at + len(part)))
        if "`" in part:
            stack += [(inner, part[start:stop], at + start) for inner, start, stop in reversed(substitutions(part))]
    return out


@dataclass
class DeepCuts:
    """What the readings of a body were not given, as it nests too deep: each such line is refused (#597).

    Whoever takes text out of what a reader sees notes it here, there and
    then: `cut_deep` on a unit's line, `read_to_depth` and `shell_refs` on a
    text a reader put together itself (lines joined, an `eval`'s code).
    `audit_body` reports what is noted. Nothing reads the text a second time
    to tell whether it was cut, so no two readings can disagree on it.
    """

    lines: set[int] = field(default_factory=set)
    texts: list[str] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.lines or self.texts)

    def reported(self, lines: list[str]) -> list[int]:
        """The lines to refuse: those cut, and for each text the lines that hold it, else the one with the most openers."""
        out = set(self.lines)
        bare = [line.replace("\\", "") for line in lines] if self.texts else []
        for text in dict.fromkeys(self.texts):
            held = [i for i, line in enumerate(bare) if text.replace("\\", "") in line]
            out.update(held or [max(range(len(bare)), key=lambda i: sum(bare[i].count(c) for c in ("(", "`", "${")))])
        return sorted(out)


# Where the cuts of the body being audited are noted.
DEEP_CUTS: ContextVar[DeepCuts | None] = ContextVar("DEEP_CUTS", default=None)


def noted_cut(text: str, read: str, line: int | None = None) -> str:
    """`read`, what is read of `text` -- a unit's, on body line `line`, or a reader's own --, noted where it is less (#597)."""
    if read != text and (cuts := DEEP_CUTS.get()) is not None:
        if line is None:
            cuts.texts.append(text)
        else:
            cuts.lines.add(line)
    return read


def may_nest_deep(text: str) -> bool:
    """The text holds enough openers to nest more than SUBSTITUTION_DEPTH deep: told by counting them (#597)."""
    return text.count("(") + text.count("`") > SUBSTITUTION_DEPTH


Spans = tuple[tuple[int, int], ...]


@lru_cache(maxsize=16)
def nested_spans(text: str, heredoc: bool = False) -> tuple[Spans, Spans]:
    """(start, end) of the body of every substitution at most SUBSTITUTION_DEPTH deep, and of each one level deeper (#597).

    The second are the ones the guard doesn't read: where there is one, the
    text nests too deep.
    """
    spans: list[tuple[int, int]] = []
    level = [(0, len(text))]
    for depth in range(SUBSTITUTION_DEPTH + 1):
        level = [(a + start, a + stop) for a, b in level
                 for _, start, stop in substitutions(text[a:b], heredoc and not depth)]
        if not level:
            break
        if depth < SUBSTITUTION_DEPTH:
            spans += level
    return tuple(spans), tuple(level)


def without(text: str, spans: Spans, fill: str = "") -> str:
    """The text with each of `spans` taken out, or blanked with `fill`."""
    out, at = [], 0
    for a, b in spans:
        out += [text[at:a], fill * (b - a)]
        at = b
    return "".join(out) + text[at:]


def deep_modifiers(text: str, heredoc: bool = False) -> Spans:
    """(start, end) of what follows the name in each `${...}` nested one deeper than EXPANSION_DEPTH, as `shell_refs` reads the text (#597).

    Each level is read as `_shell_refs` reads it (`expansions`), so an
    escaped or a single-quoted `${` counts as little as it does there. The
    ends are shared by all levels: the text is read once.
    """
    for pattern in (ENV_FILE, SUMMARY_FILE):  # not read there either; every offset stays
        text = pattern.sub(lambda m: " " * len(m.group()), text)
    ends: dict[int, int | None] = {}
    out = []
    levels = [expansions(text, SHELL_MASKED, heredoc, 0, len(text), ends)]
    while levels:
        m, end, literal = next(levels[-1], (None, 0, False))
        if m is None:
            levels.pop()
        elif m.re is SHELL_REF and m.group(2):
            if len(levels) > EXPANSION_DEPTH:
                out.append((m.start(3), end - 1))
            else:
                levels.append(expansions(text, SHELL_MASKED, literal, m.start(3), end - 1, ends))
    return tuple(out)


def cut_deep(text: str, line: int, heredoc: bool = False) -> str:
    """The text of the shell unit on body line `line`, without the bodies of substitutions and `${...}` nested too deep (#597).

    The line is refused where that is less than the text (`DeepCuts`).
    """
    if not heredoc and is_comment(text):
        return text
    read = text
    if may_nest_deep(read):
        read = without(read, nested_spans(read, heredoc)[1])
    if read.count("${") > EXPANSION_DEPTH:
        read = without(read, deep_modifiers(read, heredoc))
    return noted_cut(text, read, line)


def read_to_depth(text: str, heredoc: bool = False) -> str:
    """A text as its reader reads it: the bodies of substitutions nested too deep blanked, every offset as before (#597)."""
    if not may_nest_deep(text):
        return text
    return noted_cut(text, without(text, nested_spans(text, heredoc)[1], " "))


def substitution_bodies(text: str, heredoc: bool = False, kinds: str = "$`<>") -> list[str]:
    """The body of every substitution of a shell line of `kinds`, nested ones included, outermost first (#515)."""
    out = []
    stack: list[tuple[str | None, str]] = [(None, read_to_depth(text, heredoc))]
    while stack:
        kind, part = stack.pop()
        if kind is not None and kind in kinds:
            out.append(part)
        stack += [(inner, part[start:stop])
                  for inner, start, stop in reversed(substitutions(part, heredoc and kind is None))]
    return out


def summary_substitutions(text: str, heredoc: bool = False) -> list[str]:
    """The body of every substitution of a shell line that writes the step summary itself (#515).

    `x=$(echo "$V" >> "$GITHUB_STEP_SUMMARY")`, `` `... | tee -a
    "$GITHUB_STEP_SUMMARY"` ``, `cat <(echo "$V" >> ...)`: the line's own
    reading blanks a substitution, so its body is read as a line of its
    own. A `>(tee ...)` the line's output feeds is the line's write, read
    with it; only what follows the `tee` in it is the body's.
    """
    out = []
    stack: list[tuple[str | None, str]] = [(None, read_to_depth(text, heredoc))]
    while stack:
        kind, part = stack.pop()
        if kind is not None:
            own = re.sub(r"^\s*tee\b[^;&|]*", " ", part) if kind == ">" else part
            if writes_summary(own):
                out.append(own)
        stack += [(inner, part[start:stop])
                  for inner, start, stop in reversed(substitutions(part, heredoc and kind is None))]
    return out


def substituted_log_prints(text: str, heredoc: bool = False) -> list[tuple[PrintWord, int]]:
    """(print, end) of every print inside a `$(...)` or backtick substitution whose text reaches the log (#515).

    A command substitution captures stdout only: a print in one that sends
    its own stdout to stderr, another descriptor or a standard stream
    (`x=$(echo "$V" >&2)`, ``x=`printf '%s' "$V" > /dev/stderr` ``) prints
    to the log. Failing closed, every print the body reads as reaching its
    stdout counts where the body sends anything there (`to_std_stream`,
    anywhere in it: `x=$(echo "$V"; true >&2)`), and so does one found that
    way in a substitution nested in it. Offsets are the line's.
    """
    return _memoised("substituted", text, heredoc, _read_substituted_log_prints)


def captured_to_std_stream(body: str) -> bool:
    """A substitution's body whose stdout is captured sends anything to stderr or a standard stream (#515, #585).

    `to_std_stream` anywhere in it, or in a process substitution nested in
    it (`x=$(cat <(echo "$V" >&2))`, `x=$(cat <( { echo "$V"; } >&2))`,
    #585): the line's own reading blanks a `<(...)` or `>(...)`, whose
    print to stderr reaches the log all the same. Failing closed, as for
    the body itself: every print the body reads as reaching its stdout
    counts then.
    """
    return to_std_stream(body) or bool(_memoised("nested-std", body, False, _read_nested_std_stream))


def _read_nested_std_stream(text: str, heredoc: bool) -> list[bool]:
    """[True] where a process substitution nested anywhere in `text` sends anything to stderr or a standard stream.

    Read once per body through `_memoised`, each level from its own
    `substitutions`: a line of N nested `<(` stays quadratic, as reading
    each level's prints does, not cubic.
    """
    for kind, start, stop in substitutions(text):
        body = text[start:stop]
        if kind in "<>" and to_std_stream(body) or _memoised("nested-std", body, False, _read_nested_std_stream):
            return [True]
    return []


def processed_log_prints(text: str) -> list[int]:
    """Offsets of the prints a `$(...)` or backtick substitution inside a process substitution of `text` sends to stderr (#585).

    At any depth of `<(...)` and `>(...)` (`cat <(x=$(echo "$V" >&2))`,
    `cat <(cat <(x=$( { echo "$V"; } >&2)))`): `substituted_log_prints`
    reads the substitutions of a line, not those inside its process
    substitutions. Offsets are the text's.
    """
    return _memoised("processed", text, False, _read_processed_log_prints)


def _read_processed_log_prints(text: str, heredoc: bool) -> list[int]:
    """`processed_log_prints` itself, read through `_memoised`."""
    out: set[int] = set()
    for kind, start, stop in substitutions(text):
        if kind in "<>":
            body = text[start:stop]
            out.update(start + m.start(1) for m, _ in substituted_log_prints(body))
            out.update(start + at for at in processed_log_prints(body))
    return sorted(out)


def _read_substituted_log_prints(text: str, heredoc: bool) -> list[tuple[PrintWord, int]]:
    """`substituted_log_prints` itself, read through `_memoised`."""
    out: dict[int, tuple[PrintWord, int]] = {}
    for kind, start, stop in substitutions(text, heredoc):
        if kind not in "$`":
            continue
        body = text[start:stop]
        stderr = captured_to_std_stream(body)
        # A print a substitution in the body sends to stderr: one directly in
        # it, or one in a process substitution of it, at any depth (`y=$(cat
        # <(x=$(echo "$V" >&2)))`, review of #585).
        deeper = {m.start(1) for m, _ in substituted_log_prints(body)} | set(processed_log_prints(body))
        for m, end in logged_prints(body):
            if stderr or m.start(1) in deeper:
                out.setdefault(start + m.start(1), (PrintWord(m.group(1), start + m.start(1), start + m.end()),
                                                    start + end))
    return [out[i] for i in sorted(out)]


def statement_ends(text: str, bare: str, a: int, b: int) -> list[int]:
    """Where a `then` or `do` in the pipeline `bare[a:b]` is a reserved word, which ends a print before it (#566)."""
    words = _print_word_texts(text)[0]
    out, start = [], a
    for stop in [*(m.start() for m in PIPE.finditer(bare, a, b)), b]:
        out += [at for at in reserved_words(words, start, stop) if STATEMENT_END.match(words, at)]
        start = stop
    return out


def cat_stages(text: str, bare: str, a: int, b: int) -> list[tuple[int, bool]]:
    """(start, holds a `cat` word) for every stage of the pipeline `bare[a:b]` of a line (#566).

    Any word of the stage counts, its quotes, backslashes and path removed,
    as `print_words` reads an `echo`: an assignment, a redirect, a keyword or
    a prefix (`command`, `env -i`, `sudo -u u`) may stand before the command
    word, and telling it from a prefix's argument needs each prefix's
    options. Read on the text with its quoted parts blank as well, where a
    word is what stands outside them (`cat"$x"`).
    """
    filled = _print_word_texts(text)[0]
    out, start = [], a
    for stop in [*(m.start() for m in PIPE.finditer(bare, a, b)), b]:
        words = [*(dequoted(text[w.start():w.end()]) for w in SHELL_WORD.finditer(filled, start, stop)),
                 *(w.group() for w in SHELL_WORD.finditer(bare, start, stop))]
        out.append((start, any(word.rsplit("/", 1)[-1] == "cat" for word in words)))
        start = stop
    return out


class NextMatch:
    """The first match of a pattern in `text[:stop]` from an index on, kept for the indexes it answers as well (#574).

    Searched once per print, a line of N prints with none was walked to its
    end N times.
    """

    def __init__(self, pattern: re.Pattern, text: str, stop: int):
        self.pattern, self.text, self.stop = pattern, text, stop
        self.read: int | None = None  # where the last search started
        self.found: re.Match | None = None

    def after(self, i: int) -> re.Match | None:
        if self.read is None or i < self.read or (self.found is not None and self.found.start() < i):
            self.read, self.found = i, self.pattern.search(self.text, i, self.stop)
        return self.found


def _logged_prints(text: str, backticks: bool, extended: bool = True) -> list[tuple[re.Match | PrintWord, int]]:
    """`logged_prints` for one reading of a backtick substitution (see `unquoted`).

    `extended=False` is the reading before #515: no pipeline's last command
    and no process substitution is read.
    """
    bare = ARRAY_LITERAL.sub(lambda m: " " * len(m.group()), unquoted(text, backticks=backticks))
    pieces, start = [], 0
    for m in PIPELINE_SPLIT.finditer(bare):
        pieces.append((start, m.start(), m.group()))
        start = m.end()
    pieces.append((start, len(bare), ""))
    prints: list[re.Match | PrintWord] = list(SHELL_PRINT.finditer(bare))
    # Read once per line, and each piece takes its own share by position
    # (#553): read or filtered whole once per piece, a line of N statements
    # took time quadratic in N. Both lists are in the order of their starts
    # -- matches of one scan, and the outermost process substitutions.
    print_starts = [p.start(1) for p in prints]
    processes = process_substitutions(text) if extended else []
    process_starts = [start for _, start, _ in processes]
    logged: dict[int, tuple[re.Match | PrintWord, int]] = {}
    top: list[int] = []
    stack: list[tuple[bool, list[int]]] = []  # (a subshell's `(`, the logged prints inside)

    # Where the line sends output elsewhere at all: a print with none of it up
    # to its end isn't read for it, so many prints in one statement aren't each
    # read to the statement's end (#574).
    sent = [m.start() for m in REDIRECTED.finditer(text)]

    def sends(start: int, stop: int) -> bool:
        i = bisect_left(sent, start)
        return i < len(sent) and sent[i] < stop

    # Where each logged print's command starts: its redirects before the
    # print word are its own (`{ >&2 echo "$V"; } > f`, #581). A print in a
    # `<(...)` that a `cat` prints is sent by that cat's redirect as well,
    # read from cat's stage to its pipeline's end (`{ cat <(echo "$V") >&2;
    # } > f`, #585).
    commands: dict[int, int] = {}
    readers: dict[int, tuple[int, int]] = {}  # print: (start, end) of the cat that prints it

    # The files a tee or dd of the line writes that the guard can't read,
    # read once for the line: `to_std_stream` on many prints' statements
    # would read each to its end (bundle review, round 3). A file counts for
    # a print where it stands between the print's command and its end.
    unread_files: list[int] | None = None

    def sends_to_std_stream(start: int, stop: int) -> bool:
        """`to_std_stream(text[start:stop])`."""
        nonlocal unread_files
        if sends(start, stop) and redirects_to_std_stream(text[start:stop]):
            return True
        if unread_files is None:
            unread_files = [at for at, word in placed_targets(text) if unread_target(word)]
        i = bisect_left(unread_files, start)
        return i < len(unread_files) and unread_files[i] < stop
    # Prints a group's closer sent to stderr or a standard stream: no
    # enclosing group's file redirect takes them off the log again (`{ {
    # echo "$V"; } >&2; } > f`, #581).
    streamed: set[int] = set()

    # The lists of the groups opened after a pipe (`true | { ...`, #581),
    # by identity: a later stage after such a group's closer (`} | dd
    # of=/dev/stderr`) isn't read for where it sends its input -- the group's
    # prints stay on the log, as they did before #581 read such a group.
    # The prints such a group held, wherever they move when it closes: an
    # enclosing group's closer that pipes on keeps them on the log too (`{
    # true | { echo "$V"; }; } | dd of=/dev/stderr`, tenth review).
    piped_groups: set[int] = set()
    piped_prints: set[int] = set()
    # The line's pipes, read once: a print piped on in such a group is one
    # with a pipe between it and its statement's end.
    line_pipes = [p.start() for p in PIPE.finditer(bare)]
    # A coprocess's stdout is a pipe no `|` shows (`coproc echo "$V"; cat
    # <&"${COPROC[0]}" >&2`, round 6), and a function defined on the line
    # prints where it is called (`g() { echo "$V"; }; g >&2`, round 7): on a
    # line that starts one or defines one, every print of such a group stays
    # on the log -- `coproc` also as the line joiner leaves a word continued
    # over lines (`co proc`).
    coprocess = HIDDEN_OUTPUT.search(bare) is not None

    def piped_on(start: int, stop: int) -> bool:
        i = bisect_left(line_pipes, start)
        return i < len(line_pipes) and line_pipes[i] < stop

    def close(ids: list[int], closer: str) -> None:
        if id(ids) in piped_groups:
            piped_prints.update(ids)
        if closer_streams(closer, backticks, extended):
            streamed.update(ids)
        # Inside a group or compound opened after a pipe, a closer that pipes
        # on keeps the prints on the log (`true | { { echo "$V"; } | cp
        # /dev/stdin "$f"; } > g`), as a print piped on itself does (bundle
        # review).
        if piped_groups and (id(ids) in piped_groups or any(id(held) in piped_groups for _, held in stack)) \
                and PIPE.search(unquoted(closer, backticks=backticks)):
            streamed.update(ids)
        holder = stack[-1][1] if stack else top
        if reaches_log(closer, backticks, extended) or pipes_into_compound(closer, backticks):
            holder.extend(ids)
            return
        if piped_prints.intersection(ids) and PIPE.search(unquoted(code_of(closer), backticks=backticks)):
            holder.extend(i for i in ids if i in piped_prints)
            ids = [i for i in ids if i not in piped_prints]
        for i in ids:
            # A print that sends its own stdout to stderr or a standard stream
            # stays a log print: the group's file redirect doesn't reach it
            # (`{ echo "$V" >&2; } > f`, #515) -- nor one whose command sends
            # it there before the print word (`{ >&2 echo "$V"; } > f`, #581).
            # A print a `cat` prints from a `<(...)` stays one by its own
            # statement's redirect or by cat's (#585).
            if i in streamed or i in logged and (sends_to_std_stream(commands.get(i, i), logged[i][1]) or (
                    i in readers and sends_to_std_stream(*readers[i]))):
                holder.append(i)
            else:
                logged.pop(i, None)

    carried: list[int] = []
    fed: set[int] | None = None  # the inputs that feed a closer, read once (#517)
    fed_logs = False
    for n, (a, b, sep) in enumerate(pieces):
        opens, closes = segment_role(bare[a:b])
        cats: list[tuple[int, bool]] | None = None  # read once per pipeline, where one is asked for
        ends: list[int] | None = None
        reach = a
        # (where, print) of every print the pipeline holds or passes on: a
        # subshell closed just before it (`( echo "$V" ) | { cat`) and a
        # group it closes, with the prints that fed them.
        here: list[tuple[int, int]] = [(a, i) for i in carried]
        carried = []
        for c in range(closes):
            if not stack or stack[-1][0]:
                break  # opened on an earlier line, or not a group the line opened
            # Only the last closer of `} }` carries the segment's redirect.
            ids = stack.pop()[1]
            close(ids, text[a:b] if c == closes - 1 else "")
            here += [(a, i) for i in ids]
        stack += [(False, []) for _ in range(opens)]
        # A group opened in a later stage of the pipeline (`true | { cat`,
        # #581) holds the prints after its opener, not those before it,
        # which feed it.
        depth, piped = len(stack), piped_openers(bare, a, b)
        if piped:
            opened = [(False, []) for _, count in piped for _ in range(count)]
            piped_groups.update(id(ids) for _, ids in opened)
            stack += opened
            starts = list(accumulate(count for _, count in piped))
            stages = [start for start, _ in piped]  # built once per pipeline, not per print

        def held_depth(at: int) -> int:
            """How many groups of the stack hold a print at `at` of this pipeline."""
            n = depth
            if piped:
                i = bisect_right(stages, at)
                n += starts[i - 1] if i else 0
            return n

        def holder(at: int) -> list[int]:
            """The list of the group that holds a print at `at` of this pipeline."""
            n = held_depth(at)
            return stack[n - 1][1] if n else top

        logs = reaches_log(text[a:b], backticks, extended)
        # Logged only by its last command (#515): a print that sends its own
        # stdout into a file before the next pipe doesn't feed it.
        by_tail = logs and destination(text[a:b], backticks, extended) == "pipe" \
            and not pipes_to_log(text[a:b], backticks)
        if logs or (extended and PIPE.search(bare, a, b)):
            # Every print word of the pipeline, each to its statement's end:
            # one after a prefix, by its path or quoted too (`print_words`).
            own = prints[bisect_left(print_starts, a):bisect_left(print_starts, b)]
            found = {p.start(1): p for p in [*print_words(text, a, b), *own] if a <= p.start(1) < b}
            pipes, statement_end = NextMatch(PIPE, bare, b), NextMatch(STATEMENT_END, bare, b)
            pipe_ends = [p.end() for p in PIPE.finditer(bare, a, b)]
            for at in sorted(found):
                m = found[at]
                commands[at] = command_start(pipe_ends, a, at)
                if not logs:
                    # A pipeline whose last command writes a file: a print in
                    # a stage before it that sends its own stdout to stderr,
                    # another descriptor or a standard stream prints to the
                    # log all the same (`echo "$V" >&2 | grep q > f`, `|&`
                    # too, #517), as one in a group does.
                    pipe = pipes.after(m.end())
                    if pipe is None or not sends_to_std_stream(commands[at], pipe.start()):
                        continue
                elif by_tail:
                    pipe = pipes.after(m.end())
                    stop = pipe.start() if pipe else b
                    if sends(at, stop) and destination(text[at:stop], backticks, extended) == "file":
                        continue
                # A `then` or `do` ends the statement only as a reserved word
                # (#566). What a print before it already runs on over keeps
                # the first one: no text is taken twice for it. So does the
                # reading before #515.
                end = statement_end.after(m.end())
                if end and extended and at >= reach:
                    if ends is None:
                        ends = statement_ends(text, bare, a, b)
                    i = bisect_left(ends, m.end())
                    stop = ends[i] if i < len(ends) else b
                else:
                    stop = end.start() if end else b
                reach = max(reach, stop)
                logged[at] = (m, stop)
                holder(at).append(at)
                # In a group or compound opened after a pipe (`true | {
                # ...`), a print piped on into any command (`| cp /dev/stdin
                # "$f"`, `| sh -c 'cat >&2'`, `| cat`, whatever the search
                # path makes of it) stays on the log, as every print of such
                # a group did before #581 read it (bundle review B1).
                if piped_groups and any(id(stack[k][1]) in piped_groups for k in range(held_depth(at))) \
                        and (coprocess or piped_on(m.end(), stop)):
                    streamed.add(at)
                here.append((at, at))
        for kind, start, stop in processes[bisect_left(process_starts, a):bisect_left(process_starts, b)]:
            read = True
            reader: int | None = None  # where the `cat` that prints a `<(...)` starts its stage
            if kind == "<":
                read = False
                if cats is None:
                    cats = cat_stages(text, bare, a, b)
                stage = bisect_right(cats, start, key=lambda stage: stage[0]) - 1
                if cats[stage][1]:
                    reader = cats[stage][0]
                    # On a pipeline whose last command writes a file, what
                    # the cat prints reaches the log where its own stage
                    # sends its stdout to stderr or a standard stream (`cat
                    # >&2 <(echo "$V") | grep q > f`, #585), as a print's
                    # does (#517).
                    # Only before a pipe: on the last stage, cat's redirects
                    # in their order are the pipeline's (`cat >&2 <(...) >
                    # f`, as `echo "$V" >&2 > f`).
                    read = logs or stage + 1 < len(cats) and sends_to_std_stream(reader, cats[stage + 1][0])
                # Fed to a group on its closer whose commands print to stderr
                # or a standard stream, whatever the closer's redirect (`{
                # cat >&2; } < <(echo "$V") > f`, #517).
                if fed is None:
                    # Read once per line: the inputs that feed a closer, and
                    # whether a statement before the last of them prints to
                    # stderr or a standard stream (failing closed).
                    fed = set(closer_fed(text))
                    fed_logs = bool(fed) and any(to_std_stream(code_of(head)) for head in fed_heads(text, fed))
                read = read or (start - 2 in fed and fed_logs)
            # Its own prints, read as on a line of their own and placed back;
            # in a `<(...)` nothing reads to the log, only those that send
            # their own stdout to stderr or a standard stream -- read as in a
            # `$(...)`, whose stdout is captured as well: every print of the
            # body where it sends anything there (`captured_to_std_stream`,
            # `true <( { echo "$V"; } >&2)`, #585) -- and, as before, one
            # whose own statement sends it there (`<(x=$(echo "$V" >&2))`).
            body = text[start:stop]
            captured = None
            pipes_on = None  # the body pipes a print into an unread command: read once per body
            to_stderr: set[int] | None = None
            for m, end in logged_prints(body):
                if captured is None:
                    captured = captured_to_std_stream(body)
                    # Prints a substitution in the body sends to stderr
                    # (`<(x=$( { echo "$V"; } >&2))`, review of #585).
                    to_stderr = {p.start(1) for p, _ in substituted_log_prints(body)} | set(processed_log_prints(body))
                if m.start(1) in to_stderr:
                    streamed.add(start + m.start(1))
                elif not read and not captured and not sends_to_std_stream(start + m.start(1), start + end):
                    continue
                at = start + m.start(1)
                if at not in logged:
                    logged[at] = (PrintWord(m.group(1), at, start + m.end()), start + end)
                    holder(start).append(at)
                    here.append((start, at))
                    # In a compound opened after a pipe, its statement piped on
                    # (`true | { cat <(echo "$V") | cp /dev/stdin "$f"; } >
                    # g`, bundle review), and so does one where the body itself
                    # pipes on (`<(echo "$V" | sh -c 'cat >&2')`, round 2).
                    if piped_groups and any(id(stack[k][1]) in piped_groups for k in range(held_depth(start))) \
                            and (coprocess or piped_on(stop, b)
                                 or (pipes_on := PIPE.search(unquoted(body)) is not None
                                     if pipes_on is None else pipes_on)):
                        streamed.add(at)
                    if read and reader is not None:
                        readers[at] = (reader, b)
                if captured:
                    # Sent to stderr in the body, failing closed for every
                    # print of it: no group's redirect around the line's
                    # statement takes it off the log (`{ mapfile -t a < <( {
                    # echo "$V"; } >&2); } > f`, review of #585).
                    streamed.add(at)
        # A group opened after a pipe is fed by every print of the stages
        # before its own: where its closer sends its output to stderr or a
        # standard stream, so does it theirs (#581).
        if piped:
            # A print that feeds a group opened after a pipe -- in a stage
            # before the last that opens one, or in a group or subshell
            # closed there -- is held by the group around them, but what the
            # fed group does with it (its closer's redirect, a `cat >&2`
            # among its statements) isn't read: it stays on the log, failing
            # closed (`{ echo "$V" | { true; cat >&2; }; } > f`, #581).
            streamed.update(i for at, i in here if at < piped[-1][0])
        if sep == "(":
            stack.append((True, []))
            if PIPE.search(bare, a, b) and re.search(r"\|&?\s*$", bare[a:b]):
                streamed.update(i for _, i in here)  # `echo "$V" | ( cat ) >&2`
        elif sep == ")" and stack and stack[-1][0]:
            after = pieces[n + 1] if n + 1 < len(pieces) else (b, b, "")
            ids = stack.pop()[1]
            carried = list(ids)
            close(ids, text[after[0]:after[1]])
    return [logged[i] for i in sorted(logged)]


class LineRest:
    """What follows each statement of shell unit k, searched in one pass over the line (#564).

    Read per closer, the rest of the line was copied and searched once for
    each of them. `search` is asked in the order of the statements: a match
    found for one answers for every later one it still stands behind, and
    the next search goes on from there. A statement's separator holds no
    word character, so a pattern reads the rest in place as it would a copy.
    """

    def __init__(self, units: list[Logical], k: int, segments: list[tuple[str, str, str]]):
        self.units, self.k, self.text = units, k, units[k].text
        # Where the text after statement i starts.
        self.starts = list(accumulate(len(text) + len(separator) for text, _, separator in segments))
        self.end = len(self.text.rstrip())
        # The last statement with a word of its own.
        self.last = max((i for i, (_, bare, _) in enumerate(segments) if bare.strip()), default=-1)
        self.found: dict[re.Pattern, int] = {}  # where the match found last starts; behind the line: none is left

    def search(self, pattern: re.Pattern, i: int) -> bool:
        """`pattern` matches after statement i, on this line or -- where nothing follows -- on the next shell line."""
        at = self.starts[i]
        if at >= self.end:
            following = (self.units[j] for j in range(self.k + 1, len(self.units)))
            return pattern.search(next((u.text for u in following if u.lang == "sh" and u.text.strip()), "")) is not None
        if self.found.get(pattern, -1) < at:
            m = pattern.search(self.text, at)
            self.found[pattern] = m.start() if m else len(self.text)
        return self.found[pattern] < len(self.text)


class LineSpans:
    """Runs of lines, marked on a difference array: nested groups cover each line once, not once per group (#564)."""

    def __init__(self, units: list[Logical]):
        self.units = units
        self.cover = [0] * (len(units) + 1)

    def add(self, first: int, last: int) -> None:
        if first <= last:
            self.cover[first] += 1
            self.cover[last + 1] -= 1

    def shell_lines(self) -> set[int]:
        return {m for m, (unit, covered) in enumerate(zip(self.units, accumulate(self.cover)))
                if covered and unit.lang == "sh"}


def segment_dest(segments: list[tuple[str, str, str]], i: int, rest: LineRest) -> str:
    """Where the closer segment i of a line sends its group's output."""
    text = segments[i][0]
    if SUMMARY_FILE.search(text) or SUMMARY_TEE.search(text):
        return "summary"
    if ENV_FILE.search(text):
        return "envfile"
    if segments[i][2] == "|":
        # A pipeline: where its tee writes, on this line or -- after a
        # trailing `|` -- on the next shell line.
        if rest.search(SUMMARY_TEE, i):
            return "summary"
        if rest.search(ENV_FILE, i):
            return "envfile"
        return "pipe"
    if STDOUT_ELSEWHERE.search(segments[i][1]):
        return "file"
    return "log"


def closer_pipelines(text: str, segments: list[tuple[str, str, str]]):
    """The pipeline of a shell line's code from the start of its segment i on, i given (`statements_of`'s segments, #581)."""
    code = len(code_of(text))
    bare = unquoted(text)
    starts = [0, *accumulate(len(t) + len(separator) for t, _, separator in segments)]

    def pipeline(i: int) -> str:
        start = min(starts[i], code)
        end = PIPELINE_SPLIT.search(bare, start, code)
        return text[start:end.start() if end else code]

    return pipeline


def piped_braces(text: str) -> int:
    """`{` groups a shell line opens after a pipe and leaves open (`true | {`, #581)."""
    if "{" not in text or "|" not in text:
        return 0
    open_, piped = 0, False
    for _, bare, separator in statements_of(code_of(text)):
        words = bare.split()
        if words[:1] == ["{"] and piped:
            open_ += 1
        elif words[:1] == ["}"] and open_:
            open_ -= 1
        piped = separator == "|" or (piped and separator == "&" and not bare.strip())
    return open_


def redirected_groups(units: list[Logical]) -> tuple[set[int], set[int], set[int], set[int]]:
    """Lines whose output a redirect on a later line sends to a file.

    Returns all lines inside a `{ ... } > target` group, the lines of a group
    or compound command (`{`, `f() {`, `function f {`, `for`/`while`/`until`/
    `select`, `if`, `case`) into an env file, those into the summary, and
    those of one whose closer pipes its output into a command (`} | tee -a
    "$GITHUB_OUTPUT"`, `} | cat`), which may reach the log (#513).

    Openers and closers are read per statement, anywhere on a line, through a
    stack across lines, so `echo "$v"; } >> "$GITHUB_STEP_SUMMARY"` closes the
    group it ends. For an env file or the summary every line from the opener's
    to the closer's counts; a line is only taken out of the log rule if its
    opener starts it and its closer ends it, and never when it sends stdout to
    stderr. Into a plain file only the old `{`-alone form is taken out of the
    log rule.
    """
    redirected: set[int] = set()
    envfile: set[int] = set()
    summary: set[int] = set()
    piped: set[int] = set()
    # The `{`-alone opener of a closer on line k: walking back from k, every
    # line that starts with `}` deepens, every `{` alone line rises, and the
    # first to reach depth 0 opens it. Read on prefix sums, so each closer
    # finds it without walking back (#520): with net[j] the `}` lines less
    # the `{` lines in units[:j], it is the last `{` line j <= k with
    # net[j] == net[k + 1].
    # A `{` a pipe feeds, left open on its line (`true | {`), is no alone `{`
    # and isn't counted, as before; but a closer whose `{`-alone opener lies
    # before such a line, and itself after it, may be that `{`'s and not the
    # alone one's: it takes no line off the log, failing closed (#581).
    net, alone, fed = [0], {}, [0]
    inside, inside_sh, inside_env, inside_summary = ([0] * len(units) for _ in range(4))
    for j, unit in enumerate(units):
        stripped = unit.text.strip()
        if stripped == "{":
            alone.setdefault(net[-1], []).append(j)
        net.append(net[-1] + stripped.startswith("}") - (stripped == "{"))
        fed.append(fed[-1] + bool(unit.lang == "sh" and not is_comment(unit.text) and piped_braces(unit.text)))
    for k, unit in enumerate(units):
        if unit.lang != "sh" or is_comment(unit.text):
            continue
        head = unquoted(unit.text).split()
        if not head or head[0] != "}" or destination(unit.text) == "log":
            continue
        # A closer that pipes the group into `tee` or `cat` prints it to the
        # log: its lines stay log lines (#513), and so they do where the
        # pipeline's last command leaves its stdout on the log (`} | sed p`,
        # #515), as on a line of its own. Into commands that end in a file,
        # a shell line's print is unread; a Python or Node line's stdout is
        # read as reaching the log all the same.
        piped_closer = PIPE.search(unquoted(unit.text)) is not None
        # Into a compound (`} | { : > h; cat; }`): where it sends the
        # group's output isn't read, failing closed (#581).
        logged = pipes_to_log(unit.text) or reaches_log(unit.text) or pipes_into_compound(unit.text)
        openers = alone.get(net[k + 1], [])
        at = bisect_right(openers, k) - 1
        if at >= 0 and openers[at] + 1 < k and fed[k] == fed[openers[at] + 1]:
            # The lines between, marked on difference arrays: nested groups
            # cover each line once, not once per group (#520).
            j = openers[at]
            for cover, taken in ((inside, not piped_closer), (inside_sh, piped_closer and not logged),
                                 (inside_env, destination(unit.text) == "envfile"),
                                 (inside_summary, destination(unit.text) == "summary")):
                if taken:
                    cover[j + 1] += 1
                    cover[k] -= 1
    for m, (a, b, c, d) in enumerate(zip(accumulate(inside), accumulate(inside_sh), accumulate(inside_env),
                                          accumulate(inside_summary))):
        if a or (b and units[m].lang == "sh"):
            redirected.add(m)
        if c:
            envfile.add(m)
        if d:
            summary.add(m)
    spans = into_redirect, into_env, into_summary, into_pipe = [LineSpans(units) for _ in range(4)]
    # The lines of a group over lines whose closer sends it to stderr or a
    # standard stream (`}`, `done`, `)` then `>&2`): an enclosing group's file
    # redirect doesn't take them off the log (#581, `closer_streams`).
    streamed = LineSpans(units)
    stack: list[tuple[int, bool]] = []
    for k, unit in enumerate(units):
        if unit.lang != "sh" or is_comment(unit.text):
            continue
        segments = statements_of(unit.text)
        rest = LineRest(units, k, segments)
        pipelines = closer_pipelines(unit.text, segments)
        leading = True  # no statement before this one on the line, carried: read per segment it was quadratic (#553)
        for i, (_, bare, _) in enumerate(segments):
            opens, closes = segment_role(bare)
            first, leading = leading, leading and not bare.strip()
            stack += [(k, first)] * opens
            for c in range(closes):
                # Only the last closer of `} }` carries the segment's redirect.
                dest = segment_dest(segments, i, rest) if c == closes - 1 else "log"
                if not stack:
                    break  # unattributed; a summary closer is reported by audit_body
                opened, first = stack.pop()
                if c == closes - 1 and opened < k and closer_streams(pipelines(i)):
                    streamed.add(opened, k)
                pipes = c == closes - 1 and segments[i][2] == "|"
                if not pipes and dest not in ("envfile", "summary"):
                    continue  # not read: a closer into a file or the log stays linear (#520)
                if pipes:
                    into_pipe.add(opened, k)
                if dest == "envfile":
                    into_env.add(opened, k)
                elif dest == "summary":
                    into_summary.add(opened, k)
                    # The opener's line only if it starts with it, the closer's if nothing follows it.
                    into_redirect.add(opened if first else opened + 1, k if rest.last <= i else k - 1)
    # A subshell over lines (#520): its `(` on an earlier line, its `)` with
    # a summary or env-file write after it in the statement (`( echo "$v"`,
    # then `true ) >> "$GITHUB_STEP_SUMMARY"`) -- every shell line between
    # writes there; failing closed, a `)` the line doesn't open (a case
    # pattern's) closes the latest `(` left open. A one-line subshell is
    # read by `summary_text`.
    parens: list[int] = []
    for k, unit in enumerate(units):
        if unit.lang != "sh" or is_comment(unit.text):
            continue
        segments = statements_of(unit.text)
        pipelines = closer_pipelines(unit.text, segments)
        for i, (_, _, separator) in enumerate(segments):
            if separator == "(":
                parens.append(k)
            elif separator == ")" and parens:
                opened = parens.pop()
                if opened == k:
                    continue
                if i + 1 < len(segments) and closer_streams(pipelines(i + 1)):
                    streamed.add(opened, k)
                after = segments[i + 1][0] if i + 1 < len(segments) else ""
                if SUMMARY_FILE.search(after) or SUMMARY_TEE.search(after):
                    into_summary.add(opened, k)
                if ENV_FILE.search(after):
                    into_env.add(opened, k)
    for lines, marked in zip((redirected, envfile, summary, piped), spans):
        lines |= marked.shell_lines()
    # A line inside such a group that sends its own stdout to stderr prints to
    # the log after all: the log rule keeps reading it -- also one with such
    # a print inside a command substitution (`x=$(echo "$V" >&2)`, #515).
    redirected -= streamed.shell_lines()
    redirected = {i for i in redirected
                  if not (TO_STDERR.search(unquoted(units[i].text)) or to_std_stream(units[i].text)
                          or substituted_log_prints(units[i].text))}
    return redirected, envfile, summary, piped


def inherit_group_dest(units: list[Logical]) -> None:
    """A heredoc opened inside a redirected group writes where the group does.

    Its own line decides first: a heredoc whose command redirects stdout
    (`> f`, `>> "$GITHUB_OUTPUT"`, `>&2`, a pipe) keeps that. Otherwise, in
    a group redirected to the summary, its lines take the summary as their
    target, so the summary rule reads them; in a group into an env file they
    take the env file, so they are read as an env-file heredoc's (#507).
    In a group whose closer pipes its output into a command, its stdout may
    reach the log as well, as a heredoc piped on its own line does (#513).
    """
    _, envfile, summary, piped = redirected_groups(units)
    for unit in units:
        if unit.lang == "sh" or unit.origin < 0 or unit.dest != "log":
            continue
        opener = units[unit.origin]
        command = HEREDOC.sub(" ", opener.text)
        if STDOUT_ELSEWHERE.search(unquoted(command)) or PIPE.search(unquoted(command)):
            continue
        if unit.origin in summary:
            unit.dest = "summary"
        elif unit.origin in envfile:
            unit.dest = "envfile"
        if unit.origin in piped:
            unit.piped = True


def unattributed_summary_closers(units: list[Logical]) -> list[int]:
    """Lines whose closer is redirected to the summary but whose opener the guard can't find."""
    out, depth = [], 0
    for k, unit in enumerate(units):
        if unit.lang != "sh" or is_comment(unit.text):
            continue
        segments = statements_of(unit.text)
        rest = LineRest(units, k, segments)
        for i, (_, bare, _) in enumerate(segments):
            opens, closes = segment_role(bare)
            depth += opens
            if closes > depth and segment_dest(segments, i, rest) == "summary":
                out.append(k)
            depth = max(depth - closes, 0)
    return out


# A function's name after `function` (`function f ...`). Before an empty `()`
# any single word is one (`x@y() ...`, `a/b() ...`, `f+() ...`): outside a
# definition, a word followed by `()` is a syntax error, so it can't be a
# subshell.
FUNCTION_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_:.-]*")
# The words that open the compound command a function definition takes as its body.
BODY_OPENERS = ("{", "if", "for", "while", "until", "select", "case")
# `#` at the start of a word, outside quotes: the rest of the line is a comment.
# Read on text whose quotes are filled, not blanked, so `"a"#` stays one word.
LINE_COMMENT = re.compile(r"(?:^|(?<=[\s;&|()]))#")


@dataclass
class Blocks:
    """Which blocks enclose each shell statement of a body (#507).

    A block is an `if` compound, one of its branches (`then`, `elif ...
    then`, `else`), a loop (`for`/`while`/`until`/`select` to `done`), a
    `case` compound, one of its arms, a `{ ... }` group or a `( ... )`
    subshell. `segments[k]` holds the statements of shell unit k, as
    `statements_of` splits them, and `paths[k]` the blocks open at each -- a
    closer's statement counts inside the block it closes. `functions` holds
    the blocks that are a function's body: the compound command after `f()`
    or `function f`, wherever it opens (same line, next line; `{ ... }`,
    `( ... )`, `if`, a loop, `case`). `ok` is False when a closer has no
    matching opener, a block stays open or a function definition has a body
    the guard doesn't read: then no block is attributed, and nothing may rest
    on one. `opened` and `closed` hold the statement, as (unit, index in
    `segments`), each block opens and closes at (#572).
    """

    segments: dict[int, list[tuple[str, str, str]]]
    paths: dict[int, list[tuple[int, ...]]]
    kinds: dict[int, str]
    spans: dict[int, tuple[int, int]]
    functions: set[int]
    ok: bool
    opened: dict[int, tuple[int, int]] = field(default_factory=dict)
    closed: dict[int, tuple[int, int]] = field(default_factory=dict)


def code_of(text: str) -> str:
    """A shell line without its trailing comment."""
    m = LINE_COMMENT.search(unquoted(text, "x"))
    return text[:m.start()] if m else text


def blocks_of(units: list[Logical]) -> Blocks:
    """Read the block structure of a body's shell lines, statement by statement."""
    kinds: dict[int, str] = {}
    starts: dict[int, int] = {}
    spans: dict[int, tuple[int, int]] = {}
    opened: dict[int, tuple[int, int]] = {}
    closed: dict[int, tuple[int, int]] = {}
    functions: set[int] = set()
    stack: list[int] = []
    segments_by: dict[int, list[tuple[str, str, str]]] = {}
    paths_by: dict[int, list[tuple[int, ...]]] = {}
    ok = True
    k = i = 0
    # `header`: a function's name was read, its body is the next compound
    # command; `body`: the next block pushed is that body.
    header = body = False

    def push(kind: str) -> None:
        nonlocal body
        rid = len(kinds)
        kinds[rid] = kind
        starts[rid] = k
        opened[rid] = (k, i)
        stack.append(rid)
        if body:
            functions.add(rid)
            body = False

    def pop(*expected: str) -> None:
        nonlocal ok
        if stack and kinds[stack[-1]] in expected:
            rid = stack.pop()
            spans[rid] = (starts[rid], k)
            closed[rid] = (k, i)
        else:
            ok = False

    def parens_follow(segments: list[tuple[str, str, str]], i: int) -> bool:
        """Segment i ends in `(` and the next one is an empty `)`: the `()` of `f()`."""
        return segments[i][2] == "(" and i + 1 < len(segments) and not segments[i + 1][1].strip() \
            and segments[i + 1][2] == ")"

    for k, unit in enumerate(units):
        if unit.lang != "sh" or is_comment(unit.text):
            continue
        if opens_substitution(code_of(unit.text)):
            # Its lines up to the closing `)` read as statements, and that `)`
            # -- after text on its line, in a case arm -- as a pattern's: no
            # block is attributed (#513).
            ok = False
        segments = statements_of(code_of(unit.text))
        paths: list[tuple[int, ...]] = []
        parens = -1  # the segment whose `(` is a definition's `()`
        for i, (text, bare, separator) in enumerate(segments):
            words = bare.split()
            path: tuple[int, ...] | None = None
            if i == parens + 1 and parens >= 0:
                words = []  # the inside of `()`
            elif len(words) == 1 and parens_follow(segments, i):
                header, words, parens = True, [], i
            while words:
                word = words.pop(0)
                if header:
                    header = False
                    if word in BODY_OPENERS:
                        body = True
                    elif word == "[[":
                        break  # a `[[ ... ]]` body: no block, nothing it can assign or print
                    else:
                        ok = False
                        break
                if word in ("!", "do"):
                    continue
                if word == "function":
                    if not words or not FUNCTION_NAME.fullmatch(words[0]):
                        ok = False
                        break
                    words.pop(0)
                    header = True
                    if not words and parens_follow(segments, i):
                        parens = i
                    continue
                if word == "if":
                    push("if")
                elif word == "then":
                    push("branch")
                elif word == "elif":
                    pop("branch")
                elif word == "else":
                    pop("branch")
                    push("branch")
                elif word in ("for", "while", "until", "select"):
                    push("loop")
                elif word == "case":
                    push("case")
                    push("arm")
                elif word == "{":
                    push("group")
                elif word in ("fi", "done", "esac", "}"):
                    # A closer's statement belongs to the block it closes.
                    path = tuple(stack) if path is None else path
                    if word == "fi":
                        pop("branch")
                        pop("if")
                    elif word == "done":
                        pop("loop")
                    elif word == "esac":
                        pop("arm")
                        pop("case")
                    else:
                        pop("group")
                else:
                    break
            paths.append(tuple(stack) if path is None else path)
            if i == parens or (i == parens + 1 and parens >= 0):
                continue  # the `(` and `)` of `f()`
            if header and separator not in ("", "("):
                header, ok = False, False  # `f() ;`: no body the guard can read
            if separator == "(":
                if header:
                    header, body = False, True
                push("subshell")
            elif separator == ")":
                # Outside a subshell, `)` ends a case pattern -- unless nothing
                # stands before it: a pattern is never empty, so a `)` alone
                # closes something the guard didn't see open (a `$(` over
                # lines) and leaves the body unattributed, as at top level.
                if not (stack and kinds[stack[-1]] in ("arm", "case") and text.strip()):
                    pop("subshell")
            elif separator == ";" and i + 1 < len(segments) and not segments[i + 1][1].strip() \
                    and segments[i + 1][2] in (";", "&"):
                # `;;`, `;&`, `;;&`: the arm ends, the next one starts.
                pop("arm")
                push("arm")
        segments_by[k] = segments
        paths_by[k] = paths
    if stack or header or body:
        ok = False
    return Blocks(segments_by, paths_by, kinds, spans, functions, ok, opened, closed)


# The commands `Checks` relies on, defined anew or switched off, and whatever
# makes bash read aliases, which can rename a reserved word too (#572).
CHECK_REBIND = re.compile(
    r"""\bfunction\s+(?:exit|test|\[|true|false|:|echo|printf)(?![^\s({])"""
    r"""|(?<![^\s;&|{}()!`])(?:exit|test|\[|true|false|:|echo|printf)\s*\(\s*\)"""
    r"""|\b(?:expand_aliases|posix|POSIXLY_CORRECT)\b|\benable\s+-""")
# `set +e`, `set +o errexit`, `set $x`, `shopt -u -o errexit`: a failing command may no
# longer end the step.
ERREXIT_OFF = re.compile(r"\bset\s[^;&|]*[+$`]|\bshopt\b")
# The reserved words after which a command starts.
COMMAND_AFTER = ("then", "do", "else", "elif", "if", "while", "until", "{")
# A line that opens one heredoc and nothing the guard may read otherwise than bash (#573).
PLAIN_HEREDOC = re.compile(
    r"""(?:[^"'`\\(\[<\n]|"[^"`\\\n]*"|'[^'\n]*')*<<-?[ \t]*(['"]?)[A-Za-z_][A-Za-z0-9_]*\1"""
    r"""(?![^\s;&|>])(?:[^"'`\\(\[<\n]|"[^"`\\\n]*"|'[^'\n]*')*""")
TEST_CLOSE = re.compile(r"(?<!\S)\]\](?!\S)")
CONSTANT_STATUS = {":": True, "true": True, "false": False}


@dataclass(frozen=True)
class Statement:
    """One statement of a body for `Checks`: its place, its text with quoted text filled, the separator after it."""

    unit: int
    start: int  # the column of its first character
    text: str  # from `start`, quoted text and substitutions filled, no comment
    separator: str  # `\n` at the end of a line
    path: tuple[int, ...]
    inside: bool  # a `${`, a backtick or a quote is open where it starts
    words: tuple[str, ...]  # the reserved words (COMMAND_AFTER) it starts with
    at: int  # the column of its command, after those
    command: str


@dataclass(frozen=True)
class Place:
    """A check that stops the step, or a write of the output a `source` names (`Checks`)."""

    start: int  # the columns of its unit an entry's text may stand in
    end: int
    test: tuple[int, int]  # the columns of its test, one of which the text holds
    last: int  # the unit it ends on
    within: tuple[int, ...]  # it runs before every later line of these blocks


class Checks:
    """The checks of a body that run and stop the step: the only lines an ALLOWED entry's check counts on (#572).

    A positive list, failing closed: what isn't one of these shapes is no
    check, whatever it runs.

    - `if <test>; then ... exit ...; fi`, also `if ! <test>`, on one line or
      over several: the `exit` (EXIT_STATEMENT) is a statement of the `then`
      branch itself, the `fi` stands alone in its statement;
    - `<test> || exit 1`, `<test> && exit 1`, with nothing but `:`, `true`
      and `false` as further commands of the list.

    <test> is one `[[ ... ]]`, `[ ... ]` or `test ...`, the last two without
    a redirect. The entry's text must hold a part of it and reach no
    further than the check.

    The check runs where a command before it in its list is a `:` or `true`
    and `&&` follows; it stops the step where it is no part of a pipeline
    and nothing sends it to the background. Every block around it must be
    one that holds the line the entry is for as well (a loop's body, a
    function's, a branch) -- or one that always runs (`{ ...; }`, `if
    true; then`), its closer alone in its statement. A loop never counts as
    one that always runs: a `break` before the check has too many spellings
    (`br"ea"k`, `$b`).

    At the top level of a body that never switches `set -e` off -- not in a
    script, whose shell the guard doesn't see -- a failing command ends the
    step too, so `false` counts as the `exit`, a test that ends its list
    needs none, and the `if` with a non-zero `exit` may stand after `: |`.

    `writes` are a `source` entry's alone: an `echo` or `printf` that
    writes an env file, named by its own text from the command word on.

    A body whose heredoc opener a line continuation splits (`opaque`,
    `split_heredoc_openers`) holds no check: bash reads lines after it as
    the heredoc's that the guard reads as code (#582).
    """

    def __init__(self, units: list[Logical], script: bool = False, opaque: bool = False) -> None:
        blocks = blocks_of(units)
        self.units = units
        self.blocks = blocks
        self.places: dict[int, list[Place]] = {}
        self.writes: dict[int, list[Place]] = {}
        self.filled: dict[int, str] = {}
        self._found: dict[str, dict[tuple[int, ...], int]] = {}
        self._ifs: dict[int, int] | None = None  # the `if` block each unit starts with (`starting_ifs`)
        code = [u.text for u in units if u.lang == "sh" and not is_comment(u.text)]
        if opaque or not blocks.ok or any(CHECK_REBIND.search(text) or CHECK_REBIND.search(dequoted(text)) for text in code):
            return
        self.errexit = not script and not any(ERREXIT_OFF.search(dequoted(text)) for text in code)
        self.statements: list[Statement] = []
        self.number: dict[tuple[int, int], int] = {}
        self.read_statements()
        self.runs: list[str | None] = []  # how each statement's first word is reached: `run`, `pipe`, or None
        self.stops: dict[int, int] = {}  # the first `exit` of a block's own statements
        self.fails: dict[int, int] = {}  # the first `false`
        self.read_lists()
        self._always: dict[tuple[int, bool], bool] = {}
        self.unclosed = -1  # the unit whose last `]]` is behind (`test_end`)
        envfile = redirected_groups(units)[1]
        s = 0
        while s < len(self.statements):
            statement = self.statements[s]
            if statement.command.startswith(("echo ", "printf ")) and self.reached(s) == "run" \
                    and (statement.unit in envfile or self.written(s) == "envfile"):
                end = statement.start + len(statement.text)
                self.writes.setdefault(statement.unit, []).append(Place(
                    statement.at, end, (statement.at, end), statement.unit, self.within(statement.path, True)))
            e = self.test_end(s)
            if e is not None and (place := self.check(s, e)) is not None:
                self.places.setdefault(statement.unit, []).append(place)
            s = s + 1 if e is None else e + 1

    def read_statements(self) -> None:
        for k, segments in self.blocks.segments.items():
            code = code_of(self.units[k].text)
            if not code.strip():
                continue
            filled = self.filled[k] = unquoted(code, "x")
            at = 0
            stack: tuple[str, ...] = ()
            for i, (text, _, separator) in enumerate(segments):
                if i and i == len(segments) - 1 and not text.strip() and segments[i - 1][2] in ("&&", "||", "|"):
                    break  # the list goes on on the next line
                start, at = at, at + len(text) + len(separator)
                shown_text = filled[start:start + len(text)]
                words: list[str] = []
                command = start
                for m in re.finditer(r"\S+", shown_text):
                    command = start + m.start()
                    if m.group() not in COMMAND_AFTER:
                        break
                    words.append(m.group())
                    command = start + m.end()
                self.number[k, i] = len(self.statements)
                self.statements.append(Statement(
                    k, start, shown_text, separator or "\n", self.blocks.paths[k][i], bool(stack), tuple(words),
                    command, filled[command:start + len(text)].strip()))
                stack = open_contexts(text + separator, stack)

    def read_lists(self) -> None:
        for s, statement in enumerate(self.statements):
            before = self.statements[s - 1] if s else None
            runs: str | None = None
            if before is None or before.separator == "&":
                runs = "run"
            elif before.separator in (";", "\n"):
                # Not the body of `f()` or `function f` on the line before.
                header = before.text.split()[:1] == ["function"] or not before.text.strip() and s > 1 \
                    and self.statements[s - 2].separator == ")" and not self.statements[s - 2].text.strip()
                runs = None if header else "run"
            elif before.separator in ("&&", "|") and CONSTANT_STATUS.get(before.command) \
                    and self.reached(s - 1) == "run":
                runs = "run" if before.separator == "&&" else "pipe"
            self.runs.append(runs)
            if statement.path and not statement.inside and self.reached(s) == "run":
                block = statement.path[-1]
                if EXIT_STATEMENT.match(statement.command) and statement.separator in (";", "\n", "&&", "||"):
                    self.stops.setdefault(block, s)
                elif statement.command == "false" and statement.separator in (";", "\n"):
                    self.fails.setdefault(block, s)

    def reached(self, s: int, opener: bool = False) -> str | None:
        """How the command of statement s -- or the `if` it starts with, `opener` -- is reached."""
        words = self.statements[s].words
        return "run" if len(words) > opener else self.runs[s]

    def written(self, s: int) -> str:
        statement = self.statements[s]
        return destination(self.units[statement.unit].text[statement.start:statement.start + len(statement.text)])

    def test_end(self, s: int) -> int | None:
        """The statement the test that is the command of statement s ends in: `[[ a || b ]]` is split like a list."""
        statement = self.statements[s]
        if statement.inside:
            return None
        words = [w for w in statement.command.split() if w != "!"] if statement.words[-1:] == ("if",) \
            else statement.command.split()
        if words[:1] == ["[["] and self.unclosed == statement.unit:
            return None  # no `]]` follows on the line: looked for once
        if words[:1] == ["[["]:
            e = s
            while (close := TEST_CLOSE.search(self.statements[e].text)) is None:
                e += 1
                if e == len(self.statements) or self.statements[e].unit != statement.unit:
                    self.unclosed = statement.unit
                    return None
            return None if self.statements[e].inside or self.statements[e].text[close.end():].strip() else e
        if words[:1] == ["test"] or words[:1] == ["["] and words[-1] == "]" and len(words) > 1:
            return None if re.search("[<>]", statement.command) else s
        return None

    def tail(self, s: int) -> list[tuple[str, str]] | None:
        """The commands of a list after statement s, each with its operator; None for any but a constant and `exit`."""
        out = []
        while (operator := self.statements[s].separator) not in (";", "\n"):
            s += 1
            if operator not in ("&&", "||") or s == len(self.statements) or self.statements[s].words \
                    or self.statements[s].inside:
                return None
            command = self.statements[s].command
            if command not in CONSTANT_STATUS and EXIT_STATEMENT.match(command) is None:
                return None
            out.append((operator, command))
        return out

    def list_stops(self, status: bool, tail: list[tuple[str, str]], errexit: bool) -> bool:
        """A list whose first command, a test, has this status ends the step."""
        last = True  # the command run last is the list's last
        for operator, command in tail:
            last = (operator == "&&") == status
            if last:
                if command not in CONSTANT_STATUS:
                    return True
                status = CONSTANT_STATUS[command]
        return errexit and last and not status

    def check(self, s: int, e: int) -> Place | None:
        """The check whose test is the statements s to e."""
        statements = self.statements
        first, end = statements[s], statements[e]
        test = first.at, end.start + len(end.text)
        if first.words[-1:] != ("if",):
            tail = self.tail(e)
            if tail is None or self.reached(s) != "run":
                return None
            errexit = self.errexit and not first.path
            if not any(self.list_stops(status, tail, errexit) for status in (True, False)):
                return None
            last = statements[e + len(tail)]
            stop = last.start + len(last.text) if last.unit == first.unit else len(self.filled[first.unit])
            return Place(first.at, stop, test, last.unit, self.within(first.path))
        own = first.path[-1]
        if own in self.blocks.functions or end.separator not in (";", "\n") or e + 1 == len(statements) \
                or statements[e + 1].words[:1] != ("then",) or own not in self.blocks.closed:
            return None
        branch = statements[e + 1].path[len(first.path)]
        c = self.number[self.blocks.closed[own]]
        close, tail = statements[c], self.tail(c)
        if close.text.split() != ["fi"] or close.inside or tail is None:
            return None
        how = self.reached(s, opener=True)
        errexit = self.errexit and len(first.path) == 1 and not tail
        x = self.stops.get(branch)
        if x is None and errexit and how == "run":
            x = self.fails.get(branch)
        if x is None or how is None or how == "pipe" and not (
                errexit and re.fullmatch(r"exit\s+[1-9][0-9]?", statements[x].command)):
            return None
        start = first.start + first.text.rfind("if", 0, first.at - first.start)
        stop = close.start + len(close.text) if close.unit == first.unit else len(self.filled[first.unit])
        return Place(start, stop, test, close.unit, self.within(first.path[:-1]))

    def within(self, path: tuple[int, ...], write: bool = False) -> tuple[int, ...]:
        """`path` up to the innermost block that doesn't always run."""
        kinds = self.blocks.kinds
        branch = False
        while path and self.always(path[-1], write):
            if kinds[path[-1]] == "if" and not branch:
                break  # in a condition, which an `elif`'s may be
            branch = kinds[path[-1]] == "branch"
            path = path[:-1]
        return path

    def always(self, block: int, write: bool) -> bool:
        """A block that runs wherever the block around it does, in the same shell."""
        if (block, write) not in self._always:
            self._always[block, write] = self._runs_always(block, write)
        return self._always[block, write]

    def _runs_always(self, block: int, write: bool) -> bool:
        kind = self.blocks.kinds[block]
        o, c = (self.number.get(where[block]) for where in (self.blocks.opened, self.blocks.closed))
        if o is None or c is None or block in self.blocks.functions or not self.statements[o].words:
            return False
        opener, closer = self.statements[o], self.statements[c]
        if kind == "branch":
            # `then` right after `if true`.
            return o > 0 and self.statements[o - 1].words[-1:] == ("if",) and opener.words[:1] == ("then",) \
                and CONSTANT_STATUS.get(self.statements[o - 1].command) is True
        # What stands before the block's own word: `if`, `while` and the last
        # `{` of a statement end its reserved words.
        outer = self.blocks.opened.get(block - 1) == self.blocks.opened[block] \
            or opener.words[0] in ("then", "do", "else")
        if not (outer or self.runs[o] == "run") or opener.inside or closer.inside or self.tail(c) is None:
            return False
        if kind == "group":
            return closer.text.split() == ["}"] or write and closer.text.split()[:1] == ["}"]
        return kind == "if" and opener.words[-1:] == ("if",) and CONSTANT_STATUS.get(opener.command) is True \
            and opener.separator in (";", "\n") and closer.text.split() == ["fi"]

    def lines(self, text: str) -> dict[tuple[int, ...], int]:
        """Where the checks `text` names stand: the blocks each runs within, and the unit the first of them ends on."""
        if text not in self._found:
            found = self._found[text] = {}
            for k, places in self.places.items():
                for place in self.named(text, k, places):
                    found[place.within] = min(place.last, found.get(place.within, place.last))
        return self._found[text]

    def named(self, text: str, k: int, places: list[Place]) -> list[Place]:
        """The places of unit k that `text`, as an entry spells it, names where it runs (`check_text`)."""
        written, filled = self.written_text(k), self.filled[k]
        blanks = [i for i, c in enumerate(text.strip(), len(text) - len(text.lstrip())) if c.isspace()]
        starts = [place.start for place in places]
        out = []
        at = written.find(text)
        while at >= 0:
            i = bisect_right(starts, at) - 1
            end = at + len(text)
            if i >= 0 and end <= places[i].end and at < places[i].test[1] and end > places[i].test[0] and (
                    not blanks or any(filled[at + b].isspace() for b in blanks)):
                # A text with blanks, all of them quoted, is a word of the test.
                out.append(places[i])
            at = written.find(text, at + 1)
        return out

    def written_text(self, k: int) -> str:
        """`check_text` of unit k as the body spells it: the units are read under ANSI_MARKS."""
        return check_text(self.units[k]).replace(ANSI_QUOTE, "'")

    def holds_at(self, text: str, line: int) -> bool:
        """A check `text` names runs, and stops the step, before this line of the body is reached."""
        k = bisect_right(self.units, line, key=lambda u: u.index) - 1
        unit = self.units[k]
        paths = self.blocks.paths.get(k if unit.lang == "sh" else unit.origin) or [()]
        low, high = min(paths), max(paths)
        shared = next((i for i, (a, b) in enumerate(zip(low, high)) if a != b), min(len(low), len(high)))
        found = self.lines(text)
        return bool(found) and any(found.get(low[:i], k) < k for i in range(shared + 1))

    def end_line(self, text: str, line: int) -> int | None:
        """The line the `if` block that this line starts with closes on, where `text` names a check on the line (#573).

        None where it names none, or no block is told for the line
        (`starting_ifs`): then the caller's own reading of the end stands.
        """
        k = bisect_left(self.units, line, key=lambda u: u.index)
        places = self.places.get(k, []) if k < len(self.units) and self.units[k].index == line else []
        if not places or not (named := self.named(text, k, places)):
            return None
        if self._ifs is None:
            self._ifs = self.starting_ifs()
        if k not in self._ifs:
            return None
        return self.units[max(self._ifs[k], *(place.last for place in named))].index

    def starting_ifs(self) -> dict[int, int]:
        """The unit each `if` block closes on that is the first thing on its unit, by that unit (#573).

        None is told where the guard may take the end of a heredoc or a
        comment elsewhere than bash does, so that text stands as statements,
        a check among them (`cat <<A <<B`): in a body with a `<<` other than
        a `<<<` or one PLAIN_HEREDOC reads that opens a heredoc on the next
        line, with a heredoc's line that ends in a backslash, or with a
        statement over several lines that holds a `#` (`# a \\`).
        """
        for k, unit in enumerate(self.units):
            following = self.units[k + 1] if k + 1 < len(self.units) else None
            apart = following is not None and following.index == unit.index + 1
            if unit.lang != "sh":
                if unit.text.rstrip().endswith("\\"):
                    return {}
                continue
            if following is not None and not apart and "#" in unit.text:
                return {}
            if not is_comment(unit.text) and "<<" in (text := unit.text.replace("<<<", "")) \
                    and not (PLAIN_HEREDOC.fullmatch(text) and apart and following.lang != "sh"):
                return {}
        ends: dict[int, int] = {}
        for block, (k, i) in self.blocks.opened.items():
            if i == 0 and self.blocks.kinds[block] == "if" and block in self.blocks.closed:
                ends.setdefault(k, self.blocks.closed[block][0])
        return ends

    def source(self, text: str) -> bool:
        """A check or a write `text` names runs whenever the step does."""
        return () in self.lines(text) or any(
            place.within == () and self.written_text(k).startswith(text, place.start)
            for k, places in self.writes.items() for place in places)


def joined_text(units: list[Logical], k: int) -> str:
    """A Python or Node line, with the continuation lines of a print call it leaves open.

    Up to JOINED_LINES of them, of the same heredoc. Every reading of a print
    call -- which sink it reaches, which stream it writes, what it prints --
    takes the joined call, so `file=sys.stderr` on a continuation line counts.
    """
    unit = units[k]
    text = unit.text
    opener = open_print(text, unit.lang)
    if opener is not None:
        depth, _ = bracket_state(text, opener, lang=unit.lang)
        end = k + 1
        while depth and end < len(units) and end - k <= JOINED_LINES \
                and units[end].origin == unit.origin and units[end].lang == unit.lang:
            text += "\n" + units[end].text
            # Read again from the call's `(`: a `/* ... */` can span the lines.
            depth, _ = bracket_state(text, opener, lang=unit.lang)
            end += 1
    return text


# How a line that starts inside a context `open_contexts` names reads, as text
# on a line of its own: that context's opener put first.
CONTEXT_OPENER = {'"': '"', "'": "'", "$'": "$'", "`": "`", "{": "${", "(": "$("}


@dataclass(frozen=True)
class Continued:
    """A print's statement that bash reads on over the line end of an open quote, `${`, backtick or `$'` (#520).

    `text`: the print's line and its continuation lines joined by line ends,
    up to the line that closes what it left open, of the shell's own lines.
    `lines`: each continuation line's unit with the contexts open at its
    start, innermost last. `closed`: the close was found.
    """

    text: str
    lines: tuple[tuple[int, tuple[str, ...]], ...]
    closed: bool = True

    @property
    def readings(self) -> tuple[str, ...]:
        """The joined text, and -- where it differs -- that text with a `$'...'` string's escaped quotes blanked (`ansi_escapes_blanked`)."""
        blanked = ansi_escapes_blanked(self.text)
        return (self.text,) if blanked == self.text else (self.text, blanked)

    def prints(self, first: str) -> list[re.Match | PrintWord]:
        """Every print of the joined statement, either reading (`readings`), and of its first line `first` as read alone (`shell_prints`).

        The readings have the same length, so a print's offsets hold in
        `text` too.
        """
        found: dict[int, re.Match | PrintWord] = {}
        for text in self.readings:
            for m in shell_prints(text):
                found.setdefault(m.start(1), m)
        for m in shell_prints(first):
            found.setdefault(m.start(1), m)
        return [found[i] for i in sorted(found)]

    def printed(self, j: int, text: str) -> str | None:
        """Continuation line j, whose text is `text`, as the print's text reads it: its open contexts' openers first.

        A line that starts inside a substitution or a backtick is read so
        too: what follows the close is the statement's (`: "$(true`, then
        `)"; echo "$V"`), and a value inside it is charged, failing closed.
        None for a line the statement doesn't go on over.
        """
        for at, contexts in self.lines:
            if at == j:
                return "".join(CONTEXT_OPENER[c] for c in contexts) + text
        return None


def quote_continuations(units: list[Logical]) -> dict[int, Continued]:
    """The shell statements that go on over the line end of an open quote, `${`, backtick or `$'`, by their first unit (#520).

    bash goes on reading the command on the next line, its redirects too
    (`echo "$V" > f "`, then `" >&2`): `destination` reads such a line as
    the log, whatever redirect it holds, and the env-file, summary and
    line-start rules read the joined statement (`echo "$V" > f x"`, then
    `"y >> "$GITHUB_OUTPUT"`, writes the env file). What is open is carried
    over every shell line from the body's start, so a statement starts only
    on a line nothing before left open, and a line that starts inside a
    quote is read in it by the print rules: of `: "`, then `" ; echo "$V"
    "`, then `"`, the echo is on the joined statement, whose first line
    holds no print. (Every other rule reads such a line in its quote in the
    body's `quote_joined` reading, which `audit_body` adds where a line
    leaves anything open; the line-by-line reading, which reads it as a
    statement of its own as well, only adds findings to it.) A statement with an `echo`/`printf` word
    anywhere in its joined text counts (`shell_prints`), failing closed;
    one without -- a value-free string over lines, `msg="a`, then `b"` --
    is read as before. One whose close isn't found -- the body ends, or a
    line the guard reads as a heredoc's stands before it (`cat <<EOF` inside
    the quote) -- is `closed=False`, refused as `<open quote>`.
    """
    out: dict[int, Continued] = {}
    k = 0
    while k < len(units):
        unit = units[k]
        contexts = open_contexts(unit.text) if unit.lang == "sh" and not is_comment(unit.text) else ()
        if not contexts:
            k += 1
            continue
        texts, lines, heredoc = [unit.text], [], False
        j = k + 1
        while contexts and j < len(units) and units[j].lang == "sh":
            lines.append((j, contexts))
            texts.append(units[j].text)
            # A line inside the quote that the guard read as a heredoc's
            # opener: its lines were taken as the heredoc's, not the quote's.
            heredoc = heredoc or HEREDOC.search(units[j].text) is not None
            contexts = open_contexts(units[j].text, contexts)
            j += 1
        continued = Continued("\n".join(texts), tuple(lines), not contexts and not heredoc)
        if continued.prints(unit.text):
            out[k] = continued
        k = max(j, k + 1)
    return out


# An expansion on text outside single quotes: a `$` before a name, a brace,
# a parenthesis, a digit or a special parameter, or a backtick.
EXPANSION = re.compile(r"\$[A-Za-z_{(0-9@*#?!$-]|`")


def open_assignments(units: list[Logical]) -> set[int]:
    """Shell lines whose assignment leaves a quote, `${`, `$(`, backtick or `$'` open over an expansion (#520).

    bash reads the right-hand side on to the line that closes it, but
    `assignments` reads the line alone, so `x="`, then `$V`, then `"` read
    as the literal `"` -- a constant -- though `x` holds the value. Such a
    line's assignments are read as unknown where a continuation line up to
    the close holds an expansion, read in the context it starts in, or
    where the close isn't found (within JOINED_LINES of the shell's own
    lines), failing closed. A string over lines without one (`msg="a`, then
    `b"`; `x='$a`, then `b'`) keeps its reading. So does an array literal
    over lines (`x=(`, then `"$V"`, then `)`), read to the `)` that closes it.
    """
    out: set[int] = set()
    for k, unit in enumerate(units):
        if unit.lang != "sh" or is_comment(unit.text) or not assignments(unit):
            continue
        # An array literal left open (`x=(`, #520): read on to its `)`. A
        # `(` or `)` in a comment counts for nothing (`x=(`, then `# c )`,
        # then `"$V"`); the reading before, which counts it, is kept as
        # well, failing closed.
        if any(_reads_on_open(units, k, code) for code in (code_of, lambda text: text)):
            out.add(k)
    return out


def _reads_on_open(units: list[Logical], k: int, code: Callable[[str], str]) -> bool:
    """`open_assignments` for unit k, an array literal's parentheses counted on `code` of each line."""
    contexts = open_contexts(units[k].text)
    bare = unquoted(code(units[k].text))
    depth = bare.count("(") - bare.count(")") if re.search(r"[A-Za-z_][A-Za-z0-9_]*\+?=\(", bare) else 0
    if not contexts and depth <= 0:
        return False
    j = k + 1
    while (contexts or depth > 0) and j < len(units) and j - k <= JOINED_LINES and units[j].lang == "sh":
        opened = "".join(CONTEXT_OPENER[c] for c in contexts)
        visible = Checker._outside_single_quotes(opened + units[j].text)
        if any(c in ("'", "$'") for c in contexts[-1:]):
            # Inside single quotes up to their close: text, not an expansion.
            close = units[j].text.find("'") if contexts[-1] == "'" else _ansi_close(units[j].text)
            visible = " " * len(opened) + (units[j].text[close + 1:] if close >= 0 else "")
            visible = Checker._outside_single_quotes(visible)
        if EXPANSION.search(visible):
            return True
        if not contexts:
            line = unquoted(code(units[j].text))
            depth += line.count("(") - line.count(")")
        contexts = open_contexts(units[j].text, contexts)
        j += 1
    return bool(contexts) or depth > 0


def _ansi_close(text: str) -> int:
    """Where a `$'...'` string open at the start of `text` closes: its first unescaped `'`, or -1."""
    i = 0
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text[i] == "'":
            return i
        i += 1
    return -1


def heredoc_substitution_runs(units: list[Logical]) -> list[tuple[list[int], str, bool]]:
    """(units, text, unread) of each run of lines of a heredoc the shell expands that a `$(` or backtick goes on over (#582).

    bash reads such a substitution to its close over the line ends, each a
    statement's end in it (`$(`, then `echo "$V" >&2`, then `)`); the
    guard reads a heredoc's lines one by one. The run's lines are joined at
    `;`, each without its comment (`$(echo a # )`), read as shell from the
    `$(` on (`context_scan`), up to the line that closes it or the heredoc's
    last. Where the guard can't tell that close -- a `case` in it, whose
    patterns end in `)`, or more than JOINED_LINES lines -- the run goes on to
    the heredoc's last line and is `unread`: every line of it is read as a
    sink, failing closed as the code's own reading does. So is one that nests
    too deep over its lines, which refuses the line it opens on (#597).
    """
    out: list[tuple[list[int], str, bool]] = []
    run: list[int] = []
    text, stack, unread = "", (), False

    def close() -> None:
        nonlocal run
        out.append((run, text, unread or cut_deep(text, units[run[0]].index, heredoc=True) != text))
        run = []

    for k, unit in enumerate(units):
        heredoc = unit.lang == "sh-heredoc" and unit.expands
        if run and (not heredoc or unit.origin != units[run[0]].origin):
            close()
        if not heredoc:
            continue
        if run:
            run.append(k)
            if unread:
                continue
            stack, cut = context_scan(unit.text, stack)
            text += ";" + (unit.text if cut is None else unit.text[:cut])
        else:
            # The first substitution the line leaves open, read as shell
            # from its `$(` or backtick on: a comment in it runs to the line
            # end, a `)` in that included (`$(echo a # )`).
            # Each is read to its own end only, so a line is read once.
            for kind, start, end in substitutions(unit.text, heredoc=True):
                begin = start - (2 if kind == "$" else 1)
                if not context_scan(unit.text[begin:end + 1])[0]:
                    continue
                stack, cut = context_scan(unit.text[begin:])
                if stack:
                    run = [k]
                    text = unit.text if cut is None else unit.text[:begin + cut]
                    unread = False
                    break
            continue
        if re.search(r"(?:^|[\s;&|(])case\s", text) or len(run) > JOINED_LINES:
            unread = True
        elif not stack:
            close()
    if run:
        close()
    return out


def sink_units(units: list[Logical]) -> set[int]:
    """Indices of units that emit a command, write an env file or print to the log."""
    redirected, sinks, _, _ = redirected_groups(units)
    for run, text, unread in heredoc_substitution_runs(units):
        # A substitution over lines of a heredoc the shell expands (#582):
        # where it prints to stderr or writes an env file -- or the guard
        # can't tell where it ends -- each of its lines is a sink, read
        # whole, as one line of it is below.
        if unread or substituted_log_prints(text, heredoc=True) or any(
                ENV_FILE.search(body) for body in substitution_bodies(text, heredoc=True)):
            sinks.update(run)
    groups = ClosedGroups(units)
    for k, unit in enumerate(units):
        if unit.lang == "data" or is_comment_unit(unit):
            continue
        text = unit.text
        if COMMAND.search(text):
            sinks.add(k)
        if unit.lang == "sh":
            dest = destination(text)
            fed = closer_fed(text)
            if fed and any(any(groups.group_reads(k, head)) for head in fed_heads(text, fed)) \
                    or fed_inside_substitution(text):
                # A here-string or `< <(...)` fed to a group on its closer --
                # opened on an earlier line too, or inside a substitution,
                # #585 -- whose commands print to stderr or a standard
                # stream, write an env file or the summary (`{ cat >&2; } <<<
                # "$V" > f`, #517): read by the log rule, failing closed for
                # every input of the line.
                sinks.add(k)
            if dest == "envfile":
                sinks.add(k)
            elif (logged_prints(text)
                  and k not in redirected
                  and text.strip() != SHELL_SHOWN and text.strip() not in SHELL_MD):
                sinks.add(k)
        elif unit.lang == "sh-heredoc":
            # Piped into `tee` or `cat`, its lines are printed to the log
            # (#513); so they are where the pipeline's last command leaves its
            # stdout there (`cat <<EOF | sed p`, #515).
            opener = units[unit.origin].text
            if unit.dest in ("envfile", "log") or (
                    unit.dest == "pipe" and (pipes_to_log(HEREDOC.sub(" ", opener)) or heredoc_pipe_logs(opener))):
                sinks.add(k)
            elif unit.expands and (substituted_log_prints(text, heredoc=True) or any(
                    ENV_FILE.search(body) for body in substitution_bodies(text, heredoc=True))):
                # A substitution on a line the shell expands runs wherever the
                # heredoc goes: a print in it to stderr, or an env-file write
                # in it, makes the line a sink, read whole (#515).
                sinks.add(k)
        elif unit.lang in ("py", "js") and unit.dest == "envfile":
            # Every line of a heredoc whose stdout goes to an env file (#507),
            # read strictly, as for the step summary.
            if unit.text.strip():
                sinks.add(k)
        elif unit.lang in ("py", "js") and any(call.reaches_log(unit.stdout_logged())
                                                for call in print_calls(joined_text(units, k), unit.lang)):
            # stderr is the log; stdout counts where the heredoc sends it to
            # it. Every print call on the line, read strictly (#511), each
            # with its continuation lines: `file=sys.stderr` can sit on one.
            sinks.add(k)
    for k, continued in quote_continuations(units).items():
        # A print's statement over the line end of an open quote (#520): one
        # that writes an env file there is read as an env-file line, wherever
        # the line stands; the lines it goes on over are read whole as its
        # printed text -- those of a quote, not of a substitution's command.
        if any(ENV_FILE.search(t) for t in continued.readings) or (k not in redirected and continued.prints(units[k].text)):
            sinks.add(k)
        if k in sinks:
            sinks.update(j for j, _ in continued.lines if continued.printed(j, units[j].text) is not None)
    return sinks


def shell_refs(text: str, mask: re.Pattern = SHELL_MASKED,
               heredoc: bool = False) -> list[tuple[str, bool, bool]]:
    """(name, masked, numeric) for every expansion outside single quotes.

    `mask` is the masked form of the sink: `$(shown "$x")` for a log line,
    `$(md_code "$x")` for the step summary. `heredoc` reads a line of an
    unquoted shell heredoc, where a quote is a literal character: `'$x'`
    expands there (#515). A single-quoted string inside a `$(...)` or a
    backtick substitution on such a line is literal again; that isn't told
    apart, so its names are read as expanded (errs towards a finding).
    A `${...}` ends at the `}` that closes it outside its quotes, as bash
    reads it (`${x:-'}'}`, `_brace_end`), and its modifier is read for
    names to there (#582) -- inside double quotes the word of a `-`, `+` or
    `=` with its single quotes as characters, as bash expands it
    (`"${x:-'$V'}"`, #582). Inside a backtick substitution bash takes `\\$`
    for a `$` (`` `echo "\\$V"` ``): read as an expansion there (#582).
    What a `${...}` nested more than EXPANSION_DEPTH deep holds isn't read:
    the line is refused (`DeepCuts`, #597).
    """
    if text.count("${") > EXPANSION_DEPTH:
        text = noted_cut(text, without(text, deep_modifiers(text, heredoc)))
    return _shell_refs(text, mask, heredoc, 0)


def _shell_refs(text: str, mask: re.Pattern, heredoc: bool, depth: int) -> list[tuple[str, bool, bool]]:
    """`shell_refs` itself, `depth` `${...}` deep."""
    if depth > EXPANSION_DEPTH:
        noted_cut(text, "")
        return []
    text = SUMMARY_FILE.sub("", ENV_FILE.sub("", text))
    refs = []
    for m, end, literal in expansions(text, mask, heredoc, 0, len(text), {}):
        if m.re is not SHELL_REF:
            refs.append((m.group(1), True, False))
        elif m.group(2):
            refs.append((m.group(2), False, bool(m.group(1))))
            # `${x:-$y}`, `${x//pat/$y}`: the modifier expands too.
            refs += _shell_refs(text[m.start(3):end - 1], mask, literal, depth + 1)
        else:
            refs.append((m.group(4), False, False))
    return refs


def expansions(text: str, mask: re.Pattern, heredoc: bool, start: int, stop: int,
               ends: dict[int, int | None]) -> Iterator[tuple[re.Match, int, bool]]:
    """(match, end, literal) of every outermost expansion of `text[start:stop]` outside single quotes (`shell_refs`).

    The match is one of `mask` or of SHELL_REF; `literal`: a single quote in
    the modifier is a character. `ends` keeps where each `${` ends
    (`_brace_end`), for the levels read on the same text.
    """
    quote = None
    backtick = False
    i = start
    last_close = text.rfind("}", start, stop)
    while i < stop:
        c = text[i]
        if c == "\\" and backtick and text.startswith("$", i + 1):
            i += 1
            continue
        if c == "\\" and quote != "'":
            i += 2
            continue
        if c == "`":
            backtick = not backtick
        if c == "'" and quote is None and not heredoc:
            end = text.find("'", i + 1, stop)
            i = stop if end < 0 else end + 1
            continue
        if c == '"':
            quote = None if quote == '"' else '"'
        if c == "$":
            masked = mask.match(text, i, stop)
            if masked:
                yield masked, masked.end(), False
                i = masked.end()
                continue
            # A `${` nothing closes is no expansion, and isn't read to the end for it.
            m = SHELL_REF.match(text, i, stop) if i < last_close or not text.startswith("${", i) else None
            if m:
                end, literal = m.end(), False
                if m.group(2):
                    # The modifier is read to the `}` that closes it outside
                    # its quotes -- where none does, to the first `}`, as
                    # before #582.
                    close = ends[i] if i in ends else _brace_end(text, i, ends)
                    if close is not None and close <= stop:
                        end = max(end, close)
                    # Inside double quotes a `'` in the word of a `-`, `+`
                    # or `=` is a character: `"${x:-'$V'}"` expands `$V`.
                    literal = heredoc or (quote == '"' and DEFAULT_WORD.match(m.group(3)) is not None)
                yield m, end, literal
                i = end
                continue
        i += 1


# A `${name...}`, or a `$` that starts none left open.
WHOLE_REF = r"\$(?:\{#?[A-Za-z0-9_][^}]*\}|(?!\{#?[A-Za-z0-9_]))"
# What `shell_refs` reads of a line outside quotes in one go, up to where it is
# outside quotes again -- not a quote or a `${name` left open.
REF_PIECE = re.compile(rf"""[^\\'"$]+|\\.|'[^']*'|{WHOLE_REF}|"(?:[^\\"$]|\\.|{WHOLE_REF})*\"""", re.DOTALL)


def without_repeated_ends(text: str, spans: list[tuple[int, int]]) -> list[tuple[int, int]]:
    """The `spans` of a line `shell_refs` reads one after the other, but for those that only repeat the end of one before (#574).

    Every print of `echo "a" echo "b" ...` runs to the end of the statement,
    so the text of each ends the text of the one before: read once per print,
    a line of N prints took time and memory quadratic in N. An end is
    repeated where the longer span is read from outside quotes at the point
    the shorter one starts. Where the line doesn't show that -- a span leaves
    a quote or a `${` open, which the next one then goes on in, or writes the
    step summary, a text `shell_refs` drops -- all are kept.
    """
    starts: dict[int, list[int]] = {}
    for a, b in spans:
        starts.setdefault(b, []).append(a)
    if len(starts) == len(spans):
        return spans
    # Cut off from its `}` (`${x:-a;b}`) in a text without one, a `${` starts nothing.
    closes = any(text.find("}", min(begins), b) >= 0 for b, begins in starts.items())
    for b, begins in starts.items():
        at = sorted(begins)
        if SUMMARY_FILE.search(text, at[0], b) or ENV_FILE.search(text, at[0], b):
            return spans
        for i, stop in zip(at, [*at[1:], b]):
            while i < stop:
                piece = REF_PIECE.match(text, i, stop)
                if piece is None and (closes or text[i] != "$"):
                    return spans
                i = piece.end() if piece is not None else i + 1
    first: dict[int, int] = {}
    out = []
    for a, b in spans:
        if a < first.get(b, len(text) + 1):
            first[b] = a
            out.append((a, b))
    return out


def template_exprs(text: str, lang: str) -> list[str]:
    """Interpolated expressions of a Python f-string or t-string (PEP 750), or a JS template literal."""
    exprs = []
    opener = "${" if lang == "js" else "{"
    if lang == "py" and not re.search(r"\b[rR]?[fFtT][rR]?['\"]", text):
        return []
    if lang == "js" and "`" not in text:
        return []
    named = named_escapes(text) if lang == "py" else {}
    i = 0
    while True:
        i = text.find(opener, i)
        if i < 0:
            return exprs
        if i in named:
            i = named[i]  # `\N{...}`, a named character, not a field
            continue
        if lang == "py" and text.startswith("{{", i):
            i += 2
            continue
        start = i + len(opener)
        depth, j = 1, start
        while j < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[j], 0)
            j += 1
        expr = text[start:j - 1].strip()
        exprs.append(field_expr(expr) if lang == "py" else expr)
        if lang == "py":
            exprs += spec_fields(expr)
        i = j


FIELD_TAIL = re.compile(r"![rsa]\s*$|:(?![^\[]*\])")
SELF_DOCUMENTING = re.compile(r"(?<![=<>!:])=\s*$")
NAMED_CHARACTER = re.compile(r"\\N\{[A-Za-z0-9 -]+\}")


def field_expr(field: str) -> str:
    """The expression of a Python replacement field, as an ALLOWED entry names it.

    A format spec or conversion is dropped (`{x!r}`, `{x:>8}`), and so is the
    `=` of a self-documenting field (`{x=}`, `{x = !r}`), which prints the
    expression's text before its value; `==`, `<=`, `>=`, `!=` and `:=` stay.
    """
    expr = FIELD_TAIL.split(field.strip())[0]
    return SELF_DOCUMENTING.sub("", expr).strip()


def spec_fields(field: str) -> list[str]:
    """The expressions of the replacement fields nested in a Python field's format spec (#513).

    `{len(p):{p}}` formats with `p` as its spec: `p` sets the fill -- any
    character, a line end too -- and the width, so it is a value printed
    like any other. Node template literals have no spec.
    """
    tail = FIELD_TAIL.search(field.strip())
    if not tail:
        return []
    spec = field.strip()[tail.start():]
    out, i = [], 0
    while (i := spec.find("{", i)) >= 0:
        depth, j = 1, i + 1
        while j < len(spec) and depth:
            depth += {"{": 1, "}": -1}.get(spec[j], 0)
            j += 1
        out.append(field_expr(spec[i + 1:j - 1]))
        i = j
    return out


def named_escapes(text: str) -> dict[int, int]:
    """The `{` of every `\\N{...}` escape in a Python string literal that isn't raw, mapped to the index past its `}`.

    In an f-string or t-string that isn't raw `f"v\\N{LINE FEED}{x}"` has one
    field, `x`: the braces of a named character are no field (#511). A raw
    one's `\\N{x}` is a backslash, an `N` and the field `x`, as is a
    non-raw `\\\\N{x}` (an escaped backslash). A bytes literal has no
    named characters: `b"\\N{"` is a backslash, an `N` and a `{`, so its `{`
    is no escape and a field after the literal stays a field. An escape is
    a name of letters, digits, spaces and hyphens closed by `}` (Python's
    names and aliases); anything else -- a quote or the literal's end before
    the `}` -- is no escape, so its `{` is read as a field. A literal is read
    to its first closing quote, as `_literal_end` does.
    """
    spans: dict[int, int] = {}
    i = 0
    while i < len(text):
        quote = quote_open(text, i)
        if not quote or quote == "`":
            i += 1
            continue
        k = i
        while k > 0 and (text[k - 1].isalnum() or text[k - 1] == "_"):
            k -= 1
        prefix = text[k:i].lower()
        named = "r" not in prefix and "b" not in prefix
        i += len(quote)
        while i < len(text) and not text.startswith(quote, i):
            escape = NAMED_CHARACTER.match(text, i) if named else None
            if escape:
                spans[i + 2] = escape.end()
                i = escape.end()
                continue
            i += 2 if text[i] == "\\" else 1
        i += len(quote)
    return spans


def quote_open(text: str, i: int) -> str | None:
    """The quote a string literal opening at i ends at -- a Python triple quote, `'`, `"` or `` ` `` -- or None.

    A Python triple quote (three `'` or three `"`) is read as one, so a
    quote of the other kind or a lone one inside it doesn't end it (#511);
    a string prefix before it (`f`, `rb`, ...) is plain text to the scan.
    """
    if text.startswith(("'''", '"""'), i):
        return text[i:i + 3]
    return text[i] if text[i] in "'\"`" else None


def same_quote_field(text: str, start: int, end: int) -> bool:
    """A Python f-string or t-string in text[start:end] has a replacement field holding its own quote.

    Legal since Python 3.12 (PEP 701): `f"{d[")"]}"`, `f"{'''")'''}"`, and
    in a t-string (PEP 750, `t"{d[")"]}"`). The call scans end the f-string
    at that inner quote, so they misread where its call closes (#511). A
    `{{`/`}}` escape is text, and a field quoting with the other kind
    (`f"{d['k']}"`) is a form older Pythons know too. A backslash before a
    `{` doesn't escape it (`rf"\\{d[")"]}"`, `f"\\{x}"`): the field opens
    there all the same; only `\\N{...}` of a string that isn't raw is an
    escape (a named character), not a field.
    """
    i = start
    while i < end:
        quote = quote_open(text, i)
        if not quote or quote == "`":
            i += 1
            continue
        k = i
        while k > start and (text[k - 1].isalnum() or text[k - 1] == "_"):
            k -= 1
        prefix = text[k:i].lower()
        i += len(quote)
        if not (len(prefix) <= 2 and set(prefix) <= set("rbftu") and ("f" in prefix or "t" in prefix)):
            i = _literal_end(text, i, quote)
            continue
        depth = 0
        while i < end:
            if text[i] == "\\" and not depth and text.startswith("{", i + 1):
                i += 1  # the `{` opens a field all the same
                continue
            if text[i] == "\\" and not depth and "r" not in prefix and text.startswith("N{", i + 1):
                close = text.find("}", i)
                i = close + 1 if close >= 0 else end
                continue
            if text[i] == "\\":
                i += 2
                continue
            if text.startswith(quote, i):
                if depth:
                    return True
                i += len(quote)
                break
            if not depth and text.startswith(("{{", "}}"), i):
                i += 2
                continue
            inner = quote_open(text, i) if depth else None
            if inner:
                inner_end = _literal_end(text, i + len(inner), inner)
                if quote in text[i + len(inner):inner_end]:
                    return True
                i = inner_end
                continue
            depth = max(depth + {"{": 1, "}": -1}.get(text[i], 0), 0)
            i += 1
    return False


def comment_end(text: str, i: int, lang: str | None) -> int | None:
    """Index just past the comment that starts at i, outside a string; None if none starts there (#513).

    Python's `#` and Node's `//` run to the line end (which stays text),
    Node's `/* ... */` to its `*/` (or the end of the text). A Node `//` or
    `/*` counts only after a blank, a bracket or a separator, so
    one inside a regex literal (`/\\//`, `/[//]/`) is no comment. `lang` None
    reads no comments.
    """
    if lang == "py" and text[i] == "#":
        end = text.find("\n", i)
        return len(text) if end < 0 else end
    if lang == "js" and text.startswith(("//", "/*"), i) and (i == 0 or text[i - 1] in " \t\n,;(){}"):
        if text.startswith("//", i):
            end = text.find("\n", i)
            return len(text) if end < 0 else end
        end = text.find("*/", i + 2)
        return len(text) if end < 0 else end + 2
    return None


def call_args(text: str, opener_end: int, lang: str | None = None) -> list[str]:
    """Top-level arguments of the call whose `(` ends at opener_end.

    A line continuation (a backslash and its line end) outside a quote reads
    as a space, so an argument on a continued line is read as written:
    `file=sys.stderr`, `**kw` (#511). A comment (`comment_end`, read where
    `lang` is given) is dropped: a `)` or `,` in it ends nothing (#513).
    """
    args, depth, current, quote = [], 1, [], None
    i = opener_end
    while i < len(text) and depth:
        c = text[i]
        if not quote and text.startswith("\\\n", i):
            current.append(" ")
            i += 2
            continue
        if not quote and (skip := comment_end(text, i, lang)) is not None:
            i = skip
            continue
        if quote:
            if c == "\\":
                current.append(text[i:i + 2])
                i += 2
                continue
            if text.startswith(quote, i):
                current.append(quote)
                i += len(quote)
                quote = None
                continue
        elif quote_open(text, i):
            quote = quote_open(text, i)
            current.append(quote)
            i += len(quote)
            continue
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if not depth:
                break
        elif c == "," and depth == 1:
            args.append("".join(current).strip())
            current = []
            i += 1
            continue
        current.append(c)
        i += 1
    args.append("".join(current).strip())
    return [a for a in args if a]


def call_end(text: str, opener_end: int) -> int:
    """Index just past the `)` closing the call whose `(` ends at opener_end."""
    close = call_close(text, opener_end)
    return len(text) if close is None else close


def call_close(text: str, opener_end: int, lang: str | None = None) -> int | None:
    """Index just past the `)` closing the call whose `(` ends at opener_end; None if the text doesn't close it.

    A comment (`comment_end`, read where `lang` is given) is skipped: a `)` in
    it closes nothing (#513).
    """
    depth, quote, i = 1, None, opener_end
    while i < len(text):
        c = text[i]
        if not quote and (skip := comment_end(text, i, lang)) is not None:
            i = skip
            continue
        if quote:
            if c == "\\":
                i += 2
                continue
            if text.startswith(quote, i):
                i += len(quote)
                quote = None
                continue
        elif quote_open(text, i):
            quote = quote_open(text, i)
            i += len(quote)
            continue
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if not depth:
                return i + 1
        i += 1
    return None


def open_print(text: str, lang: str) -> int | None:
    """Where the arguments start of the print call on the text whose `)` isn't on it; None if all close."""
    last = 0
    for m in (PY_STRICT_PRINT if lang == "py" else JS_STRICT_PRINT).finditer(text):
        if m.start() < last:
            continue  # inside an earlier call
        close = call_close(text, m.end(), lang)
        if close is None:
            return m.end()
        last = close
    return None


def bracket_state(text: str, start: int, depth: int = 1, quote: str | None = None,
                  lang: str | None = None) -> tuple[int, str | None]:
    """Bracket depth and open quote after reading text[start:], from the given state; comments skipped (`lang`)."""
    i = start
    while i < len(text) and depth:
        c = text[i]
        if not quote and (skip := comment_end(text, i, lang)) is not None:
            i = skip
            continue
        if quote:
            if c == "\\":
                i += 2
                continue
            if text.startswith(quote, i):
                i += len(quote)
                quote = None
                continue
        elif quote_open(text, i):
            quote = quote_open(text, i)
            i += len(quote)
            continue
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        i += 1
    return depth, quote


@dataclass
class PrintCall:
    """One print call of a Python or Node line, as the strict reading takes it."""

    start: int  # where the call's name starts
    opener_end: int  # just past its `(`
    end: int  # just past its `)`, or the end of the text if it isn't closed there
    name: str  # `print`, `console.log`, ... with any space dropped
    args: list[str]
    keyword: dict[str, str]  # Python's keyword arguments: `file`, `end`, `sep`, `flush`
    to_stderr: bool  # by its name or a `file=` naming stderr
    # A `file=` the guard can't tell (or can't see: unclosed, `**`, a PEP 701
    # same-quote f-string field, text naming `stderr` or `file=` the parse
    # missed): stdout, stderr or a file.
    unknown: bool = False

    def reaches_log(self, stdout: bool) -> bool:
        """It prints to the log: to stderr, to a heredoc stdout read as the log (`stdout`), or -- unknown -- either."""
        return self.to_stderr or self.unknown or stdout

    def read_by(self, stdout: bool, stderr: bool) -> bool:
        """A reading of the stdout prints, the stderr prints or both takes this call.

        A call to an unknown stream is taken by either: it fails closed.
        """
        if self.unknown:
            return stdout or stderr
        return stderr if self.to_stderr else stdout


def file_stream(value: str) -> str:
    """Where a Python `file=` argument writes: `stdout`, `stderr` or `unknown`.

    Fails closed (#511): only `sys.stdout`/`sys.__stdout__` and `sys.stderr`/
    `sys.__stderr__` (in parentheses too) are told; anything else -- a file
    the heredoc opens (`open("out.txt", "w")`, or a name bound to one),
    `from sys import stderr`, `err = sys.stderr`, `sys.stderr if c else
    sys.stdout` -- is unknown, and read as stdout and as stderr both.
    """
    text = value.strip()
    while text.startswith("(") and call_close(text, 1) == len(text):
        text = text[1:-1].strip()
    bare = re.sub(r"\s+", "", text)
    if bare in ("sys.stdout", "sys.__stdout__"):
        return "stdout"
    if bare in ("sys.stderr", "sys.__stderr__"):
        return "stderr"
    return "unknown"


# A `file=` in the text of a Python print call, as its text backstop reads it (#511).
FILE_KEYWORD = re.compile(r"\bfile\s*=")


def call_region(text: str, lang: str, close: int | None) -> int:
    """Where the text a print call may span ends, for the text backstop (#511).

    Just before the next print call when only a `;` or space stands between
    the parsed close and it (`print(p); print("x", file=sys.stderr)`);
    anything else after the close -- an argument the scan misread as past it,
    a comment, an operator -- may be the call's own, so the region runs to
    the end of the joined text, as it does for a call not closed there.
    """
    if close is None:
        return len(text)
    following = (PY_STRICT_PRINT if lang == "py" else JS_STRICT_PRINT).search(text, close)
    stop = following.start() if following else len(text)
    return stop if text[close:stop].strip() in ("", ";") else len(text)


def print_calls(text: str, lang: str) -> list[PrintCall]:
    """Every print call on the text, outermost only (`print (` and every `console` method included).

    A Python print call is read fail-closed (#511) where the parse and the
    text can disagree: a call not closed in the joined text, one spreading
    `**` keyword arguments, or one whose close the scan can't trust -- an
    f-string or t-string field holding its own quote (PEP 701) -- may name
    any `file=`, so its stream is unknown. So is one whose text -- from its
    name to the end of `call_region` -- names `stderr` or a `file=` the
    parsed call doesn't read as `file=sys.stderr`: a stdout call (by
    default, or by `file=sys.stdout` where that text names `stderr` or a
    second `file=`) whose text says otherwise is read as reaching the log.
    Where that text runs past the parsed close, the call is taken to run to
    the end of it, the part past the close read as one more argument, a value.
    `sys.stderr.write` and `SystemExit` are stderr by their name.
    """
    calls: list[PrintCall] = []
    last = 0
    for m in (PY_STRICT_PRINT if lang == "py" else JS_STRICT_PRINT).finditer(text):
        if m.start() < last:
            continue  # inside an earlier call
        args = call_args(text, m.end(), lang)
        name = re.sub(r"\s+", "", m.group(1))
        close = call_close(text, m.end(), lang)
        same_quote = lang == "py" and same_quote_field(text, m.end(), len(text) if close is None else close)
        if same_quote:
            # The quote scan misreads such a field, so a `#` in it may read as
            # a comment and hide arguments: read them without comments too,
            # and end the call where that reading does (#513).
            args += [a for a in call_args(text, m.end()) if a not in args]
            close = call_close(text, m.end())
        keyword = {a.split("=", 1)[0].strip(): a.split("=", 1)[1].strip()
                   for a in args if lang == "py" and KEYWORD_ARG.match(a)}
        end = len(text) if close is None else close
        if lang == "py" and (close is None or any(a.startswith("**") for a in args) or same_quote):
            stream = "unknown"
        else:
            stream = file_stream(keyword["file"]) if "file" in keyword else "stdout"
        if lang == "py" and name not in STDERR_PRINTS and stream != "stderr":
            # The text backstop: any disagreement between the parse and the
            # text reads the call as reaching the log.
            region = call_region(text, lang, close)
            told = stream == "stdout" and "file" in keyword  # a recognised `file=sys.stdout`
            spoken = text[m.start():region]
            if re.search(r"\bstderr\b", spoken) or len(FILE_KEYWORD.findall(spoken)) > told:
                stream = "unknown"
                if region > end:
                    args = args + [text[end:region].strip()]
                    end = region
        calls.append(PrintCall(
            m.start(), m.end(), end, name, args, keyword,
            name in STDERR_PRINTS or stream == "stderr", stream == "unknown"))
        last = calls[-1].end
    return calls


# A Python keyword argument (`file=`, `end=`, `sep=`, `flush=`), not `==`.
KEYWORD_ARG = re.compile(r"^[A-Za-z_]+\s*=(?!=)")
# The mark an interpolated value leaves in the text a print call writes, and
# the escapes that write a line end (`\n`, `\x0a`, `\u000a`, `\012`, ...);
# Python's `\U0000000a` and `\N{...}` too, read by `line_ends`.
VALUE = "\x00"
LINE_END_ESCAPE = re.compile(
    r"\\(?:[nr]|x0[aAdD]|u000[aAdD]|u\{0*[aAdD]\}|0?1[25](?![0-7])|(U0000000[aAdD])|N\{([^{}]*)\})")


def line_ends(content: str, lang: str, data: bool = False) -> str:
    """A literal's content with every escape that writes a line end as a line end.

    Python's `\\U0000000a` and `\\N{...}` are escapes of Python only; a
    `\\N{...}` is one where its name resolves to a line feed or a carriage
    return as Python resolves it (#511): in any case and by an alias, so
    `\\N{line feed}`, `\\N{NEW LINE}`, `\\N{EOL}`, `\\N{END OF LINE}`, `\\N{nl}`
    and `\\N{cr}` are, `\\N{BULLET}` isn't. A bytes literal's (`data`)
    `\\N{...}` is no escape: `b"\\N{LINE FEED}"` writes it as written.
    """
    def end(m: re.Match[str]) -> str:
        if m.group(1) is None and m.group(2) is None:
            return "\n"
        if lang != "py":
            return m.group(0)
        if m.group(1) is not None:
            return "\n"
        if data:
            return m.group(0)
        try:
            char = unicodedata.lookup(m.group(2))
        except KeyError:
            return m.group(0)
        return "\n" if char in ("\n", "\r") else m.group(0)
    return LINE_END_ESCAPE.sub(end, content)
LITERAL_OPEN = re.compile("([rRbBfFtTuU]{0,2})('''|\"\"\"|['\"`])")
PERCENT_CONVERSION = re.compile(r"%(?:\([^)]*\))?[-#0 +]*(?:\*|[0-9]+)?(?:\.(?:\*|[0-9]+))?[diouxXeEfFgGcrsa]")
CONSOLE_CONVERSION = re.compile(r"%[sdifjoOc]")


def _literal_end(text: str, i: int, quote: str) -> int:
    """Index just past the literal whose content starts at i and ends at `quote`."""
    while i < len(text):
        if text[i] == "\\":
            i += 2
            continue
        if text.startswith(quote, i):
            return i + len(quote)
        if quote == "`" and text.startswith("${", i):
            depth, i = 1, i + 2
            while i < len(text) and depth:
                depth += {"{": 1, "}": -1}.get(text[i], 0)
                i += 1
            continue
        i += 1
    return len(text)


def _interpolated(content: str, lang: str, raw: bool = False) -> str:
    """An f-string's or template literal's content with every interpolation as VALUE.

    A `\\N{...}` of a Python f-string that isn't raw is a named character,
    kept as written, not a field (`named_escapes`). A self-documenting field
    (`{x=}`) prints its expression's text, then the value: `x=` and VALUE.
    """
    out, i = [], 0
    opener = "${" if lang == "js" else "{"
    while i < len(content):
        if content[i] == "\\" and lang == "js":
            out.append(content[i:i + 2])
            i += 2
            continue
        if content[i] == "\\" and lang == "py" and not raw:
            escape = NAMED_CHARACTER.match(content, i)
            stop = escape.end() if escape else i + 2 if content.startswith("\\", i + 1) else None
            if stop is not None:
                out.append(content[i:stop])
                i = stop
                continue
        if lang == "py" and content.startswith(("{{", "}}"), i):
            out.append(content[i])
            i += 2
            continue
        if content.startswith(opener, i):
            depth, start, i = 1, i + len(opener), i + len(opener)
            while i < len(content) and depth:
                depth += {"{": 1, "}": -1}.get(content[i], 0)
                i += 1
            head = FIELD_TAIL.split(content[start:i - 1])[0] if lang == "py" else ""
            out.append((head if SELF_DOCUMENTING.search(head) else "") + VALUE)
            continue
        out.append(content[i])
        i += 1
    return "".join(out)


def _top_level(text: str, i: int, stops: str) -> int:
    """Index of the first character of `stops` at bracket depth 0 from i, outside quotes; len(text) if none."""
    depth, quote = 0, None
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if text.startswith(quote, i):
                i += len(quote)
                quote = None
                continue
        elif quote_open(text, i):
            quote = quote_open(text, i)
            i += len(quote)
            continue
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
        elif c in stops and depth == 0:
            return i
        i += 1
    return len(text)


def printed_skeleton(expr: str, lang: str, console_format: bool = False) -> str:
    """The text an expression prints, literal parts as written and every value as VALUE.

    Read for the log's line-start rule: string literals (f-strings and
    template literals with their parts as VALUE), joined by `+`; a literal
    formatted by `%` or `.format(...)` -- or, as the first argument of a Node
    `console` call, by its own `%s`-style conversions -- has each conversion
    as VALUE; anything else is one VALUE. Line-end escapes become line ends.
    """
    out: list[str] = []
    text, i = expr.strip(), 0
    while i < len(text):
        if text[i].isspace() or text[i] == "+":
            i += 1
            continue
        lit = LITERAL_OPEN.match(text, i)
        if lit and (lang == "py" or not lit.group(1)) and (lang == "js" or lit.group(2) != "`"):
            prefix, quote = lit.group(1).lower(), lit.group(2)
            end = _literal_end(text, lit.end(), quote)
            closed = text.startswith(quote, end - len(quote)) and end - len(quote) >= lit.end()
            content = text[lit.end():end - len(quote)] if closed else text[lit.end():end]
            formatted = "f" in prefix or "t" in prefix or quote == "`"
            if formatted:
                content = _interpolated(content, lang, "r" in prefix)
            if "r" not in prefix:
                content = line_ends(content, lang, "b" in prefix)
            content = content.replace("\r", "\n")
            i = end
            rest = text[i:].lstrip()
            if not formatted and lang == "py" and rest.startswith(".format("):
                content = re.sub(r"(?<!\{)\{[^{}]*\}", VALUE, content)
                i = call_end(text, text.index(".format(", i) + len(".format("))
            elif not formatted and lang == "py" and rest.startswith("%") and not rest.startswith("%="):
                content = PERCENT_CONVERSION.sub(VALUE, content).replace("%%", "%")
                i = _top_level(text, text.index("%", i) + 1, "+")
            elif not formatted and console_format and not out:
                content = CONSOLE_CONVERSION.sub(VALUE, content)
            out.append(content)
            continue
        # Anything else -- a name, a call, an operator expression -- is a value.
        out.append(VALUE)
        i = max(_top_level(text, i, "+"), i + 1)
    return "".join(out)


def leading_print(call: PrintCall, lang: str) -> bool:
    """A log print call whose text begins a line with an interpolated value.

    The call's positional arguments are joined by its separator (a space, or
    Python's `sep=`); the line-start rule holds at the start of the text and
    after every line end in it. The call itself is taken to start a line.
    """
    positional = [a for a in call.args if not (lang == "py" and KEYWORD_ARG.match(a))]
    console = call.name.startswith("console")
    if lang == "py" and call.name == "print":
        sep = printed_skeleton(call.keyword["sep"], lang) if "sep" in call.keyword else " "
    else:
        sep = " " if console else ""
    printed = sep.join(printed_skeleton(arg, lang, console and n == 0) for n, arg in enumerate(positional))
    return any(line.lstrip().startswith(VALUE) for line in printed.split("\n"))


def single_literal(arg: str, lang: str) -> bool:
    """One string literal and nothing else; a template's or f-string's parts are read on their own."""
    prefix = r"[rRbBfFtTuU]{0,2}" if lang == "py" else ""
    quotes = ("'", '"') if lang == "py" else ("'", '"', "`")
    if lang == "py" and any(re.fullmatch(prefix + q * 3 + r"(?:(?!" + q * 3 + r")[^\\]|\\.)*" + q * 3, arg.strip(),
                                         re.DOTALL) for q in quotes):
        return True  # a triple-quoted one
    return any(re.fullmatch(prefix + q + r"(?:[^" + q + r"\\]|\\.)*" + q, arg.strip()) for q in quotes)


ATTRIBUTE = re.compile(r"\.[A-Za-z_][A-Za-z0-9_]*")


def expr_name(expr: str) -> str:
    """The name a finding gives a printed expression: its root name, or the whole expression.

    A name, or one followed only by attribute accesses, subscripts and calls
    (`x`, `a.b`, `x[0]`, `f(x)`), is named by its leading dotted name (`x`,
    `a.b`, `x`, `f`), the name an ALLOWED entry gives it. Anything else -- an
    operator expression (`total + p`, `x % p`, `p or ""`, `a if c else b`),
    a literal followed by more (`f"v" + p`, `"{}".format(p)`) -- is named
    whole (#511), so an ALLOWED entry for its first name doesn't cover it.
    """
    text = expr.strip()
    root = re.match(r"[A-Za-z_][A-Za-z0-9_.]*", text)
    if not root:
        return text
    i = root.end()
    while i < len(text):
        if text[i] in "([":
            close = call_close(text, i + 1)
            if close is None:
                return text
            i = close
        elif attr := ATTRIBUTE.match(text, i):
            i = attr.end()
        else:
            return text
    return root.group(0)


def whole_call(expr: str, names: tuple[str, ...]) -> bool:
    """The expression is one call of one of `names`, closed at its very end."""
    text = expr.strip()
    m = re.match(r"^(?:" + "|".join(map(re.escape, names)) + r")\(", text)
    if not m:
        return False
    depth, quote, i = 0, None, m.end() - 1
    while i < len(text):
        c = text[i]
        if quote:
            if c == "\\":
                i += 2
                continue
            if text.startswith(quote, i):
                i += len(quote)
                quote = None
                continue
        elif quote_open(text, i):
            quote = quote_open(text, i)
            i += len(quote)
            continue
        elif c in "([{":
            depth += 1
        elif c in ")]}":
            depth -= 1
            if depth == 0:
                return i == len(text) - 1
        i += 1
    return False


def subshell_statement(statement: str, bare: str) -> str:
    """A statement inside a one-line subshell, the subshell's `(` before it and `)` after it blanked (#520).

    Only a `(` at its start (not `((`) and a `)` at its end, read on the
    unquoted text (`bare`), so a substitution's parentheses stay.
    """
    start = 0
    while start < len(statement) and (statement[start].isspace() or (
            bare[start] == "(" and bare[start + 1:start + 2] != "(")):
        start += 1
    end = len(statement)
    while end > start and (statement[end - 1].isspace() or bare[end - 1] == ")"):
        end -= 1
    return " " * start + statement[start:end] + " " * (len(statement) - end)


@dataclass
class Uses:
    """What the ALLOWED entries did in the readings of a body, and which of them suppress a finding (#576).

    By the finding in question: its raw line, the rule that asks and the name
    it would report. Those are the same in every reading, a unit's number
    isn't. The rule belongs to it: an entry for the log is used on a line the
    summary rule refuses for the same name.
    """

    freed: list[tuple[tuple[int, str, str], frozenset[Allowed]]] = field(default_factory=list)
    refused: set[tuple[int, str, str]] = field(default_factory=set)

    def suppressing(self) -> set[Allowed]:
        """The entries that applied to a finding no reading reports."""
        return {entry for question, entries in self.freed if question not in self.refused for entry in entries}


# `exit` or `return` defined as a function, switched off or open to aliases
# (#586, `Holding.leaves`): then neither need leave.
LEAVE_REBIND = re.compile(
    r"""\bfunction\s+(?:exit|return)(?![^\s({])|(?<![^\s;&|{}()!`])(?:exit|return)\s*\(\s*\)"""
    r"""|\b(?:expand_aliases|posix|POSIXLY_CORRECT)\b|\benable\b""")
# The options of a declaration builtin that leave its assignment one of the
# value as written (#586, `Holding.assigning`): not `-n` (a reference),
# `-i` (arithmetic), `-p`/`-f`/`-F` (no assignment) or `+...`.
DECLARE_OPTIONS = {"declare": "aAgrltux", "typeset": "aAgrltux", "local": "aArltux", "export": "", "readonly": ""}
# How many blocks deep `Holding.sets` reads a compound (#586).
HOLDING_DEPTH = 100


def quote_in_expansion_pattern(text: str) -> bool:
    """A `'` in a `${...}` inside double quotes (#586, independent review).

    bash (not in POSIX mode) opens a single quote there after `#`, `%`, `/`,
    `^` or `,` (`: "${u#'}"`), which `unquoted` reads as a literal: what
    follows, over lines too, is quoted text to bash and code to the guard.
    Read wherever such a quote doesn't close on its line or holds a `"`,
    whatever the operator (fail closed); one that does is read as bash
    reads it since #582 (`"${x#'$V'}"`, `"${x:?'}$V'}"`). The line is read
    as bash nests it: a `$(...)`, `$((...))` or backtick inside a double
    quote starts quoting anew (a `"` there opens one, a `'` quotes), and
    `$'` starts an ANSI-C quote only after an odd run of unescaped `$`
    (`$$'` is the PID and a plain quote); a backtick substitution ends at
    its next backtick. The flat readings of earlier rounds count too.
    """
    if "'" not in text or "${" not in text:
        return False
    # Read as bash nests it, and flat as before (`$'` as ANSI-C everywhere,
    # nowhere, or in the pattern only): any reading that finds one counts,
    # so no misread of one reader passes the line (fail closed).
    return _nested_quote_in_pattern(text) or any(
        _flat_quote_in_pattern(text, plain, pattern) for plain, pattern in ((True, True), (False, False), (False, True)))


def _flat_quote_in_pattern(text: str, plain_ansi: bool, pattern_ansi: bool) -> bool:
    """`quote_in_expansion_pattern` without substitutions: `"` and `${` frames only."""
    stack: list[str] = []
    at = 0
    while at < len(text):
        c = text[at]
        if c == "\\":
            at += 2
            continue
        in_pattern = '"' in stack and stack[-1] == "{"
        ansi = at > 0 and text[at - 1] == "$"
        if c == "'" and not in_pattern and not (stack and stack[-1] == '"'):
            end = at + 1
            while end < len(text) and text[end] != "'":
                end += 2 if plain_ansi and ansi and text[end] == "\\" else 1
            if end >= len(text):
                return False
            at = end + 1
            continue
        if c == '"':
            if stack and stack[-1] == '"':
                stack.pop()
            else:
                stack.append('"')
        elif text.startswith("${", at):
            stack.append("{")
            at += 1
        elif c == "}" and stack and stack[-1] == "{":
            stack.pop()
        elif c == "'" and in_pattern:
            end = at + 1
            while end < len(text) and text[end] != "'":
                end += 2 if pattern_ansi and ansi and text[end] == "\\" else 1
            if end >= len(text) or '"' in text[at + 1:end]:
                return True
            at = end
        at += 1
    return False


def _nested_quote_in_pattern(text: str) -> bool:
    """`quote_in_expansion_pattern` as bash nests the line."""
    stack: list[str] = []  # `"` double quote, `{` expansion, `(` substitution or paren
    dollars = 0  # unescaped `$` right before `at`
    at = 0

    def quote_end(start: int, ansi: bool) -> int:
        """Where the single quote opened at `start` closes, len(text) if not on this line."""
        end = start + 1
        while end < len(text) and text[end] != "'":
            end += 2 if ansi and text[end] == "\\" else 1
        return min(end, len(text))

    while at < len(text):
        c = text[at]
        ansi = dollars % 2 == 1
        dollars = 0
        if c == "\\":
            at += 2
            continue
        # The frame quoting depends on: the innermost `"` or substitution.
        frame = next((f for f in reversed(stack) if f != "{"), "")
        in_pattern = frame == '"' and bool(stack) and stack[-1] == "{"
        if c == "'":
            if stack and stack[-1] == '"':
                pass  # a character in double quotes
            elif in_pattern:
                # A quote bash closes in the expansion, holding nothing the
                # guard reads otherwise (`"${s//$'\x01'/'&#'}"`), is read alike.
                end = quote_end(at, ansi)
                if end >= len(text) or '"' in text[at + 1:end]:
                    return True
                at = end
            else:
                end = quote_end(at, ansi)  # a quote bash and the guard read alike
                if end >= len(text):
                    return False
                at = end
        elif c == '"':
            if stack and stack[-1] == '"':
                stack.pop()
            else:
                stack.append('"')
        elif c == "$":
            if text.startswith("${", at):
                stack.append("{")
                at += 1
            elif text.startswith("$(", at):
                stack.append("(")
                at += 1
            else:
                dollars = 1
                while at + dollars < len(text) and text[at + dollars] == "$":
                    dollars += 1
                at += dollars
                if dollars % 2 == 1 and dollars > 1 and at < len(text) and text[at] in "{(":
                    # `$$${`: the PID, then an expansion or a substitution.
                    stack.append("{" if text[at] == "{" else "(")
                    dollars = 0
                    at += 1
                continue
        elif c == "`":
            # bash ends a backtick substitution at the next unescaped
            # backtick, whatever quotes stand inside; its text is read again
            # when it runs, so nothing in it quotes past it.
            end = at + 1
            while end < len(text) and text[end] != "`":
                end += 2 if text[end] == "\\" else 1
            if end >= len(text):
                return False
            at = end
        elif c == "(" and frame == "(":
            stack.append("(")
        elif c == ")" and stack and stack[-1] == "(":
            stack.pop()
        elif c == "}" and stack and stack[-1] == "{":
            stack.pop()
        at += 1
    return False


class Holding:
    """Where an assignment to a name holds: what `Checker`'s constant rules and `file_target_names` read (#586).

    `joins`: where a `$(` (or a quote) left open goes on over lines, so that
    `blocks_of` attributes no block, the body is read once more with each
    such run as one line (`joined_runs`): the run's later lines are blank
    there, and a use on one of them is read where the run starts.
    """

    def __init__(self, units: list[Logical], blocks: Blocks, assigned: dict[str, list[tuple[int, str | None]]],
                 joins: bool = False) -> None:
        self.units = units
        self.blocks = blocks
        self.assigned = assigned
        self.inner: dict[int, tuple[int, int]] = {}  # a run's later line: (the run's unit, its statement there)
        if joins and not blocks.ok:
            joined = joined_runs(units)
            if joined is not None:
                self.units, self.inner = joined
                self.blocks = blocks_of(self.units)
        self._assigning: dict[tuple[str, int], list[tuple[int, list[str | None], bool, bool]]] = {}
        self._held: dict[tuple[str, int], bool] = {}
        self._sets: dict[tuple[str, int, bool], bool] = {}
        # The statements that always assign a name, in order, by the block each
        # stands in directly (None: in none), and by the block around it each
        # block that holds one, with the first it holds (`places`, #594).
        self._places: dict[str, tuple[dict[int | None, list[tuple[int, int]]],
                                      dict[int | None, dict[int, tuple[int, int]]]]] = {}
        self._holds_from: dict[tuple[str, int | None, bool], tuple[int, int] | None] = {}
        self._rebound: bool | None = None  # `exit` or `return` may not leave (`leaves`)
        self._misquoted: bool | None = None  # bash opens a quote the guard doesn't (`quote_in_expansion_pattern`)
        self._carried: dict[int, str] = {}
        self._tree: tuple[dict[int, list[int]], dict[int, list[tuple[int, int]]], dict[int, tuple[int, ...]]] | None = None

    def carried(self, j: int) -> str:
        """The list operator the shell line before unit j ends with, which the statement starting j continues."""
        if j in self._carried:
            return self._carried[j]
        carried = ""
        for p in range(j - 1, -1, -1):
            previous = self.blocks.segments.get(p)
            if previous is None or not any(seg[1].strip() or seg[2] for seg in previous):
                continue  # not a shell statement line (heredoc text, comment, blank)
            if len(previous) > 1 and not previous[-1][1].strip() and previous[-2][2] in ("&&", "||", "|"):
                carried = previous[-2][2]  # `cmd &` ends its list: the next line runs anyway
            elif (len(previous) > 2 and not previous[-1][1].strip() and previous[-2][2] == "&"
                  and not previous[-2][0].strip() and previous[-3][2] == "|"):
                carried = "|"  # `cmd |&`, which `statements_of` splits into `|` and `&`: a pipe
            break
        self._carried[j] = carried
        return carried

    def runs(self, j: int, i: int, carried: str | None = None) -> bool:
        """Statement i of unit j runs whenever the one before it does, in the same shell: no `&&`, `||`, `|` or `&` around it."""
        segments = self.blocks.segments[j]
        before = segments[i - 1][2] if i else (self.carried(j) if carried is None else carried)
        return before not in ("&&", "||", "|", "&") and segments[i][2] not in ("|", "&")

    def assigning(self, name: str, j: int) -> list[tuple[int, list[str | None], bool, bool]]:
        """(statement, right-hand sides, always, single) of each statement on unit j that assigns `name`, in order.

        `always`: the statement is assignment words alone (`x=a`, `a=1
        x=2`, `export x=a`), and it runs whenever the statements before it
        in its blocks do and in the shell they run in (`_mask_statement`);
        `single`: so, and the assignment to `name` is its one word. One in
        a backtick substitution is listed with no right-hand side and
        neither.
        """
        key = (name, j)
        if key in self._assigning:
            return self._assigning[key]
        out: list[tuple[int, list[str | None], bool, bool]] = []
        self._assigning[key] = out
        segments = self.blocks.segments.get(j)
        if segments is None:
            return out
        carried = self.carried(j)
        # Where a backtick substitution stands on the line (`quote_joined`
        # reads one over lines as one unit, #520): a statement in it runs in
        # a subshell, so an assignment there masks nothing outside.
        code = code_of(self.units[j].text)
        inside = [a != b for a, b in zip(unquoted(code, "\x00", backticks=True), unquoted(code, "\x00"))] \
            if "`" in code else []
        at = 0
        for i, (text, _, separator) in enumerate(segments):
            start, at = at + len(text) - len(text.lstrip()), at + len(text) + len(separator)
            if start < len(inside) and inside[start]:
                if any(n == name for n, _ in assignments(Logical(j, text.strip(), "sh"))):
                    out.append((i, [None], False, False))
                continue
            statement = text.strip()
            while True:
                words = statement.split(None, 1)
                if not words or words[0] not in ("then", "else", "elif", "do", "if", "while", "until", "!", "{"):
                    break
                statement = words[1] if len(words) > 1 else ""
            own = [rhs for n, rhs in assignments(Logical(j, statement, "sh")) if n == name]
            if not own:
                continue
            whole = ASSIGNMENT.match(statement)
            runs = self.runs(j, i, carried)
            # Assignment words alone (`a=1 x=2`): each sets its name.
            chain = [whole] if whole else []
            while chain and (more := CHAINED.match(statement, chain[-1].end())) is not None:
                chain.append(more)
            single = bool(whole and whole.group(1) == name and whole.end() == len(statement))
            words = bool(chain) and chain[-1].end() == len(statement) and any(c.group(1) == name for c in chain)
            if re.search(r"(?<![\w$])" + re.escape(name) + r"(\[.*?\]\+?|\+)=", statement):
                # `x+=a` keeps the value before it, `x[1]=a` sets no `$x`
                # (any subscript, nested ones too: `x[1+a[0]]=b`).
                words = single = False
            declared = statement.split()[:1]
            if declared == ["local"] and not any(block in self.blocks.functions for block in self.blocks.paths[j][i]):
                runs = False  # `local` outside a function fails, and without `-e` the shell goes on
            if declared and declared[0] in DECLARE_OPTIONS and any(
                    option[:1] != "-" or len(option) < 2 or set(option[1:]) - set(DECLARE_OPTIONS[declared[0]])
                    for option in re.findall(r"(?<=\s)[-+]\S*", statement[:chain[0].start(1)] if chain else statement)):
                # An option that assigns otherwise (`-n`, `-i`) or not at all
                # (`-p`, `-f`), or fails: the name may keep its value.
                runs = False
            out.append((i, own, runs and words, runs and single))
        return out

    def tree(self) -> tuple[dict[int, list[int]], dict[int, list[tuple[int, int]]], dict[int, tuple[int, ...]]]:
        """The blocks each block holds, the statements each holds directly, in order, and the blocks around each block."""
        if self._tree is None:
            children: dict[int, list[int]] = {}
            direct: dict[int, list[tuple[int, int]]] = {}
            around: dict[int, tuple[int, ...]] = {}
            for j in sorted(self.blocks.paths):
                for i, path in enumerate(self.blocks.paths[j]):
                    for depth, block in enumerate(path):
                        if block not in around:
                            around[block] = path[:depth]
                            if depth:
                                children.setdefault(path[depth - 1], []).append(block)
                    if path:
                        direct.setdefault(path[-1], []).append((j, i))
            self._tree = children, direct, around
        return self._tree

    def statement(self, j: int, i: int) -> str:
        """Statement i of unit j, unquoted, its leading reserved words dropped."""
        words = self.blocks.segments[j][i][1].split()
        while words and words[0] in ("then", "else", "elif", "do", "if", "while", "until", "!", "{"):
            words.pop(0)
        return " ".join(words)

    def sets(self, name: str, block: int, nested: bool = False) -> bool:
        """An `if` with an `else`, or a `case` with a `*` pattern, that sets `name` in every branch or arm (#586).

        The compound runs whenever the statement before it does and in the
        same shell (`runs` at its opener and its closer), and each branch
        or arm -- each arm with a pattern, every one of them, one of which
        is `*` -- holds, as a statement of its own (not in a group, a loop
        or another block of it), an assignment that always runs
        (`assigning`), an `exit` or a `return` that leaves there (`leaves`),
        or such a compound. Any
        other compound -- an `if` without `else`, a `case` without `*`, a
        loop, which may run no pass, a group or a subshell -- sets nothing
        for the lines after it, nor does one standing deeper than
        HOLDING_DEPTH blocks (failing closed, in bounded recursion).
        """
        key = (name, block, nested)
        if key in self._sets:
            return self._sets[key]
        self._sets[key] = False
        kind = self.blocks.kinds[block]
        _, _, around = self.tree()
        # A function's body runs where the function is called (`f() if ...`).
        if len(around[block]) > HOLDING_DEPTH or kind not in ("if", "case") or block in self.blocks.functions or block not in self.blocks.opened or block not in self.blocks.closed:
            return False
        if not self.runs(*self.blocks.opened[block]) or not self.runs(*self.blocks.closed[block]):
            return False
        children, direct, _ = self.tree()
        parts = [b for b in children.get(block, []) if self.blocks.kinds[b] == ("branch" if kind == "if" else "arm")]
        if not parts:
            return False
        if kind == "if":
            opener = [self.blocks.segments[j][i][1].split()[:1] for j, i in (self.blocks.opened[b] for b in parts)]
            if ["else"] not in opener:
                return False
        else:
            patterns = {b: self.pattern(b) for b in parts}
            parts = [b for b in parts if patterns[b] is not None]
            if not any("*" in patterns[b] for b in parts):
                return False
        for b in parts:
            own = direct.get(b, [])
            if not (any(self.leaves(j, i) for j, i in own)
                    or any(always and s == i and not (nested and self.scoped(j, i))
                           for j, i in own for s, _, always, _ in self.assigning(name, j))
                    or any(self.sets(name, c, nested) for c in children.get(b, []))):
                return False
        self._sets[key] = True
        return True

    def leaves(self, j: int, i: int) -> bool:
        """Statement i of unit j is an `exit`, or a `return` in a function body, that always runs where it stands.

        A `return` outside a function fails and the shell goes on (without
        `-e`, or where `set +e` is in effect), so it leaves nothing there.
        """
        if self._rebound is None:
            # `exit` or `return` defined anew, switched off or aliased (as
            # CHECK_REBIND reads it for `Checks`): it may return.
            self._rebound = any(LEAVE_REBIND.search(text) or LEAVE_REBIND.search(dequoted(text))
                                for text in (u.text for u in self.units if u.lang == "sh" and not is_comment(u.text)))
        word = self.statement(j, i).split()[:1]
        return not self._rebound and self.runs(j, i) and (word == ["exit"] or word == ["return"] and any(
            block in self.blocks.functions for block in self.blocks.paths[j][i]))

    def pattern(self, arm: int) -> set[str] | None:
        """The words of the pattern a `case` arm starts with, unquoted, None for the arm `;;` opens before `esac`.

        A pattern the guard can't read -- quoted (its words blank), a
        `$(...)`, an arm opened by `(` -- is an empty word: no `*`, and the
        arm counts as one that must set the name.
        """
        _, direct, _ = self.tree()
        for j, i in direct.get(arm, []):
            text, bare, separator = self.blocks.segments[j][i]
            words = bare.split()
            if words[:1] == ["esac"]:
                return None
            if separator == ")":
                # The pattern as written, after the `in` `bare` finds (the
                # subject's quotes are blanks there): one with a quote, an
                # escape or an expansion is read as no `*` at all, as `*"x"`,
                # `'a|*'` or `\|*` aren't `*` to bash.
                start = 0
                if words[:1] == ["case"]:
                    found = re.search(r"\sin(?=\s|$)", bare)
                    if found is None or len(bare) != len(text):
                        return {""}
                    start = found.end()
                raw = text[start:]
                if any(c in raw for c in "'\"\\$`"):
                    return {""}
                return {w.strip() for w in raw.split("|")}
            if words[:1] != ["case"] and (words or separator not in ("", ";", "&")):
                break
        return {""}

    def held(self, name: str, k: int) -> bool:
        """An assignment to `name` runs before every use of it on unit k, whenever that use runs (#586).

        A name the step's `env:` doesn't set may hold any value where the body
        hasn't set it yet: an earlier step's `$GITHUB_ENV` line sets it for
        this step (`f=/dev/stderr`). So the constant rule and the file-target
        trust need an assignment that holds where the name is used, not one
        anywhere in the body: one before the use -- an earlier line, or an
        earlier statement of the line --, that always runs (`assigning`: no
        `cond && x=a`, `cond || x=a`, pipeline element, background job, a
        prefix of a command or a backtick), in blocks that all enclose the
        use (`Blocks`); or an `if` with an `else` or a `case` with a `*` arm
        before the use, in blocks that all enclose it, that sets the name in
        every branch (`sets`). So it holds:

          * not after the use, in a loop either: a loop body's assignment
            holds for its lines below it, not for those above it, which the
            first pass reads before it runs;
          * not from a branch, a case arm, a loop body, a group or a subshell
            the use is outside of, but from a compound every branch of which
            sets it;
          * for a function body's lines where it stands before the
            definition, in blocks around it: the body runs where it is
            called, after its definition. One after the definition doesn't
            hold for the body, even where every call follows it -- the guard
            doesn't follow calls (fail closed); nor does one in a function
            body for a use outside it.

        A heredoc's lines are a use by the statement of their opening line
        that holds a `<<`. Where the blocks can't be attributed nothing holds.
        """
        key = (name, k)
        if key in self._held:
            return self._held[key]
        self._held[key] = False
        if self._misquoted is None:
            self._misquoted = any(quote_in_expansion_pattern(u.text) for u in self.units if u.lang == "sh")
        if not self.blocks.ok or self._misquoted:
            return False
        unit = self.units[k]
        heredoc = unit.lang == "sh-heredoc"
        at = unit.origin if heredoc else k
        if at in self.inner:
            at, first = self.inner[at]
        else:
            first = -1
        segments = self.blocks.segments.get(at)
        if unit.lang not in ("sh", "sh-heredoc") or segments is None:
            return False
        if first >= 0:
            # A run's later line: the run's own statement, or one after it
            # closes on that line.
            uses: list[int] = list(range(first, len(segments)))
        if first < 0:
            if heredoc:
                uses = [i for i, seg in enumerate(segments) if "<<" in seg[1]]
            else:
                uses = [i for i, seg in enumerate(segments) if any(ref == name for ref, _, _ in shell_refs(seg[0]))]
            uses = uses or list(range(len(segments)))
        for i in uses:
            # A trap's text runs later, an `eval`'s may define a function:
            # a function's local around it may be gone by then.
            deferred = self.statement(at, i).split()[:1] in (["trap"], ["eval"])
            if not self.dominated(name, (at, i), deferred):
                return False
        self._held[key] = True
        return True

    def places(self, name: str) -> tuple[dict[int | None, list[tuple[int, int]]],
                                         dict[int | None, dict[int, tuple[int, int]]]]:
        """`_places` of `name`, read once."""
        if name not in self._places:
            direct: dict[int | None, list[tuple[int, int]]] = {}
            within: dict[int | None, dict[int, tuple[int, int]]] = {}
            # Each unit once: `assigning` lists all its assignments to the name.
            assigned = {self.inner.get(j, (j,))[0] for j, _ in self.assigned.get(name, [])}
            for event in sorted((j, s) for j in assigned for s, _, always, _ in self.assigning(name, j) if always):
                path = self.blocks.paths[event[0]][event[1]]
                direct.setdefault(path[-1] if path else None, []).append(event)
                for d in range(len(path) - 1, -1, -1):
                    held = within.setdefault(path[d - 1] if d else None, {})
                    if path[d] in held:
                        break  # so are the blocks around it
                    held[path[d]] = event
            self._places[name] = direct, within
        return self._places[name]

    def holds_from(self, name: str, block: int | None, nested: bool) -> tuple[int, int] | None:
        """The first statement below which `name` is set for a use inside `block` (None: anywhere), by what stands directly in it.

        That is an event, or the closer of an `if` or a `case` that `sets`
        the name. `nested`: a function's local doesn't hold for the use. Read
        once, not once per use, each of which walked back over the events in
        blocks that hold nothing for it (#594).
        """
        key = (name, block, nested)
        if key not in self._holds_from:
            direct, within = self.places(name)
            first = next((e for e in direct.get(block, []) if not (nested and self.scoped(*e))), None)
            for inner, event in within.get(block, {}).items():
                if self.blocks.kinds[inner] not in ("if", "case") or inner not in self.blocks.closed:
                    continue
                at = max(event, self.blocks.closed[inner])
                if (first is None or at < first) and self.sets(name, inner, nested):
                    first = at
            self._holds_from[key] = first
        return self._holds_from[key]

    def dominated(self, name: str, use: tuple[int, int], deferred: bool = False) -> bool:
        """An event before the statement `use` holds for it: its blocks all enclose the use, or the compound it is in does and `sets` the name.

        Blocks nest, so an event's path and the use's share a prefix; the
        one compound that can hold for the use is the block where they part
        -- an outer one encloses the use, an inner one isn't enclosed by
        the use's blocks. So each block around the use is asked for what
        stands directly in it (`holds_from`), from the innermost out.
        """
        # A function's local ends when it returns: it doesn't hold in the
        # body of a function defined in it, called later (#586).
        nested = deferred
        for block in (*reversed(self.blocks.paths[use[0]][use[1]]), None):
            first = self.holds_from(name, block, nested)
            if first is not None and first < use:
                return True
            nested = nested or block in self.blocks.functions
        return False

    def scoped(self, j: int, i: int) -> bool:
        """Statement i of unit j declares a function's local: `local`, or `declare`/`typeset` without `-g`, in a function body."""
        words = self.statement(j, i).split()
        return bool(words) and words[0] in ("local", "declare", "typeset") \
            and not any(w.startswith("-") and "g" in w for w in words[1:] if "=" not in w) \
            and any(block in self.blocks.functions for block in self.blocks.paths[j][i])


def joined_runs(units: list[Logical]) -> tuple[list[Logical], dict[int, tuple[int, int]]] | None:
    """The units with each run of shell lines a quote or a `$(` goes on over joined into its first (`Holding`).

    The run's later lines are blank, each mapped to (the run's first unit,
    its statement there that the open quote or `$(` is in). None where a
    run doesn't close, or holds a line that isn't shell code.
    """
    out = list(units)
    inner: dict[int, tuple[int, int]] = {}
    k = 0
    while k < len(units):
        unit = units[k]
        if unit.lang != "sh" or is_comment(unit.text) or not open_contexts(unit.text):
            k += 1
            continue
        stack = open_contexts(unit.text)
        texts = [unit.text]
        end = k
        while stack:
            end += 1
            if end >= len(units) or units[end].lang != "sh":
                return None
            texts.append(units[end].text)
            stack = open_contexts(units[end].text, stack)
        joined = "\n".join(texts)
        out[k] = Logical(unit.index, joined, "sh")
        segments = statements_of(code_of(joined))
        offset, at, first = len(unit.text), 0, len(segments) - 1
        for i, (text, _, separator) in enumerate(segments):
            at += len(text) + len(separator)
            if at > offset:
                first = i
                break
        for j in range(k + 1, end + 1):
            out[j] = Logical(units[j].index, "", "sh")
            inner[j] = (k, first)
        k = end + 1
    return out, inner


class Checker:
    """Decides, for one run body, whether a name on a sink line is clean."""

    def __init__(self, body: Body, siblings: list[Body], entries: tuple[Allowed, ...], used: set[Allowed]):
        self.body = body
        self.siblings = siblings
        self.entries = entries
        # The entries that applied since the last answer (`answered`), and
        # what they did in this reading.
        self.used = used
        self.uses = Uses()
        self.units = logical_lines(body.lines)
        inherit_group_dest(self.units)
        # Prints whose statement goes on over an open quote's line end, and
        # the lines it goes on over (#520).
        self.continued = quote_continuations(self.units)
        self.continuation_of = {j: continued for continued in self.continued.values() for j, _ in continued.lines}
        # `redirected_groups` of the units, read once: it reads only their
        # text and language, which nothing changes after `inherit_group_dest`,
        # and the file targets, which hold for the whole body (#523). Lines of
        # a group or compound into an env file (`printed_segment`).
        self.groups = redirected_groups(self.units)
        self.envfile_groups = self.groups[1]
        self.closed = ClosedGroups(self.units)  # reads the units it is asked for (`sunk_whole`)
        self._consumed: dict[int, list[tuple[int, int]]] | None = None
        self._aliased: dict[int, list[tuple[int, str]]] | None = None
        self._heredoc_ids = list(range(len(self.units)))
        for j in range(1, len(self.units)):
            if self.units[j - 1].lang == self.units[j].lang:
                self._heredoc_ids[j] = self._heredoc_ids[j - 1]
        # `bindings` of the body, read once for an entry's `assigned` (#520).
        self._bindings: tuple[bool, list] | None = None
        # The unit an entry's `assigned` stands on, by entry and name, and the
        # shell units by their text, for an entry's `line` (#574).
        self._assigned_at: dict[tuple[Allowed, str], int | None] = {}
        self._lines: dict[str, list[int]] | None = None
        # Where an entry's `after` check ends, read once per check text (#558).
        self._after_ends: dict[str, int | None] = {}
        # The refusals' lines by the name they read, and the unit the first
        # that holds for a name ends at (`refused_before`, #564).
        self._refusals: dict[str, list[int]] | None = None
        self._refused_from: dict[str, int] = {}
        # A binder names its target at run time, a command word is built at
        # run time, an alias is defined, or a trap runs code built at run
        # time or an `eval` or trap code nested beyond EVAL_DEPTH
        # (`Bindings.rebound`, #520): any name may be set anywhere, so no
        # assignment the guard reads makes a name constant. (An `eval` of
        # text with an expansion is refused unless every name it expands is
        # constant, `eval_names`: its code is then constant too.)
        self.rebound = bindings(self.units).rebound
        self.assigned: dict[str, list[tuple[int, str | None]]] = {}
        # An assignment whose quote goes on over an expansion is unknown (#520).
        unknown = open_assignments(self.units)
        for j, unit in enumerate(self.units):
            for name, rhs in assignments(unit):
                self.assigned.setdefault(name, []).append((j, None if j in unknown else rhs))
            # What `Bindings` reads besides (#520): a binder's target, quoted
            # or not read by `assignments` (`declare -g "x=$V"`), an `eval`'s
            # or a trap's assignment, `read "x"`, `printf -v x` -- unknown.
            if unit.lang == "sh" and not is_comment(unit.text):
                extra = Bindings()
                seen = frozenset(name for name, _ in assignments(unit))
                for statement, _, _ in statements_of(code_of(unit.text)):
                    extra.read_statement(statement, seen=seen)
                for name in extra.assigned:
                    self.assigned.setdefault(name, []).append((j, None))
        self.shell_shown = any(u.lang == "sh" and u.text.strip() == SHELL_SHOWN for u in self.units) \
            and not any(u.lang == "sh" and u.text.strip() != SHELL_SHOWN and not is_comment(u.text)
                        and rebinds(u.text, SHELL_SHOWN_REBIND) for u in self.units)
        self.blocks = blocks_of(self.units)
        self._mask_paths: dict[tuple[str, int], tuple[int, ...] | None] = {}
        self.holding = Holding(self.units, self.blocks, self.assigned, joins=True)
        self._events: dict[str, tuple[list[tuple[int, bool]], set[int], set[int]]] = {}
        # Whether a name is built only from values clean for a sink -- the
        # log, shell code (`eval`) or the summary --, by sink, name and depth,
        # with the entries that applied on the way to it (`built`, #594, #642).
        self._built: dict[tuple[str, str, int], tuple[bool, frozenset[Allowed]]] = {}
        # The function bodies each unit stands in, by their spans.
        self.function_lines: dict[int, set[int]] = {}
        for b in self.blocks.functions:
            start, end = self.blocks.spans.get(b, (0, -1))
            for j in range(start, end + 1):
                self.function_lines.setdefault(j, set()).add(b)
        # Which Python/Node heredoc defines `shown` the canonical way -- and
        # nothing else in it binds the name (#513).
        self.shown: dict[int, bool] = {}
        rebound: set[int] = set()
        for k, unit in enumerate(self.units):
            key = self.heredoc_id(k)
            if unit.lang not in ("py", "js"):
                continue
            ok = self.canonical_shown(k)
            if not ok and not is_comment(unit.text, unit.lang == "js") and unit.text.strip() != PY_SHOWN_RETURN \
                    and (PY_SHOWN_NAME if unit.lang == "py" else JS_SHOWN_NAME).search(unit.text):
                rebound.add(key)
            self.shown[key] = self.shown.get(key, False) or ok
        for key in rebound:
            self.shown[key] = False
        # The summary helpers: every line of the canonical block, in the body
        # (shell) or in the same heredoc (Python, Node).
        self.shell_md = all(any(u.lang == "sh" and u.text.strip() == line for u in self.units) for line in SHELL_MD) \
            and not any(u.lang == "sh" and u.text.strip() not in SHELL_MD and not is_comment(u.text)
                        and rebinds(u.text, SHELL_MD_REBIND) for u in self.units)
        self.md: dict[int, bool] = {}
        heredocs: dict[int, list[str]] = {}
        for k, unit in enumerate(self.units):
            if unit.lang in ("py", "js") and unit.text.strip():
                heredocs.setdefault(self.heredoc_id(k), []).append(unit.text.strip())
        py_block = [line.strip() for line in PY_MD.split("\n") if line.strip()]
        for key, lines in heredocs.items():
            if self.units[key].lang == "js":
                own = [line for line in lines if line not in JS_MD and not line.startswith("//")]
                self.md[key] = all(line in lines for line in JS_MD) and not any(JS_MD_NAME.search(line) for line in own)
            else:
                at = [i for i in range(len(lines)) if lines[i:i + len(py_block)] == py_block]
                own = lines[:at[0]] + lines[at[0] + len(py_block):] if at else lines
                own = [line for line in own if not line.startswith("#")]
                self.md[key] = bool(at) and not any(PY_MD_NAME.search(line) for line in own)

    def canonical_shown(self, k: int) -> bool:
        """Unit k defines `shown` the canonical way.

        Node: the line is JS_SHOWN. Python: the line is PY_SHOWN, the first
        line of its body that isn't blank or a comment is PY_SHOWN_RETURN --
        not one further down, below a statement that can return first
        (#513) -- and no decorator stands above it (`@d` rebinds the name),
        also not one continued over bracketed or backslash-joined lines
        (`@(lambda f:`, `    str)`). Failing closed: walking up from the
        `def`, every code line is taken until one at most as indented as the
        `def`, where the lines walked are bracket-balanced -- counted outside
        strings and comments, so `"("` and `# (` don't balance a line (#513)
        -- none of them holds a quote (a PEP 701 f-string nests them,
        `f"{"("}"`, so no count through one is proven) and the line above
        doesn't end in a backslash; an `@` at the start of any line taken
        voids it, up to the heredoc's start.
        """
        unit = self.units[k]
        if unit.lang == "js":
            return unit.text.strip() == JS_SHOWN
        if unit.lang != "py" or PY_SHOWN.match(unit.text) is None:
            return False
        key = self.heredoc_id(k)
        # `//` skipped as before #543, failing closed: a line starting with
        # it doesn't stop the walk up to a decorator.
        code = [j for j, u in enumerate(self.units)
                if self.heredoc_id(j) == key and u.text.strip() and not is_comment(u.text, True)]
        at = code.index(k)
        body = self.units[code[at + 1]].text.strip() if at + 1 < len(code) else ""
        if body != PY_SHOWN_RETURN:
            return False
        depth, quoted, indent = 0, False, indent_of(unit.text)
        for j in range(at - 1, -1, -1):
            line = self.units[code[j]].text
            above = line.strip()
            if above.startswith("@"):
                return False
            # Brackets outside strings and comments (`    "(" and str)`,
            # `    str)  # (`). A quote on any line walked makes the count
            # unproven -- a PEP 701 f-string nests quotes (`f"{"("}"`) -- so
            # the walk goes on to the heredoc's start (#513).
            left, _ = bracket_state(above, 0, depth=WALK_DEPTH, lang="py")
            depth += WALK_DEPTH - left
            quoted = quoted or "'" in above or '"' in above
            if not depth and not quoted and indent_of(line) <= indent \
                    and not (j and self.units[code[j - 1]].text.rstrip().endswith("\\")):
                break
        return True

    def helper_line(self, k: int) -> bool:
        """A line of a canonical helper's own definition, exactly as the canonical text has it.

        Its prints aren't read, so it must be one of those lines and nothing
        else: `def shown(v): print(f"x {p}")` is not one.
        """
        unit = self.units[k]
        text = unit.text.strip()
        if unit.lang == "sh":
            return text in SHELL_MD or text == SHELL_SHOWN
        if unit.lang == "js":
            return text in JS_MD or text == JS_SHOWN
        if unit.lang == "py":
            return text in [line.strip() for line in PY_MD.split("\n")] or text == PY_SHOWN_RETURN \
                or PY_SHOWN.match(unit.text) is not None
        return False

    def consumed(self) -> dict[int, list[tuple[int, int]]]:
        """For each Python or Node unit, the column spans that print calls the strict reading names cover.

        A call goes on over its continuation lines (`joined_text`), so its
        span covers part of each.
        """
        if self._consumed is None:
            self._consumed = {}
            for k, unit in enumerate(self.units):
                if unit.lang not in ("py", "js"):
                    continue
                text = self.joined(k)
                start = 0
                spans = []
                for n, part in enumerate(text.split("\n")):
                    spans.append((k + n, start, start + len(part)))
                    start += len(part) + 1
                for call in print_calls(text, unit.lang):
                    for j, first, last in spans:
                        if call.start < last and call.end > first:
                            self._consumed.setdefault(j, []).append(
                                (max(call.start, first) - first, min(call.end, last) - first))
        return self._consumed

    def aliased(self) -> dict[int, list[tuple[int, str]]]:
        """For each Python or Node unit, the (column, kind) of every stream it takes under another name (`stream_aliases`)."""
        if self._aliased is None:
            self._aliased = {}
            heredocs: dict[int, list[int]] = {}
            for k, unit in enumerate(self.units):
                if unit.lang in ("py", "js"):
                    heredocs.setdefault(self.heredoc_id(k), []).append(k)
            for members in heredocs.values():
                starts, text = [], []
                at = 0
                for k in members:
                    starts.append(at)
                    text.append(self.units[k].text)
                    at += len(text[-1]) + 1
                for offset, kind in stream_aliases("\n".join(text), self.units[members[0]].lang):
                    i = bisect_right(starts, offset) - 1
                    self._aliased.setdefault(members[i], []).append((offset - starts[i], kind))
        return self._aliased

    def unknown_writer(self, k: int) -> bool:
        """A Python or Node line names a stream writer that no print call it is part of accounts for (#513).

        A stdout object (`sys.stdout`, `sys.__stdout__`, `process.stdout`)
        counts where the heredoc's stdout reaches a sink -- an env file, the
        summary or the log --, a print or `console` everywhere: passed on or
        reached by a subscript, it writes to a stream the guard can't tell.
        So does a line that takes one of these streams, or `process` or `sys`
        itself, under another name (`stream_aliases`, #588).
        """
        unit = self.units[k]
        if unit.lang not in ("py", "js") or is_comment(unit.text, unit.lang == "js") or self.helper_line(k):
            return False
        refs = [PY_PRINT_REF if unit.lang == "py" else JS_PRINT_REF]
        stdout = unit.dest in ("envfile", "summary") or unit.stdout_logged()
        if stdout:
            refs.append(PY_STDOUT_REF if unit.lang == "py" else JS_STDOUT_REF)
        covered = self.consumed().get(k, [])
        for at, kind in self.aliased().get(k, []):
            if kind == "any" or kind == "stdout" and stdout \
                    or kind == "stderr" and not any(a <= at < b for a, b in covered):
                return True
        return any(not any(a <= m.start() < b for a, b in covered)
                   for ref in refs for m in ref.finditer(unit.text))

    def heredoc_id(self, k: int) -> int:
        """The first unit of the run of units in unit k's language that holds k."""
        return self._heredoc_ids[k]

    def allowed(self, name: str, k: int, shell: bool, sink: str = "log") -> bool:
        body = self.body
        found = []
        for entry in self.entries:
            if entry.path not in ("*", body.path) or entry.name != name or entry.sink != sink:
                continue
            if entry.step is not None and entry.step != body.step:
                continue
            if entry.env is not None:
                # A shell variable must BE that env value and never be
                # reassigned; a Python or Node name reads it, so the step must
                # at least pass it.
                if shell and (body.env.get(name) != entry.env or name in self.assigned):
                    continue
                if not shell and entry.env not in body.env.values():
                    continue
            if entry.after is not None:
                end = self.after_end(entry.after)
                if end is None or end >= k or not checks_of(body).holds_at(entry.after, self.units[k].index):
                    continue
            if entry.line is not None and self.units_of_line(entry.line) != [k]:
                continue
            if entry.assigned is not None and not self.assigned_only(entry, name, k):
                continue
            if entry.source is not None and not self.source_stands(entry.source):
                continue
            found.append(entry)
        self.used.update(found)
        return bool(found)

    def units_of_line(self, line: str) -> list[int]:
        """The shell units that are exactly an entry's `line`, the body read once for all of them (#574)."""
        if self._lines is None:
            self._lines = {}
            for j, u in enumerate(self.units):
                if u.lang == "sh" and not is_comment(u.text):
                    self._lines.setdefault(as_written(u.text).strip(), []).append(j)
        return self._lines.get(line, [])

    def answered(self, rule: str, name: str, k: int, clean: bool) -> bool:
        """`clean`, the answer on `name` on unit k, noted with the entries that applied on the way to it (#576).

        On the way: an entry for `VALUE` frees the print of `x` after
        `x="$VALUE"`. One that applied to a name refused all the same
        (`x="$VALUE$OTHER"`) frees nothing.
        """
        question = self.units[k].index, rule, name
        if not clean:
            self.uses.refused.add(question)
        elif self.used:
            self.uses.freed.append((question, frozenset(self.used)))
        self.used.clear()
        return clean

    def covers(self, name: str, k: int, shell: bool, rule: str = "") -> bool:
        """An entry for a finding's own name (`<leading value>`) applies on unit k: `allowed`, noted (`answered`).

        `rule` tells the rules apart that report the same name.
        """
        return self.answered(rule, name, k, self.allowed(name, k, shell))

    def after_end(self, text: str) -> int | None:
        """The unit an `after` check's block ends at: the entry holds below it; None where no line runs the check.

        `//` is read as a comment in every language, as before #543, failing
        closed: such a line anchors no check. Of the lines left, the first
        that runs the text is the check (`check_text`, #558) -- and the
        entry holds only below the block of the first that names it at all
        as well, as before #558, so that no line gains an entry by it.
        Whether a check the text names stops the step before the line is
        `Checks.holds_at`'s to tell (#572), and so is where the block of one
        ends: at its own `fi` (`Checks.end_line`, #573). Only a line that
        names the text and is no such check keeps the end `block_end` finds
        by the indentation.
        """
        if text not in self._after_ends:
            anchors = [j for j, u in enumerate(self.units)
                       if text in as_written(u.text) and not is_comment(u.text, True)]
            check = next((j for j in anchors if text in as_written(check_text(self.units[j]))), None)
            self._after_ends[text] = None if check is None else max(self.check_end(text, anchors[0]),
                                                                    self.check_end(text, check))
        return self._after_ends[text]

    def check_end(self, text: str, at: int) -> int:
        """The unit the block ends at that unit `at`, which names the check `text`, starts with.

        `block_end`'s, or an earlier one `Checks.end_line` tells: a later one
        is that of a block around the check (`if true; then <check>`).
        """
        end = block_end(self.units, at)
        line = checks_of(self.body).end_line(text, self.units[at].index) if end > at else None
        return end if line is None else min(end, bisect_right(self.units, line, key=lambda u: u.index) - 1)

    def source_stands(self, source: tuple[str, str]) -> bool:
        """A sibling step of that name holds the `source` check on a line that runs it (`source_check`)."""
        step, text = source
        return any(b.step == step and source_check(b, text) for b in self.siblings)

    def assigned_only(self, entry: Allowed, name: str, k: int) -> bool:
        """Entry's `assigned` is the body's one binding of the value's name, above unit k (#520).

        The name an entry's origin binds is the value's: the entry's own name,
        or -- for a rule's entry (`<env line start>`) -- the name the line
        prints, which the pin's assignment names. Where that binding stands is
        read once per entry and name, not per print (#574).
        """
        if (entry, name) not in self._assigned_at:
            self._assigned_at[entry, name] = self.assigned_at(entry, name)
        at = self._assigned_at[entry, name]
        return at is not None and at < k

    def assigned_at(self, entry: Allowed, name: str) -> int | None:
        """The unit of entry's `assigned`, where it is the body's one binding of the value's name; else None."""
        target = ASSIGNMENT.match(entry.assigned.strip())
        bound = target.group(1) if target is not None else name
        if bound in self.body.env:
            return None
        if self._bindings is None:
            self._bindings = (bindings(self.units).unknown,
                              [bindings([u]).assigned.keys() if u.lang == "sh" else set() for u in self.units])
        unknown, per_unit = self._bindings
        lines = [j for j, names in enumerate(per_unit) if bound in names]
        if unknown or len(lines) != 1 \
                or as_written(self.units[lines[0]].text).strip() != entry.assigned.strip():
            return None
        # The names the pinned assignment reads (#520): each bound only by
        # one of the entry's `reads` lines, or not at all, and not by `env:`.
        rhs = entry.assigned.strip()[target.end(1):] if target is not None else entry.assigned
        allowed = {line.strip() for line in entry.reads}
        for read in set(re.findall(r"\$\{?([A-Za-z_][A-Za-z0-9_]*)", rhs)) - {bound}:
            if read in self.body.env or any(read in names and as_written(self.units[j].text).strip() not in allowed
                                            for j, names in enumerate(per_unit)):
                return None
        return lines[0]

    def refused_before(self, name: str, k: int) -> bool:
        """A refusal of `name` ends above unit k, with no assignment to the name after it.

        Where the first such refusal ends is read once per name, not per
        print: each walked over all the lines above it (#564).
        """
        if name not in self._refused_from:
            if self._refusals is None:
                self._refusals = {}
                for j, unit in enumerate(self.units):
                    m = REFUSAL.match(unit.text) if unit.lang == "sh" else None
                    if m:
                        self._refusals.setdefault(m.group(1), []).append(j)
            # Any later assignment counts, not just one before k: inside a
            # loop it can run before the print on the next pass.
            assigned = max((a for a, _ in self.assigned.get(name, [])), default=-1)
            self._refused_from[name] = min((block_end(self.units, j) for j in self._refusals.get(name, [])
                                            if j >= assigned and refuses(self.units, j)), default=len(self.units))
        return self._refused_from[name] < k

    @staticmethod
    def _is_mask(rhs: str | None) -> bool:
        return MASKED_ASSIGNMENT.match((rhs or "").strip()) is not None

    def mask_statement(self, name: str, j: int) -> tuple[int, ...] | None:
        """`_mask_statement`, read once per name and unit: every print walks back over the same masks."""
        key = (name, j)
        if key not in self._mask_paths:
            self._mask_paths[key] = self._mask_statement(name, j)
        return self._mask_paths[key]

    def _mask_statement(self, name: str, j: int) -> tuple[int, ...] | None:
        """The blocks around the masked assignment to `name` on unit j, if it always runs there.

        The assignment must be a statement of its own -- not a `cond && x=...`,
        `cond || x=...`, a pipeline element, a background job or a prefix of a
        command (`x=$(shown "$x") cmd` sets x for cmd only) -- and the last
        assignment to the name on its line. A line that ends in `&&`, `||`,
        `|` or `|&` continues its list on the next line, so a mask that starts
        a line after one is conditional too (after a pipe it runs in a
        subshell); one ending in `&` doesn't.
        """
        found: tuple[int, ...] | None = None
        for i, own, _, single in self.holding.assigning(name, j):
            found = self.blocks.paths[j][i] if single and len(own) == 1 and self._is_mask(own[0]) else None
        return found

    def masked_before(self, name: str, k: int) -> bool:
        """A masked assignment to `name` dominates the print on unit k (#507).

        Walking back from the print, every assignment to the name must be
        masked, and the first one met whose block encloses the print -- so it
        runs whenever the print does -- covers it. A masked assignment in a
        block that doesn't enclose the print (a branch, a loop body, a case
        arm, a group, a subshell, a function body) is passed over, a raw one
        stops the walk. Beyond that the print must not sit in a function body
        the mask is outside of (the body runs when it is called, not where it
        stands), no unmasked assignment to the name may stand in a function
        body the print is outside of (a call can run it between the two), and
        no unmasked assignment may follow the print inside a loop that
        encloses the print but not the mask (the next pass would print it).
        When the guard can't attribute the body's blocks, nothing covers.
        """
        if not self.shell_shown or not self.blocks.ok:
            return False
        unit = self.units[k]
        at = unit.origin if unit.lang == "sh-heredoc" else k
        segments = self.blocks.segments.get(at)
        if segments is None:
            return False
        events, raw, called = self.events_of(name)
        if at in raw:
            return False  # an assignment on the print's own line: order unknown
        # The print is the statement that expands the name, each one if there
        # are several -- not the blocks every statement of the line shares:
        # in `f() { echo "$x"; }` the echo sits in the function body, though
        # `f` doesn't. A heredoc's lines belong to every statement of its
        # opening line.
        statements = [i for i, seg in enumerate(segments)
                      if unit.lang == "sh" and any(ref == name for ref, _, _ in shell_refs(seg[0]))]
        paths = [self.blocks.paths[at][i] for i in statements or range(len(segments))]
        return all(self.dominated(name, at, set(path), events, raw, called) for path in paths)

    def events_of(self, name: str) -> tuple[list[tuple[int, bool]], set[int], set[int]]:
        """(unit, masked) for every assignment to `name`, in order, the units of the unmasked ones and the function bodies those stand in."""
        if name not in self._events:
            events = [(j, self._is_mask(rhs)) for j, rhs in self.assigned.get(name, [])]
            raw = {j for j, masked in events if not masked}
            self._events[name] = (events, raw, {b for j in raw for b in self.function_lines.get(j, ())})
        return self._events[name]

    def dominated(self, name: str, at: int, here: set[int], events: list[tuple[int, bool]], raw: set[int],
                  called: set[int]) -> bool:
        """A masked assignment to `name` dominates a print on unit `at` whose statement sits in `here`."""
        if called - here:
            # A function body runs where it is called, so a raw assignment in
            # one the print is outside of can run between the mask and it.
            return False
        for n in range(bisect_left(events, (at,)) - 1, -1, -1):  # those before the print, nearest first
            j, masked = events[n]
            if not masked:
                return False
            path = self.mask_statement(name, j)
            if path is None or not set(path) <= here:
                continue
            outside = here - set(path)
            if outside & self.blocks.functions:
                return False
            for b in outside:
                if self.blocks.kinds[b] != "loop":
                    continue
                end = self.blocks.spans[b][1]
                if any(at <= a <= end for a in raw):
                    return False
            return True
        return False

    def in_subshell(self, name: str, j: int) -> bool:
        """An assignment to `name` on unit j may stand in a `( ... )` subshell (#507).

        Read from the blocks. Where they can't be attributed this says no: an
        assignment after a `(` on the same line is unknown anyway
        (`assignments`), one on a later line of the subshell is read as an
        ordinary one.
        """
        segments = self.blocks.segments.get(j)
        if segments is None or not self.blocks.ok:
            return False
        for i, (text, _, _) in enumerate(segments):
            if any(n == name for n, _ in assignments(Logical(j, text, "sh"))) \
                    and any(self.blocks.kinds[b] == "subshell" for b in self.blocks.paths[j][i]):
                return True
        return False

    def clean_shell(self, name: str, k: int, depth: int = 0) -> bool:
        if self.refused_before(name, k):
            return True
        everywhere = self.assigned.get(name, [])  # in the order of the units
        if everywhere and everywhere[0][0] < k and self.masked_before(name, k):
            return True
        if self.allowed(name, k, shell=True):
            return True
        if self.rebound:
            return False  # any name may be set at run time (#520)
        if name in self.body.env:
            return not everywhere and "$" not in self.body.env[name]
        if not everywhere or depth > 5 or not self.holding.held(name, k):
            return False  # where it isn't set yet, it holds what an earlier step set (#586)
        return self.built("log", name, depth)

    def built(self, sink: str, name: str, depth: int) -> bool:
        """`name` is constant, or built only from names clean for `sink`.

        Every assignment is a literal or a string whose expansions are all
        clean where it stands, and none is made in a subshell (it doesn't
        reach the use): `_built_clean` for the log, `_built_constant` for
        shell code and `_built_summary` for the summary. None of that depends
        on the use, so it is read once per sink, name and depth, not once per
        use (#594 for a print, #642 for an `eval` and a summary write); the
        entries that applied on the way count for every use it answers
        (`answered`, #576). `depth` rises with each name read, so no answer
        waits for itself.
        """
        key = sink, name, depth
        if key not in self._built:
            read = {"log": self._built_clean, "eval": self._built_constant, "summary": self._built_summary}[sink]
            before = frozenset(self.used)
            self.used.clear()
            clean = read(name, depth)
            self._built[key] = clean, frozenset(self.used)
            self.used.update(before)
        clean, entries = self._built[key]
        self.used.update(entries)
        return clean

    def _built_clean(self, name: str, depth: int) -> bool:
        for j, rhs in self.assigned[name]:
            if rhs is None or "$(" in rhs or re.search(r"(?<!\\)`", rhs) or self.in_subshell(name, j):
                return False
            for ref, masked, numeric in shell_refs(rhs):
                if not ((masked and self.shell_shown) or numeric
                        or (ref != name and self.clean_shell(ref, j, depth + 1))):
                    return False
        return True

    def constant_shell(self, name: str, k: int, depth: int = 0) -> bool:
        """A name constant by construction, or on ALLOWED: nothing else holds as shell code (`eval`, #515).

        A mask or a refusal leaves `;`, `$(...)` and a quote in a value, which
        `eval` runs. An assignment's single-quoted text is read as expanded
        too: eval expands it (`cmd='echo "$V"'; eval "$cmd"`).
        """
        if self.allowed(name, k, shell=True):
            return True
        if self.rebound:
            return False  # any name may be set at run time (#520)
        everywhere = self.assigned.get(name, [])
        if name in self.body.env:
            return not everywhere and "$" not in self.body.env[name]
        if not everywhere or depth > 5 or not self.holding.held(name, k):
            return False  # where it isn't set yet, it holds what an earlier step set (#586)
        return self.built("eval", name, depth)

    def _built_constant(self, name: str, depth: int) -> bool:
        for j, rhs in self.assigned[name]:
            if rhs is None or "$(" in rhs or re.search(r"(?<!\\)`", rhs) or self.in_subshell(name, j):
                return False
            for ref, masked, numeric in shell_refs(rhs, heredoc=True):
                if masked or not (numeric or (ref != name and self.constant_shell(ref, j, depth + 1))):
                    return False
        return True

    def eval_names(self, k: int) -> list[str]:
        """Names on a line that runs `eval` that aren't constant (#515).

        `eval` reads its arguments as shell code again, so a value there runs
        as code -- a line end, `;` or `$(...)` in it prints what it likes --,
        masked or refused before or not, and in single quotes too (`eval 'echo
        "x $V"'`). Every expansion on the line counts, failing closed, an
        indirect one (`${!n}`) too.
        """
        unit = self.units[k]
        if is_comment_unit(unit) or self.helper_line(k) or not runs_eval(unit):
            return []
        names = [name for name, masked, numeric in shell_refs(unit.text, heredoc=True)
                 if masked or not (numeric or self.answered("eval", name, k, self.constant_shell(name, k)))]
        return names + (["${!...}"] if "${!" in unit.text else [])

    def numeric_names(self, k: int) -> list[str]:
        """Unclean names in a numeric conversion's argument of a shell printf (`numeric_printf_args`, #515)."""
        unit = self.units[k]
        if is_comment_unit(unit) or self.helper_line(k):
            return []
        return [name for arg in numeric_printf_args(unit) for name, masked, numeric in shell_refs(arg)
                if not ((masked and self.shell_shown) or numeric
                        or self.answered("numeric", name, k, self.clean_shell(name, k)))]

    def clean_summary(self, name: str, k: int, depth: int = 0) -> bool:
        """A shell name is safe in the step summary's Markdown where it stands.

        Every assignment of it in the body -- not just the last one by line,
        which control flow can skip -- is `$(md_code "$x")`, a constant or
        built only from such names, and one of them holds where the name is
        used (#586, `Holding.held`); or it is on ALLOWED for the summary. No
        refusal and no log mask counts: neither touches Markdown.
        """
        if self.allowed(name, k, shell=True, sink="summary"):
            return True
        if self.rebound:
            return False  # any name may be set at run time (#520)
        everywhere = self.assigned.get(name, [])
        if name in self.body.env:
            return not everywhere and "$" not in self.body.env[name]
        if not everywhere or depth > 5 or not self.holding.held(name, k):
            return False  # where it isn't set yet, it holds what an earlier step set (#586)
        return self.built("summary", name, depth)

    def _built_summary(self, name: str, depth: int) -> bool:
        for j, rhs in self.assigned[name]:
            if rhs is None or self.in_subshell(name, j):
                return False
            rest = SHELL_MD_CODE.sub("", rhs) if self.shell_md else rhs
            if "$(" in rest or re.search(r"(?<!\\)`", rest):
                return False
            for ref, masked, numeric in shell_refs(rhs, SHELL_MD_CODE):
                if not ((masked and self.shell_md) or numeric
                        or (ref != name and self.clean_summary(ref, j, depth + 1))):
                    return False
        return True

    def summary_units(self) -> list[int]:
        """Units whose output reaches `$GITHUB_STEP_SUMMARY`.

        A shell line by any summary write it holds, not by `destination`,
        which reads a line that writes an env file as well as an env-file
        line only; `summary_shell` then reads the statements that write there.
        A heredoc line likewise by its opener's line (#513).
        """
        _, _, grouped, _ = self.groups
        out = []
        for k, unit in enumerate(self.units):
            if is_comment_unit(unit) or not unit.text.strip() or self.helper_line(k):
                continue
            if unit.lang == "sh" and (k in grouped or writes_summary(unit.text) or summary_substitutions(unit.text)
                                      or (k in self.continued
                                          and any(writes_summary(t) for t in self.continued[k].readings))
                                      or self.code_summary(k)):
                out.append(k)
            elif unit.lang in ("sh-heredoc", "py", "js") and (unit.dest == "summary" or unit.summary):
                out.append(k)
            elif unit.lang == "sh-heredoc" and unit.expands and summary_substitutions(unit.text, heredoc=True):
                # A substitution on a line the shell expands runs, wherever
                # the heredoc goes: the line is read as a summary line (#515).
                out.append(k)
        return out

    def summary_shell(self, k: int) -> list[str]:
        """Unclean names on a shell line whose output reaches the summary.

        Read statement by statement: one reaches the summary if it redirects
        or `tee`s there itself, or -- inside a group or compound redirected
        there -- if it doesn't send its stdout elsewhere.
        """
        unit = self.units[k]
        if unit.lang == "sh-heredoc":
            # Text the shell expands: a single quote is literal, `$x` after it
            # expands. Read as the argument of an `echo`, so a line shaped
            # like a statement prints all the same: `v=$V`, `do $V`, `x
            # ${V}` (whose `}` a statement's reading drops) (#513).
            text = SUMMARY_FILE.sub("", unit.text).replace("'", " ")
            return self.summary_statements([("echo", f'echo "{text}"')], k)
        # A summary write inside a substitution: its body read as a line of
        # its own, outside any group (#515).
        names = [name for body in summary_substitutions(unit.text) for name in self.summary_text(body, k, False)]
        _, _, grouped, _ = self.groups
        names += self.summary_text(unit.text, k, k in grouped)
        names += self.code_summary(k)
        continued = self.continued.get(k)
        for text in continued.readings if continued is not None else ():
            # A print whose statement writes the summary on a line its open
            # quote goes on over (#520): the joined statement is read, also
            # with a `$'...'` string's escaped quotes blanked.
            if writes_summary(text):
                names += self.summary_text(text, k, k in grouped)
        return names

    def code_summary(self, k: int) -> list[str]:
        """Unclean names of the summary writes in the code of an `eval` or a trap on shell line k (#520).

        Read statement by statement, on the line and in its substitutions.
        The code of an `eval` or a trap that names `GITHUB_STEP_SUMMARY` is
        read as a line of its own (`eval 'exec 1>> "$GITHUB_STEP_SUMMARY"'`
        is `<command output>`, `trap 'echo "$V" >> "$GITHUB_STEP_SUMMARY"'
        EXIT` names `V`), and one the guard reads no summary write in
        (`exec {fd}>>`, an `eval` in it, ...) is refused as `<command
        output>`; so is a statement that names the file, writes it by no
        redirect the guard reads, and runs an `eval` or a trap whose code
        the guard doesn't find to name it, or a command word built at run
        time (`$e '...'`, `$e "eval '...'"`, `$(echo eval) '...'`), failing
        closed -- but for the rest of a quote opened on a line before, which
        names the file outside quotes and leaves one open (`" >>
        "$GITHUB_STEP_SUMMARY"`): the reading of #520 joins it on. That
        exception holds only where a quote is the outermost context left open
        or the command word is literal: a command word built at run time with
        a backtick or a `${` left open over the line end (`e=eval`, then
        ``$e exec 1\\>\\> \\$GITHUB_STEP_SUMMARY ` ``, then `` ` ``), whose
        joined reading splits at the `;` inside the open context, is refused
        as `<command output>` too (#523).
        """
        unit = self.units[k]
        if unit.lang != "sh" or is_comment(unit.text) or "GITHUB_STEP_SUMMARY" not in dequoted(unit.text):
            return []
        names: list[str] = []
        for piece in [unit.text, *substitution_bodies(unit.text)]:
            for statement, bare, _ in statements_of(code_of(piece)):
                if "GITHUB_STEP_SUMMARY" not in dequoted(statement):
                    continue
                codes = [code for code in statement_codes(statement) if "GITHUB_STEP_SUMMARY" in dequoted(code)]
                for code in codes:
                    names += self.summary_text(code, k, False) if writes_summary(code) else [OUTPUT_NAME]
                if codes or writes_summary(statement):
                    continue  # read by the summary rule
                runtime = Bindings()
                runtime.read_command_words(statement)  # `$e '...'`: any command, `eval` too
                left = open_contexts(statement)
                # A quote's rest (`" >> "$GITHUB_STEP_SUMMARY"`): joined on. Not
                # so a statement whose command word is built at run time and
                # whose outermost open context is a backtick or a `${` (#523).
                if "GITHUB_STEP_SUMMARY" in bare and left \
                        and not (runtime.unknown and left[0] not in QUOTED_CONTEXTS):
                    continue
                words = {dequoted(w).rsplit("/", 1)[-1] for w in shell_words(statement)}
                if words & set(CODE_WORDS) or runtime.unknown:
                    names.append(OUTPUT_NAME)
        return names

    def summary_text(self, text: str, k: int, in_group: bool) -> list[str]:
        """Unclean names of shell text (unit k's, or a substitution's body) whose output reaches the summary.

        `in_group`: the text stands in a group or compound redirected there.
        """
        heredoc = HEREDOC.search(text)
        if heredoc:
            # The heredoc's own lines are read where they stand; a bare `cat`
            # prints them unchanged, anything else prints its own output.
            command = SUMMARY_FILE.sub("", text[:heredoc.start()] + text[heredoc.end():]).strip()
            interpreter = PY_INTERPRETER.search(command) or JS_INTERPRETER.search(command)
            if interpreter or re.fullmatch(r"cat(?:\s+-)?", command):
                return []
            return [OUTPUT_NAME]
        bare = unquoted(text)
        names: list[str] = []
        statements, start = [], 0
        # A background `&` ends a statement too (`true & echo "$v" >> ...`,
        # #513), not the `&` of `&&`, `>&`, `&>`, `<&` or `|&`.
        for m in [*re.finditer(r";|&&|\|\||(?<![<>&|])&(?![>&])", bare), None]:
            end = m.start() if m else len(text)
            statements.append((text[start:end], bare[start:end]))
            start = m.end() if m else len(text)
        # A group or compound opened and closed on this line, its closer
        # redirected to the summary: every statement in between prints there.
        inline: set[int] = set()
        stack: list[int] = []
        for i, (_, statement_bare) in enumerate(statements):
            words = statement_bare.split()
            while words and words[0] in ("then", "else", "elif", "do", "!"):
                words.pop(0)
            if words and words[0] in OPENERS:
                stack.append(i)
            elif words and words[0] in CLOSERS and stack:
                opened = stack.pop()
                if SUMMARY_FILE.search(statements[i][0]) or SUMMARY_TEE.search(statements[i][0]):
                    inline.update(range(opened, i + 1))
        # Likewise a subshell (#520): a `)` with a summary write after it in
        # its statement sends every statement back to its `(` there (`( echo
        # "$v"; true ) >> ...`, `( ... || true )`); failing closed, back to
        # the line's start where no `(` opened it. Read on the unquoted text,
        # where a substitution is blank; any other `(` and `)` counts too.
        subshell: set[int] = set()
        parens: list[int] = []
        for i, (statement, statement_bare) in enumerate(statements):
            for m in re.finditer(r"[()]", statement_bare):
                if m.group() == "(":
                    parens.append(i)
                    continue
                opened = parens.pop() if parens else 0
                rest = statement[m.end():]
                if SUMMARY_FILE.search(rest) or SUMMARY_TEE.search(rest):
                    subshell.update(range(opened, i + 1))
        for i, (statement, statement_bare) in enumerate(statements):
            if not statement.strip():
                continue
            here = SUMMARY_FILE.search(statement) or SUMMARY_TEE.search(statement)
            if not here and i not in inline and not in_group and i in subshell:
                # A statement the reading before #520 left unread: read
                # without the subshell's parentheses around it, so `( echo`
                # reads as the `echo` it runs.
                statement = subshell_statement(statement, statement_bare)
                statement_bare = unquoted(statement)
                inline.add(i)
            grouped_here = in_group or i in inline
            # Inside the group, stdout sent to stderr or a standard stream
            # may still reach the summary (`>&`/`&>` on the closer sends
            # stderr there too; `> /dev/stdout` and `> >(cat)` print to the
            # group's stdout): only a redirect into a file takes it out (#513).
            # Of a pipeline, only its last command's: what that one writes is
            # the statement's output (`true > f | echo "$v"`, #515); a
            # standard stream anywhere on it still keeps it read.
            # A redirect elsewhere is read on the code, not in a trailing
            # comment, and a stream target -- one the guard can't read as a
            # plain file too (`to_std_stream`) -- anywhere keeps it (#517).
            tail = last_command(statement)
            outs = list(STDOUT_ELSEWHERE.finditer(unquoted(code_of(tail))))
            elsewhere = outs and not to_std_stream(statement)
            # Nor one whose stderr goes where stdout went before it does:
            # `2>&1 >/dev/null` sends stderr -- printf's error, a command's
            # message -- into the summary (#517).
            if elsewhere and stderr_to_stdout(tail, outs[-1].start()):
                elsewhere = False
            if not here and (not grouped_here or elsewhere):
                continue
            # A pipeline: the summary gets the last command's output; every
            # part is still read for the names it prints.
            pieces, offset = [], 0
            for pipe in PIPE.finditer(statement_bare):
                pieces.append(statement[offset:pipe.start()])
                offset = pipe.end()
            pieces.append(statement[offset:])
            if len(pieces) > 1:
                names.append(OUTPUT_NAME)
            for piece in pieces:
                # Another descriptor's write into an env file (`} >> ... 2>>
                # "$GITHUB_OUTPUT"`) is no command word; its stdout prints
                # are read all the same (#513).
                piece = OTHER_FD_TO_ENV_FILE.sub(" ", piece)
                piece = SUMMARY_FILE.sub("", re.sub(r">\(\s*tee\b[^)]*\)", "", piece))
                names += self.summary_statements([(self.statement_head(piece), piece)], k)
        return names

    @staticmethod
    def statement_head(statement: str) -> str:
        """The command word: after keywords and `NAME=value` prefixes."""
        words = statement.split()
        while words and (words[0] in KEYWORDS or re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", words[0])):
            words.pop(0)
        return words[0] if words else ""

    def summary_statements(self, statements: list[tuple[str, str]], k: int) -> list[str]:
        names: list[str] = []
        for head, statement in statements:
            body = statement.strip()
            while True:
                words = body.split(None, 1)
                if not words or words[0] not in KEYWORDS:
                    break
                body = words[1] if len(words) > 1 else ""
            body = re.sub(r"\s*\}$", "", body).strip()
            assignment = ASSIGNMENT.match(body)
            if assignment and assignment.end() == len(body):
                continue  # prints nothing; a command substitution in it is captured
            if head in ("md_code", "md_pre"):
                if not (self.shell_md and MD_STATEMENT.match(body)):
                    names.append(OUTPUT_NAME)
                continue
            if head in ("echo", "printf"):
                # A command substitution prints a command's output, unless it
                # is the summary mask; names in `$(shown "$x")` and
                # `$(md_enc "$x")` are reported by name below.
                visible = self._outside_single_quotes(body)
                if self.shell_md:
                    visible = SHELL_MD_CODE.sub(lambda m: " " * len(m.group()), visible)
                visible = NAMED_SUBSTITUTION.sub(lambda m: " " * len(m.group()), visible)
                if re.search(r"\$\((?!\()", visible) or re.search(r"(?<!\\)`", visible):
                    names.append(OUTPUT_NAME)
                for name, masked, numeric in shell_refs(body, SHELL_MD_CODE):
                    if not ((masked and self.shell_md) or numeric
                            or self.answered("summary", name, k, self.clean_summary(name, k))):
                        names.append(name)
                continue
            if not head or head in SILENT or head == "for":
                continue
            names.append(OUTPUT_NAME)
        return names

    @staticmethod
    def _outside_single_quotes(text: str) -> str:
        """The text with single-quoted strings blanked; double quotes kept."""
        out, quote, i = [], None, 0
        while i < len(text):
            c = text[i]
            if c == "\\" and quote is None and i + 1 < len(text):
                out.append(text[i:i + 2])
                i += 2
                continue
            if quote == "'":
                quote = None if c == "'" else quote
                out.append(" ")
            elif c == "'" and quote is None:
                quote = "'"
                out.append(" ")
            else:
                if c == '"':
                    quote = None if quote == '"' else ('"' if quote is None else quote)
                out.append(c)
            i += 1
        return "".join(out)

    def summary_template(self, k: int) -> list[str]:
        """Unclean values on a Python or Node line whose stdout reaches the summary.

        Read strictly (`strict_prints`), with the summary helpers as the mask,
        and -- as on an env-file line -- a print call with its continuation
        lines joined to it, so a bare name on one is read (#513).
        """
        unit = self.units[k]
        calls = JS_MD_CALL if unit.lang == "js" else PY_MD_CALL
        return self.strict_prints(k, calls, self.md.get(self.heredoc_id(k), False), self.joined(k))

    def envfile_template(self, k: int) -> list[str]:
        """Unclean values on a line of a Python or Node heredoc whose stdout goes to an env file (#507).

        Read like a summary line (`strict_prints`), with `shown(...)` -- defined
        the canonical way in that heredoc -- as the mask, and ALLOWED for the log
        sink. A stdout print whose call goes on past the line is read with its
        continuation lines joined to it.
        """
        unit = self.units[k]
        opener = self.units[unit.origin] if unit.origin >= 0 else None
        stderr = opener is not None and STDERR_TO_ENV_FILE.search(HEREDOC.sub(" ", opener.text)) is not None
        names = self.strict_prints(k, ("shown",), self.shown.get(self.heredoc_id(k), False), self.joined(k),
                                   stderr=stderr)
        return [name for name in names if not self.answered("log", name, k, self.allowed(name, k, shell=False))]

    def log_template(self, k: int) -> list[str]:
        """Unclean values in the log prints of a Python or Node line (#511).

        Read as strictly as an env-file line (`strict_prints`), with
        `shown(...)` -- defined the canonical way in that heredoc -- as the
        mask, and ALLOWED for the log sink: every stderr print, and every
        stdout print where the heredoc's stdout is the log.
        """
        unit = self.units[k]
        names = self.strict_prints(k, ("shown",), self.shown.get(self.heredoc_id(k), False), self.joined(k),
                                   stdout=unit.stdout_logged(), stderr=True)
        return [name for name in names if not self.answered("log", name, k, self.allowed(name, k, shell=False))]

    def joined(self, k: int) -> str:
        """`joined_text` of unit k."""
        return joined_text(self.units, k)

    def strict_prints(self, k: int, calls: tuple[str, ...], defined: bool, text: str,
                      stdout: bool = True, stderr: bool = False) -> list[str]:
        """Unclean values in the print calls of a Python or Node line that reach a sink.

        Every print call on the line counts. Which ones this reads: stdout
        calls where `stdout` is set (the summary, an env file, or the log when
        the heredoc's stdout goes there); calls to stderr -- by their name, or
        a `file=sys.stderr` argument (that text in a comment makes a stdout
        call one to either stream, not a stderr call) -- where
        `stderr` is set (the log, or an env file the heredoc sends its stderr
        into as well); calls to a `file=` the guard can't name as a stream
        (`file_stream`), calls not closed in the joined text, calls with a
        `**` argument, calls with a same-quote f-string field
        (`same_quote_field`) and calls whose text names `stderr` or `file=`
        where the parse saw no `file=sys.stderr` (`print_calls`) where
        either is set. In a call read, every argument,
        and Python's `end=` and `sep=`, must be one plain literal or a call of
        the helper (`calls`, which counts only where `defined`). Template and f-string parts anywhere else on the
        line, outside the calls not read, must be helper calls too.
        """
        unit = self.units[k]
        exprs: list[str] = []
        outside, last = [], 0
        for call in print_calls(text, unit.lang):
            outside.append(text[last:call.start])
            last = call.end
            if not call.read_by(stdout, stderr):
                continue  # another sink's line (its rules read it)
            exprs += template_exprs(text[call.opener_end:call.end], unit.lang)
            for arg in call.args:
                if unit.lang == "py" and KEYWORD_ARG.match(arg):
                    name, value = (part.strip() for part in arg.split("=", 1))
                    if name in ("end", "sep") and not single_literal(value, "py"):
                        exprs.append(value)
                    continue
                if single_literal(arg, unit.lang):
                    continue  # a literal, or a template whose parts are read above
                exprs.append(arg)
        outside.append(text[last:])
        rest = " ".join(outside)
        exprs = template_exprs(rest, unit.lang) + exprs
        names = []
        for expr in exprs:
            if defined and whole_call(expr, calls):
                continue
            if unit.lang == "py" and whole_call(expr, ("len",)):
                continue
            names.append(expr_name(expr))
        return names

    @staticmethod
    def printed_segment(unit: Logical, grouped: bool = False) -> str:
        """The part of a shell line whose expansions reach the sink.

        A command or env-file line counts whole. A plain print counts from its
        `echo`/`printf` to the end of that statement, so `gh api "$x" || echo ''`
        doesn't charge `$x` to the echo -- every print of the line whose
        output reaches the log, each with its own statement (`echo x > f;
        echo "$x"`, `logged_prints`, #513). The commands it pipes into count
        with it -- what they print goes where the echo's output goes, as in a
        group redirected to an env file -- except for a `tee` and its words,
        which name the files it writes (`| tee "$f"`, #513), up to a process
        substitution, whose commands print (`| tee >(echo "$x")`).
        """
        text = unit.text
        if unit.lang != "sh" or COMMAND.search(text) or destination(text) == "envfile":
            return text
        prints = logged_prints(text)
        if not prints or (grouped and not _logged_prints(text, backticks=False, extended=False)):
            # A line of a group into an env file -- or one that is a sink by
            # more than its prints (`sunk_whole`, #566) -- on which the
            # reading before #515 finds no print counts whole, as it did
            # then, whatever print the later reading finds on it.
            return text
        # Where each part to read starts and ends. What follows a tee is the
        # same for every print before it, so it is cut once (#574).
        spans: dict[tuple[int, int], None] = {}
        # A `tee` inside a backtick substitution is not the print's (#515):
        # cut by both readings, so either one's text is charged.
        for bare in (unquoted(text), unquoted(text, backticks=True)):
            tees = [m.start() for m in TEE_SEGMENT.finditer(bare)]
            cut: set[tuple[int, int]] = set()
            for m, stop in prints:
                at = m.start(1)
                for i in range(bisect_left(tees, at), bisect_left(tees, stop)):
                    tee = tees[i]
                    if (tee, stop) in cut:
                        spans[at, tee] = None
                        break
                    found = TEE_SEGMENT.match(bare, tee, stop)
                    if found is None:
                        continue  # its `tee` stands past the statement's end
                    cut.add((tee, stop))
                    spans[at, tee] = None
                    sub = PROCESS_SUBSTITUTION.search(text, tee, found.end())
                    at = sub.start() if sub else found.end()
                else:
                    spans[at, stop] = None
        # A part inside a backtick substitution is read as bash reads it
        # there, its `\\$`, `\\``` and `\\\\` unescaped (`` `echo "\\$V" >&2` ``, #582).
        inside = backtick_bodies(text)
        return " ; ".join(dict.fromkeys(
            backtick_unescaped(text[a:b]) if any(s <= a < e for s, e in inside) else text[a:b]
            for a, b in without_repeated_ends(text, [*spans])))

    def sunk_whole(self, k: int) -> bool:
        """A shell line `sink_units` makes a sink by more than its prints, so it counts whole where none is read (#566).

        A print over an open quote, or an input fed to a group on its closer
        (`( cat >&2 ) <<< "$V" > f; x=a cat <(echo a)`).
        """
        unit = self.units[k]
        if unit.lang != "sh" or k in self.continued:
            return unit.lang == "sh"
        return self.fed_sink(k)

    def fed_sink(self, k: int) -> bool:
        """A shell line feeds an input to a group on its closer whose commands print to stderr or a standard stream, or write an env file or the summary (#517).

        Such a line counts whole, whatever other print it holds (#585): the
        input's text is printed by the group's commands, not by a print of
        the line, so a print beside it (`( cat >&2 ) <<< "$V" > f; echo
        a`) must not narrow the line to that print's statement. So does one
        whose substitution holds such a group (`fed_inside_substitution`).
        """
        unit = self.units[k]
        if unit.lang != "sh":
            return False
        fed = closer_fed(unit.text)
        return bool(fed) and any(any(self.closed.group_reads(k, head)) for head in fed_heads(unit.text, fed)) \
            or fed_inside_substitution(unit.text)

    def names_on(self, k: int) -> list[str]:
        unit = self.units[k]
        names = []
        if unit.lang in ("sh", "sh-heredoc"):
            if self.fed_sink(k):
                segment = unit.text
            else:
                segment = self.printed_segment(unit, k in self.envfile_groups or self.sunk_whole(k))
            texts = [(segment, unit.lang == "sh-heredoc")]
            continued = self.continuation_of.get(k)
            printed = continued.printed(k, unit.text) if continued is not None and unit.lang == "sh" else None
            if printed is not None:
                # A line a print's open quote goes on over (#520): read whole,
                # in the quote it starts in.
                texts.append((printed, False))
            clean: dict[str, bool] = {}  # asked once per name of the line, not per expansion (#574)
            for text, heredoc in texts:
                for name, masked, numeric in shell_refs(text, heredoc=heredoc):
                    if (masked and self.shell_shown) or numeric:
                        continue
                    if name not in clean:
                        clean[name] = self.answered("log", name, k, self.clean_shell(name, k))
                    if not clean[name]:
                        names.append(name)
            return names
        if self.helper_line(k):
            return names
        if unit.dest == "envfile":
            # Its stdout prints are entries, read strictly; its stderr prints
            # are log lines, read below as on any other heredoc line.
            names += self.envfile_template(k)
            if not any(call.reaches_log(unit.stdout_logged()) for call in print_calls(self.joined(k), unit.lang)):
                return names
        # Its log prints, read as strictly (#511).
        return names + self.log_template(k)

    def leading_print(self, k: int) -> bool:
        """A log print call of a Python or Node line begins a line with a value (`leading_print`)."""
        unit = self.units[k]
        return any(call.reaches_log(unit.stdout_logged()) and leading_print(call, unit.lang)
                   for call in print_calls(self.joined(k), unit.lang))


# Where the text before the first expansion of a double-quoted word ends.
LITERAL_HEAD_END = re.compile(r'(?<!\\)[$"]')


def _literal_head(text: str, at: int) -> str | None:
    """Text before the first expansion of the shell word at `at`, or None if it isn't quoted."""
    if text.startswith("'", at):
        end = text.find("'", at + 1)
        return text[at + 1:end if end >= 0 else len(text)]
    if text.startswith('"', at):
        end = LITERAL_HEAD_END.search(text, at + 1)
        return text[at + 1:end.start() if end else len(text)]
    return None


# An `echo`/`printf` word anywhere on a line, after a prefix such as
# `command`, `builtin` or `time` too, or run by its path (`/bin/echo`).
ANY_SHELL_PRINT = re.compile(r"(?<![\w.$-])(echo|printf)\b(?![-.])(?!\s+-v\b)")


def leading_value(unit: Logical) -> bool:
    """A shell log line whose printed text begins with an interpolated value.

    The runner trims leading whitespace before it looks for `::`, and no mask
    touches `::`, so such a value can start a command of its own. A literal
    with at least one non-space character must come first. A line piped
    into `tee` or `cat` is printed to the log, wherever else tee writes it
    (`echo "$x=1" | tee -a "$GITHUB_OUTPUT"`, #513). Every print of the line
    whose output reaches the log is read, each from its own start (`echo x >
    f; echo "$x"`, `logged_prints`, #513), and on a line where anything
    pipes into `tee` or `cat`, every `echo`/`printf` word of the line is
    (`echo a; { echo "$x=1"; } | tee -a "$GITHUB_ENV"`, `command echo
    "$x=1" | tee ...`, #513).
    """
    text = unit.text
    if unit.lang == "sh-heredoc" and unit.expands:
        # A print inside a substitution of a line the shell expands, to
        # stderr or a standard stream (#515): the shell runs it, wherever
        # the heredoc goes.
        return any(_leads(text, m) or _shell_leads(text, m) for m, _ in substituted_log_prints(text, heredoc=True))
    if unit.lang != "sh" or COMMAND.search(text):
        return False
    prints = [m for m, _ in logged_prints(text)]
    bare = ARRAY_LITERAL.sub(lambda m: " " * len(m.group()), unquoted(text))
    if pipes_to_log(text):
        # Something on the line pipes into `tee` or `cat`, which print to the
        # log what an env-file or summary write sends them as well. Which
        # print feeds that pipe isn't told apart -- a group, subshell or
        # compound before it (`echo a; { echo "$x=1"; } | tee -a
        # "$GITHUB_ENV"`), a prefix (`command echo`, `time echo`) -- so every
        # print word of the line is read from its own start, failing closed
        # (#513).
        prints.extend(ANY_SHELL_PRINT.finditer(bare))
        # Quoted or escaped too (`"echo"`, `'echo'`, `\\echo`, `e\\cho`).
        prints.extend(print_words(text))
    # Read both ways (#515): as before, and by what the print prints.
    return any(_leads(text, m) or _shell_leads(text, m) for m in prints)


ECHO_OPTION = re.compile(r"-[neE]+\s+")
BLANKS = re.compile(r"\s*")


def _leads(text: str, m: re.Match | PrintWord) -> bool:
    """The print SHELL_PRINT matched as `m` begins its printed text with a value.

    Read in place: a copy of the line from each print on made a line of many
    prints quadratic (#574).
    """
    at = BLANKS.match(text, m.end()).end()
    if m.group(1) == "echo":
        args = print_args(text)
        while option := ECHO_OPTION.match(text, at):
            if args.last_blank < at:
                return False  # only other whitespace than a space from here on
            at = option.end()
        if at == len(text) or text[at] in ";&|>":
            return False
        head = _literal_head(text, at)
        return text[at] == "$" or (head is not None and not head.strip() and args.expands(at))
    # printf FORMAT ARGS: the format is quoted text; a value leads when
    # the format starts with a conversion.
    head = _literal_head(text, at)
    if head is None:
        return text.startswith("$", at)
    lead = head.split("%", 1)[0]
    return "%" in head and not lead.strip()


# --- what a shell print prints (#515) ---------------------------------------------
#
# `_leads` reads the first quoted word of a print; `PrintArgs` reads every
# word of it as bash passes it -- quotes removed, an expansion as VALUE --
# and then as `echo` or `printf` prints it, so the line-start rule holds after
# every line end the print writes (`printf 'x\n%s'`), whatever the format's
# quoting (`printf %s`, `printf -- "%s"`) and wherever a redirect stands
# (`echo >&2 "$V"`). It also tells where printf or `echo -e` reads backslash
# escapes in a value: there the mask doesn't hold, since a `\n` in the value
# becomes a line end after it.

# The runner trims leading whitespace (`TrimStart`) before it looks for `::`.
LINE_SPACE = " \t\v\f"
PRINTF_CONVERSION = re.compile(r"%[-+ #0']*(\*|[0-9]*)(?:\.(\*|[0-9]*))?([A-Za-z]?)")
PRINT_STOP = "\x01"  # `\c`: printf and `echo -e` print nothing after it
# The digits an octal, `\x`, `\u` or `\U` escape of printf or `echo -e` takes.
NUMERIC_ESCAPE = re.compile(r"\\(?:0[0-7]{0,3}|[0-7]{1,3}|x[0-9A-Fa-f]{1,2}|u[0-9A-Fa-f]{1,4}|U[0-9A-Fa-f]{1,8})")
SHELL_NAME_REF = re.compile(r"[A-Za-z_][A-Za-z0-9_]*|[0-9]")
REDIRECT_OPERATOR = re.compile(r"&?[<>]+[&|]?")
DUPLICATED_FD = re.compile(r"\s*(?:[0-9]+-?|-)")


def ansi_c_opens(text: str, i: int) -> bool:
    """Whether the `'` at `i` opens a `$'...'` string, in which a backslash escapes (`$'a\\'b'`, #582)."""
    return text[i - 1:i] == "$" and text[i - 2:i - 1] != "\\"


def _skip_balanced(text: str, i: int, opener: str, closer: str) -> int:
    """Index just past the `closer` matching an `opener` before `i`, quotes inside skipped; the end if unclosed.

    A `$(` inside double quotes there opens a substitution of its own, read
    to its `)` with its own quotes (`$(: "$(: ")")")`, #582), and a
    backslash escapes in a `$'...'` (`$(: $'\\')')`).
    """
    # One entry per open level: the quote open in it, and its openers open.
    stack = [[None, 1]]
    while i < len(text):
        c, top = text[i], stack[-1]
        if c == "\\" and top[0] != "'":
            i += 2
            continue
        if top[0] == '"' and text.startswith("$(", i):
            stack.append([None, 1])
            i += 2
            continue
        start, end = (opener, closer) if len(stack) == 1 else ("(", ")")
        if top[0]:
            top[0] = None if c == top[0][-1] else top[0]
        elif c in "'\"`":
            top[0] = "$'" if c == "'" and ansi_c_opens(text, i) else c
        elif c == start:
            top[1] += 1
        elif c == end:
            top[1] -= 1
            if not top[1]:
                stack.pop()
                if not stack:
                    return i + 1
        i += 1
    return len(text)


def _brace_end(text: str, i: int, ends: dict[int, int | None] | None = None) -> int | None:
    """Index just past the `}` closing the `${` at `i`, as bash reads it (#582); None if nothing closes it.

    A quote, a `$(...)`, a backtick substitution and a nested `${...}` are
    skipped; a plain `{` opens nothing (`${x:-{}` ends at its first `}`),
    and a `'` inside double quotes is a character. `ends` takes the end of
    every nested `${` read on the way, so a line is read once for all of
    them.
    """
    stack: list[int | None] = [i]  # a `${`'s start, or None for a `"`
    k, n = i + 2, len(text)
    while k < n:
        c = text[k]
        if c == "\\":
            k += 2
            continue
        if stack[-1] is None:
            if c == '"':
                stack.pop()
                k += 1
                continue
        elif c == "}":
            start = stack.pop()
            k += 1
            if ends is not None:
                ends[start] = k
            if not stack:
                return k
            continue
        elif c == "'":
            end = text.find("'", k + 1)
            k = n if end < 0 else end + 1
            continue
        elif c == '"':
            stack.append(None)
            k += 1
            continue
        if text.startswith("${", k):
            stack.append(k)
            k += 2
        elif text.startswith("$(", k):
            k = _skip_balanced(text, k + 2, "(", ")")
        elif c == "`":
            k = _backtick_end(text, k)
        else:
            k += 1
    if ends is not None:
        ends.update((start, None) for start in stack if start is not None)
    return None


def _expansion_end(text: str, i: int) -> int | None:
    """End of the expansion that the `$` at `i` starts, or None where that `$` is a literal."""
    nxt = text[i + 1:i + 2]
    if nxt in ("(", "{", "["):
        return _skip_balanced(text, i + 2, nxt, {"(": ")", "{": "}", "[": "]"}[nxt])
    if nxt and (nxt.isalnum() or nxt == "_"):
        m = SHELL_NAME_REF.match(text, i + 1)
        return m.end() if m else i + 2
    if nxt and nxt in "@*#?$!-":
        return i + 2
    return None


def _backtick_end(text: str, i: int) -> int:
    """Index just past the backtick closing the one at `i`; the end if unclosed."""
    k = i + 1
    while k < len(text) and text[k] != "`":
        k += 2 if text[k] == "\\" else 1
    return min(k + 1, len(text))


def _ansi_c(content: str) -> str:
    """A `$'...'` string as bash expands it; an escape the guard doesn't name reads as a line end, failing closed."""
    simple = {"\\": "\\", "'": "'", '"': '"', "?": "?", "t": "\t", "v": "\v", "f": "\f", "n": "\n", "r": "\n"}
    content = as_written(content)
    out, i = [], 0
    while i < len(content):
        if content[i] == "\\" and i + 1 < len(content):
            out.append(simple.get(content[i + 1], "\n"))
            i += 2
            continue
        out.append(content[i])
        i += 1
    return "".join(out)


def _double_quoted(text: str, j: int, word: list[str]) -> int:
    """Read a `"..."` string's content from `j` into `word`; the index just past its closing quote."""
    n = len(text)
    while j < n and text[j] != '"':
        d = text[j]
        if d == "\\":
            e = text[j + 1:j + 2]
            word.append(e if e in '$`"\\' else ("" if e == "\n" else "\\" + e))
            j += 2
        elif d == "$" and _expansion_end(text, j) is not None:
            word.append(VALUE)
            j = _expansion_end(text, j) or j + 1
        elif d == "`":
            word.append(VALUE)
            j = _backtick_end(text, j)
        else:
            word.append(d)
            j += 1
    return j + 1


def _print_word(text: str, i: int) -> tuple[str | None, int, int] | None:
    """(word, start, end) of the first argument word of a shell command from `i` on, as bash passes it (#515).

    Quotes and backslashes are removed, every expansion -- `$name`, `${...}`,
    `$(...)`, `$((...))`, a backtick -- is VALUE, a `$'...'` string is
    expanded. The word is None for a redirect and its target, which bash
    drops wherever they stand (`echo >&2 "$V"`, `echo >> "$GITHUB_ENV"
    "$V"`). None at the end of the statement -- an unquoted `;`, `&`, `|`,
    `(` or `)` -- or a comment, or the end of the text.
    """
    word: list[str] | None = None
    target = False  # the next word is a redirect's target
    begin = i  # where the word being read starts
    n = len(text)
    while i < n:
        c = text[i]
        redirect = c in "<>" or text.startswith("&>", i)
        if c in " \t\n":
            if word is not None:
                break
            i += 1
        elif c in ";&|()" and not redirect:
            break
        elif c == "#" and word is None:
            break  # a comment
        elif redirect and text.startswith(("<(", ">("), i):
            # A process substitution is a word: a path such as /dev/fd/63.
            begin = i if word is None else begin
            word = (word or []) + ["/dev/fd/63"]
            i = _skip_balanced(text, i + 2, "(", ")")
        elif redirect:
            # A file-descriptor number right before it is no word (`2>&1`).
            if word is not None and "".join(word).isdigit():
                word = None
            if word is not None:
                break
            i = REDIRECT_OPERATOR.match(text, i).end()
            if text[i - 1] == "&" and DUPLICATED_FD.match(text, i):
                i = DUPLICATED_FD.match(text, i).end()
            else:
                target = True
                while i < n and text[i] in " \t":
                    i += 1
        else:
            if word is None:
                word, begin = [], i
            if c == "\\":
                word.append("" if text[i + 1:i + 2] == "\n" else text[i + 1:i + 2])
                i += 2
            elif c == "'":
                end = text.find("'", i + 1)
                end = n if end < 0 else end
                word.append(text[i + 1:end])
                i = end + 1
            elif c == "$" and text[i + 1:i + 2] == "'":
                j = i + 2
                while j < n and text[j] != "'":
                    j += 2 if text[j] == "\\" else 1
                word.append(_ansi_c(text[i + 2:min(j, n)]))
                i = j + 1
            elif c == '"' or (c == "$" and text[i + 1:i + 2] == '"'):
                i = _double_quoted(text, i + (2 if c == "$" else 1), word)
            elif c == "$" and _expansion_end(text, i) is not None:
                word.append(VALUE)
                i = _expansion_end(text, i) or i + 1
            elif c == "`":
                word.append(VALUE)
                i = _backtick_end(text, i)
            else:
                word.append(c)
                i += 1
    if word is None:
        return None
    return None if target else "".join(word), begin, i


def shell_print_words(text: str, i: int) -> list[str]:
    """The argument words of a shell command from `i` to the end of its statement, as bash passes them (`_print_word`)."""
    args = print_args(text)
    return [args.words[k] for k in args.all_from(args.at(i))]


def print_escapes(text: str) -> str:
    """Text with printf's (or `echo -e`'s) backslash escapes read (#515).

    `\\\\` is a backslash, `\\t`, `\\v` and `\\f` are space, `\\n` and `\\r`
    line ends, `\\c` stops the output; every other escape of a letter or a
    digit -- octal, `\\x`, `\\u`, `\\U`, `\\e` -- reads as a line end, failing
    closed, since it may print one. A VALUE stays a VALUE.
    """
    out, i = [], 0
    while i < len(text):
        c = text[i]
        if c != "\\" or i + 1 >= len(text):
            out.append(c)
            i += 1
            continue
        e = text[i + 1]
        numeric = NUMERIC_ESCAPE.match(text, i)
        if numeric:
            out.append("\n")
            i = numeric.end()
            continue
        if e == "c":
            out.append(PRINT_STOP)
            break
        if e == "\\":
            out.append("\\")
        elif e in "tvf":
            out.append(" ")
        elif e.isalnum():
            out.append("\n")
        elif e in "\"'?":
            out.append(e)
        else:
            out.append("\\" + e)
        i += 2
    return "".join(out)


def _printf_parts(fmt: str) -> tuple[list[tuple[str, int, str]], int]:
    """(Kind, stars, text) of each part of a printf format, and how many arguments one reading of it takes.

    Kind `text` is what the format prints itself, its escapes read; `stop` a
    `\\c`, after which nothing is read; the others are conversions, each with
    its `*` width and precision counted: `b`, `c`, `number`, `value` (`%s`,
    `%q`) and `unknown`, one the guard can't read.
    """
    parts: list[tuple[str, int, str]] = []
    literal: list[str] = []
    takes = 0

    def flush() -> None:
        if literal:
            parts.append(("text", 0, "".join(literal)))
            literal.clear()

    i = 0
    while i < len(fmt):
        c = fmt[i]
        if c == "\\":
            numeric = NUMERIC_ESCAPE.match(fmt, i)
            stop = numeric.end() if numeric else i + 2
            piece = print_escapes(fmt[i:stop])
            if piece == PRINT_STOP:
                flush()
                return [*parts, ("stop", 0, "")], takes
            literal.append(piece)
            i = stop
        elif c != "%":
            literal.append(c)
            i += 1
        elif fmt.startswith("%%", i):
            literal.append("%")
            i += 2
        else:
            flush()
            m = PRINTF_CONVERSION.match(fmt, i)
            stars, conv = m.groups()[:2].count("*"), m.group(3)
            if conv and conv in "diouxXeEfFgGaA":
                kind = "number"
            else:
                kind = {"b": "b", "c": "c", "s": "value", "q": "value"}.get(conv, "unknown")
            parts.append((kind, stars, ""))
            takes += stars + 1
            i = max(m.end(), i + 1)
    flush()
    return parts, takes


def _printf_pass(parts: list[tuple[str, int, str]], args: list[str]) -> tuple[str, bool, bool]:
    """What printf prints in one reading of its format, as a skeleton, whether a `%b` reads escapes in a value, and whether a `\\c` ends it all.

    A conversion takes the next argument (a `*` width or precision one
    more), `%b` reads its argument's escapes, a numeric conversion prints
    digits (a value there is read by the log rule's reading before #515 as
    before).
    """
    escaped = False
    out: list[str] = []
    at = 0
    for kind, stars, text in parts:
        if kind == "text":
            out.append(text)
            continue
        if kind == "stop":
            out.append(PRINT_STOP)
            return "".join(out), escaped, True
        at += stars
        arg = args[at] if at < len(args) else ""
        at += 1
        if kind == "b":
            escaped = escaped or VALUE in arg
            piece = print_escapes(arg)
            out.append(piece)
            if PRINT_STOP in piece:
                return "".join(out), escaped, True
        elif kind == "number":
            out.append("0")  # digits, whatever the argument: no `::`, no name
        elif kind == "c":
            out.append(arg[:1])
        else:
            # `%s`, `%q` -- and a conversion the guard can't read, as a
            # value, failing closed.
            out.append(arg if kind == "value" else VALUE)
    return "".join(out), escaped, False


def _printf_output(fmt: str, args: list[str]) -> tuple[str, bool]:
    """What `printf FMT ARGS` prints, as a skeleton, and whether a `%b` reads escapes in a value.

    The format is read again while arguments are left, as printf does.
    `PrintArgs` reads the same passes for the prints of a line.
    """
    parts, takes = _printf_parts(fmt)
    out, escaped, at = [], False, 0
    while True:
        piece, value, stopped = _printf_pass(parts, args[at:at + takes])
        out.append(piece)
        escaped = escaped or value
        at += takes
        if stopped or not takes or at >= len(args):
            return "".join(out), escaped


def value_starts_line(printed: str, after: tuple[bool, bool] = (False, False)) -> tuple[bool, bool]:
    """A printed skeleton begins a line with a value: where it is printed at a line's start, and where within a line.

    At its start or after any line end in it. `after` is the same answer
    for what is printed right after it.
    """
    printed, stop, _ = printed.partition(PRINT_STOP)
    first, *more = printed.split("\n")
    if any(line.lstrip(LINE_SPACE).startswith(VALUE) for line in more):
        return True, True
    if stop:
        after = False, False
    blank = not (more[-1] if more else first).strip(LINE_SPACE)
    return (first.lstrip(LINE_SPACE).startswith(VALUE) or after[0 if blank else 1],
            after[0 if blank and more else 1])


class PrintArgs:
    """The argument words of the prints of one text, and what each print makes of them, each read once (#574).

    Words are taken up to the end of the statement, so every print of `echo
    "a" echo "a" ...` has all the words after it: read per print, a line of
    N prints took time quadratic in N. A word starts the same way whichever
    print reads it, so it is read once, with the word that follows it, and
    what is printed from a word on is told from the answer for the words
    after it.
    """

    def __init__(self, text: str):
        self.text = text
        self.last_blank = text.rfind(" ")
        # Word k: as bash passes it, where it stands, the word after it, and
        # whether it or one after it holds a value. Word 0 stands for the end.
        self.words = [""]
        self.spans = [(0, 0)]
        self.following = [0]
        self.valued = [False]
        self._first: dict[int, int] = {}  # the first word from an index on
        self._echoed: dict[tuple[bool, int], tuple[bool, bool]] = {}
        self._formatted: dict[tuple[tuple, int], tuple[bool, bool, bool]] = {}
        self._marks: list[int] | None = None

    def at(self, i: int) -> int:
        """The first argument word from index `i` on; 0 where the statement ends before one."""
        read = []
        while i not in self._first:
            found = _print_word(self.text, i)
            if found is None:
                self._first[i] = 0
                break
            read.append((i, found))
            i = found[2]
        k = self._first[i]
        for i, (word, start, end) in reversed(read):
            if word is not None:
                self.words.append(word)
                self.spans.append((start, end))
                self.following.append(k)
                self.valued.append(VALUE in word or self.valued[k])
                k = len(self.words) - 1
            self._first[i] = k
        return k

    def all_from(self, k: int) -> list[int]:
        """Word `k` and every one after it."""
        out = []
        while k:
            out.append(k)
            k = self.following[k]
        return out

    def expands(self, at: int) -> bool:
        """A `$` stands in the text from `at` on, before the next `;`."""
        if self._marks is None:
            self._marks = [m.start() for m in re.finditer(r"[$;]", self.text)]
        i = bisect_left(self._marks, at)
        return i < len(self._marks) and self.text[self._marks[i]] == "$"

    def printed(self, m: re.Match | PrintWord) -> tuple[bool, bool]:
        """(The print at `m` begins a line of its output with a value, it reads backslash escapes in a value).

        `echo` joins its arguments by a space, after its `-n`/`-e`/`-E`
        options, and with `-e` reads backslash escapes in them; a `cat <<<`
        here-string prints its one word; `printf` prints its format -- after
        `--` -- with the arguments formatted in. A value in printf's format,
        in a `%b` argument or in an `echo -e` argument has its backslash
        escapes read after the mask: `\\n` in it becomes a line end. A
        `printf -v` prints nothing.
        """
        k = self.at(m.end())
        if self.text[max(m.end() - 3, 0):m.end()] == "<<<":
            return value_starts_line(self.words[k])[0], False
        if m.group(1) == "echo":
            escapes = False
            while re.fullmatch(r"-[neE]+", self.words[k]):
                for flag in self.words[k][1:]:
                    if flag in "eE":
                        escapes = flag == "e"
                k = self.following[k]
            return self.echoed(k, escapes)[0], escapes and self.valued[k]
        if self.words[k] == "-v":
            return False, False
        if self.words[k] == "--":
            k = self.following[k]
        leads, _, escaped = self.formatted(self.words[k], self.following[k])
        return leads, escaped or VALUE in self.words[k]

    def echoed(self, k: int, escapes: bool) -> tuple[bool, bool]:
        """`value_starts_line` of word `k` and every one after it, joined by spaces, their escapes read where `escapes`.

        Read word by word: the space after a word ends no escape of it, and
        begins none.
        """
        words = []
        while k and (escapes, k) not in self._echoed:
            words.append(k)
            k = self.following[k]
        after = self._echoed[escapes, k] if k else (False, False)
        for k in reversed(words):
            word = print_escapes(self.words[k]) if escapes else self.words[k]
            after = self._echoed[escapes, k] = value_starts_line(word, after)
        return after

    def formatted(self, fmt: str, k: int) -> tuple[bool, bool, bool]:
        """`value_starts_line` of what printf prints by `fmt` with word `k` and every one after it, and whether a `%b` reads escapes in a value.

        The format is read again while arguments are left, as printf does.
        Told from the answer for the arguments the next reading starts at,
        by what the format is to it: two texts alike to `value_starts_line`
        (`printf "a1 %s"`, `printf "a2 %s"`) are one format.
        """
        parts, takes = _printf_parts(fmt)
        form = tuple((kind, stars, value_starts_line(text, (True, False)), value_starts_line(text, (False, True)))
                     for kind, stars, text in parts)
        passes = []
        after = False, False, False
        while True:
            if (form, k) in self._formatted:
                after = self._formatted[form, k]
                break
            at, args = k, []
            while k and len(args) < takes:
                args.append(self.words[k])
                k = self.following[k]
            piece, escaped, stopped = _printf_pass(parts, args)
            passes.append((at, piece, escaped))
            if stopped or not takes or not k:
                break
        for at, piece, escaped in reversed(passes):
            after = self._formatted[form, at] = (*value_starts_line(piece, after[:2]), escaped or after[2])
        return after


def print_args(text: str) -> PrintArgs:
    """The `PrintArgs` of a text, one for every print of it and every rule that asks."""
    return _print_args(text, ANSI_MARKS.get())


@lru_cache(maxsize=256)
def _print_args(text: str, marked: bool) -> PrintArgs:
    """`print_args`; `marked`: ANSI_MARKS, which `_ansi_c` reads the text under."""
    return PrintArgs(text)


def shell_prints(text: str) -> list[re.Match | PrintWord]:
    """Every `echo`/`printf` word of a shell line, and every `cat <<<`, failing closed (#513, #515)."""
    bare = ARRAY_LITERAL.sub(lambda m: " " * len(m.group()), unquoted(text))
    found: dict[int, re.Match | PrintWord] = {m.start(1): m for m in ANY_SHELL_PRINT.finditer(bare)}
    for p in print_words(text):
        found.setdefault(p.start(1), p)
    return [found[i] for i in sorted(found)]


def _shell_leads(text: str, m: re.Match | PrintWord) -> bool:
    """The print at `m` begins a line of its output with a value (`PrintArgs.printed`, #515)."""
    return print_args(text).printed(m)[0]


def escape_expansion(unit: Logical) -> bool:
    """A shell line has printf or `echo -e` read backslash escapes in a value (#515).

    Every `echo`/`printf` word of the line, failing closed: a value in
    printf's format (`printf "$(shown "$V")"`, `printf -- "x $V\\n"`), a `%b`
    conversion of a value, an `echo -e` of one. The mask turns a line end
    into `?`, but leaves `\\n` -- a backslash and a letter -- for printf to
    turn into one.
    """
    if unit.lang == "sh":
        pieces = [unit.text, *substitution_bodies(unit.text)]
    elif unit.lang == "sh-heredoc" and unit.expands:
        pieces = substitution_bodies(unit.text, heredoc=True)
    else:
        return False
    # A print inside a substitution too (#515): what printf makes of a `\n`
    # there is captured into the line's text, or printed where its own
    # redirect sends it (`echo "x $(printf "$(shown "$V")")"`).
    return any(print_args(piece).printed(m)[1] for piece in pieces for m in shell_prints(piece))


NUMERIC_NAME = "numeric printf"  # in the finding's text, not a name


def numeric_reads(fmt: str) -> tuple[bool, ...]:
    """For each argument one reading of printf's format takes, whether a numeric conversion of `fmt` reads it (#515).

    A `*` width or precision reads a number, and so does every conversion
    but `%s`, `%q` and `%b` -- `%d`, `%x`, `%f`, `%c`, `%(...)T` and one the
    guard can't read, failing closed.
    """
    out: list[bool] = []
    i = 0
    while i < len(fmt):
        if fmt.startswith("\\\\", i) or fmt.startswith("%%", i):
            i += 2
            continue
        if fmt[i] != "%":
            i += 1
            continue
        m = PRINTF_CONVERSION.match(fmt, i)
        out += [True] * m.groups()[:2].count("*")
        out.append(m.group(3) not in ("s", "q", "b"))
        i = max(m.end(), i + 1)
    return tuple(out)


def numeric_positions(fmt: str, count: int) -> list[int]:
    """The indexes of printf's `count` arguments that a numeric conversion of `fmt` reads: the format is read again while arguments are left (#515)."""
    reads = numeric_reads(fmt)
    return [n for n in range(count) if reads and reads[n % len(reads)]]


def numeric_printf_args(unit: Logical) -> list[str]:
    """The argument words, as they stand on the line, that a numeric conversion of a shell printf reads (#515).

    bash's printf names a word it can't read as a number in its error, on
    stderr -- the log --, whatever its own output does: `printf '%d' "$V" >
    f` prints `printf: Z` and, after the value's line end, `::error::...`.
    Every printf word of a shell line is read (`printf -v` too), and of every
    substitution on it or on a line of an unquoted shell heredoc, which the
    shell runs; where the format holds a value, every argument is read,
    failing closed. A word several printfs of a text read is named once, and
    arguments read before from the same word on by the same conversions
    aren't walked again (#574).
    """
    if unit.lang == "sh":
        pieces = [unit.text, *substitution_bodies(unit.text)]
    elif unit.lang == "sh-heredoc" and unit.expands:
        pieces = substitution_bodies(unit.text, heredoc=True)
    else:
        return []
    out: list[str] = []
    for piece in pieces:
        args = print_args(piece)
        named: set[int] = set()
        walked: set[tuple[tuple[bool, ...], int]] = set()
        for m in print_words(piece, assigning=True):
            if m.group(1) != "printf":
                continue
            k = args.at(m.end())
            if args.words[k] == "-v":
                k = args.following[args.following[k]]
            if args.words[k] == "--":
                k = args.following[k]
            reads = (True,) if VALUE in args.words[k] else numeric_reads(args.words[k])
            k = args.following[k]
            while k and reads and (reads, k) not in walked:
                walked.add((reads, k))
                for numeric in reads:
                    if numeric and k and k not in named:
                        named.add(k)
                        start, end = args.spans[k]
                        out.append(piece[start:end])
                    k = args.following[k]
    return out


EVAL_NAME = "<eval>"
EVAL_WORDS = ("eval",)


def runs_eval(unit: Logical) -> bool:
    """A shell line runs `eval`, on the line or in a substitution of it or of an unquoted shell heredoc's line (#515).

    A word that, with its quotes and backslashes removed and its path cut
    off, is `eval` -- after a prefix too (`command eval`, `builtin eval`),
    or an argument word (`echo eval`), failing closed.
    """
    if unit.lang == "sh":
        pieces = [unit.text, *substitution_bodies(unit.text)]
    elif unit.lang == "sh-heredoc" and unit.expands:
        pieces = substitution_bodies(unit.text, heredoc=True)
    else:
        return False
    for piece in pieces:
        words = unquoted(piece, "x")
        for w in SHELL_WORD.finditer(words):
            if dequoted(piece[w.start():w.end()]).rsplit("/", 1)[-1] in EVAL_WORDS:
                return True
    return False


def word_value(word: str) -> str:
    """A shell word as the command it is passed to gets it: quotes removed, a backslash's escape resolved (#520).

    In double quotes only `\\`, `"`, `$` and a backtick are escaped; a
    `$'...'` string keeps its escapes as written.
    """
    out, i = [], 0
    while i < len(word):
        c = word[i]
        if c == "'" or word.startswith("$'", i):
            start = i + (2 if c == "$" else 1)
            end = word.find("'", start)
            while c == "$" and end > 0 and (end - start - len(word[start:end].rstrip("\\"))) % 2:
                end = word.find("'", end + 1)  # `$'a\'b'`: an escaped quote
            end = len(word) if end < 0 else end
            out.append(as_written(word[start:end]))
            i = end + 1
        elif c == '"':
            i += 1
            while i < len(word) and word[i] != '"':
                if word[i] == "\\" and word[i + 1:i + 2] in ('"', "\\", "$", "`"):
                    i += 1
                out.append(word[i:i + 1])
                i += 1
            i += 1
        elif c == "\\":
            out.append(word[i + 1:i + 2])
            i += 2
        else:
            out.append(c)
            i += 1
    return "".join(out)


# The commands whose arguments are code the shell runs: an `eval` now, a trap later.
CODE_WORDS = ("eval", "trap")


def statement_codes(statement: str) -> list[str]:
    """The code an `eval` or a trap in a shell statement runs, as the command gets it (#520).

    The command word read with its quotes and backslashes removed and its
    path cut off, wherever it stands on the statement (`command eval`,
    `builtin trap`), failing closed. An `eval`'s words after a `--` joined
    by blanks; a trap's first word that is no option.
    """
    codes = []
    words = shell_words(statement)
    for i, word in enumerate(words):
        command = dequoted(word).rsplit("/", 1)[-1]
        if command not in CODE_WORDS:
            continue
        args = without_redirects(words[i + 1:])
        if command == "eval":
            args = args[1:] if args[:1] == ["--"] else args
            codes.append(" ".join(word_value(w) for w in args))
            break  # the rest of the statement is eval's text
        code = [w for w in args if w not in ("--", "-p", "-l")][:1]
        if code:
            codes.append(word_value(code[0]))
    return codes


def env_line_leads(checker: "Checker", k: int, envfile: set[int]) -> bool:
    """A line written to an env file begins with a value, masked or not (#515).

    `$GITHUB_ENV`, `$GITHUB_OUTPUT` and `$GITHUB_STATE` take the text before
    the first `=` (or `<<`) as the entry's name, `$GITHUB_PATH` the whole
    line as a directory: a value there -- even a masked one, which holds no
    line end -- picks the name (`BASH_ENV=...`, `NODE_OPTIONS=...`, another
    output) or the path, and a value that is a whole line can end a
    multi-line `name<<EOF` value early. Read on a shell line that writes an
    env file anywhere (a redirect, `tee`, `dd of=`) or stands in a group or
    compound redirected to one -- every print of the line, failing closed --,
    on a line of an unquoted shell heredoc written there, and for every print
    call of a Python or Node heredoc that writes there.
    """
    unit = checker.units[k]
    if is_comment_unit(unit) or checker.helper_line(k):
        return False
    if unit.lang in ("sh", "sh-heredoc") and (unit.lang == "sh" or unit.expands):
        # A print inside a substitution that writes an env file itself
        # (`x=$(echo "$(shown "$V")" >> "$GITHUB_ENV")`, #515), on a shell
        # line or a line of an unquoted shell heredoc, wherever that goes.
        bodies = substitution_bodies(unit.text, heredoc=unit.lang == "sh-heredoc")
        if any(_shell_leads(body, m) for body in bodies if ENV_FILE.search(body) for m in shell_prints(body)):
            return True
    if unit.lang == "sh":
        # A print whose statement goes on over an open quote's line end is
        # read joined (#520): an env-file write there, a value at the start
        # of any line it prints.
        continued = checker.continued.get(k)
        text = continued.text if continued is not None else unit.text
        if not (any(ENV_FILE.search(t) for t in (continued.readings if continued is not None else (text,)))
                or k in envfile):
            return False
        prints = continued.prints(unit.text) if continued is not None else shell_prints(unit.text)
        return any(_shell_leads(text, m) for m in prints)
    if unit.lang == "sh-heredoc":
        opener = checker.units[unit.origin].text if unit.origin >= 0 else ""
        if not unit.expands or not (unit.dest == "envfile" or (unit.dest == "pipe" and ENV_FILE.search(opener))):
            return False
        head = unit.text.lstrip(LINE_SPACE)
        return head.startswith("`") or (head.startswith("$") and _expansion_end(head, 0) is not None)
    if unit.lang in ("py", "js") and unit.dest == "envfile":
        # The calls that write there: stdout, unless the opener writes only
        # another descriptor there (`2>> "$GITHUB_OUTPUT"`), and stderr where
        # the opener sends it there (as `envfile_template` reads them).
        opener = checker.units[unit.origin].text if unit.origin >= 0 else ""
        stderr = STDERR_TO_ENV_FILE.search(HEREDOC.sub(" ", opener)) is not None
        return any(call.read_by(not unit.fd_logged, stderr) and leading_print(call, unit.lang)
                   for call in print_calls(checker.joined(k), unit.lang))
    return False


# `$(mktemp ...)`, quoted or not: a fresh file, never a standard stream.
MKTEMP = re.compile(r"""^("?)\$\(\s*mktemp\b[^()`;|&<>]*\)\1$""")


# The words that set or empty the variables they name (#517): a target
# without a value, a nameref's (`declare -n x=y`, and the variable it names,
# #520) and one under an attribute that changes what an assignment stores.
BINDERS = frozenset({"unset", "local", "declare", "typeset", "export", "readonly"})
# Such attributes (#520): case (`-l`, `-u`, `-c`), a nameref (`-n`), integer
# (`-i`) and arrays (`-a`, `-A`) -- `declare -l f=/DEV/STDERR` is
# `/dev/stderr`.
VALUE_ATTRIBUTES = frozenset("lucniaA")
# A target name, subscripted or not (`RUNNER_TEMP[0]` is `RUNNER_TEMP`); the
# base name is group 1.
BOUND_NAME = re.compile(r"([A-Za-z_][A-Za-z0-9_]*)(?:\[.*\])?")
# What the guard can't name a target by: an expansion, a backtick, a glob or
# a brace expansion (`unset $n`, `unset "$1"`, `unset ${!p@}`, `unset x{1,2}`).
RUNTIME_NAME = re.compile(r"[$`*?]|\{[^}]*(?:,|\.\.)")
# Every word `Bindings.read_words` reads the words after.
READ_WORDS = BINDERS | set(READERS) | {"printf", "alias", "hash", "function", "eval", "trap"}
# How deep the text of an `eval` is read again as statements.
EVAL_DEPTH = 3


# A redirect operator at a word's start, after a descriptor's number or a
# `{name}` the shell picks a descriptor for (`{fd}</dev/null`, #520).
REDIRECT_WORD = re.compile(r"(?:[0-9]*|\{[A-Za-z_][A-Za-z0-9_]*\})(?:<<<|<<-?|<>|<&|>&|>>|>\||&>>|&>|<|>)")
# The words that run the command after them, and the options they take
# before it (`time -p`, `command -p`, `exec -a name`, #520).
COMMAND_PREFIXES = frozenset({"!", "time", "command", "builtin", "exec", "{", "}"})


def without_redirects(words: list[str], start: int = 0, most: int | None = None) -> list[str]:
    """A statement's words without its redirects and their targets (`2> /dev/null`, `<"$f"`, `<<< "$v"`, `{fd}<f`).

    Read from word `start` on, no further than to the first `most` words.
    """
    out, skip = [], False
    for i in range(start, len(words)):
        if len(out) == most:
            break
        word = words[i]
        if skip:
            skip = False
        elif (op := REDIRECT_WORD.match(word)) is not None:
            skip = op.end() == len(word)  # the target is the next word
        else:
            out.append(word)
    return out


def runtime_code(words: list[str]) -> bool:
    """The words an `eval` or a trap runs expand outside single quotes: the code is built at run time (#520)."""
    return any(re.search(r"[$`]", Checker._outside_single_quotes(w)) for w in words)


@dataclass
class Bindings:
    """What a body sets, empties or rebinds, for the redirect target trust (#517, #520).

    `assigned`: every name's right-hand sides (None for one the guard can't
    read: `unset`, `read`, `declare -l`, ...). `unknown`: a binder names its
    target at run time (`unset $n`, `fn() { unset "$1"; }`) or `eval` runs
    text with an expansion, so any name may be set -- no name or runner
    directory is trusted. `rebound`: `unknown` but for an `eval` of text
    with an expansion, which the `<eval>` rule refuses unless every name it
    expands is constant: no name is constant (#520). `mktemp`: the body may
    rebind `mktemp`.
    """

    assigned: dict[str, list[str | None]] = field(default_factory=dict)
    unknown: bool = False
    rebound: bool = False
    mktemp: bool = False

    def bind(self, name: str, rhs: str | None = None) -> None:
        self.assigned.setdefault(name, []).append(rhs)

    def read_words(self, words: list[str], depth: int = 0, raw: list[str] | None = None) -> None:
        """The binders, `printf -v`, `alias`, `hash -p`, `function` and `eval` among a statement's words.

        Read wherever such a word stands on the statement, failing closed
        (`f() { local x; ...`), each word compared as given and with its
        quotes and backslashes removed (`\\unset`, `un""set`, #520).
        """
        for i, word in enumerate(words):
            if word not in READ_WORDS:
                continue
            # A printf's first two tell whether it binds a name: read to the
            # statement's end for each, many on one line took quadratic time (#574).
            args = without_redirects(words, i + 1, 2 if word == "printf" else None)
            if word in BINDERS:
                flags = [w for w in args if re.fullmatch(r"[-+][A-Za-z]+", w)]
                nameref = any(w.startswith("-") and "n" in w for w in flags)
                attributed = word != "unset" and any(w.startswith("-") and set(w[1:]) & VALUE_ATTRIBUTES
                                                     for w in flags)
                for target in args:
                    if target in flags or target == "--":
                        continue  # an option
                    name, eq, value = target.partition("=")
                    name = name.removesuffix("+")
                    bound = BOUND_NAME.fullmatch(name)
                    if bound is None:
                        if RUNTIME_NAME.search(name) is not None:
                            self.unknown = self.rebound = True
                        continue
                    if not eq or attributed or bound.group(1) != name:
                        self.bind(bound.group(1))
                    if nameref and word != "unset":
                        # The nameref's target is set through it (`declare -n
                        # r=f`, then `r=/dev/stderr`); one without a target
                        # takes it from its first assignment (`r=f`), which
                        # the guard doesn't follow.
                        named = BOUND_NAME.fullmatch(value) if eq else None
                        if named is not None:
                            self.bind(named.group(1))
                        elif not eq or RUNTIME_NAME.search(value):
                            self.unknown = self.rebound = True
            elif word in READERS and word != "let":
                # `read "f"`, `mapfile 'f'` (#520): every name-shaped word
                # after it, an option's argument too, as `assignments` reads
                # the plain spelling.
                for target in args:
                    bound = BOUND_NAME.fullmatch(target)
                    if bound is not None:
                        self.bind(bound.group(1))
                    elif RUNTIME_NAME.search(target):
                        self.unknown = self.rebound = True
            elif word == "printf" and args and args[0].startswith("-v") and (len(args[0]) > 2 or len(args) > 1):
                # `printf -v f`, and `-v` glued to the name (`printf -vf`, #520).
                target = args[0][2:] or args[1]
                self.bind(target)
                bound = BOUND_NAME.fullmatch(target)
                if bound is not None:
                    self.bind(bound.group(1))
                elif RUNTIME_NAME.search(target):
                    self.unknown = self.rebound = True
            elif word == "alias" and any("=" in w or re.search(r"[$`]", w) for w in args):
                # Any alias definition (#520): `alias u=unset`, then `u
                # RUNNER_TEMP`, runs a binder the guard can't see by name --
                # one built at run time too (`alias $c`, `alias ${c}`).
                self.unknown = self.rebound = self.mktemp = True
            elif word == "alias" and any("mktemp" in w or RUNTIME_NAME.search(w.partition("=")[0]) for w in args):
                self.mktemp = True  # `alias -- mktemp=...`, `alias x=y mktemp=...`
            elif word == "hash" and any(w.startswith("-") and "p" in w for w in args):
                self.mktemp = True  # `hash -p /bin/echo mktemp`: any name may run another program
            elif word == "function" and args and args[0].startswith("mktemp"):
                self.mktemp = True
            elif word == "trap" and (code := [w for w in args if w not in ("--", "-p", "-l")][:1]) \
                    and code[0] not in ("", "-"):
                # A trap's command is code, run later (#520): read as eval's,
                # built at run time where its word expands outside single
                # quotes (`trap "$cmd" EXIT`; `trap 'rm -f "$f"' EXIT` is not).
                text = code[0]
                at = i + 1 + args.index(code[0])
                if runtime_code(raw[at:at + 1] if raw is not None else [text]):
                    self.unknown = self.rebound = self.mktemp = True
                if "mktemp" in text:
                    self.mktemp = True
                self.read_code(text, depth)
            elif word == "eval":
                # `eval -- f=...` (#520): `--` ends eval's options, it is no code.
                skip = 1 if args[:1] == ["--"] else 0
                text = " ".join(args[skip:])
                if runtime_code(raw[i + 1 + skip:] if raw is not None else args[skip:]):
                    self.unknown = self.mktemp = True  # not `rebound`: see `Bindings`
                if "mktemp" in text:
                    self.mktemp = True
                self.read_code(text, depth)
                break  # the rest of the statement is eval's text, read above

    def read_code(self, text: str, depth: int) -> None:
        """The code of an `eval` or a trap, read again as statements, up to EVAL_DEPTH deep.

        Beyond that depth the code isn't read: any name may be set there, so
        none is trusted (`unknown`), failing closed (#520).
        """
        if depth >= EVAL_DEPTH:
            self.unknown = self.rebound = self.mktemp = True
            return
        for statement, _, _ in statements_of(text):
            self.read_statement(statement, depth + 1)

    def read_statement(self, statement: str, depth: int = 0, seen: frozenset[str] = frozenset()) -> None:
        """A statement's bindings; `seen`: the names `assignments` reads on its line (#520).

        Inside the text of an `eval` or a trap (`depth` > 0) every assignment
        word binds its name, read as unknown (`eval 'f=/dev/stderr'`). A
        binder's target with a value binds its name as unknown where
        `assignments` doesn't read it: a name quoted or escaped (`declare -g
        "f=/dev/stderr"`), or one it misses (`export -- f=...`, a binder
        after another command on the line). A command word the guard can't
        read literally -- with an expansion or a backtick (`$u RUNNER_TEMP`,
        `${x}unset`, `$(echo unset)`), or ANSI-C quoted (`$'\\x75nset'`) --
        may be any binder: no name is trusted.
        """
        words = shell_words(statement)
        self.read_words([w.strip("\"'") for w in words], depth, words)
        self.read_words([dequoted(w) for w in words], depth, words)
        if depth:
            for name, _ in assignments(Logical(0, statement.strip(), "sh")):
                self.bind(name)
            self.read_command_words(statement)
        plain = [dequoted(w) for w in words]
        for i, word in enumerate(plain):
            if word not in BINDERS:
                continue
            for raw, target in zip(words[i + 1:], plain[i + 1:]):
                name, eq, _ = target.partition("=")
                bound = BOUND_NAME.fullmatch(name.removesuffix("+"))
                if eq and bound is not None and (re.search(r"""["'\\]""", raw.partition("=")[0])
                                                 or bound.group(1) not in seen):
                    self.bind(bound.group(1))

    def read_command_words(self, text: str) -> None:
        """A shell line's command words the guard can't read literally void every name's trust (#520).

        A word with an expansion or a backtick, or ANSI-C quoted, where a
        statement's command stands (`$u RUNNER_TEMP`, `${x}unset`, `$(echo
        unset) f`, `$'\\x75nset'`) may run any binder. Read on the line's
        code with `[[ ... ]]` and `(( ... ))` blanked, whose operands are no
        commands, and from after a case pattern's `)` where the line holds
        one before any `(`.
        """
        bare = unquoted(text, "x")
        for m in re.finditer(r"\[\[.*?\]\]|\(\(.*?\)\)", bare):
            text = text[:m.start()] + " " * (m.end() - m.start()) + text[m.end():]
        pattern = re.match(r"[^()]*\)", unquoted(text, "x"))
        if pattern is not None:
            text = " " * pattern.end() + text[pattern.end():]
        # `<&-`, `<&3`: a duplication, not a background `&` that ends a statement.
        text = re.sub(r"(?<=<)&", "_", text)
        for statement, _, _ in statements_of(text):
            words = without_redirects(shell_words(statement))
            command, prefixed, argument = None, False, False
            for w in words:
                if argument:
                    argument = False  # the name of `exec -a name`
                elif w in KEYWORDS or w in COMMAND_PREFIXES:
                    prefixed = prefixed or w in COMMAND_PREFIXES
                elif re.match(r"[A-Za-z_][A-Za-z0-9_]*(?:\[[^]]*\])?\+?=", w) or (prefixed and w.startswith("-")):
                    # An assignment before the command, a prefix's option
                    # (`time -p`, `command -p`, `exec -c`, `exec -a name`).
                    argument = prefixed and w.startswith("-") and "a" in w
                else:
                    command = w
                    break
            if command is not None and re.search(r"[$`]", command):
                self.unknown = self.rebound = self.mktemp = True


def bindings(units: list[Logical]) -> Bindings:
    """What the body's shell lines set, empty or rebind (`Bindings`)."""
    found = Bindings()
    unknown = open_assignments(units)  # an assignment whose quote goes on over an expansion (#520)
    for j, unit in enumerate(units):
        for name, rhs in assignments(unit):
            found.bind(name, None if j in unknown else rhs)
        if unit.lang != "sh" or is_comment(unit.text):
            continue
        seen = frozenset(name for name, _ in assignments(unit))
        for statement, _, _ in statements_of(code_of(unit.text)):
            found.read_statement(statement, seen=seen)
        found.read_command_words(code_of(unit.text))
        if re.search(r"\bBASH_ALIASES\b", dequoted(unit.text)):
            # Its elements are the aliases (#520): `BASH_ALIASES[u]=unset`,
            # `BASH_ALIASES+=([d]=declare)`, read as any alias definition.
            found.unknown = found.rebound = found.mktemp = True
        # A function or alias named `mktemp` in the body voids its trust (#517),
        # its quotes and backslashes removed too (#520).
        found.mktemp = found.mktemp or any(re.search(
            r"(?:^|[\s;&|(){}])(?:function\s+mktemp\b|mktemp\s*\(\s*\)|alias\s+mktemp=)", text) is not None
            for text in (unit.text, dequoted(unit.text)))
    # The command table and the search path pick what `mktemp` runs (#520):
    # `BASH_CMDS[mktemp]=/bin/echo`, `PATH="$dir:$PATH"`.
    found.mktemp = found.mktemp or bool({"BASH_CMDS", "PATH"} & found.assigned.keys())
    return found


def file_target_names(body: Body) -> tuple[frozenset[str], frozenset[str]]:
    """What a stdout redirect target may expand and still be read as a file (#517: FILE_TARGETS, TRUSTED_DIRS).

    The runner directories (RUNNER_DIRS) that neither the body assigns
    anywhere (`RUNNER_TEMP=/dev`, `export ...`, `read`, `for`) nor the step's
    `env:` sets; and the names the body assigns -- the step's `env:` doesn't
    set them -- whose every assignment is `$(mktemp ...)`, options and
    literal arguments only (no `;`, `|`, `&`, `<`, `>`, `(` or backtick), or
    a path `unreadable_target` reads as a plain file with no name of the
    body's own: a literal, or one of those directories with a literal rest.
    An assignment the guard reads as unknown (`read`, `for`, an append, an
    element), an array (`f=(...)`) or any other expansion leaves the name
    out, failing closed, and so does one used on a shell line where no
    assignment of it holds (#586, `Holding.held`: `echo "$V" > "$f"`, then
    `f=g`). Since #520 the words that set a name are read with
    their quotes and backslashes removed (`\\unset`, `un""set`), a
    subscripted target counts for its name (`unset "RUNNER_TEMP[0]"`), an
    attribute that changes the value (`declare -l f=/DEV/STDERR`) leaves the
    name out, and a target named at run time (`unset $n`, `fn() { unset
    "$1"; }`) or an `eval` of an expansion leaves every name and directory
    out (`Bindings`); `mktemp` is no longer trusted after an `alias` naming
    it in any word, `hash -p`, an `eval` of text naming it, or an
    assignment to `BASH_CMDS` or `PATH`.
    """
    units = logical_lines(body.lines)
    found = bindings(units)
    # A search path from the step's `env:` picks what `mktemp` runs too.
    found.mktemp = found.mktemp or "PATH" in body.env
    if found.unknown:
        return frozenset(), frozenset()
    assigned = found.assigned
    dirs = frozenset(RUNNER_DIRS - assigned.keys() - body.env.keys())
    names = frozenset(
        name for name, values in assigned.items()
        if name not in body.env and name not in RUNNER_DIRS and all(
            rhs is not None and not rhs.startswith("+")
            and ((MKTEMP.match(rhs) is not None and not found.mktemp)
                 or ("(" not in rhs and not unreadable_target(rhs, frozenset(), dirs, runner_files=False)))
            for rhs in values))
    if not names:
        return names, dirs
    # Where the body hasn't set it yet the name holds what an earlier step
    # set (#586: `echo "$V" > "$f"`, then `f=g`): every shell line that
    # expands it must stand where an assignment holds (`Holding.held`).
    places: dict[str, list[tuple[int, str | None]]] = {}
    for j, unit in enumerate(units):
        for name, rhs in assignments(unit):
            places.setdefault(name, []).append((j, rhs))
    holding = Holding(units, blocks_of(units), places, joins=True)
    uses: dict[str, list[int]] = {}
    for k, unit in enumerate(units):
        if unit.lang == "sh" and not is_comment(unit.text):
            for name in {ref for ref, _, _ in shell_refs(unit.text)} & names:
                uses.setdefault(name, []).append(k)
    return frozenset(name for name in names if all(holding.held(name, k) for k in uses.get(name, []))), dirs


def audit_body(body: Body, siblings: list[Body] | None = None, entries: tuple[Allowed, ...] = ALLOWED,
               used: set[Allowed] | None = None) -> list[dict]:
    """The findings of one run body.

    Where bash ends a command at a line end the reading before #520 joined
    across (`read_apart`: an even run of trailing backslashes, `echo "$V"
    \\\\`, then `# > f`), the body is read both ways -- joined, as before,
    and apart, as bash runs it -- and what either refuses is refused, so the
    print is read as the log line it is without a refusal of the joined
    reading lost.

    Where a shell line leaves a quote, a `${`, a `$(`, a backtick or a
    `$'` open over its line end (`reads_on`), the body is read once more as
    bash reads it -- joined at the backslashes bash joins at, and each
    statement on over the lines it leaves open as one unit (`quote_joined`)
    -- and what that reading refuses is refused too (#520). So every rule
    -- the bindings and the redirect target trust, the constant rule, a
    trap's or an `eval`'s code, an `exec` redirect, the summary -- reads a
    line that starts inside a quote in it, not as a statement of its own: a
    mask there covers nothing (`x="$V"`, `msg="`, `x=$(shown "$x")`, `"`,
    `echo "x $x"`, a gap since #513).

    Where a shell line holds an escaped quote in a `$'...'` string
    (`marks_quotes`: `x=$'\\''; echo "$VALUE"`), the body is read once more
    as under `quote_joined`, with those quotes marked (ANSI_MARKS), so no
    rule takes one for the string's end, and what that reading refuses is
    refused too (#569). An entry's check, line or assignment is compared
    with the text as written (`as_written`).

    Where a reading takes a `<<` that is text to bash for a heredoc opener
    (`stray_heredoc_opener`: `echo "use <<EOF"`, `echo ok # <<EOF`), each of
    those readings is taken once more with such a `<<` opening no heredoc
    (STRAY_SKIPPED), so the lines up to its delimiter are read as the
    statements they are, and what any reading refuses is refused (#520).

    The print readings (`PRINTS_MEMO`) are shared by all readings of the
    body: they read a line's text and the body's trusted file targets,
    none of the readings' flags, so a line every reading holds is read once
    (#523).

    Where a reading is given less than the text, as that nests too deep, the
    line is refused (`DeepCuts`, #597).

    `used` gains the entries that suppress a finding: those that applied to
    one no reading reports (`Uses`, #576).
    """
    uses = Uses()
    memo = PRINTS_MEMO.set({}) if PRINTS_MEMO.get() is None else None
    cuts = DeepCuts()
    token = DEEP_CUTS.set(cuts)
    limit = sys.getrecursionlimit()
    sys.setrecursionlimit(max(limit, stack_depth() + RECURSION_FRAMES))
    try:
        findings = _audit_body_readings(body, siblings, entries, uses)
    finally:
        sys.setrecursionlimit(limit)
        DEEP_CUTS.reset(token)
        if memo is not None:
            PRINTS_MEMO.reset(memo)
    if used is not None:
        used |= uses.suppressing()
    return findings + [finding(
        body.path, body.first_line + index, body.step,
        f"`{DEEP_SUBSTITUTION_NAME}`: this line nests substitutions (`$(...)`, backticks, `<(...)`) more than "
        f"{SUBSTITUTION_DEPTH} deep, or `${{...}}` more than {EXPANSION_DEPTH} deep, deeper than the guard reads. "
        "Split it into statements of their own.") for index in cuts.reported(body.lines)]


def stack_depth() -> int:
    """The frames on the caller's stack, its own included."""
    frame, depth = sys._getframe(1), 0
    while frame is not None:
        frame, depth = frame.f_back, depth + 1
    return depth


def _audit_body_readings(body: Body, siblings: list[Body] | None, entries: tuple[Allowed, ...],
                         uses: Uses) -> list[dict]:
    """`audit_body`'s readings, each once, what any refuses refused."""
    taken: list[int] = []
    token = STRAY_TAKEN.set(taken)
    try:
        findings = _audit_readings(body, siblings, entries, uses, [])
    finally:
        STRAY_TAKEN.reset(token)
    if taken:
        token = STRAY_SKIPPED.set(True)
        try:
            findings = _audit_readings(body, siblings, entries, uses, findings)
        finally:
            STRAY_SKIPPED.reset(token)
    if extended_strays(body.lines):
        # A `<<` in a `$[` or after an escaping backslash (#523): read once
        # more with it opening nothing too, the readings above unchanged.
        tokens = STRAY_SKIPPED.set(True), STRAY_EXTENDED.set(True)
        try:
            findings = _audit_readings(body, siblings, entries, uses, findings)
        finally:
            STRAY_EXTENDED.reset(tokens[1])
            STRAY_SKIPPED.reset(tokens[0])
    if nested_strays(body.lines):
        # A `<<` in a quote inside a backtick, in a backtick closed on its
        # line or in an array subscript (#523): read once more with it
        # opening nothing too, the readings above unchanged.
        tokens = STRAY_SKIPPED.set(True), STRAY_EXTENDED.set(True), STRAY_NESTED.set(True)
        try:
            findings = _audit_readings(body, siblings, entries, uses, findings)
        finally:
            STRAY_NESTED.reset(tokens[2])
            STRAY_EXTENDED.reset(tokens[1])
            STRAY_SKIPPED.reset(tokens[0])
    tight = tight_lines(body.lines) if "<" in "\n".join(body.lines) else {}
    if tight and ("<<" in "\n".join(body.lines) or any("<<" in joined for joined, _ in tight.values())):
        # A line joined at a backslash inside a word (#523): read once more
        # as bash joins it -- with nothing -- wherever a `<<` is text, the
        # readings above unchanged.
        tokens = STRAY_SKIPPED.set(True), STRAY_EXTENDED.set(True), STRAY_NESTED.set(True)
        tight_token = STRAY_TIGHT.set(tight)
        try:
            findings = _audit_readings(body, siblings, entries, uses, findings)
        finally:
            STRAY_TIGHT.reset(tight_token)
            STRAY_NESTED.reset(tokens[2])
            STRAY_EXTENDED.reset(tokens[1])
            STRAY_SKIPPED.reset(tokens[0])
    return findings + [finding(
        body.path, body.first_line + i, body.step,
        f"`{OTHER_SPACE_NAME}`: this statement holds whitespace other than a space or a tab outside quotes (a "
        "no-break space, a form feed, ...), or this line of a Node heredoc a U+2028 or U+2029 after a '//'. bash reads the one "
        "as a character of the word it stands in -- so x=\"$value\" after a no-break space is a command, which bash "
        "names with the value in its error -- and Node ends the comment at the other, while the guard would read "
        "both as a blank, so it can't tell what the line runs. Write a space, or quote the text; in Node, end the "
        "line after the comment.")
        for i in other_whitespace_lines(body.lines)]


def nested_strays(lines: list[str]) -> bool:
    """A reading takes a `<<` for a heredoc opener that only STRAY_NESTED reads as text (#523).

    ``: `echo "<<true"` ``, ``: `cat <<true` ``, `a[1<<true]=x`: bash reads
    no heredoc there, and the lines up to `true` as statements. Told as
    `extended_strays` tells its own, read under STRAY_EXTENDED with and
    without STRAY_NESTED; only where the body holds a `<<` and a backtick,
    or a `[` before a `<<` (on a line joined at a backslash too).
    """
    text = "\n".join(lines)
    if "<<" not in text or ("`" not in text and "[" not in text[:text.rfind("<<")]):
        return False
    for flags in ((), (BASH_JOINS,), (BASH_JOINS, QUOTE_JOINS)):
        taken: dict[bool, list[int]] = {False: [], True: []}
        for nested, found in taken.items():
            tokens = [flag.set(True) for flag in flags]
            token, ext, nest = STRAY_TAKEN.set(found), STRAY_EXTENDED.set(True), STRAY_NESTED.set(nested)
            try:
                logical_lines(lines)
            finally:
                STRAY_NESTED.reset(nest)
                STRAY_EXTENDED.reset(ext)
                STRAY_TAKEN.reset(token)
                for flag, t in reversed(list(zip(flags, tokens))):
                    flag.reset(t)
        if set(taken[True]) != set(taken[False]):
            return True
    return False


def extended_strays(lines: list[str]) -> bool:
    """A reading takes a `<<` for a heredoc opener that only STRAY_EXTENDED reads as text (#523).

    `: $[ 1<<true ]`, `: \\<<true`: bash reads no heredoc there, and the
    lines up to `true` as statements. Told by the openers `logical_lines`
    takes (STRAY_TAKEN) in each reading `audit_body` may take, read with
    and without STRAY_EXTENDED.
    """
    text = "\n".join(lines)
    if "<<" not in text or not ("$[" in text or "\\<<" in text or "((" in text):
        return False
    for flags in ((), (BASH_JOINS,), (BASH_JOINS, QUOTE_JOINS)):
        taken: dict[bool, list[int]] = {False: [], True: []}
        for extended, found in taken.items():
            tokens = [flag.set(True) for flag in flags]
            token, ext = STRAY_TAKEN.set(found), STRAY_EXTENDED.set(extended)
            try:
                logical_lines(lines)
            finally:
                STRAY_EXTENDED.reset(ext)
                STRAY_TAKEN.reset(token)
                for flag, t in reversed(list(zip(flags, tokens))):
                    flag.reset(t)
        if set(taken[True]) != set(taken[False]):
            return True
    return False


def _audit_readings(body: Body, siblings: list[Body] | None, entries: tuple[Allowed, ...],
                    uses: Uses, findings: list[dict]) -> list[dict]:
    """`findings` and those of the plain reading and of each other reading `audit_body` takes, each once."""
    readings: list[tuple[ContextVar[bool], ...]] = [()]
    if read_apart(body.lines):
        readings.append((BASH_JOINS,))
    if reads_on(body.lines):
        readings.append((BASH_JOINS, QUOTE_JOINS))
    if marks_quotes(body.lines):
        readings.append((BASH_JOINS, QUOTE_JOINS, ANSI_MARKS))
    for flags in readings:
        tokens = [flag.set(True) for flag in flags]
        try:
            other = _audit_trusted(body, siblings, entries, uses)
        finally:
            for flag, token in reversed(list(zip(flags, tokens))):
                flag.reset(token)
        seen = {tuple(f.items()) for f in findings}
        findings = findings + [f for f in other if tuple(f.items()) not in seen]
    # A delimiter that runs on (#552) is reported once on a line another
    # reading refuses as `<heredoc delimiter>` already (`cat <<E:\ `, which
    # the line readings join at the backslash, bash doesn't).
    refused = {(f["path"], f["line"], f["step"]) for f in findings
               if f["message"].startswith(f"`{PARTLY_QUOTED_NAME}`") and not f["message"].startswith(RUNS_ON_FINDING)}
    return [f for f in findings
            if not (f["message"].startswith(RUNS_ON_FINDING) and (f["path"], f["line"], f["step"]) in refused)]


def checks_of(body: Body) -> Checks:
    """The checks of a body that run and stop the step, read once for its lines (#572).

    In the one reading nearest to bash's -- a statement over the lines of a
    quote as one unit, a `<<` that is text opening nothing --, whatever
    reading asks: where another reading takes the lines of a quote (an
    `awk` script's) for statements, the structure around them is not the
    body's.
    """
    if body.structure is None or body.structure[0] != body.lines:
        body.structure = list(body.lines), Context().run(_read_checks, body)
    return body.structure[1]


def _read_checks(body: Body) -> Checks:
    """`checks_of`, in a context of its own."""
    for flag in (BASH_JOINS, QUOTE_JOINS, ANSI_MARKS, STRAY_SKIPPED, STRAY_EXTENDED, STRAY_NESTED):
        flag.set(True)
    STRAY_TIGHT.set(tight_lines(body.lines))
    cuts = DeepCuts()
    DEEP_CUTS.set(cuts)
    units = logical_lines(body.lines)
    # A heredoc opener a line continuation splits (`cat <\\`, then `<E`):
    # bash reads the lines after it as the heredoc's, the guard as code, so
    # the guard can't tell where the heredoc ends and no line of the body is
    # a check, failing closed (#582). The opener is refused as `<heredoc opener>`.
    checks = Checks(tight_units(units), body.path.endswith(".sh"), bool(split_heredoc_openers(units)))
    # Nor is one where the readings weren't given all of the text (#597).
    return Checks(tight_units(units), body.path.endswith(".sh"), True) if cuts else checks


# Whether a body's lines hold a `source` check, by body and check text, while
# `audit` reads a file's bodies, whose lines nothing changes then (#558). A
# body is held with its answers, so an id is never another body's while the
# memo lives.
SOURCE_MEMO: ContextVar[dict[int, tuple[Body, dict[str, bool]]] | None] = ContextVar("SOURCE_MEMO", default=None)


def source_check(body: Body, text: str) -> bool:
    """The body's lines hold the `source` check `text` on a line that runs it (#558).

    On a raw line, `//` read as a comment too, as before #543, so a line
    that starts with it constrains nothing -- and, in every reading
    `audit_body` takes of the body (`body_readings`), on a unit that runs
    the text (`check_text`). The body is read as one of its own, whatever
    reading or body asks, so the answer is its lines' alone and is kept
    with them: in `audit`'s memo for the file, else on the body, beside the
    lines it was read from -- lines changed since are read anew. A step
    that k others name as their source is read once, not k times.
    """
    memo = SOURCE_MEMO.get()
    if memo is not None:
        stands = memo.setdefault(id(body), (body, {}))[1]
    else:
        if body.checks is None or body.checks[0] != body.lines:
            body.checks = (list(body.lines), {})
        stands = body.checks[1]
    if text not in stands:
        # Whatever reading asks: the marks of the reading that set them are read back.
        token = ANSI_MARKS.set(True)
        try:
            stands[text] = any(text in line and not is_comment(line, True) for line in body.lines) and all(
                any(text in as_written(u.text) and not is_comment(u.text, True) and text in as_written(check_text(u))
                    for u in units)
                for units in body_readings(body.lines)) and checks_of(body).source(text)
        finally:
            ANSI_MARKS.reset(token)
    return stands[text]


def body_readings(lines: list[str]) -> list[list[Logical]]:
    """The units of every reading `audit_body` takes of a body with these lines (#558).

    Read in a context of its own, every flag at its default: what the
    answer is depends on the lines alone, not on the reading or the body
    the caller is in -- nor do the stray openers of these lines land in the
    caller's STRAY_TAKEN.
    """
    return Context().run(_body_readings, lines)


def _body_readings(lines: list[str]) -> list[list[Logical]]:
    """`body_readings`: the readings of `_audit_body_readings` and `_audit_readings`, in their order."""
    out: list[list[Logical]] = []
    cuts = DeepCuts()
    DEEP_CUTS.set(cuts)

    def read(*flags: tuple[ContextVar, object]) -> None:
        tokens = [(flag, flag.set(value)) for flag, value in flags]
        try:
            readings: list[tuple[ContextVar[bool], ...]] = [()]
            if read_apart(lines):
                readings.append((BASH_JOINS,))
            if reads_on(lines):
                readings.append((BASH_JOINS, QUOTE_JOINS))
            if marks_quotes(lines):
                readings.append((BASH_JOINS, QUOTE_JOINS, ANSI_MARKS))
            for joins in readings:
                joined = [flag.set(True) for flag in joins]
                try:
                    out.append(logical_lines(lines))
                finally:
                    for flag, token in reversed(list(zip(joins, joined))):
                        flag.reset(token)
        finally:
            for flag, token in reversed(tokens):
                flag.reset(token)

    taken: list[int] = []
    read((STRAY_TAKEN, taken))
    if taken:
        read((STRAY_SKIPPED, True))
    if extended_strays(lines):
        read((STRAY_SKIPPED, True), (STRAY_EXTENDED, True))
    if nested_strays(lines):
        read((STRAY_SKIPPED, True), (STRAY_EXTENDED, True), (STRAY_NESTED, True))
    tight = tight_lines(lines) if "<" in "\n".join(lines) else {}
    if tight and ("<<" in "\n".join(lines) or any("<<" in joined for joined, _ in tight.values())):
        read((STRAY_SKIPPED, True), (STRAY_EXTENDED, True), (STRAY_NESTED, True), (STRAY_TIGHT, tight))
    # Units that don't hold all of the text show no check (#597): a reading without any.
    return out + [[]] if cuts else out


def reads_on(lines: list[str]) -> bool:
    """A shell line leaves a quote, `${`, `$(`, backtick or `$'` open over its line end: `quote_joined` reads the body otherwise (#520)."""
    token = BASH_JOINS.set(True)
    try:
        units = logical_lines(lines)
    finally:
        BASH_JOINS.reset(token)
    return any(unit.lang == "sh" and not is_comment(unit.text) and open_contexts(unit.text) for unit in units)


def marks_quotes(lines: list[str]) -> bool:
    """A shell unit, or a line of a heredoc the shell expands, holds an escaped quote in a `$'...'` string, which ANSI_MARKS marks (#569)."""
    text = "\n".join(lines)
    if "$'" not in text or "\\'" not in text:
        return False
    tokens = [(flag, flag.set(True)) for flag in (BASH_JOINS, QUOTE_JOINS, ANSI_MARKS)]
    # The stray openers are noted by the readings themselves.
    taken = STRAY_TAKEN.set(None)
    try:
        return any(unit.lang in ("sh", "sh-heredoc") and ANSI_QUOTE in unit.text for unit in logical_lines(lines))
    finally:
        STRAY_TAKEN.reset(taken)
        for flag, token in reversed(tokens):
            flag.reset(token)


def _audit_trusted(body: Body, siblings: list[Body] | None, entries: tuple[Allowed, ...],
                   uses: Uses) -> list[dict]:
    names, dirs = file_target_names(body)
    tokens = FILE_TARGETS.set(names), TRUSTED_DIRS.set(dirs)
    try:
        return _audit_body(body, siblings, entries, uses)
    finally:
        TRUSTED_DIRS.reset(tokens[1])
        FILE_TARGETS.reset(tokens[0])


def _audit_body(body: Body, siblings: list[Body] | None, entries: tuple[Allowed, ...],
                uses: Uses) -> list[dict]:
    checker = Checker(body, siblings if siblings is not None else [body], entries, set())
    findings = []
    redirected, envfile, _, _ = checker.groups
    for k in sorted(sink_units(checker.units)):
        line = body.first_line + checker.units[k].index
        for name in dict.fromkeys(checker.names_on(k)):
            findings.append(finding(
                body.path, line, body.step,
                f"`{capped(name)}` reaches a log line or env-file write unmasked. Print it through the canonical "
                "shown() helper, refuse a control character and '##[' before it, or add it to ALLOWED with "
                "the reason it is constrained."))
        if checker.units[k].lang in ("sh", "sh-heredoc") and SEAM.search(checker.units[k].text):
            findings.append(finding(
                body.path, line, body.step,
                f"`{SEAM_NAME}`: a masked value sits next to a literal '#' or '[' or another masked value, so "
                "'##[' can re-form across the seam. Put a space or another character between them."))
        lang = checker.units[k].lang
        leads = checker.leading_print(k) if lang in ("py", "js") else leading_value(checker.units[k])
        if not leads and k in checker.continued:
            # A print whose statement goes on over an open quote's line end
            # (#520): read joined, every line it prints from its start.
            continued = checker.continued[k]
            leads = any(_shell_leads(continued.text, m) for m in continued.prints(checker.units[k].text))
        if k not in redirected and leads and not checker.covers(LEADING, k, shell=lang in ("sh", "sh-heredoc")):
            findings.append(finding(
                body.path, line, body.step,
                f"`{LEADING}`: this log line begins with an interpolated value. No mask touches a "
                "leading '::', so put a literal in front of it."))
        if lang in ("sh", "sh-heredoc") and escape_expansion(checker.units[k]) \
                and not checker.covers(ESCAPE_NAME, k, shell=True):
            findings.append(finding(
                body.path, line, body.step,
                f"`{ESCAPE_NAME}`: printf or echo -e reads backslash escapes in an interpolated value here -- in "
                "printf's format, a %b argument or an echo -e argument -- so a '\\n' in the value becomes a line "
                "end after the mask. Pass the value as a printf argument to %s under a literal format."))
        if env_line_leads(checker, k, envfile) and not checker.covers(ENV_LEADING, k, shell=lang == "sh"):
            findings.append(finding(
                body.path, line, body.step,
                f"`{ENV_LEADING}`: this env-file line begins with an interpolated value, masked or not, so the "
                "value names the entry (BASH_ENV, NODE_OPTIONS, another output) or the path, or ends a multi-line "
                "value early. Write the literal name first (name=$(shown \"$value\"))."))
    for k, unit in enumerate(checker.units):
        line = body.first_line + unit.index
        for name in dict.fromkeys(checker.numeric_names(k)):
            findings.append(finding(
                body.path, line, body.step,
                f"`{capped(name)}` reaches a {NUMERIC_NAME} conversion unmasked (%d, %x, %f, %c, a * width, ...): "
                "printf names an argument it can't read as a number in its error, on stderr, so the value reaches "
                "the log wherever printf's output goes. Mask it, refuse a control character and '##[' before it, "
                "or add it to ALLOWED with the reason it is constrained."))
        evaluated = checker.eval_names(k)
        named = {(unit.index, "eval", name) for name in evaluated}
        if evaluated and checker.covers(EVAL_NAME, k, shell=True):
            checker.uses.refused -= named  # an entry for the line: no name on it is reported
        elif evaluated:
            checker.uses.refused |= named  # a masked one too, which no entry was asked for
            findings.append(finding(
                body.path, line, body.step,
                f"`{EVAL_NAME}`: this line runs eval with an interpolated value "
                f"({', '.join(capped(n) for n in dict.fromkeys(evaluated))}), which eval reads as shell code -- a "
                "line end, ';' or '$(...)' in it prints what it likes, masked or not. Keep values out of eval, "
                "or add the line to ALLOWED with the reason it is constrained."))
    for i in carriage_return_lines(body.lines, checker.units):
        findings.append(finding(
            body.path, body.first_line + i, body.step,
            f"`{CARRIAGE_RETURN_NAME}`: this line holds a carriage return. bash reads it as a character of the "
            "word it stands in -- a heredoc opened by <<'EOF' and a carriage return ends only on a line with "
            "both, a backslash before one continues no line -- and Python and Node as a line end, while the "
            "guard would read it as a blank, so it can't tell where a heredoc ends or what the line runs. Write "
            "the body with line feeds only (in a workflow a block scalar, `run: |`); for a carriage return in the output, "
            "printf 'a\\rb\\n'."))
    for k, unit in enumerate(checker.units):
        if unit.lang == "sh" and not is_comment(unit.text) and opens_after_heredoc(unit.text) \
                and not checker.covers(OPEN_QUOTE_NAME, k, shell=True, rule="heredoc line"):
            findings.append(finding(
                body.path, body.first_line + unit.index, body.step,
                f"`{OPEN_QUOTE_NAME}`: this line opens a heredoc and then leaves a quote, '${{', '$(', a "
                "backtick, a $'...', an arithmetic '((' or '$[' or an array subscript open over its line end, so "
                "bash reads the lines up to the close as that text and the heredoc only after them, while the "
                "guard would read them as the heredoc's. Close it on the heredoc's line, or open the heredoc as "
                "the only statement there."))
        if unit.lang == "sh" and not is_comment(unit.text) and ambiguous_heredoc_opener(unit.text):
            findings.append(finding(
                body.path, body.first_line + unit.index, body.step,
                f"`{HEREDOC_OPENER_NAME}`: this line opens more than one heredoc, or holds a redirect of another "
                "statement or command that the guard would read as the heredoc's own, so it can't tell where the "
                "heredoc's lines go. Open one heredoc per line, as the only statement there "
                "(cat <<EOF >> \"$GITHUB_OUTPUT\"), and put other statements on lines of their own."))
        # Under STRAY_TIGHT on the line as bash joins it too: a delimiter a
        # line continuation splits before a quoted part (`cat <<E\`, then
        # `\F`; `cat <<"E"\`, then `OF`), #542.
        partly = unit.lang == "sh" and not is_comment(unit.text) and (
            partly_quoted_delimiter(unit.text)
            or (joined := tight_units([unit])[0].text) != unit.text and partly_quoted_delimiter(joined))
        if partly:
            findings.append(finding(
                body.path, body.first_line + unit.index, body.step,
                f"`{PARTLY_QUOTED_NAME}`: this heredoc's delimiter is quoted in part, so bash ends the "
                "heredoc on the whole word with its quotes removed (<<\"E\"OF ends on EOF), while the guard "
                "would read only its first part and the lines after the heredoc as its body. Quote the "
                "whole delimiter (<<'EOF') or none of it."))
        # Under STRAY_TIGHT on the line as bash joins it too: a `<<` or a
        # delimiter a line continuation splits (`cat <\`, then `<$E`; `cat
        # <<E\`, then `$x`), #542; one that runs on past the name (`cat
        # <<E\`, then `{x}`), #552, reported once with a part quoted (#515).
        faults = False, False
        if unit.lang == "sh" and not is_comment(unit.text):
            faults = delimiter_faults(unit.text)
            if not faults[0] and (joined := tight_units([unit])[0].text) != unit.text:
                held, runs_on = delimiter_faults(joined)
                faults = held, faults[1] or runs_on
        if faults[0]:
            findings.append(finding(
                body.path, body.first_line + unit.index, body.step,
                f"`{PARTLY_QUOTED_NAME}`: this heredoc's delimiter holds a '$', a backtick or a backslash-quoted "
                "character other than a letter, digit, '_', '.' or '-', or doesn't begin with a name the guard "
                "reads (a letter or '_', then letters, digits, '_', '.' or '-', bare, after one backslash or as the "
                "whole text of one pair of quotes), so the guard can't tell where bash ends the heredoc and would "
                "read the heredoc's lines as statements -- one that looks like a heredoc opener as one, and the "
                "lines after it as its body -- or the lines up to the word's first part as the heredoc's. Use a "
                "plain delimiter (<<'EOF')."))
        elif faults[1] and not partly:
            findings.append(finding(
                body.path, body.first_line + unit.index, body.step,
                f"{RUNS_ON_FINDING} past the name the guard reads (a letter "
                "or '_', then letters, digits, '_', '.' or '-') with another character, or has a quoted part that "
                "holds one (<<E{x}, <<E\" F\"), so bash ends the heredoc on the whole word while the guard would "
                "end it on the name and read the lines between the two as the heredoc's, not as the statements "
                "bash runs. Use a plain delimiter: a letter or '_', then letters, digits, '_', '.' or '-' "
                "(<<'EOF')."))
        if unit.lang in ("py", "js") and unit.expands and re.search(r"[$`]", unit.text):
            findings.append(finding(
                body.path, body.first_line + unit.index, body.step,
                f"`{UNQUOTED_NAME}`: this line of a Python or Node heredoc holds '$' or a backtick, and the "
                "heredoc's delimiter is unquoted, so the shell expands it before the interpreter reads the "
                "line. Quote the delimiter (<<'PY') and read a value from the environment instead."))
    # Read on the units of each reading but the quote-joined one, whose units
    # carry what a line before left open in their own text (#523); under
    # STRAY_TIGHT on the lines as bash joins them (`tight_units`).
    carried = tight_units(checker.units)
    for k in heredoc_in_carried_arithmetic(carried) if not QUOTE_JOINS.get() else ():
        if not checker.covers(OPEN_QUOTE_NAME, k, shell=True, rule="arithmetic"):
            findings.append(finding(
                body.path, body.first_line + checker.units[k].index, body.step,
                f"`{OPEN_QUOTE_NAME}`: this line holds a '<<' inside an arithmetic '((' or '$[' a line before "
                "left open, so bash reads it as a shift and the lines after it as statements, while the guard "
                "would read it as a heredoc opener and those lines as the heredoc's. Close the arithmetic on "
                "the line it opens on."))
    arithmetic = set(heredoc_in_carried_arithmetic(carried)) if not QUOTE_JOINS.get() else set()
    for k in heredoc_in_carried_backtick_text(carried) if not QUOTE_JOINS.get() else ():
        # Once per line: one the arithmetic's or the heredoc opener's own
        # `<open quote>` refuses already isn't named twice.
        if k not in arithmetic and not opens_after_heredoc(checker.units[k].text) \
                and not checker.covers(OPEN_QUOTE_NAME, k, shell=True, rule="backtick text"):
            findings.append(finding(
                body.path, body.first_line + checker.units[k].index, body.step,
                f"`{OPEN_QUOTE_NAME}`: this line holds a '<<' inside a quote or '${{' that a line before left open "
                "inside a backtick, so bash reads it as that text and the lines after it as statements, while the "
                "guard would read it as a heredoc opener and those lines as the heredoc's. Use $(...) instead of "
                "the backtick, or close the quote on the line it opens on."))
    for k in split_heredoc_openers(checker.units):
        if not checker.covers(HEREDOC_OPENER_NAME, k, shell=True):
            findings.append(finding(
                body.path, body.first_line + checker.units[k].index, body.step,
                f"`{HEREDOC_OPENER_NAME}`: a line continuation inside a word splits this line's '<<', its "
                "heredoc's delimiter or a redirect, so bash opens a heredoc the guard reads otherwise -- or not at "
                "all -- and the guard can't tell where its lines go. Write the '<<', the delimiter and each "
                "redirect on one line."))
    for k in heredoc_in_carried_subscript(carried) if not QUOTE_JOINS.get() else ():
        if not checker.covers(OPEN_QUOTE_NAME, k, shell=True, rule="subscript"):
            findings.append(finding(
                body.path, body.first_line + checker.units[k].index, body.step,
                f"`{OPEN_QUOTE_NAME}`: this line holds a '<<' inside an array subscript a line before left "
                "open, so bash reads it as the subscript's text and the lines after it as statements, while the "
                "guard would read it as a heredoc opener and those lines as the heredoc's. Close the subscript "
                "on the line it opens on."))
    for k in heredoc_ended_by_backtick(carried) if not QUOTE_JOINS.get() else ():
        if not checker.covers(OPEN_QUOTE_NAME, k, shell=True, rule="backtick end"):
            findings.append(finding(
                body.path, body.first_line + checker.units[k].index, body.step,
                f"`{OPEN_QUOTE_NAME}`: this line opens a heredoc inside a backtick it leaves open, and a line "
                "before the heredoc's delimiter closes the backtick, so bash ends the heredoc there and reads the "
                "lines after it as statements, while the guard would read them as the heredoc's. Use $(...) "
                "instead of the backtick, or close the backtick after the delimiter."))
    for k, unit in enumerate(checker.units):
        if unit.lang not in ("py", "js") or is_comment(unit.text, unit.lang == "js"):
            continue
        line = body.first_line + unit.index
        if checker.unknown_writer(k) and not checker.covers(UNKNOWN_WRITER, k, shell=False):
            findings.append(finding(
                body.path, line, body.step,
                f"`{UNKNOWN_WRITER}`: this line of a Python or Node heredoc names a print, console, stdout or stderr, "
                "or takes process or sys under another name, outside a print call the guard reads "
                "(print, sys.stdout.write, sys.stderr.write, "
                "console.<method>, process.stdout.write, process.stderr.write), so it can't read what reaches "
                "the log, an env file or the summary. Print through one of those calls."))
        if ENV_FILE_NAMED.search(unit.text) and not checker.covers(ENV_FILE_OPENED, k, shell=False):
            findings.append(finding(
                body.path, line, body.step,
                f"`{ENV_FILE_OPENED}`: this line of a Python or Node heredoc names an env file or the step "
                "summary, so it can write there itself, which the guard doesn't read. Print to stdout and redirect "
                "the heredoc there instead, or add it to ALLOWED with the reason it is constrained."))
    for k in hidden_code(checker.units):
        findings.append(finding(
            body.path, body.first_line + checker.units[k].index, body.step,
            f"`{COMMENT_CODE_NAME}`: this line of a Python or Node heredoc starts with a comment marker ('#', in "
            "Node '//' too), but the language reads code on it -- after a block comment, string or template "
            "literal a line before left open ends on it, in a template literal's ${...} or an f-string's {...}, "
            "or as a Node private field ('#x') -- while the guard would skip it as a comment and not read its "
            "prints. Close the construct on the line it opens on, or start the line with something other than "
            "the marker."))
    for k, continued in checker.continued.items():
        if not continued.closed and not checker.covers(OPEN_QUOTE_NAME, k, shell=True, rule="print"):
            findings.append(finding(
                body.path, body.first_line + checker.units[k].index, body.step,
                f"`{OPEN_QUOTE_NAME}`: this print's statement leaves a quote, '${{', '$(', a backtick or a $'...' open, "
                "and the guard finds no line that closes it before the body ends or a line it reads as a "
                "heredoc's, so it can't tell where the print's output goes. Close the quote on the print's line."))
    for k, unit in enumerate(checker.units):
        if unit.long and not checker.covers(OPEN_QUOTE_NAME, k, shell=True, rule="long"):
            findings.append(finding(
                body.path, body.first_line + unit.index, body.step,
                f"`{OPEN_QUOTE_NAME}`: this statement leaves a quote, '${{', '$(', a backtick or a $'...' open over "
                f"more than {JOINED_LINES} lines, so the guard can't read it as bash does. Close it within fewer "
                "lines, or build the text on lines of its own."))
    for k in unattributed_summary_closers(checker.units):
        findings.append(finding(
            body.path, body.first_line + checker.units[k].index, body.step,
            f"`{GROUP_NAME}`: this line closes a group or compound redirected to the step summary, but the "
            "guard finds no opener for it, so it can't tell which lines print there. Write the opener as a "
            "statement of its own (`{`, `for ...; do`, `if ...; then`)."))
    for k in checker.summary_units():
        unit = checker.units[k]
        line = body.first_line + unit.index
        names = checker.summary_shell(k) if unit.lang in ("sh", "sh-heredoc") else checker.summary_template(k)
        for name in dict.fromkeys(names):
            if name == OUTPUT_NAME:
                message = (f"`{OUTPUT_NAME}`: a command's output reaches a step-summary write as Markdown. Capture "
                           "it and write it through the canonical md_pre helper (md_code for one line).")
            else:
                message = (f"`{capped(name)}` reaches a step-summary write unencoded. Write it through the "
                           "canonical md_code/md_pre helper (mdCode/mdPre in Node, md_code/md_pre in Python), or "
                           "add it to ALLOWED with sink='summary' and the reason it is constrained.")
            findings.append(finding(body.path, line, body.step, message))
    uses.freed += checker.uses.freed
    uses.refused |= checker.uses.refused
    return findings


# --- the repository --------------------------------------------------------------


def audit(root: Path, entries: tuple[Allowed, ...] = ALLOWED) -> tuple[list[dict], list[Allowed]]:
    """Findings, and the ALLOWED entries that suppress none (stale)."""
    findings: list[dict] = []
    used: set[Allowed] = set()
    audited = set()
    for path in candidate_files(root):
        rel = path.relative_to(root).as_posix()
        audited.add(rel)
        try:
            bodies = bodies_of(root, path)
        except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
            # Fail closed, without echoing the file: a parser's message can
            # quote a line of it.
            findings.append(finding(rel, 0, "-", f"could not be read or parsed ({type(exc).__name__}); "
                                                 "nothing in it was checked."))
            continue
        # A sibling's `source` checks are read once for the file's bodies (#558).
        sources = SOURCE_MEMO.set({})
        try:
            for body in bodies:
                findings += audit_body(body, bodies, entries, used)
        finally:
            SOURCE_MEMO.reset(sources)
    # Stale: an entry for an audited file that suppresses no finding (`Uses`).
    stale = [e for e in entries if e.path in audited and e not in used]
    return findings, stale


# --- output in the runner's command format -----------------------------------------


def capped(value: str) -> str:
    return value if len(value) <= CAP else value[:CAP] + "..."


def escape_data(value: str) -> str:
    return value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def escape_property(value: str) -> str:
    return escape_data(capped(value)).replace(":", "%3A").replace(",", "%2C")


def shown(value: str) -> str:
    """For a plain log line: control characters as '?', '##[' as '#?['."""
    return re.sub(r"[\x00-\x1f\x7f-\x9f]", "?", capped(value)).replace("##[", "#?[")


def annotation(path: str, line: int, message: str) -> str:
    location = f"file={escape_property(path)}" + (f",line={line}" if line else "")
    return f"::error {location}::{escape_data(message)}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1],
                        help="repository root (default: this script's repository)")
    args = parser.parse_args(argv)
    findings, stale = audit(args.root)
    for f in findings:
        print(annotation(f["path"], f["line"], f"step '{capped(f['step'])}': {f['message']}"))
    for e in stale:
        print(annotation(e.path, 0, f"ALLOWED entry for `{e.name}` suppresses no finding; remove it or fix its scope."))
    if not findings and not stale:
        print(f"Every log line, env-file and step-summary write in {shown(str(args.root))} prints only masked "
              "or constrained values.")
    return 1 if findings or stale else 0


if __name__ == "__main__":
    sys.exit(main())
