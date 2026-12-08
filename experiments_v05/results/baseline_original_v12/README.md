# Original Khatami et al. detector vs. the transcription (8 Dec 2026)

Source: replication package doi:10.5281/zenodo.12207164 (`smells-in-gha-replication-package-main.zip`, md5
9d952db46cbec400e274215ca9680890, checked), `RQ3/gha-ci-detector/dist/gha_ci_detector-0.0.3-py3-none-any.whl`
(identical to its `src/`), installed in a separate environment with the pinned yamllint 1.35.1, ruamel.yaml 0.18.6, typer 0.9.0.

The tool's `Runner.run_all()` (and therefore `python rq2_baseline.py run`) fails on every file: its first check (#14,
formatting) builds a yamllint configuration whose `rules:` key parses as empty because of the indentation of the embedded
string, and yamllint 1.35.1 raises `TypeError: 'NoneType' object is not iterable`. This is a defect of the published tool,
not of the input files.

`experiments_v05/run_khatami_original.py` therefore calls the original check functions for the four mapped smells
directly (#10 -> S1, #5 -> S2, #16 -> S4, #1 -> S5) on the 100 RQ2 recall files:
`python experiments_v05/run_khatami_original.py <project root> <output.csv>` (needs gha-ci-detector installed).
Result: `baseline_khatami_original.csv`, 100 files, no errors.

Compared with `rq2/baseline_khatami_reimpl.csv` (the transcription used for Table VI): identical in all 400 cells
(Y counts S1 76, S2 25, S4 30, S5 14 in both). Table VI does not change.
