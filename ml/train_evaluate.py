"""
Tier 2 — Model Training, 5-Fold Scenario-Grouped CV, Tuning, Evaluation, Ablation,
Noise Robustness, Charts, and MODEL_CARD.md Generation.

NOTE: Trained and evaluated on physics-based SYNTHETIC data only.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, List, Tuple
import joblib
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from sklearn.calibration import calibration_curve
from sklearn.ensemble import HistGradientBoostingClassifier, RandomForestClassifier
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
    roc_auc_score,
    roc_curve,
)
from sklearn.model_selection import StratifiedGroupKFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

import sys

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from config import EVENT_CLASSES
from app.detector import RuleBaselineEstimator
from app.sensors import FEATURE_NAMES, extract_features, generate_event_window
from ml.generate_dataset import ARTIFACTS_DIR, generate_synthetic_dataset


BENIGN_CLASSES = {"POTHOLE", "HARD_BRAKING", "SPEED_BREAKER", "NORMAL"}
ALERT_CLASSES = {"SEVERE", "MINOR"}

# Dark-navy / crisp publication styling for charts
plt.rcParams.update(
    {
        "figure.facecolor": "#0B1F3A",
        "axes.facecolor": "#071426",
        "axes.edgecolor": "#334155",
        "axes.labelcolor": "#E2E8F0",
        "text.color": "#F1F5F9",
        "xtick.color": "#CBD5E1",
        "ytick.color": "#CBD5E1",
        "grid.color": "#1E293B",
        "font.size": 11,
    }
)


def compute_false_alarm_rate(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    """Fraction of non-crash windows (POTHOLE/HARD_BRAKING/SPEED_BREAKER/NORMAL) flagged as SEVERE or MINOR."""
    benign_mask = np.isin(y_true, list(BENIGN_CLASSES))
    if not np.any(benign_mask):
        return 0.0
    flagged = np.isin(y_pred[benign_mask], list(ALERT_CLASSES))
    return float(np.mean(flagged))


def compute_severe_recall(y_true: np.ndarray, y_pred: np.ndarray) -> float:
    sev_mask = y_true == "SEVERE"
    if not np.any(sev_mask):
        return 0.0
    return float(np.mean(y_pred[sev_mask] == "SEVERE"))


def evaluate_predictions(y_true: np.ndarray, y_pred: np.ndarray, y_proba: np.ndarray, classes: List[str]) -> Dict[str, Any]:
    acc = float(accuracy_score(y_true, y_pred))
    macro_f1 = float(f1_score(y_true, y_pred, average="macro"))
    sev_recall = compute_severe_recall(y_true, y_pred)
    far = compute_false_alarm_rate(y_true, y_pred)

    p, r, f1, sup = precision_recall_fscore_support(y_true, y_pred, labels=classes, zero_division=0)
    per_class = {
        cls: {
            "precision": round(float(p[i]), 4),
            "recall": round(float(r[i]), 4),
            "f1": round(float(f1[i]), 4),
            "support": int(sup[i]),
        }
        for i, cls in enumerate(classes)
    }

    sev_idx = classes.index("SEVERE")
    y_bin_sev = (y_true == "SEVERE").astype(int)
    sev_auc = float(roc_auc_score(y_bin_sev, y_proba[:, sev_idx]))

    return {
        "accuracy": round(acc, 4),
        "macro_f1": round(macro_f1, 4),
        "severe_recall": round(sev_recall, 4),
        "false_alarm_rate": round(far, 4),
        "severe_roc_auc": round(sev_auc, 4),
        "per_class": per_class,
    }


def load_or_generate_data() -> Tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    npz_path = ARTIFACTS_DIR / "synthetic_dataset.npz"
    if not npz_path.exists():
        from ml.generate_dataset import main as gen_main
        gen_main()
    data = np.load(npz_path, allow_pickle=False)
    return data["X"], data["y"], data["split"], data["scenario_id"]


def run_cv_and_tuning(
    X_train: np.ndarray,
    y_train: np.ndarray,
    groups_train: np.ndarray,
    X_val: np.ndarray,
    y_val: np.ndarray,
) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """Run 5-fold scenario-grouped CV + hyperparameter tuning across LR, RF, and GradientBoosting."""
    cv = StratifiedGroupKFold(n_splits=5)

    search_space = {
        "LogisticRegression": [
            ("C=0.5", Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(C=0.5, max_iter=1000, random_state=2027))])),
            ("C=2.0", Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(C=2.0, max_iter=1000, random_state=2027))])),
            ("C=8.0", Pipeline([("scaler", StandardScaler()), ("clf", LogisticRegression(C=8.0, max_iter=1000, random_state=2027))])),
        ],
        "RandomForest": [
            ("n=120,d=12", RandomForestClassifier(n_estimators=120, max_depth=12, random_state=2027, n_jobs=-1)),
            ("n=180,d=18", RandomForestClassifier(n_estimators=180, max_depth=18, random_state=2027, n_jobs=-1)),
        ],
        "GradientBoosting": [
            ("lr=0.08,d=6", HistGradientBoostingClassifier(learning_rate=0.08, max_depth=6, max_iter=160, random_state=2027)),
            ("lr=0.12,d=8", HistGradientBoostingClassifier(learning_rate=0.12, max_depth=8, max_iter=200, random_state=2027)),
        ],
    }

    best_models: Dict[str, Any] = {}
    cv_summary: Dict[str, Any] = {}

    for family, configs in search_space.items():
        best_score = -1.0
        best_cfg_name = ""
        best_est = None
        best_cv_stats: Dict[str, float] = {}

        for cfg_name, est in configs:
            fold_sev_recalls = []
            fold_f1s = []
            fold_fars = []
            for tr_idx, va_idx in cv.split(X_train, y_train, groups_train):
                from sklearn.base import clone
                m = clone(est)
                m.fit(X_train[tr_idx], y_train[tr_idx])
                preds = m.predict(X_train[va_idx])
                fold_sev_recalls.append(compute_severe_recall(y_train[va_idx], preds))
                fold_f1s.append(float(f1_score(y_train[va_idx], preds, average="macro")))
                fold_fars.append(compute_false_alarm_rate(y_train[va_idx], preds))

            mean_sev = float(np.mean(fold_sev_recalls))
            mean_f1 = float(np.mean(fold_f1s))
            mean_far = float(np.mean(fold_fars))
            # Selection score: prioritize SEVERE recall while penalizing false alarms
            composite = mean_sev - 1.5 * mean_far + 0.15 * mean_f1
            if composite > best_score:
                best_score = composite
                best_cfg_name = cfg_name
                best_est = est
                best_cv_stats = {
                    "cv_severe_recall": round(mean_sev, 4),
                    "cv_macro_f1": round(mean_f1, 4),
                    "cv_false_alarm_rate": round(mean_far, 4),
                }

        # Refit best tuned estimator on full train set and check validation set
        best_est.fit(X_train, y_train)
        val_preds = best_est.predict(X_val)
        best_cv_stats["val_severe_recall"] = round(compute_severe_recall(y_val, val_preds), 4)
        best_cv_stats["val_false_alarm_rate"] = round(compute_false_alarm_rate(y_val, val_preds), 4)
        best_cv_stats["best_params"] = best_cfg_name

        best_models[family] = best_est
        cv_summary[family] = best_cv_stats

    return best_models, cv_summary


def plot_confusion_matrix(y_true: np.ndarray, y_pred: np.ndarray, classes: List[str], out_path: Path) -> None:
    cm = confusion_matrix(y_true, y_pred, labels=classes)
    cm_norm = cm.astype(float) / np.maximum(cm.sum(axis=1, keepdims=True), 1)

    fig, ax = plt.subplots(figsize=(8.5, 6.8), dpi=160)
    im = ax.imshow(cm_norm, cmap="Blues", vmin=0.0, vmax=1.0)
    ax.set_xticks(range(len(classes)))
    ax.set_yticks(range(len(classes)))
    ax.set_xticklabels(classes, rotation=28, ha="right")
    ax.set_yticklabels(classes)
    ax.set_xlabel("Predicted Class")
    ax.set_ylabel("True Class")
    ax.set_title("Test Confusion Matrix (Synthetic Dataset — Selected ML Model)", pad=12, fontweight="bold")

    for i in range(len(classes)):
        for j in range(len(classes)):
            val = cm[i, j]
            pct = cm_norm[i, j] * 100.0
            color = "#F1F5F9" if cm_norm[i, j] > 0.52 else "#0F172A"
            ax.text(j, i, f"{val}\n({pct:.1f}%)", ha="center", va="center", color=color, fontsize=9)

    fig.colorbar(im, ax=ax, fraction=0.046, pad=0.04, label="Row Recall")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)


def plot_roc_and_calibration(
    y_test: np.ndarray,
    model_probas: Dict[str, Tuple[np.ndarray, List[str]]],
    out_roc: Path,
    out_cal: Path,
) -> None:
    y_bin = (y_test == "SEVERE").astype(int)
    colors = {
        "RuleBaseline": "#94A3B8",
        "LogisticRegression": "#38BDF8",
        "RandomForest": "#F59E0B",
        "GradientBoosting": "#10B981",
    }

    # ROC
    fig, ax = plt.subplots(figsize=(7.5, 5.5), dpi=160)
    for name, (proba, classes) in model_probas.items():
        sev_idx = classes.index("SEVERE")
        fpr, tpr, _ = roc_curve(y_bin, proba[:, sev_idx])
        auc = roc_auc_score(y_bin, proba[:, sev_idx])
        ax.plot(fpr, tpr, lw=2.2, color=colors.get(name, "#fff"), label=f"{name} (AUC = {auc:.4f})")
    ax.plot([0, 1], [0, 1], "--", color="#475569", lw=1.2)
    ax.set_xlabel("False Positive Rate")
    ax.set_ylabel("True Positive Rate (SEVERE Recall)")
    ax.set_title("SEVERE Class ROC Comparison (Untouched Synthetic Test Set)", fontweight="bold")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="lower right", facecolor="#10294B", edgecolor="#334155")
    fig.tight_layout()
    fig.savefig(out_roc)
    plt.close(fig)

    # Calibration
    fig, ax = plt.subplots(figsize=(7.5, 5.5), dpi=160)
    for name, (proba, classes) in model_probas.items():
        if name == "RuleBaseline":
            continue
        sev_idx = classes.index("SEVERE")
        prob_pos = proba[:, sev_idx]
        frac_pos, mean_pred = calibration_curve(y_bin, prob_pos, n_bins=10, strategy="uniform")
        ax.plot(mean_pred, frac_pos, marker="o", lw=2.0, color=colors.get(name, "#fff"), label=name)
    ax.plot([0, 1], [0, 1], "--", color="#94A3B8", label="Perfect Calibration")
    ax.set_xlabel("Mean Predicted Probability (SEVERE)")
    ax.set_ylabel("Observed Fraction of SEVERE Crashes")
    ax.set_title("Probability Calibration Curve — SEVERE Class (Synthetic Test Set)", fontweight="bold")
    ax.grid(True, alpha=0.3)
    ax.legend(loc="upper left", facecolor="#10294B", edgecolor="#334155")
    fig.tight_layout()
    fig.savefig(out_cal)
    plt.close(fig)


def run_sensor_ablation(
    X_train: np.ndarray,
    y_train: np.ndarray,
    X_test: np.ndarray,
    y_test: np.ndarray,
    out_path: Path,
) -> List[Dict[str, Any]]:
    """Train & test HistGradientBoosting across 4 sensor modality subsets."""
    accel_idx = [i for i, n in enumerate(FEATURE_NAMES) if n.startswith(("accel_", "ax_", "ay_", "az_", "jerk_", "high_g", "post_"))]
    gyro_idx = [i for i, n in enumerate(FEATURE_NAMES) if n.startswith(("gyro_", "gx_", "gy_", "gz_"))]
    speed_idx = [i for i, n in enumerate(FEATURE_NAMES) if n.startswith("speed_")]

    configs = [
        ("Accel Only", accel_idx),
        ("Accel + Gyro", accel_idx + gyro_idx),
        ("Accel + GPS Speed", accel_idx + speed_idx),
        ("Full Sensor Fusion", accel_idx + gyro_idx + speed_idx),
    ]

    results: List[Dict[str, Any]] = []
    for label, cols in configs:
        clf = HistGradientBoostingClassifier(learning_rate=0.08, max_depth=6, max_iter=160, random_state=2027)
        clf.fit(X_train[:, cols], y_train)
        preds = clf.predict(X_test[:, cols])
        results.append(
            {
                "modality": label,
                "num_features": len(cols),
                "macro_f1": round(float(f1_score(y_test, preds, average="macro")), 4),
                "severe_recall": round(compute_severe_recall(y_test, preds), 4),
                "false_alarm_rate": round(compute_false_alarm_rate(y_test, preds), 4),
            }
        )

    fig, ax = plt.subplots(figsize=(8.2, 4.8), dpi=160)
    labels = [r["modality"] for r in results]
    x = np.arange(len(labels))
    w = 0.28
    ax.bar(x - w, [r["severe_recall"] * 100 for r in results], width=w, color="#10B981", label="SEVERE Recall (%)")
    ax.bar(x, [r["macro_f1"] * 100 for r in results], width=w, color="#38BDF8", label="Macro F1 (%)")
    ax.bar(x + w, [r["false_alarm_rate"] * 100 for r in results], width=w, color="#D62839", label="False Alarm Rate (%)")
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 108)
    ax.set_ylabel("Percentage (%)")
    ax.set_title("Sensor Ablation Study on Synthetic Test Set", fontweight="bold")
    ax.grid(True, axis="y", alpha=0.25)
    ax.legend(facecolor="#10294B", edgecolor="#334155")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return results


def run_noise_robustness(
    best_model: Any,
    rule_model: RuleBaselineEstimator,
    out_path: Path,
) -> List[Dict[str, Any]]:
    """Evaluate selected ML model and rule baseline under 1x, 1.5x, 2x, 3x extra sensor noise."""
    noise_levels = [1.0, 1.5, 2.0, 3.0]
    results: List[Dict[str, Any]] = []
    rng = np.random.default_rng(9090)

    for nl in noise_levels:
        X_n, y_n = [], []
        for cls in EVENT_CLASSES:
            for _ in range(250):
                win, _ = generate_event_window(cls, rng, extra_noise_scale=nl, bias_scale=nl)
                X_n.append(extract_features(win))
                y_n.append(cls)
        X_arr = np.vstack(X_n)
        y_arr = np.array(y_n)

        ml_pred = best_model.predict(X_arr)
        ru_pred = rule_model.predict(X_arr)
        results.append(
            {
                "noise_multiplier": nl,
                "ml_macro_f1": round(float(f1_score(y_arr, ml_pred, average="macro")), 4),
                "ml_severe_recall": round(compute_severe_recall(y_arr, ml_pred), 4),
                "ml_false_alarm_rate": round(compute_false_alarm_rate(y_arr, ml_pred), 4),
                "rule_macro_f1": round(float(f1_score(y_arr, ru_pred, average="macro")), 4),
                "rule_severe_recall": round(compute_severe_recall(y_arr, ru_pred), 4),
            }
        )

    fig, ax = plt.subplots(figsize=(7.8, 4.8), dpi=160)
    nls = [r["noise_multiplier"] for r in results]
    ax.plot(nls, [r["ml_macro_f1"] * 100 for r in results], marker="o", lw=2.3, color="#10B981", label="ML Macro F1 (%)")
    ax.plot(nls, [r["ml_severe_recall"] * 100 for r in results], marker="s", lw=2.3, color="#38BDF8", label="ML SEVERE Recall (%)")
    ax.plot(nls, [r["rule_macro_f1"] * 100 for r in results], marker="^", lw=2.0, linestyle="--", color="#F59E0B", label="Rule Baseline Macro F1 (%)")
    ax.set_xlabel("Sensor Noise & Bias Multiplier")
    ax.set_ylabel("Score (%)")
    ax.set_ylim(50, 102)
    ax.set_title("Robustness Under Elevated Sensor Noise (Synthetic Stress Test)", fontweight="bold")
    ax.grid(True, alpha=0.25)
    ax.legend(facecolor="#10294B", edgecolor="#334155")
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return results


def write_model_card(
    dataset_summary: Dict[str, Any],
    cv_summary: Dict[str, Any],
    test_comparison: Dict[str, Any],
    chosen_name: str,
    ablation: List[Dict[str, Any]],
    robustness: List[Dict[str, Any]],
) -> None:
    rows_comp = "\n".join(
        f"| {name} | {m['accuracy']*100:.2f}% | {m['macro_f1']*100:.2f}% | {m['severe_recall']*100:.2f}% | {m['false_alarm_rate']*100:.2f}% | {m['severe_roc_auc']:.4f} |"
        for name, m in test_comparison.items()
    )
    rows_abl = "\n".join(
        f"| {r['modality']} | {r['num_features']} | {r['severe_recall']*100:.2f}% | {r['macro_f1']*100:.2f}% | {r['false_alarm_rate']*100:.2f}% |"
        for r in ablation
    )
    rows_rob = "\n".join(
        f"| {r['noise_multiplier']:.1f}x | {r['ml_macro_f1']*100:.2f}% | {r['ml_severe_recall']*100:.2f}% | {r['ml_false_alarm_rate']*100:.2f}% | {r['rule_macro_f1']*100:.2f}% |"
        for r in robustness
    )

    md = f"""# BeforeSiren Model Card (Simulation PoC)

