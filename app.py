"""WorkflowTrim web UI (screen 1: analyze a repository).

Run:  set GITHUB_TOKEN=ghp_...   then   streamlit run app.py
"""
import os
import sqlite3
from datetime import date

import pandas as pd
import requests
import streamlit as st

from workflowtrim import history
from workflowtrim.fetch import API, _headers, fetch_workflows, valid_repo
from workflowtrim.lines import detect_with_lines
from workflowtrim.platforms import PLATFORMS
from workflowtrim.repair import ActionlintError, check, diff, repair
from workflowtrim.rules import is_advisory
from workflowtrim.sarif import SMELLS
from workflowtrim.savings import estimate, job_timeouts, s1_job_names
from workflowtrim.security import SECURITY, detect_security

SMELL_NAMES = {sid: name for sid, (name, _) in SMELLS.items()}


def api_error_message(e, repo):
    """User-facing text for an error of the GitHub API (HTTPError, network error, or the SystemExit that
    fetch and savings raise when the rate limit is exhausted)."""
    if isinstance(e, requests.HTTPError):
        status = e.response.status_code if e.response is not None else "?"
        hint = " Set the GITHUB_TOKEN environment variable and restart the app." if status in (401, 403) else ""
        return f"GitHub API error {status} for {repo}.{hint}"
    if isinstance(e, requests.RequestException):
        return f"Network error while contacting the GitHub API: {e}"
    return str(e)


API_ERRORS = (requests.RequestException, SystemExit)


def analyze(repo):
    """Returns (files, findings_df, default_branch).
    findings_df columns: file, line, smell, name, location, message, advisory. Advisory findings mark a deliberate
    developer choice (e.g. an explicit cancel-in-progress: false); they are shown but not counted as waste."""
    files = fetch_workflows(repo)
    r = requests.get(f"{API}/repos/{repo}", headers=_headers(), timeout=30)
    r.raise_for_status()
    branch = r.json().get("default_branch")
    rows = [(name, line, smell, SMELL_NAMES[smell], loc, msg, is_advisory(msg))
            for name, text in files for smell, loc, msg, line in detect_with_lines(text)]
    df = pd.DataFrame(rows, columns=["file", "line", "smell", "name", "location", "message", "advisory"])
    return files, df, branch


def build_repairs(repo, files, branch, durations):
    """{file: (fixed_text, applied, checks)} for files with at least one fix.
    durations: savings["job_durations"] ({file: {reported job name: [minutes]}}); S1 is repaired only for the
    jobs with enough successful runs, each with its own timeout (savings.job_timeouts)."""
    repairs = {}
    for name, text in files:
        timeouts = job_timeouts(text, durations.get(name, {}))
        fixed, applied = repair(text, repo=repo, default_branch=branch, timeout=timeouts or None)
        if applied:
            repairs[name] = (fixed, applied, check(text, fixed, applied))
    return repairs


def history_path():
    """Where scans are remembered for the trend chart: WORKFLOWTRIM_HISTORY, else a file next to the app. A public
    demo (WORKFLOWTRIM_DEMO) keeps no history unless a path is set: its disk is shared by all visitors."""
    explicit = os.environ.get("WORKFLOWTRIM_HISTORY")
    if explicit:
        return explicit
    return None if os.environ.get("WORKFLOWTRIM_DEMO") else "workflowtrim_history.db"


def remember_scan(repo, files, df, savings):
    """Store this scan and return the stored scans of the repository (oldest first), or None when no history is
    kept or it cannot be written. Only counts are stored: no workflow text, no token."""
    path = history_path()
    if not path:
        return None
    results = df[["smell", "advisory"]].to_dict("records")
    try:
        history.record(path, repo, len(files), results, savings)
        return history.rows(path, repo)
    except (sqlite3.Error, OSError, ValueError) as e:
        st.warning(f"The scan history could not be saved, so there is no trend: {e}")
        return None


def trend_frame(scans):
    """DataFrame (index: time of the scan) with the smells found per smell id, for the trend chart."""
    frame = pd.DataFrame([{"at": pd.to_datetime(s["at"]), **s["by_smell"]} for s in scans]).set_index("at")
    return frame.fillna(0).astype(int).reindex(columns=[k for k in SMELL_NAMES if k in frame.columns])


@st.cache_data(persist="disk", show_spinner=False)
def cached_estimate(repo, smells_by_file, day, s1_names):
    """day = today's date, so the same repo on the same day is read from the disk cache
    (survives a Streamlit restart). The progress bar lives inside: Streamlit's cache
    cannot update an element created outside the cached function."""
    bar = st.progress(0, text="Reading run history...")
    try:
        return estimate(repo, smells_by_file, days=90, s1_job_names=s1_names,
                        progress=lambda i, n: bar.progress(i / n, text=f"Reading jobs of run {i}/{n}..."))
    finally:
        bar.empty()                        # also when the API fails (errors are not cached)


