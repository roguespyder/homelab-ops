# Phase 16B documentation coverage report

## Inventory and method

Baseline commit `1d2ac1e469601d03353c31ebcb62eb1afb280ad7` has **268 tracked
files** (`git ls-files`). The current tracked count remains 268; the working
tree contains **15 additional documentation/tooling paths**, for 283 unique
baseline and new paths in the ledger. Final tracked totals must be regenerated
after intended files are staged.

`scripts/docs/coverage.py` reads tracked paths and uses Python's standard
library AST to identify named Python functions, async functions, classes and
methods. The baseline scan found **972 Python symbols**; 103 currently have a
docstring. This is structural coverage only, not semantic quality. The tool
does not automatically detect frontend symbols, shell functions or fixture
consumers. Existing compiler/test tools and manual review are still required.

The CSV ledger contains one file row per baseline/new path and one row per
identified Python symbol. It tracks review state and remaining work. Inventory
accounting is complete for 283 paths; documentation review is not.

## Mutually exclusive baseline file totals

| Category | Baseline total | Updated | No change needed | Excluded | Remaining |
| --- | ---: | ---: | ---: | ---: | ---: |
| Application source | 135 | 2 | 0 | 0 | 133 |
| Tests and fixtures | 41 | 0 | 0 | 0 | 41 |
| Shell and operator tooling | 12 | 0 | 0 | 0 | 12 |
| Markdown | 28 | 6 | 0 | 0 | 22 |
| Configuration | 14 | 0 | 0 | 0 | 14 |
| Deployment and CI/CD | 24 | 0 | 0 | 0 | 24 |
| Other | 14 | 0 | 0 | 0 | 14 |
| **Total** | **268** | **8** | **0** | **0** | **260** |

Updated means materially edited among the baseline tracked files. Reading or
linking a file does not count it as reviewed. The totals use the mutually
exclusive categories produced by the coverage tool.

## Symbol coverage

| Item | Total identified | Documented/accounted | Excluded | Remaining |
| --- | ---: | ---: | ---: | ---: |
| Python functions, methods and classes | 972 | 10 new docstrings | 0 | 962 require semantic review |
| React components and hooks | Not measured | 0 | 0 | Not measured |
| TypeScript/JavaScript functions and callbacks | Not measured | 0 | 0 | Not measured |
| Shell functions and entry points | Not measured | 0 | 0 | Not measured |
| Test functions and fixtures | Python subset included above | 0 semantically reviewed | 0 | Scenario and fixture review pending |
| Applicable source headers | Not reconciled | 0 comprehensive | 0 | Repository-wide review pending |
| Configuration files | 14 baseline | 0 | 0 | Consumer/default review pending |
| Markdown files | 28 baseline, 39 current | 16 baseline docs plus new guides with scoped review | 0 | Existing-guide review pending |

The 10 added Python docstrings are in `display_names.py` and `reconcile.py`.
Architecture prose is not counted as source-symbol documentation.

## Exclusions and non-commentable formats

No path is excluded from the inventory, and no exclusion is counted toward a
coverage target. Strict JSON, lockfiles, binaries, empty package markers and
formats without comment syntax should be described in canonical Markdown
instead of modified. Per-file rationale and links remain pending. There are no
unexplained exclusions because no file has been marked excluded.

## Work completed and remaining

This working tree adds historical phase records 01–04, 11–13 and 15; a Phase
16 rewrite; root README and documentation index; application-flow map; glossary;
operator and troubleshooting guides; and several architecture revisions.
Phase 05 and selected Phase 06/08R records were reorganized. The ledger marks 16 Markdown paths as partially reviewed/updated (a mix of
baseline and new paths), 8 other Markdown files as newly added, and the coverage
tooling path as reviewed within scope. Historical claims
label missing acceptance data rather than supplying invented numbers.

Completion requirements still open include reviewing every tracked source,
test, fixture, script, configuration and deployment file; documenting all
applicable headers, symbols, tests and React callbacks; verifying every
configuration value against its consumer; completing the Markdown and phase
history review (including Phases 07–10 and 14); creating exact frontend/shell
symbol inventory; performing comprehensive behavior-preservation checks; and
reconciling counts after new files are staged. Issue #138 must remain open until
its functional acceptance is actually satisfied. This report does not claim
Phase 16B completion.
