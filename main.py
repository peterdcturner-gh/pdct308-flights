"""Flights between two airports — pdct308.com/flights  (v2.7)

One Cloud Run service that serves the web app (static/) and a small API:
  GET  /api/search?from=LON&to=NYC&date=2026-12-07[&refresh=1][&fa=1[&day=1]][&confirm=1]
        -> that week's timetable, both ways. Big searches (many airport pairs) come from the free
           web lane (a Google Sheet filled by a scheduled Claude task) unless fa=1 asks FlightAware;
           fa=1&day=1 asks FlightAware for the chosen date only (cheaper).
  GET  /api/spend                                                -> FlightAware spend this month
  GET  /api/watch            POST /api/watch {from,to,on}        -> change-watch list
  POST /api/watch-run  (header X-Watch-Token)                    -> run by Cloud Scheduler fortnightly

Schedule data: FlightAware AeroAPI (Personal tier) GET /schedules/{start}/{end}, operating
flights only (no codeshares). FlightAware charges per "result set" (a page of up to 15 flights);
this service counts every page and refuses to spend more than SPEND_CAP_USD a month.
"""
import datetime as dt
import json
import os
import threading
import time
from collections import deque
from collections import Counter, defaultdict
from zoneinfo import ZoneInfo

import requests
from flask import Flask, jsonify, request, send_from_directory
from google.cloud import firestore

HERE = os.path.dirname(os.path.abspath(__file__))
FA_KEY = os.environ.get("FLIGHTAWARE_KEY", "").strip()
FA_BASE = "https://aeroapi.flightaware.com/aeroapi"
PRICE_PER_SET = 0.02            # US$ per result set for /schedules (checked Dec 2026)
SPEND_CAP_USD = float(os.environ.get("SPEND_CAP_USD", "4.50"))
WATCH_TOKEN = os.environ.get("WATCH_TOKEN", "")
ACCESS_API = os.environ.get("ACCESS_API", "https://pdct308-access-656642162375.australia-southeast1.run.app/access")
CARD_ID = "flights"
CACHE_DAYS = 7                  # reuse a fetched week for this long
EMPTY_PAIR_DAYS = 60            # don't re-ask an airport pair that had no flights for this long

def load(name):
    with open(os.path.join(HERE, "data", name), encoding="utf-8") as f:
        return json.load(f)

AIRPORTS = load("airports.json")     # IATA -> [name, city, country, tz]
AIRLINES = load("airlines.json")     # IATA -> name
STAFF = load("staff.json")           # IATA -> {s, biz, fare, notes}
METROS = load("metros.json")         # city code -> [airports]
VIA = load("via.json")
AIRPORT_TO_METRO = {a: m for m, lst in METROS.items() for a in lst}
COUNTRIES = load("countries.json")   # e.g. AUS -> Australian international airports
CONFIRM_OVER = 30                    # ask before a search needing more than this many fresh airport pairs
WEB_OVER = int(os.environ.get("WEB_OVER", "4"))   # more fresh airport pairs than this -> free web lane (v2.1)
WEB_SHEET_ID = os.environ.get("WEB_SHEET_ID", "").strip()
WEB_MAX_AGE_DAYS = 120               # web timetable rows older than this are re-requested
CHECKER_URL = os.environ.get("CHECKER_FIRE_URL", "").strip()      # v2.3: start the web lane checker on demand
CHECKER_TOKEN = os.environ.get("CHECKER_FIRE_TOKEN", "").strip()
_last_fire = {"t": 0}

app = Flask(__name__, static_folder=None)
db = firestore.Client(database=os.environ.get("FIRESTORE_DB", "flights"))
_lock = threading.Lock()


# ---------------- helpers ----------------
def expand(code):
    """LON -> all London airports; LHR -> LHR plus the other London airports (brief 1.7)."""
    code = code.strip().upper()
    if code in COUNTRIES:
        return code, [a for a in COUNTRIES[code]["airports"] if a in AIRPORTS]
    if code in METROS:
        lst = [a for a in METROS[code] if a in AIRPORTS]
        return code, lst
    if code in AIRPORT_TO_METRO:
        m = AIRPORT_TO_METRO[code]
        lst = [code] + [a for a in METROS[m] if a != code and a in AIRPORTS]
        return m, lst
    if code in AIRPORTS:
        return code, [code]
    return code, []

def place_label(code, airports):
    if not airports:
        return code
    if code in COUNTRIES:
        return COUNTRIES[code]["name"]
    city = AIRPORTS[airports[0]][1]
    return f"{city}"

def week_monday(d):
    return d - dt.timedelta(days=d.weekday())

def month_key():
    return dt.datetime.now(ZoneInfo("Australia/Sydney")).strftime("%Y-%m")

def spend_get():
    doc = db.collection("spend").document(month_key()).get()
    sets = (doc.to_dict() or {}).get("sets", 0) if doc.exists else 0
    return {"sets": sets, "usd": round(sets * PRICE_PER_SET, 2), "capUsd": SPEND_CAP_USD}

