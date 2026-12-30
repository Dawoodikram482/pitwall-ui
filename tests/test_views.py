import gradio as gr
import pytest

from pitwall_ui.clients import Answer, ServiceError
from pitwall_ui.views import MAX_DRIVERS, Views, answer_footer, changes, review_panel
from tests.fakes import DEBRIEF, STINTS, FakeData, FakeDebriefs, FakeStrategist

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend() -> str:
    return "asyncio"


def views(**kwargs: object) -> Views:
    return Views(
        kwargs.get("strategist", FakeStrategist()),  # type: ignore[arg-type]
        kwargs.get("data", FakeData()),  # type: ignore[arg-type]
        kwargs.get("debriefs", FakeDebriefs()),  # type: ignore[arg-type]
        reviewer="dawood",
    )


async def test_the_chat_gets_the_answer_and_how_it_was_reached() -> None:
    strategist = FakeStrategist()
    chat, calls, box = await views(strategist=strategist).ask("  Why did Norris win Monaco?  ", [])
    assert strategist.asked == ["Why did Norris win Monaco?"]
    assert chat[0] == {"role": "user", "content": "Why did Norris win Monaco?"}
    assert chat[1]["role"] == "assistant"
    assert chat[1]["content"].startswith("Norris won from pole.")
    assert "**Grounded:**" in chat[1]["content"]
    assert "get_results, get_stints" in chat[1]["content"]
    assert calls[0] == {"tool": "get_results", "arguments": {"session_key": 9998}, "ok": True}
    assert box == ""
    assert await views().ask("   ", chat) == (chat, [], "")


async def test_a_strategist_failure_shows_in_the_page() -> None:
    failing = FakeStrategist(answer=ServiceError("The strategist could not answer: llm_unavailable"))
    with pytest.raises(gr.Error, match="llm_unavailable"):
        await views(strategist=failing).ask("Who won?", [])


def test_the_footer_says_what_was_checked() -> None:
    unchecked = Answer(text="x", grounded=False, ungrounded=["12.3", "4"], duration_ms=1500)
    assert "not found in the tool results: 12.3, 4" in answer_footer(unchecked)
    assert "tools: none · 1.5 s" in answer_footer(unchecked)
    assert "**Not checked**" in answer_footer(Answer(text="x", grounded=None))


async def test_races_drivers_and_charts() -> None:
    data = FakeData()
    view = views(data=data)
    picker = await view.races(2025.0)
    assert picker.choices == [("Monaco Grand Prix (2025-05-25)", 9998)]
    assert picker.value == 9998
    assert (await view.races(2030)).value is None

    drivers, stints = await view.drivers(9998)
    assert drivers.choices == [("LEC", "LEC"), ("NOR", "NOR"), ("PIA", "PIA")], "finishing order"
    assert drivers.value == ["LEC", "NOR", "PIA"]
    assert stints is STINTS
    empty, nothing = await view.drivers(None)
    assert (empty.value, nothing) == ([], {})

    stint_chart, gap_chart = await view.charts(9998, ["NOR", "LEC"], {})
    assert data.gap_calls == ["NOR", "LEC"]
    assert {t.y[0] for t in stint_chart.data if t.type == "bar"} == {"NOR", "LEC"}
    assert [t.name for t in gap_chart.data if t.mode == "lines"] == ["NOR", "LEC"]


async def test_charts_need_a_race_and_drivers_and_cap_the_drivers() -> None:
    data = FakeData()
    with pytest.raises(gr.Error, match="Pick a race"):
        await views(data=data).charts(None, ["NOR"], {})
    with pytest.raises(gr.Error, match="Pick a race"):
        await views(data=data).charts(9998, [], {})
    await views(data=data).charts(9998, [f"D{n}" for n in range(10)], STINTS)
    assert len(data.gap_calls) == MAX_DRIVERS


async def test_an_unreachable_data_server_shows_in_the_page() -> None:
    with pytest.raises(gr.Error, match="not reachable"):
        await views(data=FakeData(fail=True)).races(2025)


async def test_review_a_debrief_end_to_end() -> None:
    view = views()
    rows, picker = await view.season(2025)
    assert rows == [["Monaco Grand Prix", "draft", "", "", "yes", 9998]]
    assert picker.value == 9998

    status, rendered, editor, diff = await view.open_debrief(9998)
    assert status == "**2025 Monaco Grand Prix: race debrief** · draft · grounded"
    assert rendered == editor == DEBRIEF["markdown"]
    assert diff == "No changes: this is the agent's text."

    status, _, _, diff = await view.save(9998, "# Monaco\n\nNorris won from pole.\n")
    assert "edited by a person" in status
    assert "-Norris won." in diff
    assert "+Norris won from pole." in diff

    status, *_ = await view.approve(9998)
    assert "approved · approved by dawood on 2026-12-30" in status
    rows, _ = await view.season(2025)
    assert rows[0][1:4] == ["approved", "yes", "dawood, 2026-12-30"]
    with pytest.raises(gr.Error, match="only a draft"):
        await view.save(9998, "again")

    status, *_ = await view.reopen(9998)
    assert "· draft ·" in status


async def test_review_needs_an_open_debrief() -> None:
    view = views()
    assert await view.open_debrief(None) == ("", "", "", "")
    for step in (view.approve, view.reopen):
        with pytest.raises(gr.Error, match="Open a debrief"):
            await step(None)
    with pytest.raises(gr.Error, match="Open a debrief"):
        await view.save(None, "x")
    with pytest.raises(gr.Error, match="no debrief"):
        await view.open_debrief(1)


def test_the_panel_explains_writing_and_failed_debriefs() -> None:
    assert "nothing to review yet" in review_panel({**DEBRIEF, "status": "writing", "grounded": None})[0]
    failed = review_panel(
        {**DEBRIEF, "status": "failed", "error": "boom", "grounded": None, "markdown": None}
    )
    assert "error: boom" in failed[0]
    assert failed[1] == ""
    assert "not fully grounded" in review_panel({**DEBRIEF, "grounded": False})[0]
    assert changes(None, "x") == "No changes: this is the agent's text."


async def test_ask_the_data() -> None:
    table, sql, note = await views().ask_sql("  who led the most laps?  ")
    assert table.value["headers"] == ["driver", "laps_led"]
    assert table.value["data"] == [["NOR", 78]]
    assert sql == "SELECT 1 FROM laps"
    assert note.startswith("1 rows · written by the fine-tuned model")
    assert "Rows are real data." in note
    with pytest.raises(gr.Error, match="Ask a question"):
        await views().ask_sql(" ? ")
