import unittest
from unittest.mock import patch

from src.infrastructure.external.musicbrainz.cache import SimpleTTLCache


class SimpleTTLCacheTests(unittest.TestCase):
    def test_get_returns_missing_sentinel_for_unknown_key(self):
        cache = SimpleTTLCache(max_size=10)

        self.assertIs(cache.get("missing", ttl=60), ...)

    def test_expired_entry_is_removed_and_returns_missing_sentinel(self):
        cache = SimpleTTLCache(max_size=10)

        with patch(
            "src.infrastructure.external.musicbrainz.cache.time.monotonic",
            side_effect=[100.0, 100.5, 101.1],
        ):
            cache.set("artist", {"id": "artist-id"}, ttl=1)
            self.assertEqual(cache.get("artist", ttl=60), {"id": "artist-id"})
            self.assertIs(cache.get("artist", ttl=60), ...)

        self.assertNotIn("artist", cache._data)

    def test_full_cache_evicts_oldest_ten_percent_before_inserting(self):
        cache = SimpleTTLCache(max_size=10)

        with patch(
            "src.infrastructure.external.musicbrainz.cache.time.monotonic",
            side_effect=[float(value) for value in range(11)],
        ):
            for index in range(10):
                cache.set(f"key-{index}", index, ttl=100)
            cache.set("key-10", 10, ttl=100)

        self.assertNotIn("key-0", cache._data)
        self.assertIn("key-1", cache._data)
        self.assertIn("key-10", cache._data)
        self.assertEqual(len(cache._data), 10)


if __name__ == "__main__":
    unittest.main()
