"""The three services behind the UI, each behind a small typed client.

- :class:`Strategist`: pitwall-agent's ``strategy.ask`` skill, through agent-core's
  contract client.
- :class:`RaceData`: pitwall-mcp's read-only tools over streamable HTTP, a short session
  per call (a restarted server is simply used again, as in pitwall-agent).
- :class:`Debriefs`: pitwall-ingest's debrief endpoints, the review steps with its token.

Every failure a person can do something about becomes a :class:`ServiceError` with a
message the UI shows as it is.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from typing import Any

import httpx
from agent_core.contract import RunRequest
from agent_core.contract.client import AgentClient, AgentClientError
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

LOADED = ("loaded", "partial")
"""Session load states that have data (see pitwall-mcp's list_sessions)."""


class ServiceError(RuntimeError):
    """A service could not do what was asked; the message is for the person using the UI."""


@dataclass(frozen=True)
class ToolCall:
    """One tool the strategist called."""

    name: str
    arguments: dict[str, Any]
    ok: bool
    error: str | None = None


@dataclass(frozen=True)
class Answer:
    """The strategist's answer and how it was reached."""

    text: str
    grounded: bool | None
    ungrounded: list[str] = field(default_factory=list)
    tool_calls: list[ToolCall] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    tokens: int = 0
    duration_ms: float = 0.0
    saved: str | None = None
    """Where a saved answer comes from (the demo's examples); None for a live answer."""


class Strategist:
    """pitwall-agent's strategist."""

    def __init__(
        self, base_url: str, *, timeout_s: float = 180.0, http: httpx.AsyncClient | None = None
    ) -> None:
        self._base_url = base_url
        self._timeout_s = timeout_s
        self._http = http

    async def ask(self, question: str) -> Answer:
        """The strategist's answer to ``question``."""
        request = RunRequest(skill="strategy.ask", input=question)
        try:
            async with AgentClient(self._base_url, timeout_s=self._timeout_s, http=self._http) as agent:
                result = await agent.run(request)
        except AgentClientError as error:
            raise ServiceError(f"The strategist is not reachable at {self._base_url}.") from error
        if result.status != "completed":
            reason = result.error.message if result.error else "no reason given"
            raise ServiceError(f"The strategist could not answer: {reason}")
        data = result.data
        llm = data.get("llm") or {}
        return Answer(
            text=result.output,
            grounded=data.get("grounded"),
            ungrounded=[str(u) for u in data.get("ungrounded") or []],
            tool_calls=[
                ToolCall(
                    name=str(c.get("name")),
                    arguments=dict(c.get("arguments") or {}),
                    ok=bool(c.get("ok", True)),
                    error=c.get("error"),
                )
                for c in data.get("tool_calls") or []
            ],
            models=[str(m) for m in llm.get("models") or []],
            tokens=int(llm.get("tokens") or 0),
            duration_ms=result.duration_ms,
        )


class RaceData:
    """pitwall-mcp's tools, called over streamable HTTP."""

    def __init__(self, url: str) -> None:
        self._url = url

    async def races(self, year: int) -> list[dict[str, Any]]:
        """The season's races that have data, newest first."""
        found = await self.call("list_sessions", {"year": year, "session_name": "Race", "limit": 50})
        return [s for s in found.get("sessions", []) if s.get("load_status") in LOADED]

    async def results(self, session_key: int) -> dict[str, Any]:
        """The race's classification (pitwall-mcp's get_results)."""
        return await self.call("get_results", {"session_key": session_key})

    async def stints(self, session_key: int) -> dict[str, Any]:
        """Every driver's stints and pit stops in a race (pitwall-mcp's get_stints)."""
        return await self.call("get_stints", {"session_key": session_key})

    async def gaps(self, session_key: int, driver: str) -> dict[str, Any]:
        """A driver's lap-by-lap gaps (pitwall-mcp's gap_history)."""
        return await self.call("gap_history", {"session_key": session_key, "driver": driver})

    async def ask_sql(self, question: str) -> dict[str, Any]:
        """A free question answered with one checked, read-only SQL query (pitwall-mcp's ask_sql)."""
        return await self.call("ask_sql", {"question": question})

    async def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Call one tool and return its structured result."""
        async with self._session() as session:
            result = await session.call_tool(name, arguments)
        text = " ".join(getattr(c, "text", "") for c in result.content).strip()
        if result.is_error:
            raise ServiceError(text or f"{name} failed")
        if isinstance(result.structured_content, dict):
            return result.structured_content
        try:
            parsed = json.loads(text)
        except ValueError as error:
            raise ServiceError(f"{name} did not return data") from error
        if not isinstance(parsed, dict):
            raise ServiceError(f"{name} did not return data")
        return parsed

    @asynccontextmanager
    async def _session(self) -> AsyncIterator[ClientSession]:
        answered = False
        try:
            async with (
                streamable_http_client(self._url) as (read, write),
                ClientSession(read, write) as session,
            ):
                await session.initialize()
                answered = True
                yield session
        except Exception as error:
            if answered:
                raise
            raise ServiceError(f"The race data server is not reachable at {self._url}.") from error


class Debriefs:
    """pitwall-ingest's debriefs and their review."""

    def __init__(
        self,
        base_url: str,
        *,
        token: str = "",
        timeout_s: float = 30.0,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._timeout_s = timeout_s
        self._transport = transport

    async def season(self, year: int) -> list[dict[str, Any]]:
        """One season's debriefs, without their text, newest first."""
        body = await self._send("GET", "/debriefs", params={"year": year})
        return list(body.get("debriefs", []))

    async def get(self, session_key: int) -> dict[str, Any]:
        """One debrief with its text, the agent's own text and how it was written."""
        return await self._send("GET", f"/debriefs/{session_key}")

    async def edit(self, session_key: int, markdown: str) -> dict[str, Any]:
        """Replace a draft's text."""
        return await self._send("PUT", f"/debriefs/{session_key}/text", json={"markdown": markdown})

    async def approve(self, session_key: int, by: str) -> dict[str, Any]:
        """Approve a draft's current text."""
        return await self._send("POST", f"/debriefs/{session_key}/approve", json={"by": by})

    async def reopen(self, session_key: int) -> dict[str, Any]:
        """Make an approved debrief a draft again."""
        return await self._send("POST", f"/debriefs/{session_key}/reopen")

    async def _send(self, method: str, path: str, **kwargs: Any) -> dict[str, Any]:  # noqa: ANN401
        try:
            async with httpx.AsyncClient(
                base_url=self._base_url,
                headers=self._headers,
                timeout=self._timeout_s,
                transport=self._transport,
            ) as http:
                response = await http.request(method, path, **kwargs)
        except httpx.HTTPError as error:
            raise ServiceError(f"The debrief store is not reachable at {self._base_url}.") from error
        if response.status_code == 401:
            raise ServiceError("The debrief store refused the token: set INGEST_API_TOKEN for the UI.")
        if response.status_code >= 400:
            raise ServiceError(_detail(response))
        body = response.json()
        return body if isinstance(body, dict) else {}


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except (ValueError, AttributeError):
        detail = None
    return str(detail) if detail else f"HTTP {response.status_code}"
