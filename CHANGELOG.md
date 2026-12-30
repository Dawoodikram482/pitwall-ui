# Changelog

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and the project uses [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
