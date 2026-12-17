"""
Physics-based 20 Hz IMU + GPS sensor stream simulator and feature extractor.
Shared by both the live BeforeSiren simulator and the synthetic ML dataset generator
to prevent train/serve feature skew.
"""

from __future__ import annotations

from typing import Dict, List, Optional, Tuple
import numpy as np

from config import EVENT_CLASSES, SENSOR_SAMPLE_RATE_HZ, WINDOW_SAMPLES
from app.models import SensorSample


VEHICLE_TYPES: Tuple[str, ...] = ("two_wheeler", "hatchback", "sedan", "suv", "truck")
ROAD_SURFACES: Tuple[str, ...] = ("smooth_asphalt", "rough_rural", "wet_gravel")

FEATURE_NAMES: Tuple[str, ...] = (
    "accel_mag_max",
    "accel_mag_p95",
    "accel_mag_mean",
    "accel_mag_std",
    "accel_dyn_max",
    "accel_dyn_energy",
    "ax_min",
    "ax_abs_max",
    "ay_abs_max",
    "az_max",
    "az_min",
    "az_std",
    "az_ratio",
    "jerk_max",
    "high_g_count",
    "gyro_mag_max",
    "gyro_mag_mean",
    "gyro_mag_std",
    "gx_abs_max",
    "gy_abs_max",
    "gz_abs_max",
    "speed_start",
    "speed_end",
    "speed_drop",
    "speed_drop_ratio",
    "speed_min",
    "post_impact_tilt",
)


def _vehicle_damping(vehicle_type: str) -> Tuple[float, float]:
    """Return (accel_scale, gyro_scale) representing chassis stiffness & mass."""
    mapping = {
        "two_wheeler": (1.18, 1.35),
        "hatchback": (1.05, 1.05),
        "sedan": (1.00, 1.00),
        "suv": (0.94, 0.92),
        "truck": (0.82, 0.78),
    }
    return mapping.get(vehicle_type, (1.0, 1.0))


def _road_noise_std(road_surface: str) -> Tuple[float, float]:
    """Return (accel_noise_g, gyro_noise_dps) for a given road surface."""
    mapping = {
        "smooth_asphalt": (0.035, 2.2),
        "rough_rural": (0.095, 5.5),
        "wet_gravel": (0.075, 4.4),
    }
    return mapping.get(road_surface, (0.04, 2.5))


