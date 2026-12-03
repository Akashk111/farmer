"""Analytical Crop Leaf & Plant Image Disease Screening Module.

Uses optional external vision API when configured via backend env (PLANT_ID_API_KEY),
and otherwise performs real local Pillow RGB/HSV lesion, chlorosis, rust, and mildew
pixel distribution screening paired with ICAR/UAS Karnataka crop pathology profiles.

Explicitly communicates uncertainty: NEVER claims a certain diagnosis.
"""
from __future__ import annotations

import base64
import json
import os
import urllib.error
import urllib.request
from typing import Any

from PIL import Image


# Representative Karnataka crop disease profiles mapped to visual pixel cues
CROP_DISEASE_PROFILES: dict[str, list[dict[str, Any]]] = {
    "Paddy": [
        {
            "name": "Rice Blast (Magnaporthe oryzae)",
            "cue": "necrosis",
            "indicators": "Spindle/diamond-shaped grey-centered lesions with brown margins on leaves and neck nodes.",
            "prevention": [
                "Use certified blast-tolerant varieties and avoid excess nitrogenous top-dressing.",
                "Maintain field sanitation by clearing collateral weed hosts along bunds.",
                "Ensure balanced potash nutrition and proper spacing for airflow.",
            ],
        },
        {
            "name": "Bacterial Leaf Blight / Sheath Blight",
            "cue": "chlorosis",
            "indicators": "Yellow-to-straw water-soaked streaks starting near leaf tips or margins.",
            "prevention": [
                "Avoid clipping seedling tips before transplanting and avoid stagnant flood irrigation.",
                "Drain standing water temporarily if symptoms spread rapidly.",
                "Consult your local Raitha Samparka Kendra / KVK before applying copper or bactericide sprays.",
            ],
        },
    ],
    "Ragi": [
        {
            "name": "Finger Millet Blast (Pyricularia grisea)",
            "cue": "necrosis",
            "indicators": "Elliptical greyish-brown spots on leaves, peduncle neck, or finger ears.",
            "prevention": [
                "Sow resistant Karnataka GPU-series varieties recommended by UAS Bangalore.",
                "Perform dry seed treatment only as advised by local extension officers.",
                "Remove severely affected earheads early to limit secondary spread.",
            ],
        },
        {
            "name": "Nitrogen / Moisture Chlorosis or Viral Mottle",
            "cue": "chlorosis",
            "indicators": "Uniform pale yellowing across lower foliage or stunted yellow streaking.",
            "prevention": [
                "Check top-soil moisture and verify Soil Health Card nitrogen & zinc levels.",
                "Rogue isolated mottled plants early and keep sucking-pest weeds in check.",
            ],
        },
    ],
    "Coffee": [
        {
            "name": "Coffee Leaf Rust (Hemileia vastatrix)",
            "cue": "rust",
            "indicators": "Powdery orange-yellow pustules on leaf undersides with chlorotic upper halos.",
            "prevention": [
                "Prune dense foliage and regulate shade canopy (~50% filtered shade) for aeration.",
                "Clear fallen infected leaves from the basin and improve drainage.",
                "Contact the Coffee Board Extension Officer / CCRI helpline for seasonal Bordeaux timing.",
            ],
        },
        {
            "name": "Black Rot / Koleroga",
            "cue": "dark_blight",
            "indicators": "Blackening and rotting of leaves, twigs, and berry clusters during continuous Malnad monsoon.",
            "prevention": [
                "Maintain shade lopping and clear stagnant rainwater trenches before peak monsoon.",
                "Collect and destroy blackened twigs outside the estate.",
            ],
        },
    ],
    "Arecanut": [
        {
            "name": "Koleroga / Mahali (Fruit Rot — Phytophthora)",
            "cue": "dark_blight",
            "indicators": "Dark water-soaked patches and nut drop during heavy coastal/Malnad rains.",
            "prevention": [
                "Practice clean basin drainage and remove fallen affected nuts promptly.",
                "Apply preventive pre-monsoon crown management in consultation with CPCRI/KVK.",
            ],
        },
        {
            "name": "Yellow Leaf Disease / Nutrient Deficiency",
            "cue": "chlorosis",
            "indicators": "Yellowing advancing from outer leaf tips inward along midribs.",
            "prevention": [
                "Test soil pH and organic carbon; apply recommended organic manure and dolomite where acidic.",
                "Avoid waterlogging in valley palms by cleaning drainage channels.",
            ],
        },
    ],
    "Vegetables": [
        {
            "name": "Early / Late Blight (Alternaria / Phytophthora)",
            "cue": "necrosis",
            "indicators": "Concentric brown target rings or dark water-soaked patches with yellow halos.",
            "prevention": [
                "Stake plants and prune lower leaves touching wet soil.",
                "Avoid overhead evening irrigation; prefer drip or morning root watering.",
                "Rotate Solanaceous crops (tomato/brinjal) with pulses or cereals next season.",
            ],
        },
        {
            "name": "Powdery Mildew / Leaf Curl Stress",
            "cue": "white_mildew",
            "indicators": "White talcum-like dusty patches on upper leaves or upward curling foliage.",
            "prevention": [
                "Remove heavily infected old leaves carefully into a closed bag.",
                "Monitor whitefly/thrips with yellow sticky traps and seek KVK guidance on safe botanical sprays.",
            ],
        },
    ],
    "General": [
        {
            "name": "Fungal Leaf Spot / Blight (Possible)",
            "cue": "necrosis",
            "indicators": "Localized brown/tan necrotic spots, lesions, or scorched margins.",
            "prevention": [
                "Isolate or prune badly spotted leaves and improve airflow between plant rows.",
                "Avoid splashing soil onto leaves during watering and remove crop debris after harvest.",
                "Show a clear leaf photo & sample to your nearest Raitha Samparka Kendra / KVK plant clinic.",
            ],
        },
        {
            "name": "Chlorosis / Nutrient or Moisture Stress (Possible)",
            "cue": "chlorosis",
            "indicators": "Broad yellowing or pale green discoloration across leaf tissue.",
            "prevention": [
                "Verify Soil pH, Nitrogen, and Iron/Zinc levels with a laboratory Soil Health Card.",
                "Check root-zone drainage to ensure yellowing is not caused by waterlogging.",
            ],
        },
    ],
}


