"""Fake services and sample tool results, shaped like pitwall-mcp, pitwall-agent and ingest."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from pitwall_ui.clients import Answer, ServiceError, ToolCall

SESSION = {"session_key": 9998, "year": 2025, "event": "Monaco Grand Prix", "session_name": "Race",
           "date_start": "2025-05-25T13:00:00Z", "load_status": "loaded"}  # fmt: skip
STINTS = {
    "session": SESSION,
    "drivers": [
        {
            "driver_number": 4, "driver": "NOR", "name": "Lando NORRIS", "team": "McLaren",
            "stints": [
                {"stint_number": 1, "compound": "MEDIUM", "lap_start": 1, "lap_end": 20, "laps": 20,
                 "tyre_age_at_start": 0, "tyre_age_at_end": 20},
                {"stint_number": 2, "compound": "HARD", "lap_start": 21, "lap_end": 78, "laps": 58,
                 "tyre_age_at_start": 3, "tyre_age_at_end": 61},
            ],
            "pit_stops": [{"lap": 20, "stop_duration_s": 2.4, "lane_duration_s": 21.9}],
        },
        {
            "driver_number": 16, "driver": "LEC", "name": "Charles LECLERC", "team": "Ferrari",
            "stints": [{"stint_number": 1, "compound": "SOFT", "lap_start": 1, "lap_end": 78, "laps": 78,
                        "tyre_age_at_start": None, "tyre_age_at_end": None}],
            "pit_stops": [{"lap": 30, "stop_duration_s": None, "lane_duration_s": None}],
        },
        {"driver_number": 81, "driver": "PIA", "name": "Oscar PIASTRI", "team": "McLaren",
         "stints": [{"stint_number": 1, "compound": None, "lap_start": 1, "lap_end": 78, "laps": 78}],
         "pit_stops": []},
    ],
}  # fmt: skip


def gaps(driver: str, offset: float = 0.0) -> dict[str, Any]:
    laps = [
        {"lap": 1, "position": 1, "gap_to_leader_s": 0.0 + offset, "compound": "MEDIUM", "tyre_age": 1},
        {"lap": 2, "position": 1, "gap_to_leader_s": 0.5 + offset, "safety_car": "SC"},
        {"lap": 3, "position": 1, "gap_to_leader_s": 1.0 + offset, "safety_car": "SC", "pit_in": True},
        {"lap": 4, "position": 2, "gap_to_leader_s": None, "laps_down": 1},
        {"lap": 5, "position": 1, "gap_to_leader_s": 2.0 + offset, "safety_car": "VSC"},
    ]
    return {"session": SESSION, "driver": driver, "laps": laps, "truncated": False}


DEBRIEF = {
    "session_key": 9998, "meeting_name": "Monaco Grand Prix", "year": 2025, "status": "draft",
    "title": "2025 Monaco Grand Prix: race debrief", "markdown": "# Monaco\n\nNorris won.\n",
    "agent_markdown": "# Monaco\n\nNorris won.\n", "edited": False, "grounded": True,
    "approved_by": None, "approved_at": None, "error": None,
}  # fmt: skip


@dataclass
class FakeStrategist:
    answer: Answer | Exception = field(
        default_factory=lambda: Answer(
            text="Norris won from pole.",
            grounded=True,
            tool_calls=[
                ToolCall("get_results", {"session_key": 9998}, True),
                ToolCall("get_stints", {}, True),
            ],
            duration_ms=4200.0,
        )
    )
    asked: list[str] = field(default_factory=list)

    async def ask(self, question: str) -> Answer:
        self.asked.append(question)
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@dataclass
class FakeData:
    fail: bool = False
    gap_calls: list[str] = field(default_factory=list)

    def _check(self) -> None:
        if self.fail:
            raise ServiceError("The race data server is not reachable at http://mcp:8000/mcp.")

    async def races(self, year: int) -> list[dict[str, Any]]:
        self._check()
        return [SESSION] if year == 2025 else []

    async def results(self, session_key: int) -> dict[str, Any]:
        self._check()
        rows = [
            {"driver": "LEC", "position": 1},
            {"driver": "NOR", "position": 2},
            {"driver": "PIA", "position": None},
        ]
        return {"session": SESSION, "results": rows}

    async def stints(self, session_key: int) -> dict[str, Any]:
        self._check()
        return STINTS

    async def gaps(self, session_key: int, driver: str) -> dict[str, Any]:
        self._check()
        self.gap_calls.append(driver)
        return gaps(driver)

    async def ask_sql(self, question: str) -> dict[str, Any]:
        self._check()
        return {"question": question, "sql": "SELECT 1 FROM laps", "columns": ["driver", "laps_led"],
                "rows": [["NOR", 78]], "row_count": 1, "truncated": False, "backend": "finetuned",
                "notes": ["Rows are real data."]}  # fmt: skip


@dataclass
class FakeDebriefs:
    store: dict[int, dict[str, Any]] = field(default_factory=lambda: {9998: dict(DEBRIEF)})

    async def season(self, year: int) -> list[dict[str, Any]]:
        return [d for d in self.store.values() if d["year"] == year]

    async def get(self, session_key: int) -> dict[str, Any]:
        if session_key not in self.store:
            raise ServiceError(f"no debrief for session {session_key}")
        return self.store[session_key]

    async def edit(self, session_key: int, markdown: str) -> dict[str, Any]:
        found = await self.get(session_key)
        if found["status"] != "draft":
            raise ServiceError("cannot edit a debrief that is approved; only a draft one")
        found.update(markdown=markdown, edited=markdown != found["agent_markdown"])
        return found

    async def approve(self, session_key: int, by: str) -> dict[str, Any]:
        found = await self.get(session_key)
        found.update(status="approved", approved_by=by, approved_at="2026-12-30T10:00:00+00:00")
        return found

    async def reopen(self, session_key: int) -> dict[str, Any]:
        found = await self.get(session_key)
        found.update(status="draft", approved_by=None, approved_at=None)
        return found
