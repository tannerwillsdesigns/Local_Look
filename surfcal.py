#!/usr/bin/env python3
"""
Surf Calendar - builds a subscribable .ics feed of daily surf notes for Huntington Beach.

  🟠 BEST   4ft+ with good wind AND a combo swell
  🟢 GOOD   4ft+ with good wind (offshore or light/glassy in the morning)
  🔵 POOR   4ft+ but bad wind
  ⚪ other  everything else

Days 1-6 come from Surfline (spot forecast, the same numbers you see in the app).
Days 7-16 are a rougher "outlook" from Open-Meteo (open-ocean swell model), marked with "~".

Standard library only. Run:  python3 surfcal.py
Outputs to ./docs/ (served by GitHub Pages):
  surf.ics        all days, emoji-coded (subscribe to this one)
  surf-best.ics   only 🟠 days   } optional: subscribe to these three instead
  surf-good.ics   only 🟢 days   } and give each its own calendar color
  surf-other.ics  only ⚪ days   } (orange / green / gray) like the whiteboard
  history.json    keeps past days so the month stays filled in
"""

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

# ----------------------------------------------------------------------------
# SETTINGS - tweak these to taste
# ----------------------------------------------------------------------------
SPOT_NAME = "HB Pier North"
SURFLINE_SPOT_ID = "5842041f4e65fad6a7708827"  # Huntington Beach Pier Northside
SURFLINE_SUBREGION_ID = "58581a836630e24c44878fd6"  # North Orange County (forecaster notes + stars)
SURFLINE_URL = f"https://www.surfline.com/surf-report/huntington-beach-pier-northside/{SURFLINE_SPOT_ID}"
LAT, LON = 33.656, -118.006  # just off the pier, for Open-Meteo
TZ = ZoneInfo("America/Los_Angeles")

MIN_GOOD_FT = 4.0          # "4 to 5 with good wind is pretty good"
WINDOW_START_HOUR = 5      # the part of the day that matters (dawn patrol)
WINDOW_END_HOUR = 11       # through 11am
LIGHT_WIND_MPH = 4.0       # at or under this counts as clean whatever the direction (near glassy)
OFFSHORE_FROM_DEG = 35.0   # HB faces SSW, so offshore wind blows FROM the NE
OFFSHORE_TOLERANCE = 50.0  # degrees either side of OFFSHORE_FROM_DEG

# What counts as a combo swell: two real swells from clearly different directions
COMBO_MIN_HEIGHT_FT = 1.5
COMBO_MIN_PERIOD_S = 10
COMBO_MIN_ANGLE_DEG = 30

FORECAST_DAYS = 16
KEEP_HISTORY_DAYS = 45     # past days kept on the calendar
OUT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "docs")
USER_AGENT = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")

# ----------------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------------
COMPASS = ["N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
           "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW"]


def compass(deg):
    if deg is None:
        return "?"
    return COMPASS[int((deg % 360) / 22.5 + 0.5) % 16]


def angle_diff(a, b):
    d = abs((a - b) % 360)
    return min(d, 360 - d)


def get_json(url, tries=3, headers=None):
    last = None
    extra_headers = headers
    for i in range(tries):
        try:
            headers = {"User-Agent": USER_AGENT, "Accept": "application/json, text/plain, */*",
                       "Accept-Language": "en-US,en;q=0.9"}
            if "surfline.com" in url:
                headers.update({"Origin": "https://www.surfline.com",
                                "Referer": "https://www.surfline.com/",
                                "Sec-Fetch-Site": "same-site", "Sec-Fetch-Mode": "cors",
                                "Sec-Fetch-Dest": "empty"})
            if extra_headers:
                headers.update(extra_headers)
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if 400 <= e.code < 500 and e.code != 429:
                raise
            last = e
        except Exception as e:  # network hiccup
            last = e
        time.sleep(2 * (i + 1))
    raise last


def in_window(dt_local):
    return WINDOW_START_HOUR <= dt_local.hour <= WINDOW_END_HOUR


def is_combo(swells):
    """swells: list of (height_ft, period_s, direction_deg). True if 2+ solid swells from different angles."""
    solid = [s for s in swells
             if s[0] is not None and s[1] is not None and s[2] is not None
             and s[0] >= COMBO_MIN_HEIGHT_FT and s[1] >= COMBO_MIN_PERIOD_S]
    for i in range(len(solid)):
        for j in range(i + 1, len(solid)):
            if angle_diff(solid[i][2], solid[j][2]) >= COMBO_MIN_ANGLE_DEG:
                return True, (solid[i], solid[j])
    return False, None


