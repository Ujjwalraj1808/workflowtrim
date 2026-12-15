"""The common engine (v1.4): every CI system has the same interface."""
import pytest

from workflowtrim.platforms import PLATFORMS

SAMPLES = {"github": "on: push\njobs:\n  a:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make\n",
           "gitlab": "a:\n  script: [make]\n",
           "jenkins": "pipeline {\n  agent any\n  stages { stage('a') { steps { sh 'make' } } }\n}\n"}


@pytest.mark.parametrize("key", sorted(PLATFORMS))
def test_every_platform_detects_repairs_and_checks_the_same_way(key):
    platform, text = PLATFORMS[key], SAMPLES[key]
    results = platform.results("f", text)
    assert results and {"smell", "location", "message", "line", "advisory"} <= set(results[0])
    outcome = platform.fix(text, timeout=10)
    assert outcome.applied and outcome.ok and platform.diff(text, outcome.fixed, platform.filename)
    assert not {(s, loc) for s, loc, *_ in platform.detect(outcome.fixed)} & set(outcome.applied)


@pytest.mark.parametrize("key", sorted(PLATFORMS))
def test_text_of_another_kind_is_rejected(key):
    assert PLATFORMS[key].results("f", "- just\n- a list\n") is None
    assert PLATFORMS[key].not_analysed().startswith("not analysed")
