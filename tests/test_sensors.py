"""Tests for 20 Hz physics-based sensor stream and feature extraction."""

import numpy as np
import pytest

from config import EVENT_CLASSES, WINDOW_SAMPLES
from app.sensors import (
    FEATURE_NAMES,
    extract_features,
    extract_features_dict,
    generate_event_window,
    window_to_samples,
)


def test_window_shape_and_samples():
    rng = np.random.default_rng(101)
    for cls in EVENT_CLASSES:
        win, meta = generate_event_window(cls, rng)
        assert win.shape == (WINDOW_SAMPLES, 7)
        assert not np.isnan(win).any()
        assert meta["vehicle_type"] in ("two_wheeler", "hatchback", "sedan", "suv", "truck")
        samples = window_to_samples(win)
        assert len(samples) == WINDOW_SAMPLES
        assert samples[0].t_sim == 0.0


def test_invalid_event_class_raises():
    rng = np.random.default_rng(1)
    with pytest.raises(ValueError):
        generate_event_window("UNKNOWN_CLASS", rng)


def test_feature_vector_dimensions_and_names():
    rng = np.random.default_rng(42)
    win, _ = generate_event_window("SEVERE", rng)
    vec = extract_features(win)
    fdict = extract_features_dict(win)
    assert len(vec) == len(FEATURE_NAMES)
    assert set(fdict.keys()) == set(FEATURE_NAMES)
    assert not np.isnan(vec).any()


def test_severe_vs_pothole_physics_separation():
    rng = np.random.default_rng(7)
    sev_drops, pot_drops = [], []
    sev_az_ratio, pot_az_ratio = [], []
    for _ in range(15):
        w_sev, _ = generate_event_window("SEVERE", rng, speed_kmh=75.0)
        w_pot, _ = generate_event_window("POTHOLE", rng, speed_kmh=75.0)
        f_sev = extract_features_dict(w_sev)
        f_pot = extract_features_dict(w_pot)
        sev_drops.append(f_sev["speed_drop"])
        pot_drops.append(f_pot["speed_drop"])
        sev_az_ratio.append(f_sev["az_ratio"])
        pot_az_ratio.append(f_pot["az_ratio"])

    assert np.mean(sev_drops) > 35.0
    assert np.mean(pot_drops) < 4.0
    assert np.mean(pot_az_ratio) > np.mean(sev_az_ratio)


def test_hard_braking_has_sustained_negative_ax_and_low_dyn_spike():
    rng = np.random.default_rng(9)
    w_brk, _ = generate_event_window("HARD_BRAKING", rng, speed_kmh=80.0)
    f = extract_features_dict(w_brk)
    assert f["ax_min"] < -0.6
    assert f["speed_drop"] > 12.0
    assert f["accel_dyn_max"] < 1.9


@pytest.mark.parametrize("vtype", ["two_wheeler", "hatchback", "sedan", "suv", "truck"])
def test_all_vehicle_types_generate_clean_windows(vtype):
    rng = np.random.default_rng(14)
    win, meta = generate_event_window("SEVERE", rng, vehicle_type=vtype)
    assert win.shape == (WINDOW_SAMPLES, 7)
    assert meta["vehicle_type"] == vtype
    assert not np.isnan(win).any()


@pytest.mark.parametrize("surface", ["smooth_asphalt", "rough_rural", "wet_gravel"])
def test_all_road_surfaces_supported(surface):
    rng = np.random.default_rng(21)
    win, meta = generate_event_window("NORMAL", rng, road_surface=surface)
    assert win.shape == (WINDOW_SAMPLES, 7)
    assert meta["road_surface"] == surface

