"""Offline checks for vehicle GPS tracks.

The detectors are heuristics for files you already have: implausible jumps,
geofence crossings, movement while ignition is off, and speeding. They do not
connect to a tracker, a vehicle, or a network service.
"""

from gps_sentinel.analyze import analyze_file, analyze_points
from gps_sentinel.models import Alert, TrackPoint
from gps_sentinel.version import __version__

__all__ = [
    "Alert",
    "TrackPoint",
    "analyze_file",
    "analyze_points",
    "__version__",
]
