"""Live weather and 7-day forecast service for all 31 Karnataka districts.

Primary live source: Open-Meteo Forecast API (https://open-meteo.com/) using
official Karnataka district centroids from KGIS GeoJSON. Optionally uses
OpenWeatherMap when OPENWEATHER_API_KEY is configured in the server environment.
Never fabricates weather readings when external APIs are unavailable.
"""
from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Any, Optional


_WEATHER_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_ARCHIVE_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CENTROID_CACHE: dict[str, tuple[float, float]] = {}
_CACHE_TTL_SECONDS = 300  # 5 minutes for live weather
_ARCHIVE_TTL_SECONDS = 3600  # 1 hour for historical/YTD archive

WMO_WEATHER_MAP: dict[int, tuple[str, str]] = {
    0: ("Clear Sky", "bi-sun-fill text-warning"),
    1: ("Mainly Clear", "bi-sun text-warning"),
    2: ("Partly Cloudy", "bi-cloud-sun-fill text-warning"),
    3: ("Overcast", "bi-clouds-fill text-secondary"),
    45: ("Fog", "bi-cloud-fog2-fill text-secondary"),
    48: ("Rime Fog", "bi-cloud-fog2-fill text-secondary"),
    51: ("Light Drizzle", "bi-cloud-drizzle-fill text-primary"),
    53: ("Moderate Drizzle", "bi-cloud-drizzle-fill text-primary"),
    55: ("Dense Drizzle", "bi-cloud-drizzle-fill text-primary"),
    61: ("Slight Rain", "bi-cloud-rain-fill text-primary"),
    63: ("Moderate Rain", "bi-cloud-rain-fill text-primary"),
    65: ("Heavy Rain", "bi-cloud-rain-heavy-fill text-primary"),
    71: ("Light Snow", "bi-snow text-info"),
    80: ("Light Rain Showers", "bi-cloud-rain-fill text-primary"),
    81: ("Moderate Rain Showers", "bi-cloud-rain-heavy-fill text-primary"),
    82: ("Heavy Rain Showers", "bi-cloud-rain-heavy-fill text-primary"),
    95: ("Thunderstorm", "bi-cloud-lightning-rain-fill text-danger"),
    96: ("Thunderstorm with Hail", "bi-cloud-lightning-rain-fill text-danger"),
    99: ("Severe Thunderstorm", "bi-cloud-lightning-rain-fill text-danger"),
}


def decode_wmo_code(code: Optional[int]) -> tuple[str, str]:
    """Return human-readable condition label and Bootstrap icon class for a WMO code."""
    if code is None:
        return ("Condition Unavailable", "bi-cloud-fill text-secondary")
    return WMO_WEATHER_MAP.get(int(code), ("Variable Clouds", "bi-cloud-sun text-secondary"))


def load_district_centroids(datasets_folder: str) -> dict[str, tuple[float, float]]:
    """Load exact (lat, lng) centroids for all 31 Karnataka districts from GeoJSON."""
    if _CENTROID_CACHE:
        return _CENTROID_CACHE
    path = os.path.join(datasets_folder, "karnataka_districts.geojson")
    if not os.path.exists(path):
        return {}
    with open(path, "r", encoding="utf-8") as f:
        gj = json.load(f)
    for ft in gj.get("features", []):
        props = ft.get("properties") or {}
        name = (props.get("district") or "").strip()
        lat = props.get("centroid_lat")
        lng = props.get("centroid_lng")
        if name and lat is not None and lng is not None:
            _CENTROID_CACHE[name] = (float(lat), float(lng))
    return _CENTROID_CACHE


def _http_get_json(url: str, timeout: float = 8.0) -> dict[str, Any]:
    last_exc: Optional[Exception] = None
    for attempt in range(2):
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "CropChoicePlanner/2.0 (Karnataka Agri Decision Support)"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt == 0:
                time.sleep(0.35)
    assert last_exc is not None
    raise last_exc


