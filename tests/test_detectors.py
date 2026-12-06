"""Each detector against synthetic points and the sample files."""

import math
import unittest
from datetime import datetime, timedelta, timezone

import support
from gps_sentinel.analyze import AnalysisConfig, analyze_file, analyze_points
from gps_sentinel.detectors import (
    detect_geofence,
    detect_ignition_off_movement,
    detect_jumps,
    detect_speeding,
)
from gps_sentinel.geo import EARTH_RADIUS_M, haversine_m
from gps_sentinel.geofences import Geofence, load_geofences
from gps_sentinel.models import TrackPoint

METERS_PER_DEG = math.pi / 180 * EARTH_RADIUS_M
BASE = datetime(2026, 6, 1, 14, 0, tzinfo=timezone.utc)


def north_of(lat, lon, meters):
    return lat + meters / METERS_PER_DEG, lon


def point(second, lat, lon, **kwargs):
    values = {
        "vehicle_id": "DEMO-001",
        "ignition": True,
        "speed_kmh": 30.0,
        "satellites": 10,
    }
    values.update(kwargs)
    return TrackPoint(
        timestamp=BASE + timedelta(seconds=second),
        lat=lat,
        lon=lon,
        **values,
    )


class JumpTests(unittest.TestCase):
    def test_implausible_segment_alerts(self):
        lat, lon = north_of(40, -75, 600)
        alerts = detect_jumps([point(0, 40, -75), point(2, lat, lon)])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].type, "gps_jump")
        self.assertEqual(alerts[0].severity, "high")
        self.assertGreater(alerts[0].details["implied_speed_kmh"], 180)
        self.assertGreater(alerts[0].details["distance_m"], 500)

    def test_short_jitter_is_ignored(self):
        lat, lon = north_of(40, -75, 200)
        # 200 m in 1 s is a very high implied speed, but under the 500 m floor.
        alerts = detect_jumps([point(0, 40, -75), point(1, lat, lon)])
        self.assertEqual(alerts, [])

    def test_ordinary_highway_speed_is_not_a_jump(self):
        lat, lon = north_of(40, -75, 1800)
        alerts = detect_jumps([point(0, 40, -75), point(60, lat, lon)])
        self.assertEqual(alerts, [])

    def test_zero_time_gap_with_a_large_move(self):
        lat, lon = north_of(40, -75, 600)
        alerts = detect_jumps([point(0, 40, -75), point(0, lat, lon)])
        self.assertEqual(len(alerts), 1)
        self.assertIn("non-positive", alerts[0].message)
        self.assertIsNone(alerts[0].details["implied_speed_kmh"])

    def test_points_are_sorted_before_the_check(self):
        lat, lon = north_of(40, -75, 8000)
        earlier = point(0, 40, -75)
        later = point(5, lat, lon, satellites=3)
        alerts = detect_jumps([later, earlier])
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].timestamp, later.timestamp)
        self.assertIn("Satellite count", alerts[0].message)

    def test_vehicles_are_independent(self):
        far_lat, far_lon = north_of(40, -75, 8000)
        slow_lat, slow_lon = north_of(41, -75, 100)
        alerts = detect_jumps(
            [
                point(5, far_lat, far_lon, vehicle_id="A"),
                point(60, slow_lat, slow_lon, vehicle_id="B"),
                point(0, 40, -75, vehicle_id="A"),
                point(0, 41, -75, vehicle_id="B"),
            ]
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].vehicle_id, "A")

    def test_negative_threshold_rejected(self):
        with self.assertRaises(ValueError):
            detect_jumps([point(0, 40, -75)], max_implied_kmh=0)


