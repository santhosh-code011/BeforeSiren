"""
Sensor-fusion crash detector: rule-based baseline + optional trained scikit-learn model.
Produces classification among 6 classes and a 0-100 severity score.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, Optional, Tuple
import joblib
import numpy as np

from config import EVENT_CLASSES, RULE_THRESHOLDS, SEVERITY_WEIGHTS
from app.models import DetectionResult
from app.sensors import FEATURE_NAMES, extract_features


DEFAULT_MODEL_PATH = Path(__file__).resolve().parent.parent / "ml" / "artifacts" / "model.joblib"


def compute_severity_score(feats_dict: Dict[str, float]) -> float:
    """
    Fuse IMU acceleration, jerk, gyroscope rate, and GPS speed drop into a 0-100 severity score.
    Brief vertical-only shocks (potholes/speed breakers) and pure braking are attenuated
    so false alarms do not trigger high severity.
    """
    accel_dyn = feats_dict["accel_dyn_max"]
    jerk = feats_dict["jerk_max"]
    gyro = feats_dict["gyro_mag_max"]
    spd_drop = feats_dict["speed_drop"]
    az_ratio = feats_dict["az_ratio"]
    high_g_cnt = feats_dict["high_g_count"]

    # Normalized sub-scores in [0, 1]
    s_accel = float(np.clip((accel_dyn - 0.8) / 7.5, 0.0, 1.0))
    s_jerk = float(np.clip((jerk - 10.0) / 140.0, 0.0, 1.0))
    s_gyro = float(np.clip((gyro - 20.0) / 320.0, 0.0, 1.0))
    s_speed = float(np.clip(spd_drop / 55.0, 0.0, 1.0))

    raw = 100.0 * (
        SEVERITY_WEIGHTS["accel_peak"] * s_accel
        + SEVERITY_WEIGHTS["jerk"] * s_jerk
        + SEVERITY_WEIGHTS["gyro_peak"] * s_gyro
        + SEVERITY_WEIGHTS["speed_drop"] * s_speed
    )

    # Attenuate pure vertical shocks with minimal speed loss (pothole / speed breaker)
    if az_ratio > 0.68 and spd_drop < 6.0 and high_g_cnt <= 5:
        raw *= 0.42
    # Attenuate smooth braking without impact spike
    elif accel_dyn < 1.65 and gyro < 55.0:
        raw *= 0.55

    return round(float(np.clip(raw, 0.0, 100.0)), 1)


def rule_predict_from_features(feats: Dict[str, float]) -> Tuple[str, float]:
    """
    Deterministic multi-sensor rule-based classification from extracted window features.
    Returns (predicted_class, confidence).
    """
    t = RULE_THRESHOLDS
    accel_mag = feats["accel_mag_max"]
    accel_dyn = feats["accel_dyn_max"]
    gyro_max = feats["gyro_mag_max"]
    spd_drop = feats["speed_drop"]
    spd_ratio = feats["speed_drop_ratio"]
    az_ratio = feats["az_ratio"]
    ax_min = feats["ax_min"]
    az_max = feats["az_max"]
    high_g_cnt = feats["high_g_count"]
    post_tilt = feats["post_impact_tilt"]

    # 1. SEVERE crash: strong impact + high angular rate or major speed loss / rollover tilt
    if (
        accel_dyn >= t["severe_peak_g"]
        and (spd_drop >= t["severe_delta_v_kmh"] or spd_ratio >= 0.48 or gyro_max >= t["severe_gyro_dps"] or post_tilt >= 0.65)
        and high_g_cnt >= 3
    ):
        conf = min(0.99, 0.72 + 0.03 * min(accel_dyn, 9.0))
        return "SEVERE", round(conf, 3)

    # 2. POTHOLE: brief sharp vertical spike, high az_ratio, minimal speed drop
    if (
        az_max >= t["pothole_peak_z_g"]
        and az_ratio >= 0.62
        and spd_drop <= t["pothole_max_delta_v_kmh"]
        and high_g_cnt <= 5
    ):
        return "POTHOLE", 0.86

    # 3. MINOR collision: moderate impact + moderate gyro or speed drop (not pure vertical)
    if (
        accel_dyn >= t["minor_peak_g"]
        and (gyro_max >= t["minor_gyro_dps"] or spd_drop >= t["minor_delta_v_kmh"])
        and az_ratio < 0.78
    ):
        return "MINOR", 0.82

    # 4. HARD_BRAKING: sustained longitudinal deceleration without large crash spike
    if (
        ax_min <= -t["hard_brake_long_g"]
        and accel_dyn < t["hard_brake_max_peak_g"]
        and spd_drop >= 10.0
        and gyro_max < 65.0
    ):
        return "HARD_BRAKING", 0.85

    # 5. SPEED_BREAKER: vertical hump oscillation, low gyro, mild speed dip
    if (
        az_max >= t["speed_breaker_z_g"]
        and az_ratio >= 0.58
        and gyro_max < t["speed_breaker_max_gyro"] + 15.0
        and accel_dyn < 2.2
    ):
        return "SPEED_BREAKER", 0.80

    # Fallback check for high-g impact without clear secondary cue
    if accel_mag >= 4.8 and spd_drop >= 14.0:
        return "MINOR", 0.70

    return "NORMAL", 0.92


class RuleBaselineEstimator:
    """Scikit-learn-compatible wrapper around rule_predict_from_features for Tier 2 benchmarking."""

    classes_ = np.array(EVENT_CLASSES)

    def predict(self, X: np.ndarray) -> np.ndarray:
        preds = []
        for row in X:
            fdict = {name: float(val) for name, val in zip(FEATURE_NAMES, row)}
            cls, _ = rule_predict_from_features(fdict)
            preds.append(cls)
        return np.array(preds)

    def predict_proba(self, X: np.ndarray) -> np.ndarray:
        probs = np.zeros((len(X), len(EVENT_CLASSES)), dtype=np.float64)
        idx_map = {c: i for i, c in enumerate(EVENT_CLASSES)}
        for r_i, row in enumerate(X):
            fdict = {name: float(val) for name, val in zip(FEATURE_NAMES, row)}
            cls, conf = rule_predict_from_features(fdict)
            rem = (1.0 - conf) / (len(EVENT_CLASSES) - 1)
            probs[r_i, :] = rem
            probs[r_i, idx_map[cls]] = conf
        return probs


class CrashDetector:
    """Runs both the rule-based sensor fusion and the trained ML model (if available)."""

    def __init__(self, model_path: Optional[Path] = None) -> None:
        self.model_path = Path(model_path) if model_path else DEFAULT_MODEL_PATH
        self.ml_model: Any = None
        self.ml_model_name: str = "None"
        self.load_model()

    def load_model(self) -> bool:
        """Load trained ML model bundle from disk if present."""
        if self.model_path.exists():
            bundle = joblib.load(self.model_path)
            if isinstance(bundle, dict) and "model" in bundle:
                self.ml_model = bundle["model"]
                self.ml_model_name = str(bundle.get("model_name", type(self.ml_model).__name__))
            else:
                self.ml_model = bundle
                self.ml_model_name = type(self.ml_model).__name__
            return True
        self.ml_model = None
        self.ml_model_name = "None"
        return False

    def analyze_window(self, window: np.ndarray) -> DetectionResult:
        """Classify a (N, 7) sensor window using rule-based fusion and ML model."""
        feat_vec = extract_features(window)
        feats_dict = {name: round(float(v), 4) for name, v in zip(FEATURE_NAMES, feat_vec)}
        severity = compute_severity_score(feats_dict)
        rule_class, rule_conf = rule_predict_from_features(feats_dict)

        ml_class: Optional[str] = None
        ml_conf: Optional[float] = None
        class_probs: Dict[str, float] = {}

        if self.ml_model is not None:
            proba = self.ml_model.predict_proba(feat_vec.reshape(1, -1))[0]
            classes = [str(c) for c in self.ml_model.classes_]
            class_probs = {c: round(float(p), 4) for c, p in zip(classes, proba)}
            best_idx = int(np.argmax(proba))
            ml_class = classes[best_idx]
            ml_conf = round(float(proba[best_idx]), 4)
            predicted = ml_class
        else:
            predicted = rule_class
            rem = (1.0 - rule_conf) / (len(EVENT_CLASSES) - 1)
            class_probs = {
                c: round(rule_conf if c == rule_class else rem, 4)
                for c in EVENT_CLASSES
            }

        # Enforce severity alignment with class semantics
        if predicted == "SEVERE":
            severity = max(severity, 74.0)
        elif predicted == "MINOR":
            severity = float(np.clip(severity, 38.0, 69.0))
        elif predicted in ("POTHOLE", "HARD_BRAKING", "SPEED_BREAKER"):
            severity = min(severity, 34.0)
        elif predicted == "NORMAL":
            severity = min(severity, 15.0)

        return DetectionResult(
            predicted_class=predicted,
            rule_class=rule_class,
            ml_class=ml_class,
            rule_confidence=rule_conf,
            ml_confidence=ml_conf,
            severity_score=round(severity, 1),
            class_probs=class_probs,
            features=feats_dict,
            model_active=self.ml_model is not None,
        )
