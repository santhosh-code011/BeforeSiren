"""
112 Control Room & Hospital Dispatch Engine.
Uses Dijkstra's shortest-path algorithm over the regional road graph to compute road
distance, ETA, trauma-weighted hospital ranking, automatic escalation on decline/timeout,
and live ambulance routing along the shortest path.
"""

from __future__ import annotations

import heapq
import math
from typing import Any, Dict, List, Optional, Tuple

from config import (
    HOSPITAL_ACK_TIMEOUT_SEC,
    HOSPITALS_CATALOG,
    ROAD_GRAPH_EDGES,
    ROAD_GRAPH_NODES,
)
from app.models import HospitalCandidate
from app.network import s_to_xy


# Approximate chainage mapping for highway nodes H0..H6
HIGHWAY_NODE_S_M: Dict[str, float] = {
    "H0": 0.0,
    "H1": 1_200.0,
    "H2": 2_200.0,
    "H3": 4_400.0,
    "H4": 6_800.0,
    "H5": 8_500.0,
    "H6": 10_000.0,
}


def build_road_graph() -> Dict[str, List[Tuple[str, float, float]]]:
    """Return adjacency list {node: [(neighbor, distance_km, speed_kmh), ...]}."""
    adj: Dict[str, List[Tuple[str, float, float]]] = {k: [] for k in ROAD_GRAPH_NODES}
    for a, b, dist_km, spd_kmh in ROAD_GRAPH_EDGES:
        adj[a].append((b, dist_km, spd_kmh))
        adj[b].append((a, dist_km, spd_kmh))
    return adj


def dijkstra_shortest_path(
    adj: Dict[str, List[Tuple[str, float, float]]],
    coords: Dict[str, Tuple[float, float]],
    start: str,
    goal: str,
) -> Tuple[float, float, List[str], List[List[float]]]:
    """
    Run Dijkstra minimizing travel time (minutes) with exact road distance tracking.
    Returns (distance_km, eta_min, route_nodes, route_coords).
    """
    pq: List[Tuple[float, float, str]] = [(0.0, 0.0, start)]
    best_time: Dict[str, float] = {start: 0.0}
    best_dist: Dict[str, float] = {start: 0.0}
    parent: Dict[str, Optional[str]] = {start: None}

    while pq:
        cur_t, cur_d, u = heapq.heappop(pq)
        if u == goal:
            break
        if cur_t > best_time.get(u, float("inf")):
            continue
        for v, seg_km, spd_kmh in adj.get(u, []):
            seg_min = (seg_km / max(spd_kmh, 10.0)) * 60.0
            nxt_t = cur_t + seg_min
            nxt_d = cur_d + seg_km
            if nxt_t < best_time.get(v, float("inf")):
                best_time[v] = nxt_t
                best_dist[v] = nxt_d
                parent[v] = u
                heapq.heappush(pq, (nxt_t, nxt_d, v))

    if goal not in parent:
        return (float("inf"), float("inf"), [], [])

    path: List[str] = []
    cur: Optional[str] = goal
    while cur is not None:
        path.append(cur)
        cur = parent[cur]
    path.reverse()
    route_coords = [[round(coords[n][0], 3), round(coords[n][1], 3)] for n in path]
    return (round(best_dist[goal], 2), round(best_time[goal], 1), path, route_coords)


