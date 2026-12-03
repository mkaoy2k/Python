"""emailOnQuake.should_notify accepts the CWA ISO-8601 origin time."""
import logging
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from emailOnQuake import should_notify

FAILING = "2026-09-30T13:00:24+08:00"


class FrozenDate(date):
    @classmethod
    def today(cls):
        return date(2026, 9, 30)


class ShouldNotifyTests(unittest.TestCase):
    def _notify(self, magnitude, origin, minimum=4.0, today=None):
        frozen = FrozenDate if today is None else _frozen(today)
        with patch("emailOnQuake.date", frozen):
            return should_notify(magnitude, origin, minimum)

    def test_logged_timestamp_notifies_on_that_calendar_day(self):
        self.assertTrue(self._notify(5.9, FAILING))

    def test_logged_timestamp_outside_the_window_is_not_a_parse_error(self):
        errors = []

        class Capture(logging.Handler):
            def emit(self, record):
                if record.levelno >= logging.ERROR:
                    errors.append(record.getMessage())

        handler = Capture()
        log = logging.getLogger("emailOnQuake")
        log.addHandler(handler)
        try:
            self.assertFalse(self._notify(5.9, FAILING, today=date(2026, 12, 2)))
        finally:
            log.removeHandler(handler)
        self.assertEqual(errors, [])

    def test_window_includes_yesterday_and_tomorrow(self):
        self.assertTrue(self._notify(5.9, "2026-09-29T23:30:00+08:00"))
        self.assertTrue(self._notify(5.9, "2026-10-01T00:30:00+08:00"))
        self.assertFalse(self._notify(5.9, "2026-09-28T12:00:00+08:00"))

    def test_day_after_tomorrow_is_not_shifted_into_the_window_via_utc(self):
        # Written date is 2026-10-02. In UTC that instant is still 2026-10-01,
        # which is inside the email window. The comparison uses the written date.
        self.assertFalse(self._notify(5.9, "2026-10-02T00:30:00+08:00"))

    def test_legacy_space_separated_time(self):
        self.assertTrue(self._notify(4.0, "2026-09-30 13:00:24"))

    def test_zulu_naive_and_fractional(self):
        self.assertTrue(self._notify(5.9, "2026-09-30T05:00:24Z"))
        self.assertTrue(self._notify(5.9, "2026-09-30T13:00:24"))
        self.assertTrue(self._notify(5.9, "2026-09-30T13:00:24.123+08:00"))

    def test_magnitude_threshold(self):
        self.assertTrue(self._notify(4.0, FAILING, minimum=4.0))
        self.assertFalse(self._notify(3.9, FAILING, minimum=4.0))

    def test_invalid_timestamp_is_logged_and_skipped(self):
        with self.assertLogs("emailOnQuake", level="ERROR") as captured:
            self.assertFalse(self._notify(5.9, "not-a-time"))
        self.assertTrue(any("處理時間格式時發生錯誤" in line for line in captured.output))
        self.assertTrue(any("not-a-time" in line for line in captured.output))


def _frozen(day):
    class Frozen(date):
        @classmethod
        def today(cls):
            return date(day.year, day.month, day.day)

    return Frozen


if __name__ == "__main__":
    unittest.main()
