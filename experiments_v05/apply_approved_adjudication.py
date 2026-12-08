"""Write validation/returned/final_adjudication_v2.csv from final_adjudication.csv and the approved decision package.

Approval (7 Dec 2026, given by the project owner in the session: "sare approve" = all recommendations of
validation/unresolved_items_investigation/decision_package_v2.csv): ACCEPT -> label No; REJECT/UNRESOLVED -> unchanged (Unresolved).
The approver's name and the adjudication rule are not documented beyond this; the evidence was compiled with an AI assistant.
The original final_adjudication.csv is never modified.
"""
import csv
import os

VAL = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "validation")
src = os.path.join(VAL, "returned", "final_adjudication.csv")
dst = os.path.join(VAL, "returned", "final_adjudication_v2.csv")
pkg = {r["item_id"]: r for r in csv.DictReader(open(os.path.join(VAL, "unresolved_items_investigation", "decision_package_v2.csv"), encoding="utf-8", newline=""))}

with open(src, encoding="utf-8", newline="") as fh:
    rd = csv.DictReader(fh)
    fields = list(rd.fieldnames)
    rows = list(rd)
changed = []
for r in rows:
    p = pkg.get(r["item_id"])
    if p and r["final_resolution_label"] == "Unresolved" and p["recommendation"] == "ACCEPT":
        assert p["proposed_label_from_evidence"] == "No"
        r["final_resolution_label"] = "No"
        r["review_status"] = "Final (v2, approved by project owner 7 Dec 2026; evidence compiled with an AI assistant)"
        r["adjudication_reason"] = "Evidence-based resolution (decision package v2): " + p["reasoning"]
        changed.append(r["item_id"])
with open(dst, "w", encoding="utf-8", newline="") as fh:
    w = csv.DictWriter(fh, fieldnames=fields, lineterminator="\n")
    w.writeheader()
    w.writerows(rows)
left = [r["item_id"] for r in rows if r["final_resolution_label"] == "Unresolved"]
print("changed", len(changed), sorted(changed))
print("still unresolved", sorted(left))
