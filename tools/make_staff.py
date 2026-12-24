#!/usr/bin/env python3
"""Builds data/staff.json (the Flights tab's staff travel badges) from static/airlines/data.js
(the Airlines tab), so both tabs agree. Run after the airline data is rebuilt from new guides:
    python3 tools/make_staff.py
Peter's personal exceptions are applied on top (see PETER below)."""
import json, os, re
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
js = open(os.path.join(HERE, "static", "airlines", "data.js"), encoding="utf-8").read()
D = json.loads(re.sub(r"^\s*window\.STAFF_DATA\s*=\s*", "", js).rstrip().rstrip(";"))
old = json.load(open(os.path.join(HERE, "data", "staff.json")))
COL = {"G": "GREEN ticket: issued by the airline, managed in myIDTravel",
       "B": "BLUE ticket: BA ticket via MyTravel; a separate listing may be needed"}
# Peter's personal exceptions (from his memory notes): these override the guides' general lines
PETER = {
    "QF": "You can travel unrestricted on Qantas (the 'BA Clubs' restriction doesn't apply to you)",
    "GA": "The guide's 'not for NA subs/IAG' line doesn't apply to you",
}
# Old matrix codes the guides list under another code (renamed, or a sister airline)
ALIAS = {"3S": "4I", "GM": "CS", "H3": "YB", "GK": "JQ", "3K": "JQ", "D8": "DY"}
out = {}
for code, v in old.items():                 # keep own-airline entries (BA, CJ) and anything not in the guides
    if v.get("s") == "own": out[code] = v
for a in D["airlines"]:
    c = a["c"].strip().upper()
    if not c or c in out: continue
    ended = a.get("note", "").upper() == "AGREEMENT ENDED"
    notes = ["Agreement ended"] if ended else ["Standby only, listed via myIDTravel"]
    if a.get("fare"): notes.append("Fare: " + a["fare"])
    if a.get("col") in COL: notes.append(COL[a["col"]])
    if a.get("list"): notes.append("Listing: " + a["list"])
    biz = a.get("biz") or None
    fare = ""
    if biz and not ended:
        m = re.search(r"ZED (Low|Medium|High)", biz.get("fare") or "")
        fare = m.group(0) if m else ""
        notes += biz.get("notes", []) + ["No refund if downgraded to Economy"]
    elif not ended:
        notes.append("Not on the Business list: Economy only")
    if c in PETER: notes.append(PETER[c])
    out[c] = {"s": "no" if ended else "yes", "biz": bool(biz) and not ended, "fare": fare, "notes": notes}
    for t in (a.get("aka") or "").split():          # sister airlines listed by code under this entry (e.g. LATAM 4C LP XL)
        if re.fullmatch(r"[A-Z0-9]{2}", t) and re.search(r"[A-Z]", t) and t not in out:
            out[t] = dict(out[c], notes=[f"Listed under {a['n']} in the guide"] + out[c]["notes"])
for oldc, newc in ALIAS.items():
    if oldc not in out and newc in out:
        out[oldc] = dict(out[newc], notes=[f"Listed as {newc} in the guide"] + out[newc]["notes"])
json.dump(out, open(os.path.join(HERE, "data", "staff.json"), "w"), ensure_ascii=False, separators=(",", ":"))
# report differences in status / Business for checking
for c in sorted(set(old) | set(out)):
    o, n = old.get(c), out.get(c)
    if not o or not n or o.get("s") != n.get("s") or o.get("biz") != n.get("biz") or (o.get("fare") or "") != (n.get("fare") or ""):
        fmt = lambda x: "missing" if not x else f"{x.get('s')}/{'biz '+x.get('fare','') if x.get('biz') else 'eco'}"
        print(f"{c}: {fmt(o)} -> {fmt(n)}")
print(len(old), "->", len(out), "airlines")
