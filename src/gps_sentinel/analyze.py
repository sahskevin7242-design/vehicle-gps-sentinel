"""Run the detectors and build a text or JSON report."""

from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from gps_sentinel.version import __version__
from gps_sentinel.detectors import (
    detect_geofence,
    detect_ignition_off_movement,
    detect_jumps,
    detect_speeding,
)
from gps_sentinel.geofences import Geofence, load_geofences
from gps_sentinel.models import Alert, ParseError, TrackPoint, format_timestamp
from gps_sentinel.parse_csv import parse_csv
from gps_sentinel.parse_gpx import parse_gpx


@dataclass(frozen=True)
class AnalysisConfig:
    """Thresholds. Defaults match the sample fixtures and the README."""

    speed_limit_kmh: float | None = None
    jump_max_kmh: float = 180.0
    jump_min_distance_m: float = 500.0
    tow_min_distance_m: float = 150.0
    speeding_min_distance_m: float = 100.0


@dataclass
class Report:
    points: int
    vehicles: list[str]
    alerts: list[Alert]
    notes: list[str] = field(default_factory=list)
    source: str | None = None

    @property
    def alert_count(self) -> int:
        return len(self.alerts)

    def to_dict(self) -> dict:
        counts = Counter(alert.type for alert in self.alerts)
        return {
            "tool": "gps-sentinel",
            "version": __version__,
            "source": self.source,
            "points": self.points,
            "vehicles": self.vehicles,
            "alert_count": self.alert_count,
            "alerts_by_type": dict(sorted(counts.items())),
            "notes": list(self.notes),
            "alerts": [_alert_dict(alert) for alert in self.alerts],
        }

    def to_text(self) -> str:
        lines = [
            f"gps-sentinel {__version__}",
            f"Source: {self.source or '(points in memory)'}",
            f"Points: {self.points}",
            f"Vehicles: {', '.join(self.vehicles) if self.vehicles else '(none)'}",
            f"Alerts: {self.alert_count}",
        ]
        for note in self.notes:
            lines.append(f"Note: {note}")
        if not self.alerts:
            lines.append("No alerts.")
            return "\n".join(lines) + "\n"
        lines.append("")
        for alert in self.alerts:
            stamp = format_timestamp(alert.timestamp)
            lines.append(
                f"[{alert.severity.upper()}] {alert.type}  {alert.vehicle_id}  {stamp}"
            )
            lines.append(f"  {alert.message}")
            lines.append(f"  position: {alert.lat:.5f}, {alert.lon:.5f}")
            lines.append("")
        return "\n".join(lines).rstrip() + "\n"


def load_track(path: str | Path) -> list[TrackPoint]:
    """Load a .csv or .gpx track."""
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix == ".csv":
        return parse_csv(source)
    if suffix == ".gpx":
        return parse_gpx(source)
    raise ParseError(f"Unsupported file type {suffix or '(none)'}. Use .csv or .gpx.")


def analyze_points(
    points: list[TrackPoint],
    *,
    geofences: list[Geofence] | None = None,
    config: AnalysisConfig | None = None,
    source: str | None = None,
) -> Report:
    """Run every configured detector and return one report."""
    settings = config or AnalysisConfig()
    notes: list[str] = []
    alerts: list[Alert] = []
    alerts.extend(
        detect_jumps(
            points,
            max_implied_kmh=settings.jump_max_kmh,
            min_distance_m=settings.jump_min_distance_m,
        )
    )
    if geofences is None:
        notes.append("Geofence checks skipped because no geofence file was given.")
    else:
        alerts.extend(detect_geofence(points, geofences))
    alerts.extend(
        detect_ignition_off_movement(points, min_distance_m=settings.tow_min_distance_m)
    )
    if settings.speed_limit_kmh is None:
        notes.append("Speeding checks skipped because no speed limit was set.")
    else:
        if settings.jump_max_kmh <= settings.speed_limit_kmh:
            notes.append(
                "Implied speeding is inactive because the jump threshold is not above "
                "the speed limit. Reported speeds are still checked."
            )
        alerts.extend(
            detect_speeding(
                points,
                limit_kmh=settings.speed_limit_kmh,
                min_distance_m=settings.speeding_min_distance_m,
                max_credible_kmh=settings.jump_max_kmh,
            )
        )
    alerts.sort(key=lambda alert: (alert.timestamp, alert.type, alert.vehicle_id))
    vehicles = sorted({point.vehicle_id for point in points})
    return Report(
        points=len(points),
        vehicles=vehicles,
        alerts=alerts,
        notes=notes,
        source=source,
    )


def analyze_file(
    path: str | Path,
    *,
    geofence_path: str | Path | None = None,
    config: AnalysisConfig | None = None,
) -> Report:
    """Load a track (and optional geofence file) and analyze it."""
    source = Path(path)
    points = load_track(source)
    geofences = None if geofence_path is None else load_geofences(geofence_path)
    return analyze_points(points, geofences=geofences, config=config, source=str(source))


def _alert_dict(alert: Alert) -> dict:
    return {
        "type": alert.type,
        "severity": alert.severity,
        "vehicle_id": alert.vehicle_id,
        "timestamp": format_timestamp(alert.timestamp),
        "lat": alert.lat,
        "lon": alert.lon,
        "message": alert.message,
        "details": alert.details,
    }
