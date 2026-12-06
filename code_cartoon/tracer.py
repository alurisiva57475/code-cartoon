"""Run a Python snippet under ``sys.settrace`` and record every step.

This file is deliberately self-contained (standard library only, no relative
imports) because it is launched as its own process::

    python -I tracer.py  < {"source": "...", "max_steps": 1500}

It prints one JSON document to stdout::

    {"steps": [...], "truncated": false, "error": null, "python": "3.13.1"}

Each step shows the state *before* the shown line runs (like Python Tutor):

    e   event: "call" | "line" | "return" | "exception" | "end"
    ln  line number in the snippet
    f   name of the running function ("<module>" at top level)
    d   total call depth
    o   text printed since the previous step
    s   the call stack, outermost first: [{"n": name, "ln": line, "v": {var: value}}]
    r   (return steps) the returned value
    x   (exception steps) "ErrorType: message"

IMPORTANT: this is a teaching tool, not a security sandbox. Imports are limited
to a short allow-list and file/eval builtins are removed to prevent accidents,
but you should only run code you wrote or trust.
"""
import builtins
import collections
import json
import os
import sys
import types

FILENAME = "<snippet>"
SKIP_NAMES = {"<listcomp>", "<dictcomp>", "<setcomp>", "<genexpr>"}
ALLOWED_MODULES = {
    "math", "cmath", "random", "collections", "itertools", "functools", "string",
    "heapq", "bisect", "re", "json", "datetime", "typing", "dataclasses", "copy",
    "statistics", "operator", "decimal", "fractions", "enum", "abc", "textwrap",
    "array", "numbers", "__future__",
}
REMOVED_BUILTINS = ("open", "exec", "eval", "compile", "breakpoint", "help", "exit", "quit")

MAX_OUT = 20000      # characters of printed output kept
MAX_VARS = 12        # variables shown per frame
MAX_ITEMS = 16       # list / dict items shown
MAX_TEXT = 60        # characters of one value
MAX_STACK = 10       # frames stored per step
MAX_BYTES = 4000000  # stop recording after this much JSON

_real_import = builtins.__import__


def short_repr(value, limit=MAX_TEXT):
    try:
        text = repr(value)
    except Exception:
        text = "<unprintable %s>" % type(value).__name__
    return text if len(text) <= limit else text[: limit - 1] + "…"


def ser(value, depth=0, seen=None):
    """Turn a value into a small JSON-friendly description."""
    if seen is None:
        seen = set()
    name = type(value).__name__
    if value is None or isinstance(value, (bool, int, float, complex, str, bytes)):
        return {"t": name, "v": short_repr(value)}
    vid = id(value)
    if vid in seen or depth >= 3:
        return {"t": name, "v": "..."}
    seen = seen | {vid}
    try:
        if isinstance(value, (list, tuple, set, frozenset, collections.deque)):
            items = []
            for k, item in enumerate(value):
                if k >= MAX_ITEMS:
                    break
                items.append(ser(item, depth + 1, seen))
            return {"t": name, "k": "seq", "n": len(value), "items": items}
        if isinstance(value, dict):
            pairs = []
            for k, (key, item) in enumerate(value.items()):
                if k >= MAX_ITEMS:
                    break
                pairs.append([ser(key, depth + 1, seen), ser(item, depth + 1, seen)])
            return {"t": name, "k": "map", "n": len(value), "items": pairs}
        if callable(value):
            return {"t": "function", "v": getattr(value, "__name__", name)}
        attrs = getattr(value, "__dict__", None)
        if isinstance(attrs, dict):
            fields = [
                [key, ser(item, depth + 1, seen)]
                for key, item in list(attrs.items())[:8]
                if not key.startswith("__")
            ]
            return {"t": name, "k": "obj", "items": fields}
    except Exception:
        pass
    return {"t": name, "v": short_repr(value)}


def is_visible(frame):
    code = frame.f_code
    if code.co_filename != FILENAME or code.co_name in SKIP_NAMES:
        return False
    # class bodies are neither the module nor an optimised function: hide them
    return code.co_name == "<module>" or bool(code.co_flags & 0x1)


def visible_stack(frame):
    stack = []
    while frame is not None:
        if is_visible(frame):
            stack.append(frame)
        frame = frame.f_back
    stack.reverse()
    return stack


def frame_vars(frame):
    at_top = frame.f_code.co_name == "<module>"
    shown = {}
    for key, value in list(frame.f_locals.items()):
        if key.startswith("__"):
            continue
        if at_top and isinstance(
            value, (types.FunctionType, types.ModuleType, type, types.BuiltinFunctionType)
        ):
            continue
        shown[key] = ser(value)
        if len(shown) >= MAX_VARS:
            break
    return shown


