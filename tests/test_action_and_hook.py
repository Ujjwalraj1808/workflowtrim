"""The GitHub Action, the pre-commit hook and `--file` with several files (v1.4)."""
import json
import re
from pathlib import Path

import yaml

from workflowtrim.__main__ import main

ROOT = Path(__file__).resolve().parents[1]
SMELLY = "on: push\njobs:\n  build:\n    runs-on: ubuntu-latest\n    steps:\n      - run: make test\n"


def test_file_takes_several_paths_and_stays_repeatable(tmp_path, capsys):
    a, b, c = (tmp_path / n for n in ("a.yml", "b.yml", "c.yml"))
    for p in (a, b, c):
        p.write_text(SMELLY, encoding="utf-8")
    assert main(["--fail-on", "finding", "--file", str(a), str(b), "-f", str(c), "--json"]) == 3
    assert {r["file"] for r in json.loads(capsys.readouterr().out)} == {str(a), str(b), str(c)}


def test_action_uses_no_expression_inside_scripts():
    action = yaml.safe_load((ROOT / "action.yml").read_text(encoding="utf-8"))
    assert action["runs"]["using"] == "composite" and set(action["inputs"]) == {"path", "fail-on", "sarif"}
    for step in action["runs"]["steps"]:
        assert step["shell"] == "bash" and "${{" not in step["run"]        # inputs only through env


def test_pre_commit_hook_matches_workflow_files_only():
    hook, = yaml.safe_load((ROOT / ".pre-commit-hooks.yaml").read_text(encoding="utf-8"))
    assert hook["entry"].endswith("--file")                                 # pre-commit appends the file names
    def checked(path):
        return bool(re.search(hook["files"], path)) and not re.search(hook["exclude"], path)
    assert checked(".github/workflows/ci.yml") and checked(".github/workflows/x.yaml")
    assert not checked("docker-compose.yml") and not checked(".github/workflows/ci.repaired.yml")
    assert not checked(".github/workflows/sub/ci.yml")
