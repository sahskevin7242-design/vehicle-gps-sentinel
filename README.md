# gps-sentinel

gps-sentinel is a small offline checker for vehicle GPS tracks you already have. It reads a CSV or GPX file and reports four kinds of heuristic alerts:

- implausible position jumps
- geofence enter and exit
- movement while ignition is recorded as off
- speeding against a limit you supply

Version 0.1.0 is a local command-line tool and Python library. It uses the Python standard library only. It does not call a network service, and it does not need an API key. The repository ships synthetic demo tracks only. There is no hosted product, no account system, and no claim of a fleet deployment.

Alerts are clues for a person to review. They are not proof of theft, a bad device, or a traffic violation.

## Requirements

Python 3.10 or newer. No third-party packages are required to run the checks or the tests.

## Run the demo

From a clone of this repository:

```bash
PYTHONPATH=src python3 -m gps_sentinel fixtures/demo_track.csv \
  --geofence fixtures/depot.json \
  --speed-limit 80
```

The same story is in `fixtures/demo_track.gpx`. JSON goes to stdout with `--format json`, or to a file with `--output report.json`.

`fixtures/demo_track.csv` is a fictional 11-point track for vehicle `DEMO-001` around a circle called "Fictional depot" (200 m radius at 40 N, 75 W). The coordinates are arbitrary synthetic points, not a recorded trip. With the defaults and an 80 km/h limit, the report is:

```text
gps-sentinel 0.1.0
Source: fixtures/demo_track.csv
Points: 11
Vehicles: DEMO-001
Alerts: 5

[MEDIUM] geofence_exit  DEMO-001  2026-06-01T14:02:00Z
  Exited geofence Fictional depot (depot).
  position: 40.00315, -75.00000

[MEDIUM] speeding  DEMO-001  2026-06-01T14:04:00Z
  Reported speed 110 km/h exceeds limit 80 km/h.
  position: 40.02338, -75.00000

[HIGH] gps_jump  DEMO-001  2026-06-01T14:04:05Z
  Implied speed 5760 km/h over 8000 m in 5 s exceeds 180 km/h. This can be a GPS glitch, a bad fix, or a broken timestamp. Satellite count at the later point was 3.
  position: 40.09533, -75.00000

[HIGH] ignition_off_movement  DEMO-001  2026-06-01T14:07:05Z
  Moved 400 m while ignition was off (threshold 150 m). Possible tow, theft, or GPS drift. This is not confirmation of theft.
  position: 40.09533, -74.99530

[INFO] geofence_enter  DEMO-001  2026-06-01T14:22:05Z
  Entered geofence Fictional depot (depot).
  position: 40.00000, -75.00000
```

`fixtures/clean_track.csv` is a slow trip that stays inside the same depot. It produces no alerts when you pass the same geofence and speed limit.

Exit status is `0` when the report is written, including when it contains alerts. `--fail-on-alert` uses status `1` when there is at least one alert. Unreadable input or an invalid threshold uses status `2`.

## Tests

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

The suite builds bad files in a temporary directory and reads the synthetic fixtures. It checks each detector, both parsers, the geofence file, and the `python -m gps_sentinel` entry point. GitHub Actions runs the same command on Python 3.12.

## Optional install