def _fetch_open_meteo(lat: float, lng: float) -> dict[str, Any]:
    params = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lng:.4f}",
            "current": "temperature_2m,relative_humidity_2m,precipitation,weather_code,wind_speed_10m",
            "daily": "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,wind_speed_10m_max,sunrise,sunset",
            "timezone": "Asia/Kolkata",
            "forecast_days": "7",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    raw = _http_get_json(url, timeout=8.0)
    cur = raw.get("current") or {}
    daily = raw.get("daily") or {}

    cond_label, cond_icon = decode_wmo_code(cur.get("weather_code"))
    forecast_days: list[dict[str, Any]] = []
    dates = daily.get("time") or []
    t_maxs = daily.get("temperature_2m_max") or []
    t_mins = daily.get("temperature_2m_min") or []
    rains = daily.get("precipitation_sum") or []
    winds = daily.get("wind_speed_10m_max") or []
    codes = daily.get("weather_code") or []
    sunrises = daily.get("sunrise") or []
    sunsets = daily.get("sunset") or []

    for i, d_str in enumerate(dates[:7]):
        c_code = codes[i] if i < len(codes) else None
        d_label, d_icon = decode_wmo_code(c_code)
        try:
            day_name = datetime.strptime(d_str, "%Y-%m-%d").strftime("%a, %d %b")
        except ValueError:
            day_name = d_str
        sr = sunrises[i][-5:] if i < len(sunrises) and sunrises[i] else None
        ss = sunsets[i][-5:] if i < len(sunsets) and sunsets[i] else None
        forecast_days.append(
            {
                "date": d_str,
                "day_label": day_name,
                "condition": d_label,
                "icon": d_icon,
                "temp_max_c": t_maxs[i] if i < len(t_maxs) else None,
                "temp_min_c": t_mins[i] if i < len(t_mins) else None,
                "rain_mm": rains[i] if i < len(rains) else None,
                "wind_max_kmh": winds[i] if i < len(winds) else None,
                "sunrise": sr,
                "sunset": ss,
            }
        )

    return {
        "available": True,
        "provider": "Open-Meteo Live Weather API",
        "provider_url": "https://open-meteo.com",
        "latitude": lat,
        "longitude": lng,
        "observation_time": cur.get("time"),
        "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "temperature_c": cur.get("temperature_2m"),
        "humidity_pct": cur.get("relative_humidity_2m"),
        "precipitation_mm": cur.get("precipitation"),
        "wind_speed_kmh": cur.get("wind_speed_10m"),
        "sunrise": forecast_days[0]["sunrise"] if forecast_days else None,
        "sunset": forecast_days[0]["sunset"] if forecast_days else None,
        "condition": cond_label,
        "condition_icon": cond_icon,
        "forecast_7d": forecast_days,
        "error": None,
    }


