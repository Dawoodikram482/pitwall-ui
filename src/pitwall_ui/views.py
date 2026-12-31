"""What each tab does, as plain async functions over the three clients.

Gradio calls these (see :mod:`pitwall_ui.ui`); the tests call them with fake clients.
Each returns plain values or Gradio component updates, and turns a :class:`ServiceError`
into ``gr.Error`` so the message shows in the page.
"""

from __future__ import annotations

import difflib
from collections.abc import Awaitable
from typing import Any, Protocol

import gradio as gr
import plotly.graph_objects as go

from pitwall_ui.charts import gaps_figure, stints_figure
from pitwall_ui.clients import Answer, ServiceError
from pitwall_ui.demo import RateLimitedError, RateLimiter, SavedAnswers, visitor_id

MAX_DRIVERS = 6
"""Most drivers on the gap chart: one gap_history call each, and the chart stays readable."""

Message = dict[str, str]


class AsksStrategist(Protocol):
    """pitwall-agent (see :class:`pitwall_ui.clients.Strategist`)."""

    async def ask(self, question: str) -> Answer: ...  # noqa: D102


class ReadsRaceData(Protocol):
    """pitwall-mcp (see :class:`pitwall_ui.clients.RaceData`)."""

    async def races(self, year: int) -> list[dict[str, Any]]: ...  # noqa: D102
    async def results(self, session_key: int) -> dict[str, Any]: ...  # noqa: D102
    async def stints(self, session_key: int) -> dict[str, Any]: ...  # noqa: D102
    async def gaps(self, session_key: int, driver: str) -> dict[str, Any]: ...  # noqa: D102
    async def ask_sql(self, question: str) -> dict[str, Any]: ...  # noqa: D102


class ReviewsDebriefs(Protocol):
    """pitwall-ingest (see :class:`pitwall_ui.clients.Debriefs`)."""

    async def season(self, year: int) -> list[dict[str, Any]]: ...  # noqa: D102
    async def get(self, session_key: int) -> dict[str, Any]: ...  # noqa: D102
    async def edit(self, session_key: int, markdown: str) -> dict[str, Any]: ...  # noqa: D102
    async def approve(self, session_key: int, by: str) -> dict[str, Any]: ...  # noqa: D102
    async def reopen(self, session_key: int) -> dict[str, Any]: ...  # noqa: D102