def spend_add(n):
    db.collection("spend").document(month_key()).set({"sets": firestore.Increment(n)}, merge=True)

class OverBudget(Exception):
    pass

class RateWait(Exception):
    def __init__(self, secs): self.secs = secs

# FlightAware Personal tier allows 10 result sets (pages) a minute. Keep to 9.
RATE_PER_MIN = 9
_window = deque()          # timestamps of pages fetched in the last 60 s (max-instances=1)

def _rate_room():
    now = time.time()
    while _window and now - _window[0] > 60: _window.popleft()
    if len(_window) < RATE_PER_MIN: return 0
    return int(61 - (now - _window[0])) + 1

def fa_page(url, params):
    """Fetch ONE page (one result set) from FlightAware. Counts spend and respects the rate limit."""
    if not FA_KEY:
        raise RuntimeError("FlightAware key not set up yet")
    with _lock:
        s = spend_get()
        if s["usd"] + PRICE_PER_SET > SPEND_CAP_USD:
            raise OverBudget(f"Monthly FlightAware limit reached (US${s['usd']:.2f} of US${SPEND_CAP_USD:.2f}). Saved results still work.")
        w = _rate_room()
        if w: raise RateWait(w)
        _window.append(time.time())
    r = requests.get(url, params=params, headers={"x-apikey": FA_KEY}, timeout=40)
    if r.status_code == 429:
        raise RateWait(30)
    r.raise_for_status()
    spend_add(1)
    d = r.json()
    nxt = (d.get("links") or {}).get("next")
    return d.get("scheduled") or [], (FA_BASE + nxt) if nxt else None

KEEP = ("ident", "ident_iata", "origin_iata", "destination_iata", "aircraft_type",
        "scheduled_out", "scheduled_in", "seats_cabin_business", "seats_cabin_coach", "seats_cabin_first")

def is_freighter(f):
    """No seats in any cabin = cargo flight (only when all three counts are given)."""
    seats = [f.get("seats_cabin_business"), f.get("seats_cabin_coach"), f.get("seats_cabin_first")]
    return all(x is not None for x in seats) and sum(seats) == 0
def slim(legs):
    return [{k: l.get(k) for k in KEEP} for l in legs]


def local(ts, tz):
    return dt.datetime.fromisoformat(ts.replace("Z", "+00:00")).astimezone(ZoneInfo(tz))

def summarise(raw, via_of=None):
    """Turn raw scheduled legs into weekly timetable lines."""
    groups = {}
    for f in raw:
        o, d = f.get("origin_iata"), f.get("destination_iata")
        if o not in AIRPORTS or d not in AIRPORTS or is_freighter(f):
            continue
        ident = f.get("ident_iata") or f.get("ident") or "?"
        dep = local(f["scheduled_out"], AIRPORTS[o][3])
        arr = local(f["scheduled_in"], AIRPORTS[d][3])
        off = (arr.date() - dep.date()).days
        key = (ident, o, d, dep.strftime("%H%M"), arr.strftime("%H%M"), off)
        g = groups.setdefault(key, {"days": set(), "ac": Counter(), "biz": 0, "first": None, "eco": None})
        g["days"].add(dep.isoweekday())
        if f.get("aircraft_type"): g["ac"][f["aircraft_type"]] += 1
        g["biz"] = max(g["biz"], f.get("seats_cabin_business") or 0)
        for k, fk in (("first", "seats_cabin_first"), ("eco", "seats_cabin_coach")):
            if f.get(fk) is not None: g[k] = max(g[k] or 0, f[fk])
    rows = []
    for (ident, o, d, dep, arr, off), g in groups.items():
        code = ident[:2] if len(ident) > 2 else ident
        st = STAFF.get(code, {"s": "unknown", "biz": False, "fare": "", "notes": ["Not in the staff travel matrix"]})
        rows.append({
            "airline": AIRLINES.get(code, code), "code": code,
            "flight": (f"{code} {ident[2:]}" if any(ch.isdigit() for ch in code) else f"{code}{ident[2:]}") if len(ident) > 2 else ident,
            "from": o, "dep": dep, "to": d, "arr": arr,
            "arrOffset": off,
            "days": "".join(str(i) if i in g["days"] else " " for i in range(1, 8)),
            "aircraft": g["ac"].most_common(1)[0][0] if g["ac"] else "",
            "bizSeats": g["biz"], "firstSeats": g["first"], "ecoSeats": g["eco"], "via": None, "staff": st,
        })
    rows.sort(key=lambda r: (r["dep"], r["airline"]))
    return rows