def wind_is_good(speed_mph, direction_deg, direction_type=None):
    if speed_mph is not None and speed_mph <= LIGHT_WIND_MPH:
        return True
    if direction_type:
        return direction_type.lower().startswith("offshore")
    if direction_deg is not None:
        return angle_diff(direction_deg, OFFSHORE_FROM_DEG) <= OFFSHORE_TOLERANCE
    return False


def wind_label(speed_mph, direction_deg, direction_type=None):
    if speed_mph is None:
        return "wind ?"
    if speed_mph <= 3:
        return "glassy"
    kind = direction_type or ("offshore" if direction_deg is not None and
                              angle_diff(direction_deg, OFFSHORE_FROM_DEG) <= OFFSHORE_TOLERANCE
                              else compass(direction_deg))
    return f"{kind.lower()} {round(speed_mph)}mph"


# ----------------------------------------------------------------------------
# Surfline (days 1-6)
# ----------------------------------------------------------------------------
TOKEN_PROBLEM = None  # set if your Surfline login token stops working


def _series(payload, *keys):
    """Pull the list of timestamped items out of a Surfline response, whatever it's called."""
    data = (payload or {}).get("data") or {}
    for k in keys:
        if isinstance(data.get(k), list):
            return data[k]
    for v in data.values():  # fall back to the first list of timestamped dicts
        if isinstance(v, list) and v and isinstance(v[0], dict) and "timestamp" in v[0]:
            return v
    return []


def _units(payload):
    return ((payload or {}).get("associated") or {}).get("units") or {}


def fetch_surfline():
    """With a SURFLINE_TOKEN (your Premium login) asks for 16 days; without it, fewer."""
    global TOKEN_PROBLEM
    base = "https://services.surfline.com/kbyg/spots/forecasts"
    token = os.environ.get("SURFLINE_TOKEN", "").strip()
    attempts = ([(16, token)] if token else []) + [(6, None), (5, None), (3, None)]
    unit_params = {"units[waveHeight]": "FT", "units[swellHeight]": "FT", "units[windSpeed]": "MPH"}

    surf = swells = wind = None
    token_error = None
    used_days, used_extra = 6, None
    for d, tok in attempts:
        try:
            params = {"cacheEnabled": "true", "days": d, "intervalHours": 1,
                      "spotId": SURFLINE_SPOT_ID, **unit_params}
            if tok:
                params["accessToken"] = tok
            q = urllib.parse.urlencode(params)
            extra = {"x-auth-accesstoken": tok} if tok else None
            surf = get_json(f"{base}/surf?{q}", headers=extra)
            wind = get_json(f"{base}/wind?{q}", headers=extra)
            try:
                swells = get_json(f"{base}/swells?{q}", headers=extra)
            except Exception as e:  # swells are nice-to-have (combo detection)
                print(f"  Surfline swells unavailable ({e})", file=sys.stderr)
                swells = None
            used_days, used_extra = d, extra
            if tok:
                got = len({datetime.fromtimestamp(w["timestamp"], timezone.utc).astimezone(TZ).date()
                           for w in _series(surf, "surf", "wave")})
                if got <= 6:
                    token_error = "Surfline login didn't unlock the long-range forecast"
                print(f"  Surfline with your login: {got} days")
            break
        except urllib.error.HTTPError as e:
            if tok:
                token_error = f"Surfline login rejected (HTTP {e.code})"
            print(f"  Surfline days={d} {'(logged in) ' if tok else ''}-> HTTP {e.code}, falling back",
                  file=sys.stderr)
            surf = wind = None
    if surf is None:
        raise RuntimeError("Surfline refused every request (not a login problem)")
    if token_error:
        TOKEN_PROBLEM = token_error

    def ft(u):
        return 3.28084 if str(u).upper() == "M" else 1.0
    surf_ft = ft(_units(surf).get("waveHeight", _units(surf).get("surfHeight", "FT")))
    swell_ft = ft(_units(swells).get("swellHeight", "FT")) if swells else 1.0
    to_mph = {"KTS": 1.15078, "KPH": 0.621371, "MPH": 1.0, "MS": 2.23694}.get(
        str(_units(wind).get("windSpeed", "MPH")).upper(), 1.0)

    def local_dt(item):
        return datetime.fromtimestamp(item["timestamp"], timezone.utc).astimezone(TZ)

    # swells by timestamp (separate endpoint now; older responses had them inside each surf item)
    swells_at = {}
    for it in _series(swells, "swells"):
        lst = it.get("swells") if isinstance(it.get("swells"), list) else []
        swells_at[it["timestamp"]] = [((s.get("height") or 0) * swell_ft, s.get("period"), s.get("direction"))
                                      for s in lst if (s.get("height") or 0) > 0]

    days_out = {}
    for it in _series(surf, "surf", "wave"):
        dt = local_dt(it)
        if not in_window(dt):
            continue
        s = it.get("surf") if isinstance(it.get("surf"), dict) else it
        day = days_out.setdefault(dt.date(), {"surf_min": 0, "surf_max": 0, "swells": [],
                                             "winds": [], "human": "", "source": "surfline"})
        smax = (s.get("max") or 0) * surf_ft
        if smax >= day["surf_max"]:
            day["surf_max"] = smax
            day["surf_min"] = (s.get("min") or 0) * surf_ft
            day["plus"] = bool(s.get("plus"))
            day["human"] = s.get("humanRelation") or ""
            inline = [((x.get("height") or 0) * swell_ft, x.get("period"), x.get("direction"))
                      for x in (it.get("swells") or []) if (x.get("height") or 0) > 0]
            day["swells"] = swells_at.get(it["timestamp"]) or inline

    for w in _series(wind, "wind"):
        dt = local_dt(w)
        if not in_window(dt) or dt.date() not in days_out:
            continue
        speed = w.get("speed")
        days_out[dt.date()]["winds"].append({
            "hour": dt.hour,
            "mph": speed * to_mph if speed is not None else None,
            "deg": w.get("direction"),
            "type": w.get("directionType"),
        })
    add_surfline_extras(days_out, used_days, used_extra, local_dt)
    return days_out