OTHER_SYSTEMS = {p.name: p for p in PLATFORMS.values() if p.experimental}


def other_ci_page(system):
    """Paste or upload a .gitlab-ci.yml / Jenkinsfile: findings, safe repair and download. Nothing is stored."""
    platform = OTHER_SYSTEMS[system]
    filename, linter = platform.filename, platform.linter
    st.info(f"{system} support is experimental: it is not part of the WorkflowTrim study, and a repaired file "
            f"should be validated with the {linter} before use.")
    upload = st.file_uploader(f"Upload your {filename}", key=f"upload-{system}")
    pasted = st.text_area("or paste it here", height=260, key=f"text-{system}")
    minutes = st.number_input("Timeout in minutes for the S1 repair (0 = leave S1 unfixed)", min_value=0,
                              max_value=1440, value=0, help="Take it from your own run history.")
    if not st.button("Check file", type="primary"):
        return
    try:
        text = upload.getvalue().decode("utf-8-sig") if upload else pasted
    except UnicodeDecodeError:
        st.error("The file is not UTF-8 text.")
        return
    if not text.strip():
        st.warning("Upload or paste a file first.")
        return
    found = platform.detect(text)
    if found is None:
        st.error(f"This does not look like a {system} file.")
        return
    if not found:
        st.success("No findings.")
        return
    st.subheader(f"{len(found)} finding(s)")
    st.dataframe(pd.DataFrame([(line, smell, SMELL_NAMES[smell], loc, msg, is_advisory(msg))
                               for smell, loc, msg, line in found],
                              columns=["line", "smell", "name", "location", "message", "advisory"]),
                 width="stretch", hide_index=True)
    outcome = platform.fix(text, timeout=int(minutes) or None)
    fixed, applied, left, checks = outcome.fixed, outcome.applied, outcome.left, outcome.checks
    if left:
        st.subheader("Left to you")
        st.markdown("\n".join(f"- **{smell}** ({loc}): {reason}" for smell, loc, reason in left))
    st.subheader("Repair")
    if not applied:
        st.write("No automatic repair is proposed for this file.")
        return
    st.write(", ".join(f"{s} ({loc})" for s, loc in applied))
    st.write(" · ".join(f"{'✓' if v else '✗'} {k.replace('_', ' ')}" for k, v in checks.items()))
    st.code(platform.diff(text, fixed, filename), language="diff")
    if all(checks.values()):
        st.download_button("Download fixed file", fixed, file_name=filename)
    else:
        st.warning("Not proposed: this repair failed a safety check, so the file should be fixed by hand.")


st.set_page_config(page_title="WorkflowTrim", layout="wide")
st.title("WorkflowTrim")
st.caption("Find resource-waste smells in CI pipelines")
system = st.radio("CI system", ["GitHub Actions", *OTHER_SYSTEMS], horizontal=True)
if system != "GitHub Actions":
    other_ci_page(system)
    st.stop()

