"""Scan history in a local SQLite file (v1.4): one row per scan, so the trend of a repository or folder can be read.

Only counts and the savings estimate are stored (no workflow text, no token). The file is created on first use."""
import json
import sqlite3
from contextlib import closing
from datetime import datetime, timezone

SCHEMA = """CREATE TABLE IF NOT EXISTS scans (
    id INTEGER PRIMARY KEY, at TEXT NOT NULL, target TEXT NOT NULL, files INTEGER NOT NULL,
    findings INTEGER NOT NULL, advisory INTEGER NOT NULL, by_smell TEXT NOT NULL, minutes REAL, cost_usd REAL)"""


def _connect(path):
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute(SCHEMA)
    return con


def _row(r):
    out = dict(r)
    out["by_smell"] = json.loads(out["by_smell"])
    return out


def record(path, target, files, results, savings=None, at=None):
    """Store one scan and return (this row, the previous row of the same target or None).
    findings / by_smell count the non-advisory findings; minutes and cost_usd are None without a savings estimate."""
    counts = {}
    for r in results:
        if not r["advisory"]:
            counts[r["smell"]] = counts.get(r["smell"], 0) + 1
    row = {"at": at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "target": target, "files": files,
           "findings": sum(counts.values()), "advisory": sum(r["advisory"] for r in results),
           "by_smell": dict(sorted(counts.items())),
           "minutes": savings["minutes"] if savings else None, "cost_usd": savings["cost_usd"] if savings else None}
    with closing(_connect(path)) as con, con:               # `with con` commits
        previous = con.execute("SELECT * FROM scans WHERE target = ? ORDER BY id DESC LIMIT 1", (target,)).fetchone()
        con.execute("INSERT INTO scans (at, target, files, findings, advisory, by_smell, minutes, cost_usd) "
                    "VALUES (:at, :target, :files, :findings, :advisory, :smells, :minutes, :cost_usd)",
                    {**row, "smells": json.dumps(row["by_smell"])})
    return row, _row(previous) if previous else None


def rows(path, target=None):
    """Stored scans, oldest first; of one target when given."""
    with closing(_connect(path)) as con:
        if target is None:
            found = con.execute("SELECT * FROM scans ORDER BY id").fetchall()
        else:
            found = con.execute("SELECT * FROM scans WHERE target = ? ORDER BY id", (target,)).fetchall()
    return [_row(r) for r in found]


def compare(row, previous):
    """One line about the change since the previous scan of the same target."""
    if previous is None:
        return f"history: first scan of {row['target']} saved ({row['findings']} findings)"
    delta = row["findings"] - previous["findings"]
    changed = [f"{s} {row['by_smell'].get(s, 0) - previous['by_smell'].get(s, 0):+d}"
               for s in sorted(set(row["by_smell"]) | set(previous["by_smell"]))
               if row["by_smell"].get(s, 0) != previous["by_smell"].get(s, 0)]
    return (f"history: {row['findings']} findings, {previous['findings']} on {previous['at'][:10]} ({delta:+d})"
            + (f": {', '.join(changed)}" if changed else ""))
