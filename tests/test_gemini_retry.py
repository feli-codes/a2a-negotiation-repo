import pytest

from negotiation.gemini_retry import (
    MinIntervalThrottle,
    call_with_retry,
    default_min_interval_s,
    status_code_of,
)


class _FakeClock:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t

    def advance(self, dt: float) -> None:
        self.t += dt


class _ApiError(Exception):
    def __init__(self, code: int, message: str = "") -> None:
        super().__init__(message or f"{code} error")
        self.code = code


def test_throttle_first_call_does_not_sleep():
    clock = _FakeClock()
    sleeps: list[float] = []
    t = MinIntervalThrottle(4.5, clock=clock, sleep=lambda d: (sleeps.append(d), clock.advance(d)))
    t.wait()
    assert sleeps == []


def test_throttle_paces_back_to_back_calls():
    clock = _FakeClock()
    sleeps: list[float] = []
    t = MinIntervalThrottle(4.5, clock=clock, sleep=lambda d: (sleeps.append(d), clock.advance(d)))
    t.wait()
    t.wait()  # no wall time passed, must sleep the full interval
    assert sleeps == [pytest.approx(4.5)]


def test_throttle_no_sleep_when_enough_time_elapsed():
    clock = _FakeClock()
    sleeps: list[float] = []
    t = MinIntervalThrottle(4.5, clock=clock, sleep=lambda d: (sleeps.append(d), clock.advance(d)))
    t.wait()
    clock.advance(10.0)
    t.wait()
    assert sleeps == []


def test_throttle_zero_interval_never_sleeps():
    clock = _FakeClock()
    sleeps: list[float] = []
    t = MinIntervalThrottle(0.0, clock=clock, sleep=lambda d: sleeps.append(d))
    t.wait()
    t.wait()
    assert sleeps == []


def test_call_with_retry_returns_on_first_success():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        return "ok"

    assert call_with_retry(fn, sleep=lambda d: None) == "ok"
    assert calls["n"] == 1


def test_call_with_retry_rides_out_429_then_succeeds():
    calls = {"n": 0}
    sleeps: list[float] = []

    def fn():
        calls["n"] += 1
        if calls["n"] < 3:
            raise _ApiError(429)
        return "ok"

    assert call_with_retry(fn, sleep=lambda d: sleeps.append(d)) == "ok"
    assert calls["n"] == 3
    assert len(sleeps) == 2  # two backoffs before the third attempt


def test_call_with_retry_reraises_non_retryable_immediately():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        raise _ApiError(400, "bad request")

    with pytest.raises(_ApiError):
        call_with_retry(fn, sleep=lambda d: None)
    assert calls["n"] == 1  # no retry on a 400


def test_call_with_retry_exhausts_and_reraises():
    calls = {"n": 0}

    def fn():
        calls["n"] += 1
        raise _ApiError(429)

    with pytest.raises(_ApiError):
        call_with_retry(fn, max_attempts=4, sleep=lambda d: None)
    assert calls["n"] == 4


def test_status_code_of_reads_code_attr():
    assert status_code_of(_ApiError(503)) == 503


def test_status_code_of_parses_leading_token():
    assert status_code_of(Exception("429 RESOURCE_EXHAUSTED. quota")) == 429


def test_status_code_of_none_when_absent():
    assert status_code_of(Exception("some non-numeric error")) is None


def test_default_min_interval_env_override(monkeypatch):
    monkeypatch.setenv("GEMINI_MIN_INTERVAL_S", "2.0")
    assert default_min_interval_s() == pytest.approx(2.0)
    monkeypatch.setenv("GEMINI_MIN_INTERVAL_S", "not-a-number")
    assert default_min_interval_s() == pytest.approx(4.5)
    monkeypatch.delenv("GEMINI_MIN_INTERVAL_S", raising=False)
    assert default_min_interval_s() == pytest.approx(4.5)
