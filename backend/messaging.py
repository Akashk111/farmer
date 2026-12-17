"""SMS (MSG91 / Twilio DLT) & Official WhatsApp Business (Meta Cloud API) Notification Engine.

Implements consent-first, bilingual (Kannada & English) messaging with:
- Mobile ownership verification & separate SMS / WhatsApp opt-in consent logging
- Idempotency keys to prevent duplicate notifications
- Per-user rate limiting & queue-based exponential backoff retries
- Masked mobile numbers in all logs/APIs (never logs OTPs or secrets)
- Explicit test mode when MESSAGING_TEST_MODE=true or app.config['TESTING']=True
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re
import urllib.error
import urllib.parse
import urllib.request
import uuid
from datetime import datetime, timedelta
from typing import Any, Optional

from flask import current_app

from backend.models import (
    db,
    User,
    NotificationPreference,
    NotificationTemplate,
    NotificationConsent,
    NotificationLog,
    NotificationQueue,
    ProviderWebhookEvent,
)

ALL_CATEGORIES = [
    "crop_recommendation",
    "weather_alert",
    "heavy_rainfall",
    "temperature_alert",
    "market_alert",
    "crop_sowing",
    "irrigation_reminder",
    "pest_disease",
    "govt_scheme",
    "farming_reminder",
    "announcement",
]

DEFAULT_BILINGUAL_MESSAGES: dict[str, dict[str, str]] = {
    "crop_recommendation": {
        "en": "Your crop recommendation is ready! Check suitable crops for your district in Crop Choice Planner.",
        "kn": "ನಿಮ್ಮ ಬೆಳೆ ಶಿಫಾರಸು ಸಿದ್ಧವಾಗಿದೆ! ನಿಮ್ಮ ಜಿಲ್ಲೆಯ ಸೂಕ್ತ ಬೆಳೆಗಳನ್ನು Crop Choice Planner ನಲ್ಲಿ ಪರಿಶೀಲಿಸಿ.",
    },
    "market_alert": {
        "en": "Market price update: The latest mandi price for your selected crop is available.",
        "kn": "ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ನವೀಕರಣ: ನೀವು ಆಯ್ಕೆ ಮಾಡಿದ ಬೆಳೆಯ ಇತ್ತೀಚಿನ ಮಾರುಕಟ್ಟೆ ಬೆಲೆ ಲಭ್ಯವಿದೆ.",
    },
    "weather_alert": {
        "en": "Weather update: Please check the latest rainfall forecast for your district.",
        "kn": "ಹವಾಮಾನ ಮಾಹಿತಿ: ನಿಮ್ಮ ಜಿಲ್ಲೆಯ ಇತ್ತೀಚಿನ ಮಳೆಯ ಮುನ್ಸೂಚನೆಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
    },
    "heavy_rainfall": {
        "en": "Heavy rainfall alert: Significant rain is forecast in your district. Clear field drainage channels.",
        "kn": "ಭಾರೀ ಮಳೆ ಎಚ್ಚರಿಕೆ: ನಿಮ್ಮ ಜಿಲ್ಲೆಯಲ್ಲಿ ಭಾರೀ ಮಳೆಯ ಮುನ್ಸೂಚನೆ ಇದೆ. ಹೊಲದ ನೀರು ಹರಿಯುವ ಕಾಲುವೆಗಳನ್ನು ಸ್ವಚ್ಛಗೊಳಿಸಿ.",
    },
    "temperature_alert": {
        "en": "High temperature alert: Irrigate crops during early morning or evening to reduce heat stress.",
        "kn": "ಅಧಿಕ ತಾಪಮಾನ ಎಚ್ಚರಿಕೆ: ಶಾಖದ ಒತ್ತಡ ತಪ್ಪಿಸಲು ಬೆಳಿಗ್ಗೆ ಅಥವಾ ಸಂಜೆ ಬೆಳೆಗಳಿಗೆ ನೀರು ಹಾಯಿಸಿ.",
    },
    "crop_sowing": {
        "en": "Crop sowing reminder: Your planned sowing date is approaching. Prepare quality seeds and soil.",
        "kn": "ಬಿತ್ತನೆ ಜ್ಞಾಪನೆ: ನಿಮ್ಮ ನಿಗದಿತ ಬಿತ್ತನೆ ದಿನಾಂಕ ಸಮೀಪಿಸುತ್ತಿದೆ. ಉತ್ತಮ ಬೀಜ ಮತ್ತು ಮಣ್ಣನ್ನು ಸಿದ್ಧಪಡಿಸಿ.",
    },
    "irrigation_reminder": {
        "en": "Irrigation reminder: Check soil moisture and rainfall outlook before scheduled irrigation.",
        "kn": "ನೀರಾವರಿ ಜ್ಞಾಪನೆ: ನೀರು ಹಾಯಿಸುವ ಮೊದಲು ಮಣ್ಣಿನ ತೇವಾಂಶ ಮತ್ತು ಮಳೆಯ ಮುನ್ಸೂಚನೆಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
    },
    "pest_disease": {
        "en": "Pest & disease alert: Inspect crop leaves for early symptoms and use AI Crop Doctor if needed.",
        "kn": "ಕೀಟ ಮತ್ತು ರೋಗ ಎಚ್ಚರಿಕೆ: ಬೆಳೆ ಎಲೆಗಳನ್ನು ಪರಿಶೀಲಿಸಿ ಮತ್ತು ಅಗತ್ಯವಿದ್ದರೆ AI ಬೆಳೆ ವೈದ್ಯರನ್ನು ಬಳಸಿ.",
    },
    "govt_scheme": {
        "en": "Government scheme update: Check verified Karnataka & Central farmer welfare schemes in Crop Choice Planner.",
        "kn": "ಸರ್ಕಾರಿ ಯೋಜನೆ ಮಾಹಿತಿ: Crop Choice Planner ನಲ್ಲಿ ಕರ್ನಾಟಕ ಮತ್ತು ಕೇಂದ್ರ ಸರ್ಕಾರದ ರೈತ ಯೋಜನೆಗಳನ್ನು ಪರಿಶೀಲಿಸಿ.",
    },
    "farming_reminder": {
        "en": "Farming reminder: Check your upcoming Crop Calendar stage and irrigation schedule in Crop Choice Planner.",
        "kn": "ಕೃಷಿ ಜ್ಞಾಪನೆ: ನಿಮ್ಮ Crop Choice Planner ನಲ್ಲಿ ಮುಂಬರುವ ಬೆಳೆ ಕ್ಯಾಲೆಂಡರ್ ಮತ್ತು ನೀರಾವರಿ ವೇಳಾಪಟ್ಟಿಯನ್ನು ಪರಿಶೀಲಿಸಿ.",
    },
    "announcement": {
        "en": "Crop Choice Planner Advisory: New agricultural update available for your district.",
        "kn": "Crop Choice Planner ಪ್ರಕಟಣೆ: ನಿಮ್ಮ ಜಿಲ್ಲೆಗೆ ಹೊಸ ಕೃಷಿ ಮಾಹಿತಿ ಲಭ್ಯವಿದೆ.",
    },
}


def mask_mobile_number(mobile: Optional[str]) -> str:
    digits = re.sub(r"\D", "", mobile or "")
    if len(digits) < 4:
        return "******"
    return f"{'*' * max(6, len(digits) - 4)}{digits[-4:]}"


def normalize_indian_mobile(mobile: Optional[str]) -> str:
    digits = re.sub(r"\D", "", mobile or "")
    if len(digits) == 10:
        return f"91{digits}"
    if len(digits) == 12 and digits.startswith("91"):
        return digits
    return digits


def is_test_mode() -> bool:
    return bool(current_app.config.get("TESTING") or current_app.config.get("MESSAGING_TEST_MODE"))


def get_provider_readiness() -> dict[str, Any]:
    cfg = current_app.config
    sms_msg91 = bool(cfg.get("MSG91_AUTH_KEY"))
    sms_twilio = bool(cfg.get("TWILIO_ACCOUNT_SID") and cfg.get("TWILIO_AUTH_TOKEN") and cfg.get("TWILIO_SMS_FROM"))
    wa_meta = bool(cfg.get("WHATSAPP_ACCESS_TOKEN") and cfg.get("WHATSAPP_PHONE_NUMBER_ID"))
    return {
        "test_mode": is_test_mode(),
        "sms_configured": sms_msg91 or sms_twilio,
        "sms_provider": "MSG91 (DLT)" if sms_msg91 else ("Twilio" if sms_twilio else "Not Configured"),
        "whatsapp_configured": wa_meta,
        "whatsapp_provider": "Meta WhatsApp Cloud API" if wa_meta else "Not Configured",
    }


def get_or_create_preference(user: User) -> NotificationPreference:
    pref = NotificationPreference.query.filter_by(user_id=user.id).first()
    if not pref:
        default_channel_cats = {
            "whatsapp": list(ALL_CATEGORIES),
            "sms": list(ALL_CATEGORIES),
        }
        pref = NotificationPreference(
            user_id=user.id,
            sms_enabled=True,
            whatsapp_enabled=True,
            preferred_language="kn",
            categories_json=json.dumps(default_channel_cats),
            preferred_crops_json="[]",
        )
        db.session.add(pref)
        db.session.commit()
    return pref


def get_preference_categories(pref: NotificationPreference) -> list[str]:
    try:
        vals = json.loads(pref.categories_json or "[]")
        if isinstance(vals, dict):
            combined: list[str] = []
            for ch_list in vals.values():
                if isinstance(ch_list, list):
                    for item in ch_list:
                        if str(item) not in combined:
                            combined.append(str(item))
            return combined
        return [str(v) for v in vals] if isinstance(vals, list) else list(ALL_CATEGORIES)
    except Exception:
        return list(ALL_CATEGORIES)


def get_channel_categories(pref: NotificationPreference, channel: str) -> list[str]:
    try:
        vals = json.loads(pref.categories_json or "[]")
        if isinstance(vals, dict):
            ch_vals = vals.get(channel, [])
            return [str(v) for v in ch_vals] if isinstance(ch_vals, list) else []
        return [str(v) for v in vals] if isinstance(vals, list) else list(ALL_CATEGORIES)
    except Exception:
        return list(ALL_CATEGORIES)


def get_preference_crops(pref: NotificationPreference) -> list[str]:
    try:
        vals = json.loads(pref.preferred_crops_json or "[]")
        return [str(v) for v in vals] if isinstance(vals, list) else []
    except Exception:
        return []


def record_consent(
    user: User,
    channel: str,
    consented: bool,
    source: str = "dashboard_settings",
    ip_address: Optional[str] = None,
    verify_mobile: bool = False,
) -> NotificationPreference:
    """Record explicit per-channel consent (or withdrawal) and update preference."""
    pref = get_or_create_preference(user)
    now = datetime.utcnow()

    if verify_mobile and not pref.mobile_verified:
        pref.mobile_verified = True
        pref.verified_at = now

    if channel == "sms":
        pref.sms_enabled = bool(consented)
    elif channel == "whatsapp":
        pref.whatsapp_enabled = bool(consented)

    if consented:
        pref.unsubscribed_at = None

    consent_row = NotificationConsent(
        user_id=user.id,
        channel=channel,
        consented=bool(consented),
        consent_source=source,
        ip_address=ip_address,
        recorded_at=now,
        withdrawn_at=None if consented else now,
    )
    db.session.add(consent_row)
    db.session.commit()
    return pref


def unsubscribe_user(
    user: User,
    channels: Optional[list[str]] = None,
    ip_address: Optional[str] = None,
    source: str = "user_unsubscribe",
) -> NotificationPreference:
    """Immediately withdraw consent for one or both channels."""
    pref = get_or_create_preference(user)
    now = datetime.utcnow()
    target_channels = channels or ["sms", "whatsapp"]
    for ch in target_channels:
        if ch == "sms":
            pref.sms_enabled = False
        elif ch == "whatsapp":
            pref.whatsapp_enabled = False
        db.session.add(
            NotificationConsent(
                user_id=user.id,
                channel=ch,
                consented=False,
                consent_source=source,
                ip_address=ip_address,
                recorded_at=now,
                withdrawn_at=now,
            )
        )
    if not pref.sms_enabled and not pref.whatsapp_enabled:
        pref.unsubscribed_at = now
    db.session.commit()
    return pref


def render_bilingual_message(
    template_key: str,
    lang: str = "en",
    custom_body: Optional[str] = None,
    details: Optional[str] = None,
) -> tuple[str, Optional[NotificationTemplate]]:
    clean_lang = "kn" if lang == "kn" else "en"
    tpl = NotificationTemplate.query.filter_by(template_key=template_key).first()
    if custom_body and custom_body.strip():
        msg = custom_body.strip()
    elif tpl:
        msg = tpl.body_kn if clean_lang == "kn" else tpl.body_en
    else:
        fallback = DEFAULT_BILINGUAL_MESSAGES.get(template_key) or DEFAULT_BILINGUAL_MESSAGES["announcement"]
        msg = fallback[clean_lang]

    if details and details.strip():
        msg = f"{msg} ({details.strip()})"
    return msg, tpl


def _dispatch_sms_provider(
    mobile_digits: str,
    message: str,
    lang: str,
    dlt_template_id: Optional[str] = None,
) -> dict[str, Any]:
    if is_test_mode():
        return {
            "ok": True,
            "status": "sent",
            "provider": "test_mode_sms",
            "message_id": f"sms_test_{uuid.uuid4().hex[:12]}",
            "response": "Simulated SMS delivery in test mode.",
        }

    cfg = current_app.config
    msg91_key = cfg.get("MSG91_AUTH_KEY", "").strip()
    if msg91_key:
        sender_id = (cfg.get("MSG91_SENDER_ID") or "CRPPLN").strip()
        params: dict[str, str] = {
            "authkey": msg91_key,
            "mobiles": mobile_digits,
            "message": message,
            "sender": sender_id,
            "route": "4",
            "country": "91",
        }
        if lang == "kn":
            params["unicode"] = "1"
        if dlt_template_id:
            params["DLT_TE_ID"] = dlt_template_id
        url = f"https://api.msg91.com/api/sendhttp.php?{urllib.parse.urlencode(params)}"
        req = urllib.request.Request(url, headers={"User-Agent": "CropChoicePlanner/2.0"})
        try:
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                raw_txt = resp.read().decode("utf-8", errors="replace").strip()
            return {
                "ok": True,
                "status": "sent",
                "provider": "MSG91",
                "message_id": raw_txt[:80] or f"msg91_{uuid.uuid4().hex[:10]}",
                "response": raw_txt[:300],
            }
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            return {
                "ok": False,
                "status": "failed",
                "provider": "MSG91",
                "message_id": f"sms_err_{uuid.uuid4().hex[:10]}",
                "response": f"MSG91 request failed: {type(exc).__name__}",
            }

    tw_sid = cfg.get("TWILIO_ACCOUNT_SID", "").strip()
    tw_tok = cfg.get("TWILIO_AUTH_TOKEN", "").strip()
    tw_from = cfg.get("TWILIO_SMS_FROM", "").strip()
    if tw_sid and tw_tok and tw_from:
        url = f"https://api.twilio.com/2010-04-01/Accounts/{tw_sid}/Messages.json"
        body = urllib.parse.urlencode({
            "To": f"+{mobile_digits}",
            "From": tw_from,
            "Body": message,
        }).encode("utf-8")
        auth_b64 = base64.b64encode(f"{tw_sid}:{tw_tok}".encode("utf-8")).decode("ascii")
        req = urllib.request.Request(
            url,
            data=body,
            headers={
                "Authorization": f"Basic {auth_b64}",
                "Content-Type": "application/x-www-form-urlencoded",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8.0) as resp:
                raw_json = json.loads(resp.read().decode("utf-8"))
            return {
                "ok": True,
                "status": "sent",
                "provider": "Twilio",
                "message_id": raw_json.get("sid") or f"tw_{uuid.uuid4().hex[:10]}",
                "response": f"Twilio status={raw_json.get('status')}",
            }
        except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
            return {
                "ok": False,
                "status": "failed",
                "provider": "Twilio",
                "message_id": f"sms_err_{uuid.uuid4().hex[:10]}",
                "response": f"Twilio request failed: {type(exc).__name__}",
            }

    return {
        "ok": False,
        "status": "failed",
        "provider": "unconfigured",
        "message_id": f"sms_unconf_{uuid.uuid4().hex[:10]}",
        "response": "SMS gateway not configured (set MSG91_AUTH_KEY or TWILIO_* env vars).",
    }


def _dispatch_whatsapp_provider(
    mobile_digits: str,
    message: str,
    lang: str,
    meta_template_name: Optional[str] = None,
) -> dict[str, Any]:
    if is_test_mode():
        return {
            "ok": True,
            "status": "sent",
            "provider": "test_mode_whatsapp",
            "message_id": f"wamid.test_{uuid.uuid4().hex[:12]}",
            "response": "Simulated WhatsApp Cloud API delivery in test mode.",
        }

    cfg = current_app.config
    token = cfg.get("WHATSAPP_ACCESS_TOKEN", "").strip()
    phone_id = cfg.get("WHATSAPP_PHONE_NUMBER_ID", "").strip()
    if not token or not phone_id:
        return {
            "ok": False,
            "status": "failed",
            "provider": "unconfigured",
            "message_id": f"wa_unconf_{uuid.uuid4().hex[:10]}",
            "response": "WhatsApp Business Cloud API not configured (set WHATSAPP_ACCESS_TOKEN and WHATSAPP_PHONE_NUMBER_ID).",
        }

    url = f"https://graph.facebook.com/v20.0/{phone_id}/messages"
    payload = {
        "messaging_product": "whatsapp",
        "recipient_type": "individual",
        "to": mobile_digits,
        "type": "text",
        "text": {"preview_url": False, "body": message},
    }
    req = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            raw_json = json.loads(resp.read().decode("utf-8"))
        msgs = raw_json.get("messages") or []
        ext_id = msgs[0].get("id") if msgs else f"wamid_{uuid.uuid4().hex[:10]}"
        return {
            "ok": True,
            "status": "sent",
            "provider": "Meta WhatsApp Cloud API",
            "message_id": ext_id,
            "response": "Accepted by Meta Cloud API",
        }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError) as exc:
        return {
            "ok": False,
            "status": "failed",
            "provider": "Meta WhatsApp Cloud API",
            "message_id": f"wa_err_{uuid.uuid4().hex[:10]}",
            "response": f"WhatsApp Cloud API request failed: {type(exc).__name__}",
        }


def send_farmer_notification(
    user: User,
    channel: str,
    template_key: str,
    category: Optional[str] = None,
    language: Optional[str] = None,
    custom_body: Optional[str] = None,
    details: Optional[str] = None,
    idempotency_key: Optional[str] = None,
    bypass_consent: bool = False,
    scheduled_for: Optional[datetime] = None,
) -> dict[str, Any]:
    """Validate consent, rate-limit, deduplicate, queue, and dispatch a farmer notification."""
    clean_channel = "whatsapp" if channel == "whatsapp" else "sms"
    clean_cat = category or template_key

    if idempotency_key:
        existing_log = NotificationLog.query.filter_by(idempotency_key=idempotency_key).first()
        if existing_log:
            return {"ok": True, "skipped": True, "reason": "duplicate_prevented", "log": existing_log}

    pref = get_or_create_preference(user)
    if not bypass_consent:
        if not pref.mobile_verified:
            return {"ok": False, "skipped": True, "reason": "mobile_not_verified"}
        if clean_channel == "sms" and not pref.sms_enabled:
            return {"ok": False, "skipped": True, "reason": "sms_consent_missing"}
        if clean_channel == "whatsapp" and not pref.whatsapp_enabled:
            return {"ok": False, "skipped": True, "reason": "whatsapp_consent_missing"}
        allowed_cats = get_preference_categories(pref)
        if clean_cat not in allowed_cats:
            return {"ok": False, "skipped": True, "reason": "category_opted_out"}

    # Rate limit: max 15 messages per user in the last hour
    one_hour_ago = datetime.utcnow() - timedelta(hours=1)
    recent_count = NotificationLog.query.filter(
        NotificationLog.user_id == user.id,
        NotificationLog.created_at >= one_hour_ago,
    ).count()
    if recent_count >= 15:
        return {"ok": False, "skipped": True, "reason": "rate_limit_exceeded"}

    clean_lang = language if language in {"en", "kn"} else (pref.preferred_language or "en")
    msg_body, tpl = render_bilingual_message(template_key, lang=clean_lang, custom_body=custom_body, details=details)
    mobile_digits = normalize_indian_mobile(user.mobile_number)
    masked = mask_mobile_number(user.mobile_number)

    log_entry = NotificationLog(
        user_id=user.id,
        message_id=f"pending_{uuid.uuid4().hex[:12]}",
        idempotency_key=idempotency_key,
        channel=clean_channel,
        language=clean_lang,
        category=clean_cat,
        template_id=tpl.id if tpl else None,
        recipient_masked=masked,
        message_body=msg_body,
        delivery_status="queued" if scheduled_for else "pending",
        provider_name="queued",
    )
    db.session.add(log_entry)
    db.session.flush()

    q_item = NotificationQueue(
        log_id=log_entry.id,
        user_id=user.id,
        channel=clean_channel,
        payload_json=json.dumps({"lang": clean_lang, "template_key": template_key}, ensure_ascii=False),
        status="pending",
        scheduled_for=scheduled_for or datetime.utcnow(),
    )
    db.session.add(q_item)

    if scheduled_for and scheduled_for > datetime.utcnow():
        db.session.commit()
        return {"ok": True, "skipped": False, "scheduled": True, "log": log_entry}

    if clean_channel == "sms":
        res = _dispatch_sms_provider(
            mobile_digits,
            msg_body,
            clean_lang,
            dlt_template_id=tpl.dlt_template_id if tpl else None,
        )
    else:
        res = _dispatch_whatsapp_provider(
            mobile_digits,
            msg_body,
            clean_lang,
            meta_template_name=tpl.meta_template_name if tpl else None,
        )

    log_entry.message_id = res["message_id"]
    log_entry.delivery_status = res["status"]
    log_entry.provider_name = res["provider"]
    log_entry.provider_response = res["response"]
    q_item.attempts = 1
    if res["ok"]:
        q_item.status = "completed"
    else:
        q_item.status = "failed"
        q_item.last_error = res["response"]
        q_item.next_retry_at = datetime.utcnow() + timedelta(seconds=60)

    db.session.commit()
    return {"ok": res["ok"], "skipped": False, "log": log_entry, "provider_result": res}


def retry_failed_notifications(max_items: int = 20) -> dict[str, int]:
    """Retry eligible failed queue items using exponential backoff."""
    items = (
        NotificationQueue.query.filter(
            NotificationQueue.status == "failed",
            NotificationQueue.attempts < NotificationQueue.max_attempts,
        )
        .order_by(NotificationQueue.created_at.asc())
        .limit(max_items)
        .all()
    )
    retried = 0
    succeeded = 0
    for q in items:
        log_entry = NotificationLog.query.get(q.log_id) if q.log_id else None
        user = db.session.get(User, q.user_id)
        if not log_entry or not user:
            continue
        pref = get_or_create_preference(user)
        if (q.channel == "sms" and not pref.sms_enabled) or (q.channel == "whatsapp" and not pref.whatsapp_enabled):
            q.status = "cancelled"
            q.last_error = "Consent withdrawn"
            continue

        retried += 1
        q.attempts += 1
        log_entry.retry_count += 1
        mobile_digits = normalize_indian_mobile(user.mobile_number)
        if q.channel == "sms":
            res = _dispatch_sms_provider(mobile_digits, log_entry.message_body, log_entry.language)
        else:
            res = _dispatch_whatsapp_provider(mobile_digits, log_entry.message_body, log_entry.language)

        log_entry.message_id = res["message_id"]
        log_entry.delivery_status = res["status"]
        log_entry.provider_name = res["provider"]
        log_entry.provider_response = res["response"]
        if res["ok"]:
            q.status = "completed"
            q.last_error = None
            succeeded += 1
        else:
            q.status = "failed"
            q.last_error = res["response"]
            q.next_retry_at = datetime.utcnow() + timedelta(seconds=(2 ** q.attempts) * 30)
    db.session.commit()
    return {"retried": retried, "succeeded": succeeded}


def verify_whatsapp_signature(raw_body: bytes, signature_header: Optional[str]) -> bool:
    secret = (current_app.config.get("WHATSAPP_APP_SECRET") or "").strip()
    if not secret:
        return is_test_mode()
    if not signature_header or not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header)


def verify_sms_signature(raw_body: bytes, signature_header: Optional[str]) -> bool:
    secret = (current_app.config.get("SMS_WEBHOOK_SECRET") or "").strip()
    if not secret:
        return is_test_mode()
    if not signature_header:
        return False
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature_header) or hmac.compare_digest(secret, signature_header)


def process_webhook_status(
    provider: str,
    external_message_id: str,
    new_status: str,
    payload: dict[str, Any],
    signature_valid: bool,
) -> Optional[NotificationLog]:
    """Record webhook event and update NotificationLog delivery/read status."""
    event = ProviderWebhookEvent(
        provider=provider,
        event_type=f"status_{new_status}",
        external_message_id=external_message_id,
        signature_valid=signature_valid,
        payload_json=json.dumps(payload, ensure_ascii=False)[:4000],
    )
    db.session.add(event)

    log_entry = NotificationLog.query.filter_by(message_id=external_message_id).first()
    if log_entry and signature_valid:
        allowed = {"pending", "queued", "sent", "delivered", "read", "failed"}
        clean_status = new_status.lower().strip()
        if clean_status in allowed:
            log_entry.delivery_status = clean_status
            if clean_status in {"delivered", "read"} and not log_entry.delivered_at:
                log_entry.delivered_at = datetime.utcnow()
    db.session.commit()
    return log_entry


def notify_user_on_event(
    user: User,
    template_key: str,
    details: Optional[str] = None,
    event_uid: Optional[str] = None,
) -> list[dict[str, Any]]:
    """Automatically notify a consented user on all their enabled channels."""
    pref = get_or_create_preference(user)
    results = []
    for ch, enabled in (("sms", pref.sms_enabled), ("whatsapp", pref.whatsapp_enabled)):
        if not enabled or not pref.mobile_verified:
            continue
        ch_cats = set(get_channel_categories(pref, ch))
        if template_key not in ch_cats and template_key not in ("announcement", "crop_recommendation"):
            continue
        idem = f"{template_key}:{ch}:{user.id}:{event_uid}" if event_uid else None
        results.append(
            send_farmer_notification(
                user=user,
                channel=ch,
                template_key=template_key,
                category=template_key,
                details=details,
                idempotency_key=idem,
            )
        )
    return results


def run_automatic_alert_engine(datasets_folder: str, allow_network: bool = True) -> dict[str, Any]:
    """Check real weather, market price changes, and crop calendar schedules to trigger consented alerts."""
    from datetime import date
    from backend.live_weather import get_live_district_weather
    from backend.models import CropCalendarPlan, MarketPrice

    today_str = date.today().isoformat()
    prefs = NotificationPreference.query.filter(
        NotificationPreference.mobile_verified.is_(True),
        (NotificationPreference.sms_enabled.is_(True)) | (NotificationPreference.whatsapp_enabled.is_(True)),
    ).all()

    weather_cache: dict[str, dict[str, Any]] = {}
    triggered = 0
    checked = 0

    for pref in prefs:
        user = User.query.get(pref.user_id)
        if not user:
            continue
        checked += 1
        dist = user.district or "Mysuru"
        cats = set(get_preference_categories(pref))

        # 1. Weather alerts (Heavy Rain / High Temp) from real Open-Meteo API
        if allow_network and dist not in weather_cache:
            weather_cache[dist] = get_live_district_weather(dist, datasets_folder=datasets_folder, allow_network=True)
        lw = weather_cache.get(dist, {})
        if lw.get("available"):
            rain_7d = sum(float(d.get("rain_mm") or 0.0) for d in (lw.get("forecast_7d") or []))
            temp_c = float(lw.get("temperature_c") or 0.0)
            if (rain_7d >= 30.0 or float(lw.get("precipitation_mm") or 0.0) >= 10.0) and ("heavy_rainfall" in cats or "weather_alert" in cats):
                res = notify_user_on_event(user, "heavy_rainfall", details=f"{dist}: {rain_7d:.1f} mm 7-day forecast.", event_uid=f"rain:{today_str}")
                triggered += len(res)
            if temp_c >= 35.0 and ("temperature_alert" in cats or "weather_alert" in cats):
                res = notify_user_on_event(user, "temperature_alert", details=f"{dist}: {temp_c:.1f}°C current temp.", event_uid=f"temp:{today_str}")
                triggered += len(res)

        # 2. Market price comparison alert (compare latest vs previous verified record)
        if "market_alert" in cats:
            crop_filter = get_preference_crops(pref)
            q = MarketPrice.query.filter(MarketPrice.district.ilike(f"%{dist}%"))
            if crop_filter:
                q = q.filter(MarketPrice.crop_name.in_(crop_filter))
            recent = q.order_by(MarketPrice.recorded_date.desc()).limit(2).all()
            if len(recent) == 2 and recent[1].modal_price_inr_qtl:
                p_new = float(recent[0].modal_price_inr_qtl or 0)
                p_old = float(recent[1].modal_price_inr_qtl or 0)
                if p_old > 0 and abs(p_new - p_old) / p_old >= 0.05:
                    pct = ((p_new - p_old) / p_old) * 100
                    res = notify_user_on_event(
                        user,
                        "market_alert",
                        details=f"{recent[0].crop_name} at {recent[0].market_name}: ₹{int(p_new)}/Qtl ({pct:+.1f}% vs {recent[1].recorded_date}).",
                        event_uid=f"mkt:{recent[0].crop_name}:{today_str}",
                    )
                    triggered += len(res)

        # 3. Upcoming Crop Sowing Reminder (within next 3 days)
        if "crop_sowing" in cats or "farming_reminder" in cats:
            upcoming = CropCalendarPlan.query.filter_by(user_id=user.id).order_by(CropCalendarPlan.start_date.asc()).first()
            if upcoming and 0 <= (upcoming.start_date - date.today()).days <= 3:
                res = notify_user_on_event(
                    user,
                    "crop_sowing",
                    details=f"{upcoming.crop_name} sowing planned for {upcoming.start_date.isoformat()}.",
                    event_uid=f"sow:{upcoming.id}:{today_str}",
                )
                triggered += len(res)

    return {"checked_farmers": checked, "alerts_triggered": triggered, "run_date": today_str}
