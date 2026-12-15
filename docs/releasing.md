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

## Publishing to PyPI

The workflow `.github/workflows/publish.yml` uploads the package by hand and uses PyPI Trusted Publishing, so no token is stored. It does not run on a release or a tag, so it never creates a Zenodo version. A file name on PyPI can never be used twice, so try TestPyPI first.

1. Create accounts on [pypi.org](https://pypi.org) and [test.pypi.org](https://test.pypi.org) and turn on two-factor login.
2. On each site, add a **pending publisher** (Account settings, Publishing): project `workflowtrim`, owner `Ujjwalraj1808`, repository `workflowtrim`, workflow `publish.yml`, environment `testpypi` (TestPyPI) or `pypi` (PyPI).
3. On GitHub, create the two environments `testpypi` and `pypi` (Settings, Environments). Give `pypi` a required reviewer (yourself) as a last stop.
4. Actions, **Publish package**, Run workflow, target `testpypi`. Then in a clean virtual environment: `pip install --index-url https://test.pypi.org/simple/ --extra-index-url https://pypi.org/simple/ workflowtrim` and run `workflowtrim --version`.
5. Same workflow with target `pypi`. Pre-release versions such as `1.4.0.dev0` are installed with `pip install --pre workflowtrim`; set the final version (see "Making a release") before the first upload that people are meant to rely on.
6. After the first upload, change "not on PyPI yet" in the README.

[Back](index.md)
