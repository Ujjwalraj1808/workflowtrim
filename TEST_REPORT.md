# Test report, 4 Dec 2026 (development branch, Python 3.12.10, pytest 9.1.1, actionlint 1.7.12)

| Check | Command | Result |
|---|---|---|
| Baseline before changes | `python -m pytest -q -p no:cacheprovider` | 86 passed |
| Full suite after changes | same | **124 passed**, 0 failed, 0 skipped |
| Lint (real errors) | `python -m ruff check --isolated --select F,E9,PLE --exclude final_audit --exclude reference_docs --exclude manuscripts .` | All checks passed (the archived copies under `final_audit/evidence/pre_audit_versions` have 3 old findings and are excluded) |
| Detector regression | `test_rules.py` (existing 7) and `test_rules_v05.py` (24 new) | passed |
| Repair regression | `test_repair.py` and `test_repair_v010.py` (10 new) | passed |
| Agreement statistics | `test_agreement.py` (7, hand-made arrays, not study data) | passed |
| CLI | `python -m workflowtrim ../etc/passwd` rejected with a message; `python -m workflowtrim pallets/flask` (live API, no token) | 5 files, 12 findings (6 S1, S5, S8 and 2 advisory S4 among them); exit 0 |
| Streamlit | `python final_audit/scripts/check_streamlit.py` (AppTest) | ALL PASS (findings, four checks ticked, diff shown) |
| YAML validity and actionlint of repaired files | 300 random snapshot files repaired with v0.10 | 240 repaired, 0 invalid YAML, 0 new actionlint errors |
| RQ3 full automatic checks | `rq3_repair.py` on 9,128 files | 0 repairs failing a check; 7,582 all-scope files pass all six checks |
| Paper validator | `scripts/validate_paper.py` (IEEE folder) | 187 of 200 checks pass; the 13 failures are stale expectations of the old paper (9 tables, old Table VII layout, 10 total pages incl. references, two old phrases); no number was found wrong |
| Anonymised paper | text search of the anonymised PDF for author names, affiliation, e-mail, Zenodo/GitHub identifiers | none found |

`validation/` self-test: the analysis script was smoke-tested once on a throwaway randomly filled sheet in a temporary folder (no crash; agreement near zero as expected); the sheet and its output were deleted and are not results.

Not run: authenticated runs (no token), `rq2_baseline.py run` (original detector wheel absent), TeX builds (no TeX installation).
