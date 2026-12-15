# Making a release

A published GitHub release creates a new Zenodo version, which cannot be deleted. The paper cites version v1.0 (`10.5281/zenodo.23417010`), which stays as it is; the concept DOI moves to the newest release.

1. Tests, lint and CI are green on the commit to release.
2. Set `__version__` in `workflowtrim/__init__.py` to `1.4.0`; rename the CHANGELOG section to `v1.4.0` with the date.
3. Set `version` and `date-released` in `CITATION.cff` (leave the DOI entries).
4. Check that the files to be archived contain no PDFs, keys or private data: `git ls-files`.
5. On GitHub: **Releases, Draft a new release**, tag `v1.4.0`, target the released commit, paste the notes below, **Publish**.

## Draft notes for v1.4.0

Engineering release; the detector rules, repair engine and study scripts give the same results as before.

- GitLab CI and Jenkins support (experimental) on a common adapter engine.
- Security rules SEC1 to SEC4 (opt-in).
- Pull request creation with checked repairs.
- Line numbers, SARIF output, `--dir`, `--fail-on`, scan history, price file, per-job savings.
- Package, Docker image build, GitHub Action and pre-commit hook.

[Back](index.md)