class Views:
    """The handlers behind the four tabs."""

    def __init__(
        self,
        strategist: AsksStrategist,
        data: ReadsRaceData,
        debriefs: ReviewsDebriefs,
        *,
        reviewer: str,
        limiter: RateLimiter | None = None,
        saved: SavedAnswers | None = None,
    ) -> None:
        self.strategist = strategist
        self.data = data
        self.debriefs = debriefs
        self.reviewer = reviewer
        self.limiter = limiter
        """Set in the demo: live questions are counted per visitor and per day."""
        self.saved = saved
        """Set in the demo: real answers to the example questions, served without a model call."""

    @property
    def demo(self) -> bool:
        """True for the public demo (rate limits on)."""
        return self.limiter is not None

    async def answer(self, question: str, visitor: str) -> Answer:
        """A saved answer when there is one, else a live one (counted against the limits)."""
        if self.saved is not None and (saved := self.saved.get(question)) is not None:
            return saved
        if self.limiter is not None:
            self.limiter.take(visitor)
        return await self.strategist.ask(question)

    # --- Strategist ---------------------------------------------------------------------------

    async def ask(
        self, question: str, history: list[Message], request: gr.Request | None = None
    ) -> tuple[list[Message], list[dict[str, Any]], str]:
        """Ask the strategist; returns the chat, the tool calls behind the answer and a cleared box."""
        question = question.strip()
        if not question:
            return history, [], ""
        headers = dict(request.headers) if request is not None else {}
        host = request.client.host if request is not None and request.client is not None else None
        try:
            answer = await self.answer(question, visitor_id(headers, host))
        except RateLimitedError as limited:  # not a failure: say so in the chat, keep the conversation
            chat = [
                *history,
                {"role": "user", "content": question},
                {"role": "assistant", "content": str(limited)},
            ]
            return chat, [], question
        except ServiceError as error:
            raise gr.Error(str(error)) from error
        reply = f"{answer.text}\n\n{answer_footer(answer)}"
        chat = [*history, {"role": "user", "content": question}, {"role": "assistant", "content": reply}]
        calls = [
            {"tool": c.name, "arguments": c.arguments, "ok": c.ok, **({"error": c.error} if c.error else {})}
            for c in answer.tool_calls
        ]
        return chat, calls, ""

    # --- Race charts --------------------------------------------------------------------------

    async def races(self, year: float) -> gr.Dropdown:
        """The season's races with data, for the race picker."""
        found = await _shown(self.data.races(int(year)))
        choices = [(f"{r['event']} ({str(r['date_start'])[:10]})", r["session_key"]) for r in found]
        return gr.Dropdown(choices=choices, value=choices[0][1] if choices else None)

    async def drivers(self, session_key: int | None) -> tuple[gr.Dropdown, dict[str, Any]]:
        """The race's drivers in finishing order (the top three ticked) and its stints, kept for the chart."""
        if not session_key:
            return gr.Dropdown(choices=[], value=[], multiselect=True), {}
        stints = await _shown(self.data.stints(int(session_key)))
        results = await _shown(self.data.results(int(session_key)))
        codes = finishing_order(results, [str(d["driver"]) for d in stints.get("drivers", [])])
        return gr.Dropdown(choices=codes, value=codes[:3], multiselect=True), stints

    async def charts(
        self, session_key: int | None, drivers: list[str], stints: dict[str, Any]
    ) -> tuple[go.Figure, go.Figure]:
        """The stint chart and the gap chart for the chosen drivers."""
        if not session_key or not drivers:
            raise gr.Error("Pick a race and at least one driver.")
        chosen = drivers[:MAX_DRIVERS]
        if not stints:
            stints = await _shown(self.data.stints(int(session_key)))
        histories = [await _shown(self.data.gaps(int(session_key), d)) for d in chosen]
        return stints_figure(stints, chosen), gaps_figure(histories)

    # --- Debriefs -----------------------------------------------------------------------------

    async def season(self, year: float) -> tuple[list[list[Any]], gr.Dropdown]:
        """The season's debriefs as a table, and the picker to open one."""
        found = await _shown(self.debriefs.season(int(year)))
        rows = [
            [
                d.get("meeting_name"),
                d.get("status"),
                "yes" if d.get("edited") else "",
                f"{d['approved_by']}, {str(d['approved_at'])[:10]}" if d.get("approved_by") else "",
                "yes" if d.get("grounded") else ("no" if d.get("grounded") is False else ""),
                d.get("session_key"),
            ]
            for d in found
        ]
        choices = [(f"{d.get('meeting_name')} ({d.get('status')})", d.get("session_key")) for d in found]
        return rows, gr.Dropdown(choices=choices, value=choices[0][1] if choices else None)

    async def open_debrief(self, session_key: int | None) -> tuple[str, str, str, str]:
        """One debrief: its status line, the rendered text, the text to edit, and the changes."""
        if not session_key:
            return "", "", "", ""
        return review_panel(await _shown(self.debriefs.get(int(session_key))))

    async def save(self, session_key: int | None, markdown: str) -> tuple[str, str, str, str]:
        """Save a person's edit of a draft."""
        if not session_key:
            raise gr.Error("Open a debrief first.")
        return review_panel(await _shown(self.debriefs.edit(int(session_key), markdown)))

    async def approve(self, session_key: int | None) -> tuple[str, str, str, str]:
        """Approve the draft's current text, as the configured reviewer."""
        if not session_key:
            raise gr.Error("Open a debrief first.")
        return review_panel(await _shown(self.debriefs.approve(int(session_key), self.reviewer)))

    async def reopen(self, session_key: int | None) -> tuple[str, str, str, str]:
        """Make an approved debrief a draft again."""
        if not session_key:
            raise gr.Error("Open a debrief first.")
        return review_panel(await _shown(self.debriefs.reopen(int(session_key))))

    # --- Ask the data -------------------------------------------------------------------------

    async def ask_sql(self, question: str) -> tuple[gr.Dataframe, str, str]:
        """A free question: the rows, the SQL and a line on how it was answered."""
        question = question.strip()
        if len(question) < 3:
            raise gr.Error("Ask a question about the data, e.g. who led the most laps at Monaco in 2025?")
        answer = await _shown(self.data.ask_sql(question))
        rows = answer.get("rows", [])
        writer = "fine-tuned model" if answer.get("backend") == "finetuned" else str(answer.get("backend"))
        note = f"{answer.get('row_count', len(rows))} rows"
        if answer.get("truncated"):
            note += ", cut to the first ones"
        note += f" · written by the {writer}"
        for line in answer.get("notes", []):
            note += f"\n\n{line}"
        return gr.Dataframe(value=rows, headers=answer.get("columns", [])), str(answer.get("sql", "")), note


