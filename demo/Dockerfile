# The Pit Wall public demo on Google Cloud Run (PW-29). Build from the repo root:
#   docker build -f demo/Dockerfile .
#
# One container, three processes (start.sh): the Pit Wall MCP server and the strategist's
# agent API on localhost only, and the UI on 7860, the one port Cloud Run sends traffic to.
# The UI is this repo at the commit being deployed, from its lock file; the agent and the
# MCP server are pinned releases. Secrets come from Secret Manager at run time, never from
# the image.
FROM python:3.12-slim

ARG PITWALL_AGENT_VERSION=0.8.0
ARG PITWALL_MCP_VERSION=0.7.0

RUN apt-get update && apt-get install -y --no-install-recommends git ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv

RUN useradd -m -u 1000 app
USER app
ENV HOME=/home/app PATH=/home/app/srv/.venv/bin:$PATH UV_LINK_MODE=copy UV_COMPILE_BYTECODE=1
WORKDIR /home/app/srv

# The UI from its lock file, then the agent and the MCP server at their released versions.
COPY --chown=app pyproject.toml uv.lock README.md LICENSE ./
COPY --chown=app src ./src
RUN uv sync --frozen --no-dev \
    && uv pip install \
        "pitwall-agent @ git+https://github.com/Dawoodikram482/pitwall-agent@v${PITWALL_AGENT_VERSION}" \
        "pitwall-f1-mcp==${PITWALL_MCP_VERSION}"

COPY --chown=app demo/start.sh demo/examples.json ./
COPY --chown=app demo/debriefs ./debriefs

ENV DEMO_MODE=true DEMO_EXAMPLES=/home/app/srv/examples.json DEMO_DEBRIEFS=/home/app/srv/debriefs \
    DEFAULT_SEASON=2026 ENVIRONMENT=production LOG_FORMAT=json GRADIO_ANALYTICS_ENABLED=False
EXPOSE 7860
CMD ["sh", "start.sh"]
