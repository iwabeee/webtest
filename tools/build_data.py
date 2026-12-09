#!/usr/bin/env python3
"""Build data.json for the Shin-Meishin route weather app from tenki.jp
(Japan Meteorological Association) 2-week forecast pages.

Each route point maps to a municipality forecast. Output JSON:
{
  "updated": ISO8601 JST,
  "source": "日本気象協会 tenki.jp",
  "points": { "<pointId>": { "city": "名古屋市",
              "days": { "YYYY-MM-DD": {"weather": "晴時々曇", "tmax": 18,
                        "tmin": 15, "pop": 20, "precip": 0}, ... } }, ... }
}
Integrity: row dates are assigned sequentially from today (JST) and each
row's day number and weekday kanji must match the computed date, otherwise
the city is treated as failed. A city that fails after retries is omitted
(the app falls back to Open-Meteo for its points).
"""
import json
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

JST = timezone(timedelta(hours=9))
UA = "Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) AppleWebKit/605.1.15"
WEEKDAY_KANJI = ["月", "火", "水", "木", "金", "土", "日"]  # Monday..Sunday

CITIES = {
    "名古屋市": "https://tenki.jp/lite/forecast/5/26/5110/23100/10days.html",
    "四日市市": "https://tenki.jp/lite/forecast/5/27/5310/24202/10days.html",
    "亀山市": "https://tenki.jp/lite/forecast/5/27/5310/24210/10days.html",
    "甲賀市": "https://tenki.jp/lite/forecast/6/28/6010/25209/10days.html",
    "大津市": "https://tenki.jp/lite/forecast/6/28/6010/25201/10days.html",
    "城陽市": "https://tenki.jp/lite/forecast/6/29/6110/26207/10days.html",
    "高槻市": "https://tenki.jp/lite/forecast/6/30/6200/27207/10days.html",
    "川西市": "https://tenki.jp/lite/forecast/6/31/6310/28217/10days.html",
    "神戸市": "https://tenki.jp/lite/forecast/6/31/6310/28100/10days.html",
    "三木市": "https://tenki.jp/lite/forecast/6/31/6310/28215/10days.html",
    "加古川市": "https://tenki.jp/lite/forecast/6/31/6310/28210/10days.html",
    "姫路市": "https://tenki.jp/lite/forecast/6/31/6310/28201/10days.html",
}

# route point id -> city (Suzuka pass uses Kameyama side; Shigaraki uses Koka)
POINT_CITY = {
    1: "名古屋市", 2: "四日市市", 3: "亀山市", 4: "亀山市", 5: "甲賀市",
    6: "甲賀市", 7: "大津市", 8: "城陽市", 9: "高槻市", 10: "川西市",
    11: "神戸市", 12: "三木市", 13: "加古川市", 14: "姫路市",
}


def fetch(url):
    out = subprocess.run(
        ["curl", "-s", "-A", UA, "-L", "--max-time", "30", url],
        capture_output=True, text=True)
    if out.returncode != 0 or len(out.stdout) < 10000:
        raise RuntimeError("fetch failed or too short")
    return out.stdout


def num(text):
    text = text.strip()
    if re.fullmatch(r"-?\d+", text):
        return int(text)
    return None


def parse_city(html, today):
    chunks = html.split('<dd class="forecast10days-actab">')[1:]
    days = {}
    for i, chunk in enumerate(chunks):
        date = today + timedelta(days=i)
        m = re.search(r'<div class="days">(\d+)日\(<span[^>]*>(.)</span>\)</div>', chunk)
        if not m:
            raise RuntimeError(f"row {i}: days cell not found")
        if int(m.group(1)) != date.day or m.group(2) != WEEKDAY_KANJI[date.weekday()]:
            raise RuntimeError(
                f"row {i}: date mismatch page={m.group(1)}日({m.group(2)}) "
                f"expected={date.day}日({WEEKDAY_KANJI[date.weekday()]})")
        w = re.search(r'<div class="forecast"><img[^>]*/><span>([^<]+)</span></div>', chunk)
        if not w:
            raise RuntimeError(f"row {i}: weather not found")
        hi = re.search(r'<span class="high-temp">(-?\d+)</span>', chunk)
        lo = re.search(r'<span class="low-temp">(-?\d+)</span>', chunk)
        pop = re.search(r'<div class="prob-precip">([^<]+)</div>', chunk)
        pre = re.search(r'<div class="precip">([^<]+)</div>', chunk)
        if not (hi and lo and pop):
            raise RuntimeError(f"row {i}: temp/pop not found")
        days[date.isoformat()] = {
            "weather": w.group(1),
            "tmax": int(hi.group(1)),
            "tmin": int(lo.group(1)),
            "pop": num(pop.group(1)),
            # tenki.jp does not publish precipitation amount for the
            # farthest days (they carry a reliability grade instead)
            "precip": num(pre.group(1)) if pre else None,
        }
    if len(days) < 10:
        raise RuntimeError(f"only {len(days)} days parsed")
    return days


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "data.json"
    now = datetime.now(JST)
    today = now.date()
    city_days = {}
    failed = []
    for city, url in CITIES.items():
        last_err = None
        for _ in range(3):
            try:
                city_days[city] = parse_city(fetch(url), today)
                last_err = None
                break
            except Exception as e:  # noqa: BLE001
                last_err = e
                time.sleep(2)
        if last_err is not None:
            failed.append(city)
            print(f"FAILED {city}: {last_err}", file=sys.stderr)
    points = {}
    for pid, city in POINT_CITY.items():
        if city in city_days:
            points[str(pid)] = {"city": city, "days": city_days[city]}
    data = {
        "updated": now.isoformat(timespec="minutes"),
        "source": "日本気象協会 tenki.jp",
        "points": points,
    }
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    print(f"wrote {out_path}: points={len(points)}/14 failed_cities={failed}")


if __name__ == "__main__":
    main()
