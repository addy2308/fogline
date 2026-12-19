"""Single-frame meteorological visibility estimation for a road-facing camera.

Physics
-------
Koschmieder's atmospheric scattering model:

    I(x) = J(x) * t(x) + A * (1 - t(x)),     t(x) = exp(-beta * d(x))

and meteorological visibility (5% contrast threshold):

    V = ln(50) / beta  ~=  3.912 / beta     (2% contrast threshold, WMO)

Pipeline
--------
1. Downscale the frame and estimate the airlight A from the brightest pixels of
   the dark channel (He, Sun & Tang, 2009).
2. Transmission  t~ = 1 - darkchannel(I / A).
3. Depth from ground-plane geometry. For a camera at height h, pitched down by
   `pitch`, with focal length f (pixels), the ray through image row y meets the
   road at slant distance  d(y) = h / sin(pitch + atan((y - cy) / f)).
   The phone supplies pitch (DeviceOrientation API) and the driver sets h once.
4. Robust weighted line fit of  -ln t~  against d over the road region.

Why fit a slope with a free intercept? The dark-channel prior assumes the
haze-free scene has a dark channel of ~0, which is false for grey asphalt.
If the road's normalised dark channel is a constant j, then
t~ = t * (1 - j)  =>  -ln t~ = beta * d - ln(1 - j). The road albedo only
moves the intercept, so the slope is still beta. We report j as a diagnostic.
"""
from __future__ import annotations

import io
import math
from dataclasses import asdict, dataclass

import numpy as np
from PIL import Image

KOSCHMIEDER = 3.912  # WMO convention, 2% contrast threshold
MAX_VISIBILITY_M = 2000.0
WORK_WIDTH = 320


@dataclass
class CameraModel:
    height_m: float = 1.4      # phone height above the road
    hfov_deg: float = 65.0     # horizontal field of view of the phone's main camera
    pitch_deg: float = 5.0     # positive = tilted down towards the road


@dataclass
class VisibilityEstimate:
    visibility_m: float
    beta_per_m: float
    confidence: float
    band: str
    rows_used: int
    depth_range_m: tuple[float, float]
    r2: float
    airlight: tuple[float, float, float]
    road_albedo: float
    night: bool
    notes: list[str]

    def to_dict(self) -> dict:
        d = asdict(self)
        d["depth_range_m"] = list(self.depth_range_m)
        d["airlight"] = list(self.airlight)
        return d


# IMD fog categories (visibility in metres)
BANDS = [
    (50, "very_dense"),
    (200, "dense"),
    (500, "moderate"),
    (1000, "shallow"),
    (math.inf, "clear"),
]


def band_for(visibility_m: float) -> str:
    for limit, name in BANDS:
        if visibility_m < limit:
            return name
    return "clear"


