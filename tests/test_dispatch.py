"""Tests for Dijkstra road routing, hospital ranking, escalation, and ambulance dispatch."""

from app.dispatch import DispatchManager, build_road_graph, dijkstra_shortest_path
from config import ROAD_GRAPH_NODES


def test_dijkstra_finds_valid_shortest_path():
    adj = build_road_graph()
    coords = {k: (v[0], v[1]) for k, v in ROAD_GRAPH_NODES.items()}
    dist, eta, nodes, route_coords = dijkstra_shortest_path(adj, coords, "HOSP_2", "H3")
    assert dist > 0.0 and dist < 20.0
    assert eta > 0.0
    assert nodes[0] == "HOSP_2" and nodes[-1] == "H3"
    assert len(route_coords) == len(nodes)


def test_dispatch_ranks_and_escalates_on_decline():
    dm = DispatchManager()
    ranked = dm.start_dispatch("BS-TEST1", 4_350.0)
    assert len(ranked) == 4
    assert ranked[0].status == "REQUESTED"

    # Step enough time for #1 (Satyam Forest PHC) to decline and escalate to #2
    escalated = False
    accepted = False
    for _ in range(120):
        events = dm.step(0.25, sim_speed=1.0)
        for ev in events:
            if ev["type"] == "hospital_escalated":
                escalated = True
            if ev["type"] == "hospital_accepted":
                accepted = True
        if accepted:
            break

    assert escalated is True
    assert accepted is True
    assert dm.accepted_hospital is not None
    assert dm.accepted_hospital.hospital_id != ranked[0].hospital_id
    assert dm.ambulance_active is True


def test_ambulance_moves_along_route_and_recall_stops_it():
    dm = DispatchManager()
    ranked = dm.start_dispatch("BS-TEST2", 4_350.0)
    # Manually decline #1 and accept #2
    dm.force_hospital_decision(ranked[0].hospital_id, "DECLINE", "Busy")
    ev = dm.force_hospital_decision(ranked[1].hospital_id, "ACCEPT", "Bay ready")
    assert ev["type"] == "hospital_accepted"

    start_prog = dm.ambulance_progress
    for _ in range(10):
        dm.step(0.5, sim_speed=1.0)
    assert dm.ambulance_progress > start_prog
    assert dm.ambulance_xy is not None

    dm.recall()
    assert dm.ambulance_recalled is True
    assert dm.ambulance_active is False


def test_timeout_escalation_for_fourth_hospital():
    dm = DispatchManager()
    ranked = dm.start_dispatch("BS-TO", 4_350.0)
    # Find Highway Ortho & Emergency (default_response == TIMEOUT) and force earlier ones to decline
    for idx, h in enumerate(ranked):
        if h.hospital_id == "HOSP-4":
            break
        dm.force_hospital_decision(h.hospital_id, "DECLINE", "Busy")
    # Step past HOSPITAL_ACK_TIMEOUT_SEC
    events = []
    for _ in range(30):
        events.extend(dm.step(0.3, sim_speed=1.0))
    assert any(ev.get("status") == "TIMEOUT" for ev in events)

