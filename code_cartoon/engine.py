"""Run the tracer in a separate process and return its result as a dict."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from typing import Any, Dict

TRACER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tracer.py")
MAX_SOURCE = 20000  # characters of code accepted


class CodeTooLong(ValueError):
    pass


def _failure(kind: str, message: str) -> Dict[str, Any]:
    return {"steps": [], "truncated": False, "python": sys.version.split()[0],
            "error": {"type": kind, "msg": message, "line": 0}}


def trace(source: str, *, max_steps: int = 1500, timeout: float = 10.0) -> Dict[str, Any]:
    """Trace ``source`` and return ``{"steps": [...], "truncated": bool, "error": ...}``.

    The program runs in a child process (``python -I``) so an endless loop or a
    crash can never take the caller down; it is killed after ``timeout`` seconds.
    """
    if len(source) > MAX_SOURCE:
        raise CodeTooLong("Please keep the code under %d characters." % MAX_SOURCE)
    payload = json.dumps({"source": source, "max_steps": max_steps}).encode("ascii")
    try:
        proc = subprocess.run(
            [sys.executable, "-I", TRACER],
            input=payload, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return _failure("Timeout", "The program took too long to run. Try smaller numbers or fewer loops.")
    if proc.returncode != 0 or not proc.stdout:
        return _failure("Crashed", "The program used too much time or memory, so it was stopped.")
    return json.loads(proc.stdout.decode("utf-8"))
