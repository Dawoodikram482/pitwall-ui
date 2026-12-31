"""The public demo (PW-29): rate limits, saved answers, published debriefs, the demo page."""

import json
from pathlib import Path

import gradio as gr
import pytest
from fastapi.testclient import TestClient

from pitwall_ui.app import create_app, views_for
from pitwall_ui.config import Settings
from pitwall_ui.demo import PublishedDebriefs, RateLimitedError, RateLimiter, SavedAnswers, visitor_id
from pitwall_ui.views import Views
from tests.fakes import FakeData, FakeStrategist

pytestmark = pytest.mark.anyio

DEMO = Path(__file__).parents[1] / "demo"
APPROVED = (
    "# 2026 Mexico City Grand Prix: race debrief\n\n"
    "_Written by Pit Wall on 2026-12-31 from race session 11404, "
    "reviewed and approved by dawood on 2026-12-31. "
    "Every number in the agent's text was checked against the race data, "
    "except where a section says otherwise._\n\n## Result\n\nVER won.\n"
)


class Clock:
    def __init__(self, t: float = 1_798_675_200.0) -> None:  # 2027-01-01 00:00 UTC
        self.t = t

    def __call__(self) -> float:
        return self.t


def test_a_visitor_gets_five_an_hour_counted_over_a_sliding_hour() -> None:
    clock = Clock()
    limits = RateLimiter(per_visitor_per_hour=5, per_day=100, clock=clock)
    for _ in range(5):
        limits.take("1.2.3.4")
        clock.t += 60
    with pytest.raises(RateLimitedError, match="next one opens in about 56 min"):
        limits.take("1.2.3.4")
    limits.take("5.6.7.8")  # someone else is not affected
    clock.t += 56 * 60
    limits.take("1.2.3.4")  # the first question is over an hour old
    assert limits.left_today() == 93


def test_the_demo_stops_at_its_daily_budget_and_opens_again_at_midnight_utc() -> None:
    clock = Clock(1_798_675_200.0 + 23 * 3600)  # 23:00 UTC
    limits = RateLimiter(per_visitor_per_hour=5, per_day=3, clock=clock)
    for visitor in ("a", "b", "c"):
        limits.take(visitor)
    with pytest.raises(RateLimitedError, match="its 3 live questions for today"):
        limits.take("d")
    assert limits.left_today() == 0
    clock.t += 3600  # midnight
    assert limits.left_today() == 3
    limits.take("d")


def test_the_visitor_is_the_first_forwarded_address() -> None:
    assert visitor_id({"x-forwarded-for": "10.0.0.1, 172.16.0.1"}, "127.0.0.1") == "10.0.0.1"
    assert visitor_id({}, "127.0.0.1") == "127.0.0.1"
    assert visitor_id({}, None) == "unknown"


def test_the_shipped_examples_are_real_grounded_answers() -> None:
    saved = SavedAnswers.load(DEMO / "examples.json")
    assert len(saved.questions) == 6
    first = saved.get(f"  {saved.questions[0]}  ")
    assert first is not None
    assert first.grounded
    assert first.saved == "from the evaluation run of 31 Dec 2026"
    assert "simulate_strategy" in [c.name for c in first.tool_calls]
    assert saved.get("Something else?") is None


def views(tmp_path: Path, strategist: FakeStrategist | None = None, per_hour: int = 1) -> Views:
    (tmp_path / "2026-11-01-mexico-city-grand-prix.md").write_text(APPROVED, encoding="utf-8")
    (tmp_path / "README.md").write_text("# index", encoding="utf-8")
    return Views(
        strategist or FakeStrategist(),
        FakeData(),
        PublishedDebriefs(tmp_path),
        reviewer="dawood",
        limiter=RateLimiter(per_visitor_per_hour=per_hour, per_day=100),
        saved=SavedAnswers.load(DEMO / "examples.json"),
    )


async def test_examples_cost_nothing_and_live_questions_are_limited(tmp_path: Path) -> None:
    strategist = FakeStrategist()
    demo = views(tmp_path, strategist)
    example = demo.saved.questions[0]  # type: ignore[union-attr]

    for _ in range(3):
        chat, _, _ = await demo.ask(example, [])
    assert "saved answer (from the evaluation run of 31 Dec 2026" in chat[-1]["content"]
    assert strategist.asked == []

    chat, _, _ = await demo.ask("Why did Norris win Monaco?", [])
    assert chat[-1]["content"].startswith("Norris won from pole.")
    chat, calls, box = await demo.ask("And Leclerc?", chat)
    assert chat[-1]["content"].startswith("You have asked 1 live questions this hour")
    assert chat[-2]["content"] == "And Leclerc?"
    assert len(chat) == 4, "the conversation so far is kept"
    assert (calls, box) == ([], "And Leclerc?"), "the question stays in the box, to ask later"
    assert strategist.asked == ["Why did Norris win Monaco?"]


