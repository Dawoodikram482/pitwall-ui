"""The FastAPI back end: health, a small JSON API, and the Gradio page at ``/``."""

from __future__ import annotations

from typing import Annotated, Any

import gradio as gr
from fastapi import Body, FastAPI, HTTPException, Query

from pitwall_ui import __version__
from pitwall_ui.clients import Debriefs, RaceData, ServiceError, Strategist
from pitwall_ui.config import Settings
from pitwall_ui.ui import build
from pitwall_ui.views import Views


def views_for(settings: Settings) -> Views:
    """The handlers, wired to the services the settings name."""
    return Views(
        Strategist(settings.agent_url, timeout_s=settings.agent_timeout_s),
        RaceData(settings.mcp_url),
        Debriefs(settings.ingest_url, token=settings.ingest_api_token.get_secret_value()),
        reviewer=settings.reviewer,
    )


def create_app(views: Views, *, this_year: int | None = None) -> FastAPI:
    """The app: ``/health``, ``/api/...`` for scripts and the demo, and the page at ``/``."""
    app = FastAPI(title="pitwall-ui", version=__version__)

    async def guarded(work: Any) -> Any:  # noqa: ANN401 - any service result
        try:
            return await work
        except ServiceError as error:
            raise HTTPException(502, str(error)) from error

    @app.get("/health", tags=["ops"])
    def health() -> dict[str, str]:
        """Liveness: the UI is up."""
        return {"status": "ok", "version": __version__}

    @app.post("/api/ask", tags=["api"])
    async def ask(
        question: Annotated[str, Body(embed=True, min_length=3, max_length=2000)],
    ) -> dict[str, Any]:
        """The strategist's answer, its grounding check and the tools it used."""
        answer = await guarded(views.strategist.ask(question))
        return {
            "answer": answer.text,
            "grounded": answer.grounded,
            "ungrounded": answer.ungrounded,
            "tools": [c.name for c in answer.tool_calls],
            "duration_ms": answer.duration_ms,
        }

    @app.get("/api/races", tags=["api"])
    async def races(year: Annotated[int, Query(ge=2023, le=2100)]) -> list[dict[str, Any]]:
        """A season's races that have data."""
        found: list[dict[str, Any]] = await guarded(views.data.races(year))
        return found

    @app.get("/api/races/{session_key}/charts", tags=["api"])
    async def charts(session_key: int, drivers: Annotated[str, Query(min_length=3)]) -> dict[str, Any]:
        """The stint and gap charts as Plotly JSON, for ``drivers`` (comma-separated codes)."""
        codes = [d.strip().upper() for d in drivers.split(",") if d.strip()]
        try:
            stints, gaps = await views.charts(session_key, codes, {})
        except gr.Error as error:
            raise HTTPException(502, str(error)) from error
        return {"stints": stints.to_plotly_json(), "gaps": gaps.to_plotly_json()}

    @app.get("/api/debriefs", tags=["api"])
    async def debriefs(year: Annotated[int, Query(ge=2023, le=2100)]) -> list[dict[str, Any]]:
        """A season's debriefs and their review state."""
        found: list[dict[str, Any]] = await guarded(views.debriefs.season(year))
        return found

    mounted: FastAPI = gr.mount_gradio_app(
        app,
        build(views, this_year=this_year),
        path="/",
        footer_links=[],
        theme=gr.themes.Soft(primary_hue="red"),
    )
    return mounted