def _analyze_pixels_local(image_path: str) -> dict[str, float]:
    """Compute real RGB/HSV color signature fractions of a resized crop photograph."""
    with Image.open(image_path) as im:
        rgb = im.convert("RGB")
        rgb.thumbnail((240, 240))
        hsv = rgb.convert("HSV")
        pixels_rgb = list(rgb.getdata())
        pixels_hsv = list(hsv.getdata())

    total = max(len(pixels_rgb), 1)
    healthy_green = 0
    chlorotic_yellow = 0
    necrotic_brown = 0
    rust_orange = 0
    white_powdery = 0
    dark_blight = 0

    for (r, g, b), (h, s, v) in zip(pixels_rgb, pixels_hsv):
        # Pillow H is 0..255 (mapped from 0..360 deg: green ~50..115, yellow ~28..49, orange/rust ~10..27)
        if v < 48 and s > 25:
            dark_blight += 1
        elif s < 35 and v > 195:
            white_powdery += 1
        elif 48 <= h <= 118 and s >= 45 and v >= 45:
            healthy_green += 1
        elif 26 <= h < 48 and s >= 55 and v >= 70:
            chlorotic_yellow += 1
        elif 8 <= h < 26 and s >= 75 and v >= 65:
            rust_orange += 1
        elif (h < 28 or h > 235) and 35 <= v <= 150 and s >= 30:
            necrotic_brown += 1

    return {
        "healthy_green_pct": round((healthy_green / total) * 100, 1),
        "chlorosis_yellow_pct": round((chlorotic_yellow / total) * 100, 1),
        "necrosis_brown_pct": round((necrotic_brown / total) * 100, 1),
        "rust_orange_pct": round((rust_orange / total) * 100, 1),
        "white_mildew_pct": round((white_powdery / total) * 100, 1),
        "dark_blight_pct": round((dark_blight / total) * 100, 1),
    }


def _try_plant_id_api(image_path: str, api_key: str) -> dict[str, Any] | None:
    if not api_key:
        return None
    try:
        with open(image_path, "rb") as f:
            b64 = base64.b64encode(f.read()).decode("ascii")
        payload = json.dumps({"images": [f"data:image/jpeg;base64,{b64}"], "similar_images": False}).encode("utf-8")
        req = urllib.request.Request(
            "https://crop.kindwise.com/api/v1/identification",
            data=payload,
            headers={"Content-Type": "application/json", "Api-Key": api_key},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=8) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        diseases = ((data.get("result") or {}).get("disease") or {}).get("suggestions") or []
        if not diseases:
            return None
        top = diseases[0]
        conf = round(min(float(top.get("probability", 0.45)) * 100, 88.0), 1)
        return {
            "mode": "Live Vision API (Kindwise / Plant.id Crop Health)",
            "is_live_ai": True,
            "possible_disease": top.get("name", "Unspecified Stress"),
            "confidence_pct": conf,
            "confidence_label": "Moderate-High Visual Match (Verify with Agronomist)" if conf >= 65 else "Low-Moderate Visual Match",
            "suggestions": [
                d.get("name") for d in diseases[:3]
            ],
        }
    except (urllib.error.URLError, TimeoutError, ValueError, OSError):
        return None


