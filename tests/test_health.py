from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health():
    assert client.get("/health").json()["status"] == "ok"


def test_rejects_unknown_host():
    assert client.get("/health", headers={"host": "evil.example"}).status_code == 400


def test_no_cors_for_websites():
    res = client.get("/health", headers={"origin": "https://evil.example"})
    assert "access-control-allow-origin" not in res.headers
