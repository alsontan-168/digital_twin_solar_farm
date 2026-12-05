"""The platform's farm clock, as the app last read it from /health, carried forward at the platform's speed.

Chat messages and replies are stamped with it, so on the platform they share a timeline with the platform events
the agents act on. Without a reading (no platform, or none answered yet) callers fall back to wall time."""

import asyncio
import logging
from collections.abc import Callable
from datetime import UTC, datetime

from .client import VsfClient, VsfError
from .config import VsfSettings

logger = logging.getLogger(__name__)
FOLLOW_SECONDS = 5.0


class FarmClock:
    def __init__(self, now: Callable[[], datetime] = lambda: datetime.now(UTC)):
        self._wall = now
        self._mark: tuple[datetime, datetime, float, bool] | None = None

    def observe(self, playback: dict | None) -> None:
        """Keep a /health playback reading. A reading without a usable time leaves the last one in place."""
        try:
            time = datetime.fromisoformat(str((playback or {})["time"]))
        except (KeyError, ValueError):
            return
        speed = float((playback or {}).get("speed") or 1)
        self._mark = (time, self._wall(), speed, bool((playback or {}).get("paused")))

    def now(self) -> datetime | None:
        if self._mark is None:
            return None
        time, read_at, speed, paused = self._mark
        return time if paused else time + (self._wall() - read_at) * speed

    async def refresh(self, settings: VsfSettings) -> None:
        try:
            async with VsfClient(settings, "human") as client:
                self.observe((await client.health()).get("playback"))
        except VsfError as exc:
            logger.debug("Farm clock not read: %s", exc)

    async def follow(self, settings: VsfSettings, seconds: float = FOLLOW_SECONDS) -> None:
        while True:
            await self.refresh(settings)
            await asyncio.sleep(seconds)
