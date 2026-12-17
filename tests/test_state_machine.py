"""Tests for BeforeSiren AlertStateMachine."""

from config import HOLD_DURATION_SIM_SEC, RECALL_WINDOW_SIM_SEC
from app.state_machine import AlertStateMachine


def test_severe_crash_zero_action_and_coma_immediate_send():
    sm = AlertStateMachine()
    state = sm.trigger_detection("SEVERE", 92.0, ts_sim=10.0, coma_mode=True)
    assert state == "SENT"
    assert sm.coma_mode is True
    assert [h.to_state for h in sm.history] == ["DETECTED", "SENT"]


def test_minor_jolt_holds_10_sim_minutes_and_can_cancel():
    sm = AlertStateMachine()
    state = sm.trigger_detection("MINOR", 51.0, ts_sim=20.0)
    assert state == "HOLD"
    assert sm.hold_remaining_sim_sec(20.0) == HOLD_DURATION_SIM_SEC

    # Cancel at 300 sim seconds
    ok, _ = sm.cancel(ts_sim=320.0)
    assert ok is True
    assert sm.state == "CANCELLED"
    # Should never escalate after cancel
    assert sm.step(ts_sim=700.0) is None
    assert sm.state == "CANCELLED"


def test_minor_jolt_escalates_if_uncancelled_after_10_sim_minutes():
    sm = AlertStateMachine()
    sm.trigger_detection("MINOR", 55.0, ts_sim=100.0)
    assert sm.step(ts_sim=699.0) is None
    assert sm.state == "HOLD"
    res = sm.step(ts_sim=700.0)
    assert res == "SENT"
    assert sm.state == "SENT"


def test_severe_recall_within_and_after_10_sim_minutes():
    sm = AlertStateMachine()
    sm.trigger_detection("SEVERE", 88.0, ts_sim=50.0)
    sm.mark_relayed(55.0, "EQ-1")
    sm.mark_received(60.0, "GW-112")
    sm.mark_accepted(65.0, "Tiruvallur Trauma Centre")
    sm.mark_ambulance_dispatched(66.0, "Tiruvallur Trauma Centre")
    assert sm.state == "AMBULANCE_DISPATCHED"

    # Recall within 10 sim minutes (<= 650s)
    ok, _ = sm.cancel(ts_sim=400.0)
    assert ok is True
    assert sm.state == "CANCELLED"
    assert sm.recalled_after_send is True

    # New severe incident where 10 sim minutes expire
    sm2 = AlertStateMachine()
    sm2.trigger_detection("SEVERE", 90.0, ts_sim=0.0)
    ok2, msg2 = sm2.cancel(ts_sim=RECALL_WINDOW_SIM_SEC + 1.0)
    assert ok2 is False
    assert "expired" in msg2.lower()
    assert sm2.state == "SENT"


def test_sos_bypasses_hold_and_non_crashes_stay_idle():
    sm = AlertStateMachine()
    for benign in ("POTHOLE", "HARD_BRAKING", "SPEED_BREAKER", "NORMAL"):
        assert sm.trigger_detection(benign, 15.0, ts_sim=5.0) == "IDLE"
    assert sm.trigger_detection("NORMAL", 0.0, ts_sim=10.0, is_sos=True) == "SENT"
    assert sm.is_sos is True


def test_cancel_when_idle_returns_false():
    sm = AlertStateMachine()
    ok, msg = sm.cancel(ts_sim=5.0)
    assert ok is False
    assert "no active" in msg.lower()


def test_hold_escalates_on_severe_impact_during_hold():
    sm = AlertStateMachine()
    assert sm.trigger_detection("MINOR", 50.0, ts_sim=10.0) == "HOLD"
    assert sm.trigger_detection("SEVERE", 90.0, ts_sim=25.0) == "SENT"


def test_state_machine_to_dict_fields():
    sm = AlertStateMachine()
    sm.trigger_detection("MINOR", 48.0, ts_sim=0.0)
    d = sm.to_dict(ts_sim=100.0)
    assert d["state"] == "HOLD"
    assert d["hold_remaining_sim_sec"] == 500.0
    assert d["can_cancel"] is True

