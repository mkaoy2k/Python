"""
地震資訊通知系統

本程式會定期爬取台灣中央氣象局的地震資料，並在發生指定規模以上的地震時，
透過 LINE Notify 發送通知給指定的使用者。

主要功能：
1. 爬取中央氣象局地震資料
2. 過濾指定規模以上的地震
3. 透過 LINE Notify 發送通知
4. 記錄地震發生時間、地點、規模等資訊

使用方法：
1. 確保已安裝必要套件：pip install requests python-dotenv
2. 設定 .env 檔案中的相關參數
3. 執行本程式
"""

from __future__ import annotations

import re
import requests
from datetime import date, datetime, timedelta
from dotenv import load_dotenv
import os
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from urllib3.util.retry import Retry
from requests.adapters import HTTPAdapter
import webbrowser
import logging

# 設置日誌
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s:%(lineno)d - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# 載入環境變數
load_dotenv()

# 從環境變數讀取設定
quake_url = os.getenv('QUAKE_URL')
quake_magnitude = float(os.getenv('QUAKE_MAGNITUDE', 4.0))

# Python 3.9/3.10 datetime.fromisoformat accepts only strings that
# datetime.isoformat() can emit: colon-separated offsets, no "Z", and
# fractional seconds of exactly 3 or 6 digits. 3.11+ is looser.
_COMPACT_OFFSET_RE = re.compile(r"([+-])(\d{2})(\d{2})(\d{2})$")
_COMPACT_HHMM_RE = re.compile(r"([+-])(\d{2})(\d{2})$")
_COMPACT_HH_RE = re.compile(r"([+-])(\d{2})$")
_FRACTION_RE = re.compile(r"\.(\d+)")


def _normalize_isoformat(text: str) -> str:
    """Rewrite an origin timestamp into a form Python 3.9/3.10 can parse."""
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    # Compact offsets look like "-05" / "-0500". A date-only value also ends in
    # "-DD", so only rewrite an offset when a time separator is present.
    if re.search(r"[Tt ]", text):
        text = _COMPACT_OFFSET_RE.sub(r"\1\2:\3:\4", text)
        text = _COMPACT_HHMM_RE.sub(r"\1\2:\3", text)
        text = _COMPACT_HH_RE.sub(r"\1\2:00", text)

    def pad_fraction(match: re.Match) -> str:
        # 3.9/3.10 reject 1, 2, 4, and 5 digit fractions. Six digits is always valid.
        digits = match.group(1)[:6].ljust(6, "0")
        return "." + digits

    return _FRACTION_RE.sub(pad_fraction, text)


def parse_origin_date(eq_time: str) -> date:
    """將地震 OriginTime 轉成時間戳上寫的日曆日期。

    舊資料是空白分隔、沒有時區的 ``2023-04-23 06:17:26``。中央氣象署現在回傳
    ``2026-09-30T13:00:24+08:00``。``date.fromisoformat`` 只接受日期，所以整段
    時間字串會丟出 ``Invalid isoformat string``。

    也接受 ``Z``、小數秒，以及沒有時區的時間。``Z`` 會改成 ``+00:00``，小數秒會補成
    6 位，沒有冒號的時區偏移會補上冒號。Python 3.9/3.10 的 ``datetime.fromisoformat``
    不接受原來的寫法（``Z``、不是 3 或 6 位的小數秒、``+0800``）。

    回傳的是時間戳本身的日曆日期，不換算成 UTC。
    ``2026-10-01T00:30:00+08:00`` 是 10 月 1 日。
    """
    if not isinstance(eq_time, str):
        raise ValueError(f"Invalid isoformat string: {eq_time!r}")
    text = eq_time.strip()
    if not text:
        raise ValueError(f"Invalid isoformat string: {eq_time!r}")
    try:
        return datetime.fromisoformat(_normalize_isoformat(text)).date()
    except ValueError as exc:
        raise ValueError(f"Invalid isoformat string: {eq_time!r}") from exc


