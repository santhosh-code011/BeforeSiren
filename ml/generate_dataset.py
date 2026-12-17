"""
Tier 2 — Physics-based SYNTHETIC dataset generator for BeforeSiren.
Generates 24,000 labelled 3.0 s (60-sample @ 20 Hz) IMU + GPS windows across 6 classes,
varying vehicle type, initial speed, road surface, noise, and sensor bias.
Splits strictly by scenario_id into train (60%), validation (20%), and test (20%)
to eliminate scenario leakage.

NOTE: All data is 100% physics-based SYNTHETIC simulation data, not field telemetry.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Dict, Tuple
import numpy as np
import pandas as pd

import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import EVENT_CLASSES
from app.sensors import (
    FEATURE_NAMES,
    ROAD_SURFACES,
    VEHICLE_TYPES,
    extract_features,
    generate_event_window,
)


ARTIFACTS_DIR = Path(__file__).resolve().parent / "artifacts"

# Realistic imbalanced distribution totaling 24,000 windows
CLASS_COUNTS: Dict[str, int] = {
    "SEVERE": 3000,
    "MINOR": 3000,
    "POTHOLE": 4000,
    "HARD_BRAKING": 4000,
    "SPEED_BREAKER": 4000,
    "NORMAL": 6000,
}


def generate_synthetic_dataset(seed: int = 2027) -> Tuple[pd.DataFrame, Dict[str, object]]:
    """Generate 24,000 synthetic labelled feature windows with scenario-grouped splits."""
    rng = np.random.default_rng(seed)

    # Create 300 distinct scenario profiles (180 train, 60 val, 60 test)
    # Each scenario fixes a specific (vehicle_type, road_surface, bias_profile, speed_regime)
    n_scenarios = 300
    scenario_splits = np.array(["train"] * 180 + ["val"] * 60 + ["test"] * 60)
    rng.shuffle(scenario_splits)

    scenario_profiles = []
    for sid in range(n_scenarios):
        scenario_profiles.append(
            {
                "scenario_id": sid,
                "split": str(scenario_splits[sid]),
                "vehicle_type": str(VEHICLE_TYPES[sid % len(VEHICLE_TYPES)]),
                "road_surface": str(ROAD_SURFACES[(sid // len(VEHICLE_TYPES)) % len(ROAD_SURFACES)]),
                "noise_scale": float(rng.uniform(1.05, 2.35)),
                "bias_scale": float(rng.uniform(0.95, 2.15)),
                "speed_offset": float(rng.uniform(-12.0, 12.0)),
            }
        )

    rows = []
    labels = []
    splits = []
    scenario_ids = []
    vehicle_types = []
    road_surfaces = []

    for cls_idx, (cls, count) in enumerate(CLASS_COUNTS.items()):
        for idx in range(count):
            prof = scenario_profiles[(idx * 7 + cls_idx * 19) % n_scenarios]
            base_spd = float(rng.uniform(35.0, 95.0) + prof["speed_offset"])
            base_spd = float(np.clip(base_spd, 18.0, 115.0))
            if cls == "SPEED_BREAKER":
                base_spd = float(np.clip(rng.uniform(18.0, 46.0), 15.0, 52.0))
            elif cls == "MINOR":
                base_spd = float(np.clip(rng.uniform(22.0, 58.0), 18.0, 64.0))

            win, meta = generate_event_window(
                event_class=cls,
                rng=rng,
                vehicle_type=prof["vehicle_type"],
                speed_kmh=base_spd,
                road_surface=prof["road_surface"],
                extra_noise_scale=prof["noise_scale"],
                bias_scale=prof["bias_scale"],
            )
            feat = extract_features(win)
            rows.append(feat)
            labels.append(cls)
            splits.append(prof["split"])
            scenario_ids.append(prof["scenario_id"])
            vehicle_types.append(prof["vehicle_type"])
            road_surfaces.append(prof["road_surface"])

    df = pd.DataFrame(rows, columns=list(FEATURE_NAMES))
    df["label"] = labels
    df["split"] = splits
    df["scenario_id"] = scenario_ids
    df["vehicle_type"] = vehicle_types
    df["road_surface"] = road_surfaces

    summary = {
        "data_origin": "SYNTHETIC_PHYSICS_SIMULATION",
        "disclaimer": "100% synthetic physics-based IMU+GPS windows; not real-world crash telemetry.",
        "seed": seed,
        "total_windows": int(len(df)),
        "sample_rate_hz": 20,
        "window_seconds": 3.0,
        "samples_per_window": 60,
        "class_counts": {k: int(v) for k, v in df["label"].value_counts().to_dict().items()},
        "split_counts": {k: int(v) for k, v in df["split"].value_counts().to_dict().items()},
        "unique_scenarios_per_split": {
            sp: int(df[df["split"] == sp]["scenario_id"].nunique()) for sp in ("train", "val", "test")
        },
    }
    return df, summary


def main() -> None:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    df, summary = generate_synthetic_dataset(seed=2027)
    out_npz = ARTIFACTS_DIR / "synthetic_dataset.npz"
    np.savez_compressed(
        out_npz,
        X=df[list(FEATURE_NAMES)].to_numpy(dtype=np.float32),
        y=df["label"].to_numpy(dtype=str),
        split=df["split"].to_numpy(dtype=str),
        scenario_id=df["scenario_id"].to_numpy(dtype=np.int32),
        feature_names=np.array(FEATURE_NAMES, dtype=str),
    )
    (ARTIFACTS_DIR / "dataset_summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"Generated {summary['total_windows']} synthetic windows -> {out_npz}")
    print("Splits:", summary["split_counts"])


if __name__ == "__main__":
    main()
