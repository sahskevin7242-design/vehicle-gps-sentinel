"""Heuristic detectors. Each one reads points you already have and returns alerts.

Points are grouped by vehicle_id and sorted by timestamp before a detector runs.
Sorting means an out-of-order file is reordered rather than reported as its own alert.
"""

from collections import defaultdict
from collections.abc import Sequence

from gps_sentinel.geo import haversine_m
from gps_sentinel.geofences import Geofence
from gps_sentinel.models import Alert, TrackPoint, format_timestamp

GPS_JUMP = "gps_jump"
GEOFENCE_ENTER = "geofence_enter"
GEOFENCE_EXIT = "geofence_exit"
IGNITION_OFF_MOVEMENT = "ignition_off_movement"
SPEEDING = "speeding"


def group_tracks(points: Sequence[TrackPoint]) -> dict[str, list[TrackPoint]]:
    grouped: dict[str, list[TrackPoint]] = defaultdict(list)
    for point in points:
        grouped[point.vehicle_id].append(point)
    for vehicle_id in grouped:
        grouped[vehicle_id].sort(key=lambda point: point.timestamp)
    return dict(grouped)


def detect_jumps(
    points: Sequence[TrackPoint],
    *,
    max_implied_kmh: float = 180.0,
    min_distance_m: float = 500.0,
) -> list[Alert]:
    """Flag a position change that is too fast to be ordinary road travel.

    A segment alerts when the great-circle distance is at least min_distance_m
    and the implied speed is above max_implied_kmh, or when the distance is
    that large and the time gap is zero or negative.

    Short GPS jitter stays under min_distance_m on purpose. Raise or lower the
    distance if your tracks are noisier or denser than the sample files.
    """
    _check_positive("max_implied_kmh", max_implied_kmh)
    _check_positive("min_distance_m", min_distance_m)
    alerts: list[Alert] = []
    for vehicle_id, track in group_tracks(points).items():
        for earlier, later in zip(track, track[1:]):
            distance_m = haversine_m(earlier.lat, earlier.lon, later.lat, later.lon)
            if distance_m < min_distance_m:
                continue
            elapsed_s = (later.timestamp - earlier.timestamp).total_seconds()
            implied = _implied_kmh(distance_m, elapsed_s)
            if elapsed_s > 0 and (implied is None or implied <= max_implied_kmh):
                continue
            if elapsed_s <= 0:
                message = (
                    f"Moved {distance_m:.0f} m with a non-positive time gap. "
                    "The samples are not a plausible ordered track."
                )
            else:
                message = (
                    f"Implied speed {implied:.0f} km/h over {distance_m:.0f} m "
                    f"in {elapsed_s:.0f} s exceeds {max_implied_kmh:.0f} km/h. "
                    "This can be a GPS glitch, a bad fix, or a broken timestamp."
                )
                if later.satellites is not None and later.satellites <= 4:
                    message += f" Satellite count at the later point was {later.satellites}."
            alerts.append(
                Alert(
                    type=GPS_JUMP,
                    severity="high",
                    vehicle_id=vehicle_id,
                    timestamp=later.timestamp,
                    lat=later.lat,
                    lon=later.lon,
                    message=message,
                    details={
                        "from_timestamp": format_timestamp(earlier.timestamp),
                        "to_timestamp": format_timestamp(later.timestamp),
                        "distance_m": round(distance_m, 1),
                        "elapsed_s": round(elapsed_s, 3),
                        "implied_speed_kmh": None if implied is None else round(implied, 1),
                        "threshold_kmh": max_implied_kmh,
                        "min_distance_m": min_distance_m,
                        "from_lat": earlier.lat,
                        "from_lon": earlier.lon,
                        "satellites": later.satellites,
                    },
                )
            )
    return alerts


def detect_geofence(
    points: Sequence[TrackPoint],
    geofences: Sequence[Geofence],
) -> list[Alert]:
    """Flag enter and exit transitions.

    The first sample for a vehicle only sets the inside/outside state. A vehicle
    that starts inside a fence does not produce an enter alert until it leaves
    and comes back. Fences are evaluated independently.
    """
    alerts: list[Alert] = []
    for vehicle_id, track in group_tracks(points).items():
        for fence in geofences:
            previous_inside: bool | None = None
            for point in track:
                inside = fence.contains(point.lat, point.lon)
                if previous_inside is None:
                    previous_inside = inside
                    continue
                if inside == previous_inside:
                    continue
                if inside:
                    alert_type = GEOFENCE_ENTER
                    severity = "info"
                    message = f"Entered geofence {fence.name} ({fence.id})."
                else:
                    alert_type = GEOFENCE_EXIT
                    severity = "medium"
                    message = f"Exited geofence {fence.name} ({fence.id})."
                alerts.append(
                    Alert(
                        type=alert_type,
                        severity=severity,
                        vehicle_id=vehicle_id,
                        timestamp=point.timestamp,
                        lat=point.lat,
                        lon=point.lon,
                        message=message,
                        details={
                            "geofence_id": fence.id,
                            "geofence_name": fence.name,
                            "geofence_type": fence.kind,
                            "transition": "enter" if inside else "exit",
                        },
                    )
                )
                previous_inside = inside
    return alerts


