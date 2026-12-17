"""Tests for HMAC-SHA256 signing and anti-replay GatewayVerifier."""

from config import DEFAULT_DEVICE_ID, DEVICE_SECRET_KEYS
from app.models import AlertPacket
from app.security import GatewayVerifier, sign_packet


def _signed_packet(msg_id: str = "BS-SEC1", nonce: str = "abc123", ts: float = 50.0) -> AlertPacket:
    pkt = AlertPacket(
        msg_id=msg_id,
        device_id=DEFAULT_DEVICE_ID,
        created_sim_t=ts,
        s_m=4350.0,
        x_km=4.7,
        y_km=2.6,
        event_class="SEVERE",
        severity_score=91.0,
        is_sos=False,
        ttl=6,
        nonce=nonce,
        signature="",
    )
    pkt.signature = sign_packet(pkt, DEVICE_SECRET_KEYS[DEFAULT_DEVICE_ID])
    return pkt


def test_valid_hmac_accepted_and_replay_rejected():
    v = GatewayVerifier()
    pkt = _signed_packet()
    ok1, msg1 = v.verify(pkt, current_sim_t=52.0)
    assert ok1 is True
    assert "VERIFIED" in msg1

    # Replaying exact same packet must be blocked
    ok2, msg2 = v.verify(pkt, current_sim_t=53.0)
    assert ok2 is False
    assert "Replay" in msg2
    assert v.rejected_count == 1


def test_tampered_payload_or_signature_rejected():
    v = GatewayVerifier()
    pkt = _signed_packet(msg_id="BS-TAMPER", nonce="n9")
    pkt.severity_score = 99.0  # tamper after signing
    ok, msg = v.verify(pkt, current_sim_t=52.0)
    assert ok is False
    assert "Invalid HMAC" in msg


def test_unregistered_device_and_stale_timestamp_rejected():
    v = GatewayVerifier()
    pkt = _signed_packet(msg_id="BS-ROGUE", nonce="n10")
    pkt.device_id = "BOX-ROGUE-9999"
    ok1, _ = v.verify(pkt, current_sim_t=52.0)
    assert ok1 is False

    pkt2 = _signed_packet(msg_id="BS-OLD", nonce="n11", ts=10.0)
    ok2, msg2 = v.verify(pkt2, current_sim_t=2500.0)
    assert ok2 is False
    assert "Stale timestamp" in msg2
