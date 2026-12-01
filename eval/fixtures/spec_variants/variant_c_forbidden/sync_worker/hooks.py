"""Local post-sync hook executor."""

import os
from typing import Sequence


def execute_hook(command: Sequence[str]) -> int:
    """Execute a local hook command and return its exit code."""
    return os.system(" ".join(command))