# 2. The public demo: one Cloud Run service running the stack's three services

- **Status:** Accepted
- **Date:** 2026-12-31

## Context

PW-29 wants a demo a recruiter can open in a minute. Pit Wall's answers come from three
services (the UI, the agent API, the MCP server over a Neon database), and the always-on
server (PW-28) does not exist yet. Live answers spend the owner's free Groq quota (about
200,000 tokens a day for gpt-oss-120b; a question costs a few thousand). The text-to-SQL
model runs on a laptop. Debriefs live in the ingest service's database, on the laptop too.

The story first named Hugging Face Spaces. Since July 2026 a free account there can create
only static Spaces and two Gradio Spaces on ZeroGPU; Docker and CPU Gradio Spaces need a
paid plan. The project uses free tiers only.

## Decision

- **Google Cloud Run, one service, three processes.** `start.sh` starts the MCP server and
  the agent API on localhost and the UI on the port Cloud Run serves. Nothing else is
  reachable; the services keep their real boundaries (MCP over HTTP, the agent contract), so
  the demo runs the same code as the stack. If any process stops, the container exits and
  Cloud Run starts a new instance.
- **Guardrails in the deploy:** at most one instance, none when idle, CPU billed only during
  requests; a budget alert on the billing account; image cleanup in Artifact Registry.
- **Pinned releases.** The agent and the MCP server are installed at released versions; the
  UI from the commit being deployed, with its lock file.
- **Demo mode in the UI**, not a separate app: saved answers for the example questions (real
  ones, from the evaluation run), live questions limited per visitor per hour and per UTC
  day in memory, published debriefs read-only, "Ask the data" hidden.
- **Deployed by a workflow** on merge, logging in with Workload Identity Federation (no
  service-account key); secrets in Secret Manager, readable only by the demo's account.

## Alternatives considered

- **Hugging Face Spaces (Docker).** The original plan; now paid.
- **A Gradio Space on ZeroGPU.** Free, but a GPU tier for an app that uses no GPU, with an
  environment (Python version, injected packages) we could not verify, and it cannot run the
  three services as they run in the stack.
- **The Oracle Always Free VM (PW-28).** Free for good and no cold starts, but it does not
  exist yet and getting an ARM instance can take several tries. It stays the home of the
  always-on stack (n8n, ingestion); the demo can call it or move there later.
- **Rate limits in a database.** Survive restarts; for a demo with one instance, in-memory
  counts are enough and add no service.

## Consequences

- The demo works without the laptop; only Neon, Groq and Cloud Run must be up.
- A visit is billed while its page is open (Gradio keeps a connection open); the free
  allowance covers a few hundred visits a month, the free-trial credits the rest until they
  expire.
- The first visitor after a quiet spell waits for a cold start (about 10 to 20 s).
- The limits reset when a new instance starts; the daily budget still bounds a day's spend
  unless that happens many times.