def finishing_order(results: dict[str, Any], drivers: list[str]) -> list[str]:
    """``drivers`` sorted by finishing position; the unclassified after, in their own order."""
    position = {
        str(r["driver"]): int(r["position"])
        for r in results.get("results", [])
        if r.get("position") is not None
    }
    return sorted(drivers, key=lambda d: (position.get(d, 10_000), drivers.index(d)))


def answer_footer(answer: Answer) -> str:
    """The line under an answer: grounded or not, the tools used, the time."""
    if answer.grounded:
        check = "**Grounded:** every number checked against the tool results"
    elif answer.grounded is False:
        unchecked = ", ".join(answer.ungrounded[:5]) or "some numbers"
        check = f"**Not fully grounded:** not found in the tool results: {unchecked}"
    else:
        check = "**Not checked**"
    tools = ", ".join(dict.fromkeys(c.name for c in answer.tool_calls)) or "none"
    took = f"{answer.duration_ms / 1000:.1f} s"
    if answer.saved:
        took = f"saved answer ({answer.saved}, took {took}), no model call now"
    return f"<sub>{check} · tools: {tools} · {took}</sub>"


def review_panel(debrief: dict[str, Any]) -> tuple[str, str, str, str]:
    """A debrief's status line, rendered text, editable text and changes from the agent's text."""
    status = str(debrief.get("status"))
    parts = [f"**{debrief.get('title')}** · {status}"]
    if debrief.get("approved_by"):
        parts.append(f"approved by {debrief['approved_by']} on {str(debrief.get('approved_at'))[:10]}")
    if debrief.get("edited"):
        parts.append("edited by a person: the grounding check covered the agent's text, not the edits")
    elif debrief.get("grounded") is not None:
        parts.append("grounded" if debrief["grounded"] else "not fully grounded")
    if status not in ("draft", "approved"):
        parts.append("nothing to review yet" if status == "writing" else f"error: {debrief.get('error')}")
    markdown = str(debrief.get("markdown") or "")
    return " · ".join(parts), markdown, markdown, changes(debrief.get("agent_markdown"), markdown)


def changes(agent: str | None, current: str) -> str:
    """A unified diff from the agent's text to the current one, or a note that there is none."""
    if not agent or agent == current:
        return "No changes: this is the agent's text."
    diff = difflib.unified_diff(
        agent.splitlines(), current.splitlines(), fromfile="agent", tofile="current", lineterm=""
    )
    return "\n".join(diff)


async def _shown[T](work: Awaitable[T]) -> T:
    """``work``'s result, with a ServiceError shown in the page."""
    try:
        return await work
    except ServiceError as error:
        raise gr.Error(str(error)) from error
