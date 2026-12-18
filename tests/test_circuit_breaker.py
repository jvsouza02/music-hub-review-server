from unittest.mock import AsyncMock, patch

import pytest

from src.infrastructure.external.musicbrainz.circuit_breaker import (
    CircuitBreaker,
    CircuitOpenError,
)


async def successful_operation(value: str) -> str:
    return value


async def failing_operation():
    raise RuntimeError("Upstream unavailable")


async def test_successful_call_returns_result_and_resets_failures():
    breaker = CircuitBreaker(failure_threshold=3)

    breaker._failures = 2

    result = await breaker.call(successful_operation, "MusicBrainz")

    assert result == "MusicBrainz"
    assert breaker._failures == 0
    assert breaker._state == "closed"


async def test_consecutive_failures_open_the_circuit_at_threshold():
    breaker = CircuitBreaker(failure_threshold=2)

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=100.0,
        ),
        pytest.raises(RuntimeError, match="Upstream unavailable"),
    ):
        await breaker.call(failing_operation)

    assert breaker._failures == 1
    assert breaker._state == "closed"

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=101.0,
        ),
        pytest.raises(RuntimeError, match="Upstream unavailable"),
    ):
        await breaker.call(failing_operation)

    assert breaker._failures == 2
    assert breaker._state == "open"
    assert breaker._last_failure == 101.0


async def test_open_circuit_rejects_calls_before_recovery_timeout():
    breaker = CircuitBreaker(
        failure_threshold=1,
        recovery_timeout=10.0,
    )

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=100.0,
        ),
        pytest.raises(RuntimeError),
    ):
        await breaker.call(failing_operation)

    operation = AsyncMock(return_value="should-not-run")

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=109.9,
        ),
        pytest.raises(CircuitOpenError, match="Circuit Breaker OPEN"),
    ):
        await breaker.call(operation)

    operation.assert_not_awaited()
    assert breaker._state == "open"


async def test_open_circuit_enters_half_open_after_recovery_timeout():
    breaker = CircuitBreaker(
        failure_threshold=1,
        recovery_timeout=10.0,
    )

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=100.0,
        ),
        pytest.raises(RuntimeError),
    ):
        await breaker.call(failing_operation)

    with patch(
        "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
        return_value=110.0,
    ):
        result = await breaker.call(successful_operation, "recovered")

    assert result == "recovered"
    assert breaker._state == "closed"
    assert breaker._failures == 0


async def test_half_open_failure_reopens_circuit_and_updates_timestamp():
    breaker = CircuitBreaker(
        failure_threshold=1,
        recovery_timeout=10.0,
    )

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=100.0,
        ),
        pytest.raises(RuntimeError),
    ):
        await breaker.call(failing_operation)

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=110.0,
        ),
        pytest.raises(RuntimeError),
    ):
        await breaker.call(failing_operation)

    assert breaker._state == "open"
    assert breaker._failures == 2
    assert breaker._last_failure == 110.0


async def test_successful_half_open_call_closes_circuit():
    breaker = CircuitBreaker(
        failure_threshold=1,
        recovery_timeout=5.0,
    )

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=20.0,
        ),
        pytest.raises(RuntimeError),
    ):
        await breaker.call(failing_operation)

    assert breaker._state == "open"

    with patch(
        "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
        return_value=25.0,
    ):
        result = await breaker.call(successful_operation, "ok")

    assert result == "ok"
    assert breaker._state == "closed"
    assert breaker._failures == 0


async def test_failure_below_threshold_does_not_open_circuit():
    breaker = CircuitBreaker(
        failure_threshold=3,
        recovery_timeout=10.0,
    )

    with (
        patch(
            "src.infrastructure.external.musicbrainz.circuit_breaker.time.monotonic",
            return_value=50.0,
        ),
        pytest.raises(RuntimeError),
    ):
        await breaker.call(failing_operation)

    assert breaker._failures == 1
    assert breaker._state == "closed"


async def test_success_after_failure_resets_failure_counter():
    breaker = CircuitBreaker(failure_threshold=3)

    with pytest.raises(RuntimeError):
        await breaker.call(failing_operation)

    assert breaker._failures == 1

    result = await breaker.call(successful_operation, "success")

    assert result == "success"
    assert breaker._failures == 0
    assert breaker._state == "closed"
