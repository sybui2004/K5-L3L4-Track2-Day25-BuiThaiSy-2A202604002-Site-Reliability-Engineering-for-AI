"""Gateway reliability policy — THIS is the file you edit (Parts B and C).

The frozen gateway (vlab/gateway.py) imports this module and calls the hooks
below on every request. The starter version runs, but it is naive on purpose:
no retry, no circuit breaker, no per-tenant limit, no load shedding. Measure
it first (`make baseline`, `make chaos`), then improve one hook at a time and
measure again. Keep every change you can justify with a number.

Rules: standard library only; do not import from vlab/; keep hook signatures.
"""
from __future__ import annotations

import random
import threading
import time

# --------------------------------------------------------------------------
# Tunables. The lab reads these; justify each value in REPORT.md.
# --------------------------------------------------------------------------
CONFIG = {
    "primary_model": "main-large",
    "fallback_model": "fallback-small",
    "max_attempts": 2,               # initial call plus one retry per model
    "request_timeout_s": 10.0,       # per provider call
    "max_inflight": 16,              # concurrent gateway requests
    "tenant_rate_per_s": 10.0,       # requests/s per tenant
    "tenant_burst": 12,              # absorb short bursts above the refill rate
    "breaker_failure_threshold": 5,  # consecutive failures that open the breaker (B)
    "breaker_reset_s": 2.0,          # how long the breaker stays open (B)
}


# --------------------------------------------------------------------------
# B1 · Retry with backoff
# --------------------------------------------------------------------------
def backoff_delay(attempt: int, retry_after_s: float | None, rng: random.Random) -> float:
    """Seconds to wait before retry number `attempt` (1 = first retry).

    Use full jitter starting at a 50 ms window, doubling up to 200 ms.
    An explicit retry-after sets the minimum wait.
    """
    exponent = min(max(attempt - 1, 0), 2)
    delay = rng.uniform(0.0, 0.05 * 2**exponent)
    return max(delay, retry_after_s or 0.0)


def is_retryable(status: int) -> bool:
    """Retry transient upstream failures. The mock's 429 asks for at least
    one second of waiting, which exceeds the 800 ms TTFT target.
    """
    return status in (502, 503, 504)


# --------------------------------------------------------------------------
# B2 · Circuit breaker (one instance per model)
# --------------------------------------------------------------------------
class CircuitBreaker:
    """Allow one recovery probe after the cooldown for this model."""

    def __init__(self, failure_threshold: int, reset_s: float):
        self.failure_threshold = failure_threshold
        self.reset_s = reset_s
        self.state = "closed"
        self.failures = 0
        self.retry_at = 0.0
        self.probe_thread = None
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            if self.state == "closed":
                return True
            if self.state == "open" and time.monotonic() >= self.retry_at:
                self.state = "half-open"
                self.probe_thread = threading.current_thread()
                return True
            return False

    def record(self, success: bool) -> None:
        with self.lock:
            if self.state == "open":
                return
            if self.state == "half-open":
                # The gateway calls allow and record on the same request thread.
                if threading.current_thread() is not self.probe_thread:
                    return
                self.probe_thread = None
            if success:
                self.failures = 0
                self.state = "closed"
                return
            self.failures += 1
            if self.state == "half-open" or self.failures >= self.failure_threshold:
                self.state = "open"
                self.retry_at = time.monotonic() + self.reset_s


# --------------------------------------------------------------------------
# C1 · Per-tenant token bucket
# --------------------------------------------------------------------------
class TokenBucket:
    """Admit one request per token, with a separate bucket per tenant."""

    def __init__(self, rate_per_s: float, burst: int):
        self.rate_per_s = rate_per_s
        self.burst = burst
        self.tokens = float(burst)
        self.last_refill = time.monotonic()
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            current = time.monotonic()
            elapsed = current - self.last_refill
            self.tokens = min(self.burst, self.tokens + elapsed * self.rate_per_s)
            self.last_refill = current
            if self.tokens < 1:
                return False
            self.tokens -= 1
            return True


# --------------------------------------------------------------------------
# C2 · Admission control / load shedding
# --------------------------------------------------------------------------
def should_shed(inflight: int, recent_p95_ttft_ms: float | None) -> bool:
    """Shed when the gateway already has its configured number of requests."""
    return inflight >= CONFIG["max_inflight"]


def now() -> float:
    return time.monotonic()
