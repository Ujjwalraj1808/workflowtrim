"""The v0.11 review scorer must refuse blank sheets and score synthetic complete sheets (synthetic data, never stored)."""
import importlib.util
import os

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "validation", "v011_review_package")
SCRIPT = os.path.join(ROOT, "experiments_v05", "score_v011_review.py")

pytestmark = pytest.mark.skipif(not (os.path.isdir(PKG) and os.path.exists(SCRIPT)), reason="review package not available")


def load():
    spec = importlib.util.spec_from_file_location("score_v011_review", SCRIPT)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_blank_package_is_refused():
    m = load()
    with pytest.raises(SystemExit) as e:
        m.score(os.path.join(PKG, "reviewer_A_sheet.xlsx"), os.path.join(PKG, "reviewer_B_sheet.xlsx"))
    assert "REFUSING" in str(e.value)


def test_synthetic_complete_sheets_are_scored(tmp_path):
    import openpyxl
    m = load()
    paths = []
    for n, shift in (("reviewer_A_sheet.xlsx", 0), ("reviewer_B_sheet.xlsx", 1)):
        wb = openpyxl.load_workbook(os.path.join(PKG, n))
        ws = wb["review"]
        for idx, r in enumerate(range(2, ws.max_row + 1)):
            ws.cell(r, 8).value = "correct" if (idx + shift) % 7 else "incorrect"
        p = tmp_path / n
        wb.save(p)
        paths.append(str(p))
    res, missing = m.score(*paths)
    assert res["n"] == 90
    assert res["per_smell"]["ALL"]["items"] == 90
    assert len(missing) == res["disagreements"]  # no adjudication sheet given
    assert 0 <= res["agree"] <= 1


def test_package_checksums_unchanged():
    import csv
    import hashlib
    for r in csv.DictReader(open(os.path.join(PKG, "package_checksums.csv"), encoding="utf-8")):
        h = hashlib.sha256(open(os.path.join(PKG, r["file"]), "rb").read()).hexdigest()
        assert h == r["sha256"], r["file"]
