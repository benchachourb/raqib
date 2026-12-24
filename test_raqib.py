import asyncio
import sqlite3
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from raqib import SCHEMA, Result, Site, check, check_all, load, report, save


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/slow":
            time.sleep(1)
        self.send_response(500 if self.path == "/broken" else 200)
        self.end_headers()
        self.wfile.write("مرحبا".encode())

    def log_message(self, *_):
        pass


@pytest.fixture(scope="module")
def url():
    server = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()


def test_checks(url):
    sites = [Site("ok", url, "مرحبا"), Site("text", url, "missing"), Site("broken", url + "/broken"),
             Site("closed", "http://127.0.0.1:1")]
    results = asyncio.run(check_all(sites))
    assert [r.ok for r in results] == [True, False, False, False]
    assert results[1].problem == "text not found: missing" and results[2].problem == "HTTP 500"


def test_timeout(url):
    result = check(Site("slow", url + "/slow", timeout=0.2))
    assert not result.ok and "timed out" in result.problem


def test_report_uptime_and_escaping():
    db = sqlite3.connect(":memory:")
    db.execute(SCHEMA)
    site = Site("<b>x</b>", "https://example.com")
    for i, ok in enumerate([True, True, True, False]):
        save(db, [site], [Result(ok, 10, "" if ok else "<script>")], 1000 + i)
    page = report(db, [site])
    assert "75.0%" in page and "&lt;b&gt;x" in page and "<script>" not in page


def test_config(tmp_path):
    file = tmp_path / "s.toml"
    file.write_text('[[site]]\nname="a"\nurl="file:///etc/passwd"')
    with pytest.raises(ValueError):
        load(file)
    file.write_text('[[site]]\nname="a"\nurl="https://a.com"\n[[site]]\nname="a"\nurl="https://b.com"')
    with pytest.raises(ValueError):
        load(file)
