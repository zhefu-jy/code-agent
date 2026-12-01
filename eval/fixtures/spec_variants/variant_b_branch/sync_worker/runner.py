"""Top-level job runner orchestrating payload fetch and hook execution."""

from typing import Dict, List, Tuple

from sync_worker.client import DEFAULT_TIMEOUT_SECONDS, TransportFn, fetch_with_retry
from sync_worker.exceptions import SyncError
from sync_worker.hooks import execute_hook

ALLOWED_HOOKS: Dict[str, Tuple[str, ...]] = {
    "refresh-cache": ("echo", "refresh-cache"),
    "rebuild-index": ("echo", "rebuild-index"),
}


def run_sync_job(
    endpoint: str,
    transport: TransportFn,
    timeout_seconds: int = DEFAULT_TIMEOUT_SECONDS,
) -> int:
    """Run one sync job: fetch payload, enforce hook allowlist, then run hook."""
    payload = fetch_with_retry(
        endpoint=endpoint,
        transport=transport,
        timeout_seconds=timeout_seconds,
    )
    if payload.hook_name not in ALLOWED_HOOKS:
        raise SyncError(f"Hook '{payload.hook_name}' is not allowed")

    command: List[str] = list(ALLOWED_HOOKS[payload.hook_name])
    return execute_hook(command)