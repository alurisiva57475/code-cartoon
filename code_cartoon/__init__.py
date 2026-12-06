"""Code-to-Cartoon: watch Python code run, one step at a time."""

__version__ = "0.1.0"

from .engine import trace  # noqa: E402,F401

__all__ = ["trace", "__version__"]
