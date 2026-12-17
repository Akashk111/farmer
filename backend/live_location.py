"""Live GPS Location intelligence: Haversine distance, district detection,
real OpenStreetMap Overpass nearby agriculture services, and location-based weather/crop/market insights.

Never fabricates nearby businesses; returns honest unavailable/empty states when OSM is offline.
"""
from __future__ import annotations

import json
import math
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from typing import Any

from backend.live_weather import _fetch_open_meteo, load_district_centroids
from backend.models import Crop, MarketPrice, RainfallData, SoilData
from backend.scoring import calculate_crop_suitability


def haversine_km(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    """Great-circle distance between two WGS84 coordinates in kilometres."""
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = math.radians(lat2 - lat1)
    dl = math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return round(2 * r * math.atan2(math.sqrt(a), math.sqrt(1 - a)), 2)


def identify_nearest_district(lat: float, lng: float, datasets_folder: str) -> tuple[str, float]:
    """Identify the closest Karnataka district centroid to (lat, lng)."""
    centroids = load_district_centroids(datasets_folder)
    if not centroids:
        return ("Bengaluru Urban", 0.0)
    best_name = "Bengaluru Urban"
    best_dist = float("inf")
    for name, (clat, clng) in centroids.items():
        d = haversine_km(lat, lng, clat, clng)
        if d < best_dist:
            best_dist = d
            best_name = name
    return (best_name, best_dist)


def fetch_nearby_osm_services(
    lat: float,
    lng: float,
    radius_m: int = 25000,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Query OpenStreetMap Overpass API for real mapped agriculture services (never fabricated)."""
    if not allow_network:
        return {
            "available": False,
            "source": "OpenStreetMap Overpass API",
            "services": [],
            "error": "Live OpenStreetMap Overpass queries are disabled in offline/test mode.",
        }

    query = f"""
    [out:json][timeout:8];
    (
      node["amenity"="marketplace"](around:{radius_m},{lat:.5f},{lng:.5f});
      way["amenity"="marketplace"](around:{radius_m},{lat:.5f},{lng:.5f});
      node["shop"~"agrarian|agricultural_supplies|farm|garden_centre|seeds"](around:{radius_m},{lat:.5f},{lng:.5f});
      node["office"~"agriculture|government"](around:{radius_m},{lat:.5f},{lng:.5f});
    );
    out center 25;
    """
    try:
        data = urllib.parse.urlencode({"data": query}).encode("utf-8")
        req = urllib.request.Request(
            "https://overpass-api.de/api/interpreter",
            data=data,
            headers={"User-Agent": "CropChoicePlanner/2.0 (Karnataka Agri GPS)"},
        )
        with urllib.request.urlopen(req, timeout=9.0) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "available": False,
            "source": "OpenStreetMap Overpass API",
            "services": [],
            "error": f"OpenStreetMap Overpass temporarily unavailable ({type(exc).__name__}).",
        }

    services: list[dict[str, Any]] = []
    seen: set[tuple[str, float, float]] = set()
    for el in raw.get("elements", []):
        tags = el.get("tags") or {}
        name = (tags.get("name") or "").strip()
        if not name:
            continue
        el_lat = el.get("lat") or (el.get("center") or {}).get("lat")
        el_lng = el.get("lon") or (el.get("center") or {}).get("lon")
        if el_lat is None or el_lng is None:
            continue
        el_lat, el_lng = float(el_lat), float(el_lng)
        key = (name.lower(), round(el_lat, 4), round(el_lng, 4))
        if key in seen:
            continue
        seen.add(key)

        cat = "Agricultural Market"
        if tags.get("shop"):
            cat = f"Agri / Seed / Fertilizer Shop ({tags.get('shop').replace('_', ' ').title()})"
        elif tags.get("office"):
            cat = "Agriculture / Govt Office"

        addr_parts = [
            tags.get("addr:street"),
            tags.get("addr:city") or tags.get("addr:town") or tags.get("addr:village"),
            tags.get("addr:district"),
        ]
        address = ", ".join(p for p in addr_parts if p) or "Mapped on OpenStreetMap"
        dist_km = haversine_km(lat, lng, el_lat, el_lng)
        services.append(
            {
                "name": name,
                "category": cat,
                "address": address,
                "latitude": el_lat,
                "longitude": el_lng,
                "distance_km": dist_km,
                "directions_url": f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route={lat:.5f}%2C{lng:.5f}%3B{el_lat:.5f}%2C{el_lng:.5f}",
                "source": "OpenStreetMap",
            }
        )

    services.sort(key=lambda s: s["distance_km"])
    return {
        "available": True,
        "source": "OpenStreetMap Overpass API",
        "services": services[:20],
        "error": None if services else "No mapped agriculture services with names found within 25 km on OpenStreetMap.",
    }


def find_nearby_apmc_markets(
    lat: float,
    lng: float,
    datasets_folder: str,
    limit: int = 6,
) -> list[dict[str, Any]]:
    """Compute distance in km to Karnataka district APMC markets with latest recorded prices."""
    centroids = load_district_centroids(datasets_folder)
    rows = MarketPrice.query.order_by(MarketPrice.recorded_date.desc()).limit(120).all()
    by_market: dict[tuple[str, str], MarketPrice] = {}
    for r in rows:
        k = (r.market_name, r.district)
        if k not in by_market:
            by_market[k] = r

    out: list[dict[str, Any]] = []
    for (m_name, dist_name), row in by_market.items():
        coords = centroids.get(dist_name)
        if not coords:
            continue
        mlat, mlng = coords
        dist_km = haversine_km(lat, lng, mlat, mlng)
        out.append(
            {
                "market_name": m_name,
                "district": dist_name,
                "crop_name": row.crop_name,
                "modal_price_inr_qtl": row.modal_price_inr_qtl,
                "recorded_date": row.recorded_date.isoformat(),
                "is_live": bool(row.is_live),
                "latitude": mlat,
                "longitude": mlng,
                "distance_km": dist_km,
                "directions_url": f"https://www.openstreetmap.org/directions?engine=fossgis_osrm_car&route={lat:.5f}%2C{lng:.5f}%3B{mlat:.5f}%2C{mlng:.5f}",
            }
        )
    out.sort(key=lambda x: x["distance_km"])
    return out[:limit]


def build_location_intelligence(
    lat: float,
    lng: float,
    datasets_folder: str,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Build complete location-based weather, rainfall, district, crops, and nearby services."""
    district_name, centroid_dist_km = identify_nearest_district(lat, lng, datasets_folder)

    # Local weather at exact GPS coordinates via Open-Meteo
    weather: dict[str, Any] = {"available": False, "forecast_7d": [], "error": "Weather disabled in test mode."}
    if allow_network:
        try:
            weather = _fetch_open_meteo(lat, lng)
            weather["district"] = district_name
        except Exception as exc:
            weather = {"available": False, "forecast_7d": [], "error": f"Open-Meteo unavailable ({type(exc).__name__})."}

    # Rainfall records for identified district
    rain_rows = RainfallData.query.filter_by(district=district_name).order_by(RainfallData.year.desc(), RainfallData.month.asc()).limit(12).all()
    avg_rain = round(sum(float(r.rainfall_mm or 0.0) for r in rain_rows), 1) if rain_rows else None

    # Soil + Crop recommendations
    soil_row = SoilData.query.filter_by(district=district_name).first()
    soil_type = soil_row.dominant_soil_type if soil_row else "Red Loam"
    soil_ph = float(soil_row.soil_ph) if soil_row and soil_row.soil_ph is not None else 6.5
    cur_month = date.today().month
    season = "Kharif" if 6 <= cur_month <= 9 else ("Rabi" if cur_month >= 10 or cur_month <= 2 else "Summer")

    farm_inputs = {
        "district": district_name,
        "soil_type": soil_type,
        "soil_ph": soil_ph,
        "season": season,
        "water_availability": "Medium",
        "expected_rainfall_mm": avg_rain or 650.0,
        "historical_rainfall_mm": avg_rain or 650.0,
    }
    weights = {"soil": 0.30, "season": 0.25, "water": 0.25, "risk": 0.20}
    scored = []
    for c in Crop.query.all():
        res = calculate_crop_suitability(c, farm_inputs, weights)
        scored.append({"crop_id": c.id, "crop_name": c.crop_name, "score": round(float(res["final_score"]), 1), "tier": res["suitability_label"]})
    scored.sort(key=lambda x: x["score"], reverse=True)

    osm = fetch_nearby_osm_services(lat, lng, allow_network=allow_network)
    apmcs = find_nearby_apmc_markets(lat, lng, datasets_folder)

    return {
        "district": district_name,
        "distance_to_district_center_km": centroid_dist_km,
        "soil_profile": f"{soil_type} (pH {soil_ph:.1f})",
        "season": season,
        "rainfall_summary_mm": avg_rain,
        "weather": weather,
        "recommended_crops": scored[:4],
        "nearby_osm": osm,
        "nearby_apmc_markets": apmcs,
    }
