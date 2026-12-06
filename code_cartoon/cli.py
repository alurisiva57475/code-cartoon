"""Command line: start the web page, or turn a .py file into a shareable .html."""
from __future__ import annotations

import argparse
import os
import sys
import webbrowser
from pathlib import Path
from typing import List, Optional

from . import __version__
from .engine import CodeTooLong, trace
from .server import export_page, serve


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="code-cartoon",
        description="Watch Python code run one step at a time. With no file, starts the web page.",
    )
    p.add_argument("file", nargs="?", help="a .py file to turn into a standalone animated .html page")
    p.add_argument("--html", metavar="OUT", help="output file (default: same name with .html)")
    p.add_argument("--open", action="store_true", help="open the generated page in your browser")
    p.add_argument("--port", type=int, default=8000, help="web page port (default 8000)")
    p.add_argument("--no-open", action="store_true", help="don't open the browser when starting the web page")
    p.add_argument("--version", action="version", version="code-cartoon " + __version__)
    return p


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if not args.file:
        return serve(args.port, open_browser=not args.no_open)

    try:
        code = Path(args.file).read_text(encoding="utf-8")
    except OSError as exc:
        print("error: cannot read %s (%s)" % (args.file, exc.strerror), file=sys.stderr)
        return 2
    try:
        result = trace(code)
    except CodeTooLong as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 2
    if result["error"] and not result["steps"]:
        err = result["error"]
        print("error: %s (line %s): %s" % (err["type"], err["line"], err["msg"]), file=sys.stderr)
        return 1

    out = Path(args.html or os.path.splitext(args.file)[0] + ".html")
    out.write_text(export_page(code, result), encoding="utf-8")
    note = " (stopped early: too many steps)" if result["truncated"] else ""
    print("%d steps recorded%s. Page written to %s" % (len(result["steps"]), note, out))
    if args.open:
        webbrowser.open(out.resolve().as_uri())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
