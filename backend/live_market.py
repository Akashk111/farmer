"""Live APMC / AGMARKNET commodity market price integration via data.gov.in.

Uses DATA_GOV_IN_API_KEY strictly from backend environment/config (never exposed
in frontend JavaScript). When the live key is unset or the upstream API is
unreachable, returns an explicit unavailable status and never invents live prices.
"""
from __future__ import annotations

import json
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timezone
from typing import Any, Optional


AGMARKNET_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
AGMARKNET_API_URL = f"https://api.data.gov.in/resource/{AGMARKNET_RESOURCE_ID}"
_MARKET_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 900  # 15 minutes


def _parse_arrival_date(raw_date: Any) -> date:
    """Parse AGMARKNET arrival_date strings (DD/MM/YYYY or YYYY-MM-DD) safely."""
    text = str(raw_date or "").strip()
    for fmt in ("%d/%m/%Y", "%Y-%m-%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(text[:10], fmt).date()
        except ValueError:
            continue
    return date.today()


def _parse_price(value: Any) -> Optional[float]:
    if value in (None, "", "NR", "NA", "-"):
        return None
    try:
        parsed = float(value)
        return parsed if parsed >= 0 else None
    except (TypeError, ValueError):
        return None


def fetch_live_agmarknet_prices(
    api_key: str,
    crop_filter: str = "",
    market_filter: str = "",
    district_filter: str = "",
    state_filter: str = "Karnataka",
    limit: int = 30,
    allow_network: bool = True,
    force_refresh: bool = False,
) -> dict[str, Any]:
    """Fetch live APMC mandi prices from data.gov.in AGMARKNET API if configured."""
    clean_crop = (crop_filter or "").strip()
    clean_market = (market_filter or "").strip()
    clean_district = (district_filter or "").strip()
    clean_state = (state_filter or "Karnataka").strip() or "Karnataka"
    safe_limit = max(1, min(int(limit or 30), 100))

    if not api_key:
        return {
            "available": False,
            "is_live": False,
            "source": "AGMARKNET (data.gov.in)",
            "reason": (
                "DATA_GOV_IN_API_KEY is not configured in the server environment. "
                "Displaying clearly labelled sample/reference APMC mandi records below."
            ),
            "records": [],
            "fetched_at_utc": None,
            "filters": {
                "crop": clean_crop,
                "market": clean_market,
                "district": clean_district,
                "state": clean_state,
            },
        }

    if not allow_network:
        return {
            "available": False,
            "is_live": False,
            "source": "AGMARKNET (data.gov.in)",
            "reason": "Live external AGMARKNET requests are disabled in test mode.",
            "records": [],
            "fetched_at_utc": None,
            "filters": {
                "crop": clean_crop,
                "market": clean_market,
                "district": clean_district,
                "state": clean_state,
            },
        }

    cache_key = f"{clean_state.lower()}|{clean_district.lower()}|{clean_crop.lower()}|{clean_market.lower()}|{safe_limit}"
    now = time.time()
    if not force_refresh:
        cached = _MARKET_CACHE.get(cache_key)
        if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
            return cached[1]

    query_params: dict[str, str] = {
        "api-key": api_key,
        "format": "json",
        "limit": str(safe_limit),
        "filters[state]": clean_state,
    }
    if clean_crop:
        query_params["filters[commodity]"] = clean_crop
    if clean_district:
        query_params["filters[district]"] = clean_district
    if clean_market:
        query_params["filters[market]"] = clean_market.replace(" APMC", "").strip()

    url = f"{AGMARKNET_API_URL}?{urllib.parse.urlencode(query_params)}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "CropChoicePlanner/2.0 (Karnataka Agri Market Monitor)",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            if getattr(resp, "status", 200) >= 400:
                raise urllib.error.HTTPError(url, resp.status, "Upstream HTTP error", resp.headers, None)
            raw = json.loads(resp.read().decode("utf-8"))

        if isinstance(raw, dict) and raw.get("status") == "error":
            err_msg = raw.get("message") or "Upstream API returned an error status."
            return {
                "available": False,
                "is_live": False,
                "source": "AGMARKNET (data.gov.in)",
                "reason": f"AGMARKNET API error: {err_msg}. Displaying verified reference APMC records below.",
                "records": [],
                "fetched_at_utc": None,
            }

        rows = raw.get("records") or []
        normalized: list[dict[str, Any]] = []
        for item in rows:
            parsed_dt = _parse_arrival_date(item.get("arrival_date"))
            normalized.append(
                {
                    "crop_name": (item.get("commodity") or "Unknown").strip(),
                    "variety": (item.get("variety") or "").strip(),
                    "market_name": (item.get("market") or "Unknown APMC").strip(),
                    "district": (item.get("district") or clean_district or "Karnataka").strip(),
                    "state": (item.get("state") or clean_state).strip(),
                    "recorded_date": parsed_dt.isoformat(),
                    "min_price_inr_qtl": _parse_price(item.get("min_price")),
                    "max_price_inr_qtl": _parse_price(item.get("max_price")),
                    "modal_price_inr_qtl": _parse_price(item.get("modal_price")),
                    "unit": "INR/Quintal",
                    "data_source": "AGMARKNET Live (data.gov.in)",
                    "is_live": True,
                }
            )

        payload = {
            "available": True,
            "is_live": True,
            "source": "AGMARKNET / data.gov.in Live API",
            "reason": None if normalized else "No live AGMARKNET mandi arrivals matched the selected filters today.",
            "records": normalized,
            "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "filters": {
                "crop": clean_crop,
                "market": clean_market,
                "district": clean_district,
                "state": clean_state,
            },
        }
        _MARKET_CACHE[cache_key] = (now, payload)
        return payload
    except urllib.error.HTTPError as exc:
        reason = f"Live AGMARKNET API returned HTTP {exc.code}."
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        reason = f"Live AGMARKNET API could not be reached ({type(exc).__name__})."

    return {
        "available": False,
        "is_live": False,
        "source": "AGMARKNET (data.gov.in)",
        "reason": f"{reason} Displaying clearly labelled sample/reference APMC records below.",
        "records": [],
        "fetched_at_utc": None,
        "filters": {
            "crop": clean_crop,
            "market": clean_market,
            "district": clean_district,
            "state": clean_state,
        },
    }