def analyze_crop_photo(
    image_path: str,
    crop_name: str = "General",
    plant_id_api_key: str = "",
    allow_network: bool = True,
) -> dict[str, Any]:
    """Screen a crop leaf/plant photo and return non-deterministic possible findings + safe steps."""
    metrics = _analyze_pixels_local(image_path)

    live_res = _try_plant_id_api(image_path, plant_id_api_key) if (allow_network and plant_id_api_key) else None
    profile_list = CROP_DISEASE_PROFILES.get(crop_name) or CROP_DISEASE_PROFILES["General"]

    if live_res:
        candidates = profile_list
        return {
            "crop_name": crop_name,
            "mode": live_res["mode"],
            "is_live_ai": True,
            "possible_disease": f"{live_res['possible_disease']} (Screening Match)",
            "confidence_pct": live_res["confidence_pct"],
            "confidence_label": live_res["confidence_label"],
            "pixel_metrics": metrics,
            "other_possibilities": live_res.get("suggestions", []),
            "indicators": candidates[0]["indicators"],
            "prevention_steps": candidates[0]["prevention"],
            "disclaimer": "Important: Image analysis is only a preliminary visual aid, never a confirmed laboratory diagnosis. Confirm with a Plant Clinic / Raitha Samparka Kendra before chemical application.",
        }

    # Heuristic scoring across visual cues (never claims > 76% certainty locally)
    stress_sum = (
        metrics["chlorosis_yellow_pct"]
        + metrics["necrosis_brown_pct"]
        + metrics["rust_orange_pct"]
        + metrics["dark_blight_pct"]
    )
    dominant_cue = max(
        [
            ("chlorosis", metrics["chlorosis_yellow_pct"]),
            ("necrosis", metrics["necrosis_brown_pct"]),
            ("rust", metrics["rust_orange_pct"]),
            ("white_mildew", metrics["white_mildew_pct"]),
            ("dark_blight", metrics["dark_blight_pct"]),
        ],
        key=lambda x: x[1],
    )

    if metrics["healthy_green_pct"] >= 58.0 and stress_sum < 15.0:
        return {
            "crop_name": crop_name,
            "mode": "Local Image Color/Lesion Screen (Demo Heuristic — No Live Vision Key Configured)",
            "is_live_ai": False,
            "possible_disease": f"Mostly Healthy Green Foliage Observed ({crop_name}) — Low Stress Signal",
            "confidence_pct": round(min(72.0, 42.0 + metrics["healthy_green_pct"] * 0.35), 1),
            "confidence_label": "Preliminary Visual Screen Only (Uncertain)",
            "pixel_metrics": metrics,
            "other_possibilities": [p["name"] for p in profile_list],
            "indicators": "High healthy chlorophyll green area with low yellow/brown lesion coverage detected in frame.",
            "prevention_steps": [
                "Continue weekly field scouting on leaf undersides during morning hours.",
                "Maintain clean field bunds, proper drainage, and balanced organic soil nutrition.",
                "If subtle spots exist under poor lighting, upload a sharp close-up of a single affected leaf.",
            ],
            "disclaimer": "Uncertain Preliminary Screen: Local pixel-distribution analysis cannot see microscopic spores or systemic viruses. Never treat this as a confirmed diagnosis; consult your Taluk Raitha Samparka Kendra / KVK.",
        }

    # Pick closest matching pathology profile for crop & dominant cue
    matched = next((p for p in profile_list if p["cue"] == dominant_cue[0]), profile_list[0])
    raw_conf = 34.0 + min(38.0, stress_sum * 0.85)
    conf_pct = round(min(74.0, raw_conf), 1)

    return {
        "crop_name": crop_name,
        "mode": "Local Image Color/Lesion Screen (Demo Heuristic — No Live Vision Key Configured)",
        "is_live_ai": False,
        "possible_disease": f"Possible {matched['name']}",
        "confidence_pct": conf_pct,
        "confidence_label": f"Moderate Preliminary Match (~{conf_pct}% heuristic — Not Certain)" if conf_pct >= 52 else f"Low Preliminary Match (~{conf_pct}% heuristic — Highly Uncertain)",
        "pixel_metrics": metrics,
        "other_possibilities": [p["name"] for p in profile_list if p["name"] != matched["name"]],
        "indicators": f"{matched['indicators']} Detected frame signals: {metrics['chlorosis_yellow_pct']}% chlorotic yellow, {metrics['necrosis_brown_pct']}% brown necrotic zones, {metrics['dark_blight_pct']}% dark wet zones.",
        "prevention_steps": matched["prevention"],
        "disclaimer": "Important Uncertainty Notice: This automated screen cannot confirm a plant disease with certainty (nutrient deficiency, sunscald, and pest damage often look similar). Confirm with an agronomist at your nearest KVK or Raitha Samparka Kendra before purchasing pesticides.",
    }
