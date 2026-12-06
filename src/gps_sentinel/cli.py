"""Command-line entry point. Stdlib only. No API keys."""

import argparse
import json
import sys
from pathlib import Path

from gps_sentinel.analyze import AnalysisConfig, analyze_file
from gps_sentinel.models import ParseError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="gps-sentinel",
        description=(
            "Check a CSV or GPX vehicle track for implausible GPS jumps, "
            "geofence enter/exit, movement while ignition is off, and speeding. "
            "Reads local files only."
        ),
        epilog=(
            "CSV columns: timestamp, lat, lon are required. "
            "Optional: speed_kmh, ignition (on/off, true/false, 1/0), "
            "satellites, vehicle_id. Header aliases are documented in the README.\n"
            "GPX: trkpt lat/lon and time, optional sat, and extensions "
            "speed_kmh, ignition, and vehicle_id."
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("track", type=Path, help="Path to a .csv or .gpx track")
    parser.add_argument(
        "--geofence",
        type=Path,
        default=None,
        help="JSON file of circle and polygon geofences",
    )
    parser.add_argument(
        "--speed-limit",
        type=float,
        default=None,
        metavar="KMH",
        help="Speed limit in km/h. Speeding checks are skipped when omitted.",
    )
    parser.add_argument(
        "--jump-speed",
        type=float,
        default=180.0,
        metavar="KMH",
        help="Implied speed above this is a GPS jump (default: 180)",
    )
    parser.add_argument(
        "--jump-min-distance",
        type=float,
        default=500.0,
        metavar="M",
        help="Ignore shorter jumps, so small GPS jitter is not flagged (default: 500)",
    )
    parser.add_argument(
        "--tow-distance",
        type=float,
        default=150.0,
        metavar="M",
        help="Ignition-off displacement that raises an alert, in meters (default: 150)",
    )
    parser.add_argument(
        "--speeding-min-distance",
        type=float,
        default=100.0,
        metavar="M",
        help="Shortest segment that can count as implied speeding, in meters (default: 100)",
    )
    parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="Report format (default: text)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=None,
        help="Write the report to this path instead of stdout",
    )
    parser.add_argument(
        "--fail-on-alert",
        action="store_true",
        help="Exit with status 1 when the report contains any alert",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    config = AnalysisConfig(
        speed_limit_kmh=args.speed_limit,
        jump_max_kmh=args.jump_speed,
        jump_min_distance_m=args.jump_min_distance,
        tow_min_distance_m=args.tow_distance,
        speeding_min_distance_m=args.speeding_min_distance,
    )
    try:
        report = analyze_file(args.track, geofence_path=args.geofence, config=config)
    except ParseError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    payload = json.dumps(report.to_dict(), indent=2) if args.format == "json" else report.to_text()
    if args.output is None:
        sys.stdout.write(payload)
    else:
        try:
            args.output.write_text(payload, encoding="utf-8")
        except OSError as exc:
            print(f"error: could not write {args.output}: {exc}", file=sys.stderr)
            return 2
    if args.fail_on_alert and report.alert_count:
        return 1
    return 0
