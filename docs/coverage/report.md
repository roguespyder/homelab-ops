# Phase 16B documentation coverage report

## Inventory and method

Baseline commit `1d2ac1e469601d03353c31ebcb62eb1afb280ad7` has **268 tracked
files** (`git ls-files`). The current feature branch has **284 tracked files**,
including 16 added documentation/tooling paths. `ledger.csv` has one file row
for each tracked path and 976 additional Python symbol rows.

`scripts/docs/coverage.py` reads tracked paths and uses Python's standard
library AST to identify named Python functions, async functions, classes and
methods. The baseline scan found 972 Python symbols; the current scan finds
976. The current AST scan sees 106 docstrings. These counts are structural,
not proof of semantic quality. The tool does not automatically detect frontend
symbols, shell functions or fixture consumers. Existing compiler/test tools
and manual review are still required.

The CSV ledger has one file row per tracked path and one row per identified
Python symbol. Review state, update/sufficiency, exclusions, canonical links
and remaining work are recorded per path. All paths are accounted for;
documentation review is incomplete.

## Mutually exclusive final file totals

| Category | Total | Updated or added | No change needed | Excluded | Remaining |
| --- | ---: | ---: | ---: | ---: | ---: |
| Application source | 135 | 2 | 0 | 0 | 133 |
| Tests and fixtures | 41 | 0 | 0 | 0 | 41 |
| Shell and operator tooling | 13 | 1 | 0 | 0 | 12 |
| Markdown | 42 | 26 | 0 | 0 | 16 |
| Configuration | 14 | 0 | 0 | 0 | 14 |
| Deployment and CI/CD | 24 | 0 | 0 | 0 | 24 |
| Other | 15 | 0 | 0 | 0 | 15 |
| **Total** | **284** | **29** | **0** | **0** | **255** |

“Updated or added” counts files materially edited or newly created in this pass;
it does not imply every requested review item or symbol in each file is
complete. No path is excluded or marked as needing no change. Totals use the
mutually exclusive classifier in `scripts/docs/coverage.py`.

## Symbol coverage

| Item | Total identified | Documented/accounted | Excluded | Remaining |
| --- | ---: | ---: | ---: | ---: |
| Python functions, methods and classes | 976 | 106 have a docstring structurally; 13 were newly documented in this pass | 0 | 963 require semantic review |
| React components and hooks | Not measured | 0 | 0 | Not measured |
| TypeScript/JavaScript functions and callbacks | Not measured | 0 | 0 | Not measured |
| Shell functions and entry points | Not measured | 0 | 0 | Not measured |
| Test functions and fixtures | Python subset included above | 0 semantically reviewed | 0 | Scenario and fixture review pending |
| Applicable source headers | Not reconciled | 0 comprehensive | 0 | Repository-wide review pending |
| Configuration files | 14 baseline | 0 | 0 | Consumer/default review pending |
| Markdown files | 42 final | 19 scoped reviews | 0 | 23 require review |

Ten application docstrings were added in `display_names.py` and
`reconcile.py`; three coverage-tool functions also have docstrings. The other
93 docstrings predate this pass and were not all quality-reviewed. Architecture
prose is not counted as source-symbol documentation. The Markdown
review count describes files marked partial/reviewed within the working scope;
it is not a claim that every section of those files satisfies all requirements.

## Exclusions and non-commentable formats

No path is excluded from the inventory, and no exclusion is counted toward a
coverage target. Strict JSON, lockfiles, binaries, empty package markers and
formats without comment syntax should be described in canonical Markdown
instead of modified. Per-file rationale and links remain pending. There are no
unexplained exclusions because no file has been marked excluded.

## Work completed and remaining

This branch adds historical records for Phase 01–04 and 11–13 and 15; a Phase
16 rewrite; root README and documentation index; application-flow map; glossary;
operator and troubleshooting guides; and several architecture revisions.
Phase 05 and selected Phase 06/08R records were reorganized. Historical claims
label missing acceptance data rather than supplying invented numbers.

Completion requirements still open include reviewing every tracked source,
test, fixture, script, configuration and deployment file; documenting all
applicable headers, symbols, tests and React callbacks; verifying every
configuration value against its consumer; completing the Markdown and phase
history review (including Phases 07–10 and 14); creating exact frontend/shell
symbol inventory; performing comprehensive behavior-preservation checks; and
reconciling issue #138's complete acceptance. This report does not claim Phase
16B completion.
