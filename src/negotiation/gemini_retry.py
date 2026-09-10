"""Client-side pacing and retry for the Gemini C6 instruments.

The C6 back-mapping classifier and the rubric judge each fire a few
hundred short calls in a tight loop. On the free tier that exceeds the
per-minute request limit and the provider returns 429, which the SDK's
built-in retry does not ride out. Two mechanisms here close that gap:

- MinIntervalThrottle paces calls to stay under the tier's requests per
  minute, so 429s rarely occur in the first place.
- call_with_retry rides out any 429 or transient 5xx that slips through
  with exponential backoff, so a burst never crashes the run.

Both are deterministic given the clock and sleep functions, which are
injected so the tests exercise the logic without real waiting.
"""

from __future__ import annotations

import os
import time
from typing import Any, Callable, Optional


# Codes worth retrying: rate limit plus transient server errors.
RETRYABLE_STATUS = frozenset({429, 500, 502, 503, 504})

# Transient transport exceptions carry no HTTP status but are retryable, a
# mid-run "server disconnected" being enough to lose a whole pass. Matched by
# class name so httpx need not be imported here.
RETRYABLE_EXC_NAMES = frozenset({
    "RemoteProtocolError", "ProtocolError", "ConnectError", "ConnectionError",
    "ConnectTimeout", "ReadTimeout", "ReadError", "WriteError", "WriteTimeout",
    "PoolTimeout", "TimeoutException",
})


def is_retryable(exc: Exception) -> bool:
    return (
        status_code_of(exc) in RETRYABLE_STATUS
        or type(exc).__name__ in RETRYABLE_EXC_NAMES
    )

# Free-tier default: a call at most every DEFAULT_MIN_INTERVAL_S seconds,
# a little under the common 15 requests-per-minute flash-lite limit so the
# throttle, not the backoff, does the pacing. Override with the
# GEMINI_MIN_INTERVAL_S environment variable if the tier differs.
DEFAULT_MIN_INTERVAL_S = 4.5


def default_min_interval_s() -> float:
    raw = os.environ.get("GEMINI_MIN_INTERVAL_S")
    if raw is None:
        return DEFAULT_MIN_INTERVAL_S
    try:
        return max(0.0, float(raw))
    except ValueError:
        return DEFAULT_MIN_INTERVAL_S


def status_code_of(exc: Exception) -> Optional[int]:
    """Best-effort HTTP status extraction from a google-genai error.

    The SDK's APIError carries `.code`; fall back to `.status_code` and
    finally to the leading three-digit token of the message.
    """
    for attr in ("code", "status_code"):
        val = getattr(exc, attr, None)
        if isinstance(val, int):
            return val
    head = str(exc).strip().split()
    if head and head[0].isdigit() and len(head[0]) == 3:
        return int(head[0])
    return None


class MinIntervalThrottle:
    """Ensure at least `min_interval_s` between successive calls."""

    def __init__(
        self,
        min_interval_s: float,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], None] = time.sleep,
    ):
        self.min_interval_s = min_interval_s
        self._clock = clock
        self._sleep = sleep
        self._last: Optional[float] = None

    def wait(self) -> None:
        if self.min_interval_s <= 0:
            self._last = self._clock()
            return
        now = self._clock()
        if self._last is not None:
            elapsed = now - self._last
            if elapsed < self.min_interval_s:
                self._sleep(self.min_interval_s - elapsed)
        self._last = self._clock()


def call_with_retry(
    fn: Callable[[], Any],
    *,
    max_attempts: int = 7,
    base_delay: float = 2.0,
    max_delay: float = 64.0,
    sleep: Callable[[float], None] = time.sleep,
) -> Any:
    """Call `fn`, retrying retryable statuses with exponential backoff.

    Re-raises immediately on a non-retryable error or after the final
    attempt. The backoff budget (up to max_delay per step over
    max_attempts) is sized to cross a per-minute rate window so a 429 that
    slips past the throttle still recovers.
    """
    last_exc: Optional[Exception] = None
    for attempt in range(max_attempts):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - re-raised unless retryable
            if not is_retryable(exc) or attempt == max_attempts - 1:
                raise
            last_exc = exc
            sleep(min(max_delay, base_delay * (2 ** attempt)))
    assert last_exc is not None  # loop always sets it before falling through
    raise last_exc
