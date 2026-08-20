import unittest
from datetime import datetime, timedelta, tzinfo
from zoneinfo import ZoneInfo

from edus_monitor.schedule import CHECK_INTERVAL, is_monitoring_window


CR = ZoneInfo("America/Costa_Rica")


class MonitoringWindowTests(unittest.TestCase):
    def test_cadence_is_thirty_minutes(self):
        self.assertEqual(CHECK_INTERVAL, timedelta(minutes=30))

    def test_every_timezone_aware_time_is_eligible(self):
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 20, 2, tzinfo=CR)))
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 20, 14, tzinfo=CR)))

    def test_converts_other_timezones(self):
        utc = ZoneInfo("UTC")
        self.assertTrue(is_monitoring_window(datetime(2026, 8, 18, 11, 0, tzinfo=utc)))

    def test_rejects_naive_datetime(self):
        with self.assertRaises(ValueError):
            is_monitoring_window(datetime(2026, 8, 18, 5, 0))

    def test_rejects_datetime_with_nonfunctional_timezone(self):
        class NoOffset(tzinfo):
            def utcoffset(self, _value):
                return None

        with self.assertRaises(ValueError):
            is_monitoring_window(datetime(2026, 8, 18, 5, 0, tzinfo=NoOffset()))
