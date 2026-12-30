from pitwall_ui.charts import COMPOUND_COLOURS, UNKNOWN_COMPOUND, gaps_figure, neutralised, stints_figure
from tests.fakes import STINTS, gaps


def test_stints_are_bars_from_the_first_lap_coloured_by_compound() -> None:
    figure = stints_figure(STINTS, ["lec", "NOR"])
    bars = [t for t in figure.data if t.type == "bar"]
    assert [(b.y[0], b.base[0], b.x[0]) for b in bars] == [("LEC", 0, 78), ("NOR", 0, 20), ("NOR", 20, 58)]
    assert bars[0].marker.color == COMPOUND_COLOURS["SOFT"]
    assert [b.showlegend for b in bars] == [True, True, True], "one legend entry per compound"
    assert "3 laps old" in bars[2].hovertemplate
    assert "new tyres" in bars[1].hovertemplate
    stops = [t for t in figure.data if t.type == "scatter"]
    assert [list(s.x) for s in stops] == [[30], [20]]
    assert stops[0].customdata[0] == ["not timed", "not timed"]
    assert stops[1].customdata[0] == ["2.4 s", "21.9 s"]
    assert figure.layout.title.text == "Tyre strategies: 2025 Monaco Grand Prix"


def test_every_driver_when_none_chosen_and_unknown_compounds_are_grey() -> None:
    figure = stints_figure(STINTS)
    assert {t.y[0] for t in figure.data if t.type == "bar"} == {"NOR", "LEC", "PIA"}
    unknown = next(t for t in figure.data if t.type == "bar" and t.y[0] == "PIA")
    assert unknown.marker.color == UNKNOWN_COMPOUND
    assert stints_figure({}).layout.title.text == "Tyre strategies: race"


def test_gaps_skip_lapped_laps_and_mark_pits_and_safety_cars() -> None:
    figure = gaps_figure([gaps("NOR"), gaps("LEC", 3.0)])
    lines = [t for t in figure.data if t.mode == "lines"]
    assert [t.name for t in lines] == ["NOR", "LEC"]
    assert list(lines[0].x) == [1, 2, 3, 5], "lap 4 was a lap down: no gap"
    assert list(lines[1].y) == [3.0, 3.5, 4.0, 5.0]
    pits = [t for t in figure.data if t.mode == "markers"]
    assert [list(p.x) for p in pits] == [[3], [3]]
    assert [p.marker.color for p in pits] == [t.line.color for t in lines], "a driver's pits in its colour"
    assert not any(p.showlegend for p in pits)
    shaded = list(figure.layout.shapes)
    assert [(s.x0, s.x1) for s in shaded] == [(1.5, 3.5), (4.5, 5.5)]
    assert figure.layout.yaxis.autorange == "reversed", "the leader at the top"


def test_safety_car_runs() -> None:
    laps = [{"lap": n, "safety_car": k} for n, k in [(1, None), (2, "SC"), (3, "SC"), (4, "VSC"), (6, "VSC")]]
    assert neutralised(laps) == [("SC", 2, 3), ("VSC", 4, 4), ("VSC", 6, 6)]
    assert gaps_figure([]).layout.title.text == "Gap to the leader: race"
