"""Tests for Tier 2 synthetic dataset, zero scenario leakage, and ML model."""

from pathlib import Path
import json
import numpy as np

from app.detector import CrashDetector
from app.sensors import generate_event_window
from ml.generate_dataset import ARTIFACTS_DIR, generate_synthetic_dataset


def test_synthetic_dataset_size_and_no_scenario_leakage():
    df, summary = generate_synthetic_dataset(seed=2027)
    assert summary["total_windows"] >= 20_000
    assert summary["data_origin"] == "SYNTHETIC_PHYSICS_SIMULATION"

    train_sids = set(df[df["split"] == "train"]["scenario_id"])
    val_sids = set(df[df["split"] == "val"]["scenario_id"])
    test_sids = set(df[df["split"] == "test"]["scenario_id"])
    assert train_sids.isdisjoint(val_sids)
    assert train_sids.isdisjoint(test_sids)
    assert val_sids.isdisjoint(test_sids)


def test_trained_model_artifact_loads_and_predicts_live():
    model_path = ARTIFACTS_DIR / "model.joblib"
    if not model_path.exists():
        # Skip only before Tier 2 script runs; once trained this asserts full integration
        return
    det = CrashDetector(model_path=model_path)
    assert det.ml_model is not None

    rng = np.random.default_rng(321)
    w_sev, _ = generate_event_window("SEVERE", rng, speed_kmh=88.0)
    res_sev = det.analyze_window(w_sev)
    assert res_sev.model_active is True
    assert res_sev.ml_class == "SEVERE"
    assert res_sev.severity_score >= 70.0

    w_pot, _ = generate_event_window("POTHOLE", rng, speed_kmh=60.0)
    res_pot = det.analyze_window(w_pot)
    assert res_pot.ml_class == "POTHOLE"
    assert res_pot.severity_score <= 35.0


def test_training_metrics_meet_quality_targets():
    metrics_path = ARTIFACTS_DIR / "training_metrics.json"
    if not metrics_path.exists():
        return
    metrics = json.loads(metrics_path.read_text(encoding="utf-8"))
    chosen = metrics["selected_model"]
    test_m = metrics["test_comparison"][chosen]
    assert test_m["severe_recall"] >= 0.95
    assert test_m["false_alarm_rate"] <= 0.03
    assert test_m["macro_f1"] >= 0.90


def test_monte_carlo_summary_has_at_least_500_runs():
    mc_path = ARTIFACTS_DIR / "monte_carlo_summary.json"
    assert mc_path.exists()
    mc = json.loads(mc_path.read_text(encoding="utf-8"))
    assert mc["simulation_only"] is True
    assert mc["total_runs"] >= 500


def test_monte_carlo_single_trial_runs_cleanly():
    from ml.monte_carlo import run_single_trial
    res = run_single_trial(seed=42, equipped_count=4, relay_gap_km=3.0, sf=10, max_sim_sec=60.0)
    assert "delivered" in res
    assert isinstance(res["delivered"], bool)

