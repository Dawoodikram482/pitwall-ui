#!/bin/sh
# Start the demo's three processes; if any of them stops, stop the container so Cloud Run
# starts a new one (rather than serving a UI whose strategist is gone).
set -eu

: "${DATABASE_URL:?DATABASE_URL is not set: the read-only pitwall_reader URL, from Secret Manager (docs/demo.md)}"
: "${GROQ_API_KEY:?GROQ_API_KEY is not set: from Secret Manager (docs/demo.md)}"

# Only the agent traces to Langfuse (optional LANGFUSE_* secrets); the others run without.
untraced="env -u LANGFUSE_PUBLIC_KEY -u LANGFUSE_SECRET_KEY"

# The MCP server: race data from Neon, read-only. No ask_sql (PITWALL_SQL_URL unset).
$untraced HOST=127.0.0.1 PORT=8001 SERVICE_NAME=pitwall-mcp pitwall-mcp --http &
mcp=$!

# The strategist's agent API, using the MCP server above. Groq only: the demo keeps to
# the free tier and its daily budget (DEMO_QUESTIONS_PER_DAY).
HOST=127.0.0.1 PORT=8000 SERVICE_NAME=pitwall-agent \
  PITWALL_MCP_URL=http://127.0.0.1:8001/mcp \
  LLM_PROVIDERS="${LLM_PROVIDERS:-groq:openai/gpt-oss-120b,groq:openai/gpt-oss-20b}" \
  pitwall-agent &
agent=$!

# Wait for the agent (which needs the MCP server) before the UI takes visitors.
i=0
until python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=2)" 2>/dev/null; do
  i=$((i + 1))
  [ "$i" -lt 90 ] || { echo "the agent did not start within 90 s" >&2; exit 1; }
  sleep 1
done

$untraced HOST=0.0.0.0 PORT=7860 SERVICE_NAME=pitwall-ui \
  AGENT_URL=http://127.0.0.1:8000 MCP_URL=http://127.0.0.1:8001/mcp \
  pitwall-ui &
ui=$!

# Any one exiting ends the container (and Cloud Run starts a new one).
while kill -0 "$mcp" 2>/dev/null && kill -0 "$agent" 2>/dev/null && kill -0 "$ui" 2>/dev/null; do
  sleep 5
done
echo "a demo process stopped; exiting so Cloud Run starts a new instance" >&2
exit 1
