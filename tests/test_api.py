from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app

client = TestClient(app)
VALID_KEY = get_settings().api_key_list[0]


def test_health_is_public():
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_ping_without_key_is_401():
    assert client.get("/v1/ping").status_code == 401


def test_ping_with_wrong_key_is_401():
    assert client.get("/v1/ping", headers={"X-API-Key": "wrong"}).status_code == 401


def test_ping_with_valid_key_is_200():
    r = client.get("/v1/ping", headers={"X-API-Key": VALID_KEY})
    assert r.status_code == 200
    assert r.json() == {"message": "pong"}