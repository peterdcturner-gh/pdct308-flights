# Flights app – house rules

## How to talk to me
- Use plain English. I'm an enthusiastic amateur, not a professional developer.
- Explain each step before doing it.
- Put "unchecked:" in front of anything you haven't actually verified.

## Before changing anything
- Back up first: zip ~/flights as ~/flights-vX.Y-backup.zip, using the **current** version number (before bumping).
  ```bash
  cd ~ && zip -qr ~/flights-vX.Y-backup.zip flights -x '*/__pycache__/*'
  ```

## Versioning
Every change bumps the version (x.y), and it must be updated **everywhere**:
1. `main.py` – first line
2. `static/app.js` – `VERSION`
3. `static/index.html` – the `?v=` cache-busters
4. `static/sw.js` – the cache name
5. `deploy.sh` – header
6. `README.txt` – add a note at the end describing the change

## Costs – do not do these unless I say so
- Never call FlightAware.
- Never clear the Firestore cache.
- Don't edit the Timetable tab of the "Flights web lane" sheet unless I ask (the scheduled task fills it).
- Both cost money. The spend cap is `SPEND_CAP_USD` in `deploy.sh`.

## UI conventions
- Every text search box needs an × clear button.
- Times are 24-hour, four digits (e.g. 0700).

## Before deploying
- Check Python syntax: `python3 -m py_compile main.py build_data.py`
- Check JavaScript: `node --check static/app.js`

## Deploying (since v2.1)
- The code lives on GitHub in the private repository pdct308-flights. Pushing to the main branch
  deploys automatically (.github/workflows/deploy.yml) and saves a versioned zip as a GitHub release.
- So: commit, then `git push`. No gcloud sign-in needed.
- Fallback if GitHub is broken: `bash deploy.sh` in Cloud Shell (needs gcloud signed in).

## After deploying (only when using deploy.sh, not GitHub)
1. Zip ~/flights as ~/flights-vX.Y.zip (the **new** version):
   ```bash
   cd ~ && rm -f ~/flights-vX.Y.zip && zip -qr ~/flights-vX.Y.zip flights -x '*/__pycache__/*'
   ```
2. Upload it to my Drive "Claude" folder using the same curl command as in `~/backup-to-drive.sh`, i.e.:
   ```bash
   curl -sf -X POST -H "Authorization: Bearer $(gcloud auth print-access-token)" -H "x-goog-user-project: hexta-proxy" -F "metadata={\"name\":\"flights-vX.Y.zip\",\"parents\":[\"1-CCqdXwq_Do8UfDcQZt_6hDNyEzPLq_y\"]};type=application/json" -F "file=@$HOME/flights-vX.Y.zip;type=application/zip" 'https://www.googleapis.com/upload/drive/v3/files?uploadType=multipart&fields=id,name,size' && echo && echo UPLOADED
   ```
   If ~/backup-to-drive.sh changes, follow that script instead of the copy above.

## Staff travel guides (Airlines tab, since v2.7)
- The Airlines tab (static/airlines/) is the former Other Airlines app. Its data, static/airlines/data.js,
  comes from Peter's two PDFs in Drive > Claude > Staff Travel ("Listing guide on other carriers" and
  "Business Class Standby All Airlines").
- When Peter says the guides are updated: rebuild data.js from the new PDFs (same structure: listingGeneral,
  bizGeneral, airlines[{n,c,aka,col,ow,fare,list,chg,noms,na,iag,note,bizList,biz{fare,notes,extra}}], meta),
  update meta (guide names, built date, version), then run `python3 tools/make_staff.py` so the Flights tab's
  badges (data/staff.json) match. Check its list of changes with Peter before pushing.
- build_data.py no longer owns data/staff.json - don't re-run its staff section.
