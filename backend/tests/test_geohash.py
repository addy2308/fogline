from fogline import geohash


def test_known_value():
    assert geohash.encode(57.64911, 10.40744, 11) == "u4pruydqqvj"


def test_roundtrip_center_inside_bounds():
    gh = geohash.encode(28.4560, 77.5260, 6)
    s, w, n, e = geohash.bounds(gh)
    lat, lon = geohash.center(gh)
    assert s <= 28.4560 <= n and w <= 77.5260 <= e
    assert geohash.encode(lat, lon, 6) == gh


def test_bbox_cover_contains_corners():
    cells = geohash.cells_in_bbox(28.40, 77.45, 28.52, 77.60, 5)
    for lat, lon in [(28.40, 77.45), (28.52, 77.60), (28.46, 77.52)]:
        assert geohash.encode(lat, lon, 5) in cells
