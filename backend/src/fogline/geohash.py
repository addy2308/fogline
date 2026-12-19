"""Minimal geohash (no dependency). Precision 5 ~ 4.9 x 4.9 km, precision 6 ~ 1.2 x 0.6 km."""
from __future__ import annotations

_B32 = "0123456789bcdefghjkmnpqrstuvwxyz"
_DEC = {c: i for i, c in enumerate(_B32)}


def encode(lat: float, lon: float, precision: int = 6) -> str:
    lat_r, lon_r = [-90.0, 90.0], [-180.0, 180.0]
    out, bit, ch, even = [], 0, 0, True
    while len(out) < precision:
        rng, val = (lon_r, lon) if even else (lat_r, lat)
        mid = (rng[0] + rng[1]) / 2
        if val >= mid:
            ch = (ch << 1) | 1
            rng[0] = mid
        else:
            ch <<= 1
            rng[1] = mid
        even = not even
        bit += 1
        if bit == 5:
            out.append(_B32[ch])
            bit, ch = 0, 0
    return "".join(out)


def bounds(gh: str) -> tuple[float, float, float, float]:
    """(south, west, north, east)"""
    lat_r, lon_r = [-90.0, 90.0], [-180.0, 180.0]
    even = True
    for c in gh:
        v = _DEC[c]
        for i in range(4, -1, -1):
            rng = lon_r if even else lat_r
            mid = (rng[0] + rng[1]) / 2
            if (v >> i) & 1:
                rng[0] = mid
            else:
                rng[1] = mid
            even = not even
    return lat_r[0], lon_r[0], lat_r[1], lon_r[1]


def center(gh: str) -> tuple[float, float]:
    s, w, n, e = bounds(gh)
    return (s + n) / 2, (w + e) / 2


def cells_in_bbox(south: float, west: float, north: float, east: float, precision: int = 5,
                  limit: int = 400) -> list[str]:
    """All geohash cells of `precision` that intersect the box (capped at `limit`)."""
    s, w, n, e = bounds(encode(south, west, precision))
    dlat, dlon = n - s, e - w
    cells: list[str] = []
    lat = s + dlat / 2
    while lat < north + dlat / 2:
        lon = w + dlon / 2
        while lon < east + dlon / 2:
            cells.append(encode(min(lat, 89.999), min(lon, 179.999), precision))
            if len(cells) >= limit:
                return sorted(set(cells))
            lon += dlon
        lat += dlat
    return sorted(set(cells))
