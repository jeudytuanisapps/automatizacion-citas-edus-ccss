import unittest

from edus_monitor.config import ConfigurationError, WorkerSettings


class WorkerSettingsTests(unittest.TestCase):
    def test_settings_read_credentials_without_exposing_them(self):
        settings = WorkerSettings.from_environment(
            {
                "EDUS_CEDULA": "redacted-id",
                "EDUS_CLAVE": "redacted-secret",
                "EDUS_MONITOR_STATE": "C:/temp/edus.json",
            }
        )
        self.assertEqual(settings.credentials.cedula, "redacted-id")
        self.assertNotIn("redacted-secret", repr(settings))

    def test_missing_credentials_fail_without_echoing_values(self):
        with self.assertRaises(ConfigurationError) as context:
            WorkerSettings.from_environment({"EDUS_CEDULA": ""})
        self.assertNotIn("EDUS_CEDULA=", str(context.exception))
