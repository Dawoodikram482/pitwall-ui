# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.2.1] - 2026-12-31

### Added

- The release now also builds the Docker image for linux/amd64 and linux/arm64 and pushes
  it to GitHub Container Registry as `ghcr.io/dawoodikram482/pitwall-ui:<version>`
  (also `<major>.<minor>` and `latest`), for the always-on stack on the Oracle Ampere VM
  (PW-28).
- The demo's debriefs (PW-30): the five published 2026 debriefs (United States to Qatar) in
  `demo/debriefs/`, the same files as pitwall-ingest's `docs/debriefs/2026/`.

### Fixed

- The demo's image builds: `.dockerignore` now lets `demo/start.sh`, `demo/examples.json`
  and `demo/debriefs/` into the build context (the first deploy failed without them).

## [0.2.0] - 2026-12-31

### Added

- The public demo (PW-29): `DEMO_MODE=true` serves the example questions from saved answers
  (real answers from the evaluation run), rate-limits live questions per visitor per hour
  and for everyone per UTC day (`DEMO_QUESTIONS_PER_HOUR`, `DEMO_QUESTIONS_PER_DAY`, also on
  `POST /api/ask` as HTTP 429), shows the published debriefs read-only
  (`DEMO_DEBRIEFS`), hides "Ask the data", and heads the page with the unofficial-project
  notice. A visitor over the limit is told so in the chat, and the conversation is kept.
- `demo/`: the demo's container (Dockerfile, `start.sh` running the MCP server, the agent
  API and the UI in one container, `examples.json`, `debriefs/`), `gcp-setup.sh` for the
  one-time Google Cloud setup, and the `demo` workflow that builds it and deploys it to
  Cloud Run on merge (Workload Identity, no stored key; at most one instance, scales to
  zero). docs/demo.md.
- `DEFAULT_SEASON`: the season the charts and debriefs open on (for the off-season).

## [0.1.0] - 2026-12-30

### Added

- The Pit Wall web UI (PW-20): a FastAPI app serving a Gradio page with four tabs.
  - **Strategist**: chat with pitwall-agent's `strategy.ask`; each answer shows its
    grounding check, the tools it used and its time, with the tool calls one click away.
  - **Race charts**: Plotly stint chart (bars by compound, pit stops marked) and gap chart
    (gap to the leader per lap, pit laps, SC and VSC shaded), drivers in finishing order.
  - **Debriefs**: the season's debriefs; read, edit, approve (locked) and reopen, with the
    diff from the agent's text and a note when the grounding check no longer covers it.
  - **Ask the data**: pitwall-mcp's `ask_sql`, with the rows, the SQL and the model.
- A JSON API: `/api/ask`, `/api/races`, `/api/races/{session_key}/charts`, `/api/debriefs`,
  and `/health`.
- Clients for the agent contract (agent-core), pitwall-mcp over streamable HTTP (a session
  per call) and pitwall-ingest's debrief API, each failure explained in the page.
- Dockerfile, CI (lint, strict types, tests with coverage on Linux and Windows, a Docker
  build and health check), release tagging, ADR 1.