def redact_sensitive(text: str | None) -> str:
    """Hide API keys that are embedded in a CWA Authorization query parameter."""
    if not text:
        return ""

    def redact_url(match: re.Match) -> str:
        parts = urlsplit(match.group(0))
        query = [
            (key, "REDACTED" if key.lower() == "authorization" else value)
            for key, value in parse_qsl(parts.query, keep_blank_values=True)
        ]
        return urlunsplit(
            (parts.scheme, parts.netloc, parts.path, urlencode(query), parts.fragment)
        )

    redacted = re.sub(r"https?://[^\s'\"<>]+", redact_url, text)
    return re.sub(r"(?i)(Authorization=)[^&\s'\"<>]+", r"\1REDACTED", redacted)

def create_session():
    """
    建立具有重試機制的 requests 會話。一律驗證 SSL 憑證。

    Returns:
        requests.Session: 配置好的 session 物件
    """
    logger.info("建立 requests 會話 (SSL 驗證: 啟用)")

    session = requests.Session()

    # 設定重試機制
    retry = Retry(
        total=3,
        backoff_factor=1,
        status_forcelist=[500, 502, 503, 504],
        allowed_methods=False,
        raise_on_status=False
    )

    # 設定適配器
    adapter = HTTPAdapter(max_retries=retry)

    # 掛載適配器
    session.mount("http://", adapter)
    session.mount("https://", adapter)

    session.verify = True
    return session

def get_earthquake_data() -> dict:
    """
    獲取地震資料

    Returns:
        dict: 地震資料的 JSON 格式字典
    """
    safe_url = redact_sensitive(quake_url)
    try:
        if not quake_url:
            logger.error("環境變數 QUAKE_URL 未設定")
            return {}

        logger.info(f"開始獲取地震資料，URL: {safe_url}")

        session = create_session()
        response = session.get(quake_url, timeout=10)
        response.raise_for_status()
        logger.info("成功使用 SSL 驗證獲取地震資料")
        return response.json()

    except requests.exceptions.Timeout:
        logger.error(f"API 請求超時：{safe_url}")
        return {}
    except requests.exceptions.RequestException as e:
        logger.error(f"API 請求失敗：{redact_sensitive(str(e))}")
        return {}

def process_earthquake_events(data_json: dict) -> None:
    """
    處理地震事件，並大於等於指定規模的地震顯示地震資訊

    Args:
        data_json (dict): 地震資料的 JSON 格式字典
    """
    if not data_json:
        logger.warning("未收到地震資料")
        return

    eq = data_json.get('records', {}).get('Earthquake', [])
    yesterday = date.today() - timedelta(days=1)

    for event in eq:
        try:
            loc = event['EarthquakeInfo']['Epicenter']['Location']
            val = float(event['EarthquakeInfo']['EarthquakeMagnitude']['MagnitudeValue'])
            dep = event['EarthquakeInfo']['FocalDepth']
            eq_time = event['EarthquakeInfo']['OriginTime']
            img = event['ReportImageURI']

            msg = f'{loc}，芮氏規模 {val} 級，深度 {dep} 公里，發生時間 {eq_time}'
            logger.info(msg)

            if val >= quake_magnitude:
                date_occured = parse_origin_date(eq_time)
                if date_occured in [yesterday, date.today()]:
                    logger.info(f'===> {val} 級地震，Browser顯示地震位置圖...')
                    webbrowser.open(img)  # 顯示地震位置圖
        except (KeyError, ValueError) as e:
            logger.error(f"處理地震資料時發生錯誤：{str(e)}")

if __name__ == "__main__":
    """
    主程式入口點
    """
    logger.info("開始爬取地震資料...")
    data_json = get_earthquake_data()
    if data_json:
        logger.info("開始處理地震資料...")
        process_earthquake_events(data_json)
        logger.info("完成資料處理")
    logger.info("完成爬取地震資料")