class GeofenceTests(unittest.TestCase):
    def setUp(self):
        self.depot = Geofence(
            id="depot",
            name="Fictional depot",
            kind="circle",
            lat=40.0,
            lon=-75.0,
            radius_m=200,
        )

    def test_exit_then_enter(self):
        outside_lat, outside_lon = north_of(40, -75, 350)
        still_lat, still_lon = north_of(40, -75, 100)
        alerts = detect_geofence(
            [
                point(0, 40, -75),
                point(60, still_lat, still_lon),
                point(120, outside_lat, outside_lon),
                point(180, 40, -75),
            ],
            [self.depot],
        )
        self.assertEqual([alert.type for alert in alerts], ["geofence_exit", "geofence_enter"])
        self.assertEqual(alerts[0].severity, "medium")
        self.assertEqual(alerts[1].severity, "info")
        self.assertEqual(alerts[0].details["geofence_id"], "depot")
        self.assertIn("Exited", alerts[0].message)
        self.assertIn("Entered", alerts[1].message)

    def test_starting_inside_does_not_emit_enter(self):
        lat, lon = north_of(40, -75, 50)
        self.assertEqual(detect_geofence([point(0, 40, -75), point(60, lat, lon)], [self.depot]), [])

    def test_staying_outside_does_not_alert(self):
        first = north_of(40, -75, 500)
        second = north_of(40, -75, 800)
        alerts = detect_geofence(
            [point(0, *first), point(60, *second)],
            [self.depot],
        )
        self.assertEqual(alerts, [])

    def test_polygon_transition(self):
        yard = load_geofences(support.FIXTURES / "polygon_zone.json")
        # 40.02 is outside the fixture square; 40.0, -75.0 is inside.
        alerts = detect_geofence(
            [point(0, 40.02, -75.0), point(60, 40.0, -75.0)],
            yard,
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].type, "geofence_enter")
        self.assertEqual(alerts[0].details["geofence_id"], "yard")


class IgnitionTests(unittest.TestCase):
    def test_movement_while_off_alerts_once(self):
        mid = north_of(40, -75, 400)
        far = north_of(40, -75, 800)
        alerts = detect_ignition_off_movement(
            [
                point(0, 40, -75, ignition=False, speed_kmh=0),
                point(60, *mid, ignition=False, speed_kmh=0),
                point(120, *far, ignition=False, speed_kmh=0),
            ]
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].type, "ignition_off_movement")
        self.assertGreater(alerts[0].details["distance_m"], 150)
        self.assertIn("not confirmation of theft", alerts[0].message)

    def test_small_drift_does_not_alert(self):
        drifted = north_of(40, -75, 40)
        alerts = detect_ignition_off_movement(
            [
                point(0, 40, -75, ignition=False, speed_kmh=0),
                point(60, *drifted, ignition=False, speed_kmh=0),
            ]
        )
        self.assertEqual(alerts, [])

    def test_ignition_on_or_missing_does_not_alert(self):
        far = north_of(40, -75, 1000)
        on_trip = [point(0, 40, -75, ignition=True), point(60, *far, ignition=True)]
        unknown = [point(0, 40, -75, ignition=None), point(60, *far, ignition=None)]
        self.assertEqual(detect_ignition_off_movement(on_trip), [])
        self.assertEqual(detect_ignition_off_movement(unknown), [])

    def test_a_new_off_session_can_alert_again(self):
        moved = north_of(40, -75, 400)
        alerts = detect_ignition_off_movement(
            [
                point(0, 40, -75, ignition=False),
                point(60, *moved, ignition=False),
                point(120, 40, -75, ignition=True),
                point(180, 40, -75, ignition=False),
                point(240, *moved, ignition=False),
            ]
        )
        self.assertEqual(len(alerts), 2)