def generate_event_window(
    event_class: str,
    rng: np.random.Generator,
    vehicle_type: Optional[str] = None,
    speed_kmh: Optional[float] = None,
    road_surface: Optional[str] = None,
    extra_noise_scale: float = 1.0,
    bias_scale: float = 1.0,
    t_start: float = 0.0,
) -> Tuple[np.ndarray, Dict[str, object]]:
    """
    Generate a 3.0 s (60 samples @ 20 Hz) physics-based window of shape (60, 7):
    columns = [ax, ay, az, gx, gy, gz, speed_kmh].
    """
    if event_class not in EVENT_CLASSES:
        raise ValueError(f"Unknown event_class: {event_class}")

    vtype = vehicle_type or str(rng.choice(VEHICLE_TYPES))
    surface = road_surface or str(rng.choice(ROAD_SURFACES))
    a_scale, g_scale = _vehicle_damping(vtype)
    a_noise_base, g_noise_base = _road_noise_std(surface)
    a_noise = a_noise_base * extra_noise_scale
    g_noise = g_noise_base * extra_noise_scale

    n = WINDOW_SAMPLES
    dt = 1.0 / SENSOR_SAMPLE_RATE_HZ
    t = np.arange(n, dtype=np.float64) * dt

    # Baseline cruise speed
    if speed_kmh is None:
        if event_class == "SEVERE":
            v0 = float(rng.uniform(45.0, 105.0))
        elif event_class == "MINOR":
            v0 = float(rng.uniform(22.0, 62.0))
        elif event_class == "HARD_BRAKING":
            v0 = float(rng.uniform(40.0, 95.0))
        elif event_class == "SPEED_BREAKER":
            v0 = float(rng.uniform(18.0, 48.0))
        else:
            v0 = float(rng.uniform(25.0, 90.0))
    else:
        v0 = float(speed_kmh)

    ax = np.zeros(n, dtype=np.float64)
    ay = np.zeros(n, dtype=np.float64)
    az = np.ones(n, dtype=np.float64)
    gx = np.zeros(n, dtype=np.float64)
    gy = np.zeros(n, dtype=np.float64)
    gz = np.zeros(n, dtype=np.float64)
    speed = np.full(n, v0, dtype=np.float64)

    # Mild continuous road waviness & driver steering micro-corrections
    freq_road = rng.uniform(1.5, 4.5)
    az += rng.uniform(0.01, 0.05) * np.sin(2 * np.pi * freq_road * t + rng.uniform(0, 6.28))
    ay += rng.uniform(0.0, 0.06) * np.sin(2 * np.pi * 0.4 * t + rng.uniform(0, 6.28))

    if event_class == "NORMAL":
        drift = rng.uniform(-3.0, 3.0)
        speed = np.clip(v0 + drift * (t / t[-1]), 0.0, 140.0)
        ax += np.gradient(speed / 3.6, dt) / 9.81

    elif event_class == "SEVERE":
        t_imp = float(rng.uniform(0.75, 1.55))
        impact_angle = float(rng.uniform(0.0, 2 * np.pi))
        peak_g = float(rng.uniform(5.2, 13.5)) * a_scale
        width = float(rng.uniform(0.08, 0.16))

        # Optional brief pre-crash panic brake
        pre_mask = (t >= t_imp - 0.45) & (t < t_imp)
        ax[pre_mask] -= float(rng.uniform(0.4, 0.85))

        # Primary impact + rebound oscillation
        pulse = np.exp(-0.5 * ((t - t_imp) / width) ** 2)
        rebound = -0.35 * np.exp(-0.5 * ((t - (t_imp + 0.18)) / (width * 1.4)) ** 2)
        envelope = pulse + rebound

        ax += peak_g * np.cos(impact_angle) * envelope
        ay += peak_g * np.sin(impact_angle) * envelope
        az += float(rng.uniform(1.2, 4.2)) * a_scale * pulse

        # High angular rates (spin/rollover)
        gyro_peak = float(rng.uniform(210.0, 560.0)) * g_scale
        g_env = np.exp(-0.5 * ((t - (t_imp + 0.05)) / 0.18) ** 2)
        gx += gyro_peak * float(rng.uniform(0.3, 1.0)) * rng.choice([-1.0, 1.0]) * g_env
        gy += gyro_peak * float(rng.uniform(0.2, 0.8)) * rng.choice([-1.0, 1.0]) * g_env
        gz += gyro_peak * float(rng.uniform(0.3, 1.0)) * rng.choice([-1.0, 1.0]) * g_env

        # Rapid speed drop (e.g. 55% to 100% loss)
        drop_frac = float(rng.uniform(0.58, 1.0))
        v_post = v0 * (1.0 - drop_frac)
        dec_curve = 1.0 / (1.0 + np.exp(-(t - (t_imp + 0.06)) / 0.09))
        speed = np.clip(v0 - (v0 - v_post) * dec_curve, 0.0, 140.0)

        # Post-crash tilt / rest offset (e.g. vehicle tipped or resting on slope)
        if rng.random() < 0.72 or vtype == "two_wheeler":
            post = 1.0 / (1.0 + np.exp(-(t - (t_imp + 0.25)) / 0.08))
            tilt_angle = float(rng.uniform(0.45, 1.45))  # radians
            az = az * (1.0 - post) + np.cos(tilt_angle) * post
            ay += np.sin(tilt_angle) * 0.85 * post * rng.choice([-1.0, 1.0])

    elif event_class == "MINOR":
        t_imp = float(rng.uniform(0.85, 1.65))
        impact_angle = float(rng.uniform(0.0, 2 * np.pi))
        peak_g = float(rng.uniform(2.2, 3.85)) * a_scale
        width = float(rng.uniform(0.09, 0.17))

        pulse = np.exp(-0.5 * ((t - t_imp) / width) ** 2)
        ax += peak_g * np.cos(impact_angle) * pulse
        ay += peak_g * np.sin(impact_angle) * pulse
        az += float(rng.uniform(0.5, 1.6)) * a_scale * pulse

        gyro_peak = float(rng.uniform(85.0, 168.0)) * g_scale
        g_env = np.exp(-0.5 * ((t - (t_imp + 0.04)) / 0.16) ** 2)
        gx += gyro_peak * float(rng.uniform(0.3, 0.9)) * rng.choice([-1.0, 1.0]) * g_env
        gy += gyro_peak * float(rng.uniform(0.2, 0.7)) * rng.choice([-1.0, 1.0]) * g_env
        gz += gyro_peak * float(rng.uniform(0.3, 0.9)) * rng.choice([-1.0, 1.0]) * g_env

        drop_kmh = float(rng.uniform(9.0, min(22.0, v0 * 0.6)))
        dec_curve = 1.0 / (1.0 + np.exp(-(t - (t_imp + 0.08)) / 0.18))
        speed = np.clip(v0 - drop_kmh * dec_curve, 0.0, 140.0)

    elif event_class == "POTHOLE":
        t_hit = float(rng.uniform(0.8, 1.9))
        # Sharp brief vertical shock; small longitudinal kick; speed virtually unchanged
        width = float(rng.uniform(0.045, 0.085))
        z_spike = float(rng.uniform(1.45, 3.3)) * a_scale
        spike = np.exp(-0.5 * ((t - t_hit) / width) ** 2)
        rebound = -0.55 * np.exp(-0.5 * ((t - (t_hit + 0.11)) / (width * 1.3)) ** 2)
        az += z_spike * (spike + rebound)
        ax -= float(rng.uniform(0.15, 0.55)) * spike
        ay += float(rng.uniform(-0.35, 0.35)) * spike
        gy += float(rng.uniform(25.0, 75.0)) * g_scale * (spike + rebound)
        gx += float(rng.uniform(-30.0, 30.0)) * g_scale * spike

        # Tiny momentary speed dip (< 3.5 km/h)
        dip = float(rng.uniform(0.5, 3.2))
        speed = np.clip(v0 - dip * np.exp(-0.5 * ((t - (t_hit + 0.1)) / 0.25) ** 2), 0.0, 140.0)

    elif event_class == "HARD_BRAKING":
        t_brk = float(rng.uniform(0.45, 1.05))
        dur = float(rng.uniform(0.85, 1.55))
        brake_g = float(rng.uniform(0.72, 1.12))
        # Smooth trapezoidal/sigmoid braking envelope
        brk_env = (
            1.0 / (1.0 + np.exp(-(t - t_brk) / 0.08))
            - 1.0 / (1.0 + np.exp(-(t - (t_brk + dur)) / 0.10))
        )
        ax -= brake_g * brk_env
        # Forward pitch dive
        gy += float(rng.uniform(12.0, 34.0)) * g_scale * brk_env
        ay += float(rng.uniform(-0.18, 0.18)) * brk_env

        # Integrate speed drop physically from ax (in m/s^2 -> km/h)
        dv_ms = np.cumsum(np.minimum(ax, 0.0) * 9.81 * dt)
        speed = np.clip(v0 + dv_ms * 3.6, 2.0, 140.0)

    elif event_class == "SPEED_BREAKER":
        t_sb = float(rng.uniform(0.8, 1.8))
        # Double hump (front axle then rear axle)
        axle_gap = float(rng.uniform(0.22, 0.42))
        z_amp = float(rng.uniform(0.55, 1.15)) * a_scale
        hump1 = np.exp(-0.5 * ((t - t_sb) / 0.09) ** 2)
        hump2 = np.exp(-0.5 * ((t - (t_sb + axle_gap)) / 0.09) ** 2)
        dip = -0.35 * np.exp(-0.5 * ((t - (t_sb + axle_gap * 0.5)) / 0.08) ** 2)
        az += z_amp * (hump1 + hump2 + dip)
        gy += float(rng.uniform(18.0, 44.0)) * g_scale * (hump1 - hump2)
        # Driver slows slightly before hump then resumes
        slow = float(rng.uniform(3.0, 9.0))
        speed = np.clip(v0 - slow * np.exp(-0.5 * ((t - t_sb) / 0.45) ** 2), 5.0, 140.0)

    # Sensor bias + thermal/road noise
    ax += float(rng.normal(0.0, 0.025 * bias_scale)) + rng.normal(0.0, a_noise, n)
    ay += float(rng.normal(0.0, 0.025 * bias_scale)) + rng.normal(0.0, a_noise, n)
    az += float(rng.normal(0.0, 0.025 * bias_scale)) + rng.normal(0.0, a_noise, n)
    gx += float(rng.normal(0.0, 1.2 * bias_scale)) + rng.normal(0.0, g_noise, n)
    gy += float(rng.normal(0.0, 1.2 * bias_scale)) + rng.normal(0.0, g_noise, n)
    gz += float(rng.normal(0.0, 1.2 * bias_scale)) + rng.normal(0.0, g_noise, n)
    speed += rng.normal(0.0, 0.35 * extra_noise_scale, n)
    speed = np.clip(speed, 0.0, 160.0)

    window = np.column_stack([ax, ay, az, gx, gy, gz, speed])
    meta = {
        "vehicle_type": vtype,
        "road_surface": surface,
        "initial_speed_kmh": round(v0, 2),
        "t_start": t_start,
    }
    return window, meta


