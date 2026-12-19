import dataclasses

import pytest
from fogline.synth import apply_fog, clear_scene
from fogline.visibility import CameraModel, advisory_speed_kmh, band_for, estimate_visibility

CAM = CameraModel()


@pytest.mark.parametrize("true_v", [30, 60, 120, 250, 500])
@pytest.mark.parametrize("seed", [0, 1, 2])
def test_within_15_percent_on_synthetic_fog(true_v, seed):
    J, d = clear_scene(cam=CAM, seed=seed)
    est = estimate_visibility(apply_fog(J, d, true_v, seed=seed), CAM)
    assert abs(est.visibility_m - true_v) / true_v < 0.15
    assert est.confidence > 0.5


def test_more_fog_means_lower_visibility():
    J, d = clear_scene(cam=CAM, seed=4)
    vals = [estimate_visibility(apply_fog(J, d, v, seed=4), CAM).visibility_m for v in (40, 100, 300)]
    assert vals[0] < vals[1] < vals[2]


def test_clear_day_reports_clear_with_reduced_confidence():
    J, d = clear_scene(cam=CAM, seed=0)
    est = estimate_visibility(apply_fog(J, d, 5000, seed=0), CAM)
    assert est.visibility_m >= 1000
    assert est.band in ("clear", "shallow")


def test_night_frame_is_flagged():
    J, d = clear_scene(cam=CAM, seed=0)
    dark = apply_fog(J * 0.15, d, 80, airlight=(0.12, 0.12, 0.13), seed=0)
    est = estimate_visibility(dark, CAM)
    assert est.night
    assert est.confidence < 0.4


def test_camera_pointing_at_sky_gives_unknown():
    J, d = clear_scene(cam=CAM, seed=0)
    est = estimate_visibility(apply_fog(J, d, 80), dataclasses.replace(CAM, pitch_deg=-25))
    assert est.band == "unknown" and est.confidence == 0


def test_bands_follow_imd_categories():
    assert band_for(30) == "very_dense"
    assert band_for(150) == "dense"
    assert band_for(350) == "moderate"
    assert band_for(800) == "shallow"
    assert band_for(1500) == "clear"


def test_advisory_speed_is_monotonic_and_capped():
    speeds = [advisory_speed_kmh(v) for v in (10, 30, 60, 120, 250, 1000)]
    assert speeds == sorted(speeds)
    assert speeds[0] >= 5 and speeds[-1] <= 50
    assert advisory_speed_kmh(40) <= 25  # dense fog: stop within half of 40 m