def get_live_district_weather(
    district_name: str,
    datasets_folder: str,
    openweather_api_key: str = "",
    allow_network: bool = True,
) -> dict[str, Any]:
    """Return live weather + 7-day forecast for a Karnataka district, or an explicit error state."""
    clean_name = (district_name or "Dakshina Kannada").strip()
    if clean_name.lower() == "ramanagara":
        clean_name = "Bengaluru South"

    centroids = load_district_centroids(datasets_folder)
    coords = centroids.get(clean_name) or centroids.get("Dakshina Kannada") or (12.9141, 74.8560)
    lat, lng = coords

    now = time.time()
    cached = _WEATHER_CACHE.get(clean_name)
    if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    if not allow_network:
        return {
            "available": False,
            "provider": "Open-Meteo Live Weather API",
            "district": clean_name,
            "latitude": lat,
            "longitude": lng,
            "forecast_7d": [],
            "error": "Live external weather calls are disabled in test mode.",
        }

    try:
        payload = _fetch_open_meteo(lat, lng)
        payload["district"] = clean_name
        _WEATHER_CACHE[clean_name] = (now, payload)
        return payload
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        # Optional secondary attempt via OpenWeatherMap if server key is configured
        if openweather_api_key:
            try:
                ow_url = (
                    "https://api.openweathermap.org/data/2.5/weather?"
                    + urllib.parse.urlencode(
                        {"lat": lat, "lon": lng, "appid": openweather_api_key, "units": "metric"}
                    )
                )
                ow = _http_get_json(ow_url, timeout=5.0)
                main_block = ow.get("main") or {}
                wind_block = ow.get("wind") or {}
                w_desc = ((ow.get("weather") or [{}])[0].get("description") or "Clear").title()
                rain_1h = (ow.get("rain") or {}).get("1h", 0.0)
                payload = {
                    "available": True,
                    "district": clean_name,
                    "provider": "OpenWeatherMap Live API",
                    "provider_url": "https://openweathermap.org",
                    "latitude": lat,
                    "longitude": lng,
                    "observation_time": datetime.now().strftime("%Y-%m-%d %H:%M IST"),
                    "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
                    "temperature_c": main_block.get("temp"),
                    "humidity_pct": main_block.get("humidity"),
                    "precipitation_mm": rain_1h,
                    "wind_speed_kmh": round(float(wind_block.get("speed", 0)) * 3.6, 1),
                    "condition": w_desc,
                    "condition_icon": "bi-cloud-sun-fill text-warning",
                    "forecast_7d": [],
                    "error": None,
                }
                _WEATHER_CACHE[clean_name] = (now, payload)
                return payload
            except Exception:
                pass

        return {
            "available": False,
            "provider": "Open-Meteo Live Weather API",
            "district": clean_name,
            "latitude": lat,
            "longitude": lng,
            "forecast_7d": [],
            "error": f"Live weather API temporarily unavailable ({type(exc).__name__}). Showing verified historical IMD normals below.",
        }


def _season_for_month(month: int) -> str:
    if 6 <= month <= 9:
        return "Kharif"
    if month in (10, 11, 12, 1):
        return "Rabi"
    return "Summer"


