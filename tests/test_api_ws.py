"""Integration tests for FastAPI REST endpoints and WebSocket stream."""

from fastapi.testclient import TestClient
from app.main import app


def test_health_and_state_endpoints():
    with TestClient(app) as client:
        r = client.get("/api/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"

        st = client.get("/api/state")
        assert st.status_code == 200
        body = st.json()
        assert "sensor_samples" in body
        assert "network" in body
        assert "dispatch" in body


def test_all_scenario_endpoints_and_export():
    with TestClient(app) as client:
        for name in ("pothole", "minor", "cancel", "coma", "sos", "no_relay", "fake_alert", "severe", "demo", "reset"):
            r = client.post(f"/api/scenario/{name}")
            assert r.status_code == 200, f"Failed scenario {name}: {r.text}"

        sp = client.post("/api/speed", json={"speed": 2.0})
        assert sp.status_code == 200
        assert sp.json()["sim_speed"] == 2.0

        sf = client.post("/api/sf", json={"sf": 11})
        assert sf.status_code == 200
        assert sf.json()["spreading_factor"] == 11

        exp = client.get("/api/export")
        assert exp.status_code == 200
        assert "disclaimer" in exp.json()

        pause1 = client.post("/api/pause")
        assert pause1.status_code == 200
        assert pause1.json()["paused"] is True
        pause2 = client.post("/api/pause")
        assert pause2.json()["paused"] is False

        bad = client.post("/api/scenario/does_not_exist")
        assert bad.status_code == 400


def test_static_frontend_and_fonts_served():
    with TestClient(app) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "BeforeSiren" in home.text

        css = client.get("/static/css/styles.css")
        assert css.status_code == 200

        for font in (
            "Inter-Regular.woff2",
            "Inter-SemiBold.woff2",
            "Inter-Bold.woff2",
            "JetBrainsMono-Regular.woff2",
            "JetBrainsMono-SemiBold.woff2",
        ):
            r = client.get(f"/static/fonts/{font}")
            assert r.status_code == 200
            assert len(r.content) > 5000



def test_websocket_streams_valid_snapshot():
    with TestClient(app) as client:
        with client.websocket_connect("/ws") as ws:
            msg = ws.receive_json()
            assert "state_machine" in msg
            assert "sensor_samples" in msg
            ws.send_text("ping")
            pong = ws.receive_json()
            assert "type" in pong or "state_machine" in pong
