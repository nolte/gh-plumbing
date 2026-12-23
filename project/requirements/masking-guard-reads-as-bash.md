# Requirements: Masking guard reads a print's route as bash does

<!--
Group requirement artifact of the class cluster 2026-12-14-masking-print-sinks
(#581, #582, #585, #586), per spec/project/requirements-elicitation/.
Written without an interview, from the acceptance criteria the four issues share,
at the operator's decision at the group's plan gate (2026-12-14).
`c_d` is an uncertainty proxy, not a calibrated probability.
-->

## Bounded context

- **What:** `scripts/workflow_command_masking.py` and its tests. Where the guard
  reads a redirect, a quote, comment, substitution or here-document end, a fed group or
  an assignment differently from bash, a print that bash sends to the log passes
  without a finding.
- **For whom:** maintainers of this repository, whose `static` check runs the
  guard over `.github/workflows/`.
- **Out of scope:** Node/Python stream aliases (#588); run time (#594, #597);
  replacing the guard's readers with one shell lexer (filed separately).

## Understanding KPI

- `U_gate = min_d c_d` = **0.85** (every acceptance condition is stated in the
  issues in testable form; confirmed by the operator at the plan gate).
- Termination: `saturation` (no interview; source is the issues' own criteria).

## Requirements

| Id | Requirement | Acceptance |
|---|---|---|
| R1 | Every form listed in #581, #582, #585, #586 (bodies and comments) is refused, or named under "Not covered" in the module docstring with its reason. | the guard returns ≥ 1 finding on the form's line with `VALUE: ${{ inputs.value }}` and no `ALLOWED` entry, or the docstring entry exists |
| R2 | An `ALLOWED` entry with `after=` doesn't count a check that bash reads as here-document text (#582 comment). | the value finding stays with the entry present |
| R3 | Each refused form has a regression test that fails on `develop` at the group's base and passes on the change. | test id per form; run on `develop` recorded red |
| R4 | A `GAPS` entry in `scripts/tests/masking_corpus.py` for a refused form is removed; one for a form that stays open is renamed `doc-…`. Other seeds report no unexplained false accept. | corpus run on seeds 548, 5501, 5502, 5731, 5901 |
| R5 | Differential `develop` vs change with bash as oracle: no finding lost, interpreter detection unchanged. | differential output recorded per member |
| R6 | A new refusal of a body bash doesn't print from is documented and pinned by a test. | docstring entry + test id |
| R7 | For #586: the docstring states how an assignment in a loop or function body is read for a use that stands above the assignment. | docstring entry |