def _safe_get(url, headers):
    try:
        return get_json(url, headers=headers)
    except Exception as e:
        print(f"  (optional) {url.split('?')[0].rsplit('/', 1)[-1]} unavailable: {e}", file=sys.stderr)
        return None


def _rating_word(key):
    return str(key or "").replace("_", " ").lower().capitalize()


def add_surfline_extras(days_out, days, headers, local_dt):
    """Tides, Surfline's own rating, forecaster headline and ⭐ Day-to-watch. All optional."""
    base = "https://services.surfline.com/kbyg"
    common = {"cacheEnabled": "true", "days": days}

    # --- tides: highs and lows for each day
    q = urllib.parse.urlencode({**common, "days": min(days + 1, 17), "spotId": SURFLINE_SPOT_ID,
                                "units[tideHeight]": "FT"})
    tides = _safe_get(f"{base}/spots/forecasts/tides?{q}", headers)
    n = 0
    for t in _series(tides, "tides"):
        kind = str(t.get("type", "")).upper()
        if kind not in ("HIGH", "LOW") or "timestamp" not in t:
            continue
        dt = local_dt(t)
        if dt.date() in days_out:
            days_out[dt.date()].setdefault("tides", []).append((dt, kind, t.get("height")))
            n += 1
    if tides is not None and not n:
        print(f"  tides: couldn't read format, keys={list(((tides or {}).get('data') or {}).keys())}", file=sys.stderr)

    # --- Surfline's own hourly rating: best one in the morning window
    q = urllib.parse.urlencode({**common, "intervalHours": 1, "spotId": SURFLINE_SPOT_ID})
    rating = _safe_get(f"{base}/spots/forecasts/rating?{q}", headers)
    n = 0
    for r in _series(rating, "rating"):
        if "timestamp" not in r:
            continue
        dt = local_dt(r)
        info = r.get("rating") if isinstance(r.get("rating"), dict) else r
        val, key = info.get("value"), info.get("key")
        if dt.date() in days_out and in_window(dt) and val is not None:
            day = days_out[dt.date()]
            if val > day.get("rating_val", -1):
                day["rating_val"], day["rating"] = val, _rating_word(key)
            n += 1
    if rating is not None and not n:
        print(f"  rating: couldn't read format, keys={list(((rating or {}).get('data') or {}).keys())}", file=sys.stderr)

    # --- forecaster notes for the region: headline + Day to watch star
    cond = None
    for path in ("regions/forecasts/conditions", "spots/forecasts/conditions"):
        for dd in (days, 10, 7, 5, 3):
            for cache in (True, False):
                params = {"subregionId": SURFLINE_SUBREGION_ID, "days": dd}
                if path.startswith("spots"):
                    params = {"spotId": SURFLINE_SPOT_ID, "days": dd}
                if cache:
                    params["cacheEnabled"] = "true"
                try:
                    cond = get_json(f"{base}/{path}?{urllib.parse.urlencode(params)}", headers=headers)
                    print(f"  conditions: ok via {path} days={dd}")
                    break
                except Exception as e:
                    last = e
            if cond is not None:
                break
        if cond is not None:
            break
    if cond is None:
        print(f"  (optional) forecaster notes unavailable: {last}", file=sys.stderr)
    n = 0
    for c in _series(cond, "conditions"):
        dte = None
        if c.get("forecastDay"):
            try:
                dte = date.fromisoformat(str(c["forecastDay"])[:10])
            except ValueError:
                pass
        if dte is None and "timestamp" in c:
            dte = local_dt(c).date()
        if dte not in days_out:
            continue
        day = days_out[dte]
        day["star"] = bool(c.get("dayToWatch") or c.get("isDayToWatch") or c.get("highlight"))
        head = c.get("headline") or (c.get("am") or {}).get("headline") or c.get("observation")
        if head:
            day["headline"] = str(head).strip()
        n += 1
    if cond is not None and not n:
        print(f"  conditions: couldn't read format, keys={list(((cond or {}).get('data') or {}).keys())}", file=sys.stderr)


