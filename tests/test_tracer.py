"""Tests for the tracer. Run with:  python -m unittest discover -s tests -t . -v"""
import unittest

from code_cartoon import trace
from code_cartoon.engine import CodeTooLong


def events(result):
    return [s["e"] for s in result["steps"]]


def top_vars(step):
    """Plain {name: text} view of the innermost frame's variables."""
    return {k: v["v"] for k, v in step["s"][-1]["v"].items() if "v" in v}


class BasicTests(unittest.TestCase):
    def test_loop_records_each_iteration(self):
        r = trace("total = 0\nfor i in range(3):\n    total += i\n")
        self.assertIsNone(r["error"])
        self.assertFalse(r["truncated"])
        self.assertEqual(events(r)[0], "call")
        self.assertEqual(events(r)[-1], "end")
        line3 = [s for s in r["steps"] if s["e"] == "line" and s["ln"] == 3]
        self.assertEqual(len(line3), 3)
        # state is shown BEFORE the line runs: total on the 3rd visit holds 0 + 1
        self.assertEqual(top_vars(line3[2])["total"], "1")
        self.assertEqual(top_vars(line3[2])["i"], "2")

    def test_recursion_depth_and_returns(self):
        code = "def f(n):\n    if n <= 1:\n        return 1\n    return n * f(n - 1)\n\nf(3)\n"
        r = trace(code)
        self.assertEqual(max(s["d"] for s in r["steps"]), 4)  # module + f(3) + f(2) + f(1)
        returns = [s["r"]["v"] for s in r["steps"] if s["e"] == "return" and s["f"] == "f"]
        self.assertEqual(returns, ["1", "2", "6"])
        calls = [top_vars(s)["n"] for s in r["steps"] if s["e"] == "call" and s["f"] == "f"]
        self.assertEqual(calls, ["3", "2", "1"])

    def test_print_output_is_captured_in_order(self):
        r = trace("print('a')\nprint('b')\n")
        self.assertEqual("".join(s["o"] for s in r["steps"]), "a\nb\n")

    def test_lists_dicts_and_objects_are_structured(self):
        code = ("class P:\n    def __init__(self):\n        self.x = 1\n"
                "nums = [1, 2]\ninfo = {'k': 'v'}\np = P()\nend = 0\n")
        r = trace(code)
        last = [s for s in r["steps"] if s["e"] == "line"][-1]["s"][-1]["v"]
        self.assertEqual(last["nums"]["k"], "seq")
        self.assertEqual([i["v"] for i in last["nums"]["items"]], ["1", "2"])
        self.assertEqual(last["info"]["k"], "map")
        self.assertEqual(last["p"]["k"], "obj")
        self.assertEqual(last["p"]["items"][0][0], "x")

    def test_self_referencing_list_does_not_crash(self):
        r = trace("a = []\na.append(a)\nb = 1\n")
        self.assertIsNone(r["error"])

    def test_comprehensions_do_not_add_frames(self):
        r = trace("ys = [x * 2 for x in range(3)]\nprint(ys)\n")
        names = {f["n"] for s in r["steps"] for f in s["s"]}
        self.assertEqual(names, {"<module>"})

    def test_large_values_are_shortened(self):
        r = trace("s = 'x' * 500\nn = list(range(100))\nz = 0\n")
        v = [s for s in r["steps"] if s["e"] == "line"][-1]["s"][-1]["v"]
        self.assertLessEqual(len(v["s"]["v"]), 60)
        self.assertEqual(len(v["n"]["items"]), 16)
        self.assertEqual(v["n"]["n"], 100)


class ErrorTests(unittest.TestCase):
    def test_uncaught_exception_is_reported_with_line(self):
        r = trace("x = 1\ny = 1 / 0\n")
        self.assertEqual(r["error"]["type"], "ZeroDivisionError")
        self.assertEqual(r["error"]["line"], 2)
        self.assertIn("exception", events(r))
        self.assertEqual(events(r)[-1], "end")

    def test_exception_inside_function_shows_both_frames(self):
        r = trace("def boom():\n    return 1 // 0\n\nboom()\n")
        exc = [s for s in r["steps"] if s["e"] == "exception"]
        self.assertEqual([s["f"] for s in exc], ["boom", "<module>"])
        self.assertEqual(r["error"]["line"], 2)  # the line inside boom() that failed

    def test_caught_exception_continues(self):
        r = trace("try:\n    1 / 0\nexcept ZeroDivisionError:\n    ok = True\n")
        self.assertIsNone(r["error"])
        self.assertIn("exception", events(r))

    def test_syntax_error(self):
        r = trace("x = (1 +\n")
        self.assertEqual(r["error"]["type"], "SyntaxError")
        self.assertEqual(r["steps"], [])

    def test_endless_loop_is_cut_off(self):
        r = trace("while True:\n    pass\n", max_steps=40)
        self.assertTrue(r["truncated"])
        self.assertEqual(len(r["steps"]), 41)  # 40 recorded + the closing "end" step

    def test_endless_loop_with_bare_except_still_stops(self):
        code = "while True:\n    try:\n        pass\n    except:\n        pass\n"
        r = trace(code, max_steps=40)
        self.assertTrue(r["truncated"])

    def test_runaway_recursion_is_cut_off(self):
        r = trace("def f(n):\n    return f(n + 1)\nf(0)\n", max_steps=100)
        self.assertTrue(r["truncated"])
        self.assertLessEqual(len(r["steps"][-1]["s"]), 10)  # stored stack is capped

    def test_timeout_is_reported(self):
        r = trace("x = 1\n", timeout=0.001)
        self.assertEqual(r["error"]["type"], "Timeout")

    def test_code_too_long(self):
        with self.assertRaises(CodeTooLong):
            trace("x = 1\n" * 10000)


class SafetyTests(unittest.TestCase):
    def test_unlisted_import_blocked(self):
        for module in ("os", "subprocess", "socket", "sys"):
            r = trace("import %s\n" % module)
            self.assertEqual(r["error"]["type"], "ImportError", module)

    def test_allowed_import_works(self):
        r = trace("import math\nfrom collections import deque\nx = math.sqrt(16)\nq = deque([1])\n")
        self.assertIsNone(r["error"])

    def test_dangerous_builtins_removed(self):
        for snippet in ("open('x.txt', 'w')", "eval('1+1')", "exec('x=1')"):
            r = trace(snippet + "\n")
            self.assertEqual(r["error"]["type"], "NameError", snippet)

    def test_input_gives_friendly_error(self):
        r = trace("name = input()\n")
        self.assertEqual(r["error"]["type"], "RuntimeError")
        self.assertIn("input()", r["error"]["msg"])

    def test_program_cannot_write_to_real_stdout(self):
        # print goes to the captured buffer; the JSON on stdout must stay intact
        r = trace("print('hello')\nimport math\n")
        self.assertEqual("".join(s["o"] for s in r["steps"]), "hello\n")


if __name__ == "__main__":
    unittest.main()