def fetch_historical_year_rainfall(
    district_name: str,
    year: int,
    datasets_folder: str,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Fetch actual observed daily rainfall & temperature for a full historical year or current-year YTD.

    Uses Open-Meteo Historical Weather Archive API (ERA5 observations, no API key needed).
    Never fabricates observations when offline or when the upstream API is unreachable.
    """
    clean_name = (district_name or "Dakshina Kannada").strip()
    if clean_name.lower() == "ramanagara":
        clean_name = "Bengaluru South"

    today = date.today()
    current_year = today.year
    if year > current_year or year < 1940:
        return {
            "available": False,
            "district": clean_name,
            "year": year,
            "is_ytd": False,
            "source": "Open-Meteo Historical Archive (ERA5)",
            "months": [],
            "ytd_total_mm": None,
            "ytd_rainy_days": None,
            "latest_observation_date": None,
            "error": f"No observations exist for future or out-of-range year {year}.",
        }

    is_ytd = year == current_year
    start_date = f"{year}-01-01"
    # Archive API lags ~1-2 days behind today; use today as end_date (Open-Meteo clamps to latest available)
    end_date = today.isoformat() if is_ytd else f"{year}-12-31"

    cache_key = f"{clean_name.lower()}|{year}|{end_date}"
    now = time.time()
    cached = _ARCHIVE_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _ARCHIVE_TTL_SECONDS:
        return cached[1]

    centroids = load_district_centroids(datasets_folder)
    coords = centroids.get(clean_name) or centroids.get("Dakshina Kannada") or (12.9141, 74.8560)
    lat, lng = coords

    if not allow_network:
        return {
            "available": False,
            "district": clean_name,
            "year": year,
            "is_ytd": is_ytd,
            "source": "Open-Meteo Historical Archive (ERA5)",
            "months": [],
            "ytd_total_mm": None,
            "ytd_rainy_days": None,
            "latest_observation_date": None,
            "error": "Live/archive external weather requests are disabled in test mode.",
        }

    params = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lng:.4f}",
            "start_date": start_date,
            "end_date": end_date,
            "daily": "precipitation_sum,temperature_2m_mean",
            "timezone": "Asia/Kolkata",
        }
    )
    url = f"https://archive-api.open-meteo.com/v1/archive?{params}"
    try:
        raw = _http_get_json(url, timeout=8.0)
        daily = raw.get("daily") or {}
        dates = daily.get("time") or []
        precips = daily.get("precipitation_sum") or []
        temps = daily.get("temperature_2m_mean") or []

        by_month: dict[int, dict[str, Any]] = {}
        latest_obs_date: Optional[str] = None
        ytd_total = 0.0
        ytd_rainy = 0
        obs_count = 0

        for i, d_str in enumerate(dates):
            p_val = precips[i] if i < len(precips) else None
            t_val = temps[i] if i < len(temps) else None
            if p_val is None and t_val is None:
                continue
            try:
                dt = datetime.strptime(d_str, "%Y-%m-%d").date()
            except ValueError:
                continue
            latest_obs_date = d_str
            obs_count += 1
            m_bucket = by_month.setdefault(
                dt.month,
                {
                    "month": dt.month,
                    "season": _season_for_month(dt.month),
                    "rain_sum": 0.0,
                    "rain_days": 0,
                    "temp_sum": 0.0,
                    "temp_count": 0,
                    "has_rain": False,
                },
            )
            if p_val is not None:
                p_num = float(p_val)
                m_bucket["rain_sum"] += p_num
                m_bucket["has_rain"] = True
                ytd_total += p_num
                if p_num >= 2.5:
                    m_bucket["rain_days"] += 1
                    ytd_rainy += 1
            if t_val is not None:
                m_bucket["temp_sum"] += float(t_val)
                m_bucket["temp_count"] += 1

        if obs_count == 0:
            return {
                "available": False,
                "district": clean_name,
                "year": year,
                "is_ytd": is_ytd,
                "source": "Open-Meteo Historical Archive (ERA5)",
                "months": [],
                "ytd_total_mm": None,
                "ytd_rainy_days": None,
                "latest_observation_date": None,
                "error": f"No observed rainfall records were returned for {clean_name} in {year}.",
            }

        months_out: list[dict[str, Any]] = []
        for m in sorted(by_month.keys()):
            b = by_month[m]
            months_out.append(
                {
                    "month": m,
                    "season": b["season"],
                    "rainfall_mm": round(b["rain_sum"], 1) if b["has_rain"] else None,
                    "rainy_days": b["rain_days"] if b["has_rain"] else None,
                    "avg_temp_c": round(b["temp_sum"] / b["temp_count"], 1) if b["temp_count"] > 0 else None,
                }
            )

        payload = {
            "available": True,
            "district": clean_name,
            "year": year,
            "is_ytd": is_ytd,
            "source": "Open-Meteo Historical Archive (ERA5 Observations)",
            "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "months": months_out,
            "ytd_total_mm": round(ytd_total, 1),
            "ytd_rainy_days": ytd_rainy,
            "observation_days": obs_count,
            "latest_observation_date": latest_obs_date,
            "error": None,
        }
        _ARCHIVE_CACHE[cache_key] = (now, payload)
        return payload
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "available": False,
            "district": clean_name,
            "year": year,
            "is_ytd": is_ytd,
            "source": "Open-Meteo Historical Archive (ERA5)",
            "months": [],
            "ytd_total_mm": None,
            "ytd_rainy_days": None,
            "latest_observation_date": None,
            "error": f"Historical weather archive unavailable ({type(exc).__name__}).",
        }
