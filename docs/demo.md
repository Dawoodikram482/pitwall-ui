# The public demo on Google Cloud Run

The demo is this app with `DEMO_MODE=true` ([README](../README.md#the-public-demo)), in one
container ([`demo/Dockerfile`](../demo/Dockerfile), [`demo/start.sh`](../demo/start.sh)) on
Cloud Run, deployed by the [`demo` workflow](../.github/workflows/demo.yml).

```text
visitor ──HTTPS──> Cloud Run: pitwall-demo (max 1 instance, scales to zero)
                     ├─ pitwall-ui    :7860  (public)
                     ├─ pitwall-agent :8000  (localhost) ──> Groq
                     └─ pitwall-mcp   :8001  (localhost) ──> Neon (read-only role)
GitHub Actions ──(Workload Identity, no key)──> Artifact Registry ──> Cloud Run
Secret Manager ──> GROQ_API_KEY, DATABASE_URL (and optional LANGFUSE_*) at run time
```

## Setting it up (once)

The full walk-through, with screenshots of where to click and what each part costs, is the
"Google Cloud setup guide" in the project's documentation. In short:

1. **A Google Cloud project with billing linked** (the free-trial account), and a **budget
   alert** on the billing account (e.g. EUR 5) so any spend sends you an email.
2. **Cloud Shell** (the terminal icon in the console), then:
   ```bash
   git clone https://github.com/Dawoodikram482/pitwall-ui && cd pitwall-ui
   bash demo/gcp-setup.sh <your-project-id>
   ```
   It turns on the APIs, creates the image repository (keeping only recent images), the two
   service accounts (the demo's, with read access to its secrets only; the deployer's, with
   Cloud Run and that repository only), asks for the secrets without showing them, and lets
   GitHub Actions on this repo's `main` branch deploy without a key.
3. **The four repository variables** it prints, in GitHub: Settings > Secrets and
   variables > Actions > Variables (`GCP_PROJECT`, `GCP_REGION`, `GCP_WIF_PROVIDER`,
   `GCP_DEPLOYER`, and `DEMO_LANGFUSE=true` if you stored Langfuse keys).
4. **Run the `demo` workflow** (Actions tab). The run's summary shows the demo's URL.

## Guardrails

| What | Setting | Why |
| --- | --- | --- |
| Instances | `--max-instances 1`, `--min-instances 0` | A spike queues instead of multiplying the bill; nothing runs when nobody visits |
| Size | 1 vCPU, 1 GiB | The three processes use about 455 MB together |
| CPU | request-based (the default) | Billed only while a request is being handled |
| Spend | a budget alert on the billing account | An email at 50%, 90% and 100% of it |
| LLM quota | 5 live questions per visitor per hour, 100 a day | Protects the Groq free tier (the app's own limits) |
| Images | keep the 3 newest, delete after 14 days | Storage stays inside the free amount |
| Secrets | Secret Manager, read only by the demo's account | Never in the repo, the image or GitHub |
| Deploys | Workload Identity, `main` of this repo only | No long-lived key to leak |

Updating a secret: `bash demo/gcp-setup.sh <project-id>` again (Enter keeps a secret), then
run the workflow to deploy a new revision with it.

Taking the demo offline: `gcloud run services delete pitwall-demo --region europe-west4`.
