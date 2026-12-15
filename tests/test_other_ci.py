"""GitLab CI and Jenkins detect-only checks (v1.4, experimental)."""
import json

import pytest

from workflowtrim.__main__ import main
from workflowtrim.platforms.gitlab import detect_gitlab
from workflowtrim.platforms.jenkins import detect_jenkins

GITLAB = """\
stages: [test]
variables:
  GIT_DEPTH: "0"
build:
  stage: test
  script:
    - npm ci
    - npm test
  artifacts:
    paths: [dist/]
docs:
  script: [make docs]
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
"""

CLEAN_GITLAB = """\
default:
  timeout: 20m
  interruptible: true
  cache:
    key: npm
    paths: [.npm/]
workflow:
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
      changes: [src/**/*]
build:
  script: [npm ci]
  artifacts:
    paths: [dist/]
    expire_in: 1 week
"""

JENKINS = """\
pipeline {
    agent any
    stages {
        stage('b') {
            steps {
                checkout([$class: 'GitSCM', extensions: [[$class: 'CloneOption', shallow: false]]])
                sh 'make'
                archiveArtifacts 'dist/**'
            }
        }
    }
}
"""

CLEAN_JENKINS = """\
pipeline {
    agent any
    options {
        timeout(time: 30, unit: 'MINUTES')
        disableConcurrentBuilds(abortPrevious: true)
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }
    stages { stage('b') { steps { sh 'make'; archiveArtifacts 'dist/**' } } }
}
"""


def smells(found):
    return {(s, loc) for s, loc, _, _ in found}


def test_gitlab_findings_and_lines():
    found = detect_gitlab(GITLAB)
    assert smells(found) == {("S1", "build"), ("S1", "docs"), ("S2", "workflow"), ("S3", "build"),
                             ("S4", "workflow"), ("S6", "workflow"), ("S7", "build"), ("S7", "docs"), ("S8", "build")}
    lines = {(s, loc): line for s, loc, _, line in found}
    assert lines[("S1", "build")] == 4 and lines[("S1", "docs")] == 11


def test_gitlab_clean_file_has_no_findings():
    assert detect_gitlab(CLEAN_GITLAB) == []


def test_gitlab_extends_and_default_are_applied():
    text = """\
.base:
  timeout: 10m
  interruptible: true
  rules: [{changes: [a]}]
job:
  extends: .base
  script: [echo]
"""
    assert detect_gitlab(text) == []


def test_gitlab_include_makes_findings_advisory():
    found = detect_gitlab("include: other.yml\njob:\n  script: [echo]\n")
    assert found and all(msg.startswith("advisory: ") for _, _, msg, _ in found)


def test_gitlab_custom_tags_and_spec_header():
    text = "spec:\n  inputs: {a: {}}\n---\n.s: {script: [a]}\njob:\n  script: !reference [.s, script]\n"
    assert ("S1", "job") in smells(detect_gitlab(text))


@pytest.mark.parametrize("text", ["a: [", "- 1\n", "name: CI\non: push\njobs: {}\n"])
def test_not_gitlab(text):
    assert detect_gitlab(text) is None


def test_jenkins_findings_and_lines():
    found = detect_jenkins(JENKINS)
    assert smells(found) == {("S1", "pipeline"), ("S2", "pipeline"), ("S7", "checkout"), ("S8", "archiveArtifacts")}
    lines = {s: line for s, _, _, line in found}
    assert lines == {"S1": 1, "S2": 1, "S7": 6, "S8": 8}


def test_jenkins_clean():
    assert detect_jenkins(CLEAN_JENKINS) == []


def test_jenkins_comments_and_strings_do_not_count():
    text = ("pipeline {\n  // timeout(time: 1)\n  /* disableConcurrentBuilds(abortPrevious: true) */\n"
            "  agent any\n  stages { stage('x') { steps { echo 'timeout(1) // milestone' } } }\n}\n")
    assert {s for s, *_ in detect_jenkins(text)} == {"S1", "S2"}


def test_scripted_jenkins_and_not_jenkins():
    assert {s for s, *_ in detect_jenkins("node('linux') {\n  sh 'make'\n}\n")} == {"S1", "S2"}
    assert detect_jenkins("echo hello\n") is None


def _write(tmp_path, name, text):
    p = tmp_path / name
    p.write_text(text, encoding="utf-8")
    return str(p)


def test_cli_both_systems_json_and_fail_on(tmp_path, capsys):
    gl = _write(tmp_path, ".gitlab-ci.yml", GITLAB)
    jf = _write(tmp_path, "Jenkinsfile", JENKINS)
    assert main(["--gitlab", gl, "--jenkins", jf, "--json", "--fail-on", "finding"]) == 3
    out = json.loads(capsys.readouterr().out)
    assert {r["file"] for r in out} == {gl, jf} and all(r["line"] for r in out)


def test_cli_text_sarif_history_and_bad_file(tmp_path, capsys):
    jf = _write(tmp_path, "Jenkinsfile", JENKINS)
    bad = _write(tmp_path, "bad.txt", "hello")
    sarif = tmp_path / "o.sarif"
    assert main(["--jenkins", jf, "--sarif", str(sarif)]) == 0
    assert "[Jenkins, experimental]" in capsys.readouterr().out
    assert len(json.loads(sarif.read_text())["runs"][0]["results"]) == 4
    assert main(["--jenkins", jf, bad]) == 1
    assert "does not look like a Jenkins file" in capsys.readouterr().err
    db = str(tmp_path / "h.db")
    assert main(["--jenkins", jf, "--history", db]) == 0


@pytest.mark.parametrize("argv", [["o/r", "--gitlab", "x"]])
def test_cli_usage_errors(argv):
    with pytest.raises(SystemExit):
        main(argv)