def join_via(legs, v, monday):
    first = [l for l in legs if l.get("origin_iata") == v["from"] and l.get("destination_iata") == v["via"]]
    second = [l for l in legs if l.get("origin_iata") == v["via"] and l.get("destination_iata") == v["to"]]
    joined = []
    for a in first:
        a_in = dt.datetime.fromisoformat(a["scheduled_in"].replace("Z", "+00:00"))
        nxt = [b for b in second if dt.timedelta(0) < dt.datetime.fromisoformat(b["scheduled_out"].replace("Z", "+00:00")) - a_in < dt.timedelta(hours=8)]
        if not nxt: continue
        b = nxt[0]
        dep_local = local(a["scheduled_out"], AIRPORTS[v["from"]][3])
        if not (monday <= dep_local.date() < monday + dt.timedelta(days=7)): continue
        joined.append({**a, "destination_iata": v["to"], "scheduled_in": b["scheduled_in"]})
    rows = summarise(joined)
    for r in rows: r["via"] = v["via"]
    return rows

def week_window(airport, monday, days=7):
    tz = ZoneInfo(AIRPORTS[airport][3])
    start = dt.datetime.combine(monday, dt.time(0, 0), tz).astimezone(dt.timezone.utc)
    return start, start + dt.timedelta(days=days)

def utc_s(x): return x.strftime("%Y-%m-%dT%H:%M:%SZ")

def make_tasks(fa, ta):
    t = []
    for dirn, A, B in (("out", fa, ta), ("ret", ta, fa)):
        for o in A:
            for d in B:
                if o != d: t.append({"dir": dirn, "kind": "pair", "o": o, "d": d})
        for v in VIA:
            if v["from"] in A and v["to"] in B:
                t.append({"dir": dirn, "kind": "via", "o": v["from"], "d": v["to"], "v": v})
    return t

def last_sunday(y, m):
    d = dt.date(y, m + 1, 1) - dt.timedelta(days=1)
    return d - dt.timedelta(days=(d.weekday() + 1) % 7)

def season_of(d):
    """IATA timetable season: S2026 = last Sun Mar 2026 .. day before last Sun Oct; W2026 = winter 2026/27."""
    y = d.year
    if d >= last_sunday(y, 10): return f"W{y}"
    if d >= last_sunday(y, 3): return f"S{y}"
    return f"W{y-1}"

def season_end(code):
    y = int(code[1:])
    return last_sunday(y, 10) if code[0] == "S" else last_sunday(y + 1, 3)

