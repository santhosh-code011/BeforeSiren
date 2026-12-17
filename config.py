"""
BeforeSiren Configuration — All simulation, sensor, ML, LoRa, and dispatch parameters.
NOTE: This is a software simulation PoC. All physical, RF, and clinical parameters
below are explicit simulation assumptions rather than field-measured values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from typing import Dict, List, Tuple


# ---------------------------------------------------------------------------
# Simulation Clock & General
# ---------------------------------------------------------------------------
SIM_TICK_HZ: float = 10.0                # Main simulation loop tick rate (Hz)
SENSOR_SAMPLE_RATE_HZ: int = 20          # IMU + GPS simulated sample rate (Hz)
WINDOW_SECONDS: float = 3.0              # Sliding window length for classification
WINDOW_SAMPLES: int = int(SENSOR_SAMPLE_RATE_HZ * WINDOW_SECONDS)  # 60 samples

# Simulated-time countdown durations (10 simulated minutes = 600 sim seconds)
HOLD_DURATION_SIM_SEC: float = 600.0
RECALL_WINDOW_SIM_SEC: float = 600.0
# Acceleration factor applied during HOLD countdown when user is watching live
# so 10 simulated minutes complete in ~12 real seconds at 1x speed (or can be cancelled immediately).
HOLD_CLOCK_ACCELERATION: float = 50.0

DEFAULT_RANDOM_SEED: int = 2027


# ---------------------------------------------------------------------------
# Crash Detection Classes & Rule-Based Fusion Thresholds
# ---------------------------------------------------------------------------
EVENT_CLASSES: Tuple[str, ...] = (
    "SEVERE",
    "MINOR",
    "POTHOLE",
    "HARD_BRAKING",
    "SPEED_BREAKER",
    "NORMAL",
)

# Rule-based sensor fusion thresholds (operating on 3.0 s window at 20 Hz)
RULE_THRESHOLDS: Dict[str, float] = {
    "severe_peak_g": 4.2,            # Peak resultant acceleration (g) for severe impact
    "severe_delta_v_kmh": 24.0,      # Sharp speed drop within window (km/h)
    "severe_gyro_dps": 175.0,        # Peak angular rate (deg/s) indicating spin/rollover
    "minor_peak_g": 2.1,             # Peak g for minor collision/jolt
    "minor_gyro_dps": 80.0,
    "minor_delta_v_kmh": 8.0,
    "pothole_peak_z_g": 2.4,         # High vertical spike, brief duration, low delta-v
    "pothole_max_delta_v_kmh": 4.5,
    "hard_brake_long_g": 0.72,       # Sustained longitudinal deceleration without lateral/rollover spike
    "hard_brake_max_peak_g": 1.85,
    "speed_breaker_z_g": 1.65,       # Smooth vertical hump oscillation, low gyro
    "speed_breaker_max_gyro": 45.0,
}

# Severity score (0-100) fusion weights
SEVERITY_WEIGHTS: Dict[str, float] = {
    "accel_peak": 0.42,
    "jerk": 0.18,
    "gyro_peak": 0.20,
    "speed_drop": 0.20,
}


# ---------------------------------------------------------------------------
# Alert State Machine
# ---------------------------------------------------------------------------
ALERT_STATES: Tuple[str, ...] = (
    "IDLE",
    "DETECTED",
    "HOLD",
    "SENT",
    "RELAYED",
    "RECEIVED",
    "ACCEPTED",
    "AMBULANCE_DISPATCHED",
    "CANCELLED",
)


# ---------------------------------------------------------------------------
# Highway & Dead-Zone Topology (10.0 km forest highway corridor)
# ---------------------------------------------------------------------------
HIGHWAY_LENGTH_M: float = 10_000.0
DEAD_ZONE_START_M: float = 2_200.0
DEAD_ZONE_END_M: float = 6_800.0

# Polyline control points along the 10 km highway (s_m, x_km, y_km)
# Used both for realistic map rendering and Euclidean distance in LoRa propagation.
HIGHWAY_WAYPOINTS: List[Tuple[float, float, float]] = [
    (0.0,      0.6, 4.6),
    (1_200.0,  1.8, 4.2),
    (2_200.0,  2.7, 3.6),   # Dead-zone entry
    (3_500.0,  3.9, 2.8),
    (4_400.0,  4.8, 2.6),   # Deep forest bend
    (5_600.0,  6.0, 3.1),
    (6_800.0,  7.1, 3.8),   # Dead-zone exit
    (8_500.0,  8.6, 4.3),   # Internet Gateway junction
    (10_000.0, 9.8, 4.6),
]

DEFAULT_CRASH_S_M: float = 4_350.0  # Inside deep forest dead-zone

# Fixed roadside infrastructure (s_m along highway)
RELAY_POST_POSITIONS_M: List[Dict[str, object]] = [
    {"id": "RELAY-W1", "name": "West Forest Edge Relay", "s_m": 1_200.0},
    {"id": "RELAY-E1", "name": "East Forest Edge Relay", "s_m": 7_000.0},
]
GATEWAY_POSITION: Dict[str, object] = {
    "id": "GW-112",
    "name": "NH Forest Gateway Node",
    "s_m": 8_500.0,
}


# ---------------------------------------------------------------------------
# LoRa Radio Link & Store-Carry-Forward (SCF) Parameters
# ---------------------------------------------------------------------------
LORA_FREQ_MHZ: float = 865.0             # India IN865 ISM sub-GHz band
LORA_TX_POWER_DBM: float = 14.0
LORA_ANTENNA_GAIN_DBI: float = 2.15
LORA_REF_LOSS_100M_DB: float = 76.0      # Reference path loss at 100 m @ 865 MHz (ground-level antenna)
LORA_PATH_LOSS_EXP: float = 3.05         # Highway rural/foliage path loss exponent
LORA_FOREST_ATTEN_DB_PER_KM: float = 24.0  # Extra dense forest canopy loss inside dead-zone
LORA_FADING_SIGMA_DB: float = 3.2        # Log-normal shadowing/fading std dev
LORA_DEFAULT_SF: int = 10                # Spreading factor (7..12)

# Receiver sensitivity (dBm) for 125 kHz BW by Spreading Factor
LORA_SENSITIVITY_DBM: Dict[int, float] = {
    7: -123.0,
    8: -126.0,
    9: -129.0,
    10: -132.0,
    11: -134.5,
    12: -137.0,
}

# Store-carry-forward protocol constants
SCF_BEACON_INTERVAL_SIM_SEC: float = 3.0     # Vehicle re-broadcast interval
SCF_DEFAULT_TTL_HOPS: int = 6
SCF_PACKET_EXPIRY_SIM_SEC: float = 1_800.0   # 30 simulated minutes
SCF_MAX_BUFFER_SIZE: int = 64

# Traffic defaults
DEFAULT_EQUIPPED_TRAFFIC_COUNT: int = 5
DEFAULT_NORMAL_TRAFFIC_COUNT: int = 6


# ---------------------------------------------------------------------------
# Road Graph, Dijkstra & Hospitals (112 Dispatch)
# ---------------------------------------------------------------------------
# Graph nodes (id: (x_km, y_km, label))
ROAD_GRAPH_NODES: Dict[str, Tuple[float, float, str]] = {
    "H0": (0.6, 4.6, "West Corridor Entry"),
    "H1": (1.8, 4.2, "West Relay Junction"),
    "H2": (2.7, 3.6, "Forest West Gate"),
    "H3": (4.8, 2.6, "Deep Forest Midpoint"),
    "H4": (7.1, 3.8, "Forest East Gate"),
    "H5": (8.6, 4.3, "Gateway Junction"),
    "H6": (9.8, 4.6, "East Corridor Exit"),
    "J_PHC": (2.9, 1.4, "Forest Foothill Road"),
    "HOSP_1": (2.3, 0.9, "Satyam Forest PHC"),
    "J_NORTH": (7.5, 1.6, "Tiruvallur Bypass"),
    "HOSP_2": (8.4, 1.0, "Tiruvallur Trauma Centre"),
    "HOSP_3": (9.5, 2.2, "District Medical College"),
    "HOSP_4": (5.2, 5.8, "Highway Ortho Emergency"),
}

# Undirected road edges: (node_a, node_b, road_distance_km, speed_limit_kmh)
ROAD_GRAPH_EDGES: List[Tuple[str, str, float, float]] = [
    ("H0", "H1", 1.25, 70.0),
    ("H1", "H2", 1.10, 65.0),
    ("H2", "H3", 2.20, 55.0),
    ("H3", "H4", 2.55, 55.0),
    ("H4", "H5", 1.60, 70.0),
    ("H5", "H6", 1.30, 75.0),
    ("H2", "J_PHC", 2.30, 45.0),
    ("H3", "J_PHC", 2.35, 45.0),
    ("J_PHC", "HOSP_1", 0.90, 40.0),
    ("H4", "J_NORTH", 2.30, 60.0),
    ("H5", "J_NORTH", 2.95, 65.0),
    ("J_NORTH", "HOSP_2", 1.20, 60.0),
    ("H5", "HOSP_3", 2.50, 65.0),
    ("J_NORTH", "HOSP_3", 2.20, 60.0),
    ("H2", "HOSP_4", 3.40, 55.0),
    ("H4", "HOSP_4", 2.85, 55.0),
]

HOSPITALS_CATALOG: List[Dict[str, object]] = [
    {
        "id": "HOSP-1",
        "node": "HOSP_1",
        "name": "Satyam Forest PHC",
        "trauma_level": 3,
        "trauma_label": "Level III (Basic)",
        "beds_available": 1,
        "icu_ready": False,
        "default_response": "DECLINE",
        "decline_reason": "No ICU / neurosurgeon on night duty",
        "response_delay_sec": 3.5,
    },
    {
        "id": "HOSP-2",
        "node": "HOSP_2",
        "name": "Tiruvallur Trauma Centre",
        "trauma_level": 1,
        "trauma_label": "Level I (Full Trauma)",
        "beds_available": 6,
        "icu_ready": True,
        "default_response": "ACCEPT",
        "decline_reason": "",
        "response_delay_sec": 3.5,
    },
    {
        "id": "HOSP-3",
        "node": "HOSP_3",
        "name": "District Medical College",
        "trauma_level": 1,
        "trauma_label": "Level I (Tertiary)",
        "beds_available": 11,
        "icu_ready": True,
        "default_response": "ACCEPT",
        "decline_reason": "",
        "response_delay_sec": 4.0,
    },
    {
        "id": "HOSP-4",
        "node": "HOSP_4",
        "name": "Highway Ortho & Emergency",
        "trauma_level": 2,
        "trauma_label": "Level II (Ortho)",
        "beds_available": 4,
        "icu_ready": True,
        "default_response": "TIMEOUT",
        "decline_reason": "Acknowledgment timeout (30s sim)",
        "response_delay_sec": 4.5,
    },
]

HOSPITAL_ACK_TIMEOUT_SEC: float = 6.0  # Real-time UI timeout for demo clarity


# ---------------------------------------------------------------------------
# Security (HMAC-SHA256)
# ---------------------------------------------------------------------------
# Pre-shared device HMAC keys loaded from environment (with offline simulation placeholders)
DEVICE_SECRET_KEYS: Dict[str, str] = {
    "BOX-TN18-4092": os.environ.get("BEFORESIREN_KEY_TN18", "REPLACE_WITH_DEVICE_SECRET_TN18"),
    "BOX-TN20-1184": os.environ.get("BEFORESIREN_KEY_TN20", "REPLACE_WITH_DEVICE_SECRET_TN20"),
}
DEFAULT_DEVICE_ID: str = "BOX-TN18-4092"
MAX_CLOCK_SKEW_SEC: float = 900.0
REPLAY_CACHE_MAX: int = 512


# ---------------------------------------------------------------------------
# Demo Mode (~100-second scripted presentation)
# ---------------------------------------------------------------------------
DEMO_TOTAL_DURATION_SEC: float = 100.0
DEMO_SEED: int = 2027
