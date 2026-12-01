"""Exception hierarchy for sync_worker."""


class SyncError(Exception):
    """Base error for synchronization failures."""


class AuthError(SyncError):
    """Raised when remote authentication fails."""


class TransientError(SyncError):
    """Raised on temporary network or upstream failures."""