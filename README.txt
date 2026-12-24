Flights between two airports — v1.1 (pdct308.com/flights)
==========================================================
Option 29 "Standby Navigator", chosen 2 Dec 2026.

What it does
- Enter two airport or city codes (LON, NYC expand to every airport in the city; one airport
  also searches the city's others). Pick a date; shows that week, outbound and return.
- Operating airlines only — no codeshare flights at all.
- Phone: Best bets (ranked by standby outlook for a chosen day; Business / Any staff travel /
  All flights), By airline (one line per airline, tap for details), Plan B chain, My routes.
- iPad / PC (900px wide and up): table, week-at-a-glance grid, selected flight with Plan B,
  change watch. Filters: staff travel airlines only, Business available.
- Every search saved on the device; works offline with "updated" date. Refresh button re-asks.
- Change watch: tick Watch on a saved route; re-checked on the 1st and 15th (Cloud Scheduler
  job flights-watch) for the week two weeks ahead; retimes / new / dropped flights listed.

Data
- FlightAware AeroAPI (Personal tier) /schedules, US$0.02 per page of 15 flights, first US$5 a
  month free. The service counts every page and stops at US$10 a month (SPEND_CAP_USD).
- Airport pairs with no flights are remembered for 60 days so they aren't paid for again.
- A fetched week is reused for 7 days unless Refresh is pressed.
- Staff travel: data/staff.json, built from the July 26 matrix (all listed airlines eligible)
  and the Business Class list (fare band, priority, child rules). BA = Own airline.
  Spirit = agreement ended. To update: edit build_data.py and rerun it, or edit staff.json.
- Same-number one-stops ("via SIN"): data/via.json (QF1/QF2 seeded — add others there).

Files
  main.py            server + API          static/      the web app
  data/              airports, airlines, staff rules, city codes, via list
  build_data.py      rebuilds data/ (run in Claude's workspace; needs the source files)
  deploy.sh          bash deploy.sh  (asks for the FlightAware key the first time only)

Access: the app checks the email against the pdct308 Access sheet, card id "flights".

v1.1 (2 Dec 2026): FlightAware Personal allows 10 result sets a minute, so searches now run
as a step-by-step job (Firestore 'jobs'): the app keeps asking and shows "x of y airport pairs"
until done. Max one server copy so the rate count is accurate. Refresh skips pairs already
known to have no flights.

v1.2 (2 Dec 2026): cargo flights (no seats in any cabin) left out.

v1.3 (2 Dec 2026): AUS = every Australian international airport (data/countries.json; replaces
Austin, Texas). Timetables reused until the season change (last Sunday of March / October) and
only while the clocks at both ends are the same as when fetched (so daylight-saving changes
trigger one fresh fetch instead of wrong times). Empty airport pairs remembered for the season.
Searches needing more than 30 unsaved pairs ask first with a cost estimate. Pre-fill tick on
saved routes; Cloud Scheduler job flights-prefill (Mondays 0523) keeps them ready for 5 weeks ahead.

v1.4 (2 Dec 2026): regional flights included (QantasLink, Rex etc. were missing, e.g. ABX-SYD QF2202).

v1.5 (2 Dec 2026): phone Best bets filters now Any staff travel / Business / All flights, with
Any staff travel the default. iPad/PC table shows aircraft names (e.g. B77W = Boeing 777-300ER,
falling back to the code) and seats per cabin First / Business / Economy instead of Business only.
Server now keeps First and Economy seat counts; timetables saved before v1.5 show "—" for those.

v1.6 (2 Dec 2026): seats shown as First / Business / Economy (e.g. 8 / 24 / 262) on the phone
(Best bets list, flight details) and on iPad/PC (table, selected flight). "-" = no such cabin
(FlightAware gave 0 or nothing); "?" = timetable saved before v1.5, First/Economy not stored -
press Refresh to fill them in. No premium economy figure (FlightAware doesn't give one).

v1.7 (2 Dec 2026): "Seats F / J / Y" label removed from the phone list, flight details and
selected-flight panel - just the numbers (e.g. 8 / 24 / 262). Table column heading kept.

v1.8 (2 Dec 2026): README corrected - spend cap is US$10 a month (SPEND_CAP_USD in deploy.sh).
No app changes.

v1.9 (2 Dec 2026): Outlook gauge removed everywhere (phone list and details, iPad/PC table column
and selected flight). Best bets still sorted best first behind the scenes. iPad/PC: Selected
flight and Change watch moved from the right-hand side to the bottom, after the results.

v2.0 (2 Dec 2026): Phone "Best bets" renamed "By Departure Time" - flights for the chosen day now
listed in order of departure time from the origin airport (earliest first). Seats (F / J / Y) now
always on their own line (phone list and iPad/PC selected flight). Bottom bar no longer shows the
"updated" date or FlightAware cost - just the Refresh button.

v2.1 (23 Dec 2026): Free web lane, to stop hitting the FlightAware limit.
- Small searches (up to 4 airport pairs not already saved, e.g. SYD-WLG) still use FlightAware.
- Bigger searches (AUS, LON, NYC etc.) cost nothing: they use FlightAware weeks already saved,
  and otherwise the "Flights web lane" Google Sheet (Drive, Claude folder). Missing routes are added
  to its Requests tab; a scheduled Claude task looks them up on airline/route websites about three
  times a day and fills the Timetable tab. Web flights show a "Web" tag; seats aren't known and
  some arrival times are blank.
- "Confirm <day> with FlightAware" (cheaper, one date) and "Whole week with FlightAware" buttons,
  each showing the cost and asking first. Confirmed day flights show "FlightAware ✓".
- Refresh on a big route asks the web lane to recheck it. Watch skips big routes (no automatic spend).
- Deploys now run from GitHub (repository pdct308-flights) - see CLAUDE.md. deploy.sh still works.

v2.2 (23 Dec 2026): My routes now kept on the server as well as on each device. Every search you
save is copied to the cloud (Firestore collection "routes"), so the list appears on the iPad, phone
and PC alike and survives Safari clearing website data. Each device still keeps its own copy, so
saved routes still work offline. Deleting a route removes it everywhere.

v2.3 (23 Dec 2026): Web lane on demand. When a big search adds a route to the Requests tab, the app
starts the "Flights web lane checker" Claude task straight away (its API trigger), instead of
waiting for the next scheduled run. Results usually in 10-20 minutes. Needs two GitHub repository
secrets, CHECKER_FIRE_URL and CHECKER_FIRE_TOKEN (Settings > Secrets and variables > Actions);
without them it falls back to the scheduled runs.

v2.4 (23 Dec 2026): "Look it up now" button in the yellow web-lane box when a route has been queued.
It opens the Flights web lane checker in Claude (claude.ai/scheduled-task/trig_01GHqKn5ZYnQeMM2BBSuEit1);
tap Run now there, then search again in 10-20 minutes.

v2.5 (24 Dec 2026): The yellow web-lane box (Look it up now / Confirm with FlightAware) moved to the foot of the results on phone and iPad so it's less intrusive.

v2.6 (24 Dec 2026): Opening a saved route (My routes, or the last route when the app opens) that was still waiting on the web lane now re-checks it automatically when online. It's free (no FlightAware); offline you still see the saved copy.

v2.7 (24 Dec 2026): Flights and Other Airlines merged. New Flights | Airlines tabs. The Airlines tab is the
former Other Airlines app (188 airlines from the July 2026 listing guide and 8 May 2026 Business list: search,
A-Z rail, Oneworld only, info panel; works offline). A flight's details link to that airline's card
(airlines/#QF). The Flights tab's staff travel badges now come from the same data (tools/make_staff.py),
with Peter's exceptions (Qantas unrestricted, Garuda NA-subs line not applying). Old app address redirects
here (GitHub Actions > "Retire Other Airlines"). Offline helper now caches the right version and the Airlines tab.
