"""Tests for sensor-fusion CrashDetector and severity scoring."""

import numpy as np

from app.detector import CrashDetector, RuleBaselineEstimator, compute_severity_score
from app.sensors import extract_features, extract_features_dict, generate_event_window


def test_rule_detector_identifies_severe_and_normal():
    rng = np.random.default_rng(123)
    det = CrashDetector()

    w_sev, _ = generate_event_window("SEVERE", rng, vehicle_type="sedan", speed_kmh=85.0)
    res_sev = det.analyze_window(w_sev)
    assert res_sev.rule_class == "SEVERE"
    assert res_sev.severity_score >= 70.0

    w_norm, _ = generate_event_window("NORMAL", rng, vehicle_type="sedan", speed_kmh=65.0)
    res_norm = det.analyze_window(w_norm)
    assert res_norm.rule_class == "NORMAL"
    assert res_norm.severity_score <= 15.0


def test_false_alarm_classes_stay_low_severity():
    rng = np.random.default_rng(202)
    det = CrashDetector()
    for cls in ("POTHOLE", "HARD_BRAKING", "SPEED_BREAKER"):
        scores = []
        for _ in range(10):
            w, _ = generate_event_window(cls, rng, speed_kmh=60.0)
            res = det.analyze_window(w)
            scores.append(res.severity_score)
        assert max(scores) <= 45.0
        assert np.mean(scores) < 30.0


def test_severity_score_bounds():
    rng = np.random.default_rng(55)
    for cls in ("SEVERE", "MINOR", "POTHOLE", "HARD_BRAKING", "SPEED_BREAKER", "NORMAL"):
        w, _ = generate_event_window(cls, rng)
        s = compute_severity_score(extract_features_dict(w))
        assert 0.0 <= s <= 100.0


def test_rule_baseline_estimator_sklearn_interface():
    rng = np.random.default_rng(77)
    X = []
    for cls in ("SEVERE", "NORMAL", "POTHOLE", "HARD_BRAKING"):
        w, _ = generate_event_window(cls, rng)
        X.append(extract_features(w))
    X = np.vstack(X)
    est = RuleBaselineEstimator()
    preds = est.predict(X)
    probs = est.predict_proba(X)
    assert len(preds) == 4
    assert probs.shape == (4, 6)
    assert np.allclose(probs.sum(axis=1), 1.0)
