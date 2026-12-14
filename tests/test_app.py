"""Tests del lanzador (sólo librería estándar): python3 -m unittest discover -s tests

Usan una carpeta de datos temporal y un puerto libre en 127.0.0.1: no tocan ninguna instancia real.
"""
import json
import os
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

TMP = tempfile.TemporaryDirectory()
os.environ["LAUNCHER_DATA"] = TMP.name
os.environ["LAUNCHER_BIND"] = "127.0.0.1"
os.environ["LAUNCHER_SERVER_HOSTS"] = "192.0.2.10,myserver.lan"
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app  # noqa: E402


class Unit(unittest.TestCase):
    def test_pin_hash(self):
        app.write_json(app.CONFIG, {"pin_hash": app.hash_pin("1234")}, 0o600)
        self.assertTrue(app.check_pin("1234"))
        self.assertFalse(app.check_pin("4321"))
        self.assertEqual(os.stat(app.CONFIG).st_mode & 0o777, 0o600)

    def test_probe_url(self):
        self.assertEqual(app.probe_url("http://{host}:8080/x"), "http://127.0.0.1:8080/x")
        self.assertEqual(app.probe_url("https://myserver.lan:8443"), "https://127.0.0.1:8443/")
        self.assertEqual(app.probe_url("https://example.com/"), "https://example.com/")

    def test_link_port(self):
        self.assertEqual(app.link_port("http://{host}:8096/"), 8096)
        self.assertEqual(app.link_port("https://{host}/"), 443)

    def test_example_links_valid(self):
        links = json.loads((Path(__file__).resolve().parent.parent / "examples/links.example.json").read_text())
        for l in links:
            self.assertTrue(l["url"].startswith(("http://", "https://")))


class Http(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = app.Server(("127.0.0.1", 0), app.Handler)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()
        app.write_json(app.CONFIG, {"pin_hash": app.hash_pin("2468")}, 0o600)

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()

    def req(self, path, data=None, headers=None):
        h = {"X-Lanzador": "1", "Content-Type": "application/json", **(headers or {})}
        body = json.dumps(data).encode() if data is not None else None
        r = urllib.request.Request(self.base + path, data=body, headers=h, method="POST" if body else "GET")
        try:
            with urllib.request.urlopen(r, timeout=5) as resp:
                return resp.status, resp.headers, json.loads(resp.read() or b"null") \
                    if resp.headers.get_content_type() == "application/json" else None
        except urllib.error.HTTPError as e:
            return e.code, e.headers, None

    def test_index_and_links(self):
        code, headers, _ = self.req("/")
        self.assertEqual(code, 200)
        self.assertIn("frame-ancestors 'none'", headers["Content-Security-Policy"])
        code, _, d = self.req("/api/links")
        self.assertEqual(code, 200)
        self.assertTrue(d["has_pin"])
        self.assertFalse(d["editing"])

    def test_path_traversal(self):
        self.assertEqual(self.req("/static/../app.py")[0], 404)
        self.assertEqual(self.req("/icons/../config.json")[0], 404)

    def test_csrf_header_required(self):
        r = urllib.request.Request(self.base + "/api/pin", data=b'{"pin":"2468"}', method="POST")
        with self.assertRaises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(r, timeout=5)
        self.assertEqual(e.exception.code, 403)

    def test_edit_requires_pin(self):
        self.assertEqual(self.req("/api/links", {"links": []})[0], 401)
        self.assertEqual(self.req("/api/pin", {"pin": "0000"})[0], 401)
        code, headers, _ = self.req("/api/pin", {"pin": "2468"})
        self.assertEqual(code, 200)
        cookie = headers["Set-Cookie"].split(";")[0]
        links = [{"name": "Test", "url": "http://{host}:9/", "color": "#000"}]
        self.assertEqual(self.req("/api/links", {"links": links}, {"Cookie": cookie})[0], 200)
        saved = json.loads(app.LINKS.read_text())
        self.assertEqual(saved[0]["name"], "Test")
        self.assertEqual(self.req("/api/links", {"links": [{"url": "javascript:x"}]}, {"Cookie": cookie})[0], 400)


if __name__ == "__main__":
    unittest.main()