def detect_ignition_off_movement(
    points: Sequence[TrackPoint],
    *,
    min_distance_m: float = 150.0,
) -> list[Alert]:
    """Flag displacement while the file explicitly says ignition is off.

    The anchor is the first off sample of a continuous off run. One alert is
    emitted when distance from that anchor reaches min_distance_m. A later
    sample with ignition on, or with ignition omitted, ends the run.

    GPS drift, a vehicle on a ferry or transporter, and a wrong ignition flag
    can all look like this. The alert is a prompt to check, not a theft finding.
    """
    _check_positive("min_distance_m", min_distance_m)
    alerts: list[Alert] = []
    for vehicle_id, track in group_tracks(points).items():
        anchor: TrackPoint | None = None
        alerted = False
        for point in track:
            if point.ignition is not False:
                anchor = None
                alerted = False
                continue
            if anchor is None:
                anchor = point
                continue
            distance_m = haversine_m(anchor.lat, anchor.lon, point.lat, point.lon)
            if alerted or distance_m < min_distance_m:
                continue
            elapsed_s = (point.timestamp - anchor.timestamp).total_seconds()
            alerts.append(
                Alert(
                    type=IGNITION_OFF_MOVEMENT,
                    severity="high",
                    vehicle_id=vehicle_id,
                    timestamp=point.timestamp,
                    lat=point.lat,
                    lon=point.lon,
                    message=(
                        f"Moved {distance_m:.0f} m while ignition was off "
                        f"(threshold {min_distance_m:.0f} m). "
                        "Possible tow, theft, or GPS drift. This is not confirmation of theft."
                    ),
                    details={
                        "distance_m": round(distance_m, 1),
                        "threshold_m": min_distance_m,
                        "elapsed_s": round(elapsed_s, 3),
                        "anchor_timestamp": format_timestamp(anchor.timestamp),
                        "anchor_lat": anchor.lat,
                        "anchor_lon": anchor.lon,
                    },
                )
            )
            alerted = True
    return alerts


def detect_speeding(
    points: Sequence[TrackPoint],
    *,
    limit_kmh: float,
    min_distance_m: float = 100.0,
    max_credible_kmh: float = 180.0,
) -> list[Alert]:
    """Flag speed above limit_kmh.

    Reported speed_kmh is checked on each sample that has it. Implied speed is
    checked on a segment only when that sample did not already alert from the
    reported value, the segment is at least min_distance_m, and the implied
    speed is still at or under max_credible_kmh. Faster implied speeds are left
    to the jump detector so a teleport is not also called speeding.
    """
    _check_positive("limit_kmh", limit_kmh)
    _check_positive("min_distance_m", min_distance_m)
    _check_positive("max_credible_kmh", max_credible_kmh)
    alerts: list[Alert] = []
    for vehicle_id, track in group_tracks(points).items():
        for index, point in enumerate(track):
            implied = None
            distance_m = None
            elapsed_s = None
            if index > 0:
                earlier = track[index - 1]
                distance_m = haversine_m(earlier.lat, earlier.lon, point.lat, point.lon)
                elapsed_s = (point.timestamp - earlier.timestamp).total_seconds()
                implied = _implied_kmh(distance_m, elapsed_s)

            if point.speed_kmh is not None and point.speed_kmh > limit_kmh:
                extra = ""
                if point.speed_kmh > max_credible_kmh:
                    extra = " The reported value is above the jump threshold, so it may be bad data."
                alerts.append(
                    _speed_alert(
                        point,
                        vehicle_id,
                        message=(
                            f"Reported speed {point.speed_kmh:.0f} km/h exceeds "
                            f"limit {limit_kmh:.0f} km/h.{extra}"
                        ),
                        details={
                            "source": "reported",
                            "speed_kmh": round(point.speed_kmh, 1),
                            "limit_kmh": limit_kmh,
                            "implied_speed_kmh": None if implied is None else round(implied, 1),
                        },
                    )
                )
                continue

            if (
                implied is not None
                and distance_m is not None
                and elapsed_s is not None
                and distance_m >= min_distance_m
                and limit_kmh < implied <= max_credible_kmh
            ):
                alerts.append(
                    _speed_alert(
                        point,
                        vehicle_id,
                        message=(
                            f"Implied speed {implied:.0f} km/h over {distance_m:.0f} m "
                            f"exceeds limit {limit_kmh:.0f} km/h."
                        ),
                        details={
                            "source": "implied",
                            "speed_kmh": round(implied, 1),
                            "limit_kmh": limit_kmh,
                            "distance_m": round(distance_m, 1),
                            "elapsed_s": round(elapsed_s, 3),
                        },
                    )
                )
    return alerts


def _speed_alert(point: TrackPoint, vehicle_id: str, *, message: str, details: dict) -> Alert:
    return Alert(
        type=SPEEDING,
        severity="medium",
        vehicle_id=vehicle_id,
        timestamp=point.timestamp,
        lat=point.lat,
        lon=point.lon,
        message=message,
        details=details,
    )


def _implied_kmh(distance_m: float, elapsed_s: float) -> float | None:
    if elapsed_s <= 0:
        return None
    return (distance_m / 1000.0) / (elapsed_s / 3600.0)


def _check_positive(name: str, value: float) -> None:
    if value <= 0:
        raise ValueError(f"{name} must be greater than 0")
