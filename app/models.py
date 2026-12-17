"""Data models for BeforeSiren telemetry, crash detection, LoRa packets, and 112 dispatch."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class SensorSample:
    """Single 20 Hz IMU + GPS sample from the simulated vehicle box."""

    t_sim: float
    ax: float  # longitudinal acceleration (g)
    ay: float  # lateral acceleration (g)
    az: float  # vertical acceleration (g, ~1.0g at rest)
    gx: float  # roll rate (deg/s)
    gy: float  # pitch rate (deg/s)
    gz: float  # yaw rate (deg/s)
    speed_kmh: float

    def to_dict(self) -> Dict[str, float]:
        return asdict(self)


@dataclass
class DetectionResult:
    """Combined sensor-fusion output from rule-based and ML detectors."""

    predicted_class: str
    rule_class: str
    ml_class: Optional[str]
    rule_confidence: float
    ml_confidence: Optional[float]
    severity_score: float
    class_probs: Dict[str, float] = field(default_factory=dict)
    features: Dict[str, float] = field(default_factory=dict)
    model_active: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class AlertPacket:
    """LoRa store-carry-forward emergency alert packet."""

    msg_id: str
    device_id: str
    created_sim_t: float
    s_m: float
    x_km: float
    y_km: float
    event_class: str
    severity_score: float
    is_sos: bool
    ttl: int
    nonce: str
    signature: str
    hops: List[str] = field(default_factory=list)
    carried_by: Optional[str] = None
    ack_received: bool = False
    tx_count: int = 0
    last_tx_sim_t: float = 0.0
    delivered_sim_t: Optional[float] = None
    tampered: bool = False

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class HospitalCandidate:
    """Ranked hospital option computed via Dijkstra shortest road path."""

    hospital_id: str
    node: str
    name: str
    trauma_level: int
    trauma_label: str
    beds_available: int
    icu_ready: bool
    distance_km: float
    eta_min: float
    rank_score: float
    route_nodes: List[str]
    route_coords: List[List[float]]
    status: str = "STANDBY"  # STANDBY | REQUESTED | ACCEPTED | DECLINED | TIMEOUT
    reason: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TimelineEvent:
    """Timestamped control-room and box event log entry."""

    seq: int
    ts_sim: float
    category: str   # SENSOR | STATE | LORA | GATEWAY | DISPATCH | SECURITY | DEMO
    level: str      # info | warning | danger | success
    title: str
    detail: str

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
