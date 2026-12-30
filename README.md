# pitwall-ui

The web UI of **Pit Wall**, an AI race strategist for Formula 1, part of the Agent Avenger
Project. One page, four tabs, over the services that already exist:

| Tab | What it does | Behind it |
| --- | --- | --- |
| **Strategist** | Chat with the strategist. Every answer says whether its numbers were checked against the data, which tools it used and how long it took; the tool calls are one click away. | [pitwall-agent](https://github.com/Dawoodikram482/pitwall-agent), `POST /v1/run` |
| **Race charts** | Pick a season, a race and drivers (the podium by default): a Plotly chart of every stint, coloured by compound, with the pit stops, and a chart of each driver's gap to the leader, lap by lap, with pit laps and safety car and VSC laps marked. | [pitwall-mcp](https://github.com/Dawoodikram482/pitwall-mcp)'s read-only tools |
| **Debriefs** | The season's race debriefs and where each stands. Read one, edit it, approve it; an approved debrief is locked until reopened. Every edit is kept next to the agent's own text, with a diff. | [pitwall-ingest](https://github.com/Dawoodikram482/pitwall-ingest)'s debrief API |
| **Ask the data** | A free question, answered with one generated, checked, read-only SQL query: the rows, the SQL and which model wrote it. | pitwall-mcp's `ask_sql`, behind it [pitwall-sql](https://github.com/Dawoodikram482/pitwall-sql) |

A FastAPI app serves the Gradio page at `/`, `/health`, and a small JSON API
(`/api/ask`, `/api/races`, `/api/races/{session_key}/charts`, `/api/debriefs`) for scripts
and the public demo (PW-29).

## Run it

In the compose stack (pitwall-ingest), the `ui` service is on http://localhost:7860 and
needs nothing more. On its own:

```bash
uv sync
cp .env.example .env     # the service URLs, INGEST_API_TOKEN, REVIEWER
uv run poe run           # http://127.0.0.1:7860
```

## Reviewing debriefs

The agent writes a debrief after each race (PW-19); a person reviews it here.

- **Draft**: read it; edit the Markdown and *Save edit*; *Approve* records who and when.
- **Approved**: the text is locked, so what was approved is what is published. *Reopen*
  makes it a draft again, to edit and approve anew.
- **Edited**: the grounding check passed on the agent's text, not on a person's edits, so
  an edited debrief says so, and *Changes from the agent's text* shows the diff. The pairs
  are also a record of where the agent needed correcting, for the evaluation (PW-21).

Why it is built this way: [ADR 1](docs/adr/0001-ui-over-existing-services.md).

## Development

| Command | What it does |
| --- | --- |
| `uv run poe check` | Lint, strict type check and the tests with coverage (what CI runs) |
| `uv run poe run` | Serve the UI with `.env` |
| `uv run poe format` | Fix lint issues and format |

The tests run the clients against their real protocols (the agent contract, ingest's HTTP
API and a real MCP server over streamable HTTP) and every tab's handler against fakes;
the charts are pure functions of the tools' JSON.

## Terms

Built on [OpenF1](https://openf1.org) data, which is meant for educational, research and
non-commercial fan use; so is this project. An unofficial project, not associated with
Formula 1 or the FIA. F1, FORMULA 1 and related marks are trademarks of Formula One
Licensing B.V.
