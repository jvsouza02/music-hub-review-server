import asyncio
import itertools
import time
import unittest

from src.infrastructure.external.musicbrainz.token_bucket import TokenBucket


class TokenBucketTests(unittest.IsolatedAsyncioTestCase):
    async def test_cancelled_wait_does_not_reserve_a_future_slot(self):
        bucket = TokenBucket(capacity=1, refill_rate=2)
        await bucket.acquire()

        cancelled_waiter = asyncio.create_task(bucket.acquire())
        await asyncio.sleep(0.01)
        cancelled_waiter.cancel()

        with self.assertRaises(asyncio.CancelledError):
            await cancelled_waiter

        self.assertGreaterEqual(bucket.tokens, 0.0)

        started_at = time.monotonic()
        await bucket.acquire()
        elapsed = time.monotonic() - started_at

        self.assertGreaterEqual(elapsed, 0.40)
        self.assertLess(elapsed, 0.80)
        self.assertGreaterEqual(bucket.tokens, 0.0)

    async def test_concurrent_acquisitions_respect_refill_rate(self):
        bucket = TokenBucket(capacity=1, refill_rate=20)
        acquired_at = []

        async def acquire_and_record():
            await bucket.acquire()
            acquired_at.append(time.monotonic())

        await asyncio.gather(*(acquire_and_record() for _ in range(3)))

        intervals = [
            later - earlier for earlier, later in itertools.pairwise(acquired_at)
        ]

        self.assertEqual(len(intervals), 2)
        self.assertTrue(all(interval >= 0.04 for interval in intervals))

    def test_rejects_invalid_configuration(self):
        with self.assertRaises(ValueError):
            TokenBucket(capacity=0.5, refill_rate=1)

        with self.assertRaises(ValueError):
            TokenBucket(capacity=1, refill_rate=0)


if __name__ == "__main__":
    unittest.main()
