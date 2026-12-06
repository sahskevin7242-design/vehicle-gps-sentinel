"""Distance and point-in-region helpers. WGS84 sphere, no network."""

import math
from collections.abc import Sequence

EARTH_RADIUS_M = 6_371_000.0


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in meters between two WGS84 points."""
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lam = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lam / 2) ** 2
    )
    return 2 * EARTH_RADIUS_M * math.atan2(math.sqrt(a), math.sqrt(1 - a))


def point_in_polygon(
    lat: float,
    lon: float,
    vertices: Sequence[tuple[float, float]],
) -> bool:
    """Even-odd test. Vertices are (lat, lon). Points on an edge are undefined."""
    x = lon
    y = lat
    inside = False
    count = len(vertices)
    if count < 3:
        return False
    for i in range(count):
        lat_i, lon_i = vertices[i]
        lat_j, lon_j = vertices[(i + 1) % count]
        if (lat_i > y) != (lat_j > y):
            # Crosses the horizontal ray. Interpolate longitude at this latitude.
            x_cross = (lon_j - lon_i) * (y - lat_i) / (lat_j - lat_i) + lon_i
            if x < x_cross:
                inside = not inside
    return inside