def window_to_samples(window: np.ndarray, t_start: float = 0.0) -> List[SensorSample]:
    """Convert a (N, 7) numpy window into a list of SensorSample dataclasses."""
    dt = 1.0 / SENSOR_SAMPLE_RATE_HZ
    samples: List[SensorSample] = []
    for i in range(window.shape[0]):
        row = window[i]
        samples.append(
            SensorSample(
                t_sim=round(t_start + i * dt, 3),
                ax=round(float(row[0]), 4),
                ay=round(float(row[1]), 4),
                az=round(float(row[2]), 4),
                gx=round(float(row[3]), 2),
                gy=round(float(row[4]), 2),
                gz=round(float(row[5]), 2),
                speed_kmh=round(float(row[6]), 2),
            )
        )
    return samples


def extract_features(window: np.ndarray) -> np.ndarray:
    """
    Extract the fixed-length 27-feature vector from a (N, 7) sensor window.
    Columns: [ax, ay, az, gx, gy, gz, speed_kmh].
    """
    ax = window[:, 0]
    ay = window[:, 1]
    az = window[:, 2]
    gx = window[:, 3]
    gy = window[:, 4]
    gz = window[:, 5]
    spd = window[:, 6]

    accel_mag = np.sqrt(ax**2 + ay**2 + az**2)
    accel_dyn = np.sqrt(ax**2 + ay**2 + (az - 1.0) ** 2)
    gyro_mag = np.sqrt(gx**2 + gy**2 + gz**2)

    dt = 1.0 / SENSOR_SAMPLE_RATE_HZ
    jerk = np.abs(np.diff(accel_mag)) / dt
    jerk_max = float(np.max(jerk)) if len(jerk) > 0 else 0.0

    total_dyn_energy = float(np.sum(accel_dyn**2)) + 1e-6
    az_dyn_energy = float(np.sum((az - 1.0) ** 2))
    az_ratio = az_dyn_energy / total_dyn_energy

    spd_start = float(np.mean(spd[:5]))
    spd_end = float(np.mean(spd[-5:]))
    spd_drop = max(0.0, spd_start - spd_end)
    spd_drop_ratio = spd_drop / max(spd_start, 5.0)

    post_tilt = (
        abs(float(np.mean(az[-10:])) - 1.0)
        + abs(float(np.mean(ax[-10:])))
        + abs(float(np.mean(ay[-10:])))
    )

    feats = np.array(
        [
            float(np.max(accel_mag)),
            float(np.percentile(accel_mag, 95)),
            float(np.mean(accel_mag)),
            float(np.std(accel_mag)),
            float(np.max(accel_dyn)),
            total_dyn_energy,
            float(np.min(ax)),
            float(np.max(np.abs(ax))),
            float(np.max(np.abs(ay))),
            float(np.max(az)),
            float(np.min(az)),
            float(np.std(az)),
            az_ratio,
            jerk_max,
            float(np.sum(accel_dyn > 2.0)),
            float(np.max(gyro_mag)),
            float(np.mean(gyro_mag)),
            float(np.std(gyro_mag)),
            float(np.max(np.abs(gx))),
            float(np.max(np.abs(gy))),
            float(np.max(np.abs(gz))),
            spd_start,
            spd_end,
            spd_drop,
            spd_drop_ratio,
            float(np.min(spd)),
            post_tilt,
        ],
        dtype=np.float64,
    )
    return feats


def extract_features_dict(window: np.ndarray) -> Dict[str, float]:
    """Return extracted features as a named dictionary for inspection and UI display."""
    vec = extract_features(window)
    return {name: round(float(val), 4) for name, val in zip(FEATURE_NAMES, vec)}