async def test_published_debriefs_are_read_only(tmp_path: Path) -> None:
    demo = views(tmp_path)
    rows, _ = await demo.season(2026)
    assert rows == [["2026 Mexico City Grand Prix", "approved", "", "dawood, 2026-12-31", "yes", 1]]
    status, rendered, _, _ = await demo.open_debrief(1)
    assert "VER won." in rendered
    assert status.startswith("**2026 Mexico City Grand Prix: race debrief** · approved")
    with pytest.raises(gr.Error, match="read-only"):
        await demo.approve(1)
    with pytest.raises(gr.Error, match="no such debrief"):
        await demo.open_debrief(7)


def test_the_demo_page_and_api(tmp_path: Path) -> None:
    api = TestClient(create_app(views(tmp_path), this_year=2026))
    page = api.get("/").text
    assert "Public demo." in page
    assert "Ask the data" not in page or '"visible":false' in page.replace(" ", "")
    first = api.post("/api/ask", json={"question": "Why did Norris win Monaco?"})
    assert first.status_code == 200
    limited = api.post("/api/ask", json={"question": "And Leclerc?"})
    assert limited.status_code == 429
    assert "live questions this hour" in limited.json()["detail"]


def test_demo_settings_wire_the_demo(tmp_path: Path) -> None:
    built = views_for(
        Settings(
            _env_file=None,
            demo_mode=True,
            demo_examples=DEMO / "examples.json",
            demo_debriefs=tmp_path,
            demo_questions_per_hour=5,
            demo_questions_per_day=100,
        )
    )
    assert built.demo
    assert built.limiter is not None
    assert (built.limiter.per_visitor_per_hour, built.limiter.per_day) == (5, 100)
    assert isinstance(built.debriefs, PublishedDebriefs)
    with pytest.raises(ValueError, match="DEMO_DEBRIEFS"):
        views_for(Settings(_env_file=None, demo_mode=True))


def test_the_demo_container_is_complete() -> None:
    dockerfile = (DEMO / "Dockerfile").read_text(encoding="utf-8")
    assert "USER app" in dockerfile
    assert "EXPOSE 7860" in dockerfile
    start = (DEMO / "start.sh").read_text(encoding="utf-8")
    assert "GROQ_API_KEY:?" in start
    assert "DATABASE_URL:?" in start
    assert json.loads((DEMO / "examples.json").read_text(encoding="utf-8"))


def test_the_deploy_keeps_its_guardrails() -> None:
    workflow = (Path(__file__).parents[1] / ".github" / "workflows" / "demo.yml").read_text(encoding="utf-8")
    for guardrail in (
        "--max-instances 1",
        "--min-instances 0",
        "id-token: write",
        "if: vars.GCP_PROJECT != ''",
    ):
        assert guardrail in workflow
    assert "credentials_json" not in workflow, "no stored key: Workload Identity only"


async def test_the_shipped_debriefs_are_the_published_ones() -> None:
    published = PublishedDebriefs(DEMO / "debriefs")
    season = await published.season(2026)
    assert [d["meeting_name"] for d in season] == [
        "2026 United States Grand Prix",
        "2026 Mexico City Grand Prix",
        "2026 São Paulo Grand Prix",
        "2026 Las Vegas Grand Prix",
        "2026 Qatar Grand Prix",
    ]
    assert all(d["approved_by"] for d in season), "only approved debriefs are published"
    assert [d["edited"] for d in season] == [False, True, True, False, False]


def test_everything_the_dockerfile_copies_is_in_the_build_context() -> None:
    """The demo's build failed once on a file .dockerignore left out; this catches it here."""
    root = Path(__file__).parents[1]
    allowed = [
        line[1:].rstrip("/")
        for line in (root / ".dockerignore").read_text(encoding="utf-8").splitlines()
        if line.startswith("!")
    ]
    copied = [
        source
        for line in (DEMO / "Dockerfile").read_text(encoding="utf-8").splitlines()
        if line.startswith("COPY ") and "--from=" not in line
        for source in line.split()[1:-1]
        if not source.startswith("--")
    ]
    assert copied, "the Dockerfile copies files"
    for source in copied:
        assert any(source == a or source.startswith(f"{a}/") for a in allowed), f"{source} is ignored"
        assert (root / source).exists(), f"{source} does not exist"
