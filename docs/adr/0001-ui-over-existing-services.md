# 1. A thin UI over the existing services, and review as recorded state changes

- **Status:** Accepted
- **Date:** 2026-12-30

## Context

PW-20 needs a web UI to chat with the strategist, see race data as charts, and review the
agent's debriefs (approve and edit). PW-29 will later put the same UI on a public Hugging
Face Space. Everything it shows already exists behind three services: the agent's contract
(`POST /v1/run`), the MCP server's read-only tools, and ingest's debrief API.

## Decision

**Its own small repo, FastAPI with Gradio mounted.** Gradio gives chat, tables, Plotly
and forms with little front-end code, and runs as it is on a Space; mounting it in FastAPI
keeps `/health` and a JSON API next to it. The UI owns no data and no database login.

**The services' own interfaces, nothing new.** The strategist through agent-core's
contract client, the charts and free questions through the MCP tools the agent itself uses
(so the charts show exactly the data the strategist reasons over), debriefs through
ingest's API. The UI holds only ingest's token for the review steps.

**Review as recorded state changes.** A debrief goes draft, approved (locked), and back to
draft only by reopening; each approval records who and when. The agent's text is kept
next to the edited one: the grounding check passed on the agent's text, so an edited
debrief says so and shows the diff, and the pairs are a record of the agent's mistakes.

**Charts as pure functions** of the tools' JSON, so they are tested without a browser or
a database.

## Consequences

- No logic is duplicated: a fix in a tool or the agent shows in the UI at once.
- A slow strategist answer (several model calls) holds a request for up to three minutes;
  Gradio's queue keeps the page responsive.
- The public demo (PW-29) needs rate limits and must leave the review tab out, since the
  token approves debriefs.
