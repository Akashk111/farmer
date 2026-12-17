"""Live APMC / AGMARKNET commodity market price integration via data.gov.in.

Official dataset: "Current Daily Price of Various Commodities from Various Markets (Mandi)"
Resource: Variety-wise Daily Market Prices Data of Commodity (9ef84268-d588-465a-a308-a864a43d0070)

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
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional


AGMARKNET_RESOURCE_ID = "9ef84268-d588-465a-a308-a864a43d0070"
AGMARKNET_API_URL = f"https://api.data.gov.in/resource/{AGMARKNET_RESOURCE_ID}"
_MARKET_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_TTL_SECONDS = 300  # 5 minutes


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


def _get_field(item: dict[str, Any], *keys: str) -> Any:
    """Read a field case-insensitively from AGMARKNET JSON records."""
    for k in keys:
        if k in item and item[k] not in (None, ""):
            return item[k]
    lower_map = {str(k).lower(): v for k, v in item.items()}
    for k in keys:
        lk = k.lower()
        if lk in lower_map and lower_map[lk] not in (None, ""):
            return lower_map[lk]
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

    base_filters = {
        "crop": clean_crop,
        "market": clean_market,
        "district": clean_district,
        "state": clean_state,
    }

    if not api_key:
        return {
            "available": False,
            "is_live": False,
            "status_label": "SAMPLE DATA",
            "connection_status": "Not Configured (DATA_GOV_IN_API_KEY missing)",
            "source": "AGMARKNET (data.gov.in)",
            "reason": (
                "DATA_GOV_IN_API_KEY is not configured in the server environment. "
                "Displaying clearly labelled sample/reference APMC mandi records below."
            ),
            "records": [],
            "latest_arrival_date": None,
            "api_updated_date": None,
            "fetched_at_utc": None,
            "filters": base_filters,
        }

    if not allow_network:
        return {
            "available": False,
            "is_live": False,
            "status_label": "SAMPLE DATA",
            "connection_status": "Offline / Test Mode",
            "source": "AGMARKNET (data.gov.in)",
            "reason": "Live external AGMARKNET requests are disabled in test mode.",
            "records": [],
            "latest_arrival_date": None,
            "api_updated_date": None,
            "fetched_at_utc": None,
            "filters": base_filters,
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
    }
    if clean_state.lower() != "all":
        query_params["filters[state]"] = clean_state
    if clean_crop:
        query_params["filters[commodity]"] = clean_crop
    if clean_district:
        query_params["filters[district]"] = clean_district
    if clean_market:
        query_params["filters[market]"] = clean_market

    url = f"{AGMARKNET_API_URL}?{urllib.parse.urlencode(query_params)}"
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "CropChoicePlanner/2.0 (Karnataka Agri Market Monitor)",
            "Accept": "application/json",
        },
    )

    last_exc: Optional[Exception] = None
    raw: Any = None
    max_attempts = 2
    for attempt in range(max_attempts):
        try:
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                if getattr(resp, "status", 200) >= 400:
                    raise urllib.error.HTTPError(url, resp.status, "Upstream HTTP error", resp.headers, None)
                raw = json.loads(resp.read().decode("utf-8"))
            last_exc = None
            break
        except urllib.error.HTTPError as exc:
            last_exc = exc
            # Do not retry 4xx client/auth errors
            if 400 <= exc.code < 500:
                break
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            last_exc = exc
        if attempt < max_attempts - 1:
            time.sleep(0.4)

    if last_exc is not None:
        if isinstance(last_exc, urllib.error.HTTPError):
            reason = f"Live AGMARKNET API returned HTTP {last_exc.code}."
        else:
            reason = f"Live AGMARKNET API could not be reached ({type(last_exc).__name__})."
        return {
            "available": False,
            "is_live": False,
            "status_label": "SAMPLE DATA",
            "connection_status": "Upstream Error",
            "source": "AGMARKNET (data.gov.in)",
            "reason": f"{reason} Displaying clearly labelled sample/reference APMC records below.",
            "records": [],
            "latest_arrival_date": None,
            "api_updated_date": None,
            "fetched_at_utc": None,
            "filters": base_filters,
        }

    try:
        if isinstance(raw, dict) and raw.get("status") == "error":
            err_msg = raw.get("message") or "Upstream API returned an error status."
            return {
                "available": False,
                "is_live": False,
                "status_label": "SAMPLE DATA",
                "connection_status": "API Error",
                "source": "AGMARKNET (data.gov.in)",
                "reason": f"AGMARKNET API error: {err_msg}. Displaying verified reference APMC records below.",
                "records": [],
                "latest_arrival_date": None,
                "api_updated_date": raw.get("updated_date"),
                "fetched_at_utc": None,
                "filters": base_filters,
            }

        rows = raw.get("records") or []
        api_updated = raw.get("updated_date")
        normalized: list[dict[str, Any]] = []
        latest_dt: Optional[date] = None

        for item in rows:
            raw_arrival = _get_field(item, "Arrival_Date", "arrival_date")
            parsed_dt = _parse_arrival_date(raw_arrival)
            if latest_dt is None or parsed_dt > latest_dt:
                latest_dt = parsed_dt
            normalized.append(
                {
                    "crop_name": str(_get_field(item, "Commodity", "commodity") or "Unknown").strip(),
                    "variety": str(_get_field(item, "Variety", "variety") or "").strip(),
                    "grade": str(_get_field(item, "Grade", "grade") or "").strip(),
                    "market_name": str(_get_field(item, "Market", "market") or "Unknown APMC").strip(),
                    "district": str(_get_field(item, "District", "district") or clean_district or "Karnataka").strip(),
                    "state": str(_get_field(item, "State", "state") or clean_state).strip(),
                    "recorded_date": parsed_dt.isoformat(),
                    "arrival_date_raw": str(raw_arrival or parsed_dt.isoformat()),
                    "min_price_inr_qtl": _parse_price(_get_field(item, "Min_Price", "min_price")),
                    "max_price_inr_qtl": _parse_price(_get_field(item, "Max_Price", "max_price")),
                    "modal_price_inr_qtl": _parse_price(_get_field(item, "Modal_Price", "modal_price")),
                    "unit": "INR/Quintal",
                    "data_source": "AGMARKNET Live (data.gov.in)",
                    "is_live": True,
                }
            )

        today = date.today()
        if not normalized:
            status_label = "UNAVAILABLE"
            reason = (
                f"Connected to data.gov.in AGMARKNET API (updated {api_updated or 'recently'}), "
                f"but 0 live mandi arrivals matched {clean_state}"
                + (f" / {clean_crop}" if clean_crop else "")
                + (f" / {clean_market}" if clean_market else "")
                + "."
            )
        elif latest_dt and latest_dt >= (today - timedelta(days=1)):
            status_label = "LIVE"
            reason = None
        else:
            status_label = "DELAYED"
            reason = (
                f"Latest AGMARKNET arrival date is {latest_dt.isoformat() if latest_dt else 'unknown'} "
                "(source has not published today's arrivals yet)."
            )

        payload = {
            "available": True,
            "is_live": bool(normalized),
            "status_label": "LIVE DATA" if status_label == "LIVE" else status_label,
            "connection_status": "Connected (AGMARKNET Live)",
            "source": "AGMARKNET / data.gov.in API",
            "reason": reason,
            "records": normalized,
            "latest_arrival_date": latest_dt.isoformat() if latest_dt else None,
            "api_updated_date": api_updated,
            "fetched_at_utc": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "filters": base_filters,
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
        "status_label": "SAMPLE DATA",
        "connection_status": "Upstream Error",
        "source": "AGMARKNET (data.gov.in)",
        "reason": f"{reason} Displaying clearly labelled sample/reference APMC records below.",
        "records": [],
        "latest_arrival_date": None,
        "api_updated_date": None,
        "fetched_at_utc": None,
        "filters": base_filters,
    }


def sync_live_market_prices_to_db(records: list[dict[str, Any]]) -> int:
    """Persist live AGMARKNET records into MarketPrice without creating duplicates."""
    if not records:
        return 0
    from backend.models import db, MarketPrice

    inserted = 0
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
            existing.grade = item.get("grade") or existing.grade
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
                    grade=item.get("grade") or None,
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
            inserted += 1
    db.session.commit()
    return inserted
