"""Settings, read from the environment and an optional ``.env`` file."""

from functools import lru_cache

from agent_core import AgentSettings
from pydantic import Field, SecretStr


class Settings(AgentSettings):
    """Where the Pit Wall services are, and who reviews debriefs.

    Extends agent-core's settings (``SERVICE_NAME``, ``ENVIRONMENT``, ``LOG_LEVEL``,
    ``LOG_FORMAT``, ``LANGFUSE_*``). The defaults are the compose stack's host ports.
    """

    service_name: str = "pitwall-ui"
    agent_url: str = "http://127.0.0.1:8080"
    """pitwall-agent: the strategist behind ``POST /v1/run``."""
    mcp_url: str = "http://127.0.0.1:8000/mcp"
    """pitwall-mcp over streamable HTTP: race data for the charts, and ask_sql."""
    ingest_url: str = "http://127.0.0.1:8000"
    """pitwall-ingest: the debriefs."""
    ingest_api_token: SecretStr = SecretStr("")
    """Its ``INGEST_API_TOKEN``: editing and approving a debrief need it."""
    reviewer: str = Field(default="reviewer", min_length=1, max_length=100)
    """The name recorded when a debrief is approved."""
    agent_timeout_s: float = Field(default=180.0, gt=0)
    """Longest a strategist answer may take (several model calls and tool calls)."""
    data_timeout_s: float = Field(default=100.0, gt=0)
    """Longest a chart or an ask_sql answer may take."""
    host: str = "127.0.0.1"
    """Address to bind (Docker sets 0.0.0.0)."""
    port: int = Field(default=7860, ge=1, le=65535)


@lru_cache
def get_settings() -> Settings:
    """The settings, loaded once per process."""
    return Settings()
