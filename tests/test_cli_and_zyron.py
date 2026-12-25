"""Tests for Typer CLI commands and Zyron integration adapter."""

import json
import pytest
from typer.testing import CliRunner

from arc.cli.main import app
from arc.zyron import ZyronClient


runner = CliRunner()


def test_cli_status_and_cache_json():
    res = runner.invoke(app, ["status", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert data["status"] == "ok"

    res_cache = runner.invoke(app, ["cache", "stats", "--json"])
    assert res_cache.exit_code == 0
    cache_data = json.loads(res_cache.stdout)
    assert "db_path" in cache_data


def test_cli_llm_status_json():
    res = runner.invoke(app, ["llm", "status", "--json"])
    assert res.exit_code == 0
    data = json.loads(res.stdout)
    assert "CPU-only" in data["gpu_mode"]


def test_zyron_client_validation_and_health(tmp_path):
    client = ZyronClient(db_path=tmp_path / "zyron.db")
    bad = client.handle_json({"task": "unknown_task"})
    assert bad["status"] == "error"

    health = client.handle_json({"task": "health"})
    assert health["status"] == "success"
    assert "system" in health
    assert "llm" in health


@pytest.mark.asyncio
async def test_browser_navigation_local_server():
    import threading
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from arc.browser.engine import BrowserEngine, check_chromium_available

    ok, _ = check_chromium_available()
    if not ok:
        pytest.skip("Chromium binary not installed")

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.end_headers()
            self.wfile.write(
                b"<html><head><title>Local Arc Test</title></head>"
                b"<body><h1>Hello Arc</h1><p>Headless Chromium works.</p></body></html>"
            )

        def log_message(self, format, *args):
            pass

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        engine = BrowserEngine(allow_private=True)
        res = await engine.fetch(f"http://127.0.0.1:{port}/")
        assert res.error is None
        assert res.status_code == 200
        assert res.page is not None
        assert res.page.title == "Local Arc Test"
        assert "Headless Chromium works." in res.page.text
    finally:
        server.shutdown()
        server.server_close()
