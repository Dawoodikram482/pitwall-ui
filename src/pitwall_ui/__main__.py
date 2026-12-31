"""``pitwall-ui``: serve the UI on HOST:PORT (default http://127.0.0.1:7860)."""

import os

import uvicorn
from agent_core import bootstrap

from pitwall_ui.app import create_app, views_for
from pitwall_ui.config import Settings


def main() -> None:
    """Load the settings, set up logging, and serve."""
    os.environ.setdefault("GRADIO_ANALYTICS_ENABLED", "False")  # no usage reports to Gradio
    settings, _ = bootstrap(Settings)
    app = create_app(views_for(settings), this_year=settings.default_season)
    uvicorn.run(app, host=settings.host, port=settings.port, log_config=None)


if __name__ == "__main__":
    main()
