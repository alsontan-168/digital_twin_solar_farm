"""Hold the platform clock while agent runs are active (SOLAR_VSF_HOLD_CLOCK=1).

At a high replay speed an approval can expire while a model is still thinking. With the hold on, the
first active run pauses the clock and the last one to finish resumes it. The clock belongs to the
operator, so the hold never overrides them:

- if the operator had already paused the clock, the hold leaves it paused afterwards;
- if the operator changes the clock while a hold is active (resumes it, steps it, or changes its
  speed), control passes to the operator and the hold does not resume or re-pause it.

One ClockHold is shared by every role runtime in the process; the active-run count spans roles.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from .client import VsfClient, VsfError
from .config import VsfSettings

logger = logging.getLogger(__name__)


class ClockHold:
    def __init__(self, settings: VsfSettings):
        self.settings = settings
        self._active = 0
        self._lock: asyncio.Lock | None = None
        self._holding = False  # a hold session is open: the first run entered and the last has not left
        self._paused_by_us = False
        self._snapshot: tuple[str, float] | None = None  # (time, speed) right after our pause

    @asynccontextmanager
    async def held(self) -> AsyncIterator[None]:
        if not self.settings.hold_clock:
            yield
            return
        self._active += 1
        try:
            async with self._guard():
                if not self._holding:
                    await self._begin()
            yield
        finally:
            self._active -= 1
            # Shielded so a run cancelled at shutdown still lets the platform call finish.
            await asyncio.shield(self._settle())

    def _guard(self) -> asyncio.Lock:
        if self._lock is None:
            self._lock = asyncio.Lock()
        return self._lock

    async def _begin(self) -> None:
        self._holding, self._paused_by_us, self._snapshot = True, False, None
        try:
            async with VsfClient(self.settings, "human") as client:
                playback = (await client.health()).get("playback") or {}
                if playback.get("paused"):
                    return  # the operator's pause: leave it to them
                self._paused_by_us = True  # set before the call, so an interrupted pause is still undone
                data = await client.post("/admin/clock", {"paused": True})
                self._snapshot = (data["time"], data["speed"])
        except VsfError as exc:
            logger.warning("VSF clock not held for this run: %s", exc.code)

    async def _settle(self) -> None:
        async with self._guard():
            if self._active or not self._holding:
                return
            self._holding = False
            if not self._paused_by_us:
                return
            self._paused_by_us = False
            try:
                async with VsfClient(self.settings, "human") as client:
                    playback = (await client.health()).get("playback") or {}
                    untouched = playback.get("paused") is True and (
                        self._snapshot is None or (playback.get("time"), playback.get("speed")) == self._snapshot)
                    if not untouched:
                        logger.info("VSF clock changed by the operator during an agent run; leaving it as set")
                        return
                    await client.post("/admin/clock", {"paused": False})
            except VsfError as exc:
                logger.warning("VSF clock left paused after the agent run: %s", exc.code)
