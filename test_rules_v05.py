"""Regression tests for detector rules v0.5 (S2 advisory, S3 context, S4 purpose, S6 tags, S8 advisory)."""
from workflowtrim.rules import ADVISORY, detect, is_advisory, setup_go_caches_by_default


def found(text, smell):
    return [f for f in detect(text) if f[0] == smell]


def wf(on, steps, extra="", name="CI"):
    return f"name: {name}\non: {on}\n{extra}jobs:\n  j:\n    runs-on: ubuntu-latest\n    timeout-minutes: 10\n    steps:\n{steps}"


# ---------------------------------------------------------------- S2
def test_s2_explicit_false_is_reported_as_advisory():
    text = wf("pull_request", "      - run: echo\n",
              extra="concurrency:\n  group: g\n  cancel-in-progress: false\n")
    (f,) = found(text, "S2")
    assert is_advisory(f[2]) and f[2].startswith(ADVISORY)


def test_s2_missing_concurrency_is_a_normal_finding():
    (f,) = found(wf("pull_request", "      - run: echo\n"), "S2")
    assert not is_advisory(f[2])


def test_s2_cancelling_concurrency_is_clean():
    text = wf("pull_request", "      - run: echo\n", extra="concurrency:\n  group: g\n  cancel-in-progress: true\n")
    assert found(text, "S2") == []


# ---------------------------------------------------------------- S3
def test_s3_setup_without_install_is_not_reported():
    text = wf("push", "      - uses: actions/setup-node@v4\n      - run: npx prettier --check .\n")
    assert found(text, "S3") == []


def test_s3_setup_node_with_npm_ci_is_reported():
    text = wf("push", "      - uses: actions/setup-node@v4\n      - run: npm ci\n")
    assert len(found(text, "S3")) == 1


def test_s3_setup_go_v4_and_sha_pin_cache_by_default():
    for ref in ("v4", "v5", "v7", "924ae3a1cded613372ab5595356fb5720b1a2cf8"):
        text = wf("push", f"      - uses: actions/setup-go@{ref}\n      - run: go test ./...\n")
        assert found(text, "S3") == [], ref


def test_s3_setup_go_v3_without_cache_is_reported():
    text = wf("push", "      - uses: actions/setup-go@v3\n      - run: go test ./...\n")
    assert len(found(text, "S3")) == 1


def test_s3_setup_go_version_helper():
    assert setup_go_caches_by_default("actions/setup-go@v4.1.0")
    assert not setup_go_caches_by_default("actions/setup-go@v2")
    assert setup_go_caches_by_default("actions/setup-go@main")


def test_s3_explicit_cache_decision_is_respected():
    text = wf("push", "      - uses: actions/setup-node@v4\n        with:\n          cache: false\n      - run: npm ci\n")
    assert found(text, "S3") == []
    text = wf("push", "      - uses: actions/setup-node@v4\n        with:\n          package-manager-cache: false\n      - run: npm ci\n")
    assert found(text, "S3") == []


def test_s3_gradle_action_already_caches():
    text = wf("push", "      - uses: actions/setup-java@v4\n      - uses: gradle/actions/setup-gradle@v4\n      - run: ./gradlew build\n")
    assert found(text, "S3") == []


def test_s3_setup_java_with_maven_is_reported():
    text = wf("push", "      - uses: actions/setup-java@v4\n      - run: mvn -B verify\n")
    assert len(found(text, "S3")) == 1


def test_s3_install_without_setup_action_is_still_reported_once():
    text = wf("push", "      - run: pip install -r requirements.txt\n")
    assert [f[2] for f in found(text, "S3")] == ["dependency install step without actions/cache"]


def test_s3_commented_out_install_is_ignored():
    text = wf("push", "      - uses: actions/setup-node@v4\n      - run: |\n          # npm ci\n          echo ok\n")
    assert found(text, "S3") == []


# ---------------------------------------------------------------- S4
def test_s4_build_and_test_workflow_is_a_finding():
    (f,) = found(wf("push", "      - run: npm test\n"), "S4")
    assert not is_advisory(f[2])


def test_s4_release_deploy_scan_housekeeping_are_not_reported():
    for name, steps in [
        ("Release", "      - run: npm publish\n"),
        ("Deploy docs", "      - uses: actions/deploy-pages@v4\n"),
        ("CodeQL", "      - uses: github/codeql-action/analyze@v3\n"),
        ("Security", "      - uses: aquasecurity/trivy-action@master\n"),
        ("Commit lint", "      - run: npx commitlint --from HEAD~1\n"),
        ("Cleanup caches", "      - run: gh cache delete --all\n"),
    ]:
        assert found(wf("push", steps, name=name), "S4") == [], name


def test_s4_tag_only_push_is_not_reported():
    text = "name: CI\non:\n  push:\n    tags: ['v*']\njobs:\n  j:\n    runs-on: x\n    timeout-minutes: 5\n    steps:\n      - run: make\n"
    assert found(text, "S4") == []


def test_s4_unclear_purpose_is_advisory():
    (f,) = found(wf("push", "      - run: echo hello\n"), "S4")
    assert is_advisory(f[2])


def test_s4_path_filter_present_is_clean():
    text = "name: CI\non:\n  push:\n    paths: ['src/**']\njobs:\n  j:\n    runs-on: x\n    timeout-minutes: 5\n    steps:\n      - run: make\n"
    assert found(text, "S4") == []


# ---------------------------------------------------------------- S6 and S8
def test_s6_push_limited_to_tags_is_not_duplicate():
    text = "on:\n  push:\n    tags: ['v*']\n  pull_request:\njobs: {}\n"
    assert found(text, "S6") == []


def test_s6_branches_ignore_still_duplicates_runs():
    text = "on:\n  push:\n    branches-ignore: [gh-pages]\n  pull_request:\njobs: {}\n"
    assert len(found(text, "S6")) == 1


def test_s6_unfiltered_push_is_reported():
    assert len(found("on: [push, pull_request]\njobs: {}\n", "S6")) == 1


def test_s8_explicit_long_retention_is_advisory_missing_is_not():
    text = wf("push", "      - uses: actions/upload-artifact@v4\n        with:\n          retention-days: 90\n"
                      "      - uses: actions/upload-artifact@v4\n        with:\n          name: b\n")
    kinds = sorted(is_advisory(f[2]) for f in found(text, "S8"))
    assert kinds == [False, True]
