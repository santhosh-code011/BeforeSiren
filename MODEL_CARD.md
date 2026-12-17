# BeforeSiren Model Card (Simulation PoC)

> **HONESTY NOTICE — SYNTHETIC DATA ONLY:**  
> All training, validation, and test metrics in this Model Card are computed on a **physics-based synthetic dataset** (24,000 simulated 20 Hz IMU + GPS windows). They are **not** real-world crash measurements and must not be interpreted as field-validated safety accuracy.

## 1. Model Overview
- **Selected Production Model:** `LogisticRegression` (stored at `ml/artifacts/model.joblib`)
- **Task:** 6-class vehicle event classification (`SEVERE`, `MINOR`, `POTHOLE`, `HARD_BRAKING`, `SPEED_BREAKER`, `NORMAL`) on 3.0-second windows (60 samples @ 20 Hz)
- **Features:** 27 physics-derived IMU + GPS features (resultant g, dynamic g, vertical energy ratio `az_ratio`, jerk, high-g sample count, 3-axis gyro rates, speed drop, post-impact tilt)
- **Selection Criterion:** Maximize `SEVERE`-class recall while keeping false alarms on benign road events (`POTHOLE`, `HARD_BRAKING`, `SPEED_BREAKER`, `NORMAL`) minimal.

## 2. Synthetic Dataset & Leakage Prevention
- **Total Windows:** 24,000 (train/val/test split strictly by `scenario_id` so no trip/scenario spans splits)
- **Split Counts:** Train = 14,402, Val = 4,801, Test = 4,797
- **Varied Factors:** 5 vehicle types (`two_wheeler`, `hatchback`, `sedan`, `suv`, `truck`), 3 road surfaces (`smooth_asphalt`, `rough_rural`, `wet_gravel`), cruise speeds 18–115 km/h, sensor noise & axis bias.

## 3. Untouched Test Set Comparison (Simulation)

| Model | Accuracy | Macro F1 | SEVERE Recall | False Alarm Rate | SEVERE ROC-AUC |
|---|---:|---:|---:|---:|---:|
| RuleBaseline | 91.31% | 91.79% | 99.33% | 0.00% | 0.9984 |
| LogisticRegression | 99.94% | 99.94% | 100.00% | 0.00% | 1.0000 |
| RandomForest | 99.83% | 99.85% | 100.00% | 0.00% | 1.0000 |
| GradientBoosting | 99.81% | 99.83% | 100.00% | 0.00% | 1.0000 |

## 4. Sensor Ablation Study (Untouched Test Set)

| Sensor Modalities | Features | SEVERE Recall | Macro F1 | False Alarm Rate |
|---|---:|---:|---:|---:|
| Accel Only | 16 | 99.67% | 99.47% | 0.00% |
| Accel + Gyro | 22 | 99.83% | 99.55% | 0.00% |
| Accel + GPS Speed | 21 | 100.00% | 99.75% | 0.00% |
| Full Sensor Fusion | 27 | 99.83% | 99.82% | 0.00% |

## 5. Noise & Bias Robustness Stress Test (Synthetic)

| Noise/Bias Multiplier | ML Macro F1 | ML SEVERE Recall | ML False Alarm Rate | Rule Baseline Macro F1 |
|---:|---:|---:|---:|---:|
| 1.0x | 99.93% | 100.00% | 0.00% | 93.05% |
| 1.5x | 100.00% | 100.00% | 0.00% | 92.29% |
| 2.0x | 99.67% | 100.00% | 0.00% | 89.03% |
| 3.0x | 97.93% | 100.00% | 0.00% | 74.53% |

## 6. Generated Diagnostic Charts
- [Confusion Matrix](ml/artifacts/confusion_matrix.png)
- [ROC Curves](ml/artifacts/roc_curves.png)
- [Calibration Curve](ml/artifacts/calibration_curve.png)
- [Sensor Ablation](ml/artifacts/sensor_ablation.png)
- [Noise Robustness](ml/artifacts/noise_robustness.png)

## 7. Known Limitations
- Synthetic waveforms use idealized Gaussian/sigmoid impact pulses and cannot capture chaotic multi-body structural deformation, loose phone mounts, or real-world sensor saturation.
- Real deployment requires collecting labeled crash/near-miss data from test rigs and vehicles before calibrating clinical or 112 thresholds.
