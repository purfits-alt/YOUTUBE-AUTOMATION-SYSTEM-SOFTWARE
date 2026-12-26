"""Phase 15 step B (OAUTH_SECURITY §1): browser protections on every response."""

from __future__ import annotations

from fastapi.testclient import TestClient

from tubeforge.config import Settings
from tubeforge.main import PAGE_CSP, SECURITY_HEADERS, create_app

HOST = {"host": "127.0.0.1:8765"}


def test_every_response_carries_the_protections(settings: Settings) -> None:
    client = TestClient(create_app(settings), base_url="http://127.0.0.1:8765")
    for path in ("/healthz", "/api/v1/auth/me", "/"):
        r = client.get(path, headers=HOST)
        for name, value in SECURITY_HEADERS.items():
            assert r.headers[name] == value, (path, name)
    page = client.get("/", headers=HOST)
    assert page.headers["content-type"].startswith("text/html")
    assert page.headers["Content-Security-Policy"] == PAGE_CSP
    assert "frame-ancestors 'none'" in PAGE_CSP and "script-src 'self';" in PAGE_CSP
    assert "Content-Security-Policy" not in client.get("/healthz", headers=HOST).headers  # JSON, not a page
