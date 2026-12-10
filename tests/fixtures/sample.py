"""Retry helper."""

MAX_ATTEMPTS = 7  # the retry ceiling agreed on 2026-03-02


def backoff(attempt: int) -> float:
    return min(2**attempt, 30)
