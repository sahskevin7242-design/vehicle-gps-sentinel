"""Parser tests for CSV, GPX, and geofence files."""

import unittest
from datetime import datetime, timezone

import support
from gps_sentinel.analyze import load_track
from gps_sentinel.geofences import load_geofences
from gps_sentinel.models import ParseError
from gps_sentinel.parse_csv import parse_csv
from gps_sentinel.parse_gpx import parse_gpx


class CsvParserTests(unittest.TestCase):
    def test_demo_track_columns(self):
        points = parse_csv(support.FIXTURES / "demo_track.csv")
        self.assertEqual(len(points), 11)
        first = points[0]
        self.assertEqual(first.vehicle_id, "DEMO-001")
        self.assertEqual(first.timestamp, datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc))
        self.assertEqual(first.lat, 40.0)
        self.assertEqual(first.lon, -75.0)
        self.assertEqual(first.speed_kmh, 0)
        self.assertIs(first.ignition, True)
        self.assertEqual(first.satellites, 12)
        self.assertIs(points[6].ignition, False)
        self.assertEqual(points[5].satellites, 3)
        self.assertEqual(points[4].speed_kmh, 110)

    def test_header_aliases_and_naive_timestamp(self):
        points = parse_csv(support.FIXTURES / "alias_track.csv")
        self.assertEqual(len(points), 2)
        self.assertEqual(points[0].vehicle_id, "UNIT-7")
        self.assertEqual(points[0].speed_kmh, 10)
        self.assertIs(points[0].ignition, True)
        self.assertEqual(points[0].satellites, 8)
        self.assertEqual(points[1].lat, 40.0003)
        self.assertIs(points[1].ignition, False)
        self.assertEqual(
            points[1].timestamp,
            datetime(2026, 6, 1, 14, 1, tzinfo=timezone.utc),
        )

    def test_missing_vehicle_id_is_unspecified(self):
        path = self._write("bare.csv", "timestamp,lat,lon\n2026-06-01T00:00:00Z,1,2\n")
        points = parse_csv(path)
        self.assertEqual(points[0].vehicle_id, "unspecified")
        self.assertIsNone(points[0].speed_kmh)
        self.assertIsNone(points[0].ignition)
        self.assertIsNone(points[0].satellites)

    def test_utf8_bom(self):
        path = self._write("bom.csv", "timestamp,lat,lon\n2026-06-01T00:00:00Z,1,2\n")
        path.write_bytes(b"\xef\xbb\xbf" + path.read_bytes())
        points = parse_csv(path)
        self.assertEqual(points[0].lat, 1)

    def test_missing_required_column(self):
        path = self._write("nolat.csv", "timestamp,lon\n2026-06-01T00:00:00Z,2\n")
        with self.assertRaises(ParseError) as caught:
            parse_csv(path)
        self.assertIn("lat", str(caught.exception))

    def test_bad_ignition_and_latitude(self):
        bad_ign = self._write(
            "bad-ign.csv",
            "timestamp,lat,lon,ignition\n2026-06-01T00:00:00Z,1,2,maybe\n",
        )
        with self.assertRaises(ParseError) as caught:
            parse_csv(bad_ign)
        self.assertIn("ignition", str(caught.exception))

        bad_lat = self._write(
            "bad-lat.csv",
            "timestamp,lat,lon\n2026-06-01T00:00:00Z,95,2\n",
        )
        with self.assertRaises(ParseError) as caught:
            parse_csv(bad_lat)
        self.assertIn("lat", str(caught.exception))

    def test_negative_speed_rejected(self):
        path = self._write(
            "neg.csv",
            "timestamp,lat,lon,speed_kmh\n2026-06-01T00:00:00Z,1,2,-1\n",
        )
        with self.assertRaises(ParseError):
            parse_csv(path)

    def test_duplicate_alias_rejected(self):
        path = self._write(
            "dup.csv",
            "timestamp,lat,latitude,lon\n2026-06-01T00:00:00Z,1,1,2\n",
        )
        with self.assertRaises(ParseError) as caught:
            parse_csv(path)
        self.assertIn("lat", str(caught.exception))

    def test_empty_and_header_only(self):
        empty = self._write("empty.csv", "")
        header = self._write("header.csv", "timestamp,lat,lon\n")
        with self.assertRaises(ParseError):
            parse_csv(empty)
        with self.assertRaises(ParseError):
            parse_csv(header)

    def test_uppercase_suffix(self):
        path = self._write("track.CSV", "timestamp,lat,lon\n2026-06-01T00:00:00Z,1,2\n")
        points = load_track(path)
        self.assertEqual(len(points), 1)

    def test_unsupported_suffix(self):
        path = self._write("track.txt", "hello\n")
        with self.assertRaises(ParseError) as caught:
            load_track(path)
        self.assertIn(".txt", str(caught.exception))

    def _write(self, name, text):
        import tempfile
        from pathlib import Path

        if not hasattr(self, "_dir"):
            self._dir = tempfile.TemporaryDirectory()
            self.addCleanup(self._dir.cleanup)
        path = Path(self._dir.name) / name
        path.write_text(text, encoding="utf-8")
        return path