repo = st.text_input("GitHub repository (owner/name)", value="fastify/fastify")
security = st.checkbox("Also check security rules (report only)")
if st.button("Analyze", type="primary") and repo.strip():
    if not valid_repo(repo.strip()):
        st.error("Enter the repository as owner/name, for example fastify/fastify.")
        st.stop()
    with st.spinner(f"Fetching workflows of {repo}..."):
        try:
            files, df, branch = analyze(repo.strip())
        except API_ERRORS as e:               # SystemExit: fetch_workflows signals an exhausted rate limit this way
            st.error(api_error_message(e, repo.strip()))
            st.stop()

    if not files:
        st.warning("No workflow files found in .github/workflows/")
        st.stop()

    waste = df[~df["advisory"]]               # advisory findings are deliberate choices: not counted, not priced
    # sorted lists, not sets: set order changes between Python processes and would break the disk-cache key
    smells_by_file = waste.groupby("file")["smell"].apply(lambda s: sorted(set(s))).to_dict()
    s1 = waste[waste["smell"] == "S1"]
    names = s1_job_names(files, list(zip(s1["file"], s1["location"])))
    try:
        # a public demo has no token: reading the run history would use up the shared 60 calls an hour
        no_history = os.environ.get("WORKFLOWTRIM_DEMO") and not os.environ.get("GITHUB_TOKEN")
        if no_history:
            st.info("This demo does not read the run history, so savings are not estimated and S1 is not repaired. "
                    "Run the app on your own computer with GITHUB_TOKEN for both.")
        savings = None if no_history else cached_estimate(repo.strip(), smells_by_file, date.today().isoformat(), names)
    except API_ERRORS as e:                   # run history is optional: findings and most repairs still work
        savings = None
        st.warning(f"Run history could not be read, so savings are not estimated and S1 is not repaired. "
                   f"{api_error_message(e, repo.strip())}")
    try:
        repairs = build_repairs(repo.strip(), files, branch, savings.get("job_durations", {}) if savings else {})
    except ActionlintError as e:              # the safety check cannot run: offer no unchecked repair
        repairs = {}
        st.error(f"Repairs are not offered because their safety check could not run: {e}.")

    # a repair that fails any safety check is shown but not proposed
    repairable = sum(len(applied) for _, applied, checks in repairs.values() if all(checks.values()))
    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Workflow files", len(files))
    c2.metric("Smells found", len(waste), help=f"Plus {len(df) - len(waste)} advisory finding(s): deliberate "
              "choices that are listed but not counted as waste.")
    c3.metric("Auto-repairable", repairable)
    if savings:
        c4.metric(f"Est. waste ({savings['runs']} runs)", f"${savings['cost_usd']}", f"{savings['minutes']:.0f} min")
    else:
        c4.metric("Est. waste", "n/a")

    scans = remember_scan(repo.strip(), files, df, savings)

    left, right = st.columns([1, 2])
    with left:
        st.subheader("Smells by type")
        counts = waste["smell"].value_counts().reindex(SMELL_NAMES.keys(), fill_value=0)
        st.bar_chart(counts)
    with right:
        st.subheader("Findings")
        st.dataframe(df, width="stretch", hide_index=True)

    if security:
        st.subheader("Security")
        rows = [(name, line, rule, SECURITY[rule][0], loc, msg, is_advisory(msg))
                for name, text in files for rule, loc, msg, line in detect_security(text)]
        if rows:
            st.dataframe(pd.DataFrame(rows, columns=["file", "line", "rule", "name", "location", "message", "advisory"]),
                         width="stretch", hide_index=True)
        else:
            st.write("No security findings.")

    if scans is not None:
        st.subheader("Trend")
        if len(scans) < 2:
            st.info("First scan of this repository saved. Scan it again later (after a fix, or next week) to see how "
                    "the smells change.")
        else:
            frame = trend_frame(scans)
            st.line_chart(frame)
            first, last = scans[0], scans[-1]
            st.caption(f"{len(scans)} scans, {first['at'][:10]} to {last['at'][:10]}: {first['findings']} smells then, "
                       f"{last['findings']} now ({last['findings'] - first['findings']:+d}). Only counts are stored, in "
                       f"{history_path()}.")

    st.subheader("Repairs")
    st.caption("S4 (path filter) and S7 (full clone) are reported but not repaired: paths-ignore can leave "
               "required checks pending, and removing the full history can break tools that need it. "
               "S1 is repaired per job, only for jobs whose run history gives a timeout (1.5 × P95 of that job's "
               "successful durations, at least 20 runs).")
    for name, text in files:
        if name not in repairs:
            continue
        fixed, applied, checks = repairs[name]
        ok = all(checks.values())
        with st.expander(f"{name} — {len(applied)} fixes {'✓' if ok else '✗'}"):
            st.write(", ".join(f"{s} ({loc})" for s, loc in applied))
            st.write(" · ".join(f"{'✓' if v else '✗'} {k.replace('_', ' ')}" for k, v in checks.items()))
            st.code(diff(text, fixed, name), language="diff")
            if ok:
                st.download_button("Download fixed YAML", fixed, file_name=name, mime="text/yaml", key=name)
            else:
                st.warning("Not proposed: this repair failed a safety check, so the file should be fixed by hand.")

    if not savings:
        st.stop()
    st.subheader("Savings (estimated)")
    st.caption(f"From {savings['runs']} completed runs ({savings['from']} to {savings['to']}), job-level timing. "
               "Only S1 and S2 are estimated from run history; cost uses GitHub-hosted runner rates by OS. "
               "The S1 estimate still uses one timeout per file, not the per-job value of the repair.")
    s1, s2 = savings["S1"], savings["S2"]
    st.dataframe(pd.DataFrame([
        ("S2", "Pull-request job-minutes cancel-in-progress would have stopped", s2["overlaps"], s2["minutes"],
         s2["cost_usd"]),
        ("S1", "Failed/cancelled job-minutes beyond the history timeout", s1["jobs"], s1["minutes"], s1["cost_usd"]),
    ], columns=["smell", "what", "count", "minutes wasted", "cost (USD)"]), width="stretch", hide_index=True)
    if savings.get("by_job"):
        st.markdown("**By job** (S1 and S2 together)")
        st.dataframe(pd.DataFrame(savings["by_job"]), width="stretch", hide_index=True)
