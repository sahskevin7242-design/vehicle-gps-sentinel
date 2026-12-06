"""Track samples and alerts."""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def format_timestamp(value: datetime) -> str:
    """UTC ISO-8601 with a Z suffix. A naive value is treated as UTC."""
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


@dataclass(frozen=True)
class TrackPoint:
    """One position sample.

    `ignition` is True when the track says the ignition is on, False when it
    says off, and None when the file does not say. Missing ignition is not
    treated as off.
    """

    timestamp: datetime
    lat: float
    lon: float
    speed_kmh: float | None = None
    ignition: bool | None = None
    satellites: int | None = None
    vehicle_id: str = "unspecified"


@dataclass(frozen=True)
class Alert:
    """One detector finding.

    `details` holds JSON-friendly values (numbers, strings, bools, None).
    """

    type: str
    severity: str
    vehicle_id: str
    timestamp: datetime
    lat: float
    lon: float
    message: str
    details: dict[str, Any] = field(default_factory=dict)


class ParseError(ValueError):
    """The track or geofence file could not be read."""
