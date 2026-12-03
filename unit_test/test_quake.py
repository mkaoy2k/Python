"""地震 OriginTime 解析。

中央氣象署現在回傳 ``2026-09-30T13:00:24+08:00``。舊程式把整段字串交給
``date.fromisoformat``（它只接受日期），所以在每個 Python 版本都會失敗。
Python 3.9/3.10 的 ``datetime.fromisoformat`` 又比 3.11+ 嚴格，正規化後的
字串必須仍是 3.9 能接受的形式。
"""
import logging
import re
import sys
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.append(str(ROOT))

from quake import _normalize_isoformat, parse_origin_date, process_earthquake_events

FAILING = "2026-09-30T13:00:24+08:00"

# Forms datetime.fromisoformat accepts on Python 3.9/3.10 after normalization:
# colon offsets, no Z, and fractional seconds padded to 6 digits.
_PY39_FORM = re.compile(
    r"^\d{4}-\d{2}-\d{2}"
    r"(?:[Tt ]\d{2}:\d{2}:\d{2}(?:\.\d{6})?(?:[+-]\d{2}:\d{2}(?::\d{2})?)?)?$"
)


def _event(origin, magnitude=5.9):
    return {
        "records": {
            "Earthquake": [
                {
                    "EarthquakeInfo": {
                        "Epicenter": {
                            "Location": "花蓮縣政府東方  136.0  公里 (位於臺灣東部海域)"
                        },
                        "EarthquakeMagnitude": {"MagnitudeValue": magnitude},
                        "FocalDepth": 13.3,
                        "OriginTime": origin,
                    },
                    "ReportImageURI": "https://example.test/quake.png",
                }
            ]
        }
    }


class FrozenDate(date):
    @classmethod
    def today(cls):
        return date(2026, 9, 30)


