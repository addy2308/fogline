"""Physically based synthetic fog for validating the visibility estimator.

We render a clear road scene with exact per-pixel depth from the same camera
model, then apply Koschmieder fog at a known beta. Because ground truth is
exact, the estimator's error can be measured, not guessed.

Can also fog a real clear photo, using ground-plane depth below the horizon
(approximate: assumes the lower image is flat road).
"""
from __future__ import annotations

import io
import math

import numpy as np
from PIL import Image

from .visibility import KOSCHMIEDER, CameraModel


def _hash_noise(a: np.ndarray, b: np.ndarray, seed: int) -> np.ndarray:
    v = np.sin(a * 12.9898 + b * 78.233 + seed * 37.719) * 43758.5453
    return v - np.floor(v)


def depth_map(h: int, w: int, cam: CameraModel):
    """Per-pixel slant depth to the ground plane, plus ground coords (X lateral, Z forward)."""
    f = (w / 2.0) / math.tan(math.radians(cam.hfov_deg) / 2.0)
    cy, cx = (h - 1) / 2.0, (w - 1) / 2.0
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    theta = math.radians(cam.pitch_deg) + np.arctan((yy - cy) / f)
    ground = theta > math.radians(0.15)
    with np.errstate(divide="ignore", invalid="ignore"):
        Z = np.where(ground, cam.height_m / np.tan(theta), np.inf)
        slant = np.where(ground, cam.height_m / np.sin(theta), np.inf)
        # lateral offset: pixel ray direction scaled to ground distance
        X = np.where(ground, (xx - cx) / f * slant, 0.0)
    return slant, X, Z, ground


def clear_scene(h: int = 240, w: int = 320, cam: CameraModel | None = None, seed: int = 0,
                with_trees: bool = True):
    """Return (J float32 HxWx3, depth HxW) for a rural Indian two-lane road."""
    cam = cam or CameraModel()
    rng = np.random.default_rng(seed)
    depth, X, Z, ground = depth_map(h, w, cam)
    J = np.zeros((h, w, 3), dtype=np.float64)

    # sky (above the horizon) - depth infinite, its colour is irrelevant once fogged
    J[~ground] = (0.55, 0.65, 0.8)

    Zf = np.where(ground, Z, 0.0)
    tex = _hash_noise(np.floor(X * 4), np.floor(Zf * 4), seed)
    road = ground & (np.abs(X) < 3.5)
    field = ground & ~road
    asphalt = 0.22 + 0.08 * tex
    J[road] = np.stack([asphalt[road]] * 3, axis=-1) * np.array([1.0, 1.0, 1.04])
    dash = road & (np.abs(X) < 0.08) & ((Zf % 9.0) < 3.0)
    J[dash] = (0.85, 0.85, 0.82)
    edge = road & (np.abs(np.abs(X) - 3.3) < 0.1)
    J[edge] = (0.8, 0.8, 0.78)
    crop = _hash_noise(np.floor(X * 1.5), np.floor(Zf * 1.5), seed + 1)
    J[field] = np.stack([0.18 + 0.1 * crop[field], 0.32 + 0.15 * crop[field], 0.12 + 0.05 * crop[field]], axis=-1)

    if with_trees:
        # roadside trees: vertical billboards at known depth (break the ground-plane assumption,
        # which is exactly what the robust fit has to survive)
        f = (w / 2.0) / math.tan(math.radians(cam.hfov_deg) / 2.0)
        cy, cx = (h - 1) / 2.0, (w - 1) / 2.0
        for _ in range(6):
            z = rng.uniform(8, 120)
            x = rng.choice([-1, 1]) * rng.uniform(5, 9)
            hgt = rng.uniform(4, 8)
            # project base and top
            ang_base = math.atan2(cam.height_m, z) - math.radians(cam.pitch_deg)
            ang_top = math.atan2(cam.height_m - hgt, z) - math.radians(cam.pitch_deg)
            yb = int(cy + f * math.tan(ang_base))
            yt = int(cy + f * math.tan(ang_top))
            xc = int(cx + f * x / z)
            half = max(1, int(f * 0.6 / z))
            y0, y1 = max(0, yt), min(h, yb)
            x0, x1 = max(0, xc - half), min(w, xc + half)
            if y1 > y0 and x1 > x0:
                J[y0:y1, x0:x1] = (0.12, 0.2, 0.08)
                depth[y0:y1, x0:x1] = math.hypot(z, x)

    return J.astype(np.float32), depth


def apply_fog(J: np.ndarray, depth: np.ndarray, visibility_m: float,
              airlight=(0.82, 0.83, 0.85), noise: float = 0.008, jpeg_quality: int | None = 80,
              seed: int = 0) -> bytes | np.ndarray:
    beta = KOSCHMIEDER / visibility_m
    t = np.exp(-beta * np.where(np.isfinite(depth), depth, 1e9))[..., None]
    A = np.array(airlight, dtype=np.float32)
    I = J * t + A * (1 - t)
    rng = np.random.default_rng(seed)
    I = np.clip(I + rng.normal(0, noise, I.shape), 0, 1)
    if jpeg_quality is None:
        return I.astype(np.float32)
    buf = io.BytesIO()
    Image.fromarray((I * 255).astype(np.uint8)).save(buf, format="JPEG", quality=jpeg_quality)
    return buf.getvalue()


def fog_real_photo(path: str, visibility_m: float, cam: CameraModel, **kw) -> bytes:
    img = Image.open(path).convert("RGB")
    h = round(img.height * 320 / img.width)
    img = img.resize((320, h))
    J = np.asarray(img, dtype=np.float32) / 255.0
    depth, *_ = depth_map(h, 320, cam)
    return apply_fog(J, depth, visibility_m, **kw)
