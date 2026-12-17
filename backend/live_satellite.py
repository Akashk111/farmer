"""Live Farm Monitoring: Real Sentinel-2 L2A satellite imagery metadata via Microsoft Planetary Computer STAC
and real soil moisture / solar radiation vegetation indicators via Open-Meteo.

Never fabricates satellite imagery, acquisition dates, or cloud coverage, and never labels older scenes as LIVE.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

STAC_SEARCH_URL = "https://planetarycomputer.microsoft.com/api/stac/v1/search"


def fetch_sentinel2_scenes(
    lat: float,
    lng: float,
    limit: int = 6,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Fetch real Sentinel-2 L2A satellite scenes covering (lat, lng) from Planetary Computer STAC."""
    if not allow_network:
        return {
            "available": False,
            "status_badge": "OFFLINE",
            "provider": "Microsoft Planetary Computer STAC (Sentinel-2 L2A)",
            "scenes": [],
            "error": "External satellite STAC queries are disabled in offline/test mode.",
        }

    # ~2 km bounding box around the farm
    delta = 0.015
    body = json.dumps(
        {
            "collections": ["sentinel-2-l2a"],
            "bbox": [lng - delta, lat - delta, lng + delta, lat + delta],
            "limit": max(1, min(int(limit), 12)),
            "sortby": [{"field": "properties.datetime", "direction": "desc"}],
        }
    ).encode("utf-8")

    try:
        req = urllib.request.Request(
            STAC_SEARCH_URL,
            data=body,
            headers={
                "Content-Type": "application/json",
                "User-Agent": "CropChoicePlanner/2.0 (Karnataka Agri Monitoring)",
            },
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=10.0) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "available": False,
            "status_badge": "OFFLINE",
            "provider": "Microsoft Planetary Computer STAC (Sentinel-2 L2A)",
            "scenes": [],
            "error": f"Satellite STAC service unreachable ({type(exc).__name__}).",
        }

    scenes: list[dict[str, Any]] = []
    for feat in raw.get("features", []):
        props = feat.get("properties") or {}
        assets = feat.get("assets") or {}
        dt_str = (props.get("datetime") or "")[:10]
        cloud = props.get("eo:cloud_cover")
        preview = (assets.get("rendered_preview") or {}).get("href")
        scenes.append(
            {
                "id": feat.get("id"),
                "acquisition_date": dt_str or "Unknown",
                "cloud_cover_pct": round(float(cloud), 1) if cloud is not None else None,
                "platform": props.get("platform") or "Sentinel-2",
                "preview_url": preview,
                "status_badge": "HISTORICAL" if dt_str and dt_str < datetime.now(timezone.utc).strftime("%Y-%m-%d") else "LATEST AVAILABLE",
            }
        )

    return {
        "available": True,
        "status_badge": "LATEST AVAILABLE" if scenes else "OFFLINE",
        "provider": "Microsoft Planetary Computer STAC (Sentinel-2 L2A)",
        "scenes": scenes,
        "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "error": None if scenes else "No Sentinel-2 L2A scenes found for this coordinate.",
    }


def fetch_vegetation_indicators(
    lat: float,
    lng: float,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Fetch real topsoil moisture & solar radiation indicators from Open-Meteo."""
    if not allow_network:
        return {
            "available": False,
            "status_badge": "OFFLINE",
            "provider": "Open-Meteo Agro-Soil API",
            "error": "External vegetation/soil moisture API disabled in offline/test mode.",
        }

    params = urllib.parse.urlencode(
        {
            "latitude": f"{lat:.4f}",
            "longitude": f"{lng:.4f}",
            "hourly": "soil_moisture_0_to_1cm,soil_moisture_3_to_9cm,shortwave_radiation",
            "timezone": "Asia/Kolkata",
            "forecast_days": "1",
        }
    )
    url = f"https://api.open-meteo.com/v1/forecast?{params}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "CropChoicePlanner/2.0"})
        with urllib.request.urlopen(req, timeout=7.0) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        hourly = raw.get("hourly") or {}
        sm_top = (hourly.get("soil_moisture_0_to_1cm") or [None])[0]
        sm_root = (hourly.get("soil_moisture_3_to_9cm") or [None])[0]
        rad = (hourly.get("shortwave_radiation") or [None])[0]
        return {
            "available": True,
            "status_badge": "LIVE",
            "provider": "Open-Meteo Agro-Soil API",
            "soil_moisture_surface": sm_top,
            "soil_moisture_root": sm_root,
            "solar_radiation_wm2": rad,
            "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "error": None,
        }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "available": False,
            "status_badge": "OFFLINE",
            "provider": "Open-Meteo Agro-Soil API",
            "error": f"Agro-soil API unreachable ({type(exc).__name__}).",
        }
