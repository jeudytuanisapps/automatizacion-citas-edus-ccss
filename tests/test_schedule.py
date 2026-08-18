import unittest
from datetime import datetime
from zoneinfo import ZoneInfo

from edus_monitor.schedule import is_monitoring_window


CR = ZoneInfo("America/Costa_Rica")


class MonitoringWindowTests(unittest.TestCase):
    def test_morning_window_boundaries(self):
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 5, 0, tzinfo=CR)))
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 7, 59, tzinfo=CR)))
        self.assertFalse(is_monitoring_window(datetime(2026, 8, 18, 8, 0, tzinfo=CR)))

    def test_evening_window_boundaries(self):
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 22, 0, tzinfo=CR)))
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 23, 59, tzinfo=CR)))
        self.assertFalse(is_monitoring_window(datetime(2026, 8, 19, 0, 0, tzinfo=CR)))

    def test_converts_other_timezones(self):
        utc = ZoneInfo("UTC")
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 11, 0, tzinfo=utc)))

    def test_rejects_naive_datetime(self):
        with self.assertRaises(ValueError):
            is_monitoring_window(datetime(2026, 8, 18, 5, 0))
