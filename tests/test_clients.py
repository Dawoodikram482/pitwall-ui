"""The clients against their real protocols: the agent contract, ingest's HTTP API and MCP."""

import json
import socket
import threading
import time
from collections.abc import Iterator
from typing import Any

import httpx
import pytest
import uvicorn
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from pitwall_ui.clients import Debriefs, RaceData, ServiceError, Strategist

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def agent(response: httpx.Response | Exception, seen: list[httpx.Request] | None = None) -> Strategist:
    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if isinstance(response, Exception):
            raise response
        return response

    http = httpx.AsyncClient(base_url="http://agent:8000", transport=httpx.MockTransport(handle))
    return Strategist("http://agent:8000", http=http)


RUN = {
    "request_id": "r1", "skill": "strategy.ask", "status": "completed", "output": "Norris won.",
    "data": {"grounded": False, "ungrounded": ["12.3"], "tool_calls": [
        {"name": "get_results", "arguments": {"session_key": 9998}, "ok": True, "error": None},
        {"name": "gap_history", "arguments": {}, "ok": False, "error": "unknown driver"}],
        "llm": {"calls": 3, "tokens": 5400, "models": ["groq/openai/gpt-oss-120b"]}},
    "agent": "pitwall-agent/0.6.2", "duration_ms": 8100.0,
}  # fmt: skip


async def test_the_strategist_answer_is_read_from_the_contract() -> None:
    seen: list[httpx.Request] = []
    answer = await agent(httpx.Response(200, json=RUN), seen).ask("Why did Norris win Monaco?")
    body = json.loads(seen[0].content)
    assert seen[0].url.path == "/v1/run"
    assert (body["skill"], body["input"]) == ("strategy.ask", "Why did Norris win Monaco?")
    assert (answer.text, answer.grounded, answer.ungrounded) == ("Norris won.", False, ["12.3"])
    assert [(c.name, c.ok, c.error) for c in answer.tool_calls] == [
        ("get_results", True, None),
        ("gap_history", False, "unknown driver"),
    ]
    assert (answer.tokens, answer.models, answer.duration_ms) == (5400, ["groq/openai/gpt-oss-120b"], 8100.0)


async def test_strategist_failures_are_explained() -> None:
    failed = {**RUN, "status": "failed", "output": "", "data": {},
              "error": {"code": "llm_unavailable", "message": "every model is rate limited"}}  # fmt: skip
    with pytest.raises(ServiceError, match="could not answer: every model is rate limited"):
        await agent(httpx.Response(200, json=failed)).ask("q?")
    with pytest.raises(ServiceError, match="not reachable"):
        await agent(httpx.ConnectError("refused")).ask("q?")


def ingest(responses: dict[tuple[str, str], httpx.Response], seen: list[httpx.Request]) -> Debriefs:
    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return responses.get((request.method, request.url.path), httpx.Response(404, json={"detail": "nope"}))

    return Debriefs("http://ingest:8000/", token="t0k", transport=httpx.MockTransport(handle))  # noqa: S106


async def test_debrief_review_calls_ingest_with_the_token() -> None:
    seen: list[httpx.Request] = []
    one = {"session_key": 9998, "status": "approved"}
    client = ingest(
        {
            ("GET", "/debriefs"): httpx.Response(200, json={"year": 2025, "debriefs": [one]}),
            ("GET", "/debriefs/9998"): httpx.Response(200, json=one),
            ("PUT", "/debriefs/9998/text"): httpx.Response(200, json=one),
            ("POST", "/debriefs/9998/approve"): httpx.Response(200, json=one),
            ("POST", "/debriefs/9998/reopen"): httpx.Response(200, json=one),
        },
        seen,
    )
    assert await client.season(2025) == [one]
    assert seen[0].url.params["year"] == "2025"
    assert await client.get(9998) == one
    await client.edit(9998, "# New\n")
    assert json.loads(seen[-1].content) == {"markdown": "# New\n"}
    await client.approve(9998, "dawood")
    assert json.loads(seen[-1].content) == {"by": "dawood"}
    await client.reopen(9998)
    assert all(r.headers["authorization"] == "Bearer t0k" for r in seen)


