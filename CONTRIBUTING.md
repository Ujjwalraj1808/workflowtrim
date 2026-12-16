# Contributing to WorkflowTrim

Thank you for helping. The most useful contribution is a report of a **wrong finding or a wrong repair** on a real
workflow file: use the "Wrong finding or repair" issue form.

## Set up

```
git clone https://github.com/Ujjwalraj1808/workflowtrim.git
cd workflowtrim
python -m pip install -e ".[dev]"      # the tool and the test tools (Python 3.10 or newer)
python -m pytest -q
python -m ruff check .
```

The tests of the study scripts (`tests/test_rq*.py`, `test_stats.py`, `test_agreement.py`,
`test_validation_analysis.py`) also need the pinned packages in `requirements.txt` (Python 3.12):
`python -m pip install -r requirements.txt`.

## Before you open a pull request

- Keep one topic per pull request, and add or update a test for the change.
- A repair must still pass every safety check of `repair.check`: the file parses, the smell is gone, no step is
  added, removed or reordered, and actionlint reports no new error.
- The detector (`workflowtrim/rules.py`), the savings estimator and the study scripts produce the results of the
  paper. A change to their output needs an issue first; it is released as a new version and the archived results
  stay as they are.
- Do not put real tokens or other secrets in test files or examples.
- If an AI tool helped you, say so in the pull request and say what you checked yourself.

## Reporting a security problem

Do not open a public issue; see [SECURITY.md](SECURITY.md).

## License

By contributing you agree that your contribution is released under the [MIT License](LICENSE).