# ----------------------------------------------------------------------------
# Open-Meteo (days 7-16 outlook, and backup if Surfline is down)
# ----------------------------------------------------------------------------
def fetch_open_meteo():
    common = {"latitude": LAT, "longitude": LON, "timezone": "America/Los_Angeles",
              "forecast_days": FORECAST_DAYS}
    full_vars = ["swell_wave_height", "swell_wave_period", "swell_wave_direction",
                 "secondary_swell_wave_height", "secondary_swell_wave_period",
                 "secondary_swell_wave_direction", "wave_height"]
    basic_vars = full_vars[:3] + ["wave_height"]
    marine = None
    for vars_ in (full_vars, basic_vars):
        try:
            q = urllib.parse.urlencode({**common, "hourly": ",".join(vars_), "length_unit": "imperial"})
            marine = get_json(f"https://marine-api.open-meteo.com/v1/marine?{q}")
            break
        except urllib.error.HTTPError as e:
            print(f"  Open-Meteo marine HTTP {e.code}, trying fewer fields", file=sys.stderr)
    if marine is None:
        raise RuntimeError("Open-Meteo marine unavailable")

    q = urllib.parse.urlencode({**common, "hourly": "wind_speed_10m,wind_direction_10m",
                                "wind_speed_unit": "mph"})
    wx = get_json(f"https://api.open-meteo.com/v1/forecast?{q}")

    mh, wh = marine["hourly"], wx["hourly"]
    wind_by_time = {t: (s, d) for t, s, d in zip(wh["time"], wh["wind_speed_10m"], wh["wind_direction_10m"])}

    days_out = {}
    for i, t in enumerate(mh["time"]):
        dt = datetime.fromisoformat(t)
        if not in_window(dt):
            continue
        h = mh.get("swell_wave_height", [None])[i]
        p = mh.get("swell_wave_period", [None])[i]
        d = mh.get("swell_wave_direction", [None])[i]
        if h is None:
            continue
        swells = [(h, p, d)]
        if "secondary_swell_wave_height" in mh:
            h2 = mh["secondary_swell_wave_height"][i]
            if h2:
                swells.append((h2, mh["secondary_swell_wave_period"][i], mh["secondary_swell_wave_direction"][i]))
        # Rough open-ocean -> breaking height at HB: longer period swells show bigger on the sand.
        est = max((sh * min(max((sp or 8) / 10.0, 0.7), 1.6) for sh, sp, _ in swells if sh), default=0)
        day = days_out.setdefault(dt.date(), {"surf_min": 0, "surf_max": 0, "swells": [], "winds": [],
                                             "human": "", "source": "open-meteo"})
        if est >= day["surf_max"]:
            day["surf_max"] = est
            day["surf_min"] = max(est - 1, 0)
            day["swells"] = swells
        ws, wd = wind_by_time.get(t, (None, None))
        day["winds"].append({"hour": dt.hour, "mph": ws, "deg": wd, "type": None})
    return days_out


