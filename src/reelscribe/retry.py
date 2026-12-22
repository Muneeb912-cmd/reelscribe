"""Retry with exponential backoff for flaky network calls."""

from __future__ import annotations

import logging
import random
import time
from typing import Callable, TypeVar

from .errors import MissingDependencyError, ReelscribeError

T = TypeVar("T")
log = logging.getLogger("reelscribe")

# Errors that retrying cannot fix.
_FATAL_NAMES = {
    "AuthenticationError", "PermissionDeniedError", "BadRequestError", "NotFoundError",
    "UnprocessableEntityError", "InvalidArgument", "PermissionDenied", "Unauthenticated",
}


def _is_fatal(exc: BaseException) -> bool:
    if isinstance(exc, (MissingDependencyError, ReelscribeError)):
        return True
    if type(exc).__name__ in _FATAL_NAMES:
        return True
    status = getattr(exc, "status_code", None) or getattr(exc, "code", None)
    return isinstance(status, int) and 400 <= status < 500 and status not in (408, 409, 429)


def with_retries(fn: Callable[[], T], attempts: int = 4, base_delay: float = 2.0,
                 what: str = "request") -> T:
    for attempt in range(1, attempts + 1):
        try:
            return fn()
        except Exception as exc:  # noqa: BLE001 - provider SDKs raise many types
            if attempt == attempts or _is_fatal(exc):
                raise
            delay = base_delay * (2 ** (attempt - 1)) + random.uniform(0, 1)
            log.warning("%s failed (%s); retrying in %.0fs", what, type(exc).__name__, delay)
            time.sleep(delay)
    raise AssertionError("unreachable")
