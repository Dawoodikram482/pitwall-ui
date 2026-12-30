"""Plotly figures from pitwall-mcp's tool results: pure functions, no I/O.

- :func:`stints_figure`: one bar per stint, a row per driver in finishing order (or the
  order given), coloured by compound, with each pit stop marked.
- :func:`gaps_figure`: each driver's gap to the leader, lap by lap, with pit laps marked
  and safety car and VSC laps shaded, so an undercut or a lost race under the safety car
  shows at a glance.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Any

import plotly.graph_objects as go
from plotly.colors import qualitative

COMPOUND_COLOURS = {
    "SOFT": "#d62728",
    "MEDIUM": "#f2c500",
    "HARD": "#bdbdbd",
    "INTERMEDIATE": "#2ca02c",
    "WET": "#1f77b4",
}
UNKNOWN_COMPOUND = "#7f7f7f"
DRIVER_COLOURS = qualitative.D3
"""One colour per driver on the gap chart, for the line and its pit markers alike."""
LAYOUT: dict[str, Any] = {
    "template": "plotly_white",
    "margin": {"l": 60, "r": 20, "t": 60, "b": 50},
    "legend": {"orientation": "h", "y": -0.18},
}


def stints_figure(stints: dict[str, Any], drivers: Sequence[str] = ()) -> go.Figure:
    """Tyre strategies as horizontal bars (``get_stints`` result).

    Args:
        stints: pitwall-mcp's ``get_stints`` result for a race.
        drivers: Three-letter codes to show, top to bottom; every driver when empty.
    """
    rows = list(stints.get("drivers", []))
    if drivers:
        wanted = [d.upper() for d in drivers]
        rows = sorted((r for r in rows if r.get("driver") in wanted), key=lambda r: wanted.index(r["driver"]))
    session = stints.get("session", {})
    figure = go.Figure()
    shown: set[str] = set()
    for row in rows:
        for stint in row.get("stints", []):
            compound = (stint.get("compound") or "UNKNOWN").upper()
            first = int(stint.get("lap_start") or 1)
            laps = int(stint.get("laps") or 1)
            age = stint.get("tyre_age_at_start")
            figure.add_trace(
                go.Bar(
                    x=[laps],
                    y=[row.get("driver")],
                    base=[first - 1],
                    orientation="h",
                    marker={"color": COMPOUND_COLOURS.get(compound, UNKNOWN_COMPOUND), "line": {"width": 1}},
                    name=compound.title(),
                    legendgroup=compound,
                    showlegend=compound not in shown,
                    hovertemplate=(
                        f"{row.get('driver')} stint {stint.get('stint_number')}: {compound.title()}<br>"
                        f"laps {first} to {stint.get('lap_end')} ({laps} laps)"
                        + (f"<br>tyres {age} laps old when fitted" if age else "<br>new tyres")
                        + "<extra></extra>"
                    ),
                )
            )
            shown.add(compound)
        stops = row.get("pit_stops", [])
        if stops:
            figure.add_trace(
                go.Scatter(
                    x=[s.get("lap") for s in stops],
                    y=[row.get("driver")] * len(stops),
                    mode="markers",
                    marker={"symbol": "line-ns-open", "size": 18, "color": "black"},
                    name="Pit stop",
                    legendgroup="pit",
                    showlegend="pit" not in shown,
                    customdata=[
                        [_seconds(s.get("stop_duration_s")), _seconds(s.get("lane_duration_s"))]
                        for s in stops
                    ],
                    hovertemplate="Pit stop, lap %{x}<br>stationary %{customdata[0]}<br>pit lane "
                    "%{customdata[1]}<extra></extra>",
                )
            )
            shown.add("pit")
    figure.update_layout(
        **LAYOUT,
        title=f"Tyre strategies: {_title(session)}",
        barmode="overlay",
        xaxis_title="Lap",
        yaxis={"autorange": "reversed", "title": None},
        height=max(320, 60 + 28 * len(rows)),
    )
    return figure


def gaps_figure(histories: Sequence[dict[str, Any]]) -> go.Figure:
    """Gaps to the leader by lap (``gap_history`` results, one per driver)."""
    figure = go.Figure()
    for index, history in enumerate(histories):
        laps = [p for p in history.get("laps", []) if p.get("gap_to_leader_s") is not None]
        driver = history.get("driver")
        colour = DRIVER_COLOURS[index % len(DRIVER_COLOURS)]
        figure.add_trace(
            go.Scatter(
                x=[p["lap"] for p in laps],
                y=[p["gap_to_leader_s"] for p in laps],
                mode="lines",
                name=driver,
                legendgroup=driver,
                line={"color": colour, "width": 2},
                customdata=[[p.get("position"), p.get("compound") or "", p.get("tyre_age")] for p in laps],
                hovertemplate=f"{driver} lap %{{x}}: %{{y:.1f}} s behind the leader<br>P%{{customdata[0]}}, "
                "%{customdata[1]} (%{customdata[2]} laps)<extra></extra>",
            )
        )
        pits = [p for p in laps if p.get("pit_in")]
        if pits:
            figure.add_trace(
                go.Scatter(
                    x=[p["lap"] for p in pits],
                    y=[p["gap_to_leader_s"] for p in pits],
                    mode="markers",
                    marker={"symbol": "triangle-down", "size": 11, "color": colour},
                    name=f"{driver} pits",
                    legendgroup=driver,
                    showlegend=False,
                    hovertemplate=f"{driver} pits at the end of lap %{{x}}<extra></extra>",
                )
            )
    for kind, start, end in neutralised(histories[0].get("laps", []) if histories else []):
        figure.add_vrect(
            x0=start - 0.5,
            x1=end + 0.5,
            fillcolor="#f2c500" if kind == "SC" else "#ffe680",
            opacity=0.25,
            line_width=0,
            annotation_text=kind,
            annotation_position="top left",
        )
    session = histories[0].get("session", {}) if histories else {}
    figure.update_layout(
        **LAYOUT,
        title=f"Gap to the leader: {_title(session)}",
        xaxis_title="Lap",
        yaxis={"title": "Seconds behind the leader", "autorange": "reversed"},
        height=480,
        hovermode="x unified",
    )
    return figure


def neutralised(laps: Sequence[dict[str, Any]]) -> list[tuple[str, int, int]]:
    """The runs of safety car and VSC laps, as ``(kind, first lap, last lap)``."""
    spans: list[tuple[str, int, int]] = []
    for point in laps:
        kind = point.get("safety_car")
        lap = int(point.get("lap", 0))
        if not kind:
            continue
        if spans and spans[-1][0] == kind and spans[-1][2] == lap - 1:
            spans[-1] = (kind, spans[-1][1], lap)
        else:
            spans.append((kind, lap, lap))
    return spans


def _title(session: dict[str, Any]) -> str:
    year, event = session.get("year"), session.get("event")
    return f"{year} {event}" if year and event else "race"


def _seconds(value: float | None) -> str:
    return f"{value:.1f} s" if value is not None else "not timed"
