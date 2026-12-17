"""
LoRa RF link model and Store-Carry-Forward (SCF) vehicular mesh network simulation.
Models a 10 km night highway with a cellular dead-zone forest stretch, moving equipped
and unequipped vehicles, fixed roadside relay posts, and an internet gateway.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import math
from typing import Any, Dict, List, Optional, Set, Tuple
import numpy as np

from config import (
    DEAD_ZONE_END_M,
    DEAD_ZONE_START_M,
    DEFAULT_CRASH_S_M,
    DEFAULT_EQUIPPED_TRAFFIC_COUNT,
    DEFAULT_NORMAL_TRAFFIC_COUNT,
    GATEWAY_POSITION,
    HIGHWAY_LENGTH_M,
    HIGHWAY_WAYPOINTS,
    LORA_ANTENNA_GAIN_DBI,
    LORA_DEFAULT_SF,
    LORA_FADING_SIGMA_DB,
    LORA_FOREST_ATTEN_DB_PER_KM,
    LORA_PATH_LOSS_EXP,
    LORA_REF_LOSS_100M_DB,
    LORA_SENSITIVITY_DBM,
    LORA_TX_POWER_DBM,
    RELAY_POST_POSITIONS_M,
    SCF_BEACON_INTERVAL_SIM_SEC,
    SCF_MAX_BUFFER_SIZE,
    SCF_PACKET_EXPIRY_SIM_SEC,
)
from app.models import AlertPacket


def s_to_xy(s_m: float) -> Tuple[float, float]:
    """Interpolate highway chainage s_m in [0, HIGHWAY_LENGTH_M] to (x_km, y_km)."""
    s = max(0.0, min(HIGHWAY_LENGTH_M, float(s_m)))
    for i in range(len(HIGHWAY_WAYPOINTS) - 1):
        s0, x0, y0 = HIGHWAY_WAYPOINTS[i]
        s1, x1, y1 = HIGHWAY_WAYPOINTS[i + 1]
        if s <= s1:
            t = 0.0 if s1 == s0 else (s - s0) / (s1 - s0)
            return (x0 + t * (x1 - x0), y0 + t * (y1 - y0))
    _, xf, yf = HIGHWAY_WAYPOINTS[-1]
    return (xf, yf)


def is_in_dead_zone(s_m: float) -> bool:
    """Return True if highway position s_m lies inside the cellular dead-zone forest."""
    return DEAD_ZONE_START_M <= s_m <= DEAD_ZONE_END_M


def forest_overlap_km(s1_m: float, s2_m: float) -> float:
    """Estimate forest overlap distance in km between two chainage positions."""
    lo, hi = min(s1_m, s2_m), max(s1_m, s2_m)
    overlap = max(0.0, min(hi, DEAD_ZONE_END_M) - max(lo, DEAD_ZONE_START_M))
    return overlap / 1000.0


def compute_lora_link(
    pos1_xy: Tuple[float, float],
    s1_m: float,
    pos2_xy: Tuple[float, float],
    s2_m: float,
    spreading_factor: int = LORA_DEFAULT_SF,
    rng: Optional[np.random.Generator] = None,
    apply_fading: bool = True,
) -> Dict[str, Any]:
    """
    Compute LoRa RF link budget (RSSI, path loss, forest attenuation, delivery probability).
    """
    dx_km = pos2_xy[0] - pos1_xy[0]
    dy_km = pos2_xy[1] - pos1_xy[1]
    dist_m = max(15.0, math.hypot(dx_km, dy_km) * 1000.0)

    eff_dist = max(dist_m, 100.0)
    path_loss = LORA_REF_LOSS_100M_DB + 10.0 * LORA_PATH_LOSS_EXP * math.log10(eff_dist / 100.0)
    forest_km = forest_overlap_km(s1_m, s2_m)
    forest_loss = forest_km * LORA_FOREST_ATTEN_DB_PER_KM

    fading = 0.0
    if apply_fading and rng is not None:
        fading = float(rng.normal(0.0, LORA_FADING_SIGMA_DB))

    rssi = LORA_TX_POWER_DBM + 2.0 * LORA_ANTENNA_GAIN_DBI - path_loss - forest_loss + fading
    sens = LORA_SENSITIVITY_DBM.get(spreading_factor, LORA_SENSITIVITY_DBM[10])
    margin = rssi - sens

    if margin < -7.0:
        p_delivery = 0.0
    else:
        p_delivery = 1.0 / (1.0 + math.exp(-margin / 1.8))

    delivered = bool(rng.random() < p_delivery) if rng is not None else (margin >= 0.0)

    return {
        "distance_m": round(dist_m, 1),
        "path_loss_db": round(path_loss, 2),
        "forest_loss_db": round(forest_loss, 2),
        "rssi_dbm": round(rssi, 2),
        "sensitivity_dbm": sens,
        "margin_db": round(margin, 2),
        "p_delivery": round(p_delivery, 4),
        "delivered": delivered,
    }


def estimate_lora_range_km(in_forest: bool, spreading_factor: int = LORA_DEFAULT_SF) -> float:
    """Estimate nominal 50% LoRa range in km for UI range rings."""
    sens = LORA_SENSITIVITY_DBM.get(spreading_factor, LORA_SENSITIVITY_DBM[10])
    budget = LORA_TX_POWER_DBM + 2.0 * LORA_ANTENNA_GAIN_DBI - sens - LORA_REF_LOSS_100M_DB
    # Solve numerically on [0.1, 10.0] km because forest term is linear in distance
    best_d = 0.2
    for step in range(2, 120):
        d_km = step * 0.08
        d_m = d_km * 1000.0
        loss = 10.0 * LORA_PATH_LOSS_EXP * math.log10(max(d_m, 100.0) / 100.0)
        if in_forest:
            loss += d_km * LORA_FOREST_ATTEN_DB_PER_KM
        if loss <= budget:
            best_d = d_km
        else:
            break
    return round(best_d, 2)


@dataclass
class TrafficVehicle:
    """Moving highway vehicle (equipped BeforeSiren carrier or normal unequipped)."""

    vehicle_id: str
    label: str
    kind: str               # truck | bus | suv | car
    equipped: bool
    s_m: float
    speed_mps: float
    direction: int          # +1 eastbound (toward gateway), -1 westbound
    carrying_msg_ids: List[str] = field(default_factory=list)
    seen_msg_ids: Set[str] = field(default_factory=set)
    hop_depths: Dict[str, int] = field(default_factory=dict)

    def xy(self) -> Tuple[float, float]:
        return s_to_xy(self.s_m)

    def to_dict(self) -> Dict[str, Any]:
        x, y = self.xy()
        return {
            "vehicle_id": self.vehicle_id,
            "label": self.label,
            "kind": self.kind,
            "equipped": self.equipped,
            "s_m": round(self.s_m, 1),
            "x_km": round(x, 3),
            "y_km": round(y, 3),
            "speed_kmh": round(self.speed_mps * 3.6, 1),
            "direction": self.direction,
            "carrying_msg_ids": list(self.carrying_msg_ids),
        }


@dataclass
class RelayNode:
    """Fixed roadside LoRa relay post or Internet Gateway."""

    node_id: str
    name: str
    s_m: float
    is_gateway: bool = False
    online: bool = True
    seen_msg_ids: Set[str] = field(default_factory=set)
    hop_depths: Dict[str, int] = field(default_factory=dict)

    def xy(self) -> Tuple[float, float]:
        return s_to_xy(self.s_m)

    def to_dict(self, sf: int = LORA_DEFAULT_SF) -> Dict[str, Any]:
        x, y = self.xy()
        return {
            "node_id": self.node_id,
            "name": self.name,
            "s_m": self.s_m,
            "x_km": round(x, 3),
            "y_km": round(y, 3),
            "is_gateway": self.is_gateway,
            "online": self.online,
            "range_km": estimate_lora_range_km(is_in_dead_zone(self.s_m), sf),
        }


@dataclass
class PacketFlight:
    """Visual animated LoRa packet hop for frontend canvas."""

    from_xy: Tuple[float, float]
    to_xy: Tuple[float, float]
    from_id: str
    to_id: str
    msg_id: str
    is_ack: bool
    ts_sim: float
    rssi_dbm: float


class LoRaNetworkSim:
    """
    Simulates the 10 km corridor, LoRa links, and store-carry-forward delivery
    with duplicate suppression, TTL decrement, periodic beacons, and ACKs.
    """

    def __init__(self, seed: int = 2027) -> None:
        self.rng = np.random.default_rng(seed)
        self.spreading_factor: int = LORA_DEFAULT_SF
        self.subject_s_m: float = DEFAULT_CRASH_S_M
        self.subject_crashed: bool = False
        self.relays: List[RelayNode] = []
        self.gateway: RelayNode = RelayNode(
            node_id=str(GATEWAY_POSITION["id"]),
            name=str(GATEWAY_POSITION["name"]),
            s_m=float(GATEWAY_POSITION["s_m"]),
            is_gateway=True,
        )
        self.vehicles: List[TrafficVehicle] = []
        self.active_packets: Dict[str, AlertPacket] = {}
        self.delivered_packets: Dict[str, AlertPacket] = {}
        self.recent_flights: List[PacketFlight] = []
        self.duplicate_suppressed_count: int = 0
        self.total_tx_count: int = 0
        self.reset(seed=seed)

    def reset(
        self,
        seed: int = 2027,
        equipped_count: int = DEFAULT_EQUIPPED_TRAFFIC_COUNT,
        normal_count: int = DEFAULT_NORMAL_TRAFFIC_COUNT,
        no_relay_mode: bool = False,
    ) -> None:
        self.rng = np.random.default_rng(seed)
        self.subject_s_m = 2_600.0
        self.subject_crashed = False
        self.relays = [
            RelayNode(
                node_id=str(r["id"]),
                name=str(r["name"]),
                s_m=float(r["s_m"]),
                online=not no_relay_mode,
            )
            for r in RELAY_POST_POSITIONS_M
        ]
        self.gateway = RelayNode(
            node_id=str(GATEWAY_POSITION["id"]),
            name=str(GATEWAY_POSITION["name"]),
            s_m=float(GATEWAY_POSITION["s_m"]),
            is_gateway=True,
            online=True,
        )
        self.vehicles = []
        self.active_packets.clear()
        self.delivered_packets.clear()
        self.recent_flights.clear()
        self.duplicate_suppressed_count = 0
        self.total_tx_count = 0

        if not no_relay_mode:
            eq_kinds = [("truck", "TN-Truck"), ("bus", "SETC-Bus"), ("suv", "SUV-LoRa"), ("car", "Sedan-LoRa")]
            for i in range(equipped_count):
                kind, prefix = eq_kinds[i % len(eq_kinds)]
                # Spread initial traffic evenly; ensure an eastbound truck approaches the forest
                s_init = (i * (HIGHWAY_LENGTH_M / max(1, equipped_count)) + 800.0) % HIGHWAY_LENGTH_M
                direction = 1 if i % 2 == 0 else -1
                speed_mps = float(self.rng.uniform(15.5, 22.0))
                self.vehicles.append(
                    TrafficVehicle(
                        vehicle_id=f"EQ-{i+1}",
                        label=f"{prefix}-{101 + i}",
                        kind=kind,
                        equipped=True,
                        s_m=s_init,
                        speed_mps=speed_mps,
                        direction=direction,
                    )
                )

        for j in range(normal_count):
            s_init = (j * (HIGHWAY_LENGTH_M / max(1, normal_count)) + 400.0) % HIGHWAY_LENGTH_M
            direction = 1 if j % 2 == 0 else -1
            self.vehicles.append(
                TrafficVehicle(
                    vehicle_id=f"NORM-{j+1}",
                    label=f"Car-{201 + j}",
                    kind="car",
                    equipped=False,
                    s_m=s_init,
                    speed_mps=float(self.rng.uniform(16.0, 24.0)),
                    direction=direction,
                )
            )

    def spawn_demo_carrier(self, s_m: float = 2_450.0, speed_mps: float = 24.0) -> None:
        """Place a deterministic eastbound equipped truck for Demo Mode."""
        self.vehicles = [v for v in self.vehicles if v.vehicle_id != "EQ-DEMO"]
        self.vehicles.insert(
            0,
            TrafficVehicle(
                vehicle_id="EQ-DEMO",
                label="BharatBenz-Relay",
                kind="truck",
                equipped=True,
                s_m=s_m,
                speed_mps=speed_mps,
                direction=1,
            ),
        )

    def inject_packet(self, packet: AlertPacket, ts_sim: float) -> None:
        """Register an outgoing emergency LoRa packet from the subject vehicle box."""
        packet.tx_count = 1
        packet.last_tx_sim_t = ts_sim
        if "BOX" not in packet.hops:
            packet.hops.append(packet.device_id)
        self.active_packets[packet.msg_id] = packet
        self.total_tx_count += 1

    def step(self, dt_real: float, ts_sim: float, sim_speed: float = 1.0) -> List[Dict[str, Any]]:
        """
        Advance traffic movement and perform LoRa store-carry-forward transmissions.
        Returns a list of network events (relayed, gateway_received, ack, duplicate_suppressed).
        """
        events: List[Dict[str, Any]] = []
        self.recent_flights.clear()

        if not self.subject_crashed:
            self.subject_s_m += 18.0 * dt_real * min(sim_speed, 4.0)
            if self.subject_s_m > 6_400.0:
                self.subject_s_m = 1_800.0

        move_dt = dt_real * min(sim_speed, 4.0)
        for v in self.vehicles:
            v.s_m += v.direction * v.speed_mps * move_dt
            if v.s_m > HIGHWAY_LENGTH_M:
                v.s_m = 0.0
            elif v.s_m < 0.0:
                v.s_m = HIGHWAY_LENGTH_M

        expired_ids = [
            mid
            for mid, pkt in self.active_packets.items()
            if (ts_sim - pkt.created_sim_t) > SCF_PACKET_EXPIRY_SIM_SEC
        ]
        for mid in expired_ids:
            self.active_packets.pop(mid, None)

        for msg_id, pkt in list(self.active_packets.items()):
            if pkt.ack_received:
                continue

            # Periodic beacon from subject box if not yet acked
            if (ts_sim - pkt.last_tx_sim_t) >= SCF_BEACON_INTERVAL_SIM_SEC:
                pkt.tx_count += 1
                pkt.last_tx_sim_t = ts_sim
                self.total_tx_count += 1

            # 1) Subject box -> nearby relays, gateway, or equipped vehicles
            subj_xy = s_to_xy(pkt.s_m)
            self._try_forward_from_node(
                source_id=pkt.device_id,
                source_xy=subj_xy,
                source_s=pkt.s_m,
                source_depth=0,
                pkt=pkt,
                ts_sim=ts_sim,
                events=events,
            )

            # 2) Passing equipped vehicles carrying the packet -> relays, gateway, or other equipped vehicles
            for carrier in self.vehicles:
                if not carrier.equipped or msg_id not in carrier.carrying_msg_ids:
                    continue
                self._try_forward_from_node(
                    source_id=carrier.vehicle_id,
                    source_xy=carrier.xy(),
                    source_s=carrier.s_m,
                    source_depth=carrier.hop_depths.get(msg_id, 1),
                    pkt=pkt,
                    ts_sim=ts_sim,
                    events=events,
                )

            # 3) Online roadside relays that received the packet -> gateway or passing equipped vehicles
            for relay in self.relays:
                if not relay.online or msg_id not in relay.seen_msg_ids:
                    continue
                self._try_forward_from_node(
                    source_id=relay.node_id,
                    source_xy=relay.xy(),
                    source_s=relay.s_m,
                    source_depth=relay.hop_depths.get(msg_id, 1),
                    pkt=pkt,
                    ts_sim=ts_sim,
                    events=events,
                )

        return events

    def _try_forward_from_node(
        self,
        source_id: str,
        source_xy: Tuple[float, float],
        source_s: float,
        source_depth: int,
        pkt: AlertPacket,
        ts_sim: float,
        events: List[Dict[str, Any]],
    ) -> None:
        if source_depth >= 6 or pkt.ack_received:
            return

        # A) Try Gateway directly first
        if self.gateway.online:
            link = compute_lora_link(
                source_xy,
                source_s,
                self.gateway.xy(),
                self.gateway.s_m,
                spreading_factor=self.spreading_factor,
                rng=self.rng,
            )
            if link["delivered"]:
                if pkt.msg_id in self.gateway.seen_msg_ids:
                    self.duplicate_suppressed_count += 1
                    return
                self.gateway.seen_msg_ids.add(pkt.msg_id)
                pkt.hops.append(self.gateway.node_id)
                pkt.ack_received = True
                pkt.delivered_sim_t = ts_sim
                self.delivered_packets[pkt.msg_id] = pkt
                self.recent_flights.append(
                    PacketFlight(
                        from_xy=source_xy,
                        to_xy=self.gateway.xy(),
                        from_id=source_id,
                        to_id=self.gateway.node_id,
                        msg_id=pkt.msg_id,
                        is_ack=False,
                        ts_sim=ts_sim,
                        rssi_dbm=link["rssi_dbm"],
                    )
                )
                # Visual ACK return flight
                self.recent_flights.append(
                    PacketFlight(
                        from_xy=self.gateway.xy(),
                        to_xy=source_xy,
                        from_id=self.gateway.node_id,
                        to_id=source_id,
                        msg_id=pkt.msg_id,
                        is_ack=True,
                        ts_sim=ts_sim,
                        rssi_dbm=link["rssi_dbm"],
                    )
                )
                events.append(
                    {
                        "type": "gateway_received",
                        "msg_id": pkt.msg_id,
                        "via": source_id,
                        "hops": list(pkt.hops),
                        "rssi_dbm": link["rssi_dbm"],
                        "distance_m": link["distance_m"],
                    }
                )
                return

        # B) Try Roadside Relays
        for relay in self.relays:
            if not relay.online or relay.node_id == source_id:
                continue
            link = compute_lora_link(
                source_xy,
                source_s,
                relay.xy(),
                relay.s_m,
                spreading_factor=self.spreading_factor,
                rng=self.rng,
            )
            if link["delivered"]:
                if pkt.msg_id in relay.seen_msg_ids:
                    self.duplicate_suppressed_count += 1
                    continue
                relay.seen_msg_ids.add(pkt.msg_id)
                relay.hop_depths[pkt.msg_id] = source_depth + 1
                pkt.ttl = max(0, 6 - (source_depth + 1))
                if relay.node_id not in pkt.hops:
                    pkt.hops.append(relay.node_id)
                self.recent_flights.append(
                    PacketFlight(
                        from_xy=source_xy,
                        to_xy=relay.xy(),
                        from_id=source_id,
                        to_id=relay.node_id,
                        msg_id=pkt.msg_id,
                        is_ack=False,
                        ts_sim=ts_sim,
                        rssi_dbm=link["rssi_dbm"],
                    )
                )
                events.append(
                    {
                        "type": "relayed",
                        "msg_id": pkt.msg_id,
                        "relay_id": relay.node_id,
                        "via": source_id,
                        "rssi_dbm": link["rssi_dbm"],
                    }
                )

        # C) Try Passing Equipped Vehicles (Store-Carry-Forward)
        for v in self.vehicles:
            if not v.equipped or v.vehicle_id == source_id:
                continue
            if len(v.carrying_msg_ids) >= SCF_MAX_BUFFER_SIZE:
                continue
            link = compute_lora_link(
                source_xy,
                source_s,
                v.xy(),
                v.s_m,
                spreading_factor=self.spreading_factor,
                rng=self.rng,
            )
            if link["delivered"]:
                if pkt.msg_id in v.seen_msg_ids:
                    self.duplicate_suppressed_count += 1
                    continue
                v.seen_msg_ids.add(pkt.msg_id)
                v.hop_depths[pkt.msg_id] = source_depth + 1
                v.carrying_msg_ids.append(pkt.msg_id)
                pkt.ttl = max(0, 6 - (source_depth + 1))
                pkt.carried_by = v.label
                if v.vehicle_id not in pkt.hops:
                    pkt.hops.append(v.vehicle_id)
                self.recent_flights.append(
                    PacketFlight(
                        from_xy=source_xy,
                        to_xy=v.xy(),
                        from_id=source_id,
                        to_id=v.vehicle_id,
                        msg_id=pkt.msg_id,
                        is_ack=False,
                        ts_sim=ts_sim,
                        rssi_dbm=link["rssi_dbm"],
                    )
                )
                events.append(
                    {
                        "type": "relayed",
                        "msg_id": pkt.msg_id,
                        "relay_id": v.label,
                        "via": source_id,
                        "rssi_dbm": link["rssi_dbm"],
                    }
                )

    def to_dict(self) -> Dict[str, Any]:
        sx, sy = s_to_xy(self.subject_s_m)
        return {
            "highway_length_m": HIGHWAY_LENGTH_M,
            "dead_zone": {"start_m": DEAD_ZONE_START_M, "end_m": DEAD_ZONE_END_M},
            "waypoints": HIGHWAY_WAYPOINTS,
            "spreading_factor": self.spreading_factor,
            "subject": {
                "s_m": round(self.subject_s_m, 1),
                "x_km": round(sx, 3),
                "y_km": round(sy, 3),
                "crashed": self.subject_crashed,
                "in_dead_zone": is_in_dead_zone(self.subject_s_m),
                "range_km": estimate_lora_range_km(is_in_dead_zone(self.subject_s_m), self.spreading_factor),
            },
            "relays": [r.to_dict(self.spreading_factor) for r in self.relays],
            "gateway": self.gateway.to_dict(self.spreading_factor),
            "vehicles": [v.to_dict() for v in self.vehicles],
            "active_packets": [p.to_dict() for p in self.active_packets.values()],
            "recent_flights": [
                {
                    "from_xy": list(f.from_xy),
                    "to_xy": list(f.to_xy),
                    "from_id": f.from_id,
                    "to_id": f.to_id,
                    "msg_id": f.msg_id,
                    "is_ack": f.is_ack,
                    "rssi_dbm": f.rssi_dbm,
                }
                for f in self.recent_flights
            ],
            "stats": {
                "total_tx_count": self.total_tx_count,
                "duplicate_suppressed_count": self.duplicate_suppressed_count,
            },
        }