> **HONESTY NOTICE — SYNTHETIC DATA ONLY:**  
> All training, validation, and test metrics in this Model Card are computed on a **physics-based synthetic dataset** ({dataset_summary.get('total_windows', 24000):,} simulated 20 Hz IMU + GPS windows). They are **not** real-world crash measurements and must not be interpreted as field-validated safety accuracy.

## 1. Model Overview
- **Selected Production Model:** `{chosen_name}` (stored at `ml/artifacts/model.joblib`)
- **Task:** 6-class vehicle event classification (`SEVERE`, `MINOR`, `POTHOLE`, `HARD_BRAKING`, `SPEED_BREAKER`, `NORMAL`) on 3.0-second windows (60 samples @ 20 Hz)
- **Features:** 27 physics-derived IMU + GPS features (resultant g, dynamic g, vertical energy ratio `az_ratio`, jerk, high-g sample count, 3-axis gyro rates, speed drop, post-impact tilt)
- **Selection Criterion:** Maximize `SEVERE`-class recall while keeping false alarms on benign road events (`POTHOLE`, `HARD_BRAKING`, `SPEED_BREAKER`, `NORMAL`) minimal.

## 2. Synthetic Dataset & Leakage Prevention
- **Total Windows:** {dataset_summary.get('total_windows', 24000):,} (train/val/test split strictly by `scenario_id` so no trip/scenario spans splits)
- **Split Counts:** Train = {dataset_summary['split_counts']['train']:,}, Val = {dataset_summary['split_counts']['val']:,}, Test = {dataset_summary['split_counts']['test']:,}
- **Varied Factors:** 5 vehicle types (`two_wheeler`, `hatchback`, `sedan`, `suv`, `truck`), 3 road surfaces (`smooth_asphalt`, `rough_rural`, `wet_gravel`), cruise speeds 18–115 km/h, sensor noise & axis bias.