def sync_live_market_prices_to_db(records: list[dict[str, Any]]) -> int:
    """Persist live AGMARKNET records into MarketPrice without creating duplicates."""
    if not records:
        return 0
    from backend.models import db, MarketPrice

    inserted_or_updated = 0
    for item in records:
        c_name = (item.get("crop_name") or "").strip()
        m_name = (item.get("market_name") or "").strip()
        if not c_name or not m_name:
            continue
        rec_dt = _parse_arrival_date(item.get("recorded_date"))
        existing = MarketPrice.query.filter_by(
            crop_name=c_name,
            market_name=m_name,
            recorded_date=rec_dt,
        ).first()
        if existing:
            existing.variety = item.get("variety") or existing.variety
            existing.district = item.get("district") or existing.district
            existing.state = item.get("state") or existing.state or "Karnataka"
            existing.min_price_inr_qtl = item.get("min_price_inr_qtl")
            existing.max_price_inr_qtl = item.get("max_price_inr_qtl")
            existing.modal_price_inr_qtl = item.get("modal_price_inr_qtl")
            existing.data_source = item.get("data_source") or "AGMARKNET Live (data.gov.in)"
            existing.is_live = True
        else:
            db.session.add(
                MarketPrice(
                    crop_name=c_name,
                    variety=item.get("variety") or None,
                    market_name=m_name,
                    district=(item.get("district") or "Karnataka").strip(),
                    state=(item.get("state") or "Karnataka").strip(),
                    recorded_date=rec_dt,
                    min_price_inr_qtl=item.get("min_price_inr_qtl"),
                    max_price_inr_qtl=item.get("max_price_inr_qtl"),
                    modal_price_inr_qtl=item.get("modal_price_inr_qtl"),
                    unit=item.get("unit") or "INR/Quintal",
                    data_source=item.get("data_source") or "AGMARKNET Live (data.gov.in)",
                    is_live=True,
                )
            )
            inserted_or_updated += 1
    db.session.commit()
    return inserted_or_updated
