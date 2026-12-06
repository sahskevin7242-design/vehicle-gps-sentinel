"""GPX 1.1 track parser.

Reads trk/trkseg/trkpt only (waypoints and routes are ignored).

    lat, lon     Attributes on trkpt. Required.
    time         Child element. Required. ISO-8601.
    sat          Child element. Optional satellite count.
    trk/name     Used as vehicle_id when an extension does not set one.

Optional direct children of trkpt/extensions:

    speed_kmh    Kilometers per hour. Other speed spellings are ignored,
                 including Garmin TrackPointExtension values in meters per second.
    ignition     Same tokens as the CSV ignition column.
    vehicle_id   Overrides the track name for that point.

The default GPX namespace is accepted. Extension namespaces are matched on
the local element name.
"""

import xml.etree.ElementTree as ET
from pathlib import Path

from gps_sentinel.models import ParseError, TrackPoint
from gps_sentinel.parse_csv import parse_ignition, parse_timestamp


def parse_gpx(path: str | Path) -> list[TrackPoint]:
    """Read track points from a GPX file. Raises ParseError on invalid input."""
    source = Path(path)
    try:
        raw = source.read_text(encoding="utf-8-sig")
    except OSError as exc:
        raise ParseError(f"Could not read {source}: {exc}") from exc
    if not raw.strip():
        raise ParseError(f"{source} is empty")
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise ParseError(f"{source}: invalid XML ({exc})") from exc

    points: list[TrackPoint] = []
    point_index = 0
    for track in _children(root, "trk"):
        track_name = _child_text(track, "name") or "unspecified"
        for segment in _children(track, "trkseg"):
            for trkpt in _children(segment, "trkpt"):
                point_index += 1
                points.append(_parse_trkpt(trkpt, track_name, source, point_index))
    if not points:
        raise ParseError(f"{source} contains no trkpt elements")
    return points


def _parse_trkpt(trkpt: ET.Element, track_name: str, source: Path, index: int) -> TrackPoint:
    where = f"{source} trkpt {index}"
    lat = _attr_float(trkpt, "lat", where=where)
    lon = _attr_float(trkpt, "lon", where=where)
    if not -90 <= lat <= 90:
        raise ParseError(f"{where}: lat {lat} is outside -90..90")
    if not -180 <= lon <= 180:
        raise ParseError(f"{where}: lon {lon} is outside -180..180")

    time_text = _child_text(trkpt, "time")
    if not time_text:
        raise ParseError(f"{where}: missing time")
    timestamp = parse_timestamp(time_text, where=where)

    sat_text = _child_text(trkpt, "sat")
    satellites: int | None = None
    if sat_text:
        try:
            satellites = int(sat_text)
        except ValueError as exc:
            raise ParseError(f"{where}: sat must be an integer") from exc
        if satellites < 0:
            raise ParseError(f"{where}: sat cannot be negative")

    speed_kmh: float | None = None
    ignition: bool | None = None
    vehicle_id = track_name
    extensions = _child(trkpt, "extensions")
    if extensions is not None:
        speed_text = _child_text(extensions, "speed_kmh")
        if speed_text:
            try:
                speed_kmh = float(speed_text)
            except ValueError as exc:
                raise ParseError(f"{where}: speed_kmh is not a number") from exc
            if speed_kmh < 0:
                raise ParseError(f"{where}: speed_kmh cannot be negative")
        ignition_text = _child_text(extensions, "ignition")
        if ignition_text:
            ignition = parse_ignition(ignition_text, where=where)
        vehicle_text = _child_text(extensions, "vehicle_id")
        if vehicle_text:
            vehicle_id = vehicle_text

    return TrackPoint(
        timestamp=timestamp,
        lat=lat,
        lon=lon,
        speed_kmh=speed_kmh,
        ignition=ignition,
        satellites=satellites,
        vehicle_id=vehicle_id,
    )


def _local(tag: str) -> str:
    if "}" in tag:
        return tag.rsplit("}", 1)[1]
    return tag


def _children(element: ET.Element, name: str) -> list[ET.Element]:
    return [child for child in list(element) if _local(child.tag) == name]


def _child(element: ET.Element, name: str) -> ET.Element | None:
    matches = _children(element, name)
    return matches[0] if matches else None


def _child_text(element: ET.Element, name: str) -> str:
    child = _child(element, name)
    if child is None or child.text is None:
        return ""
    return child.text.strip()


def _attr_float(element: ET.Element, name: str, *, where: str) -> float:
    raw = element.get(name)
    if raw is None or not raw.strip():
        raise ParseError(f"{where}: missing {name}")
    try:
        return float(raw)
    except ValueError as exc:
        raise ParseError(f"{where}: {name} is not a number ({raw!r})") from exc
