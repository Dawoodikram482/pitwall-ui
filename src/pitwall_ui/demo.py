"""The public demo (PW-29): rate limits, saved example answers and read-only debriefs.

``DEMO_MODE=true`` turns these on (see :mod:`pitwall_ui.config`). The demo is the same app
as the reviewer's UI, with three differences:

- **Rate limits.** Live strategist answers spend the owner's free LLM quota, so a visitor
  gets ``DEMO_QUESTIONS_PER_HOUR`` of them and the whole demo ``DEMO_QUESTIONS_PER_DAY``
  (UTC day). Counts live in memory: a restart forgives everyone, which is fine for a demo.
- **Saved answers.** The example questions are answered from a file of real answers (the
  evaluation run's), so the first click is instant and costs nothing.
- **Read-only debriefs.** The debriefs are the published, approved ones (``debrief export``
  in pitwall-ingest), read from a folder; editing and approving are not offered.
"""

from __future__ import annotations

import json
import re
import time
from collections import defaultdict, deque
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from pitwall_ui.clients import Answer, ServiceError, ToolCall

HOUR = 3600.0


class RateLimitedError(ServiceError):
    """A visitor or the whole demo has used its live questions."""


class RateLimiter:
    """Live questions per visitor per hour (sliding) and for everyone per UTC day."""

    def __init__(
        self,
        *,
        per_visitor_per_hour: int,
        per_day: int,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self.per_visitor_per_hour = per_visitor_per_hour
        self.per_day = per_day
        self._clock = clock
        self._visitors: dict[str, deque[float]] = defaultdict(deque)
        self._day = self._today()
        self._used_today = 0

    def _today(self) -> date:
        return datetime.fromtimestamp(self._clock(), UTC).date()

    def take(self, visitor: str) -> None:
        """Count one live question for ``visitor``.

        Raises:
            RateLimitedError: The visitor's hour or the demo's day is used up; nothing is counted.
        """
        now = self._clock()
        if self._today() != self._day:
            self._day, self._used_today = self._today(), 0
        asked = self._visitors[visitor]
        while asked and asked[0] <= now - HOUR:
            asked.popleft()
        if self._used_today >= self.per_day:
            raise RateLimitedError(
                f"The demo has answered its {self.per_day} live questions for today (it runs on free model "
                "quota). The example questions still work; live questions open again at midnight UTC."
            )
        if len(asked) >= self.per_visitor_per_hour:
            wait = int(asked[0] + HOUR - now) // 60 + 1
            raise RateLimitedError(
                f"You have asked {self.per_visitor_per_hour} live questions this hour; the next one opens in "
                f"about {wait} min. The example questions are always answered."
            )
        asked.append(now)
        self._used_today += 1

    def left_today(self) -> int:
        """Live questions the demo has left today."""
        if self._today() != self._day:
            return self.per_day
        return max(self.per_day - self._used_today, 0)


def visitor_id(headers: dict[str, str], host: str | None) -> str:
    """Who is asking: the first address in ``x-forwarded-for`` (Spaces' proxy), else the client."""
    forwarded = headers.get("x-forwarded-for", "")
    first = forwarded.split(",")[0].strip()
    return first or host or "unknown"


@dataclass(frozen=True)
class SavedAnswers:
    """Real answers to the example questions, keyed by the exact question."""

    answers: dict[str, Answer]

    @classmethod
    def load(cls, path: Path) -> SavedAnswers:
        """Read ``examples.json``: ``[{"question", "answer", "grounded", "tools", "seconds", "source"}]``."""
        items = json.loads(path.read_text(encoding="utf-8"))
        answers = {
            item["question"]: Answer(
                text=item["answer"],
                grounded=bool(item.get("grounded", True)),
                ungrounded=[],
                tool_calls=[
                    ToolCall(name=t, arguments={}, ok=True, error=None) for t in item.get("tools", [])
                ],
                duration_ms=float(item.get("seconds", 0)) * 1000,
                saved=item.get("source", "saved answer"),
            )
            for item in items
        }
        return cls(answers)

    @property
    def questions(self) -> list[str]:
        """The example questions, in file order."""
        return list(self.answers)

    def get(self, question: str) -> Answer | None:
        """The saved answer to exactly this question (spaces trimmed), if there is one."""
        return self.answers.get(question.strip())


FILENAME = re.compile(r"^(?:(\d{4}-\d{2}-\d{2})-)?(.+)\.md$")
TITLE = re.compile(r"^# (.+?)(?::\s*race debrief)?\s*$", re.M)
REVIEW = re.compile(r"reviewed and approved by (.+?) on (\d{4}-\d{2}-\d{2})")


class PublishedDebriefs:
    """The approved debriefs exported by ``pitwall-ingest debrief export``, read-only."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    def _all(self) -> list[dict[str, Any]]:
        found: list[dict[str, Any]] = []
        for i, path in enumerate(sorted(self.folder.glob("*.md"))):
            if path.name.lower() == "readme.md":
                continue
            name = FILENAME.match(path.name)
            text = path.read_text(encoding="utf-8")
            title = TITLE.search(text)
            review = REVIEW.search(text)
            day = name[1] if name else None
            found.append(
                {
                    "session_key": i + 1,
                    "meeting_name": title[1] if title else path.stem,
                    "title": f"{title[1]}: race debrief" if title else path.stem,
                    "year": int(day[:4]) if day else None,
                    "date": day,
                    "status": "approved",
                    "edited": "A person edited it" in text,
                    "approved_by": review[1] if review else None,
                    "approved_at": review[2] if review else None,
                    "grounded": "need checking" not in text.casefold(),
                    "markdown": text,
                    "agent_markdown": text,
                }
            )
        return found

    async def season(self, year: int) -> list[dict[str, Any]]:
        """The published debriefs of ``year``, in race order."""
        return [d for d in self._all() if d["year"] in (year, None)]

    async def get(self, session_key: int) -> dict[str, Any]:
        """One published debrief."""
        for debrief in self._all():
            if debrief["session_key"] == session_key:
                return debrief
        raise ServiceError("no such debrief")

    async def edit(self, session_key: int, markdown: str) -> dict[str, Any]:
        """Not in the demo."""
        raise ServiceError("the demo's debriefs are read-only")

    async def approve(self, session_key: int, by: str) -> dict[str, Any]:
        """Not in the demo."""
        raise ServiceError("the demo's debriefs are read-only")

    async def reopen(self, session_key: int) -> dict[str, Any]:
        """Not in the demo."""
        raise ServiceError("the demo's debriefs are read-only")
