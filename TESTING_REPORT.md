# Crop Choice Planner — Verification & Testing Report

**Date:** 2026-12-04  
**Server URL:** `http://127.0.0.1:5050`  

## 1. Automated Unit & Integration Test Suite (`pytest`)
Command executed: `./venv/bin/pytest -v`  
Result: **25 passed, 0 failed** (across 6 test modules):
- `tests/test_advanced_modules.py` (5 passed):
  - Unique `.jpg` photographs verified on disk for all 24 crops, 6 soil classes (`red_soil.jpg`, `black_soil.jpg`, `laterite_soil.jpg`, `alluvial_soil.jpg`, `sandy_soil.jpg`, `clay_soil.jpg`), `soil_testing.jpg`, hero farm image, and dashboard cards.
  - Crop disease photo upload (`/disease-detection`): valid JPEG upload produces non-certain preliminary screening + prevention steps + disclaimer; invalid text file rejected safely.
  - Smart Irrigation (`/smart-irrigation`), Profit Calculator (`/profit-calculator`), 11-parameter Fertilizer/Soil Advisor (`/fertilizer-advisor`, including `Sulphur`, `Zinc`, `Iron`, `Copper`, `Manganese`, `Boron` + `POST /soil-health/report/pdf`), Crop Calendar (`/crop-calendar` save/load), Verified Government Schemes (`/schemes`), Bilingual Voice/Chat API (`/api/voice-query` in English & Kannada).
  - Farm Cultivation Log (`/farms/<id>/logs`), Farm Irrigation Log (`/farms/<id>/irrigation`), and Farmer Community (`/community` post with photo, comment, report flag, and admin moderation toggle).
  - Live weather & live AGMARKNET market offline/unconfigured fallback logic without fabricated numbers.
- `tests/test_auth.py` (4 passed): Farmer registration, duplicate email blocking, login/invalid credentials (`401`), unauthorized admin route access (`302`/`403`), CSRF enforcement (`400`).
- `tests/test_districts.py` (4 passed): All 31 Karnataka districts API uniqueness, Shapely validation of `karnataka_state.geojson` & 31 `karnataka_districts.geojson` polygons inside state boundary, `/districts` Leaflet map, `Ramanagara -> Bengaluru South` alias, and district-specific recommendation differences.
- `tests/test_missing_data.py` (4 passed): `NULL` soil preservation, missing rainfall handling, `<50%` insufficient data flag, dataset staleness warnings.
- `tests/test_routes.py` (5 passed): Farm CRUD, end-to-end recommendation + PDF report (`%PDF`), CSV validation, `/market` unavailable state (`Sugarcane` + `Mangaluru APMC`), Kannada `/set-language/kn`, responsive & homepage checks, admin CRUD & REST `/api/recommendations`.
- `tests/test_scoring.py` (3 passed): Weighted scoring math, low-water penalty for high-water crops, district-specific rankings.

## 2. JavaScript Syntax Validation
Command executed: `for f in frontend/static/js/*.js; do node --check "$f" || exit 1; done`  
Result: **Passed (exit code 0)** across `app.js`, `karnataka_map.js`, `opening_intro.js`, `three_farm.js`, `three_hero.js`, `voice_assistant.js`.

## 3. Live Server HTTP, Media, District & API Verification (`http://127.0.0.1:5050`)
- Verified `HTTP 200` on all 16 public/feature routes: `/`, `/crops`, `/soil-health`, `/weather`, `/market`, `/districts`, `/disease-detection`, `/smart-irrigation`, `/profit-calculator`, `/fertilizer-advisor`, `/crop-calendar`, `/schemes`, `/community`, `/compare`, `/about`, `/contact`.
- Verified **all 36 `<img src="/...">` assets** rendered across those pages return `HTTP 200` (`> 500 bytes`).
- Verified `/api/districts` (`count: 31`) and `/api/geojson/karnataka-districts` (`31` features).
- Verified live Open-Meteo API integration via `/api/weather?district=Mandya` returning real live weather (`Mandya 20.6 °C`) and 7-day forecast array.

## 4. Environment & Configuration Notes
- **Live AGMARKNET (`DATA_GOV_IN_API_KEY`) & Live Plant.id Vision (`PLANT_ID_API_KEY`)**: No API keys are hardcoded or present in `.env`; therefore `/market` labels its APMC ledger as `Sample / Reference APMC Mandi Dataset`, and `/disease-detection` runs its local Pillow RGB/HSV preliminary screening heuristic with explicit uncertainty disclosures. Live connections activate automatically when keys are configured in `.env`.
- **Interactive Chrome DevTools Check**: Not completed automatically because Chrome remote debugging (`DevToolsActivePort`) was not active in the host environment. Interactive layout rendering, WebGL/non-WebGL canvas visual playback, desktop/mobile responsive resizing, and live browser console output should be visually confirmed directly in your browser at `http://127.0.0.1:5050`.
