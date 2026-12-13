"""Helpers shared by PostgreSQL catalog search repositories."""


def escape_like_query(value: str) -> str:
    """Escape LIKE metacharacters so user input is treated literally."""
    return (
        value.replace("\\", "\\\\")
        .replace("%", r"\%")
        .replace("_", r"\_")
    )