The `PYTHONPATH` command above is enough. To put a `gps-sentinel` command on your `PATH`:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
gps-sentinel fixtures/demo_track.csv --geofence fixtures/depot.json --speed-limit 80
```

## CSV columns

A header row is required. Names are case-insensitive. The separator is a comma. Extra columns are ignored. A timestamp with no timezone is read as UTC.

| Canonical column | Required | Meaning | Accepted headers |
| --- | --- | --- | --- |
| `timestamp` | yes | ISO-8601 time. `Z`, a numeric offset, or a naive value (treated as UTC). `2026-06-01 14:00:00` is accepted. | `timestamp`, `time`, `datetime` |
| `lat` | yes | WGS84 latitude in decimal degrees, -90 to 90. | `lat`, `latitude` |
| `lon` | yes | WGS84 longitude in decimal degrees, -180 to 180. | `lon`, `lng`, `long`, `longitude` |
| `speed_kmh` | no | Reported speed in kilometers per hour. Blank means unknown. Negative values are rejected. | `speed_kmh`, `speed_kph`, `speed` |
| `ignition` | no | `on`/`off`, `true`/`false`, `yes`/`no`, or `1`/`0` (any case). Blank means unknown, which is not treated as off. | `ignition`, `ign` |
| `satellites` | no | Non-negative integer satellite count. | `satellites`, `satellite_count`, `sats`, `sat` |
| `vehicle_id` | no | Label used to keep tracks separate. Blank becomes `unspecified`. | `vehicle_id`, `vehicle`, `unit_id`, `device_id` |

Example header, matching `fixtures/demo_track.csv`:

```csv
timestamp,lat,lon,speed_kmh,ignition,satellites,vehicle_id
2026-06-01T14:00:00Z,40.0000000,-75.0000000,0,on,12,DEMO-001
```

`fixtures/alias_track.csv` uses the alternate headers (`Time`, `Latitude`, `Longitude`, `Speed`, `Ign`, `Sat`, `Vehicle`).

## GPX

Track points (`trk/trkseg/trkpt`) are read. Waypoints and routes are ignored. The default GPX namespace is accepted, and so is a file with no namespace.

| Field | Where it is read |
| --- | --- |
| Latitude and longitude | `lat` and `lon` attributes. Required. |
| Time | `time` child. Required. Same timestamp rules as CSV. |
| Satellite count | `sat` child. Optional. |
| Vehicle id | `extensions/vehicle_id` if present, otherwise the parent `trk/name`, otherwise `unspecified`. |
| Speed | `extensions/speed_kmh`, in kilometers per hour. Optional. |
| Ignition | `extensions/ignition`, same tokens as CSV. Optional. |

Garmin TrackPointExtension speeds are in meters per second under a different element name. This version does not convert those. If your export only has that speed, the speeding check can still use the distance and time between points.

## Geofence file

Pass `--geofence` with a JSON object. Without that flag, geofence checks are skipped and the report says so. The `geofences` array must contain at least one circle or polygon.

```json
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
      "id": "yard",
      "name": "Fictional yard outline",
      "type": "polygon",
      "vertices": [[39.99, -75.01], [39.99, -74.99], [40.01, -74.99], [40.01, -75.01]]
    }
  ]
}
```

Polygon vertices are `[lat, lon]`. Three or more are required. `fixtures/depot.json` is the circle used by the demo. `fixtures/polygon_zone.json` is the square used by the tests.

The first sample for each vehicle only records whether it is inside or outside. A vehicle that starts inside a fence does not raise an enter alert until it leaves and comes back. Each fence is tracked on its own.

## What each alert means

Points are grouped by `vehicle_id` and sorted by time before any detector runs.

| Type | Severity | When it fires | How to read it |
| --- | --- | --- | --- |
| `gps_jump` | high | Great-circle distance is at least `--jump-min-distance` (default 500 m) and implied speed is above `--jump-speed` (default 180 km/h), or the distance is that large and the time gap is zero or negative. | The samples are hard to explain as ordinary road travel. Causes include a bad fix, a skipped upload, or a broken clock. A low satellite count is mentioned when the later point has 4 or fewer satellites. It is context, not a separate verdict. |
| `geofence_exit` | medium | The previous sample was inside a fence and this one is outside. | The track crossed a boundary you defined. |
| `geofence_enter` | info | The previous sample was outside and this one is inside. | Same boundary, the other direction. Entering a depot is often expected. |
| `ignition_off_movement` | high | A continuous run of samples with ignition explicitly off moves at least `--tow-distance` meters (default 150 m) from the first off sample. One alert per off run. | Possible tow, theft, a vehicle loaded onto a transporter, or GPS drift. The message says this is not confirmation of theft. Unknown ignition ends the run and does not count as off. |
| `speeding` | medium | Reported `speed_kmh` is strictly above `--speed-limit`, or the reported value does not exceed the limit (or is missing) and the implied speed does. Implied speeding also requires a segment of at least `--speeding-min-distance` meters (default 100 m) and an implied speed at or below the jump threshold. | The limit is the one you passed. There is no map of posted speed limits. A segment faster than the jump threshold is reported only as `gps_jump`, so a teleport is not also called speeding. |

Speeding checks are skipped, with a note in the report, when `--speed-limit` is omitted.

## Command

```bash
PYTHONPATH=src python3 -m gps_sentinel TRACK.csv \
  --geofence fences.json \
  --speed-limit 80 \
  --jump-speed 180 \
  --jump-min-distance 500 \
  --tow-distance 150 \
  --speeding-min-distance 100 \
  --format text \
  --output report.txt \
  --fail-on-alert
```

`--help` prints the same flags.

## Python API

```python
from gps_sentinel import analyze_file
from gps_sentinel.analyze import AnalysisConfig

report = analyze_file(
    "fixtures/demo_track.csv",
    geofence_path="fixtures/depot.json",
    config=AnalysisConfig(speed_limit_kmh=80),
)
print(report.to_text())
report.to_dict()  # JSON-ready structure
```

`analyze_points` runs the same checks on `TrackPoint` values you already parsed.

## Limitations

- The tool only reads files you give it. It does not connect to a tracker, a vehicle, a SIM, or a map service.
- Thresholds are fixed numbers, not a road model. Tunnels, cold starts, ferries, and multipath can look like jumps. Parked drift can look like ignition-off movement when it exceeds the distance you set. Moves shorter than the jump floor (500 m by default) are ignored, including real glitches under that distance.
- Samples are sorted per vehicle before the checks. An out-of-order file is reordered rather than reported as its own alert.
- A long gap is a jump only when the implied speed is still above the jump threshold. A vehicle that appears hundreds of kilometers away after many hours can look like normal travel.
- Polygon membership is an even-odd test in raw latitude and longitude. Use it for small fences. It is unreliable on an edge, across the antimeridian, and near the poles. Circle membership uses a spherical great-circle distance (Earth radius 6,371 km).
- There is no map matching, no posted-speed database, and no device authentication.
- GPX speed is taken only from an extension element named `speed_kmh`.
- Tracks can be sensitive location history. The program keeps them on the machine where you run it and does not upload them.
- The files under `fixtures/` are generated examples for the demo and the tests. Do not add real personal, customer, or fleet tracks to this repository.

## Layout

```text
src/gps_sentinel/    parsers, detectors, report, and CLI
fixtures/            synthetic CSV, GPX, and geofence files
tests/               unittest suite
```

## License

MIT. See [LICENSE](LICENSE).
