"""The Gradio page: four tabs over :class:`~pitwall_ui.views.Views`."""

from __future__ import annotations

from datetime import UTC, datetime

import gradio as gr

from pitwall_ui.views import Views

NOTICE = (
    "An unofficial project, not associated with Formula 1 or the FIA. Built on "
    "[OpenF1](https://openf1.org) data, for non-commercial use."
)
EXAMPLES = [
    "Why did Norris win the 2025 Monaco Grand Prix?",
    "Would Leclerc have won the 2025 Italian Grand Prix on a one-stop?",
    "How much time did Verstappen lose in the pits at Las Vegas in 2025?",
]
SQL_EXAMPLES = [
    "Who led the most laps at Monaco in 2025?",
    "Which drivers scored points at Suzuka 2024 after starting outside the top ten?",
    "What was the hottest race of 2025?",
]
REVIEW_HEADERS = ["Race", "Status", "Edited", "Approved", "Grounded", "Session"]


def build(views: Views, *, this_year: int | None = None) -> gr.Blocks:
    """The page, wired to ``views``."""
    year = this_year or datetime.now(UTC).year
    with gr.Blocks(title="Pit Wall", analytics_enabled=False) as page:
        gr.Markdown("# Pit Wall\nAn AI race strategist for Formula 1, grounded in real session data.")
        with gr.Tab("Strategist"):
            chat = gr.Chatbot(label="Strategist", height=480)
            with gr.Row():
                question = gr.Textbox(
                    placeholder="Ask about a race, a strategy or a driver...", show_label=False, scale=8
                )
                send = gr.Button("Ask", variant="primary", scale=1)
            gr.Examples(EXAMPLES, inputs=question)
            with gr.Accordion("Tool calls behind the last answer", open=False):
                calls = gr.JSON(label="Tool calls")
            for trigger in (send.click, question.submit):
                trigger(views.ask, [question, chat], [chat, calls, question])

        with gr.Tab("Race charts"):
            stints_state = gr.State({})
            with gr.Row():
                season = gr.Number(value=year, label="Season", precision=0, minimum=2023, scale=1)
                race = gr.Dropdown(label="Race", choices=[], scale=3)
                drivers = gr.Dropdown(label="Drivers", choices=[], multiselect=True, scale=4)
                draw = gr.Button("Draw", variant="primary", scale=1)
            stints_plot = gr.Plot(label="Tyre strategies")
            gaps_plot = gr.Plot(label="Gap to the leader")
            season.change(views.races, season, race)
            race.change(views.drivers, race, [drivers, stints_state])
            draw.click(views.charts, [race, drivers, stints_state], [stints_plot, gaps_plot])
            page.load(views.races, season, race)

        with gr.Tab("Debriefs"):
            with gr.Row():
                debrief_year = gr.Number(value=year, label="Season", precision=0, minimum=2023, scale=1)
                refresh = gr.Button("Refresh", scale=1)
                picked = gr.Dropdown(label="Open a debrief", choices=[], scale=4)
            table = gr.Dataframe(headers=REVIEW_HEADERS, interactive=False, label="This season's debriefs")
            status = gr.Markdown()
            with gr.Row():
                with gr.Column(scale=1):
                    rendered = gr.Markdown(label="Debrief", height=520)
                with gr.Column(scale=1):
                    editor = gr.Textbox(label="Edit (Markdown)", lines=22, max_lines=40)
                    with gr.Row():
                        save = gr.Button("Save edit")
                        approve = gr.Button("Approve", variant="primary")
                        reopen = gr.Button("Reopen")
            with gr.Accordion("Changes from the agent's text", open=False):
                diff = gr.Code(label="Diff", lines=12)
            panel = [status, rendered, editor, diff]
            for trigger in (refresh.click, debrief_year.change):
                trigger(views.season, debrief_year, [table, picked])
            picked.change(views.open_debrief, picked, panel)
            save.click(views.save, [picked, editor], panel)
            approve.click(views.approve, picked, panel)
            reopen.click(views.reopen, picked, panel)
            page.load(views.season, debrief_year, [table, picked])

        with gr.Tab("Ask the data"):
            gr.Markdown(
                "A free question, answered with one SQL query: Pit Wall's fine-tuned text-to-SQL model "
                "writes it, it is checked (read-only, Pit Wall tables only) and run."
            )
            with gr.Row():
                sql_question = gr.Textbox(
                    placeholder="Who led the most laps at Monaco in 2025?", show_label=False, scale=8
                )
                sql_send = gr.Button("Ask", variant="primary", scale=1)
            gr.Examples(SQL_EXAMPLES, inputs=sql_question)
            sql_note = gr.Markdown()
            sql_rows = gr.Dataframe(label="Rows", interactive=False)
            sql_text = gr.Code(label="SQL", language="sql")
            for trigger in (sql_send.click, sql_question.submit):
                trigger(views.ask_sql, sql_question, [sql_rows, sql_text, sql_note])

        gr.Markdown(f"<sub>{NOTICE}</sub>")
    return page
