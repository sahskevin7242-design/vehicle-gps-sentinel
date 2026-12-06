"""CSV track parser.

Canonical columns (header row required):

    timestamp   ISO-8601. A missing offset is read as UTC.
    lat         Decimal degrees, WGS84, -90 to 90.
    lon         Decimal degrees, WGS84, -180 to 180.
    speed_kmh   Optional kilometers per hour.
    ignition    Optional on/off, true/false, yes/no, or 1/0.
    satellites  Optional non-negative integer.
    vehicle_id  Optional label. Rows with no label use "unspecified".

Header matching is case-insensitive. Accepted aliases are in COLUMN_ALIASES.
Extra columns are ignored. Comma-separated only.
"""

import csv
import io
import math
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path

from gps_sentinel.models import ParseError, TrackPoint

COLUMN_ALIASES: dict[str, str] = {
    "timestamp": "timestamp",
    "time": "timestamp",
    "datetime": "timestamp",
    "lat": "lat",
    "latitude": "lat",
    "lon": "lon",
    "lng": "lon",
    "long": "lon",
    "longitude": "lon",
    "speed_kmh": "speed_kmh",
    "speed_kph": "speed_kmh",
    "speed": "speed_kmh",
    "ignition": "ignition",
    "ign": "ignition",
    "satellites": "satellites",
    "satellite_count": "satellites",
    "sats": "satellites",
    "sat": "satellites",
    "vehicle_id": "vehicle_id",
    "vehicle": "vehicle_id",
    "unit_id": "vehicle_id",
    "device_id": "vehicle_id",
}

_REQUIRED = ("timestamp", "lat", "lon")

_IGNITION_TRUE = {"1", "true", "t", "yes", "y", "on"}
_IGNITION_FALSE = {"0", "false", "f", "no", "n", "off"}


def parse_csv(path: str | Path) -> list[TrackPoint]:
    """Read a CSV track. Raises ParseError on a missing or invalid field."""
    source = Path(path)
    try:
        text = source.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ParseError(f"Could not read {source}: {exc}") from exc
    if not text.strip():
        raise ParseError(f"{source} is empty")

    reader = csv.DictReader(io.StringIO(text))
    if reader.fieldnames is None:
        raise ParseError(f"{source} has no header row")

    header_map = _map_headers(reader.fieldnames, source)
    points: list[TrackPoint] = []
    for row_number, row in enumerate(reader, start=2):
        if _row_is_blank(row):
            continue
        points.append(_parse_row(row, header_map, source, row_number))
    if not points:
        raise ParseError(f"{source} has a header but no track points")
    return points


def parse_timestamp(value: str, *, where: str) -> datetime:
    text = value.strip()
    if not text:
        raise ParseError(f"{where}: timestamp is empty")
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise ParseError(f"{where}: invalid timestamp {value!r}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _map_headers(fieldnames: list[str], source: Path) -> dict[str, str]:
    canonical_to_original: dict[str, str] = {}
    for original in fieldnames:
        if original is None:
            continue
        key = original.strip().lower()
        if not key:
            continue
        canonical = COLUMN_ALIASES.get(key)
        if canonical is None:
            continue
        if canonical in canonical_to_original:
            raise ParseError(
                f"{source}: columns {canonical_to_original[canonical]!r} and "
                f"{original!r} both map to {canonical}"
            )
        canonical_to_original[canonical] = original
    missing = [name for name in _REQUIRED if name not in canonical_to_original]
    if missing:
        raise ParseError(
            f"{source}: missing required column(s): {', '.join(missing)}. "
            "Expected timestamp, lat, and lon."
        )
    return canonical_to_original


def _row_is_blank(row: Mapping[str, str | None]) -> bool:
    return all(not (value or "").strip() for value in row.values())


def _cell(row: Mapping[str, str | None], header_map: Mapping[str, str], name: str) -> str:
    original = header_map.get(name)
    if original is None:
        return ""
    return (row.get(original) or "").strip()


def _parse_row(
    row: Mapping[str, str | None],
    header_map: Mapping[str, str],
    source: Path,
    row_number: int,
) -> TrackPoint:
    where = f"{source} row {row_number}"
    timestamp = parse_timestamp(_cell(row, header_map, "timestamp"), where=where)
    lat = _parse_float(_cell(row, header_map, "lat"), where=where, field="lat")
    lon = _parse_float(_cell(row, header_map, "lon"), where=where, field="lon")
    if not -90 <= lat <= 90:
        raise ParseError(f"{where}: lat {lat} is outside -90..90")
    if not -180 <= lon <= 180:
        raise ParseError(f"{where}: lon {lon} is outside -180..180")

    speed_text = _cell(row, header_map, "speed_kmh")
    speed = None if speed_text == "" else _parse_float(speed_text, where=where, field="speed_kmh")
    if speed is not None and speed < 0:
        raise ParseError(f"{where}: speed_kmh cannot be negative")

    ignition = parse_ignition(_cell(row, header_map, "ignition"), where=where)

    sat_text = _cell(row, header_map, "satellites")
    satellites: int | None
    if sat_text == "":
        satellites = None
    else:
        try:
            satellites = int(sat_text)
        except ValueError as exc:
            raise ParseError(f"{where}: satellites must be an integer") from exc
        if satellites < 0:
            raise ParseError(f"{where}: satellites cannot be negative")

    vehicle_id = _cell(row, header_map, "vehicle_id") or "unspecified"
    return TrackPoint(
        timestamp=timestamp,
        lat=lat,
        lon=lon,
        speed_kmh=speed,
        ignition=ignition,
        satellites=satellites,
        vehicle_id=vehicle_id,
    )


def _parse_float(value: str, *, where: str, field: str) -> float:
    try:
        number = float(value)
    except ValueError as exc:
        raise ParseError(f"{where}: {field} is not a number ({value!r})") from exc
    if not math.isfinite(number):
        raise ParseError(f"{where}: {field} must be a finite number")
    return number


def parse_ignition(value: str, *, where: str) -> bool | None:
    if value == "":
        return None
    token = value.lower()
    if token in _IGNITION_TRUE:
        return True
    if token in _IGNITION_FALSE:
        return False
    raise ParseError(
        f"{where}: ignition {value!r} is not on/off, true/false, yes/no, or 1/0"
    )
