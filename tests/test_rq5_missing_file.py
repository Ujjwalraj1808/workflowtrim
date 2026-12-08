import pytest

import rq5_score


def test_missing_tracking_file_gives_a_clear_message(tmp_path):
    with pytest.raises(SystemExit) as e:
        rq5_score.load(str(tmp_path / "nope.csv"))
    assert "not found" in str(e.value)
