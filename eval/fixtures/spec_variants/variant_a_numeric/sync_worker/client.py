"""Remote payload fetcher with timeout and retry control."""

from dataclasses import dataclass
from typing import Callable, List

from sync_worker.exceptions import AuthError, TransientError

DEFAULT_TIMEOUT_SECONDS: int = 30
DEFAULT_MAX_RETRIES: int = 3


@dataclass(frozen=True)
class SyncPayload:
    """Data payload returned by a remote sync endpoint."""

    job_id: str
    hook_name: str
    items: List[str]


TransportFn = Callable[[str, int], SyncPayload]


def fetch_once(
    endpoint: str,
    transport: TransportFn,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> SyncPayload:
    """Fetch a single payload with explicit timeout validation."""
    if timeout_seconds <= 0:
        raise ValueError("timeout_seconds must be positive")
    return transport(endpoint, timeout_seconds)


def fetch_with_retry(
    endpoint: str,
    transport: TransportFn,
    max_retries: int = DEFAULT_MAX_RETRIES,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> SyncPayload:
    """Retry on transient failures while aborting immediately on auth errors."""
    attempts = 0
    while True:
        attempts += 1
        try:
            return fetch_once(endpoint, transport, timeout_seconds=timeout_seconds)
        except AuthError:
            raise
        except TransientError:
            if attempts > max_retries:
                raise