async def test_ingest_errors_are_explained() -> None:
    seen: list[httpx.Request] = []
    client = ingest(
        {
            ("PUT", "/debriefs/1/text"): httpx.Response(
                409, json={"detail": "cannot edit a debrief that is approved"}
            ),
            ("POST", "/debriefs/1/approve"): httpx.Response(401, json={"detail": "x"}),
            ("POST", "/debriefs/1/reopen"): httpx.Response(500, text="oops"),
        },
        seen,
    )
    with pytest.raises(ServiceError, match="cannot edit a debrief that is approved"):
        await client.edit(1, "x")
    with pytest.raises(ServiceError, match="set INGEST_API_TOKEN"):
        await client.approve(1, "x")
    with pytest.raises(ServiceError, match="HTTP 500"):
        await client.reopen(1)
    with pytest.raises(ServiceError, match="nope"):
        await client.get(2)

    def refuse(_: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    down = Debriefs("http://ingest:8000", transport=httpx.MockTransport(refuse))
    with pytest.raises(ServiceError, match="not reachable"):
        await down.season(2025)


# --- MCP: a small real server over streamable HTTP --------------------------------------------


def fake_pitwall() -> MCPServer[Any]:
    server: MCPServer[Any] = MCPServer("fake-pitwall")

    @server.tool()
    def list_sessions(year: int, session_name: str, limit: int) -> dict[str, Any]:
        sessions = [
            {"session_key": 2, "event": "Monaco Grand Prix", "load_status": "loaded"},
            {"session_key": 3, "event": "Spanish Grand Prix", "load_status": "pending"},
            {"session_key": 4, "event": "Italian Grand Prix", "load_status": "partial"},
        ]
        return {"sessions": sessions if (year, session_name, limit) == (2025, "Race", 50) else []}

    @server.tool()
    def get_results(session_key: int) -> dict[str, Any]:
        return {"results": [{"driver": "NOR", "position": 1}], "session": session_key}

    @server.tool()
    def get_stints(session_key: int) -> dict[str, Any]:
        return {"drivers": [{"driver": "NOR", "session": session_key}]}

    @server.tool()
    def gap_history(session_key: int, driver: str) -> dict[str, Any]:
        if driver == "XXX":
            raise ToolError("unknown driver XXX")
        return {"driver": driver, "laps": [{"lap": 1, "session": session_key}]}

    @server.tool()
    def ask_sql(question: str) -> dict[str, Any]:
        return {"question": question, "rows": [["NOR", 52]]}

    return server


@pytest.fixture(scope="module")
def mcp_url() -> Iterator[str]:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = int(sock.getsockname()[1])
    config = uvicorn.Config(
        fake_pitwall().streamable_http_app(), host="127.0.0.1", port=port, log_level="error"
    )
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    for _ in range(100):
        if server.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}/mcp"
    server.should_exit = True
    thread.join(timeout=5)


async def test_race_data_over_real_mcp(mcp_url: str) -> None:
    data = RaceData(mcp_url)
    assert [r["session_key"] for r in await data.races(2025)] == [2, 4], "only races with data"
    assert (await data.stints(2))["drivers"][0] == {"driver": "NOR", "session": 2}
    assert (await data.results(2))["results"] == [{"driver": "NOR", "position": 1}]
    assert (await data.gaps(2, "NOR"))["laps"] == [{"lap": 1, "session": 2}]
    assert (await data.ask_sql("who won?"))["rows"] == [["NOR", 52]]


async def test_mcp_errors_are_explained(mcp_url: str) -> None:
    with pytest.raises(ServiceError, match="unknown driver XXX"):
        await RaceData(mcp_url).gaps(2, "XXX")
    with pytest.raises(ServiceError, match=r"not reachable at http://127\.0\.0\.1:1/mcp"):
        await RaceData("http://127.0.0.1:1/mcp").races(2025)