class ParseOriginDateTests(unittest.TestCase):
    def test_date_fromisoformat_rejects_the_logged_timestamp(self):
        # Root cause: split(' ') does not split a T-separated timestamp, and
        # date.fromisoformat rejects anything with a time component.
        with self.assertRaises(ValueError) as caught:
            date.fromisoformat(FAILING.split(" ")[0])
        self.assertIn(FAILING, str(caught.exception))

    def test_logged_cwa_timestamp(self):
        self.assertEqual(parse_origin_date(FAILING), date(2026, 9, 30))

    def test_legacy_space_separated_sample(self):
        self.assertEqual(parse_origin_date("2023-04-23 06:17:26"), date(2023, 4, 23))

    def test_date_only_and_naive(self):
        self.assertEqual(parse_origin_date("2026-09-30"), date(2026, 9, 30))
        self.assertEqual(parse_origin_date("2026-09-30T13:00:24"), date(2026, 9, 30))
        self.assertEqual(parse_origin_date("2026-01-04 12:00:00"), date(2026, 1, 4))

    def test_zulu_keeps_the_written_date(self):
        self.assertEqual(parse_origin_date("2026-09-30T13:00:24Z"), date(2026, 9, 30))
        self.assertEqual(parse_origin_date("2026-09-30T23:00:00z"), date(2026, 9, 30))

    def test_fractional_seconds(self):
        samples = [
            "2026-09-30T13:00:24.1+08:00",
            "2026-09-30T13:00:24.12+08:00",
            "2026-09-30T13:00:24.123+08:00",
            "2026-09-30T13:00:24.1234+08:00",
            "2026-09-30T13:00:24.12345+08:00",
            "2026-09-30T13:00:24.123456+08:00",
            "2026-09-30T13:00:24.123456789+08:00",
            "2026-09-30T13:00:24.5Z",
            "2026-09-30 13:00:24.5",
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                self.assertEqual(parse_origin_date(sample), date(2026, 9, 30))

    def test_offsets_without_a_colon(self):
        self.assertEqual(parse_origin_date("2026-09-30T13:00:24+0800"), date(2026, 9, 30))
        self.assertEqual(parse_origin_date("2026-09-30T13:00:24+08"), date(2026, 9, 30))
        self.assertEqual(parse_origin_date("2026-09-30T13:00:24+080000"), date(2026, 9, 30))
        self.assertEqual(parse_origin_date("2026-09-30T13:00:24-0500"), date(2026, 9, 30))
        self.assertEqual(parse_origin_date("2026-09-30T13:00:24-05"), date(2026, 9, 30))

    def test_lowercase_separator(self):
        self.assertEqual(parse_origin_date("2026-09-30t13:00:24+08:00"), date(2026, 9, 30))

    def test_surrounding_whitespace(self):
        self.assertEqual(parse_origin_date("  2026-09-30T13:00:24+08:00\n"), date(2026, 9, 30))

    def test_offset_date_is_not_shifted_to_utc(self):
        # 00:30 in Taiwan is still the previous evening in UTC.
        self.assertEqual(
            parse_origin_date("2026-10-01T00:30:00+08:00"),
            date(2026, 10, 1),
        )

    def test_normalized_form_is_valid_on_python_39(self):
        samples = [
            FAILING,
            "2026-09-30T13:00:24Z",
            "2026-09-30T13:00:24.1+08:00",
            "2026-09-30T13:00:24.123456789Z",
            "2026-09-30T13:00:24+0800",
            "2026-09-30T13:00:24+08",
            "2026-09-30T13:00:24+080000",
            "2026-09-30T13:00:24.5+0800",
            "2023-04-23 06:17:26",
            "2026-09-30",
            "2026-09-30t13:00:24z",
            "  2026-09-30T13:00:24+08:00\n",
        ]
        for sample in samples:
            with self.subTest(sample=sample):
                normalized = _normalize_isoformat(sample.strip())
                self.assertRegex(normalized, _PY39_FORM)

    def test_invalid_values_raise(self):
        for sample in (
            "",
            "   ",
            "not-a-date",
            "2026/09/30",
            "2026-09-30T25:00:00+08:00",
            "2026-02-31",
            "2026-09-30T13:00:24+24:00",
            "2026-09-30T13:00:24+08:00Z",
            None,
            20260930,
        ):
            with self.subTest(sample=sample):
                with self.assertRaises(ValueError):
                    parse_origin_date(sample)


class ProcessEarthquakeEventsTests(unittest.TestCase):
    def _run(self, origin, magnitude=5.9):
        errors = []

        class Capture(logging.Handler):
            def emit(self, record):
                if record.levelno >= logging.ERROR:
                    errors.append(record.getMessage())

        handler = Capture()
        log = logging.getLogger("quake")
        previous_level = log.level
        log.setLevel(logging.ERROR)
        log.addHandler(handler)
        try:
            with patch("quake.date", FrozenDate), patch("quake.quake_magnitude", 4.0), patch(
                "quake.webbrowser.open"
            ) as open_browser:
                process_earthquake_events(_event(origin, magnitude))
        finally:
            log.removeHandler(handler)
            log.setLevel(previous_level)
        return open_browser, errors

    def test_logged_timestamp_opens_the_report_on_that_day(self):
        opened, errors = self._run(FAILING)
        opened.assert_called_once_with("https://example.test/quake.png")
        self.assertEqual(errors, [])

    def test_legacy_timestamp_still_matches_the_written_day(self):
        opened, errors = self._run("2026-09-30 13:00:24")
        opened.assert_called_once()
        self.assertEqual(errors, [])

    def test_next_calendar_day_in_taiwan_is_not_treated_as_utc_today(self):
        # 2026-10-01T00:30:00+08:00 is 2026-09-30 16:30 UTC. The window is the
        # written date, so this is tomorrow and must not open the report.
        opened, errors = self._run("2026-10-01T00:30:00+08:00")
        opened.assert_not_called()
        self.assertEqual(errors, [])

    def test_small_quake_does_not_open_the_report(self):
        opened, errors = self._run(FAILING, magnitude=3.5)
        opened.assert_not_called()
        self.assertEqual(errors, [])


if __name__ == "__main__":
    unittest.main()