def offset_min(airport, day):
    tz = ZoneInfo(AIRPORTS[airport][3])
    return int(dt.datetime.combine(day, dt.time(12, 0), tz).utcoffset().total_seconds() // 60)

def regime(t, monday):
    """Season + clock offsets at both ends, taken mid-week. Same regime = same local timetable."""
    mid = monday + dt.timedelta(days=2)
    o, d = t["o"], t["d"]
    return f"{season_of(mid)}_{offset_min(o, mid)}_{offset_min(d, mid)}"

def task_key(t, monday):
    r = regime(t, monday)
    if t["kind"] == "via": return f"via-{t['v']['airline']}{t['v']['number']}-{r}"
    return f"{t['o']}-{t['d']}-{r}"

def cached_rows(t, monday, force, info=None):
    """Rows for a task if we already have them for this season and clock regime
    (or know the pair has no flights this season); else None."""
    mid = monday + dt.timedelta(days=2)
    if t["kind"] == "pair":
        p = db.collection("pairs").document(f"{t['o']}-{t['d']}").get().to_dict() or {}
        if p.get("empty") and p.get("season") == season_of(mid):
            return []
    if not force:
        w = db.collection("weeks").document(task_key(t, monday)).get().to_dict()
        if w:
            if info is not None and w.get("week"): info.append(w["week"])
            return w["rows"]
    return None

def finish_task(t, monday, legs):
    if t["kind"] == "via":
        rows = join_via(legs, t["v"], monday)
    else:
        rows = summarise(legs)
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    mid = monday + dt.timedelta(days=2)
    db.collection("weeks").document(task_key(t, monday)).set({"rows": rows, "fetched": now, "week": monday.isoformat()})
    if t["kind"] == "pair":
        db.collection("pairs").document(f"{t['o']}-{t['d']}").set({"empty": not rows, "checked": now, "season": season_of(mid)})
    return rows


# ---------------- free web lane (v2.1) ----------------
# A Google Sheet shared with this service's account. Tab "Requests": routes waiting to be looked up.
# Tab "Timetable": one row per flight per airport pair, written by a scheduled Claude task from
# airline/route websites. Flight "NONE" = checked, no direct flights on that pair.
SHEETS = "https://sheets.googleapis.com/v4/spreadsheets"
_sheet_cache = {"t": 0, "rows": None}
_authed = None

def _session():
    global _authed
    if _authed is None:
        import google.auth
        from google.auth.transport.requests import AuthorizedSession
        creds, _ = google.auth.default(scopes=["https://www.googleapis.com/auth/spreadsheets"])
        _authed = AuthorizedSession(creds)
    return _authed

def norm_days(x):
    """'1234567', '1-3-5-7', '1 3 5 7', '135' -> 7-character '1 3 5 7' style."""
    got = {int(c) for c in str(x or "") if c in "1234567"}
    return "".join(str(i) if i in got else " " for i in range(1, 8))

def norm_time(x):
    t = "".join(c for c in str(x or "") if c.isdigit())
    return t.zfill(4)[-4:] if t else ""

def web_rows_all():
    """All Timetable rows, cached for 2 minutes."""
    if not WEB_SHEET_ID: return []
    if _sheet_cache["rows"] is not None and time.time() - _sheet_cache["t"] < 120:
        return _sheet_cache["rows"]
    r = _session().get(f"{SHEETS}/{WEB_SHEET_ID}/values/Timetable!A2:L5000", timeout=20)
    r.raise_for_status()
    rows = []
    for v in r.json().get("values", []):
        v = (v + [""] * 12)[:12]
        o, d = v[0].strip().upper(), v[1].strip().upper()
        if not o or not d: continue
        rows.append({"o": o, "d": d, "code": v[2].strip().upper(), "flight": v[3].strip().upper().replace(" ", ""),
                     "dep": norm_time(v[4]), "arr": norm_time(v[5]), "off": v[6].strip(), "days": norm_days(v[7]),
                     "ac": v[8].strip().upper(), "source": v[9].strip(), "checked": v[10].strip(), "notes": v[11].strip()})
    _sheet_cache.update(t=time.time(), rows=rows)
    return rows

def web_fresh(row):
    try: return (dt.date.today() - dt.date.fromisoformat(row["checked"][:10])).days <= WEB_MAX_AGE_DAYS
    except Exception: return False

def web_pair(o, d):
    """(covered, rows, checked) for one airport pair from the sheet."""
    got = [x for x in web_rows_all() if x["o"] == o and x["d"] == d and web_fresh(x)]
    if not got: return False, [], None
    rows = []
    for x in got:
        if x["flight"] in ("NONE", "") or not x["dep"]: continue
        code = x["code"] or x["flight"][:2]
        num = x["flight"][2:] if x["flight"].startswith(code) else x["flight"]
        st = STAFF.get(code, {"s": "unknown", "biz": False, "fare": "", "notes": ["Not in the staff travel matrix"]})
        try: off = int(x["off"] or 0)
        except ValueError: off = 0
        if not x["off"] and x["arr"] and x["arr"] < x["dep"]: off = 1
        rows.append({"airline": AIRLINES.get(code, code), "code": code,
                     "flight": f"{code} {num}" if any(ch.isdigit() for ch in code) else f"{code}{num}",
                     "from": o, "dep": x["dep"], "to": d, "arr": x["arr"], "arrOffset": off,
                     "days": x["days"], "aircraft": x["ac"], "via": None, "staff": st, "web": True})
    return True, rows, min(x["checked"][:10] for x in got)

def web_says_none(o, d):
    """True if the web sheet says this pair has no direct flights (so a FlightAware day check can skip it)."""
    try:
        cov, rows, _ = web_pair(o, d)
        return cov and not rows
    except Exception:
        return False

def web_request(fcode, tcode, fa, ta, missing, note=""):
    """Add the route to the Requests tab unless it's already waiting."""
    if not WEB_SHEET_ID: return False
    key = f"{fcode}-{tcode}"
    r = _session().get(f"{SHEETS}/{WEB_SHEET_ID}/values/Requests!A2:E1000", timeout=20)
    r.raise_for_status()
    for v in r.json().get("values", []):
        v = (v + [""] * 5)[:5]
        if v[0].strip().upper() == key and v[4].strip().lower() in ("", "pending"):
            return True
    now = dt.datetime.now(ZoneInfo("Australia/Sydney")).strftime("%Y-%m-%d %H%M")
    body = {"values": [[key, " ".join(fa), " ".join(ta), now, "pending",
                        (note + " " if note else "") + "Pairs still needed: " + " ".join(missing)]]}
    _session().post(f"{SHEETS}/{WEB_SHEET_ID}/values/Requests!A:F:append",
                    params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}, json=body, timeout=20).raise_for_status()
    fire_checker(key)
    return True

def fire_checker(key):
    """Start the 'Flights web lane checker' Claude task now instead of waiting for its schedule (v2.3).
    At most once every 10 minutes; one run handles every pending request."""
    if not (CHECKER_URL and CHECKER_TOKEN): return False
    if time.time() - _last_fire["t"] < 600: return True
    try:
        r = requests.post(CHECKER_URL, timeout=20, json={"text": f"The app has just requested {key}. Do the pending requests now."},
                          headers={"Authorization": f"Bearer {CHECKER_TOKEN}", "anthropic-version": "2023-06-01",
                                   "anthropic-beta": "experimental-cc-routine-2026-04-01", "Content-Type": "application/json"})
        if r.status_code < 300:
            _last_fire["t"] = time.time(); return True
        print("checker fire failed", r.status_code, r.text[:300])
    except Exception as e:
        print("checker fire error", e)
    return False

