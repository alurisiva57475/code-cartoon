"""Tests for the web server and the command line."""
import json
import os
import tempfile
import threading
import unittest
import urllib.error
import urllib.request

from code_cartoon import cli, server


class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = server.make_server(0)
        cls.base = "http://127.0.0.1:%d" % cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def post(self, route, payload, headers=None):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        req = urllib.request.Request(self.base + route, data=data, method="POST",
                                     headers=dict({"Content-Type": "application/json"}, **(headers or {})))
        try:
            with urllib.request.urlopen(req) as resp:
                return resp.status, resp.read().decode("utf-8")
        except urllib.error.HTTPError as exc:
            return exc.code, exc.read().decode("utf-8")

    def test_home_page(self):
        with urllib.request.urlopen(self.base + "/") as resp:
            page = resp.read().decode("utf-8")
        self.assertIn("Code-to-Cartoon", page)
        self.assertIn("/api/trace", page)

    def test_trace_endpoint(self):
        status, body = self.post("/api/trace", {"code": "x = 1\nprint(x)\n"})
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(data["steps"][-1]["e"], "end")
        self.assertEqual("".join(s["o"] for s in data["steps"]), "1\n")

    def test_syntax_error_is_a_normal_response(self):
        status, body = self.post("/api/trace", {"code": "def ("})
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body)["error"]["type"], "SyntaxError")

    def test_bad_requests(self):
        self.assertEqual(self.post("/api/trace", b"not json")[0], 400)
        self.assertEqual(self.post("/api/trace", {"code": ""})[0], 400)
        self.assertEqual(self.post("/api/trace", {"code": 5})[0], 400)
        self.assertEqual(self.post("/api/trace", {"nope": 1})[0], 400)
        self.assertEqual(self.post("/api/other", {"code": "x=1"})[0], 404)

    def test_code_too_long(self):
        status, body = self.post("/api/trace", {"code": "x = 1\n" * 4000})
        self.assertEqual(status, 400)
        self.assertIn("under", json.loads(body)["error"])

    def test_foreign_origin_rejected(self):
        status, _ = self.post("/api/trace", {"code": "x = 1"}, headers={"Origin": "https://evil.example"})
        self.assertEqual(status, 403)

    def test_export_has_trace_baked_in(self):
        status, page = self.post("/api/export", {"code": "y = 2\n"})
        self.assertEqual(status, 200)
        self.assertNotIn(server.PRELOAD_SLOT, page)
        self.assertIn('"steps"', page)
        self.assertIn("y = 2", page)

    def test_export_cannot_break_out_of_script_tag(self):
        _, page = self.post("/api/export", {"code": "s = '</script><b>hi</b>'\n"})
        self.assertEqual(page.count("</script>"), 1)  # only the page's own closing tag


class CliTests(unittest.TestCase):
    def test_file_to_html(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "demo.py")
            with open(src, "w") as fh:
                fh.write("a = 1\nb = a + 1\n")
            self.assertEqual(cli.main([src]), 0)
            with open(os.path.join(tmp, "demo.html"), encoding="utf-8") as fh:
                page = fh.read()
            self.assertIn("b = a + 1", page)
            self.assertNotIn(server.PRELOAD_SLOT, page)

    def test_missing_file(self):
        self.assertEqual(cli.main(["/no/such/file.py"]), 2)

    def test_syntax_error_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = os.path.join(tmp, "bad.py")
            with open(src, "w") as fh:
                fh.write("def (\n")
            self.assertEqual(cli.main([src]), 1)
            self.assertFalse(os.path.exists(os.path.join(tmp, "bad.html")))


if __name__ == "__main__":
    unittest.main()