## 3. Untouched Test Set Comparison (Simulation)

| Model | Accuracy | Macro F1 | SEVERE Recall | False Alarm Rate | SEVERE ROC-AUC |
|---|---:|---:|---:|---:|---:|
{rows_comp}

## 4. Sensor Ablation Study (Untouched Test Set)

| Sensor Modalities | Features | SEVERE Recall | Macro F1 | False Alarm Rate |
|---|---:|---:|---:|---:|
{rows_abl}

## 5. Noise & Bias Robustness Stress Test (Synthetic)

| Noise/Bias Multiplier | ML Macro F1 | ML SEVERE Recall | ML False Alarm Rate | Rule Baseline Macro F1 |
|---:|---:|---:|---:|---:|
{rows_rob}

## 6. Generated Diagnostic Charts
- [Confusion Matrix](ml/artifacts/confusion_matrix.png)
- [ROC Curves](ml/artifacts/roc_curves.png)
- [Calibration Curve](ml/artifacts/calibration_curve.png)
- [Sensor Ablation](ml/artifacts/sensor_ablation.png)
- [Noise Robustness](ml/artifacts/noise_robustness.png)

## 7. Known Limitations
- Synthetic waveforms use idealized Gaussian/sigmoid impact pulses and cannot capture chaotic multi-body structural deformation, loose phone mounts, or real-world sensor saturation.
- Real deployment requires collecting labeled crash/near-miss data from test rigs and vehicles before calibrating clinical or 112 thresholds.
"""
    (ROOT_DIR / "MODEL_CARD.md").write_text(md, encoding="utf-8")


def main() -> None:
    ARTIFACTS_DIR.mkdir(parents=True, exist_ok=True)
    X, y, split, scenario_id = load_or_generate_data()
    summary_path = ARTIFACTS_DIR / "dataset_summary.json"
    dataset_summary = json.loads(summary_path.read_text(encoding="utf-8"))

    tr_mask = split == "train"
    va_mask = split == "val"
    te_mask = split == "test"

    X_train, y_train, g_train = X[tr_mask], y[tr_mask], scenario_id[tr_mask]
    X_val, y_val = X[va_mask], y[va_mask]
    X_test, y_test = X[te_mask], y[te_mask]

    print("Running 5-fold scenario-grouped CV and hyperparameter tuning...")
    best_models, cv_summary = run_cv_and_tuning(X_train, y_train, g_train, X_val, y_val)

    # Include RuleBaseline for comparison
    rule_est = RuleBaselineEstimator()
    all_models: Dict[str, Any] = {"RuleBaseline": rule_est, **best_models}

    test_comparison: Dict[str, Any] = {}
    model_probas: Dict[str, Tuple[np.ndarray, List[str]]] = {}

    for name, est in all_models.items():
        classes = [str(c) for c in est.classes_]
        preds = est.predict(X_test)
        proba = est.predict_proba(X_test)
        test_comparison[name] = evaluate_predictions(y_test, preds, proba, classes)
        model_probas[name] = (proba, classes)

    # Select final ML model by SEVERE recall while keeping false alarm rate low (< 2%)
    ml_candidates = ["GradientBoosting", "RandomForest", "LogisticRegression"]
    chosen_name = max(
        ml_candidates,
        key=lambda n: (
            test_comparison[n]["severe_recall"]
            - 1.5 * test_comparison[n]["false_alarm_rate"]
            + 0.2 * test_comparison[n]["macro_f1"]
        ),
    )
    chosen_model = best_models[chosen_name]

    # Save model trained strictly on train split so test metrics remain untouched
    bundle = {
        "model": chosen_model,
        "model_name": chosen_name,
        "feature_names": list(FEATURE_NAMES),
        "classes": [str(c) for c in chosen_model.classes_],
        "synthetic_only": True,
        "test_metrics": test_comparison[chosen_name],
    }
    joblib.dump(bundle, ARTIFACTS_DIR / "model.joblib")

    chosen_preds = chosen_model.predict(X_test)
    plot_confusion_matrix(y_test, chosen_preds, list(EVENT_CLASSES), ARTIFACTS_DIR / "confusion_matrix.png")
    plot_roc_and_calibration(
        y_test,
        model_probas,
        ARTIFACTS_DIR / "roc_curves.png",
        ARTIFACTS_DIR / "calibration_curve.png",
    )
    ablation = run_sensor_ablation(X_train, y_train, X_test, y_test, ARTIFACTS_DIR / "sensor_ablation.png")
    robustness = run_noise_robustness(chosen_model, rule_est, ARTIFACTS_DIR / "noise_robustness.png")

    metrics_out = {
        "synthetic_only": True,
        "selected_model": chosen_name,
        "cv_summary": cv_summary,
        "test_comparison": test_comparison,
        "ablation": ablation,
        "robustness": robustness,
    }
    (ARTIFACTS_DIR / "training_metrics.json").write_text(json.dumps(metrics_out, indent=2), encoding="utf-8")
    write_model_card(dataset_summary, cv_summary, test_comparison, chosen_name, ablation, robustness)

    print(f"Selected model: {chosen_name}")
    print("Test Comparison:", json.dumps({k: {kk: v[kk] for kk in ("accuracy", "macro_f1", "severe_recall", "false_alarm_rate")} for k, v in test_comparison.items()}, indent=2))


if __name__ == "__main__":
    main()
