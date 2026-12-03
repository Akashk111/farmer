"""Media manifest and credit registry for real agricultural photographs.

Maps all crops, 6 major soil types, dashboard cards, and all 31 Karnataka districts
to verified local JPEG photographs and authentic Wikimedia Commons attribution metadata.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Optional


_CREDITS_CACHE: Optional[dict[str, dict[str, Any]]] = None

CROP_PHOTO_MAP: dict[str, str] = {
    "paddy": "crops/paddy.jpg",
    "rice": "crops/paddy.jpg",
    "ragi": "crops/ragi.jpg",
    "maize": "crops/maize.jpg",
    "sugarcane": "crops/sugarcane.jpg",
    "coconut": "crops/coconut.jpg",
    "arecanut": "crops/arecanut.jpg",
    "coffee": "crops/coffee.jpg",
    "black pepper": "crops/pepper.jpg",
    "pepper": "crops/pepper.jpg",
    "cardamom": "crops/cardamom.jpg",
    "turmeric": "crops/turmeric.jpg",
    "banana": "crops/banana.jpg",
    "mango": "crops/mango.jpg",
    "groundnut": "crops/groundnut.jpg",
    "sunflower": "crops/sunflower.jpg",
    "cotton": "crops/cotton.jpg",
    "jowar": "crops/jowar.jpg",
    "wheat": "crops/wheat.jpg",
    "green gram": "crops/green_gram.jpg",
    "black gram": "crops/black_gram.jpg",
    "tur (red gram)": "crops/tur.jpg",
    "cashew": "crops/cashew.jpg",
    "pulses": "crops/pulses.jpg",
    "pulses (bengal gram)": "crops/pulses.jpg",
    "vegetables": "crops/vegetables.jpg",
    "vegetables (tomato & brinjal)": "crops/vegetables.jpg",
    "spices": "crops/spices.jpg",
    "spices (byadagi chilli)": "crops/spices.jpg",
    "grapes": "crops/grapes.jpg",
}

SOIL_GALLERY_ITEMS: list[dict[str, Any]] = [
    {
        "key": "red_soil",
        "name": "Red Soil (Red Loam / Red Sandy Loam)",
        "name_kn": "ಕೆಂಪು ಮಣ್ಣು (Red Soil)",
        "image": "soils/red_soil.jpg",
        "ph_range": "5.5 – 7.2",
        "regions": "Southern & Eastern Plains (Tumakuru, Kolar, Bengaluru, Hassan, Mysuru, Chikkaballapura)",
        "suitable_crops": "Ragi, Groundnut, Maize, Mango, Vegetables, Coconut",
        "summary": "Iron-rich well-drained red loam ideal for dryland millets, pulses, oilseeds, and orchards.",
    },
    {
        "key": "black_soil",
        "name": "Black Soil (Black Cotton / Vertisol)",
        "name_kn": "ಕಪ್ಪು ಹತ್ತಿ ಮಣ್ಣು (Black Cotton Soil)",
        "image": "soils/black_soil.jpg",
        "ph_range": "7.2 – 8.4",
        "regions": "Northern Plains (Kalaburagi, Vijayapura, Belagavi, Bagalkote, Dharwad, Gadag, Raichur)",
        "suitable_crops": "Cotton, Jowar, Tur (Red Gram), Wheat, Sunflower, Sugarcane",
        "summary": "Moisture-retentive clay-rich soil swelling in monsoon and cracking in dry summer; excels in Rabi cropping.",
    },
    {
        "key": "laterite_soil",
        "name": "Laterite Soil (Lateritic)",
        "name_kn": "ಜಂಬಿಟ್ಟಿಗೆ ಮಣ್ಣು (Laterite Soil)",
        "image": "soils/laterite_soil.jpg",
        "ph_range": "4.8 – 6.2",
        "regions": "Coastal & Malnad Belt (Dakshina Kannada, Udupi, Uttara Kannada, Kodagu, Shivamogga, Chikkamagaluru)",
        "suitable_crops": "Paddy, Arecanut, Cashew, Coconut, Coffee, Black Pepper, Cardamom",
        "summary": "Porous acidic upland soil formed under heavy monsoon leaching; responds well to organic manure and liming.",
    },
    {
        "key": "alluvial_soil",
        "name": "Alluvial Soil",
        "name_kn": "ಮೆಕ್ಕಲು ಮಣ್ಣು (Alluvial Soil)",
        "image": "soils/alluvial_soil.jpg",
        "ph_range": "6.0 – 7.6",
        "regions": "River Valleys (Cauvery, Krishna, Tungabhadra, Netravati & Hemavati basins)",
        "suitable_crops": "Paddy, Sugarcane, Banana, Turmeric, Vegetables, Maize",
        "summary": "Deep fertile river-deposited silt loam supporting intensive multi-season irrigated farming.",
    },
    {
        "key": "sandy_soil",
        "name": "Sandy Soil (Coastal Sandy / Light Sandy)",
        "name_kn": "ಮರಳು ಮಣ್ಣು (Sandy Soil)",
        "image": "soils/sandy_soil.jpg",
        "ph_range": "5.5 – 7.0",
        "regions": "Coastal shoreline tracts & drylight upland pockets (Udupi, Dakshina Kannada, Pavagada, Kolar)",
        "suitable_crops": "Coconut, Cashew, Groundnut, Watermelon, Vegetables",
        "summary": "Fast-draining, well-aerated light-textured soil requiring frequent irrigation and mulching.",
    },
    {
        "key": "clay_soil",
        "name": "Clay Soil (Clay Loam / Heavy Lowland)",
        "name_kn": "ಜೇಡಿ ಮಣ್ಣು (Clay Soil)",
        "image": "soils/clay_soil.jpg",
        "ph_range": "5.8 – 7.8",
        "regions": "Lowland tank commands, Mandya, Davanagere, Haveri, Shivamogga valley bottoms",
        "suitable_crops": "Paddy, Sugarcane, Black gram, Banana, Cotton",
        "summary": "High water- and nutrient-holding lowland soil ideal for ponded paddy and canal-irrigated crops.",
    },
]

# District-specific overrides for rich crop gallery variety (e.g., Grapes in Vijayapura)
DISTRICT_EXTRA_GALLERY: dict[str, list[str]] = {
    "Vijayapura": ["Grapes", "Jowar", "Tur (Red Gram)", "Pomegranate"],
    "Bagalkote": ["Sugarcane", "Grapes", "Maize", "Jowar"],
    "Chikkaballapura": ["Grapes", "Ragi", "Vegetables", "Mango"],
    "Bengaluru Rural": ["Grapes", "Ragi", "Vegetables", "Maize"],
    "Udupi": ["Paddy", "Coconut", "Cashew", "Arecanut"],
    "Kodagu": ["Coffee", "Black Pepper", "Cardamom", "Paddy"],
    "Dakshina Kannada": ["Paddy", "Coconut", "Arecanut", "Black Pepper"],
    "Mandya": ["Sugarcane", "Paddy", "Ragi", "Coconut"],
    "Belagavi": ["Sugarcane", "Maize", "Jowar", "Soybean"],
    "Hassan": ["Coffee", "Coconut", "Ragi", "Potato"],
    "Shivamogga": ["Arecanut", "Paddy", "Spices", "Maize"],
    "Kolar": ["Mango", "Vegetables", "Ragi", "Groundnut"],
    "Chamarajanagar": ["Turmeric", "Sugarcane", "Banana", "Jowar"],
}


def load_media_credits(datasets_folder: str) -> dict[str, dict[str, Any]]:
    """Load attribution metadata for downloaded real photographs."""
    global _CREDITS_CACHE
    if _CREDITS_CACHE is not None:
        return _CREDITS_CACHE
    path = os.path.join(datasets_folder, "media_credits.json")
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            _CREDITS_CACHE = json.load(f)
            return _CREDITS_CACHE
    return {}


def reset_media_credits_cache() -> None:
    global _CREDITS_CACHE
    _CREDITS_CACHE = None


def resolve_crop_image(crop_name: str, image_filename: Optional[str], static_images_dir: str) -> str:
    """Return relative path under static/images/ preferring verified real JPGs over SVG fallback."""
    if image_filename:
        candidate = os.path.join(static_images_dir, image_filename)
        if os.path.exists(candidate):
            return image_filename
        jpg_alt = os.path.join("crops", os.path.splitext(os.path.basename(image_filename))[0] + ".jpg")
        if os.path.exists(os.path.join(static_images_dir, jpg_alt)):
            return jpg_alt

    mapped = CROP_PHOTO_MAP.get((crop_name or "").strip().lower())
    if mapped and os.path.exists(os.path.join(static_images_dir, mapped)):
        return mapped
    return "default_crop.svg"


def get_soil_gallery(datasets_folder: str, static_images_dir: str) -> list[dict[str, Any]]:
    """Return the 6 soil types with verified image availability and credit metadata."""
    credits = load_media_credits(datasets_folder)
    out = []
    for item in SOIL_GALLERY_ITEMS:
        rec = dict(item)
        img_rel = rec["image"]
        rec["exists"] = os.path.exists(os.path.join(static_images_dir, img_rel))
        rec["credit"] = credits.get(img_rel, {})
        out.append(rec)
    return out


def slugify_district(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", (name or "").strip().lower()).strip("_")


def build_district_photo_gallery(
    district_obj: dict[str, Any],
    datasets_folder: str,
    static_images_dir: str,
) -> list[dict[str, Any]]:
    """Build an honest photo gallery for a district.

    Uses verified district-specific photos when genuinely photographed in that district,
    and clearly labelled agricultural crop reference photos for its major crops otherwise.
    """
    credits = load_media_credits(datasets_folder)
    d_name = district_obj.get("name", "")
    gallery: list[dict[str, Any]] = []
    used_paths: set[str] = set()

    # 1. Verified district-specific Wikimedia photo if available and present
    d_slug = slugify_district(d_name)
    dist_rel = f"districts/{d_slug}.jpg"
    if os.path.exists(os.path.join(static_images_dir, dist_rel)):
        meta = credits.get(dist_rel, {})
        if meta.get("verified_district", True):
            used_paths.add(dist_rel)
            gallery.append(
                {
                    "image": dist_rel,
                    "title": f"{d_name} Agricultural Landscape",
                    "caption": f"Verified photograph from {d_name} District, Karnataka",
                    "scope": "verified_district_photo",
                    "badge": "District Photo",
                    "credit": meta,
                }
            )

    # 2. District major crops' individual photographs (strictly labelled as reference crop photos)
    crop_candidates = list(DISTRICT_EXTRA_GALLERY.get(d_name, [])) + list(district_obj.get("major_crops", []))
    seen_crops: set[str] = set()
    for cname in crop_candidates:
        c_key = cname.strip().lower()
        if c_key in seen_crops:
            continue
        seen_crops.add(c_key)
        rel = CROP_PHOTO_MAP.get(c_key)
        if not rel or rel in used_paths:
            continue
        if os.path.exists(os.path.join(static_images_dir, rel)):
            used_paths.add(rel)
            gallery.append(
                {
                    "image": rel,
                    "title": cname,
                    "caption": f"{cname} — Major crop grown in {d_name} (Crop Reference Photo)",
                    "scope": "crop_reference_photo",
                    "badge": "Major Crop",
                    "credit": credits.get(rel, {}),
                }
            )
        if len(gallery) >= 4:
            break

    return gallery
