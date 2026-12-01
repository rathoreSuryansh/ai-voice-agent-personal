import base64
import json

import pytest
from fastapi.testclient import TestClient

from server.api import app
from server import costs, store


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "test.db"))
    with TestClient(app) as test_client:
        yield test_client


def test_search_and_book_once(client):
    listings = client.get("/api/properties", params={"area": "Manipal", "max_price_inr": 8000000, "bedrooms": 2}).json()
    assert len(listings) == 1
    property_id = listings[0]["id"]
    slot = client.get(f"/api/properties/{property_id}/slots").json()[0]
    payload = {"property_id": property_id, "slot_id": slot["id"], "customer_name": "Ananya Rao", "phone": "+919876543210"}
    first = client.post("/api/bookings", json=payload)
    assert first.status_code == 201
    assert first.json()["id"] > 0
    assert client.post("/api/bookings", json=payload).status_code == 409
    assert all(item["id"] != slot["id"] for item in client.get(f"/api/properties/{property_id}/slots").json())
    assert len(client.get("/api/bookings").json()) == 1


def test_slot_must_match_property(client):
    listings = client.get("/api/properties").json()
    first_id, second_id = listings[0]["id"], listings[1]["id"]
    slot = client.get(f"/api/properties/{first_id}/slots").json()[0]
    response = client.post("/api/bookings", json={"property_id": second_id, "slot_id": slot["id"], "customer_name": "Ananya Rao", "phone": "+919876543210"})
    assert response.status_code == 409
    assert client.get("/api/bookings").json() == []


def test_call_summary_and_transcript(client):
    store.begin_call("test-room", "browser")
    store.record_callback("test-room", "Ananya Rao", "+919876543210")
    store.finish_call("test-room", [{"role": "user", "text": "Hello"}], {"model_usage": []}, 850)
    call = client.get("/api/calls").json()[0]
    assert call["outcome"] == "callback_requested"
    assert call["transcript"][0]["text"] == "Hello"
    assert call["avg_latency_ms"] == 850
    assert call["callback_name"] == "Ananya Rao"
    assert call["callback_phone"] == "+919876543210"
    assert client.get("/api/overview").json()["calls"] == 1


def test_cost_estimate_requires_configured_rates(monkeypatch):
    usage = {"model_usage": [
        {"provider": "openai", "model": "gpt-live-transcribe", "audio_duration": 60},
        {"provider": "openai", "model": "gpt-5-mini", "input_tokens": 1000, "output_tokens": 500},
        {"provider": "inworld", "model": "inworld-tts-2-flash", "characters_count": 1000},
    ]}
    assert costs.estimate_usd(usage) is None
    for key, value in zip(costs.RATE_KEYS, ("0.6", "1", "2", "30")):
        monkeypatch.setenv(key, value)
    assert costs.estimate_usd(usage) == 0.632


def test_voice_session_requires_credentials(client, monkeypatch):
    monkeypatch.setattr("server.api.dotenv_values", lambda _: {})
    for key in ("LIVEKIT_URL", "LIVEKIT_API_KEY", "LIVEKIT_API_SECRET"):
        monkeypatch.delenv(key, raising=False)
    response = client.post("/api/voice/session")
    assert response.status_code == 503
    assert "credentials" in response.json()["detail"]


def test_hosted_demo_requires_access_code(client, monkeypatch):
    monkeypatch.setenv("DEMO_ACCESS_CODE", "test-access-code")
    assert client.get("/api/health").status_code == 200
    assert client.get("/api/calls").status_code == 401
    assert client.post("/api/voice/session").status_code == 401
    assert client.get("/api/calls", headers={"X-Demo-Access": "test-access-code"}).status_code == 200


def test_voice_session_scopes_token_and_dispatches_agent(client, monkeypatch):
    monkeypatch.setenv("LIVEKIT_URL", "wss://example.livekit.cloud")
    monkeypatch.setenv("LIVEKIT_API_KEY", "unit-test-key")
    monkeypatch.setenv("LIVEKIT_API_SECRET", "unit-test-secret-with-at-least-32-bytes")
    first = client.post("/api/voice/session")
    second = client.post("/api/voice/session")
    assert first.status_code == second.status_code == 200
    assert first.headers["Cache-Control"] == "no-store"
    assert first.json()["room_name"] != second.json()["room_name"]
    assert first.json()["url"] == "wss://example.livekit.cloud"
    encoded_claims = first.json()["token"].split(".")[1]
    claims = json.loads(base64.urlsafe_b64decode(encoded_claims + "=" * (-len(encoded_claims) % 4)))
    assert claims["video"]["room"] == first.json()["room_name"]
    assert claims["video"]["canPublishSources"] == ["microphone"]
    assert claims["video"]["canPublishData"] is False
    assert claims["roomConfig"]["agents"] == [{"agentName": "harbor-property-agent"}]
