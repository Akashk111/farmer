"""Automated live synchronization, status labeling, and AI advisory engine.

Coordinates:
- AGMARKNET / data.gov.in market price sync every 30 minutes (Resource 9ef84268-d588-465a-a308-a864a43d0070)
- Open-Meteo live weather & 7-day forecast sync every 15 minutes for Karnataka districts
- Observed rainfall persistence (2021-2025 HISTORICAL, 2026 LIVE YTD)
- Live AI Farming Assistant recalculating crop suitability, irrigation, and alerts
- Background daemon thread for local/long-running servers + staleness-triggered sync for Vercel serverless
"""
from __future__ import annotations

import json
import threading
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional

from backend.live_market import (
    AGMARKNET_RESOURCE_ID,
    fetch_live_agmarknet_prices,
    sync_live_market_prices_to_db,
)
from backend.live_weather import (
    fetch_historical_year_rainfall,
    get_live_district_weather,
    load_district_centroids,
)
from backend.models import Crop, MarketPrice, RainfallData, SoilData, SyncStatus, db
from backend.scoring import calculate_crop_suitability

MARKET_SYNC_INTERVAL_SEC = 1800  # 30 minutes
WEATHER_SYNC_INTERVAL_SEC = 900  # 15 minutes

_SCHEDULER_LOCK = threading.Lock()
_SCHEDULER_STARTED = False


def _utc_now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _iso_utc(dt: Optional[datetime]) -> Optional[str]:
    if not dt:
        return None
    return dt.strftime("%Y-%m-%d %H:%M:%S UTC")


def _get_or_create_sync(feed_name: str, source_name: str = "") -> SyncStatus:
    row = SyncStatus.query.filter_by(feed_name=feed_name).first()
    if not row:
        row = SyncStatus(feed_name=feed_name, source_name=source_name, status_label="UNAVAILABLE", payload_json="{}")
        db.session.add(row)
        db.session.commit()
    return row


def _is_stale(row: Optional[SyncStatus], interval_sec: int) -> bool:
    if not row or not row.last_sync_at:
        return True
    age = (_utc_now() - row.last_sync_at).total_seconds()
    return age >= interval_sec


