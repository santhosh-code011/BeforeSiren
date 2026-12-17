"""End-to-end tests for BeforeSirenSimulator scenarios, Demo Mode, Replay, and Export."""

from app.simulator import BeforeSirenSimulator


def test_simulator_severe_crash_end_to_end():
    sim = BeforeSirenSimulator(seed=2027)
    sim.trigger_scenario("severe")
    assert sim.state_machine.state == "SENT"

    # Advance until gateway receives, hospital 1 declines, hospital 2 accepts & ambulance dispatches
    for _ in range(300):
        sim.step(0.25)
        if sim.state_machine.state == "AMBULANCE_DISPATCHED":
            break

    assert sim.state_machine.state == "AMBULANCE_DISPATCHED"
    assert sim.dispatch.accepted_hospital is not None
    assert sim.dispatch.ambulance_active is True


def test_simulator_coma_and_pothole_and_cancel():
    sim = BeforeSirenSimulator(seed=2027)
    sim.trigger_scenario("pothole")
    assert sim.state_machine.state == "IDLE"

    sim.trigger_scenario("minor")
    assert sim.state_machine.state == "HOLD"
    sim.trigger_scenario("cancel")
    assert sim.state_machine.state == "CANCELLED"

    sim.trigger_scenario("coma")
    assert sim.state_machine.state == "SENT"
    assert sim.state_machine.coma_mode is True


def test_simulator_fake_alert_replay_and_export():
    sim = BeforeSirenSimulator(seed=2027)
    sim.trigger_scenario("fake_alert")
    assert sim.verifier.rejected_count == 2
    assert sim.state_machine.state == "IDLE"

    for _ in range(10):
        sim.step(0.25)
    rep = sim.start_replay()
    assert rep["ok"] is True
    exp = sim.export_json()
    assert "replay_frames" in exp
    assert "timeline" in exp


def test_demo_mode_deterministic_timeline():
    sim = BeforeSirenSimulator(seed=2027)
    sim.trigger_scenario("demo")
    assert sim.demo_active is True

    states_seen = set()
    for _ in range(260):
        st = sim.step(0.4)
        states_seen.add(st["state_machine"]["state"])
    assert "SENT" in states_seen
    assert "RECEIVED" in states_seen or "AMBULANCE_DISPATCHED" in states_seen
    assert "AMBULANCE_DISPATCHED" in states_seen
