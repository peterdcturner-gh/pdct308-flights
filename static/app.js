/* Flights between two airports — pdct308.com/flights  v1.0
   Phone: search, By Departure Time (earliest first), By airline, details, Plan B chain, My routes.
   iPad / PC (900px+): table, week-at-a-glance grid, selected flight, change watch.
   Every search is saved on the device and works offline. */
(function () {
  "use strict";
  var VERSION = "2.7";
  var $ = function (id) { return document.getElementById(id); };
  var DAYN = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
  var S = {                      // app state
    data: null, dir: "out", mode: "best", filter: "staff", day: 0,
    screen: "list", airline: null, flight: null, sel: null, watch: [],
    wStaff: false, wBiz: false
  };

  // ---------- storage ----------
  function store(k, v) { try { localStorage.setItem("flights." + k, JSON.stringify(v)); } catch (e) {} }
  function fetchStore(k, d) { try { var v = localStorage.getItem("flights." + k); return v ? JSON.parse(v) : d; } catch (e) { return d; } }
  function routes() { return fetchStore("routes", {}); }
  function saveRoute(d) {
    var k = d.from.code + "-" + d.to.code, r = routes(); r[k] = { data: d, saved: d.fetched }; store("routes", r);
    // v2.2: keep a copy on the server too, so the list follows you to every device
    api("/api/routes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: k, saved: d.fetched, data: d }) }).catch(function () {});
  }
  function syncRoutes() {         // v2.2: merge the server's saved routes into this device's copy (newest wins)
    if (!fetchStore("email", "")) return;
    api("/api/routes").then(function (j) {
      if (!j.ok) return;
      var r = routes(), changed = false;
      (j.routes || []).forEach(function (x) {
        if (!r[x.key] || String(r[x.key].saved || "") < String(x.saved || "")) { r[x.key] = { data: x.data, saved: x.saved }; changed = true; }
      });
      Object.keys(r).forEach(function (k) {          // routes saved here before v2.2: send them up once
        if (!(j.routes || []).some(function (x) { return x.key === k; }))
          api("/api/routes", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ key: k, saved: r[k].saved, data: r[k].data }) }).catch(function () {});
      });
      if (changed) { store("routes", r); if (!S.data) { var l = fetchStore("last", null); if (l && r[l]) showSaved(r[l].data); else render(); } else render(); }
    }).catch(function () {});
  }

  // ---------- helpers ----------
  function esc(s) { return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) { return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]; }); }
  function arrT(f) { if (!f.arr) return "—"; return f.arr + (f.arrOffset > 0 ? "+" + f.arrOffset : f.arrOffset < 0 ? String(f.arrOffset) : ""); }
  function staffPill(f) {
    var s = f.staff.s;
    if (s === "own") return '<span class="pill p-own">Own airline</span>';
    if (s === "yes") return '<span class="pill p-yes">Staff travel</span>';
    if (s === "no") return '<span class="pill p-no">No staff travel</span>';
    return '<span class="pill p-unk">Not in matrix</span>';
  }
  function srcPill(f) {
    if (f.faDay) return '<span class="pill p-fa">FlightAware ✓</span>';
    if (f.web) return '<span class="pill p-web">Web</span>';
    return "";
  }
  function webBanner() {
    var d = S.data; if (!d || d.source !== "web" || !d.web) return "";
    var w = d.web, h = '<div class="webnote"><b>Free timetable</b> from airline and route websites' +
      (w.checked ? ", checked " + esc(w.checked) : "") + ". Days are a typical week and some arrival times are missing. Flights marked FlightAware ✓ are confirmed.";
    if (!w.sheet) h += " <b>The web timetable isn't set up yet.</b>";
    else if (w.missing) h += " <b>" + w.missing + " airport pair" + (w.missing > 1 ? "s" : "") + " not looked up yet</b>" + (w.queued ? (w.onDemand ? " — being looked up now. Usually ready in 10–20 minutes: tap Refresh or search again." : " — queued, checked about three times a day. Come back later.") : ".");
    if (w.queued && !w.onDemand) h += '<div class="fabtns"><a class="btn2 lookup" href="https://claude.ai/scheduled-task/trig_01GHqKn5ZYnQeMM2BBSuEit1" target="_blank" rel="noopener">Look it up now ›</a>' +
      '<span class="small">Opens the checker in Claude: tap <b>Run now</b>, then search again in 10–20 minutes.</span></div>';
    if (w.freshPairs) h += '<div class="fabtns"><button class="btn2" id="faDay">Confirm ' + esc(dayName()) + ' with FlightAware (≈US$' + w.faDayUsd.toFixed(2) + ')</button>' +
      '<button class="btn2" id="faWeek">Whole week with FlightAware (≈US$' + w.faWeekUsd.toFixed(2) + ')</button></div>';
    return h + "</div>";
  }
  function dayName() { var v = $("date").value; if (!v) return "this day"; var d = new Date(v + "T00:00:00"); return DAYN[(d.getDay() + 6) % 7] + " " + d.getDate() + " " + d.toLocaleString("en-GB", { month: "short" }); }
  function bizPill(f) {
    if (f.staff.s !== "own" && f.staff.s !== "yes") return "";
    if (f.staff.biz) return '<span class="pill p-biz">Business' + (f.staff.fare ? " · " + esc(f.staff.fare) : "") + "</span>";
    return '<span class="pill p-eco">Economy only</span>';
  }
  function outlook(f) {
    if (!f.staff.biz || (f.staff.s !== "own" && f.staff.s !== "yes")) return 0;
    var seats = f.bizSeats || 0;
    if (f.staff.s === "own") return seats === 0 ? 2 : seats >= 40 ? 3 : seats >= 20 ? 2 : 1;
    return seats >= 40 ? 2 : 1;
  }
  function gauge(n) {
    if (!n) return "";
    var lbl = { 3: "Good", 2: "Fair", 1: "Tight" }[n], h = "";
    for (var i = 0; i < 3; i++) h += '<i class="' + (i < n ? "f" : "") + '" style="height:' + (8 + i * 5) + 'px"></i>';
    return '<span class="gauge" role="img" aria-label="Standby outlook ' + lbl + '">' + h + " " + lbl + "</span>";
  }
  function list() { return S.data ? S.data[S.dir] : []; }
  function runsOn(f, d) { return f.days.charAt(d) !== " "; }
  function passes(f, mode) {
    var st = f.staff.s === "own" || f.staff.s === "yes";
    if (mode === "biz") return st && f.staff.biz;
    if (mode === "staff") return st;
    return true;
  }
  function dirLabel(d) {
    if (!S.data) return "";
    var a = S.data.from.code, b = S.data.to.code;
    return d === "out" ? a + " → " + b : b + " → " + a;
  }
  function weekLabel() {
    if (!S.data) return "";
    var d = new Date(S.data.week + "T00:00:00");
    return "Mon " + d.getDate() + " " + d.toLocaleString("en-GB", { month: "short" }) + " " + d.getFullYear();
  }
  function msg(text, ok) { var m = $("msg"); if (!text) { m.hidden = true; return; } m.textContent = text; m.className = "msg" + (ok ? " ok" : ""); m.hidden = false; }

  // ---------- network ----------
  function api(path, opts) {
    opts = opts || {};
    opts.headers = Object.assign({ "X-User-Email": fetchStore("email", "") }, opts.headers || {});
    return fetch(path, opts).then(function (r) { return r.json().then(function (j) { j._status = r.status; return j; }); });
  }
  function ensureEmail() {
    return new Promise(function (resolve) {
      if (fetchStore("email", "")) return resolve();
      var dlg = $("signin");
      $("signinForm").onsubmit = function () { store("email", $("email").value.trim().toLowerCase()); resolve(); setTimeout(syncRoutes, 500); };
      dlg.showModal();
    });
  }

  var searchRun = 0;
  function doSearch(refresh, confirmed, fa) {   // fa: undefined (app decides), "week" or "day"
    var f = $("from").value.trim().toUpperCase(), t = $("to").value.trim().toUpperCase(), d = $("date").value;
    if (f.length !== 3 || t.length !== 3) { msg("Enter a three-letter airport or city code in both boxes."); return; }
    var saved = findSaved(f, t), run = ++searchRun;
    ensureEmail().then(function () {
      $("go").disabled = true;
      msg("Getting the timetable…", true);
      var step = function () {
        if (run !== searchRun) return;                       // a newer search replaced this one
        api("/api/search?from=" + f + "&to=" + t + "&date=" + d + (refresh ? "&refresh=1" : "") + (confirmed ? "&confirm=1" : "") + (fa ? "&fa=1" + (fa === "day" ? "&day=1" : "") : ""))
          .then(function (j) {
            if (run !== searchRun) return;
            if (j._status === 403) { $("go").disabled = false; store("email", ""); msg(j.error); return; }
            if (!j.ok) {
              $("go").disabled = false;
              msg(j.error + (saved ? " Showing your saved copy." : ""));
              if (saved) show(saved.data);
              return;
            }
            if (j.needConfirm) {
              $("go").disabled = false;
              var left = (j.spend.capUsd - j.spend.usd).toFixed(2);
              if (confirm((j.dayOnly ? "Checking " + dayName() + " needs " : "This search needs ") + j.fresh + " airport pair" + (j.fresh > 1 ? "s" : "") + " from FlightAware — about US$" + j.estimateUsd.toFixed(2) +
                          " of the monthly allowance (US$" + left + " left this month). Go ahead?")) { msg(""); doSearch(refresh, true, fa); }
              else msg("Search cancelled — nothing was spent.");
              return;
            }
            if (!j.done) {
              var p = j.progress || { done: 0, total: 0 };
              msg("Fetching the timetable… " + p.done + " of " + p.total + " airport pairs checked. FlightAware allows 10 pages a minute, so a first search can take a few minutes — later ones use saved data. You can leave this screen open.", true);
              setTimeout(step, Math.max(2, j.wait || 2) * 1000);
              return;
            }
            $("go").disabled = false; msg(""); saveRoute(j); show(j);
          })
          .catch(function () {
            $("go").disabled = false;
            if (saved) { msg("Offline — showing your saved copy from " + saved.saved + "."); show(saved.data); }
            else msg("Offline and this route isn't saved yet.");
          });
      };
      step();
    });
  }
  function findSaved(f, t) {
    var r = routes();
    for (var k in r) { var d = r[k].data; if ((d.from.code === f || d.from.airports.indexOf(f) >= 0) && (d.to.code === t || d.to.airports.indexOf(t) >= 0)) return r[k]; }
    return null;
  }

  function showSaved(d) {          // v2.6: a saved copy still waiting on the web lane is re-checked (free) when online
    show(d);
    if (navigator.onLine && d && d.source === "web" && d.web && d.web.missing > 0) setTimeout(function () { doSearch(); }, 300);
  }
  function show(d) {
    S.data = d; S.screen = "list"; S.sel = null;
    var pick = $("date").value ? new Date($("date").value + "T00:00:00") : new Date();
    S.day = (pick.getDay() + 6) % 7;
    $("from").value = d.from.code; $("to").value = d.to.code;
    render();
  }

  // ---------- phone screens ----------
  function phoneList() {
    var h = '<div class="tabs"><button data-dir="out" class="' + (S.dir === "out" ? "on" : "") + '">Outbound ' + esc(dirLabel("out")) + '</button>' +
      '<button data-dir="ret" class="' + (S.dir === "ret" ? "on" : "") + '">Return ' + esc(dirLabel("ret")) + "</button></div>";
    h += '<div class="seg"><button data-mode="best" class="' + (S.mode === "best" ? "on" : "") + '">By Departure Time</button>' +
      '<button data-mode="airline" class="' + (S.mode === "airline" ? "on" : "") + '">By airline</button></div>';
    var fl = list();
    if (S.mode === "best") {
      h += '<div class="days">' + DAYN.map(function (n, i) { return '<button data-day="' + i + '" class="' + (S.day === i ? "on" : "") + '">' + n + "</button>"; }).join("") + "</div>";
      h += '<div class="seg">' + [["staff", "Any staff travel"], ["biz", "Business"], ["all", "All flights"]].map(function (m) {
        return '<button data-filter="' + m[0] + '" class="' + (S.filter === m[0] ? "on" : "") + '">' + m[1] + "</button>"; }).join("") + "</div>";
      var day = fl.filter(function (f) { return runsOn(f, S.day) && passes(f, S.filter); });
      day.sort(function (a, b) { return a.dep.localeCompare(b.dep) || a.airline.localeCompare(b.airline) || a.flight.localeCompare(b.flight); });   // departure time at origin, earliest first
      h += '<div class="sub">' + DAYN[S.day] + " · " + day.length + " flight" + (day.length === 1 ? "" : "s") + ", earliest first. Check loads in myIDTravel.</div>";
      if (!day.length) h += '<div class="empty">Nothing matching on ' + DAYN[S.day] + ". Try another day or filter.</div>";
      h += '<div class="list">' + day.map(function (f, i) {
        return '<button class="item" data-flight="' + idx(f) + '"><span class="rank">' + (i + 1) + '</span><span class="main">' +
          '<span class="l1"><span class="nm">' + esc(f.airline) + " " + esc(f.flight) + "</span></span>" +
          '<span class="t">' + f.from + " " + f.dep + " → " + f.to + " " + arrT(f) + (f.via ? " via " + esc(f.via) : "") + "</span>" +
          '<span class="pills">' + staffPill(f) + bizPill(f) + srcPill(f) + (f.aircraft ? '<span class="small">' + esc(f.aircraft) + "</span>" : "") + "</span>" +
          '<span class="small">' + seatsCell(f) + "</span></span></button>";
      }).join("") + "</div>";
    } else {
      var groups = {}, order = [];
      fl.forEach(function (f) { if (!groups[f.airline]) { groups[f.airline] = []; order.push(f.airline); } groups[f.airline].push(f); });
      h += '<div class="sub">' + order.length + " airline" + (order.length === 1 ? "" : "s") + " · " + fl.length + " flights · week of " + weekLabel() + "</div>";
      if (!fl.length) h += '<div class="empty">No direct flights found this week.</div>';
      h += '<div class="list">' + order.map(function (a) {
        var g = groups[a];
        return '<button class="item" data-airline="' + esc(a) + '"><span class="main"><span class="l1"><span class="nm">' + esc(a) + '</span><span class="small">' + g.length + " flight" + (g.length > 1 ? "s" : "") + " ›</span></span>" +
          '<span class="t">' + g.map(function (f) { return f.dep; }).join("  ") + "</span>" +
          '<span class="pills">' + staffPill(g[0]) + bizPill(g[0]) + "</span></span></button>";
      }).join("") + "</div>";
    }
    h += webBanner();               // v2.5: at the foot, out of the way
    return h;
  }
  function idx(f) { return S.dir + ":" + list().indexOf(f); }
  function byIdx(k) { var p = k.split(":"); return S.data[p[0]][+p[1]]; }

  function flightCard(f) {
    return '<div class="card"><div class="dayrow"><h3>' + esc(f.airline) + " " + esc(f.flight) + "</h3><span>" + esc(f.aircraft) + "</span></div>" +
      '<div class="big"><span>' + f.from + " " + f.dep + '</span><span>→</span><span>' + f.to + " " + arrT(f) + "</span></div>" +
      (f.via ? '<div class="small">Stops at ' + esc(f.via) + " (same flight number)</div>" : "") +
      '<div class="dayrow"><span>Days <span class="dd">1234567</span></span><span class="dd">' + f.days + "</span></div>" +
      '<div class="pills">' + staffPill(f) + bizPill(f) + srcPill(f) + "</div>" +
      '<div class="small">' + seatsCell(f) + " (cabin sizes from the timetable, not availability)</div>" +
      '<button class="btn2" data-planb="' + idx(f) + '">If I\'m offloaded: Plan B ›</button></div>';
  }
  function rulesLink(f) {           // v2.7: jump to that airline on the Airlines tab
    return f.code ? '<a class="rules" href="airlines/#' + encodeURIComponent(f.code) + '">' + esc(f.airline) + ' listing rules on the Airlines tab ›</a>' : "";
  }
  function staffCard(f) {
    return '<div class="card"><div class="small" style="font-weight:700;text-transform:uppercase">Staff travel</div><ul>' +
      f.staff.notes.map(function (n) { return "<li>" + esc(n) + "</li>"; }).join("") + '</ul><div class="small">From your staff travel matrix (Jul 26) and Business list.</div>' + rulesLink(f) + '</div>';
  }
  function phoneAirline() {
    var fl = list().filter(function (f) { return f.airline === S.airline; });
    return fl.map(flightCard).join("") + (fl.length ? staffCard(fl[0]) : "");
  }
  function phoneFlight() { var f = S.flight; return flightCard(f) + staffCard(f); }
  function planB(f, d) {
    return list().filter(function (g) { return g !== f && runsOn(g, d) && g.dep > f.dep && (g.staff.s === "own" || g.staff.s === "yes"); })
      .sort(function (a, b) { return a.dep.localeCompare(b.dep); }).slice(0, 6);
  }
  function phonePlanB() {
    var f = S.flight, d = runsOn(f, S.day) ? S.day : f.days.search(/\d/);
    var chain = planB(f, d);
    var h = '<div class="sub">Listed on <b>' + esc(f.flight) + " " + f.dep + "</b> on " + DAYN[d] + ". Next staff-travel departures that day, any airport:</div><div class=\"chain\">";
    var all = [f].concat(chain);
    h += all.map(function (g, i) {
      var tag = i === 0 ? "Listed" : i === 1 ? "Plan B" : "Plan " + String.fromCharCode(65 + i);
      var note = i > 0 && g.from !== f.from ? '<div class="small">Different airport: ' + esc(g.from) + " — allow transfer time</div>" : "";
      return '<div class="c"><div class="dot"><b' + (i === 0 ? ' style="background:var(--navy)"' : "") + "></b>" + (i < all.length - 1 ? "<s></s>" : "") + "</div>" +
        '<div class="card"><div class="dayrow"><b>' + tag + "</b>" + bizPill(g) + '</div><div style="font-weight:700">' + esc(g.airline) + " " + esc(g.flight) + "</div>" +
        '<div class="t">' + g.from + " " + g.dep + " → " + g.to + " " + arrT(g) + "</div>" + note + "</div></div>";
    }).join("");
    if (!chain.length) h += '<div class="empty">No later staff-travel flights that day.</div>';
    return h + "</div>";
  }
  function phoneRoutes() {
    var r = routes(), keys = Object.keys(r).sort(), q = (S.routeFilter || "").toUpperCase();
    var h = '<div class="search" style="border-top:0"><span class="box"><input id="rf" placeholder="Filter routes" value="' + esc(S.routeFilter || "") + '" style="font:16px system-ui;text-transform:none">' +
      '<button type="button" class="x" id="rfx" aria-label="Clear filter">×</button></span></div>';
    var shown = keys.filter(function (k) { return !q || k.indexOf(q) >= 0; });
    if (!shown.length) h += '<div class="empty">No saved routes yet. Every search is saved here for offline use.</div>';
    h += shown.map(function (k) {
      var d = r[k].data, w = S.watch.some(function (x) { return x.from === d.from.code && x.to === d.to.code; }),
          pf = (S.prefill || []).some(function (x) { return x.from === d.from.code && x.to === d.to.code; });
      return '<div class="route"><button class="open" data-open="' + esc(k) + '"><div class="r">' + esc(d.from.code) + " ⇄ " + esc(d.to.code) + '</div><div class="small">' +
        d.out.length + " out · " + d.ret.length + " back · week of " + esc(d.week) + " · saved " + esc(r[k].saved) + "</div></button>" +
        '<label class="switch"><input type="checkbox" data-watch="' + esc(k) + '"' + (w ? " checked" : "") + "> Watch</label>" +
        '<label class="switch"><input type="checkbox" data-prefill="' + esc(k) + '"' + (pf ? " checked" : "") + "> Pre-fill</label>" +
        '<button class="del" data-del="' + esc(k) + '" aria-label="Delete saved route">×</button></div>';
    }).join("");
    h += changesHtml();
    return h;
  }
  function changesHtml() {
    var items = [];
    S.watch.forEach(function (w) { (w.changes || []).forEach(function (c) { items.push({ w: w, c: c }); }); });
    var h = '<div class="card"><h3>Change watch</h3><div class="small">Watched routes are re-checked fortnightly for the week two weeks ahead. Pre-fill routes are kept ready every week, so they open instantly.</div>';
    if (!S.watch.length) h += '<div class="small">Tick “Watch” on a saved route to start.</div>';
    h += items.slice(0, 15).map(function (x) {
      var k = x.c.kind === "New" ? "p-new" : "p-warn";
      return '<div><span class="pill ' + k + '">' + esc(x.c.kind) + "</span> " + esc(x.w.from + "–" + x.w.to) + ": " + esc(x.c.text) + ' <span class="small">(' + esc(x.c.seen) + ")</span></div>";
    }).join("");
    S.watch.forEach(function (w) { if (!(w.changes || []).length) h += '<div class="small">' + esc(w.from + "–" + w.to) + ": no changes" + (w.checked ? " (checked " + esc(w.checked) + ")" : " yet") + "</div>"; });
    return h + "</div>";
  }

  // ---------- iPad / PC ----------
  var AC_NAMES = {               // aircraft type code -> friendly name (common passenger types)
    A19N: "Airbus A319neo", A20N: "Airbus A320neo", A21N: "Airbus A321neo",
    A318: "Airbus A318", A319: "Airbus A319", A320: "Airbus A320", A321: "Airbus A321",
    A332: "Airbus A330-200", A333: "Airbus A330-300", A338: "Airbus A330-800neo", A339: "Airbus A330-900neo",
    A343: "Airbus A340-300", A346: "Airbus A340-600",
    A359: "Airbus A350-900", A35K: "Airbus A350-1000", A388: "Airbus A380-800",
    BCS1: "Airbus A220-100", BCS3: "Airbus A220-300",
    B712: "Boeing 717-200", B733: "Boeing 737-300", B734: "Boeing 737-400", B737: "Boeing 737-700", B738: "Boeing 737-800", B739: "Boeing 737-900",
    B37M: "Boeing 737 MAX 7", B38M: "Boeing 737 MAX 8", B39M: "Boeing 737 MAX 9", B3XM: "Boeing 737 MAX 10",
    B744: "Boeing 747-400", B748: "Boeing 747-8",
    B752: "Boeing 757-200", B753: "Boeing 757-300", B762: "Boeing 767-200", B763: "Boeing 767-300", B764: "Boeing 767-400",
    B772: "Boeing 777-200", B77L: "Boeing 777-200LR", B773: "Boeing 777-300", B77W: "Boeing 777-300ER",
    B778: "Boeing 777-8", B779: "Boeing 777-9",
    B788: "Boeing 787-8", B789: "Boeing 787-9", B78X: "Boeing 787-10",
    E170: "Embraer E170", E175: "Embraer E175", E190: "Embraer E190", E195: "Embraer E195",
    E290: "Embraer E190-E2", E295: "Embraer E195-E2",
    CRJ7: "Bombardier CRJ700", CRJ9: "Bombardier CRJ900", CRJX: "Bombardier CRJ1000",
    DH8C: "Dash 8-300", DH8D: "Dash 8-400",
    AT72: "ATR 72", AT75: "ATR 72-500", AT76: "ATR 72-600", AT45: "ATR 42-500", AT46: "ATR 42-600",
    SF34: "Saab 340", F100: "Fokker 100", F70: "Fokker 70"
  };
  function acName(code) { return AC_NAMES[code] || code || ""; }
  function seatsCell(f) {        // First / Business / Economy, e.g. "8 / 24 / 262"
    // "-" = FlightAware gave 0 or nothing (no such cabin); "?" = timetable saved before v1.5 (First/Economy never stored)
    if (f.web) return "Seats not known (web timetable)";
    var n = function (x) { return x === undefined ? "?" : (x ? x : "-"); };
    return n(f.firstSeats) + " / " + (f.bizSeats ? f.bizSeats : "-") + " / " + n(f.ecoSeats);
  }

  function wideView() {
    if (!S.data) return '<div class="wide"><div class="panel">Search for a route above, or open one from My routes.</div>' + '<div style="margin-top:14px">' + phoneRoutes() + "</div></div>";
    var fl = list().filter(function (f) { return (!S.wStaff || f.staff.s === "own" || f.staff.s === "yes") && (!S.wBiz || (f.staff.biz && f.staff.s !== "no" && f.staff.s !== "unknown")); });
    var h = '<div class="wide"><div class="filters"><div class="wtabs"><button data-dir="out" class="' + (S.dir === "out" ? "on" : "") + '">Outbound ' + esc(dirLabel("out")) + '</button>' +
      '<button data-dir="ret" class="' + (S.dir === "ret" ? "on" : "") + '">Return ' + esc(dirLabel("ret")) + "</button></div>" +
      '<label><input type="checkbox" id="wStaff"' + (S.wStaff ? " checked" : "") + "> Staff travel airlines only</label>" +
      '<label><input type="checkbox" id="wBiz"' + (S.wBiz ? " checked" : "") + "> Business available</label>" +
      '<span class="small">' + esc(S.data.from.airports.join(" · ")) + " ⇄ " + esc(S.data.to.airports.join(" · ")) + " · week of " + weekLabel() + "</span></div>";
    h += '<div class="grid2"><div class="left"><div class="panel tbl"><h3>' + esc(dirLabel(S.dir)) + " · " + fl.length + " flights</h3><table><thead><tr>" +
      ["Airline & flight", "From", "Dep", "To", "Arr", "Days  1234567", "Aircraft", "Seats F / J / Y", "Staff travel · Business"].map(function (x) { return "<th>" + x + "</th>"; }).join("") + "</tr></thead><tbody>";
    h += fl.map(function (f) {
      return '<tr data-sel="' + idx(f) + '" class="' + (S.sel === f ? "sel" : "") + '"><td style="white-space:normal"><b>' + esc(f.airline) + "</b> " + esc(f.flight) + (f.via ? " <span class=small>via " + esc(f.via) + "</span>" : "") + "</td><td>" + f.from + '</td><td class="t">' + f.dep + "</td><td>" + f.to + '</td><td class="t">' + arrT(f) + '</td><td class="dd">' + f.days + "</td><td>" + esc(acName(f.aircraft)) + '</td><td style="white-space:nowrap">' + seatsCell(f) + '</td><td><div class="pills">' + staffPill(f) + bizPill(f) + srcPill(f) + "</div></td></tr>";
    }).join("") + "</tbody></table>" + (fl.length ? "" : '<div class="empty">No flights match.</div>') + "</div>";
    // week grid
    var bands = ["00", "04", "06", "08", "10", "12", "14", "16", "18", "20", "22"], grid = {};
    fl.forEach(function (f) { var hh = +f.dep.slice(0, 2), b = 0; bands.forEach(function (x, i) { if (hh >= +x) b = i; });
      for (var d = 0; d < 7; d++) if (runsOn(f, d)) (grid[b + "-" + d] = grid[b + "-" + d] || []).push(f); });
    h += '<div class="panel"><h3>Week at a glance · departures by time of day</h3><div class="legend"><span><i class="c-own"></i>Own airline</span><span><i class="c-biz"></i>Staff travel, Business</span><span><i class="c-eco"></i>Staff travel, Economy only</span><span><i class="c-unk"></i>Not in matrix</span></div>' +
      '<table class="wk"><thead><tr><th style="width:56px"></th>' + DAYN.map(function (n) { return "<th>" + n + "</th>"; }).join("") + "</tr></thead><tbody>";
    bands.forEach(function (x, b) {
      var rowHas = false, cells = "";
      for (var d = 0; d < 7; d++) { var c = grid[b + "-" + d] || []; if (c.length) rowHas = true;
        cells += "<td>" + c.map(function (f) { var k = f.staff.s === "own" ? "c-own" : (f.staff.s === "yes" ? (f.staff.biz ? "c-biz" : "c-eco") : "c-unk");
          return '<button class="chip ' + k + '" data-sel="' + idx(f) + '">' + esc(f.flight) + " " + f.dep + "</button>"; }).join("") + "</td>"; }
      if (rowHas) h += '<tr><td class="t small">' + x + "00</td>" + cells + "</tr>";
    });
    h += "</tbody></table></div></div>";
    // side panel
    h += '<div class="side"><div class="panel"><h3>Selected flight</h3>';
    if (S.sel) {
      var f = S.sel, d = runsOn(f, S.day) ? S.day : f.days.search(/\d/), pb = planB(f, d);
      h += '<div style="font-weight:700;font-size:17px">' + esc(f.airline) + " " + esc(f.flight) + '</div><div class="t">' + f.from + " " + f.dep + " → " + f.to + " " + arrT(f) + "</div>" +
        '<div class="pills" style="margin:6px 0">' + staffPill(f) + bizPill(f) + srcPill(f) + "</div>" +
        '<div class="small">' + esc(f.aircraft) + "</div>" + '<div class="small">' + seatsCell(f) + "</div><ul class=small>" +
        f.staff.notes.map(function (n) { return "<li>" + esc(n) + "</li>"; }).join("") + "</ul>" + rulesLink(f) +
        '<h3 style="margin-top:10px">Plan B (' + DAYN[d] + ")</h3>" + (pb.length ? pb.map(function (g) {
          return '<div class="small"><b>' + esc(g.flight) + "</b> " + g.from + " " + g.dep + " → " + g.to + " " + arrT(g) + " " + (g.staff.biz ? "· Business" : "· Economy") + (g.from !== f.from ? " · other airport" : "") + "</div>"; }).join("") : '<div class="small">No later staff-travel flights that day.</div>');
    } else h += '<div class="small">Click a row or a block.</div>';
    h += "</div>" + changesHtml() + "</div></div>" + webBanner() + "</div>";   // v2.5: yellow box at the foot
    return h;
  }

  // ---------- render ----------
  function render() {
    var v = $("view"), back = $("back"), title = $("title");
    back.hidden = S.screen === "list"; $("search").hidden = S.screen !== "list" && S.screen !== "routes" ? true : false;
    if (S.screen === "routes") { $("search").hidden = true; title.textContent = "My routes"; v.innerHTML = '<div class="phone-and-wide">' + phoneRoutes() + "</div>"; footer(); return; }
    title.textContent = S.screen === "airline" ? S.airline : S.screen === "flight" ? S.flight.flight : S.screen === "planb" ? "Plan B chain" : "Flights";
    var phone = "";
    if (!S.data) phone = '<div class="empty">Enter two airports or cities and press Search.<br>Your saved routes work offline — see My routes.</div>';
    else if (S.screen === "list") phone = phoneList();
    else if (S.screen === "airline") phone = phoneAirline();
    else if (S.screen === "flight") phone = phoneFlight();
    else if (S.screen === "planb") phone = phonePlanB();
    v.innerHTML = '<div class="phone">' + phone + "</div>" + (S.screen === "list" ? wideView() : "");
    footer();
  }
  function footer() {
    var f = $("foot");
    f.innerHTML = "<span>" + (S.data ? "" : "Flights v" + VERSION) + "</span>" +
      (S.data ? '<button class="link" id="refresh" style="border:0;background:none;color:var(--blue);font-weight:700">Refresh</button>' : "");
  }

  // ---------- events ----------
  document.addEventListener("click", function (e) {
    var t = e.target.closest("button, tr[data-sel]"); if (!t) return;
    var ds = t.dataset;
    if (ds.clear) { var inp = $(ds.clear); inp.value = ""; inp.focus(); return; }
    if (ds.dir) { S.dir = ds.dir; S.sel = null; render(); return; }
    if (ds.mode) { S.mode = ds.mode; render(); return; }
    if (ds.day) { S.day = +ds.day; render(); return; }
    if (ds.filter) { S.filter = ds.filter; render(); return; }
    if (ds.airline) { S.airline = ds.airline; S.screen = "airline"; render(); scrollTo(0, 0); return; }
    if (ds.flight) { S.flight = byIdx(ds.flight); S.screen = "flight"; render(); scrollTo(0, 0); return; }
    if (ds.planb) { S.flight = byIdx(ds.planb); S.screen = "planb"; render(); scrollTo(0, 0); return; }
    if (ds.sel) { S.sel = byIdx(ds.sel); render(); return; }
    if (ds.open) { var r = routes()[ds.open]; if (r) { S.dir = "out"; showSaved(r.data); } return; }
    if (ds.del) { if (confirm("Delete the saved copy of " + ds.del + "?")) { var rr = routes(); delete rr[ds.del]; store("routes", rr); render(); api("/api/routes?key=" + encodeURIComponent(ds.del), { method: "DELETE" }).catch(function () {}); } return; }
    if (t.id === "rfx") { S.routeFilter = ""; render(); return; }
    if (t.id === "swap") { var a = $("from").value; $("from").value = $("to").value; $("to").value = a; return; }
    if (t.id === "back") { S.screen = S.screen === "planb" && S.prev ? S.prev : "list"; S.prev = null; render(); return; }
    if (t.id === "routesBtn") { S.screen = "routes"; loadWatch(); render(); return; }
    if (t.id === "refresh") { doSearch(true); return; }
    if (t.id === "faDay") { doSearch(false, false, "day"); return; }
    if (t.id === "faWeek") { doSearch(false, false, "week"); return; }
  });
  document.addEventListener("change", function (e) {
    var t = e.target;
    if (t.id === "wStaff") { S.wStaff = t.checked; render(); }
    if (t.id === "wBiz") { S.wBiz = t.checked; render(); }
    if (t.dataset && t.dataset.prefill) {
      var dp = routes()[t.dataset.prefill].data;
      api("/api/prefill", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ from: dp.from.code, to: dp.to.code, on: t.checked }) })
        .then(function (j) { if (j.ok) { S.prefill = j.prefill; store("prefill", j.prefill); render(); } else msg(j.error); })
        .catch(function () { t.checked = !t.checked; msg("Can't change pre-fill while offline."); });
    }
    if (t.dataset && t.dataset.watch) {
      var d = routes()[t.dataset.watch].data;
      api("/api/watch", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ from: d.from.code, to: d.to.code, on: t.checked }) })
        .then(function (j) { if (j.ok) { S.watch = j.watch; store("watch", j.watch); render(); } else msg(j.error); })
        .catch(function () { t.checked = !t.checked; msg("Can't change the watch list while offline."); });
    }
  });
  document.addEventListener("input", function (e) { if (e.target.id === "rf") { S.routeFilter = e.target.value; var pos = e.target.selectionStart; render(); var n = $("rf"); n.focus(); n.setSelectionRange(pos, pos); } });
  // remember where Plan B came from
  document.addEventListener("click", function (e) { var b = e.target.closest("[data-planb]"); if (b) S.prev = S.screen === "planb" ? S.prev : (S.screen === "list" ? "list" : S.screen); }, true);
  $("search").addEventListener("submit", function (e) { e.preventDefault(); S.screen = "list"; doSearch(false); });
  ["from", "to"].forEach(function (id) { $(id).addEventListener("input", function () { this.value = this.value.toUpperCase().replace(/[^A-Z]/g, ""); }); });

  function loadWatch() {
    S.watch = fetchStore("watch", []); S.prefill = fetchStore("prefill", []);
    if (!fetchStore("email", "")) return;
    api("/api/prefill").then(function (j) { if (j.ok) { S.prefill = j.prefill; store("prefill", j.prefill); render(); } }).catch(function () {});
    api("/api/watch").then(function (j) { if (j.ok) { S.watch = j.watch; store("watch", j.watch); render(); } }).catch(function () {});
  }

  // ---------- start ----------
  var today = new Date(); today.setMinutes(today.getMinutes() - today.getTimezoneOffset());
  $("date").value = today.toISOString().slice(0, 10);
  var last = fetchStore("last", null);
  var rr = routes();
  if (last && rr[last]) showSaved(rr[last].data); else render();
  var _save = saveRoute; saveRoute = function (d) { _save(d); store("last", d.from.code + "-" + d.to.code); };
  loadWatch();
  syncRoutes();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(function () {});
})();
