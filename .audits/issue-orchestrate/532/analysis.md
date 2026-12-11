---
artifact-type: issue-orchestration-analysis
repo: "nolte/gh-plumbing"
issue: "532"
classification: "security"
secondary-classes: []
route: "direct"
status: draft
created: "2026-12-11"
---

# Issue Orchestration — Pre-analysis

## Issue metadata

- **Repository**: nolte/gh-plumbing
- **Issue**: #532 — fix(ci): masking guard accepts four further forms that print an unmasked value
- **URL**: https://github.com/nolte/gh-plumbing/issues/532
- **Labels**: cicd, security
- **Linked items**: #523 and PR #531 (merged as `222df12`; these four forms are review note N-1 of that PR)
- **Prior art checked**: `closedByPullRequestsReferences` empty; no open pull request; the module docstring's "Not covered" list (`scripts/workflow_command_masking.py:536-600`) already names two neighbouring classes: error messages other than printf's that name a value, and shell code built from a value other than through `eval`
- **Working copy**: `~/repos/.worktrees/gh-plumbing/532-masking-guard-forms`, branch `fix/532-masking-guard-forms` off `origin/develop` @ `222df12`; created via fallback `git worktree add -b`; ignore check on this path: ignored=1
- **Lane**: handed by `issue-backlog-partition` run `2026-12-11-gh-plumbing` with `lane: true`; stops at `committed-locally`.

## Classification

- **Primary class**: security
- **Secondary class(es)**: none
- **Rationale**: a guard that exists to keep unmasked values out of workflow logs accepts bodies that print one.
- **Asserted cause verified**: confirmed by run at `222df12` (classify agent, 2026-12-11): `audit_body(Body(...), entries=())` returns 0 findings for all four forms (seven variants); the controls return 2 each; bash 5.3.9 prints the value in every form. The delegated package repeats the run as failing tests before the first change.
- **Requirements gate**: the issue's acceptance criteria allow each form to be refused or documented; that per-form choice is the open requirement and is asked at the gate.

## Scope

- **In scope**: the four forms of the issue, each either refused or listed under "Not covered" with its reason; tests for each refused form and an accepted neighbour.
- **Out of scope**: every other entry of "Not covered"; any change to the interpreter-detection functions (they stay AST-identical to `develop`, the constraint recorded in #531).

## Route

- **Decision**: direct
- **Rationale**: one module and its tests, one pull-request strand, no roadmap item.

## Proposed treatment per form

| Form | Proposal | Reason |
|---|---|---|
| 3 `` <<`true` `` and 4 `<<$E` (a heredoc delimiter the `HEREDOC` pattern can't read, then a line the guard takes for an opener) | **refuse**: a `<<` whose delimiter word holds a backtick or `$` is a finding of its own ("a heredoc delimiter the guard cannot read") | here the guard itself loses track of where the heredoc ends; failing closed on the opener needs no new parser, and no workflow of this repository uses such a delimiter (the package proves that by running the guard over the repository) |
| 1 `<x="$VALUE"`, `cat <"$VALUE"` (the redirect's error message names the value) | **document** under "Not covered", in the existing entry on error messages that name a value | same class as `cd "$V"` and `exit "$V"`, which that entry already lists: only printf's messages are read |
| 2 `sh -s <<'EOF'`, `bash -s <<'EOF'`, `sh <<'EOF'` (a quoted heredoc run by an inner shell) | **document** under "Not covered", in the existing entry on shell code built other than through `eval` | refusing it means deciding which command is a shell, which is interpreter detection — the part that regressed in four of six review rounds of #513 and must stay unchanged |

## Work packages

### P1 — Refuse a heredoc delimiter the guard cannot read (forms 3, 4)

- **Problem statement**: `HEREDOC` (`scripts/workflow_command_masking.py:1367`) matches only `[A-Za-z_][A-Za-z0-9_.-]*` delimiters; an opener with another delimiter is not tracked, and a later line that looks like an opener makes the guard skip the rest of the body.
- **Acceptance criteria**: (1) forms 3 and 4 of the issue each yield at least one finding; (2) the same bodies with a plain delimiter keep their 2 findings; (3) a body whose only `<<` uses a plain, quoted or `-`-stripped delimiter is read exactly as on `develop`; (4) differential run: over the repository's own workflows and actions and over a random corpus of bash-valid bodies checked with a bash oracle, no finding present on `develop` is lost at head, and every body newly refused contains such a delimiter; (5) the interpreter-detection functions are AST-identical to `develop` (compared by `ast.dump`, the method of #531); (6) the full `scripts/tests` suite passes.
- **Touched files / artifacts**: `scripts/workflow_command_masking.py`, `scripts/tests/test_workflow_command_masking.py`
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: none

### P2 — Document forms 1 and 2 under "Not covered"

- **Problem statement**: the docstring doesn't name a redirect target's error message or a quoted heredoc fed to an inner shell.
- **Acceptance criteria**: both forms appear in the matching "Not covered" entries with the reason; a test pins that each form is accepted today, named as a documented gap, so a later change that starts refusing or silently changes it is noticed; any docs page that mirrors the list (`grep -rn "Not covered" docs/`) is updated in en and de.
- **Touched files / artifacts**: `scripts/workflow_command_masking.py` (docstring), `scripts/tests/test_workflow_command_masking.py`, docs pages found by the grep
- **Specialist**: `nolte-engineering:fullstack-developer`
- **Depends on**: P1

## Existing installations / upgrade / rollback

P1: a consumer whose reusable-workflow call runs this guard over its own files is refused where a `run:` body uses a backtick or `$` heredoc delimiter; health gate: none (script and reusable workflow consumed by ref); touches no input, secret, output or artifact path; rollback accepts those bodies again; check: the guard run over this repository at head reports no new finding (acceptance criterion 4), and the PR notes name the new refusal. P2: not applicable — touches no persisted state, consumer configuration key, invocation name or artifact path.

## Dependency ordering

P1 → P2.

## Risks

- A refusal broader than the two delimiter shapes would refuse harmless bodies. Mitigation: acceptance criteria 3 and 4.
- Security-sensitive path: `code-security-reviewer` has no shell here, so the independent diff review is a read-only general-purpose agent briefed for security, measuring `develop` against head per form with a fuzz corpus and a bash oracle (the method recorded for #513/#531), before the lane returns.

## Open questions

- Per form: refuse or document (table above). Asked at the gate.

## Findings

| Finding | Source | Outcome | Reproduction | Issue |
|---|---|---|---|---|

## Dispatch log