class SpeedingTests(unittest.TestCase):
    def test_reported_speed_above_limit(self):
        alerts = detect_speeding([point(0, 40, -75, speed_kmh=110)], limit_kmh=80)
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].details["source"], "reported")
        self.assertEqual(alerts[0].details["speed_kmh"], 110)

    def test_reported_speed_at_limit_does_not_alert(self):
        alerts = detect_speeding([point(0, 40, -75, speed_kmh=80)], limit_kmh=80)
        self.assertEqual(alerts, [])

    def test_implied_speed_when_report_is_missing(self):
        lat, lon = north_of(40, -75, 200)
        alerts = detect_speeding(
            [
                point(0, 40, -75, speed_kmh=None),
                point(10, lat, lon, speed_kmh=None),
            ],
            limit_kmh=50,
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].details["source"], "implied")
        self.assertGreater(alerts[0].details["speed_kmh"], 50)
        self.assertLessEqual(alerts[0].details["speed_kmh"], 180)

    def test_reported_under_limit_but_implied_over(self):
        lat, lon = north_of(40, -75, 500)
        alerts = detect_speeding(
            [
                point(0, 40, -75, speed_kmh=10),
                point(20, lat, lon, speed_kmh=10),
            ],
            limit_kmh=50,
        )
        self.assertEqual(len(alerts), 1)
        self.assertEqual(alerts[0].details["source"], "implied")

    def test_teleport_is_not_also_speeding(self):
        lat, lon = north_of(40, -75, 8000)
        alerts = detect_speeding(
            [
                point(0, 40, -75, speed_kmh=0),
                point(5, lat, lon, speed_kmh=0),
            ],
            limit_kmh=80,
        )
        self.assertEqual(alerts, [])

    def test_short_implied_segment_is_ignored(self):
        lat, lon = north_of(40, -75, 40)
        alerts = detect_speeding(
            [
                point(0, 40, -75, speed_kmh=None),
                point(1, lat, lon, speed_kmh=None),
            ],
            limit_kmh=50,
        )
        self.assertEqual(alerts, [])


class ReportTests(unittest.TestCase):
    def test_demo_csv_and_gpx_cover_every_detector(self):
        config = AnalysisConfig(speed_limit_kmh=80)
        expected = {
            "gps_jump",
            "geofence_enter",
            "geofence_exit",
            "ignition_off_movement",
            "speeding",
        }
        for name in ("demo_track.csv", "demo_track.gpx"):
            report = analyze_file(
                support.FIXTURES / name,
                geofence_path=support.FIXTURES / "depot.json",
                config=config,
            )
            kinds = [alert.type for alert in report.alerts]
            self.assertEqual(set(kinds), expected)
            self.assertEqual(len(kinds), 5)
            self.assertEqual(report.vehicles, ["DEMO-001"])
            self.assertEqual(report.notes, [])
            jump = next(alert for alert in report.alerts if alert.type == "gps_jump")
            self.assertGreater(jump.details["distance_m"], 7000)
            self.assertEqual(jump.details["satellites"], 3)
            speeding = next(alert for alert in report.alerts if alert.type == "speeding")
            self.assertEqual(speeding.details["source"], "reported")
            self.assertEqual(speeding.details["speed_kmh"], 110)
            tow = next(alert for alert in report.alerts if alert.type == "ignition_off_movement")
            self.assertGreater(tow.details["distance_m"], 300)
            self.assertLess(tow.details["distance_m"], 500)

    def test_clean_track_has_no_alerts(self):
        report = analyze_file(
            support.FIXTURES / "clean_track.csv",
            geofence_path=support.FIXTURES / "depot.json",
            config=AnalysisConfig(speed_limit_kmh=80),
        )
        self.assertEqual(report.alert_count, 0)
        self.assertIn("No alerts.", report.to_text())
        self.assertEqual(report.to_dict()["alerts"], [])

    def test_skipped_detectors_are_noted(self):
        report = analyze_file(support.FIXTURES / "demo_track.csv")
        kinds = {alert.type for alert in report.alerts}
        self.assertIn("gps_jump", kinds)
        self.assertIn("ignition_off_movement", kinds)
        self.assertNotIn("speeding", kinds)
        self.assertNotIn("geofence_exit", kinds)
        self.assertTrue(any("Geofence" in note for note in report.notes))
        self.assertTrue(any("Speeding" in note for note in report.notes))

    def test_jump_threshold_below_speed_limit_is_explained(self):
        report = analyze_points(
            [point(0, 40, -75)],
            geofences=[],
            config=AnalysisConfig(speed_limit_kmh=80, jump_max_kmh=50),
        )
        self.assertTrue(any("Implied speeding is inactive" in note for note in report.notes))

    def test_haversine_degree_of_latitude(self):
        distance = haversine_m(0, 0, 1, 0)
        self.assertAlmostEqual(distance, METERS_PER_DEG, delta=1)


if __name__ == "__main__":
    unittest.main()
