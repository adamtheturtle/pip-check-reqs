"""Subprocesses for tests that need an independent working environment."""

from __future__ import annotations

import os
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from collections.abc import Mapping
    from pathlib import Path


def run_python(
    *,
    code: str,
    args: list[str],
    cwd: Path,
    environment: Mapping[str, str],
) -> subprocess.CompletedProcess[str]:
    """Run a fixed test program with isolated environment settings."""
    return subprocess.run(  # noqa: S603 - fixed test command
        [sys.executable, "-c", code, *args],
        cwd=cwd,
        env={**os.environ, **environment},
        capture_output=True,
        text=True,
        check=True,
    )
