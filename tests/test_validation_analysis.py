"""Smoke tests of the v1.3 final validation analysis scripts. They read the real validation files (read only) and
write to a temporary folder; they are skipped when the files are not present (the validation/ folder is not public)."""
import importlib
import os
import sys

import pandas as pd
import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
VAL = os.path.join(ROOT, "validation")
needs = pytest.mark.skipif(not os.path.exists(os.path.join(VAL, "returned", "final_adjudication.csv")),
                           reason="validation/ files not available")


def _run(module, tmp_path, monkeypatch):
    monkeypatch.setenv("VALIDATION_OUT", str(tmp_path))
    monkeypatch.syspath_prepend(os.path.join(ROOT, "experiments_v05"))
    sys.modules.pop(module, None)
    mod = importlib.import_module(module)
    mod.main()
    return mod


@needs
def test_three_rater_analysis_numbers(tmp_path, monkeypatch):
    _run("analyze_three_rater_validation", tmp_path, monkeypatch)
    cons = pd.read_csv(tmp_path / "consensus_labels.csv")
    # 94 non-unanimous items are adjudicated, 15 of them stay unresolved, no adjudication row is missing
    assert (cons.basis == "adjudicated").sum() == 94
    assert (cons.consensus == "Unresolved").sum() == 15
    assert (cons.basis == "missing_adjudication").sum() == 0
    prec = pd.read_csv(tmp_path / "precision_by_smell.csv").set_index("smell")
    assert prec.loc["All", "TP_published"] == 320 and prec.loc["All", "n"] == 400
    assert prec.loc["All", "TP_consensus_lower"] <= prec.loc["All", "TP_consensus_upper"]
    fresh = pd.read_csv(tmp_path / "fresh_precision.csv").set_index(["smell", "block"])
    assert fresh.loc[("S3", "fresh_finding"), "Yes"] == 37 and fresh.loc[("S3", "fresh_finding"), "No"] == 11
    assert (tmp_path / "summary.md").read_text(encoding="utf-8").count("SHA-256") == 1


@needs
def test_three_rater_analysis_does_not_modify_inputs(tmp_path, monkeypatch):
    files = [os.path.join(VAL, "returned", "final_adjudication.csv"),
             os.path.join(VAL, "completed_rater_responses", "rater_response_sheet.xlsx")]
    before = [(os.path.getsize(f), os.path.getmtime(f)) for f in files]
    _run("analyze_three_rater_validation", tmp_path, monkeypatch)
    assert before == [(os.path.getsize(f), os.path.getmtime(f)) for f in files]


@needs
def test_repair_review_agreement(tmp_path, monkeypatch):
    _run("analyze_repair_review_60", tmp_path, monkeypatch)
    df = pd.read_csv(tmp_path / "repair_review_60_agreement.csv").set_index("metric")["value"]
    assert int(df["raw_agreement_items"]) == 40 and int(df["items"]) == 60
    assert round(float(df["cohen_kappa"]), 2) == -0.09
    by = pd.read_csv(tmp_path / "repair_review_60_by_smell.csv").set_index("smell")
    assert by.loc["S6", "agree"] == 0 and by.loc["S8", "agree"] == 0 and by.loc["S1", "agree"] == 10


def test_cited_pdf_check_script_lists_unavailable_papers():
    sys.path.insert(0, os.path.join(ROOT, "experiments_v05"))
    mod = importlib.import_module("verify_cited_pdf_claims")
    assert len(mod.NO_PDF) == 8 and all("verified" not in n.lower() for n in mod.NO_PDF)