# ----------------------------------------------------------------------------
# rate + write
# ----------------------------------------------------------------------------
def fmt_range(lo, hi, approx=False, plus=False):
    lo, hi = int(round(lo)), int(round(hi))
    if hi <= 0:
        return "flat"
    s = f"{hi}ft" if lo >= hi or lo <= 0 and hi <= 1 else f"{lo}–{hi}ft"
    if plus:
        s += "+"
    return ("~" + s) if approx else s


def rate_day(d, day):
    approx = day["source"] != "surfline"
    clean_hours = sorted({w["hour"] for w in day["winds"] if wind_is_good(w["mph"], w["deg"], w["type"])})
    run = longest_run(clean_hours)          # longest stretch of clean hours in a row
    good_wind = len(run) >= 2              # at least two clean hours back to back
    combo, pair = is_combo(day["swells"])
    big_enough = day["surf_max"] >= MIN_GOOD_FT

    if big_enough and good_wind and combo:
        tier, emoji, word = "best", "🟠", "Best"
    elif big_enough and good_wind:
        tier, emoji, word = "good", "🟢", "Good"
    elif big_enough:  # the size is there but the wind isn't: blue
        tier, emoji, word = "other", "🔵", "Poor"
    else:
        tier, emoji, word = "other", "⚪", ""

    size = fmt_range(day["surf_min"], day["surf_max"], approx, day.get("plus", False))
    clean = (" · " + _hours(run[0], run[-1] + 1)) if good_wind else ""
    star = " ⭐" if day.get("star") else ""
    title = (f"{emoji} {size} {word}".strip() + star + (" · combo" if combo else "")
             + (clean if tier != "other" else ""))
    title = " ".join(title.split())

    # details for the event notes
    am = [w for w in day["winds"] if w["hour"] <= 8] or day["winds"]
    lines = [
        f"{SPOT_NAME} · {d.strftime('%a %b %-d')}",
        f"Surf (5–11am): {size}" + (f" – {day['human']}" if day.get("human") else ""),
        "Swells: " + ", ".join(f"{s[0]:.1f}ft {s[1] or '?'}s {compass(s[2])}" for s in
                               sorted(day["swells"], key=lambda s: -(s[0] or 0))[:3]) if day["swells"] else "Swells: –",
        "Early wind: " + (wind_label(am[0]["mph"], am[0]["deg"], am[0]["type"]) if am else "?"),
        f"Combo swell: {'yes' if combo else 'no'}",
        *([f"Surfline rating (AM): {day['rating']}"] if day.get("rating") else []),
        *([f"Tides: " + " · ".join(f"{k.title()} {h:.1f}ft {t.strftime('%-I:%M%p').lower()}"
                                  for t, k, h in sorted(day['tides']) if h is not None)] if day.get("tides") else []),
        *(["⭐ Surfline Day to watch"] if day.get("star") else []),
        *([f"Forecaster: {day['headline']}"] if day.get("headline") else []),
        "Source: " + ("Surfline" if not approx else "Open-Meteo outlook (rough, firms up within ~6 days)"),
        f"Updated {datetime.now(TZ).strftime('%b %-d, %-I:%M')}{datetime.now(TZ).strftime('%p').lower()}",
        SURFLINE_URL,
    ]
    return {"date": d.isoformat(), "tier": tier, "title": title, "notes": "\n".join(lines)}


def longest_run(hours):
    best, cur = [], []
    for h in hours:
        cur = cur + [h] if cur and h == cur[-1] + 1 else [h]
        if len(cur) > len(best):
            best = cur
    return best


def _hours(a, b):
    def h(x):
        if x == 12:
            return "noon"
        return f"{x - 12 if x > 12 else x}{'am' if x < 12 else 'pm'}"
    return f"clean {h(a)}–{h(b)}"


def ics_escape(s):
    return s.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def fold(line):
    """RFC 5545: lines over 75 octets get folded."""
    b = line.encode("utf-8")
    if len(b) <= 75:
        return line
    out, cur = [], b""
    for ch in line:
        c = ch.encode("utf-8")
        if len(cur) + len(c) > (75 if not out else 74):
            out.append(cur.decode("utf-8"))
            cur = b""
        cur += c
    out.append(cur.decode("utf-8"))
    return "\r\n ".join(out)


