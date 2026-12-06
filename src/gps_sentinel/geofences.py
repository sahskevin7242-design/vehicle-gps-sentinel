"""Geofence file loader.

JSON object with a geofences array. Each entry is a circle or a polygon:

    {
      "geofences": [
        {
          "id": "depot",
          "name": "Fictional depot",
          "type": "circle",
          "lat": 40.0,
          "lon": -75.0,
          "radius_m": 200
        },
        {
          "id": "zone",
          "name": "Zone",
          "type": "polygon",
          "vertices": [[40.0, -75.01], [40.0, -74.99], [40.01, -74.99]]
        }
      ]
    }

Polygon vertices are [lat, lon]. At least three vertices are required.
A point exactly on a polygon edge is not treated as a reliable inside/outside result.
"""

import json
from dataclasses import dataclass
from pathlib import Path

from gps_sentinel.geo import haversine_m, point_in_polygon
from gps_sentinel.models import ParseError


@dataclass(frozen=True)
class Geofence:
    id: str
    name: str
    kind: str
    lat: float | None = None
    lon: float | None = None
    radius_m: float | None = None
    vertices: tuple[tuple[float, float], ...] = ()

    def contains(self, lat: float, lon: float) -> bool:
        if self.kind == "circle":
            if self.lat is None or self.lon is None or self.radius_m is None:
                raise ValueError(f"circle geofence {self.id} is missing a center or radius")
            return haversine_m(self.lat, self.lon, lat, lon) <= self.radius_m
        return point_in_polygon(lat, lon, self.vertices)


def load_geofences(path: str | Path) -> list[Geofence]:
    """Load geofences from JSON. Raises ParseError when the file is invalid."""
    source = Path(path)
    try:
        raw = source.read_text(encoding="utf-8")
    except OSError as exc:
        raise ParseError(f"Could not read {source}: {exc}") from exc
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise ParseError(f"{source}: invalid JSON ({exc})") from exc
    if not isinstance(payload, dict) or "geofences" not in payload:
        raise ParseError(f"{source}: expected an object with a geofences array")
    entries = payload["geofences"]
    if not isinstance(entries, list) or not entries:
        raise ParseError(f"{source}: geofences must be a non-empty array")

    geofences: list[Geofence] = []
    for index, entry in enumerate(entries, start=1):
        geofences.append(_parse_entry(entry, source, index))
    return geofences


def _parse_entry(entry: object, source: Path, index: int) -> Geofence:
    where = f"{source} geofence {index}"
    if not isinstance(entry, dict):
        raise ParseError(f"{where}: expected an object")
    fence_id = _require_str(entry, "id", where)
    name = _require_str(entry, "name", where)
    kind = _require_str(entry, "type", where).lower()
    if kind == "circle":
        lat = _require_coord(entry, "lat", where, minimum=-90, maximum=90)
        lon = _require_coord(entry, "lon", where, minimum=-180, maximum=180)
        radius = _require_coord(entry, "radius_m", where, minimum=None, maximum=None)
        if radius <= 0:
            raise ParseError(f"{where}: radius_m must be greater than 0")
        return Geofence(id=fence_id, name=name, kind="circle", lat=lat, lon=lon, radius_m=radius)
    if kind == "polygon":
        vertices = _parse_vertices(entry.get("vertices"), where)
        return Geofence(id=fence_id, name=name, kind="polygon", vertices=vertices)
    raise ParseError(f"{where}: type must be circle or polygon")


def _require_str(entry: dict, key: str, where: str) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ParseError(f"{where}: {key} must be a non-empty string")
    return value.strip()


def _require_coord(
    entry: dict,
    key: str,
    where: str,
    *,
    minimum: float | None,
    maximum: float | None,
) -> float:
    value = entry.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ParseError(f"{where}: {key} must be a number")
    number = float(value)
    if minimum is not None and not minimum <= number <= maximum:
        raise ParseError(f"{where}: {key} {number} is out of range")
    return number


def _parse_vertices(value: object, where: str) -> tuple[tuple[float, float], ...]:
    if not isinstance(value, list) or len(value) < 3:
        raise ParseError(f"{where}: polygon vertices need at least 3 [lat, lon] pairs")
    vertices: list[tuple[float, float]] = []
    for pair_index, pair in enumerate(value, start=1):
        if not isinstance(pair, list) or len(pair) != 2:
            raise ParseError(f"{where}: vertex {pair_index} must be [lat, lon]")
        lat, lon = pair
        if isinstance(lat, bool) or isinstance(lon, bool):
            raise ParseError(f"{where}: vertex {pair_index} must be numeric")
        if not isinstance(lat, (int, float)) or not isinstance(lon, (int, float)):
            raise ParseError(f"{where}: vertex {pair_index} must be numeric")
        lat_f = float(lat)
        lon_f = float(lon)
        if not -90 <= lat_f <= 90 or not -180 <= lon_f <= 180:
            raise ParseError(f"{where}: vertex {pair_index} is out of range")
        vertices.append((lat_f, lon_f))
    return tuple(vertices)