class GpxParserTests(unittest.TestCase):
    def test_demo_matches_csv_story(self):
        csv_points = parse_csv(support.FIXTURES / "demo_track.csv")
        gpx_points = parse_gpx(support.FIXTURES / "demo_track.gpx")
        self.assertEqual(len(gpx_points), len(csv_points))
        for csv_point, gpx_point in zip(csv_points, gpx_points):
            self.assertEqual(gpx_point.timestamp, csv_point.timestamp)
            self.assertAlmostEqual(gpx_point.lat, csv_point.lat, places=6)
            self.assertAlmostEqual(gpx_point.lon, csv_point.lon, places=6)
            self.assertEqual(gpx_point.speed_kmh, csv_point.speed_kmh)
            self.assertEqual(gpx_point.ignition, csv_point.ignition)
            self.assertEqual(gpx_point.satellites, csv_point.satellites)
            self.assertEqual(gpx_point.vehicle_id, "DEMO-001")

    def test_track_name_is_vehicle_id_without_namespace(self):
        path = self._write(
            "plain.gpx",
            """<?xml version="1.0"?>
            <gpx version="1.1">
              <wpt lat="9" lon="9"><name>ignore me</name></wpt>
              <trk>
                <name>TRACK-A</name>
                <trkseg>
                  <trkpt lat="1.5" lon="2.5"><time>2026-06-01T00:00:00Z</time></trkpt>
                </trkseg>
              </trk>
              <trk>
                <name>TRACK-B</name>
                <trkseg>
                  <trkpt lat="3" lon="4">
                    <time>2026-06-01T01:00:00+00:00</time>
                    <sat>6</sat>
                  </trkpt>
                </trkseg>
              </trk>
            </gpx>
            """,
        )
        points = parse_gpx(path)
        self.assertEqual([point.vehicle_id for point in points], ["TRACK-A", "TRACK-B"])
        self.assertIsNone(points[0].speed_kmh)
        self.assertIsNone(points[0].ignition)
        self.assertIsNone(points[0].satellites)
        self.assertEqual(points[1].satellites, 6)

    def test_missing_time_and_empty_track(self):
        missing = self._write(
            "notime.gpx",
            """<gpx><trk><trkseg><trkpt lat="1" lon="2"></trkpt></trkseg></trk></gpx>""",
        )
        empty = self._write("empty.gpx", "<gpx version='1.1'></gpx>")
        broken = self._write("bad.gpx", "<gpx>")
        with self.assertRaises(ParseError) as caught:
            parse_gpx(missing)
        self.assertIn("time", str(caught.exception))
        with self.assertRaises(ParseError):
            parse_gpx(empty)
        with self.assertRaises(ParseError):
            parse_gpx(broken)

    def _write(self, name, text):
        import tempfile
        from pathlib import Path

        if not hasattr(self, "_dir"):
            self._dir = tempfile.TemporaryDirectory()
            self.addCleanup(self._dir.cleanup)
        path = Path(self._dir.name) / name
        path.write_text(text, encoding="utf-8")
        return path


class GeofenceFileTests(unittest.TestCase):
    def test_circle_and_polygon_files(self):
        circles = load_geofences(support.FIXTURES / "depot.json")
        self.assertEqual(len(circles), 1)
        depot = circles[0]
        self.assertTrue(depot.contains(40.0, -75.0))
        self.assertFalse(depot.contains(40.01, -75.0))

        zones = load_geofences(support.FIXTURES / "polygon_zone.json")
        yard = zones[0]
        self.assertTrue(yard.contains(40.0, -75.0))
        self.assertFalse(yard.contains(40.02, -75.0))
        self.assertFalse(yard.contains(40.0, -75.02))

    def test_invalid_geofence_files(self):
        cases = {
            "bad.json": "{",
            "shape.json": '{"geofences": [{"id": "a", "name": "a", "type": "square"}]}',
            "zero.json": (
                '{"geofences": [{"id": "a", "name": "a", "type": "circle", '
                '"lat": 0, "lon": 0, "radius_m": 0}]}'
            ),
            "short.json": (
                '{"geofences": [{"id": "a", "name": "a", "type": "polygon", '
                '"vertices": [[0, 0], [1, 1]]}]}'
            ),
            "empty.json": '{"geofences": []}',
        }
        for name, text in cases.items():
            path = self._write(name, text)
            with self.assertRaises(ParseError):
                load_geofences(path)

    def _write(self, name, text):
        import tempfile
        from pathlib import Path

        if not hasattr(self, "_dir"):
            self._dir = tempfile.TemporaryDirectory()
            self.addCleanup(self._dir.cleanup)
        path = Path(self._dir.name) / name
        path.write_text(text, encoding="utf-8")
        return path


if __name__ == "__main__":
    unittest.main()
