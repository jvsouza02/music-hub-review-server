"""Utilities for building safe, field-scoped MusicBrainz Lucene queries."""

from __future__ import annotations

_LUCENE_SPECIAL_CHARACTERS = frozenset('+-!(){}[]^"~*?:\\/')


def escape_lucene_term(value: str) -> str:
    """Escape Lucene syntax characters in one unquoted term."""
    return "".join(
        (
            f"\\{character}"
            if character in _LUCENE_SPECIAL_CHARACTERS
            else character
        )
        for character in value
    )


def quote_lucene_phrase(value: str) -> str:
    """Return a safely escaped Lucene phrase."""
    return f'"{escape_lucene_term(value)}"'


def build_fielded_phrase_query(value: str, fields: tuple[str, ...]) -> str:
    """Match a phrase in relevant fields, with a cross-field token fallback.

    The phrase clauses rank natural full-name matches. The fallback keeps
    searches such as "Meteora Linkin Park" useful when title and artist terms
    are split across separate MusicBrainz fields.
    """
    normalized = " ".join(value.split())
    if not normalized:
        return ""

    phrase = quote_lucene_phrase(normalized)
    phrase_clauses = [f"{field}:{phrase}" for field in fields]

    tokens = [quote_lucene_phrase(token) for token in normalized.split()]
    if len(tokens) == 1:
        return "(" + " OR ".join(phrase_clauses) + ")"

    token_clauses = [
        "(" + " OR ".join(f"{field}:{token}" for field in fields) + ")"
        for token in tokens
    ]

    return (
        "(" + " OR ".join(phrase_clauses) + ")"
        + " OR (" + " AND ".join(token_clauses) + ")"
    )
