import unittest

from src.application.musicbrainz_search import (
    build_fielded_phrase_query,
    escape_lucene_term,
    quote_lucene_phrase,
)


class MusicBrainzSearchQueryTests(unittest.TestCase):
    def test_builds_phrase_and_cross_field_fallback(self):
        query = build_fielded_phrase_query(
            "Sleep Token",
            fields=("recording", "artistname"),
        )

        self.assertIn('recording:"Sleep Token"', query)
        self.assertIn('artistname:"Sleep Token"', query)
        self.assertIn('recording:"Sleep"', query)
        self.assertIn('artistname:"Token"', query)

    def test_escapes_lucene_special_characters(self):
        self.assertEqual(escape_lucene_term("AC/DC"), r"AC\/DC")
        self.assertEqual(
            quote_lucene_phrase('Guns "N" Roses'),
            r'"Guns \"N\" Roses"',
        )

    def test_returns_empty_query_for_blank_input(self):
        self.assertEqual(
            build_fielded_phrase_query("   ", fields=("artist",)),
            "",
        )


if __name__ == "__main__":
    unittest.main()
