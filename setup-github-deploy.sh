#!/bin/bash
# ONE-OFF: lets GitHub deploy the Flights app to Google Cloud with no stored keys (v2.1).
# Run once in Cloud Shell:  bash setup-github-deploy.sh GITHUB_USERNAME
set -e
GH_USER="${1:?Give your GitHub username, e.g. bash setup-github-deploy.sh peterturner}"
REPO="$GH_USER/pdct308-flights"
PROJECT=hexta-proxy; PNUM=656642162375
SA="github-deployer@$PROJECT.iam.gserviceaccount.com"
RUNTIME_SA="$PNUM-compute@developer.gserviceaccount.com"
gcloud config set project $PROJECT >/dev/null
gcloud services enable iamcredentials.googleapis.com sts.googleapis.com sheets.googleapis.com
echo "== 1. Deployer account (can only deploy Cloud Run) =="
gcloud iam service-accounts describe "$SA" >/dev/null 2>&1 || \
  gcloud iam service-accounts create github-deployer --display-name="GitHub deploys (pdct308-flights)"
for R in roles/run.admin roles/cloudbuild.builds.editor roles/artifactregistry.writer roles/storage.admin roles/serviceusage.serviceUsageConsumer; do
  gcloud projects add-iam-policy-binding $PROJECT --member="serviceAccount:$SA" --role=$R --condition=None >/dev/null
done
gcloud iam service-accounts add-iam-policy-binding "$RUNTIME_SA" --member="serviceAccount:$SA" --role=roles/iam.serviceAccountUser >/dev/null
echo "== 2. Trust GitHub, but only the repository $REPO =="
gcloud iam workload-identity-pools describe github --location=global >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools create github --location=global --display-name="GitHub"
gcloud iam workload-identity-pools providers describe github --location=global --workload-identity-pool=github >/dev/null 2>&1 || \
  gcloud iam workload-identity-pools providers create-oidc github --location=global --workload-identity-pool=github \
    --issuer-uri="https://token.actions.githubusercontent.com" \
    --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository" \
    --attribute-condition="assertion.repository=='$REPO'"
gcloud iam service-accounts add-iam-policy-binding "$SA" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/$PNUM/locations/global/workloadIdentityPools/github/attribute.repository/$REPO" >/dev/null
echo "== Done. GitHub repository $REPO can now deploy the Flights app. =="
