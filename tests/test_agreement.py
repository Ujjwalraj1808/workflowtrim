"""Unit tests of the agreement statistics with tiny hand-made arrays (not simulated study results)."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "experiments_v05"))
from agreement import clopper_pearson_upper, cohen_kappa, fleiss_kappa, gwet_ac1, majority, raw_agreement, wilson  # noqa: E402


def test_perfect_and_chance_agreement():
    a = ["x", "y", "x", "y"]
    assert cohen_kappa(a, a) == 1.0 and gwet_ac1(a, a) == 1.0 and raw_agreement(a, a) == 1.0
    assert cohen_kappa(["x", "x", "y", "y"], ["x", "y", "x", "y"]) == 0.0


def test_known_kappa_value():
    # 2x2 table: a=20, b=5, c=10, d=15 -> po = 0.70, pe = 0.5, kappa = 0.4
    a = ["y"] * 25 + ["n"] * 25
    b = ["y"] * 20 + ["n"] * 5 + ["y"] * 10 + ["n"] * 15
    assert cohen_kappa(a, b) == pytest.approx(0.4)


def test_kappa_paradox_ac1_is_stable_when_one_label_dominates():
    a = ["y"] * 48 + ["n", "y"]
    b = ["y"] * 48 + ["y", "n"]
    assert cohen_kappa(a, b) < 0.0 < gwet_ac1(a, b)


def test_single_label_gives_none_for_kappa():
    assert cohen_kappa(["y", "y"], ["y", "y"]) is None


def test_fleiss_kappa_perfect_and_known():
    assert fleiss_kappa([("y", "y", "y"), ("n", "n", "n")]) == 1.0
    assert fleiss_kappa([("y", "y", "n"), ("y", "n", "n"), ("y", "y", "y"), ("n", "n", "n")]) == pytest.approx(0.3333, abs=1e-3)


def test_majority_and_tie():
    assert majority(["TP", "FP", "TP"]) == "TP"
    assert majority(["TP", "FP"]) is None


def test_exact_upper_bound_rule_of_three_and_wilson():
    assert clopper_pearson_upper(0, 60) == pytest.approx(0.0487, abs=1e-3)
    lo, hi = wilson(28, 50)
    assert lo < 0.56 < hi