def day_doc(o, d, day):
    return db.collection("days").document(f"{o}-{d}-{day.isoformat()}")

def merge_days(rows, o, d, monday):
    """Swap in any FlightAware single-day checks for this pair and week (v2.1)."""
    for k in range(7):
        day = monday + dt.timedelta(days=k)
        doc = day_doc(o, d, day).get().to_dict()
        if not doc: continue
        i = day.weekday()
        kept = []
        for r in rows:
            nd = r["days"][:i] + " " + r["days"][i + 1:]
            if nd.strip(): kept.append({**r, "days": nd})
        rows = kept + [{**r, "faDay": day.isoformat()} for r in doc["rows"]]
    return rows

def web_result(fcode, tcode, fa, ta, monday, tasks, recheck=False):
    """Build a search result for free: FlightAware weeks already saved, else the web sheet."""
    out, ret, weeks, checked, missing = [], [], [], [], []
    try:
        for t in tasks:
            if t["kind"] != "pair": continue
            rows = cached_rows(t, monday, False, weeks)
            if rows is None:
                cov, rows, chk = web_pair(t["o"], t["d"])
                if cov:
                    if chk: checked.append(chk)
                else:
                    missing.append(f"{t['o']}-{t['d']}")
                rows = merge_days(rows, t["o"], t["d"], monday)
            (out if t["dir"] == "out" else ret).extend(rows)
        queued = False
        if missing or recheck:
            queued = web_request(fcode, tcode, fa, ta, missing, "Recheck requested." if recheck else "")
        sheet_ok = bool(WEB_SHEET_ID)
    except Exception as e:
        raise RuntimeError(f"web timetable sheet: {e}")
    mid = monday + dt.timedelta(days=2)
    out.sort(key=lambda r: (r["dep"], r["airline"])); ret.sort(key=lambda r: (r["dep"], r["airline"]))
    pairs = [t for t in tasks if t["kind"] == "pair"]
    fresh_pairs = sum(1 for t in pairs if cached_rows(t, monday, False) is None)
    day_pairs = sum(1 for t in pairs if cached_rows(t, monday, False) is None and not web_says_none(t["o"], t["d"]))
    return {
        "ok": True, "done": True, "source": "web",
        "from": {"code": fcode, "airports": fa, "label": place_label(fcode, fa)},
        "to": {"code": tcode, "airports": ta, "label": place_label(tcode, ta)},
        "week": monday.isoformat(),
        "fetched": dt.datetime.now(ZoneInfo("Australia/Sydney")).strftime("%Y-%m-%d %H%M"),
        "out": out, "ret": ret, "stats": {"asked": 0, "cached": len(pairs) - fresh_pairs}, "spend": spend_get(),
        "asOf": min(weeks) if weeks else monday.isoformat(),
        "seasonEnd": season_end(season_of(mid)).isoformat(),
        "web": {"checked": min(checked) if checked else None, "missing": len(missing), "queued": queued,
                "sheet": sheet_ok, "onDemand": bool(CHECKER_URL and CHECKER_TOKEN), "faDayUsd": round(day_pairs * PRICE_PER_SET, 2),
                "faWeekUsd": round(fresh_pairs * PRICE_PER_SET * 1.3, 2), "freshPairs": fresh_pairs},
    }