def advisory_speed_kmh(visibility_m: float, cap_kmh: float = 50.0) -> int:
    """Highest speed at which a rider can stop within HALF the visible distance.

    Half, because the obstacle may be moving towards you. Reaction time 2.5 s
    (fog slows perception) and wet-road friction mu = 0.5.
        v * t_r + v^2 / (2 * mu * g) = V / 2
    Rounded down to a multiple of 5 km/h, minimum 5.
    """
    t_r, mu, g = 2.5, 0.5, 9.81
    a = 1.0 / (2 * mu * g)
    c = -visibility_m / 2.0
    v = (-t_r + math.sqrt(t_r * t_r - 4 * a * c)) / (2 * a)  # m/s
    kmh = min(v * 3.6, cap_kmh)
    return max(5, int(kmh // 5) * 5)


def _min_filter(img: np.ndarray, k: int) -> np.ndarray:
    """Exact square minimum filter (separable) with edge padding, numpy only."""
    r = k // 2
    p = np.pad(img, r, mode="edge")
    rows = np.lib.stride_tricks.sliding_window_view(p, k, axis=0).min(axis=-1)
    return np.lib.stride_tricks.sliding_window_view(rows, k, axis=1).min(axis=-1)


def load_image(data: bytes | np.ndarray | Image.Image) -> np.ndarray:
    """Return float32 RGB in [0,1], resized to WORK_WIDTH wide."""
    if isinstance(data, np.ndarray):
        arr = data
        if arr.dtype != np.float32:
            arr = arr.astype(np.float32) / (255.0 if arr.max() > 1.5 else 1.0)
        img = Image.fromarray((np.clip(arr, 0, 1) * 255).astype(np.uint8))
    elif isinstance(data, Image.Image):
        img = data
    else:
        img = Image.open(io.BytesIO(data))
    img = img.convert("RGB")
    if img.width != WORK_WIDTH:
        h = round(img.height * WORK_WIDTH / img.width)
        img = img.resize((WORK_WIDTH, h), Image.BILINEAR)
    return np.asarray(img, dtype=np.float32) / 255.0


def row_depths(height_px: int, width_px: int, cam: CameraModel) -> np.ndarray:
    """Slant distance (m) to the road for every image row; nan at/above the horizon."""
    f = (width_px / 2.0) / math.tan(math.radians(cam.hfov_deg) / 2.0)
    cy = (height_px - 1) / 2.0
    y = np.arange(height_px, dtype=np.float64)
    theta = math.radians(cam.pitch_deg) + np.arctan((y - cy) / f)
    d = np.full(height_px, np.nan)
    ok = theta > math.radians(0.15)
    d[ok] = cam.height_m / np.sin(theta[ok])
    return d


def _road_mask(h: int, w: int, depths: np.ndarray, cam: CameraModel, lane_half_m: float = 2.0) -> np.ndarray:
    """Pixels on the road directly ahead: |lateral offset| < lane_half_m at each row's depth.

    Using real geometry (not a fixed trapezoid) matters: far rows are only a few
    pixels wide, and letting roadside fields into them biases visibility upward.
    """
    mask = np.zeros((h, w), dtype=bool)
    f = (w / 2.0) / math.tan(math.radians(cam.hfov_deg) / 2.0)
    cx = (w - 1) / 2.0
    for y in np.where(~np.isnan(depths))[0]:
        half = max(2.0, f * lane_half_m / depths[y])
        mask[y, int(max(0, round(cx - half))): int(min(w, round(cx + half) + 1))] = True
    return mask


def _weighted_fit(x, y, w):
    W = w.sum()
    xm, ym = (w * x).sum() / W, (w * y).sum() / W
    sxx = (w * (x - xm) ** 2).sum()
    if sxx <= 0:
        return 0.0, ym, 0.0
    slope = (w * (x - xm) * (y - ym)).sum() / sxx
    intercept = ym - slope * xm
    ss_res = (w * (y - (slope * x + intercept)) ** 2).sum()
    ss_tot = (w * (y - ym) ** 2).sum()
    r2 = 1 - ss_res / ss_tot if ss_tot > 0 else 0.0
    return float(slope), float(intercept), float(r2)


def estimate_visibility(image, cam: CameraModel | None = None, patch: int = 1) -> VisibilityEstimate:
    cam = cam or CameraModel()
    notes: list[str] = []
    I = load_image(image)
    h, w, _ = I.shape

    # 1. airlight from the brightest 0.1% of the dark channel
    dark = _min_filter(I.min(axis=2), 7)
    n = max(1, int(dark.size * 0.001))
    idx = np.argpartition(dark.ravel(), -n)[-n:]
    A = I.reshape(-1, 3)[idx].mean(axis=0)
    A = np.maximum(A, 0.05)
    night = bool(A.mean() < 0.25)
    if night:
        notes.append("Low airlight: likely night or headlight glare; estimate unreliable.")

    # 2. transmission. Per-pixel (patch=1): a spatial min-filter would borrow
    # nearer, clearer pixels from the rows below and bias depth. The per-row
    # median over the lane does the noise suppression instead.
    t = 1.0 - _min_filter((I / A).min(axis=2), patch) if patch > 1 else 1.0 - (I / A).min(axis=2)
    t = np.clip(t, 1e-3, 1.0)

    # 3. geometry
    depths = row_depths(h, w, cam)
    mask = _road_mask(h, w, depths, cam)

    ys, ts, ds = [], [], []
    for y in range(h):
        if np.isnan(depths[y]) or depths[y] > 600:
            continue
        vals = t[y][mask[y]]
        if vals.size < 4:
            continue
        tv = float(np.median(vals))
        if 0.03 < tv < 0.985:
            ys.append(y)
            ts.append(tv)
            ds.append(depths[y])

    ts_a, ds_a = np.array(ts), np.array(ds)
    if ts_a.size < 8 or (ds_a.max() - ds_a.min()) < 4.0:
        notes.append("Too little usable road in frame; check camera pitch.")
        return VisibilityEstimate(
            visibility_m=float("nan"), beta_per_m=float("nan"), confidence=0.0,
            band="unknown", rows_used=int(ts_a.size),
            depth_range_m=(float(ds_a.min()) if ds_a.size else 0.0, float(ds_a.max()) if ds_a.size else 0.0),
            r2=0.0, airlight=tuple(map(float, A)), road_albedo=float("nan"), night=night, notes=notes,
        )

    yv = -np.log(ts_a)
    wv = ts_a ** 2  # var(-ln t) ~ var(t)/t^2

    # 4. robust fit: fit, drop residual outliers (cars, poles), refit
    slope, icpt, r2 = _weighted_fit(ds_a, yv, wv)
    rows_used = int(ts_a.size)
    for _ in range(2):
        res = yv - (slope * ds_a + icpt)
        mad = np.median(np.abs(res - np.median(res))) * 1.4826 + 1e-6
        keep = np.abs(res) < 3.0 * mad
        if keep.sum() < 8:
            break
        slope, icpt, r2 = _weighted_fit(ds_a[keep], yv[keep], wv[keep])
        rows_used = int(keep.sum())

    beta = max(slope, 1e-6)
    vis = min(KOSCHMIEDER / beta, MAX_VISIBILITY_M)
    albedo = float(1 - math.exp(-icpt)) if icpt > 0 else 0.0

    # confidence: fit quality x amount of evidence x lighting x range sanity
    span = float(ds_a.max() - ds_a.min())
    conf = max(0.0, r2) * min(1.0, rows_used / 40.0) * min(1.0, span / 20.0)
    if night:
        conf *= 0.3
    if vis > 1000:
        conf *= 0.6
        notes.append("Light haze: slope is small relative to scene noise; treat as '>1 km'.")
    if slope <= 0:
        conf *= 0.2
        notes.append("No attenuation with distance detected.")

    return VisibilityEstimate(
        visibility_m=round(float(vis), 1),
        beta_per_m=float(beta),
        confidence=round(float(conf), 3),
        band=band_for(vis),
        rows_used=rows_used,
        depth_range_m=(round(float(ds_a.min()), 2), round(float(ds_a.max()), 2)),
        r2=round(float(r2), 4),
        airlight=tuple(round(float(a), 4) for a in A),
        road_albedo=round(albedo, 4),
        night=night,
        notes=notes,
    )
