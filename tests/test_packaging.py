"""Package metadata (v1.4): one version number, --version, and dependency ranges that include the tested pins."""
import re
from pathlib import Path

import pytest

from workflowtrim import __version__
from workflowtrim.__main__ import main
from workflowtrim.sarif import to_sarif

ROOT = Path(__file__).resolve().parents[1]


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as e:
        main(["--version"])
    assert e.value.code == 0
    assert capsys.readouterr().out.strip() == f"workflowtrim {__version__}"


def test_sarif_reports_the_package_version():
    assert to_sarif([])["runs"][0]["tool"]["driver"]["semanticVersion"].startswith(__version__.split(".dev")[0])


def test_requirements_pins_are_inside_the_package_ranges():
    packaging = pytest.importorskip("packaging.requirements")
    project = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(r"^dependencies = \[(.*?)\]", project, re.S | re.M).group(1)
    ranges = {packaging.Requirement(r).name: packaging.Requirement(r).specifier for r in re.findall(r'"([^"]+)"', block)}
    pins = dict(re.findall(r"^([\w.-]+)==([\w.]+)", (ROOT / "requirements.txt").read_text(encoding="utf-8"), re.M))
    assert ranges and all(pins[name] in spec for name, spec in ranges.items())
