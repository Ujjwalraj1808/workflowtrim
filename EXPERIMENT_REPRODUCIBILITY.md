# Experiment reproducibility (development branch)

Run from the project root. Old results (`rq2/`, `rq3/`, `rq4/`, `findings.csv`, `repos.csv`) are never overwritten.

| Experiment | Command | Output | Status |
|---|---|---|---|
| RQ1 sensitivity (without the 139 manual overrides) | `python experiments_v05/rq1_sensitivity.py` | `results/rq1_sensitivity.csv` | Done: 756 vs 817 repositories; 99.7 % vs 99.8 % with a smell; every smell share within about 1.1 points |
| RQ2 v0.5 diagnostic on the old labels | `python experiments_v05/rq2_v05_diagnostic.py` | `results/rq2_v05_diagnostic.csv` | Done; **post-hoc on development data, not an accuracy estimate** |
| RQ3 re-run (v0.5 / v0.10) | in a scratch copy of the project with `rq3/files` and `rq3/snapshot.csv`: `RQ3_SEED=2028 RQ3_REVIEW_PER_SMELL=10 python rq3_repair.py` (about 25 min) | `results/rq3_v05/{findings,repairs}.csv`, console log, `review_60_with_diffs_UNLABELLED.xlsx` | Done; automatic checks only |
| RQ3 comparison | `python experiments_v05/rq3_v05_compare.py` | `results/rq3_v04_vs_v05_findings.csv` | Done |
| RQ4 split, hold-out, bootstrap | `python experiments_v05/rq4_split_holdout.py` | `results/rq4_variants.csv`, `rq4_by_conclusion.csv`, `rq4_holdout_by_repo.csv` | Done; asserts the published 953.7 / 84,824.1 = 1.12 % first |
| Independent validation package | `python experiments_v05/build_validation_package.py` then `build_repair_review_package.py` | `validation/package_for_rater/`, `validation/repair_review_60/`, `validation/PRIVATE_answer_key/` (git-ignored) | Built (seed 2028 / 2029); **no labels yet** |
| Analysis of the completed sheet | `python experiments_v05/analyze_independent_validation.py <sheet.xlsx> [author_fresh_labels.csv]` | `validation/results/` | Ready; **not run on real data** |

Logs of every run are in `experiments_v05/logs/`. All sampling is seeded (2026 original, 2028 review and validation, 2029 fresh S3/S4). The RQ3 re-run used the same snapshot files as the original (10 Oct 2026). The RQ4 scripts use the stored run histories (`rq4/raw/*.json`) and need no network.

Key numbers (see the logs): v0.4 28,668 findings vs v0.5 24,533 (1,152 advisory); repairs 18,830 (v0.8) vs 17,908 (v0.10); all-scope files 7,629 vs 7,582, all six automatic checks passing for v0.10; RQ4 share 1.12 % (published) vs 0.72 % (hang-like S1 jobs only) vs 0.63 % (S2 only); temporal hold-out 1.00 % (0.53 % hang-like only).
