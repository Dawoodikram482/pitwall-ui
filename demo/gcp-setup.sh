#!/usr/bin/env bash
# One-time Google Cloud setup for the Pit Wall demo (PW-29). Run it in Cloud Shell:
#
#   git clone https://github.com/Dawoodikram482/pitwall-ui && cd pitwall-ui
#   bash demo/gcp-setup.sh <your-project-id>
#
# Safe to run again: what exists is kept, and a secret you type again gets a new version.
# Secrets are read without echo and go straight to Secret Manager; they are never printed,
# written to disk or passed on a command line. At the end it prints the four GitHub
# variables the deploy workflow needs. docs/demo.md explains every step.
set -euo pipefail

PROJECT_ID="${1:?usage: bash demo/gcp-setup.sh <project-id> [region]}"
REGION="${2:-europe-west4}"            # Netherlands
GITHUB_REPO="Dawoodikram482/pitwall-ui"
RUN_SA="pitwall-demo-run@${PROJECT_ID}.iam.gserviceaccount.com"
DEPLOYER="pitwall-deployer@${PROJECT_ID}.iam.gserviceaccount.com"

step() { printf '\n== %s\n' "$*"; }
exists() { "$@" >/dev/null 2>&1; }

step "Project ${PROJECT_ID}, region ${REGION}"
gcloud config set project "$PROJECT_ID" >/dev/null
PROJECT_NUMBER="$(gcloud projects describe "$PROJECT_ID" --format='value(projectNumber)')"
billing="$(gcloud billing projects describe "$PROJECT_ID" --format='value(billingEnabled)' 2>/dev/null || true)"
if [ "$billing" != "True" ]; then
  echo "Billing is not linked to this project yet. In the console: Billing > Link a billing account"
  echo "(the account with your free-trial credits), then run this again."
  exit 1
fi

step "Turning on the APIs (Cloud Run, Artifact Registry, Secret Manager, IAM credentials)"
gcloud services enable run.googleapis.com artifactregistry.googleapis.com secretmanager.googleapis.com \
  iamcredentials.googleapis.com sts.googleapis.com cloudresourcemanager.googleapis.com

step "Artifact Registry: the repository 'pitwall' for the images, keeping only recent ones"
exists gcloud artifacts repositories describe pitwall --location="$REGION" \
  || gcloud artifacts repositories create pitwall --repository-format=docker --location="$REGION" \
       --description="Pit Wall container images"
policy="$(mktemp)"
cat > "$policy" <<'JSON'
[
  {"name": "keep-latest-3", "action": {"type": "Keep"}, "mostRecentVersions": {"keepCount": 3}},
  {"name": "delete-after-14-days", "action": {"type": "Delete"}, "condition": {"tagState": "any", "olderThan": "1209600s"}}
]
JSON
gcloud artifacts repositories set-cleanup-policies pitwall --location="$REGION" --policy="$policy" --no-dry-run >/dev/null
rm -f "$policy"

step "Service accounts: one the demo runs as, one GitHub deploys with"
exists gcloud iam service-accounts describe "$RUN_SA" \
  || gcloud iam service-accounts create pitwall-demo-run --display-name="Pit Wall demo (runtime)"
exists gcloud iam service-accounts describe "$DEPLOYER" \
  || gcloud iam service-accounts create pitwall-deployer --display-name="Pit Wall deployer (GitHub Actions)"
# The deployer may deploy Cloud Run services, push images to 'pitwall' and run the demo as
# its runtime account; nothing else.
gcloud projects add-iam-policy-binding "$PROJECT_ID" --member="serviceAccount:$DEPLOYER" \
  --role=roles/run.admin --condition=None >/dev/null
gcloud artifacts repositories add-iam-policy-binding pitwall --location="$REGION" \
  --member="serviceAccount:$DEPLOYER" --role=roles/artifactregistry.writer >/dev/null
gcloud iam service-accounts add-iam-policy-binding "$RUN_SA" --member="serviceAccount:$DEPLOYER" \
  --role=roles/iam.serviceAccountUser >/dev/null

step "Secrets (typed here, stored in Secret Manager, readable only by the demo)"
put_secret() {
  local name="$1" prompt="$2" value
  read -rsp "$prompt: " value; echo
  if [ -z "$value" ]; then echo "  $name: kept as it was (nothing typed)"; return; fi
  if exists gcloud secrets describe "$name"; then
    printf '%s' "$value" | gcloud secrets versions add "$name" --data-file=- >/dev/null
  else
    printf '%s' "$value" | gcloud secrets create "$name" --replication-policy=automatic --data-file=- >/dev/null
  fi
  gcloud secrets add-iam-policy-binding "$name" --member="serviceAccount:$RUN_SA" \
    --role=roles/secretmanager.secretAccessor >/dev/null
  echo "  $name: stored"
}
put_secret groq-api-key "Groq API key (gsk_...)"
put_secret pitwall-reader-url "Neon pitwall_reader URL (as in pitwall-mcp's .env)"
echo "Langfuse is optional: press Enter twice to skip."
put_secret langfuse-public-key "Langfuse public key (pk-lf-...)"
put_secret langfuse-secret-key "Langfuse secret key (sk-lf-...)"

step "Workload Identity Federation: GitHub Actions on ${GITHUB_REPO}'s main branch may act as the deployer"
exists gcloud iam workload-identity-pools describe github --location=global \
  || gcloud iam workload-identity-pools create github --location=global --display-name="GitHub Actions"
exists gcloud iam workload-identity-pools providers describe github-oidc --location=global --workload-identity-pool=github \
  || gcloud iam workload-identity-pools providers create-oidc github-oidc --location=global \
       --workload-identity-pool=github --display-name="GitHub OIDC" \
       --issuer-uri="https://token.actions.githubusercontent.com" \
       --attribute-mapping="google.subject=assertion.sub,attribute.repository=assertion.repository,attribute.ref=assertion.ref" \
       --attribute-condition="assertion.repository == '${GITHUB_REPO}' && assertion.ref == 'refs/heads/main'"
gcloud iam service-accounts add-iam-policy-binding "$DEPLOYER" --role=roles/iam.workloadIdentityUser \
  --member="principalSet://iam.googleapis.com/projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/attribute.repository/${GITHUB_REPO}" \
  >/dev/null

step "Done. In GitHub: ${GITHUB_REPO} > Settings > Secrets and variables > Actions > Variables, add:"
cat <<VARS
  GCP_PROJECT       ${PROJECT_ID}
  GCP_REGION        ${REGION}
  GCP_WIF_PROVIDER  projects/${PROJECT_NUMBER}/locations/global/workloadIdentityPools/github/providers/github-oidc
  GCP_DEPLOYER      ${DEPLOYER}
VARS
if exists gcloud secrets describe langfuse-public-key; then
  echo "  DEMO_LANGFUSE     true      (you stored Langfuse keys)"
fi
echo
echo "Then run the 'demo' workflow (Actions tab) or merge to main."
