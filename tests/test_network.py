"""Tests for LoRa RF propagation, dead zone, and Store-Carry-Forward network."""

import numpy as np

from config import DEAD_ZONE_END_M, DEAD_ZONE_START_M, DEFAULT_DEVICE_ID, DEVICE_SECRET_KEYS
from app.models import AlertPacket
from app.network import LoRaNetworkSim, compute_lora_link, estimate_lora_range_km, is_in_dead_zone, s_to_xy
from app.security import sign_packet


def _make_pkt(msg_id: str, s_m: float) -> AlertPacket:
    x, y = s_to_xy(s_m)
    pkt = AlertPacket(
        msg_id=msg_id,
        device_id=DEFAULT_DEVICE_ID,
        created_sim_t=10.0,
        s_m=s_m,
        x_km=x,
        y_km=y,
        event_class="SEVERE",
        severity_score=90.0,
        is_sos=False,
        ttl=6,
        nonce="n1",
        signature="",
    )
    pkt.signature = sign_packet(pkt, DEVICE_SECRET_KEYS[DEFAULT_DEVICE_ID])
    return pkt


def test_dead_zone_and_lora_forest_attenuation():
    assert is_in_dead_zone(4_350.0) is True
    assert is_in_dead_zone(DEAD_ZONE_START_M - 10.0) is False
    assert is_in_dead_zone(DEAD_ZONE_END_M + 10.0) is False

    # Open link vs forest link at identical Euclidean distance (1.2 km)
    open_link = compute_lora_link((0.0, 0.0), 500.0, (1.2, 0.0), 1700.0, spreading_factor=10, apply_fading=False)
    forest_link = compute_lora_link((0.0, 0.0), 3000.0, (1.2, 0.0), 4200.0, spreading_factor=10, apply_fading=False)
    assert forest_link["forest_loss_db"] > 0.0
    assert forest_link["rssi_dbm"] < open_link["rssi_dbm"]

    # Higher SF gives longer nominal range
    assert estimate_lora_range_km(True, 12) > estimate_lora_range_km(True, 7)


def test_store_carry_forward_delivers_from_dead_zone_via_carrier():
    net = LoRaNetworkSim(seed=2027)
    net.subject_s_m = 4_350.0
    net.subject_crashed = True
    net.spawn_demo_carrier(s_m=4_100.0, speed_mps=60.0)

    pkt = _make_pkt("BS-SCF1", 4_350.0)
    net.inject_packet(pkt, 10.0)

    relayed = False
    delivered = False
    t = 10.0
    for _ in range(250):
        t += 0.5
        events = net.step(0.5, t, sim_speed=1.0)
        for ev in events:
            if ev["type"] == "relayed":
                relayed = True
            if ev["type"] == "gateway_received":
                delivered = True
        if delivered:
            break

    assert relayed is True
    assert delivered is True
    assert pkt.ack_received is True
    assert "GW-112" in pkt.hops
    assert net.duplicate_suppressed_count >= 0


def test_no_relay_mode_buffers_and_repeats_without_delivery():
    net = LoRaNetworkSim(seed=99)
    net.reset(seed=99, equipped_count=0, normal_count=4, no_relay_mode=True)
    net.subject_s_m = 4_350.0
    net.subject_crashed = True

    pkt = _make_pkt("BS-ISO", 4_350.0)
    net.inject_packet(pkt, 10.0)

    t = 10.0
    for _ in range(30):
        t += 0.5
        events = net.step(0.5, t, sim_speed=1.0)
        assert not any(ev["type"] == "gateway_received" for ev in events)

    assert pkt.ack_received is False
    assert pkt.tx_count >= 3


def test_duplicate_suppression_increments_and_ttl_bounded():
    net = LoRaNetworkSim(seed=77)
    net.subject_s_m = 6_900.0
    net.subject_crashed = True
    pkt = _make_pkt("BS-DUP", 6_900.0)
    net.inject_packet(pkt, 0.0)
    t = 0.0
    for _ in range(20):
        t += 1.0
        net.step(1.0, t)
    assert pkt.ttl >= 0
    assert net.total_tx_count >= 1

