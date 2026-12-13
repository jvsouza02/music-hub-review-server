import asyncio
import logging
import time
from collections import deque

logger = logging.getLogger(__name__)


class TokenBucket:
    def __init__(self, capacity: float = 1.0, refill_rate: float = 0.9):
        if capacity < 1.0:
            raise ValueError("capacity must be at least 1.0")

        if refill_rate <= 0:
            raise ValueError("refill_rate must be greater than zero")

        self.capacity = float(capacity)
        self.tokens = float(capacity)
        self.refill_rate = float(refill_rate)
        self._last_refill = time.monotonic()
        self._condition = asyncio.Condition()
        self._waiters: deque[object] = deque()

    async def acquire(self) -> None:
        """Acquire a token in FIFO order without reserving it while sleeping.

        A cancelled waiter is removed from the queue. It therefore cannot
        consume a future rate-limit slot or delay later requests.
        """
        ticket = object()

        async with self._condition:
            self._waiters.append(ticket)

            try:
                while True:
                    now = time.monotonic()
                    elapsed = now - self._last_refill
                    self.tokens = min(
                        self.capacity,
                        self.tokens + (elapsed * self.refill_rate),
                    )
                    self._last_refill = now

                    is_first_waiter = self._waiters[0] is ticket

                    if is_first_waiter and self.tokens >= 1.0:
                        self.tokens -= 1.0
                        self._waiters.popleft()
                        self._condition.notify_all()
                        return

                    if is_first_waiter:
                        wait = (1.0 - self.tokens) / self.refill_rate
                        logger.debug("TokenBucket: awaiting %.3fs", wait)

                        try:
                            await asyncio.wait_for(
                                self._condition.wait(),
                                timeout=wait,
                            )
                        except TimeoutError:
                            continue
                    else:
                        await self._condition.wait()

            except BaseException:
                self._waiters.remove(ticket)
                self._condition.notify_all()
                raise