def build_ics(events, name):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//surfcal//HB//EN", "CALSCALE:GREGORIAN",
             "METHOD:PUBLISH", f"X-WR-CALNAME:{name}", "X-WR-TIMEZONE:America/Los_Angeles",
             "REFRESH-INTERVAL;VALUE=DURATION:PT3H", "X-PUBLISHED-TTL:PT3H"]
    for e in events:
        d = date.fromisoformat(e["date"])
        lines += ["BEGIN:VEVENT",
                  f"UID:surf-hb-{d.strftime('%Y%m%d')}{e.get('uid_suffix', '')}@surfcal",  # stable per day
                  f"DTSTAMP:{stamp}", f"LAST-MODIFIED:{stamp}",
                  f"DTSTART;VALUE=DATE:{d.strftime('%Y%m%d')}",
                  f"DTEND;VALUE=DATE:{(d + timedelta(days=1)).strftime('%Y%m%d')}",
                  f"SUMMARY:{ics_escape(e['title'])}",
                  f"DESCRIPTION:{ics_escape(e['notes'])}",
                  f"URL:{SURFLINE_URL}",
                  "TRANSP:TRANSPARENT",  # don't show you as busy
                  "END:VEVENT"]
    lines.append("END:VCALENDAR")
    return "\r\n".join(fold(l) for l in lines) + "\r\n"


def main(surfline=None, outlook=None):
    today = datetime.now(TZ).date()
    if surfline is None:
        try:
            surfline = fetch_surfline()
            print(f"Surfline: {len(surfline)} days")
        except Exception as e:
            print(f"Surfline failed ({e}); using Open-Meteo for everything", file=sys.stderr)
            surfline = {}
    if outlook is None:
        try:
            outlook = fetch_open_meteo()
            print(f"Open-Meteo: {len(outlook)} days")
        except Exception as e:
            print(f"Open-Meteo failed ({e})", file=sys.stderr)
            outlook = {}
    if not surfline and not outlook:
        print("No forecast data at all - leaving the existing calendar untouched.", file=sys.stderr)
        sys.exit(1)

    merged = dict(outlook)
    merged.update(surfline)  # Surfline wins wherever it has the day
    fresh = {d.isoformat(): rate_day(d, merged[d]) for d in sorted(merged) if d >= today}

    os.makedirs(OUT_DIR, exist_ok=True)
    hist_path = os.path.join(OUT_DIR, "history.json")
    history = {}
    if os.path.exists(hist_path):
        with open(hist_path) as f:
            history = json.load(f)
    history.update(fresh)
    cutoff = (today - timedelta(days=KEEP_HISTORY_DAYS)).isoformat()
    history = {k: v for k, v in sorted(history.items()) if k >= cutoff}
    with open(hist_path, "w") as f:
        json.dump(history, f, indent=1, ensure_ascii=False)

    events = list(history.values())
    if TOKEN_PROBLEM:
        print(f"WARNING: {TOKEN_PROBLEM}", file=sys.stderr)
        notice = {"date": today.isoformat(), "tier": "notice",
                  "title": "🔑 Surfline login expired – update token",
                  "notes": f"{TOKEN_PROBLEM}. Showing the free 6-day forecast + outlook until it's fixed.\n"
                           "Fix: grab a fresh access_token from surfline.com and paste it into the repo's "
                           "Settings → Secrets → Actions → SURFLINE_TOKEN. See README."}
        events = events + [dict(notice, uid_suffix="-login")]
    feeds = {
        "surf.ics": (events, f"🌊 Surf · {SPOT_NAME}"),
        "surf-best.ics": ([e for e in events if e["tier"] == "best"], "🟠 Surf · Best"),
        "surf-good.ics": ([e for e in events if e["tier"] == "good"], "🟢 Surf · Good"),
        "surf-other.ics": ([e for e in events if e["tier"] == "other"], "⚪ Surf · Other"),
    }
    for fname, (evs, cal_name) in feeds.items():
        with open(os.path.join(OUT_DIR, fname), "w", newline="") as f:
            f.write(build_ics(evs, cal_name))

    for k in sorted(fresh):
        print(f"  {k}  {fresh[k]['title']}")


if __name__ == "__main__":
    main()
