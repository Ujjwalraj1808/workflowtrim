"""Record GitHub API answers for tests/test_recorded_api.py. Run by hand, not by pytest (needs the network):

    python tests/record_github_fixtures.py owner/name tests/fixtures/github/<name>.json

The tool's own functions make the requests; only the fields it reads are kept, so the file holds no user names,
e-mail addresses, commit messages or tokens. Set GITHUB_TOKEN for large repositories."""
import json
import sys
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from workflowtrim import fetch, savings  # noqa: E402

RUN_KEYS = ("id", "path", "head_branch", "event", "created_at", "conclusion")
JOB_KEYS = ("name", "conclusion", "labels", "started_at", "completed_at")
HEADERS = ("x-ratelimit-remaining",)


def key(url):
    """The request without the parts that change from day to day (the `created` window)."""
    parts = urlsplit(url)
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query) if k != "created"])
    return parts.path + ("?" + query if query else "")


def trim(url, response):
    """What the tool reads of one answer."""
    if response.status_code != 200:
        return {}
    path = urlsplit(url).path
    if path.endswith("/contents/.github/workflows"):
        return {"json": [{k: item[k] for k in ("type", "name", "url")} for item in response.json()]}
    if "/contents/" in path:
        return {"text": response.text}
    data = response.json()
    if path.endswith("/jobs"):
        return {"json": {"total_count": data["total_count"], "jobs": [{k: j.get(k) for k in JOB_KEYS} for j in data["jobs"]]}}
    runs = []
    for run in data["workflow_runs"]:
        head = (run.get("head_repository") or {}).get("full_name")
        runs.append({**{k: run.get(k) for k in RUN_KEYS}, "head_repository": {"full_name": head}})
    return {"json": {"total_count": data["total_count"], "workflow_runs": runs}}


def main(repo, out):
    recorded = {}
    real_get = fetch.requests.get

    def get(url, headers, timeout):
        response = real_get(url, headers=headers, timeout=timeout)
        recorded[key(url)] = {"status": response.status_code,
                              "headers": {h: response.headers[h] for h in HEADERS if h in response.headers},
                              **trim(url, response)}
        return response

    fetch.requests.get = get
    try:
        if fetch.fetch_workflows(repo):
            print("workflow files recorded")
        for run in savings.fetch_runs(repo, days=90, max_runs=30):
            savings.fetch_jobs(repo, run["id"])
    finally:
        fetch.requests.get = real_get
    Path(out).write_text(json.dumps({"repo": repo, "responses": recorded}, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{out}: {len(recorded)} responses")


if __name__ == "__main__":
    main(*sys.argv[1:3])
