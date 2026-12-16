"""Download all workflow YAML files of a GitHub repository using the REST API."""
import logging
import os
import re
import time

import requests

log = logging.getLogger("workflowtrim")

API = "https://api.github.com"
REPO_PATTERN = re.compile(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+")


def valid_repo(repo):
    """True for an `owner/name` GitHub repository string (no path tricks, no query strings)."""
    return bool(REPO_PATTERN.fullmatch(repo or "")) and ".." not in repo


def _headers():
    h = {"Accept": "application/vnd.github+json"}
    token = os.environ.get("GITHUB_TOKEN")
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _get_with_backoff(url, headers):
    """GET with retries, up to 5 attempts (retry messages are logged as warnings on stderr, v1.4; before they were
    printed on stdout and mixed into --json output):
    429 or 403 "secondary rate limit": wait Retry-After (else 60s);
    network error (timeout, dropped connection, response cut off) or 5xx server error: wait 30s."""
    for attempt in range(5):
        last = attempt == 4
        try:
            r = requests.get(url, headers=headers, timeout=30)
            if log.isEnabledFor(logging.DEBUG):        # the URL and status only, never the headers sent (token)
                remaining = (getattr(r, "headers", None) or {}).get("x-ratelimit-remaining", "?")
                log.debug("GET %s -> %s (rate limit remaining: %s)", url, getattr(r, "status_code", "?"), remaining)
        except (requests.exceptions.ConnectionError, requests.exceptions.Timeout,
                requests.exceptions.ChunkedEncodingError):
            if last:
                raise
            log.warning("network error, retrying in 30s")
            time.sleep(30)
            continue
        if r.status_code == 429 or (r.status_code == 403 and "secondary rate limit" in r.text.lower()):
            if last:
                return r
            wait = int(r.headers.get("Retry-After", 60))
            log.warning("rate limited, waiting %ss", wait)
            time.sleep(wait)
            continue
        if r.status_code >= 500 and not last:
            log.warning("GitHub server error %s, retrying in 30s", r.status_code)
            time.sleep(30)
            continue
        return r


def fetch_workflows(repo):
    """repo = 'owner/name'. Returns list of (filename, yaml_text)."""
    url = f"{API}/repos/{repo}/contents/.github/workflows"
    r = _get_with_backoff(url, _headers())
    if r.status_code == 404:
        return []
    if r.status_code == 403 and r.headers.get("x-ratelimit-remaining") == "0":
        raise SystemExit("GitHub API rate limit reached. Set GITHUB_TOKEN (see README) and retry.")
    r.raise_for_status()
    listing = r.json()
    if not isinstance(listing, list):      # `.github/workflows` is a file, not a directory
        return []
    files = []
    for item in listing:
        if isinstance(item, dict) and item.get("type") == "file" and item["name"].endswith((".yml", ".yaml")):
            raw = _get_with_backoff(item["url"], {**_headers(), "Accept": "application/vnd.github.raw"})
            raw.raise_for_status()
            files.append((item["name"], raw.text))
    return files
