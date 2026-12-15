"""GitLab CI and Jenkins repairs (v1.4, experimental): lines are only inserted and risky fixes are left alone."""
import pytest
import yaml

from workflowtrim.__main__ import main
from workflowtrim.platforms.gitlab import check_gitlab, repair_gitlab
from workflowtrim.platforms.jenkins import check_jenkins, repair_jenkins

GITLAB = """\
# build pipeline
build:
  stage: test   # keep this comment
  script:
    - npm ci
  variables:
    A: "1"
  artifacts:
    paths: [dist/]
test:
  script:
    - pip install -r requirements.txt
deploy_prod:
  stage: deploy
  script: [./ship.sh]
"""

JENKINS = """\
pipeline {
  agent any
  stages {
    stage('b') {
      options { retry(2) }
      steps {
        sh 'make'
        archiveArtifacts 'dist/**'
      }
    }
  }
}
"""


def test_gitlab_repair_adds_lines_only_and_passes_checks():
    fixed, applied, left = repair_gitlab(GITLAB, timeout={"build": 15, "test": 10})
    checks = check_gitlab(GITLAB, fixed, applied)
    assert all(checks.values()), checks
    assert set(applied) == {("S1", "build"), ("S1", "test"), ("S2", "workflow"), ("S3", "build"), ("S3", "test"),
                            ("S8", "build")}
    assert ("S1", "deploy_prod") in {(s, l) for s, l, _ in left} and "# keep this comment" in fixed
    data = yaml.safe_load(fixed)
    assert data["build"]["timeout"] == "15m" and data["build"]["interruptible"] is True
    assert data["build"]["variables"] == {"npm_config_cache": "$CI_PROJECT_DIR/.npm", "A": "1"}
    assert data["build"]["artifacts"]["expire_in"] == "1 week"
    assert data["test"]["cache"]["paths"] == [".cache/pip/"]
    assert "interruptible" not in data["deploy_prod"]          # a deployment is never made cancellable
    assert repair_gitlab(fixed, timeout={"build": 15, "test": 10})[1] == []


def test_gitlab_leaves_risky_and_unsafe_cases():
    text = ("variables: {GIT_DEPTH: '0'}\n.a: &a\n  paths: [x]\nj: {script: [mvn test], artifacts: {paths: [a]}}\n"
            "k:\n  script: [go build]\n  artifacts: *a\n")
    fixed, applied, left = repair_gitlab(text, timeout=5)
    assert {s for s, *_ in left} >= {"S3", "S4", "S7", "S8"}
    assert ("S1", "j") in {(s, l) for s, l, _ in left}
    assert all(check_gitlab(text, fixed, applied).values())


def test_gitlab_advisory_is_not_repaired():
    text = "include: a.yml\nj:\n  script: [make]\n"
    assert repair_gitlab(text, timeout=5)[1] == []
    assert repair_gitlab("job:\n  script: [a]\n  interruptible: true\n  timeout: 1m\n  rules: [{changes: [a]}]\n")[1] == []


def test_gitlab_keeps_crlf():
    fixed, applied, _ = repair_gitlab("j:\r\n  script: [make]\r\n", timeout=5)
    assert applied and "\n" not in fixed.replace("\r\n", "")


def test_jenkins_repair_adds_options_block():
    fixed, applied, _ = repair_jenkins(JENKINS, timeout=30)
    assert all(check_jenkins(JENKINS, fixed, applied).values())
    assert {s for s, _ in applied} == {"S1", "S2", "S8"}
    assert "\n  options {\n    timeout(time: 30, unit: 'MINUTES')\n" in fixed
    assert repair_jenkins(fixed, timeout=30) == (fixed, [], [])


def test_jenkins_uses_existing_pipeline_options():
    text = JENKINS.replace("  agent any\n", "  agent any\n  options {\n    timestamps()\n  }\n")
    fixed, applied, _ = repair_jenkins(text, timeout=30)
    assert fixed.count("options {") == text.count("options {") and len(applied) == 3
    assert all(check_jenkins(text, fixed, applied).values())


def test_jenkins_does_not_abort_deployments():
    text = JENKINS.replace("sh 'make'", "sh './deploy.sh'")
    _, applied, left = repair_jenkins(text)
    assert {s for s, _ in applied} == {"S8"} and {s for s, *_ in left} == {"S1", "S2"}


@pytest.mark.parametrize("text", ["node {\n  sh 'make'\n}\n", "pipeline { agent any }\n"])
def test_jenkins_leaves_what_it_cannot_edit_safely(text):
    assert repair_jenkins(text, timeout=5)[0] == text


def test_cli_write_keeps_original(tmp_path, capsys):
    gl, jf = tmp_path / ".gitlab-ci.yml", tmp_path / "Jenkinsfile"
    gl.write_text(GITLAB, encoding="utf-8")
    jf.write_text(JENKINS, encoding="utf-8")
    assert main(["--gitlab", str(gl), "--jenkins", str(jf), "--write", "--timeout", "20"]) == 0
    out = capsys.readouterr().out
    assert "Saved:" in out and "Not repaired: S4" in out and "Validate it" in out
    assert gl.read_text(encoding="utf-8") == GITLAB and jf.read_text(encoding="utf-8") == JENKINS
    assert (tmp_path / ".gitlab-ci.repaired.yml").exists() and (tmp_path / "Jenkinsfile.repaired").exists()


def test_diff_of_text_without_final_newline():
    from workflowtrim.platforms import PLATFORMS
    diff = PLATFORMS["gitlab"].diff
    text = "j:\n  script: [make]\n  artifacts:\n    paths: [dist/]"
    fixed, applied, _ = repair_gitlab(text)
    assert applied and "\n+    expire_in: 1 week\n     paths: [dist/]\n" in diff(text, fixed, ".gitlab-ci.yml")