class Out:
    """Collects everything the program prints."""

    encoding = "utf-8"

    def __init__(self):
        self.parts = []
        self.total = 0

    def write(self, text):
        if self.total < MAX_OUT:
            self.parts.append(text[: MAX_OUT - self.total])
        self.total += len(text)
        return len(text)

    def flush(self):
        pass

    def isatty(self):
        return False

    def take(self):
        text = "".join(self.parts)
        self.parts = []
        return text


class Recorder:
    def __init__(self, max_steps):
        self.steps = []
        self.max_steps = max_steps
        self.out = Out()
        self.size = 0

    # --- trace functions -------------------------------------------------
    def global_trace(self, frame, event, arg):
        if event != "call" or not is_visible(frame):
            return None
        self.record(frame, "call", arg)
        return self.local_trace

    def local_trace(self, frame, event, arg):
        if event in ("line", "return", "exception"):
            self.record(frame, event, arg)
        return self.local_trace

    # --- recording -------------------------------------------------------
    def record(self, frame, event, arg):
        if len(self.steps) >= self.max_steps or self.size > MAX_BYTES:
            self.stop_now()
        stack = visible_stack(frame)
        step = {
            "e": event,
            "ln": frame.f_lineno,
            "f": frame.f_code.co_name,
            "d": len(stack),
            "o": self.out.take(),
            "s": [
                {"n": f.f_code.co_name, "ln": f.f_lineno, "v": frame_vars(f)}
                for f in stack[-MAX_STACK:]
            ],
        }
        if event == "return":
            step["r"] = ser(arg)
        elif event == "exception":
            kind, value = arg[0], arg[1]
            step["x"] = short_repr("%s: %s" % (kind.__name__, value), 120).strip("'\"")
        self.steps.append(step)
        self.size += len(json.dumps(step))

    def result(self, error, truncated):
        self.steps.append(
            {"e": "end", "ln": 0, "f": "", "d": 0, "o": self.out.take(), "s": []}
        )
        return {
            "steps": self.steps,
            "truncated": truncated,
            "error": error,
            "python": sys.version.split()[0],
        }

    def stop_now(self):
        """Too many steps: report what we have and leave immediately.

        os._exit is used because a bare ``except:`` in the user's code could
        swallow any exception we raised to stop an endless loop.
        """
        sys.settrace(None)
        emit(self.result(None, True))
        os._exit(0)


def emit(result):
    sys.__stdout__.write(json.dumps(result))
    sys.__stdout__.flush()


def _no_input(*_args, **_kwargs):
    raise RuntimeError("input() is not supported here; put the value in the code instead")


def _guarded_import(name, globals=None, locals=None, fromlist=(), level=0):
    if level == 0 and name.split(".")[0] not in ALLOWED_MODULES:
        raise ImportError("module '%s' is not available in this visualizer" % name)
    return _real_import(name, globals, locals, fromlist, level)


def safe_builtins():
    table = dict(vars(builtins))
    for name in REMOVED_BUILTINS:
        table.pop(name, None)
    table["input"] = _no_input
    table["__import__"] = _guarded_import
    return table


def describe(exc):
    line = 0
    tb = exc.__traceback__
    while tb is not None:
        if tb.tb_frame.f_code.co_filename == FILENAME:
            line = tb.tb_lineno
        tb = tb.tb_next
    return {"type": type(exc).__name__, "msg": str(exc), "line": line}


def limit_resources():
    try:
        import resource
    except ImportError:  # Windows
        return
    for which, value in (("RLIMIT_CPU", 10), ("RLIMIT_AS", 2 << 30)):
        try:
            setting = getattr(resource, which)
            resource.setrlimit(setting, (value, value))
        except (AttributeError, ValueError, OSError):
            pass


def main():
    request = json.loads(sys.stdin.read())
    source = request["source"]
    max_steps = int(request.get("max_steps", 1500))
    limit_resources()

    try:
        code = compile(source, FILENAME, "exec")
    except SyntaxError as exc:
        emit({"steps": [], "truncated": False, "python": sys.version.split()[0],
              "error": {"type": "SyntaxError", "msg": exc.msg, "line": exc.lineno or 0}})
        return

    recorder = Recorder(max_steps)
    env = {"__name__": "__main__", "__builtins__": safe_builtins()}
    sys.stdout = sys.stderr = recorder.out
    error = None
    sys.settrace(recorder.global_trace)
    try:
        exec(code, env)
    except SystemExit:
        pass
    except BaseException as exc:  # the user's program crashed: that is a result, not our bug
        error = describe(exc)
    finally:
        sys.settrace(None)
        sys.stdout = sys.__stdout__
        sys.stderr = sys.__stderr__
    emit(recorder.result(error, False))


if __name__ == "__main__":
    main()
