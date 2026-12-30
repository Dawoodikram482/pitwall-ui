"""The app: health, the JSON API and the page, with fake services."""

from fastapi.testclient import TestClient

from pitwall_ui.app import create_app, views_for
from pitwall_ui.clients import ServiceError
from pitwall_ui.config import Settings
from pitwall_ui.views import Views
from tests.fakes import FakeData, FakeDebriefs, FakeStrategist


def client(strategist: FakeStrategist | None = None, data: FakeData | None = None) -> TestClient:
    views = Views(strategist or FakeStrategist(), data or FakeData(), FakeDebriefs(), reviewer="dawood")
    return TestClient(create_app(views, this_year=2025))


def test_health_and_the_page() -> None:
    api = client()
    assert api.get("/health").json()["status"] == "ok"
    page = api.get("/")
    assert page.status_code == 200
    assert "<title>Pit Wall</title>" in page.text or "Pit Wall" in page.text


def test_the_json_api() -> None:
    api = client()
    ask = api.post("/api/ask", json={"question": "Why did Norris win Monaco?"}).json()
    assert (ask["answer"], ask["grounded"], ask["tools"]) == (
        "Norris won from pole.",
        True,
        ["get_results", "get_stints"],
    )
    assert api.get("/api/races", params={"year": 2025}).json()[0]["session_key"] == 9998
    charts = api.get("/api/races/9998/charts", params={"drivers": "nor, lec"}).json()
    assert {"stints", "gaps"} <= charts.keys()
    assert charts["gaps"]["data"][0]["name"] == "NOR"
    assert api.get("/api/debriefs", params={"year": 2025}).json()[0]["status"] == "draft"


def test_api_failures_are_502_with_the_reason() -> None:
    down = client(strategist=FakeStrategist(answer=ServiceError("The strategist is not reachable.")))
    failed = down.post("/api/ask", json={"question": "Who won?"})
    assert (failed.status_code, failed.json()["detail"]) == (502, "The strategist is not reachable.")
    no_data = client(data=FakeData(fail=True))
    assert no_data.get("/api/races", params={"year": 2025}).status_code == 502
    assert no_data.get("/api/races/9998/charts", params={"drivers": "NOR"}).status_code == 502
    assert client().post("/api/ask", json={"question": "x"}).status_code == 422


def test_the_app_wires_the_settings() -> None:
    settings = Settings(_env_file=None, agent_url="http://agent:8000", reviewer="dawood")
    views = views_for(settings)
    assert views.reviewer == "dawood"
    assert create_app(views).title == "pitwall-ui"
