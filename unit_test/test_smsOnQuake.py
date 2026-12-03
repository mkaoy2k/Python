"""smsOnQuake shares the OriginTime parse, with a shorter notify window."""
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from smsOnQuake import should_notify

FAILING = "2026-09-30T13:00:24+08:00"


class FrozenDate(date):
    @classmethod
    def today(cls):
        return date(2026, 9, 30)


class SmsShouldNotifyTests(unittest.TestCase):
    def _notify(self, magnitude, origin, minimum=4.0):
        with patch("smsOnQuake.date", FrozenDate):
            return should_notify(magnitude, origin, minimum)

    def test_logged_timestamp_notifies_on_that_calendar_day(self):
        self.assertTrue(self._notify(5.9, FAILING))

    def test_yesterday_is_included_and_tomorrow_is_not(self):
        self.assertTrue(self._notify(5.9, "2026-09-29T23:30:00+08:00"))
        # Tomorrow in Taiwan is still "today" in UTC. SMS must not treat it as today.
        self.assertFalse(self._notify(5.9, "2026-10-01T00:30:00+08:00"))

    def test_legacy_and_zulu(self):
        self.assertTrue(self._notify(5.0, "2026-09-30 13:00:24"))
        self.assertTrue(self._notify(5.0, "2026-09-30T13:00:24.5Z"))

    def test_invalid_timestamp_is_logged_and_skipped(self):
        with self.assertLogs("smsOnQuake", level="ERROR") as captured:
            self.assertFalse(self._notify(5.9, "not-a-time"))
        self.assertTrue(any("處理時間格式時發生錯誤" in line for line in captured.output))


if __name__ == "__main__":
    unittest.main()
