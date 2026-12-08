from workflowtrim.repair import check, repair

MIXED = """name: CI
on: push
jobs:
  build:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/upload-artifact@v4
        with:
          name: a
          path: a
      - uses: actions/upload-artifact@v4
        with:
          name: release
          path: r
          retention-days: 90
"""


def test_explicit_long_retention_kept_does_not_fail_the_smell_removed_check():
    fixed, applied = repair(MIXED, smells={"S8"})
    assert applied == [("S8", "build")]
    assert "retention-days: 90" in fixed and "retention-days: 7" in fixed
    assert check(MIXED, fixed, applied)["smells_removed"]
