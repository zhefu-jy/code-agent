"""Local post-sync hook executor."""

import subprocess
from typing import Sequence


def execute_hook(command: Sequence[str]) -> int:
    """Execute a local hook command via subprocess and return its exit code."""
    completed = subprocess.run(list(command), check=False)
    return completed.returncode