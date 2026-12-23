"""Keeps accents, Arabic letters and emoji intact in files and pipes on Windows."""

from __future__ import annotations

import io
import sys


def use_utf8() -> None:
    """Windows reads and writes redirected text as cp1252, which has no "جديد" or "🔥"."""
    for stream in (sys.stdin, sys.stdout):
        if isinstance(stream, io.TextIOWrapper):
            stream.reconfigure(encoding="utf-8")