def step_search(frm, to, date, force=False, budget_s=22, confirmed=False, use_fa=None, day_only=False):
    """Do up to budget_s seconds of work on a search. Returns (done, payload).
    use_fa: None = decide (small searches FlightAware, big ones the free web lane); True = FlightAware.
    day_only: with use_fa, ask FlightAware for the chosen date only (v2.1)."""
    fcode, fa = expand(frm)
    tcode, ta = expand(to)
    if not fa: raise ValueError(f"Don't know '{frm}' — use an airport or city code like LHR or LON")
    if not ta: raise ValueError(f"Don't know '{to}' — use an airport or city code like JFK or NYC")
    monday = week_monday(date)
    if use_fa is None:
        tasks0 = make_tasks(fa, ta)
        fresh0 = sum(1 for t in tasks0 if cached_rows(t, monday, force) is None)
        if fresh0 > WEB_OVER:
            return True, web_result(fcode, tcode, fa, ta, monday, tasks0, recheck=force)
    if day_only:
        return step_day(fcode, tcode, fa, ta, date, monday, budget_s, confirmed)
    jid = f"{fcode}-{tcode}-{monday.isoformat()}" + ("-r" if force else "")
    jref = db.collection("jobs").document(jid)
    job = jref.get().to_dict()
    if not job or (time.time() - job.get("started", 0)) > 3 * 3600:
        tasks = make_tasks(fa, ta)
        fresh = sum(1 for t in tasks if cached_rows(t, monday, force) is None)
        if fresh and not confirmed and (fresh > CONFIRM_OVER or use_fa):
            sp = spend_get()
            return False, {"ok": True, "done": False, "needConfirm": True, "fresh": fresh, "total": len(tasks),
                           "estimateUsd": round(fresh * PRICE_PER_SET * 1.3, 2), "spend": sp}
        job = {"tasks": tasks, "i": 0, "cursor": None, "legs": [], "started": time.time(), "asked": 0, "cached": 0}
    t0 = time.time(); wait = 0
    try:
        while job["i"] < len(job["tasks"]) and time.time() - t0 < budget_s:
            t = job["tasks"][job["i"]]
            if job["cursor"] is None and not job["legs"]:
                rows = cached_rows(t, monday, force)
                if rows is not None:
                    job["i"] += 1; job["cached"] += 1; continue
            if job["cursor"]:
                url, params = job["cursor"], None
            else:
                if t["kind"] == "via":
                    s, e = week_window(t["o"], monday, 8)
                    params = {"airline": t["v"]["airline"], "flight_number": t["v"]["number"]}
                else:
                    s, e = week_window(t["o"], monday, 7)
                    params = {"origin": t["o"], "destination": t["d"]}
                params.update({"include_codeshares": "false", "include_regional": "true", "max_pages": 1})
                url = f"{FA_BASE}/schedules/{utc_s(s)}/{utc_s(e)}"
            legs, nxt = fa_page(url, params)
            job["legs"].extend(slim(legs)); job["asked"] += 1
            if nxt:
                job["cursor"] = nxt
            else:
                finish_task(t, monday, job["legs"])
                job["i"] += 1; job["cursor"] = None; job["legs"] = []
    except RateWait as rw:
        wait = rw.secs
    if job["i"] < len(job["tasks"]):
        jref.set(job)
        return False, {"ok": True, "done": False, "progress": {"done": job["i"], "total": len(job["tasks"])},
                       "wait": max(2, wait), "spend": spend_get()}
    jref.delete()
    out, ret, weeks = [], [], []
    for t in job["tasks"]:
        rows = cached_rows(t, monday, False, weeks) or []
        (out if t["dir"] == "out" else ret).extend(rows)
    mid = monday + dt.timedelta(days=2)
    out.sort(key=lambda r: (r["dep"], r["airline"])); ret.sort(key=lambda r: (r["dep"], r["airline"]))
    return True, {
        "ok": True, "done": True,
        "from": {"code": fcode, "airports": fa, "label": place_label(fcode, fa)},
        "to": {"code": tcode, "airports": ta, "label": place_label(tcode, ta)},
        "week": monday.isoformat(),
        "fetched": dt.datetime.now(ZoneInfo("Australia/Sydney")).strftime("%Y-%m-%d %H%M"),
        "out": out, "ret": ret, "stats": {"asked": job["asked"], "cached": job["cached"]}, "spend": spend_get(),
        "asOf": min(weeks) if weeks else monday.isoformat(),
        "seasonEnd": season_end(season_of(mid)).isoformat(), "source": "flightaware",
    }

def step_day(fcode, tcode, fa, ta, day, monday, budget_s, confirmed):
    """FlightAware for one date only, both directions; saved per pair and date, then merged
    over the web timetable for that week (v2.1)."""
    tasks = [t for t in make_tasks(fa, ta) if t["kind"] == "pair"]
    jid = f"{fcode}-{tcode}-d{day.isoformat()}"
    jref = db.collection("jobs").document(jid)
    job = jref.get().to_dict()
    if not job or (time.time() - job.get("started", 0)) > 3 * 3600:
        todo = [t for t in tasks if not day_doc(t["o"], t["d"], day).get().exists
                and cached_rows(t, monday, False) is None and not web_says_none(t["o"], t["d"])]
        if todo and not confirmed:
            return False, {"ok": True, "done": False, "needConfirm": True, "fresh": len(todo), "total": len(tasks),
                           "estimateUsd": round(len(todo) * PRICE_PER_SET, 2), "spend": spend_get(), "dayOnly": True}
        job = {"todo": todo, "i": 0, "started": time.time(), "asked": 0}
    t0 = time.time(); wait = 0
    try:
        while job["i"] < len(job["todo"]) and time.time() - t0 < budget_s:
            t = job["todo"][job["i"]]
            tz = ZoneInfo(AIRPORTS[t["o"]][3])
            s = dt.datetime.combine(day, dt.time(0, 0), tz).astimezone(dt.timezone.utc)
            url = f"{FA_BASE}/schedules/{utc_s(s)}/{utc_s(s + dt.timedelta(days=1))}"
            params = {"origin": t["o"], "destination": t["d"], "include_codeshares": "false",
                      "include_regional": "true", "max_pages": 1}
            legs, _ = fa_page(url, params)      # one day rarely fills more than one page of 15
            job["asked"] += 1
            day_doc(t["o"], t["d"], day).set({"rows": summarise(slim(legs)),
                                              "fetched": dt.datetime.now(dt.timezone.utc).isoformat()})
            job["i"] += 1
    except RateWait as rw:
        wait = rw.secs
    if job["i"] < len(job["todo"]):
        jref.set(job)
        return False, {"ok": True, "done": False, "progress": {"done": job["i"], "total": len(job["todo"])},
                       "wait": max(2, wait), "spend": spend_get()}
    jref.delete()
    res = web_result(fcode, tcode, fa, ta, monday, make_tasks(fa, ta))
    res["stats"]["asked"] = job["asked"]; res["dayChecked"] = day.isoformat()
    return True, res