class DispatchManager:
    """Manages 112 incident intake, hospital ranking, escalation, and ambulance movement."""

    def __init__(self) -> None:
        self.reset()

    def reset(self) -> None:
        self.incident_active: bool = False
        self.incident_msg_id: Optional[str] = None
        self.crash_s_m: float = 0.0
        self.crash_xy: Tuple[float, float] = (0.0, 0.0)
        self.ranked_hospitals: List[HospitalCandidate] = []
        self.active_hospital_idx: int = -1
        self.request_elapsed_sec: float = 0.0
        self.accepted_hospital: Optional[HospitalCandidate] = None
        self.ambulance_active: bool = False
        self.ambulance_recalled: bool = False
        self.ambulance_progress: float = 0.0  # 0.0 (at hospital) -> 1.0 (at crash site)
        self.ambulance_xy: Optional[Tuple[float, float]] = None
        self.ambulance_route: List[List[float]] = []
        self.ambulance_eta_remaining_min: float = 0.0
        self.manual_overrides: Dict[str, str] = {}

    def _augmented_graph(
        self, crash_s_m: float
    ) -> Tuple[Dict[str, List[Tuple[str, float, float]]], Dict[str, Tuple[float, float]]]:
        adj = build_road_graph()
        coords = {k: (v[0], v[1]) for k, v in ROAD_GRAPH_NODES.items()}
        cx, cy = s_to_xy(crash_s_m)
        coords["CRASH"] = (cx, cy)
        adj["CRASH"] = []

        # Connect CRASH to its bounding highway nodes along chainage
        ordered = sorted(HIGHWAY_NODE_S_M.items(), key=lambda kv: kv[1])
        left_node, right_node = ordered[0][0], ordered[-1][0]
        for i in range(len(ordered) - 1):
            n0, s0 = ordered[i]
            n1, s1 = ordered[i + 1]
            if s0 <= crash_s_m <= s1:
                left_node, right_node = n0, n1
                break

        for hnode in {left_node, right_node}:
            hx, hy = coords[hnode]
            d_km = max(0.05, math.hypot(cx - hx, cy - hy))
            adj["CRASH"].append((hnode, d_km, 55.0))
            adj[hnode].append(("CRASH", d_km, 55.0))

        return adj, coords

    def start_dispatch(self, msg_id: str, crash_s_m: float) -> List[HospitalCandidate]:
        """Rank hospitals via Dijkstra and send the first 112 dispatch request."""
        self.incident_active = True
        self.incident_msg_id = msg_id
        self.crash_s_m = crash_s_m
        self.crash_xy = s_to_xy(crash_s_m)
        self.accepted_hospital = None
        self.ambulance_active = False
        self.ambulance_recalled = False
        self.ambulance_progress = 0.0
        self.ambulance_xy = None
        self.ambulance_route = []

        adj, coords = self._augmented_graph(crash_s_m)
        candidates: List[HospitalCandidate] = []

        for h in HOSPITALS_CATALOG:
            dist_km, eta_min, route_nodes, route_coords = dijkstra_shortest_path(
                adj, coords, str(h["node"]), "CRASH"
            )
            trauma_level = int(h["trauma_level"])
            beds = int(h["beds_available"])
            # Transparent ranking: lower cost = better
            trauma_penalty = {1: 0.0, 2: 3.0, 3: 7.5}.get(trauma_level, 10.0)
            bed_penalty = 0.0 if beds >= 4 else (2.5 if beds >= 1 else 100.0)
            # Transparent ranking: prioritizes shortest road ETA, weighted by trauma capability & bed availability
            cost = eta_min + 0.18 * trauma_penalty + 0.15 * bed_penalty
            rank_score = round(max(1.0, 100.0 - cost * 3.2), 1)
            candidates.append(
                HospitalCandidate(
                    hospital_id=str(h["id"]),
                    node=str(h["node"]),
                    name=str(h["name"]),
                    trauma_level=trauma_level,
                    trauma_label=str(h["trauma_label"]),
                    beds_available=beds,
                    icu_ready=bool(h["icu_ready"]),
                    distance_km=dist_km,
                    eta_min=eta_min,
                    rank_score=rank_score,
                    route_nodes=route_nodes,
                    route_coords=route_coords,
                    status="STANDBY",
                )
            )

        candidates.sort(key=lambda c: c.rank_score, reverse=True)
        self.ranked_hospitals = candidates
        self.active_hospital_idx = 0
        self.request_elapsed_sec = 0.0
        if self.ranked_hospitals:
            self.ranked_hospitals[0].status = "REQUESTED"
        return self.ranked_hospitals

    def force_hospital_decision(self, hospital_id: str, decision: str, reason: str = "") -> Optional[Dict[str, Any]]:
        """Allow manual control-room Accept/Decline action on the active hospital."""
        if not self.incident_active or self.active_hospital_idx < 0:
            return None
        if self.active_hospital_idx >= len(self.ranked_hospitals):
            return None
        cur = self.ranked_hospitals[self.active_hospital_idx]
        if cur.hospital_id != hospital_id:
            return None
        return self._apply_decision(cur, decision.upper(), reason or f"Manual {decision.lower()} in 112 console")

    def _apply_decision(self, hosp: HospitalCandidate, decision: str, reason: str) -> Dict[str, Any]:
        if decision == "ACCEPT":
            hosp.status = "ACCEPTED"
            hosp.reason = reason or "Trauma bay & ALS ambulance confirmed"
            self.accepted_hospital = hosp
            self.ambulance_active = True
            self.ambulance_progress = 0.0
            self.ambulance_route = list(hosp.route_coords)
            self.ambulance_xy = tuple(hosp.route_coords[0]) if hosp.route_coords else self.crash_xy
            self.ambulance_eta_remaining_min = hosp.eta_min
            return {
                "type": "hospital_accepted",
                "hospital_id": hosp.hospital_id,
                "hospital_name": hosp.name,
                "eta_min": hosp.eta_min,
                "distance_km": hosp.distance_km,
            }

        # DECLINED or TIMEOUT -> escalate to next ranked hospital
        hosp.status = "TIMEOUT" if decision == "TIMEOUT" else "DECLINED"
        hosp.reason = reason
        self.active_hospital_idx += 1
        self.request_elapsed_sec = 0.0
        next_hosp = None
        if self.active_hospital_idx < len(self.ranked_hospitals):
            self.ranked_hospitals[self.active_hospital_idx].status = "REQUESTED"
            next_hosp = self.ranked_hospitals[self.active_hospital_idx]
        return {
            "type": "hospital_escalated",
            "rejected_id": hosp.hospital_id,
            "rejected_name": hosp.name,
            "status": hosp.status,
            "reason": reason,
            "next_id": next_hosp.hospital_id if next_hosp else None,
            "next_name": next_hosp.name if next_hosp else None,
        }

    def step(self, dt_real: float, sim_speed: float = 1.0) -> List[Dict[str, Any]]:
        """Advance hospital request timers, escalations, and ambulance movement."""
        events: List[Dict[str, Any]] = []
        if not self.incident_active:
            return events

        step_dt = dt_real * min(sim_speed, 3.0)

        # 1) Escalation logic while awaiting hospital acceptance
        if self.accepted_hospital is None and 0 <= self.active_hospital_idx < len(self.ranked_hospitals):
            cur = self.ranked_hospitals[self.active_hospital_idx]
            self.request_elapsed_sec += step_dt
            cfg = next((h for h in HOSPITALS_CATALOG if h["id"] == cur.hospital_id), None)
            delay = float(cfg["response_delay_sec"]) if cfg else 3.5
            default_resp = str(cfg["default_response"]) if cfg else "ACCEPT"
            default_reason = str(cfg["decline_reason"]) if cfg else ""

            if default_resp == "TIMEOUT" and self.request_elapsed_sec >= HOSPITAL_ACK_TIMEOUT_SEC:
                events.append(self._apply_decision(cur, "TIMEOUT", default_reason or "Ack timeout"))
            elif default_resp in ("DECLINE", "ACCEPT") and self.request_elapsed_sec >= delay:
                events.append(self._apply_decision(cur, default_resp, default_reason))

        # 2) Move ambulance along Dijkstra route
        if self.ambulance_active and not self.ambulance_recalled and len(self.ambulance_route) >= 2:
            if self.ambulance_progress < 1.0:
                # Visual traversal takes ~22 real seconds at 1x so viewer sees full path
                self.ambulance_progress = min(1.0, self.ambulance_progress + step_dt / 22.0)
                self.ambulance_xy = self._interpolate_route(self.ambulance_route, self.ambulance_progress)
                if self.accepted_hospital:
                    self.ambulance_eta_remaining_min = round(
                        self.accepted_hospital.eta_min * (1.0 - self.ambulance_progress), 1
                    )
                if self.ambulance_progress >= 1.0:
                    events.append(
                        {
                            "type": "ambulance_arrived",
                            "hospital_name": self.accepted_hospital.name if self.accepted_hospital else "ALS Unit",
                        }
                    )

        return events

    def recall(self) -> None:
        """Recall active 112 request and ambulance if incident was cancelled within 10 sim mins."""
        self.incident_active = False
        self.ambulance_recalled = True
        self.ambulance_active = False
        for h in self.ranked_hospitals:
            if h.status in ("REQUESTED", "ACCEPTED"):
                h.status = "CANCELLED"
                h.reason = "Recalled by rider within 10-min window"

    @staticmethod
    def _interpolate_route(coords: List[List[float]], progress: float) -> Tuple[float, float]:
        if progress <= 0.0:
            return (coords[0][0], coords[0][1])
        if progress >= 1.0:
            return (coords[-1][0], coords[-1][1])
        seg_lengths: List[float] = []
        total = 0.0
        for i in range(len(coords) - 1):
            d = math.hypot(coords[i + 1][0] - coords[i][0], coords[i + 1][1] - coords[i][1])
            seg_lengths.append(d)
            total += d
        target = progress * max(total, 1e-6)
        acc = 0.0
        for i, seg in enumerate(seg_lengths):
            if acc + seg >= target:
                t = 0.0 if seg == 0 else (target - acc) / seg
                x = coords[i][0] + t * (coords[i + 1][0] - coords[i][0])
                y = coords[i][1] + t * (coords[i + 1][1] - coords[i][1])
                return (round(x, 3), round(y, 3))
            acc += seg
        return (coords[-1][0], coords[-1][1])

    def to_dict(self) -> Dict[str, Any]:
        return {
            "incident_active": self.incident_active,
            "incident_msg_id": self.incident_msg_id,
            "crash_xy": [round(self.crash_xy[0], 3), round(self.crash_xy[1], 3)],
            "hospitals": [h.to_dict() for h in self.ranked_hospitals],
            "active_hospital_idx": self.active_hospital_idx,
            "accepted_hospital_id": self.accepted_hospital.hospital_id if self.accepted_hospital else None,
            "ambulance": {
                "active": self.ambulance_active,
                "recalled": self.ambulance_recalled,
                "progress": round(self.ambulance_progress, 3),
                "xy": list(self.ambulance_xy) if self.ambulance_xy else None,
                "route": self.ambulance_route,
                "eta_remaining_min": self.ambulance_eta_remaining_min,
            },
            "road_graph": {
                "nodes": {k: {"x_km": v[0], "y_km": v[1], "label": v[2]} for k, v in ROAD_GRAPH_NODES.items()},
                "edges": [[a, b, d] for a, b, d, _ in ROAD_GRAPH_EDGES],
            },
        }
