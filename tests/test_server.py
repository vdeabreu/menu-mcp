"""Remote server startup checks (run in a subprocess: importing server.py reads the configuration)."""

import os
import subprocess
import sys

BASE_ENV = {"PUBLIC_URL": "https://menu.example.com", "MCP_PASSWORD": "x" * 24}


def _run(tmp_path, code, **env):
    full = {**os.environ, **BASE_ENV, "DATA_DIR": str(tmp_path), **env}
    full = {k: v for k, v in full.items() if v is not None}
    return subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=full)


def test_starts_with_all_tools(tmp_path):
    r = _run(tmp_path, "import asyncio; from menu_mcp import server; "
                       "print(sorted(t.name for t in asyncio.run(server.mcp.list_tools())))")
    assert r.returncode == 0, r.stderr
    assert "set_meals" in r.stdout and "shopping_list" in r.stdout


def test_refuses_public_listen_address(tmp_path):
    r = _run(tmp_path, "from menu_mcp import server", LISTEN_HOST="0.0.0.0")
    assert r.returncode != 0 and "not a loopback address" in r.stderr


def test_short_password_refused(tmp_path):
    r = _run(tmp_path, "from menu_mcp import server", MCP_PASSWORD="short")
    assert r.returncode != 0 and "at least 20 characters" in r.stderr


def test_page_is_public_but_mcp_needs_a_token(tmp_path):
    code = (
        "from starlette.testclient import TestClient; from menu_mcp import server; "
        "c = TestClient(server.mcp.streamable_http_app(host='127.0.0.1'), base_url='http://127.0.0.1:8768'); "
        "print(c.get('/').status_code, c.get('/api/next').status_code, c.post('/mcp', json={}).status_code, "
        "c.get('/health').status_code)"
    )
    r = _run(tmp_path, code, PUBLIC_URL="http://127.0.0.1:8768")
    assert r.returncode == 0, r.stderr
    assert r.stdout.split() == ["200", "200", "401", "200"]


def test_icons_are_served_and_declared(tmp_path):
    code = (
        "from starlette.testclient import TestClient; from menu_mcp import server; "
        "c = TestClient(server.mcp.streamable_http_app(host='127.0.0.1'), base_url='http://127.0.0.1:8768'); "
        "rs = [c.get(p) for p in ('/apple-touch-icon.png', '/icon-512.png', '/favicon.png', '/favicon.ico')]; "
        "print([(r.status_code, r.headers['content-type'], r.content[:4] == b'\\x89PNG') for r in rs]); "
        "print('apple-touch-icon' in c.get('/').text)"
    )
    r = _run(tmp_path, code, PUBLIC_URL="http://127.0.0.1:8768")
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines() == [str([(200, "image/png", True)] * 4), "True"]