def sync_market_prices(
    api_key: str,
    allow_network: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Sync Karnataka AGMARKNET mandi records with retry and duplicate prevention."""
    feed = _get_or_create_sync(
        "agmarknet_market",
        f"AGMARKNET data.gov.in ({AGMARKNET_RESOURCE_ID})",
    )
    if not force and not _is_stale(feed, MARKET_SYNC_INTERVAL_SEC) and feed.payload_json not in ("", "{}"):
        try:
            cached = json.loads(feed.payload_json)
            cached["from_db_cache"] = True
            return cached
        except Exception:
            pass

    now = _utc_now()
    existing_db_count = MarketPrice.query.filter_by(is_live=True).count()
    existing_any_count = MarketPrice.query.count()

    if not api_key or not allow_network:
        # Preserve previous valid data if any exists; never fabricate live prices
        latest_row = MarketPrice.query.order_by(MarketPrice.recorded_date.desc()).first()
        status = "DELAYED" if existing_db_count > 0 else "UNAVAILABLE"
        reason = (
            "DATA_GOV_IN_API_KEY is not configured on the server."
            if not api_key
            else "Live external AGMARKNET requests are disabled in offline/test mode."
        )
        feed.last_sync_at = now
        feed.status_label = status
        feed.error_message = reason
        db.session.commit()
        return {
            "status_label": status,
            "is_live": False,
            "records_synced": 0,
            "total_db_records": existing_any_count,
            "latest_record_date": latest_row.recorded_date.isoformat() if latest_row else None,
            "last_sync_at": _iso_utc(feed.last_sync_at),
            "last_success_at": _iso_utc(feed.last_success_at),
            "source": feed.source_name,
            "error": reason,
        }

    # Attempt with 1 automatic retry on transient upstream error
    result: dict[str, Any] = {}
    for attempt in range(2):
        result = fetch_live_agmarknet_prices(
            api_key=api_key,
            state_filter="Karnataka",
            limit=100,
            allow_network=allow_network,
            force_refresh=True,
        )
        if result.get("available") and result.get("records"):
            break
        if attempt == 0:
            time.sleep(0.5)

    feed.last_sync_at = now
    if result.get("available") and result.get("records"):
        records = result["records"]
        inserted = sync_live_market_prices_to_db(records)
        latest_date = result.get("latest_arrival_date")
        # Determine LIVE vs DELAYED based on arrival date freshness (<= 2 days)
        status_label = "LIVE"
        if latest_date:
            try:
                dt_arr = date.fromisoformat(latest_date[:10])
                if (date.today() - dt_arr).days > 2:
                    status_label = "DELAYED"
            except ValueError:
                pass
        snapshot = {
            "status_label": status_label,
            "is_live": True,
            "records_synced": inserted,
            "fetched_count": len(records),
            "total_db_records": MarketPrice.query.count(),
            "latest_record_date": latest_date,
            "last_sync_at": _iso_utc(now),
            "last_success_at": _iso_utc(now),
            "source": feed.source_name,
            "error": None,
        }
        feed.status_label = status_label
        feed.last_success_at = now
        feed.records_synced = inserted
        feed.latest_record_date = latest_date
        feed.error_message = None
        feed.payload_json = json.dumps(snapshot)
        db.session.commit()
        return snapshot

    # Upstream failed: preserve previous valid DB records & payload
    latest_row = MarketPrice.query.order_by(MarketPrice.recorded_date.desc()).first()
    fallback_status = "DELAYED" if existing_db_count > 0 else "UNAVAILABLE"
    err_msg = result.get("reason") or "AGMARKNET upstream temporarily unavailable; preserving previous valid data."
    feed.status_label = fallback_status
    feed.error_message = err_msg
    db.session.commit()
    return {
        "status_label": fallback_status,
        "is_live": False,
        "records_synced": 0,
        "total_db_records": existing_any_count,
        "latest_record_date": latest_row.recorded_date.isoformat() if latest_row else None,
        "last_sync_at": _iso_utc(now),
        "last_success_at": _iso_utc(feed.last_success_at),
        "source": feed.source_name,
        "error": err_msg,
    }


def _persist_observed_rainfall(district: str, year: int, archive_res: dict[str, Any]) -> int:
    """Persist observed monthly rainfall into RainfallData without duplicates."""
    if not archive_res.get("available") or not archive_res.get("months"):
        return 0
    saved = 0
    for m in archive_res["months"]:
        m_num = int(m.get("month") or 0)
        if m_num < 1 or m_num > 12:
            continue
        rain_mm = m.get("rainfall_mm")
        if rain_mm is None:
            continue
        existing = RainfallData.query.filter_by(district=district, year=year, month=m_num).first()
        season = "Kharif" if 6 <= m_num <= 9 else ("Rabi" if m_num >= 10 or m_num <= 2 else "Summer")
        if existing:
            existing.rainfall_mm = float(rain_mm)
            existing.rainy_days = m.get("rainy_days")
            existing.avg_temp_c = m.get("avg_temp_c")
            existing.data_source = archive_res.get("source") or "Open-Meteo Historical Archive (ERA5)"
            existing.last_updated = date.today()
        else:
            db.session.add(
                RainfallData(
                    district=district,
                    year=year,
                    month=m_num,
                    season=season,
                    rainfall_mm=float(rain_mm),
                    normal_rainfall_mm=None,
                    rainy_days=m.get("rainy_days"),
                    avg_temp_c=m.get("avg_temp_c"),
                    data_source=archive_res.get("source") or "Open-Meteo Historical Archive (ERA5)",
                    last_updated=date.today(),
                )
            )
            saved += 1
    db.session.commit()
    return saved


def sync_district_weather(
    district: str,
    datasets_folder: str,
    openweather_api_key: str = "",
    allow_network: bool = True,
    force: bool = False,
) -> dict[str, Any]:
    """Sync live Open-Meteo weather + 7-day forecast + current-year observed rainfall."""
    clean_dist = (district or "Bengaluru Urban").strip()
    feed_key = f"open_meteo_weather:{clean_dist}"
    feed = _get_or_create_sync(feed_key, "Open-Meteo Live & Archive API")

    if not force and not _is_stale(feed, WEATHER_SYNC_INTERVAL_SEC) and feed.payload_json not in ("", "{}"):
        try:
            cached = json.loads(feed.payload_json)
            cached["from_db_cache"] = True
            return cached
        except Exception:
            pass

    now = _utc_now()
    if not allow_network:
        # Preserve previous valid snapshot if present
        if feed.payload_json not in ("", "{}"):
            try:
                prev = json.loads(feed.payload_json)
                prev["weather_status_label"] = "DELAYED"
                prev["last_sync_at"] = _iso_utc(now)
                return prev
            except Exception:
                pass
        return {
            "weather_status_label": "UNAVAILABLE",
            "forecast_status_label": "UNAVAILABLE",
            "rainfall_status_label": "UNAVAILABLE",
            "district": clean_dist,
            "available": False,
            "forecast_7d": [],
            "last_sync_at": _iso_utc(now),
            "last_success_at": _iso_utc(feed.last_success_at),
            "error": "Live external weather calls are disabled in test/offline mode.",
        }

    # Retry once on transient failure
    live_w: dict[str, Any] = {}
    for attempt in range(2):
        live_w = get_live_district_weather(
            clean_dist,
            datasets_folder=datasets_folder,
            openweather_api_key=openweather_api_key,
            allow_network=allow_network,
        )
        if live_w.get("available"):
            break
        if attempt == 0:
            time.sleep(0.4)

    cur_year = date.today().year
    rain_ytd = fetch_historical_year_rainfall(
        clean_dist, cur_year, datasets_folder=datasets_folder, allow_network=allow_network
    )
    if rain_ytd.get("available"):
        _persist_observed_rainfall(clean_dist, cur_year, rain_ytd)

    feed.last_sync_at = now
    if live_w.get("available"):
        forecast_list = live_w.get("forecast_7d") or []
        rain_label = "LIVE" if rain_ytd.get("available") else ("DELAYED" if RainfallData.query.filter_by(district=clean_dist, year=cur_year).count() > 0 else "UNAVAILABLE")
        snapshot = {
            "weather_status_label": "LIVE",
            "forecast_status_label": "FORECAST" if forecast_list else "UNAVAILABLE",
            "rainfall_status_label": rain_label,
            "district": clean_dist,
            "available": True,
            "provider": live_w.get("provider"),
            "observation_time": live_w.get("observation_time"),
            "temperature_c": live_w.get("temperature_c"),
            "humidity_pct": live_w.get("humidity_pct"),
            "precipitation_mm": live_w.get("precipitation_mm"),
            "wind_speed_kmh": live_w.get("wind_speed_kmh"),
            "condition": live_w.get("condition"),
            "condition_icon": live_w.get("condition_icon"),
            "forecast_7d": forecast_list,
            "ytd_rainfall": {
                "year": cur_year,
                "ytd_total_mm": rain_ytd.get("ytd_total_mm"),
                "ytd_rainy_days": rain_ytd.get("ytd_rainy_days"),
                "latest_observation_date": rain_ytd.get("latest_observation_date"),
                "months": rain_ytd.get("months") or [],
                "source": rain_ytd.get("source"),
            },
            "last_sync_at": _iso_utc(now),
            "last_success_at": _iso_utc(now),
            "error": None,
        }
        feed.status_label = "LIVE"
        feed.last_success_at = now
        feed.records_synced = len(forecast_list) + 1
        feed.latest_record_date = rain_ytd.get("latest_observation_date") or date.today().isoformat()
        feed.error_message = None
        feed.payload_json = json.dumps(snapshot)
        db.session.commit()
        return snapshot

    # Failed: preserve previous valid payload if available
    err = live_w.get("error") or "Open-Meteo temporarily unreachable."
    if feed.payload_json not in ("", "{}"):
        try:
            prev = json.loads(feed.payload_json)
            prev["weather_status_label"] = "DELAYED"
            prev["error"] = err
            prev["last_sync_at"] = _iso_utc(now)
            feed.status_label = "DELAYED"
            feed.error_message = err
            db.session.commit()
            return prev
        except Exception:
            pass

    feed.status_label = "UNAVAILABLE"
    feed.error_message = err
    db.session.commit()
    return {
        "weather_status_label": "UNAVAILABLE",
        "forecast_status_label": "UNAVAILABLE",
        "rainfall_status_label": "UNAVAILABLE",
        "district": clean_dist,
        "available": False,
        "forecast_7d": [],
        "last_sync_at": _iso_utc(now),
        "last_success_at": _iso_utc(feed.last_success_at),
        "error": err,
    }


def compute_live_ai_advisory(
    district: str,
    weather_snap: dict[str, Any],
    market_rows: list[MarketPrice],
) -> dict[str, Any]:
    """Recalculate crop suitability, irrigation advice, and alerts from live weather + market data."""
    soil_row = SoilData.query.filter_by(district=district).first()
    soil_type = soil_row.dominant_soil_type if soil_row else "Red Loamy"
    soil_ph = float(soil_row.soil_ph) if soil_row and soil_row.soil_ph is not None else 6.5

    temp_c = weather_snap.get("temperature_c")
    humidity = weather_snap.get("humidity_pct")
    precip_now = weather_snap.get("precipitation_mm") or 0.0
    wind_kmh = weather_snap.get("wind_speed_kmh") or 0.0
    forecast_7d = weather_snap.get("forecast_7d") or []
    forecast_rain_7d = round(sum(float(d.get("rain_mm") or 0.0) for d in forecast_7d), 1)

    cur_month = date.today().month
    season = "Kharif" if 6 <= cur_month <= 9 else ("Rabi" if cur_month >= 10 or cur_month <= 2 else "Summer")

    # Estimate seasonal rainfall for scoring from YTD or historical district normals
    ytd_rain = ((weather_snap.get("ytd_rainfall") or {}).get("ytd_total_mm"))
    hist_rain_rows = RainfallData.query.filter_by(district=district, season=season).all()
    hist_season_rain = sum(float(r.rainfall_mm or 0.0) for r in hist_rain_rows[:4]) if hist_rain_rows else 650.0
    effective_rain = max(float(ytd_rain or 0.0), hist_season_rain, 450.0)

    farm_inputs = {
        "district": district,
        "soil_type": soil_type,
        "soil_ph": soil_ph,
        "season": season,
        "water_availability": "High" if forecast_rain_7d >= 35 or effective_rain >= 900 else ("Medium" if effective_rain >= 550 else "Low"),
        "expected_rainfall_mm": effective_rain,
        "historical_rainfall_mm": hist_season_rain,
        "temp_c": float(temp_c) if temp_c is not None else 27.0,
    }
    weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}

    crops = Crop.query.all()
    scored: list[dict[str, Any]] = []
    for c in crops:
        res = calculate_crop_suitability(c, farm_inputs, weights)
        scored.append(
            {
                "crop_id": c.id,
                "crop_name": c.crop_name,
                "score": round(float(res["final_score"]), 1),
                "suitability_tier": res["suitability_label"],
                "water_requirement": c.water_requirement,
                "reason": (
                    f"{res['explanation_en']} "
                    f"(Evaluated for {district} at {farm_inputs['temp_c']:.1f}°C with {forecast_rain_7d} mm 7-day forecast rain.)"
                ),
            }
        )
    scored.sort(key=lambda x: x["score"], reverse=True)
    top_crops = scored[:3]

    # Irrigation suggestion
    if forecast_rain_7d >= 40 or precip_now >= 5.0:
        irrigation_msg = f"Hold scheduled irrigation — {forecast_rain_7d} mm rainfall is forecast over the next 7 days in {district}."
    elif forecast_rain_7d >= 15:
        irrigation_msg = f"Light supplemental irrigation only — {forecast_rain_7d} mm expected this week; monitor topsoil moisture."
    else:
        irrigation_msg = f"Schedule drip or furrow irrigation — low 7-day forecast rainfall ({forecast_rain_7d} mm) in {district}."

    # Weather-related farming alerts
    alerts: list[dict[str, str]] = []
    if forecast_rain_7d >= 60 or precip_now >= 15:
        alerts.append({"level": "warning", "title": "Heavy Rain & Drainage Alert", "detail": f"Ensure field drainage channels are clear ({forecast_rain_7d} mm 7-day forecast)."})
    if temp_c is not None and float(temp_c) >= 35.0:
        alerts.append({"level": "danger", "title": "Heat Stress Advisory", "detail": f"Current temperature {temp_c}°C; irrigate early morning or late evening."})
    if wind_kmh >= 25.0:
        alerts.append({"level": "info", "title": "High Wind Advisory", "detail": f"Wind speed at {wind_kmh} km/h; postpone foliar spraying."})
    if not alerts:
        alerts.append({"level": "success", "title": "Favorable Field Conditions", "detail": f"Weather conditions in {district} are stable for routine field operations."})

    # Market insight from latest verified records
    market_note = "No recent mandi records available for price-weighted guidance."
    if market_rows:
        best_m = max(market_rows, key=lambda r: float(r.modal_price_inr_qtl or 0.0))
        market_note = (
            f"Highest latest modal price: {best_m.crop_name} at {best_m.market_name} "
            f"(₹{int(best_m.modal_price_inr_qtl or 0)}/Qtl on {best_m.recorded_date.isoformat()})."
        )

    return {
        "district": district,
        "season": season,
        "soil_profile": f"{soil_type} (pH {soil_ph:.1f})",
        "top_crops": top_crops,
        "irrigation_suggestion": irrigation_msg,
        "alerts": alerts,
        "market_insight": market_note,
        "calculated_at_utc": _iso_utc(_utc_now()),
    }


def get_live_dashboard_snapshot(
    district: str,
    datasets_folder: str,
    api_key: str = "",
    openweather_api_key: str = "",
    allow_network: bool = True,
    force_sync: bool = False,
) -> dict[str, Any]:
    """Return unified live snapshot; automatically syncs stale feeds (>=15m weather, >=30m market)."""
    market_sync = sync_market_prices(api_key=api_key, allow_network=allow_network, force=force_sync)
    weather_sync = sync_district_weather(
        district=district,
        datasets_folder=datasets_folder,
        openweather_api_key=openweather_api_key,
        allow_network=allow_network,
        force=force_sync,
    )

    # Query latest DB market rows for district (fallback to Karnataka latest if district has none)
    dist_market = (
        MarketPrice.query.filter(MarketPrice.district.ilike(f"%{district}%"))
        .order_by(MarketPrice.recorded_date.desc())
        .limit(8)
        .all()
    )
    if not dist_market:
        dist_market = MarketPrice.query.order_by(MarketPrice.recorded_date.desc()).limit(8).all()

    market_list = [
        {
            "crop_name": m.crop_name,
            "market_name": m.market_name,
            "district": m.district,
            "min_price": m.min_price_inr_qtl,
            "max_price": m.max_price_inr_qtl,
            "modal_price": m.modal_price_inr_qtl,
            "recorded_date": m.recorded_date.isoformat(),
            "data_source": m.data_source,
            "is_live": bool(m.is_live),
        }
        for m in dist_market
    ]

    ai_advisory = compute_live_ai_advisory(district, weather_sync, dist_market)

    return {
        "district": district,
        "status_labels": {
            "market": market_sync.get("status_label", "UNAVAILABLE"),
            "weather": weather_sync.get("weather_status_label", "UNAVAILABLE"),
            "forecast": weather_sync.get("forecast_status_label", "UNAVAILABLE"),
            "rainfall": weather_sync.get("rainfall_status_label", "UNAVAILABLE"),
        },
        "sync_meta": {
            "market_last_sync": market_sync.get("last_sync_at"),
            "market_last_success": market_sync.get("last_success_at"),
            "market_records_synced": market_sync.get("records_synced", 0),
            "market_latest_date": market_sync.get("latest_record_date"),
            "market_interval_min": 30,
            "weather_last_sync": weather_sync.get("last_sync_at"),
            "weather_last_success": weather_sync.get("last_success_at"),
            "weather_interval_min": 15,
            "market_error": market_sync.get("error"),
            "weather_error": weather_sync.get("error"),
        },
        "live_weather": weather_sync,
        "market_prices": market_list,
        "ai_advisory": ai_advisory,
    }


def start_background_sync_scheduler(app) -> None:
    """Start a lightweight background daemon thread for local/long-running Flask deployments."""
    global _SCHEDULER_STARTED
    with _SCHEDULER_LOCK:
        if _SCHEDULER_STARTED:
            return
        _SCHEDULER_STARTED = True

    def _loop() -> None:
        # Initial short delay so server finishes booting cleanly
        time.sleep(5)
        while True:
            try:
                with app.app_context():
                    allow_net = bool(app.config.get("ENABLE_LIVE_EXTERNAL_APIS", True))
                    api_key = app.config.get("DATA_GOV_IN_API_KEY", "")
                    ow_key = app.config.get("OPENWEATHER_API_KEY", "")
                    ds_folder = app.config.get("DATASETS_FOLDER", "")
                    sync_market_prices(api_key=api_key, allow_network=allow_net, force=False)
                    # Keep key agricultural hub districts warm every 15 minutes
                    for dist in ("Bengaluru Urban", "Dakshina Kannada", "Mysuru", "Belagavi", "Raichur"):
                        sync_district_weather(
                            district=dist,
                            datasets_folder=ds_folder,
                            openweather_api_key=ow_key,
                            allow_network=allow_net,
                            force=False,
                        )
            except Exception as exc:
                app.logger.warning("Background live sync iteration failed: %s", exc)
            time.sleep(300)  # Check every 5 minutes (market enforces 30m, weather enforces 15m)

    t = threading.Thread(target=_loop, name="ccp-live-sync-daemon", daemon=True)
    t.start()