_allow_cache = {}

def allowed(email):
    """Casual check: is this email ticked for the 'flights' card in the pdct308 Access sheet?"""
    if not email: return False
    hit = _allow_cache.get(email)
    if hit and hit[1] > dt.datetime.now().timestamp(): return hit[0]
    ok = _allowed(email)
    _allow_cache[email] = (ok, dt.datetime.now().timestamp() + 300)
    return ok

def _allowed(email):
    try:
        r = requests.post(ACCESS_API, json={"email": email}, timeout=15,
                          headers={"Origin": "https://pdct308.com"})
        d = r.json()
        return bool(d.get("ok")) and (d.get("cards") == "*" or CARD_ID in (d.get("cards") or []))
    except Exception:
        return False

def need_access():
    email = (request.headers.get("X-User-Email") or "").strip().lower()
    if not allowed(email):
        return jsonify({"ok": False, "error": "This app is private. Ask Peter if you need access."}), 403
    return None

@app.get("/api/search")
def api_search():
    deny = need_access()
    if deny: return deny
    try:
        date = dt.date.fromisoformat(request.args.get("date") or dt.date.today().isoformat())
        done, res = step_search(request.args.get("from", ""), request.args.get("to", ""), date,
                                force=request.args.get("refresh") == "1",
                                confirmed=request.args.get("confirm") == "1",
                                use_fa=True if request.args.get("fa") == "1" else None,
                                day_only=request.args.get("fa") == "1" and request.args.get("day") == "1")
        return jsonify(res)
    except OverBudget as e:
        return jsonify({"ok": False, "error": str(e), "spend": spend_get()}), 402
    except ValueError as e:
        return jsonify({"ok": False, "error": str(e)}), 400
    except Exception as e:
        return jsonify({"ok": False, "error": f"Couldn't get the timetable: {e}"}), 502


@app.get("/api/spend")
def api_spend():
    deny = need_access()
    if deny: return deny
    return jsonify({"ok": True, **spend_get()})

@app.get("/api/check")
def api_check():
    deny = need_access()
    if deny: return deny
    return jsonify({"ok": True})

# ---------------- My routes kept on the server (v2.2) ----------------
# Each device still keeps its own copy for offline use; this copy makes the list follow Peter
# to every device and survive Safari clearing website data.
def _route_id(email, key):
    return (email + "|" + key).replace("/", "_")

@app.route("/api/routes", methods=["GET", "POST", "DELETE"])
def api_routes():
    deny = need_access()
    if deny: return deny
    email = (request.headers.get("X-User-Email") or "").strip().lower()
    col = db.collection("routes")
    if request.method == "POST":
        b = request.get_json(force=True) or {}
        key, data = str(b.get("key", ""))[:20], b.get("data")
        if not key or not isinstance(data, dict):
            return jsonify({"ok": False, "error": "nothing to save"}), 400
        col.document(_route_id(email, key)).set({"email": email, "key": key, "saved": b.get("saved") or data.get("fetched"),
                                                 "data": json.dumps(data, separators=(",", ":"))})
        return jsonify({"ok": True})
    if request.method == "DELETE":
        col.document(_route_id(email, str(request.args.get("key", ""))[:20])).delete()
        return jsonify({"ok": True})
    out = []
    for d in col.stream():
        r = d.to_dict() or {}
        if r.get("email") != email: continue
        try: out.append({"key": r["key"], "saved": r.get("saved"), "data": json.loads(r["data"])})
        except Exception: pass
    return jsonify({"ok": True, "routes": out})

@app.route("/api/watch", methods=["GET", "POST"])
def api_watch():
    deny = need_access()
    if deny: return deny
    if request.method == "POST":
        b = request.get_json(force=True) or {}
        fcode, _ = expand(b.get("from", "")); tcode, _ = expand(b.get("to", ""))
        ref = db.collection("watch").document(f"{fcode}-{tcode}")
        if b.get("on"):
            if not ref.get().exists:
                ref.set({"from": fcode, "to": tcode, "added": dt.date.today().isoformat(), "snapshot": None, "changes": []})
        else:
            ref.delete()
    items = [d.to_dict() for d in db.collection("watch").stream()]
    for i in items: i.pop("snapshot", None)
    return jsonify({"ok": True, "watch": items})

