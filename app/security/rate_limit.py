"""Rate limiting with token buckets.

Each caller has a bucket that holds N tokens and refills at N per minute. A request takes
one token; an empty bucket means 429 with a Retry-After header. Unlike a counter that
resets every minute, this cannot be beaten by sending a burst just before and just after
the reset.

Buckets live in this process' memory. That is exact for one API process (the Docker setup).
With several replicas each one counts separately, so the real limit is N x replicas; put a
shared limit in the load balancer in that case.
"""

import math
import threading
import time
from collections import OrderedDict
from collections.abc import Callable

MAX_BUCKETS = 10_000


class RateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock  # tests pass a fake clock instead of sleeping
        self._buckets: OrderedDict[str, tuple[float, float]] = OrderedDict()
        self._lock = threading.Lock()

    def take(self, key: str, per_minute: int) -> int:
        """Take one token. Returns 0 when allowed, else the seconds to wait."""
        rate = per_minute / 60
        with self._lock:
            now = self._clock()
            tokens, updated = self._buckets.pop(key, (float(per_minute), now))
            tokens = min(float(per_minute), tokens + (now - updated) * rate)
            allowed = tokens >= 1
            self._buckets[key] = (tokens - 1 if allowed else tokens, now)
            if len(self._buckets) > MAX_BUCKETS:
                self._buckets.popitem(last=False)  # the caller not seen for longest
            return 0 if allowed else max(1, math.ceil((1 - tokens) / rate))
