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
from datetime import datetime, timezone
from typing import Any


AGMARKNET_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
_MARKET_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 900  # 15 minutes


def fetch_live_agmarknet_prices(
    api_key: str,
    crop_filter: str = "",
    market_filter: str = "",
    limit: int = 30,
    allow_network: bool = True,
) -> dict[str, Any]:
    """Fetch live Karnataka APMC mandi prices from data.gov.in AGMARKNET API if configured."""
    if not api_key:
        return {
            "available": False,
            "is_live": False,
            "source": "AGMARKNET (data.gov.in)",
            "reason": "DATA_GOV_IN_API_KEY is not configured in the server environment. Displaying clearly labelled reference/sample APMC mandi records below.",
            "records": [],
            "fetched_at_utc": None,
        }

    if not allow_network:
        return {
            "available": False,
            "is_live": False,
            "source": "AGMARKNET (data.gov.in)",
            "reason": "Live external AGMARKNET requests are disabled in test mode.",
            "records": [],
            "fetched_at_utc": None,
        }

    cache_key = f"{crop_filter.lower()}|{market_filter.lower()}"
    now = time.time()
    cached = _MARKET_CACHE.get(cache_key)
    if cached and (now - cached[0]) < _CACHE_TTL_SECONDS:
        return cached[1]

    query_params: dict[str, str] = {
        "api-key": api_key,
        "format": "json",
        "limit": str(limit),
        "filters[state]": "Karnataka",
    }
    if crop_filter:
        query_params["filters[commodity]"] = crop_filter
    if market_filter:
        query_params["filters[market]"] = market_filter.replace(" APMC", "").strip()

    url = f"https://api.data.gov.in/resource/{AGMARKNET_RESOURCE_ID}?{urllib.parse.urlencode(query_params)}"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "CropChoicePlanner/2.0 (Karnataka Agri Market Monitor)"},
    )
    try:
        with urllib.request.urlopen(req, timeout=7.0) as resp:
            raw = json.loads(resp.read().decode("utf-8"))
        rows = raw.get("records") or []
        normalized: list[dict[str, Any]] = []
        for item in rows:
            try:
                min_p = float(item["min_price"]) if item.get("min_price") not in (None, "") else None
                max_p = float(item["max_price"]) if item.get("max_price") not in (None, "") else None
                modal_p = float(item["modal_price"]) if item.get("modal_price") not in (None, "") else None
            except (TypeError, ValueError):
                min_p = max_p = modal_p = None
            normalized.append(
                {
                    "crop_name": item.get("commodity") or "Unknown",
                    "variety": item.get("variety") or "",
                    "market_name": item.get("market") or "Unknown APMC",
                    "district": item.get("district") or "Karnataka",
                    "recorded_date": item.get("arrival_date") or datetime.now().strftime("%d/%m/%Y"),
                    "min_price_inr_qtl": min_p,
                    "max_price_inr_qtl": max_p,
                    "modal_price_inr_qtl": modal_p,
                    "unit": "INR/Quintal",
                    "data_source": "AGMARKNET Live (data.gov.in)",
                }
            )
        payload = {
            "available": True,
            "is_live": True,
            "source": "AGMARKNET / data.gov.in Live API",
            "reason": None,
            "records": normalized,
            "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        }
        _MARKET_CACHE[cache_key] = (now, payload)
        return payload
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "available": False,
            "is_live": False,
            "source": "AGMARKNET (data.gov.in)",
            "reason": f"Live AGMARKNET API could not be reached ({type(exc).__name__}). Displaying clearly labelled sample/reference APMC records below.",
            "records": [],
            "fetched_at_utc": None,
        }