def full_search(frm, to, date, force):
    """Used by the fortnightly watch: keep stepping (waiting out the rate limit) until done."""
    for _ in range(400):
        done, res = step_search(frm, to, date, force=force, budget_s=60, confirmed=True)
        if done: return res
        time.sleep(min(res.get("wait", 5), 30))
    raise RuntimeError("took too long")


@app.route("/api/prefill", methods=["GET", "POST"])
def api_prefill():
    deny = need_access()
    if deny: return deny
    if request.method == "POST":
        b = request.get_json(force=True) or {}
        fcode, _ = expand(b.get("from", "")); tcode, _ = expand(b.get("to", ""))
        ref = db.collection("prefill").document(f"{fcode}-{tcode}")
        if b.get("on"):
            if not ref.get().exists:
                ref.set({"from": fcode, "to": tcode, "added": dt.date.today().isoformat()})
        else:
            ref.delete()
    return jsonify({"ok": True, "prefill": [d.to_dict() for d in db.collection("prefill").stream()]})

@app.post("/api/prefill-run")
def api_prefill_run():
    """Weekly: make sure each pre-fill route has a timetable for this week and the next 4.
    Costs nothing unless a season or clock change means a fresh fetch is needed."""
    if not WATCH_TOKEN or request.headers.get("X-Watch-Token") != WATCH_TOKEN:
        return jsonify({"ok": False}), 403
    done = []
    for doc in db.collection("prefill").stream():
        w = doc.to_dict()
        for k in range(5):
            day = dt.date.today() + dt.timedelta(days=7 * k)
            try:
                res = full_search(w["from"], w["to"], day, False)
                if res["stats"]["asked"]: done.append(f"{doc.id} week {res['week']}: fetched {res['stats']['asked']} pages")
            except Exception as e:
                done.append(f"{doc.id}: {e}"); break
        doc.reference.set({"checked": dt.date.today().isoformat()}, merge=True)
    return jsonify({"ok": True, "done": done or ["nothing needed fetching"]})

def snapshot(res):
    snap = {}
    for dirn in ("out", "ret"):
        for r in res[dirn]:
            snap[f"{dirn}|{r['flight']}|{r['from']}-{r['to']}"] = f"{r['dep']}|{r['arr']}|{r['days']}"
    return snap

@app.post("/api/watch-run")
def api_watch_run():
    if not WATCH_TOKEN or request.headers.get("X-Watch-Token") != WATCH_TOKEN:
        return jsonify({"ok": False}), 403
    target = dt.date.today() + dt.timedelta(days=14)
    done = []
    for doc in db.collection("watch").stream():
        w = doc.to_dict()
        try:
            res = full_search(w["from"], w["to"], target, True)
        except Exception as e:
            done.append(f"{doc.id}: {e}"); continue
        if res.get("source") == "web":       # big route: no automatic FlightAware spend (v2.1)
            done.append(f"{doc.id}: web lane route - not watched automatically"); continue
        new = snapshot(res); old = w.get("snapshot") or {}
        changes = []
        if old:
            for k, v in new.items():
                dirn, fl, pair = k.split("|")
                if k not in old: changes.append({"kind": "New", "text": f"{fl} {pair} now runs ({v.split('|')[2].strip() or '—'})"})
                elif old[k] != v:
                    od, oa, odays = old[k].split("|"); nd, na, ndays = v.split("|")
                    if od != nd or oa != na: changes.append({"kind": "Changed", "text": f"{fl} {pair} retimed {od}→{nd}"})
                    if odays != ndays: changes.append({"kind": "Changed", "text": f"{fl} {pair} days {odays.replace(' ','·')} → {ndays.replace(' ','·')}"})
            for k in old:
                if k not in new:
                    dirn, fl, pair = k.split("|"); changes.append({"kind": "Dropped", "text": f"{fl} {pair} not in the timetable"})
        stamp = dt.date.today().isoformat()
        for c in changes: c["seen"] = stamp; c["week"] = res["week"]
        doc.reference.set({"snapshot": new, "checked": stamp,
                           "changes": (changes + (w.get("changes") or []))[:30]}, merge=True)
        done.append(f"{doc.id}: {len(changes)} changes")
    return jsonify({"ok": True, "done": done})

# ---------------- static app ----------------
@app.get("/")
def index():
    return send_from_directory(os.path.join(HERE, "static"), "index.html")

@app.get("/airlines")
@app.get("/airlines/")
def airlines_page():                 # v2.7: the Airlines tab (formerly the Other Airlines app)
    if not request.path.endswith("/"):
        from flask import redirect
        return redirect("/airlines/", 301)
    return send_from_directory(os.path.join(HERE, "static", "airlines"), "index.html")

@app.get("/<path:p>")
def static_files(p):
    resp = send_from_directory(os.path.join(HERE, "static"), p)
    if p == "sw.js": resp.headers["Cache-Control"] = "no-cache"
    return resp

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 8080)), debug=True)
