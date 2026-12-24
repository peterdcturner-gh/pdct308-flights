#!/bin/bash
# Flights app v2.7 (pdct308.com/flights) — deploy to Google Cloud Run (Sydney).
# Run in Cloud Shell from inside the unzipped folder:  bash deploy.sh
set -e
PROJECT="${1:-hexta-proxy}"
REGION="australia-southeast1"
SERVICE="flights"
DB="flights"
WEB_SHEET="1IjGoVF7vqHzEVzGLAxvDYEZKS1FANcdPSIKzSPTjWng"   # "Flights web lane" Google Sheet (v2.1)
gcloud config set project "$PROJECT" >/dev/null
PNUM=$(gcloud projects describe "$PROJECT" --format='value(projectNumber)')
SA="${PNUM}-compute@developer.gserviceaccount.com"

echo "== 0. Building reference data (airports, airlines, staff travel rules) =="
python3 build_data.py
rm -rf src

echo "== 1. Switching on the Google services this needs =="
gcloud services enable run.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com \
  firestore.googleapis.com secretmanager.googleapis.com cloudscheduler.googleapis.com sheets.googleapis.com

echo "== 2. Firestore database '$DB' (stores fetched weeks, spend counter, watch list) =="
if ! gcloud firestore databases describe --database="$DB" >/dev/null 2>&1; then
  gcloud firestore databases create --database="$DB" --location="$REGION" --type=firestore-native
fi

echo "== 3. FlightAware key (kept in Secret Manager, never in the code) =="
if ! gcloud secrets describe flightaware-key >/dev/null 2>&1; then
  echo "Paste your FlightAware AeroAPI key and press Enter (nothing shows as you paste):"
  read -rs FAKEY; echo
  [ -z "$FAKEY" ] && { echo "No key entered - stopping."; exit 1; }
  printf '%s' "$FAKEY" | gcloud secrets create flightaware-key --data-file=- --replication-policy=automatic
  unset FAKEY
fi
if ! gcloud secrets describe flights-watch-token >/dev/null 2>&1; then
  openssl rand -hex 16 | tr -d '\n' | gcloud secrets create flights-watch-token --data-file=- --replication-policy=automatic
fi
for S in flightaware-key flights-watch-token; do
  gcloud secrets add-iam-policy-binding "$S" --member="serviceAccount:$SA" \
    --role=roles/secretmanager.secretAccessor >/dev/null
done
gcloud projects add-iam-policy-binding "$PROJECT" --member="serviceAccount:$SA" \
  --role=roles/datastore.user --condition=None >/dev/null

echo "== 4. Building and deploying (2-4 minutes) =="
gcloud run deploy "$SERVICE" --source . --region="$REGION" \
  --allow-unauthenticated --min-instances=0 --max-instances=1 --memory=512Mi --cpu=1 --timeout=1800 \
  --set-env-vars="FIRESTORE_DB=$DB,SPEND_CAP_USD=10,WEB_SHEET_ID=$WEB_SHEET,WEB_OVER=4" \
  --set-secrets="FLIGHTAWARE_KEY=flightaware-key:latest,WATCH_TOKEN=flights-watch-token:latest" --quiet
URL=$(gcloud run services describe "$SERVICE" --region="$REGION" --format='value(status.url)')

echo "== 5. Fortnightly change watch (1st and 15th, 0617 Sydney time) =="
TOKEN=$(gcloud secrets versions access latest --secret=flights-watch-token)
if gcloud scheduler jobs describe flights-watch --location="$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs update http flights-watch --location="$REGION" --uri="$URL/api/watch-run" \
    --update-headers="X-Watch-Token=$TOKEN" --attempt-deadline=1800s >/dev/null
else
  gcloud scheduler jobs create http flights-watch --location="$REGION" --schedule="17 6 1,15 * *" \
    --time-zone="Australia/Sydney" --uri="$URL/api/watch-run" --http-method=POST \
    --headers="X-Watch-Token=$TOKEN" --attempt-deadline=1800s >/dev/null
fi
if gcloud scheduler jobs describe flights-prefill --location="$REGION" >/dev/null 2>&1; then
  gcloud scheduler jobs update http flights-prefill --location="$REGION" --uri="$URL/api/prefill-run" \
    --update-headers="X-Watch-Token=$TOKEN" --attempt-deadline=1800s >/dev/null
else
  gcloud scheduler jobs create http flights-prefill --location="$REGION" --schedule="23 5 * * 1" \
    --time-zone="Australia/Sydney" --uri="$URL/api/prefill-run" --http-method=POST \
    --headers="X-Watch-Token=$TOKEN" --attempt-deadline=1800s >/dev/null
fi
unset TOKEN

echo "== 6. Quick check =="
curl -s -o /dev/null -w "Home page: %{http_code}\n" "$URL/"
curl -s -o /dev/null -w "API without access (should be 403): %{http_code}\n" "$URL/api/check"
echo
echo "================================================================"
echo " DONE. Flights is live at:  $URL"
echo " Send this address to Claude for the pdct308.com/flights link."
echo "================================================================"
