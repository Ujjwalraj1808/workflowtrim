"""Repairs add only the lines they need: files without a final newline, and the side of a blank line an added
block lands on."""
import difflib

import yaml

from workflowtrim.repair import repair


def _added_only(original, fixed):
    """The added lines, after checking that no original line (its line ending included) was removed or changed.
    A last line without a newline counts as changed when something is appended after it, as in `git diff`."""
    ops = difflib.SequenceMatcher(None, original.splitlines(True), fixed.splitlines(True), autojunk=False).get_opcodes()
    assert {op for op, *_ in ops} <= {"equal", "insert"}, ops
    new = fixed.splitlines()
    return [line for op, _, _, j1, j2 in ops if op == "insert" for line in new[j1:j2]]


# the shape of apache/unomi's unomi-ci-docs.yml: CRLF, and the file ends inside `path: |` with trailing spaces
UPLOAD = """on: push
jobs:
  docs:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/upload-artifact@v6
        with:
          name: docs
          path: |
            manual/html/
            manual/*.pdf """


def test_s8_block_at_end_of_file_without_newline():
    for ending in ("\n", "\r\n"):
        for style in ("|", ">", "|-"):
            original = UPLOAD.replace("path: |", f"path: {style}").replace("\n", ending)
            fixed, applied = repair(original, smells={"S8"})
            assert applied == [("S8", "docs")]
            assert [line.strip() for line in _added_only(original, fixed)] == ["retention-days: 7"]
            before, after = (yaml.safe_load(t)["jobs"]["docs"]["steps"][0]["with"] for t in (original, fixed))
            assert after == {**before, "retention-days": 7}   # `path` is byte-identical
            assert repair(fixed, smells={"S8"}) == (fixed, [])


def test_s8_block_with_final_newline_keeps_key_at_the_end():
    original = UPLOAD + "\n"
    fixed, _ = repair(original, smells={"S8"})
    assert fixed == original + "          retention-days: 7\n"


def test_s8_key_stays_above_a_trailing_blank_line():
    original = UPLOAD + "\n\n"
    fixed, _ = repair(original, smells={"S8"})
    assert fixed == UPLOAD + "\n          retention-days: 7\n\n"


BLANK = """on:
  pull_request:

jobs:
  a:
    runs-on: ubuntu-latest

    steps:
      - run: make
"""


def test_concurrency_block_is_separated_on_both_sides():
    fixed, applied = repair(BLANK, smells={"S2"})
    assert applied == [("S2", "workflow")]
    added = _added_only(BLANK, fixed)
    assert added.count("") == 1
    assert "  pull_request:\n\nconcurrency:\n" in fixed
    assert "}}\n\njobs:\n" in fixed


def test_concurrency_block_adds_no_blank_line_to_a_compact_file():
    original = BLANK.replace("\n\n", "\n")
    fixed, _ = repair(original, smells={"S2"})
    assert "" not in _added_only(original, fixed)


def test_if_is_added_above_the_blank_line():
    original = BLANK.replace("  pull_request:", "  schedule:\n    - cron: '0 0 * * *'")
    for separator in ("\n\n", "\n\n    # build steps\n", "\n    # about the runner\n\n"):
        text = original.replace("ubuntu-latest\n\n", "ubuntu-latest" + separator)
        fixed, applied = repair(text, repo="o/r", smells={"S5"})
        assert applied == [("S5", "a")]
        added = _added_only(text, fixed)
        assert len(added) == 1 and added[0].startswith("    if: ")
        lines = fixed.splitlines()
        at = lines.index(added[0])
        assert lines[at - 1].strip() and "" in lines[at + 1:lines.index("    steps:")]


def test_new_with_block_stays_with_its_step():
    original = """on: push
jobs:
  a:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-java@v4

      - run: mvn verify
"""
    fixed, applied = repair(original, smells={"S3"})
    assert applied == [("S3", "a")]
    assert [line.strip() for line in _added_only(original, fixed)] == ["with:", "cache: maven"]
    assert "setup-java@v4\n        with:\n          cache: maven\n\n      - run:" in fixed


def test_a_rewritten_block_header_does_not_reindent_the_file():
    """S5 really changes a multi-line `if: |` here, so its old header cannot be kept; the two list styles of the
    file must survive all the same."""
    original = """on:
  schedule:
    - cron: '0 0 * * *'
jobs:
  a:
    runs-on: ubuntu-latest
    steps:
      - run: a
      - run: b
  b:
    runs-on: ubuntu-latest
    if: |
      github.actor != 'x' &&
      github.actor != 'y'
    steps:
    - run: c

    - run: d
"""
    fixed, applied = repair(original, repo="o/r", smells={"S5"})
    assert applied == [("S5", "a"), ("S5", "b")]
    assert "\n      - run: a\n      - run: b\n" in fixed and "\n    - run: c\n\n    - run: d\n" in fixed
