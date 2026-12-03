# Crop Choice Planner

**Smart Agricultural Decision Support System for Small Farmers**

Crop Choice Planner is a full-stack Flask web application designed to help small farmers, agricultural students, and extension officers evaluate crop suitability based on soil health, seasonal timing, rainfall and irrigation availability, and production/market risk profiles.

The initial demonstration dataset focuses on **Karnataka, India**, with detailed coverage for **Dakshina Kannada** district alongside selected comparative districts (Udupi, Mandya, Hassan, Haveri, and Tumakuru).

---

## Key Features

- **Weighted Crop Suitability Engine:** Scores crops on a normalized 0–100 scale across four configurable factors:
  - **Soil Suitability (30%)**: Soil type compatibility, soil pH bounds, and N-P-K availability.
  - **Season Suitability (25%)**: Kharif, Rabi, Summer, or Perennial alignment and district agro-climatic fit.
  - **Water & Rainfall Suitability (25%)**: Irrigation availability (Low/Medium/High) and seasonal/annual rainfall bounds.
  - **Production & Market Risk (20%)**: Agronomic risk, rainfall variability, and historical APMC price volatility (higher risk score = lower risk).
- **Honest Missing-Data & Uncertainty Handling:**
  - Missing soil or rainfall inputs remain `NULL` and are **never** silently converted to `0`.
  - Data completeness percentage is calculated separately from crop suitability.
  - Incomplete inputs trigger explicit provisional warnings, list the exact missing fields, and link back to farm profile updates.
  - Statistical variability (Coefficient of Variation) is computed only when sufficient historical records exist.
- **Bilingual Farmer Interface (English & ಕನ್ನಡ):** Switch languages directly from the navigation bar across navigation, forms, dashboards, warnings, and recommendation explanations.
- **18 Connected Pages & REST API:** Landing page, registration/login, farmer dashboard with Chart.js graphs, multi-farm profile manager, crop planner, top-5 results, 3-crop comparison, crop library & detail sheets, weather/rainfall module, market price analysis, history, ReportLab PDF reports, admin dashboard, crop database management, CSV data management, project info, and help desk.
- **Security & Validation:** Werkzeug password hashing, role-based access control (`farmer` / `admin`), Flask-WTF CSRF protection, `HttpOnly`/`SameSite=Lax` sessions, SQLAlchemy ORM queries, and strict CSV schema/bounds validation.

---

## Project Structure

```text
crop-choice-planner/
├── app.py                     # Flask application factory, CLI commands & error handlers
├── config.py                  # Development, Testing, and Production configurations
├── requirements.txt
├── .env.example
├── .gitignore
├── backend/
│   ├── models.py              # 12 SQLAlchemy ORM tables
│   ├── routes.py              # Web routes & REST API endpoints
│   ├── auth.py                # Session authentication & role decorators
│   ├── scoring.py             # Deterministic crop suitability engine
│   ├── uncertainty.py         # Completeness, CV, and dataset staleness checks
│   ├── recommendation.py      # Recommendation pipeline & history persistence
│   ├── data_validation.py     # Farm & CSV upload validation
│   ├── seed.py                # Reference dataset seeding & ingestion
│   ├── report_generator.py    # ReportLab PDF report builder
│   └── i18n.py                # English & Kannada translations
├── frontend/
│   ├── templates/             # 18+ responsive Jinja2 templates
│   └── static/
│       ├── css/style.css
│       ├── js/app.js
│       └── images/            # Custom SVG hero & crop illustrations
├── datasets/
│   ├── app_config.json        # Districts, taluks, soils, weights config
│   ├── crop_data.csv          # Demonstration Karnataka crop parameters
│   ├── soil_data.csv          # Demonstration district/taluk soil baselines
│   ├── rainfall_data.csv      # Demonstration IMD-structured rainfall series
│   └── market_data.csv        # Demonstration AGMARKNET-structured mandi prices
├── instance/                  # SQLite database directory
├── uploads/                   # Validated admin CSV uploads
└── tests/                     # Pytest suite covering 18 verification scenarios
```

---

## Local Setup & Database Initialization

1. **Create and activate a virtual environment:**
   ```bash
   python3 -m venv venv
   source venv/bin/activate
   ```

2. **Install dependencies:**
   ```bash
   pip install -r requirements.txt
   ```

3. **Configure environment variables:**
   ```bash
   cp .env.example .env
   # Edit .env and set a strong random SECRET_KEY
   ```

4. **Initialize the SQLite database & seed demonstration datasets:**
   ```bash
   flask --app app init-db
   ```
   *(The app also initializes tables and seeds reference datasets automatically on first boot if the database is empty.)*

5. **Create an Administrator account securely (no hardcoded production passwords):**
   ```bash
   flask --app app create-admin
   ```

6. **Run the development server:**
   ```bash
   python app.py
   ```
   Open `http://127.0.0.1:5000` in your browser.

---

## Running Automated Tests

```bash
./venv/bin/pytest -v
```

---

## External API Fallback & Data Provenance

- **Weather & Rainfall:** When `OPENWEATHER_API_KEY` is unset, the application clearly labels weather/rainfall views as using the **Demonstration Historical IMD Normals Dataset** and never fabricates live forecasts.
- **Market Prices:** When `DATA_GOV_IN_API_KEY` is unset, market analysis uses the **Demonstration AGMARKNET-Structured Mandi Dataset**. If a selected crop/market has no recorded entries, the UI displays an honest **Market Data Unavailable** notice rather than inventing prices.
- **Disclaimer:** All scores and rankings are analytical decision support and do **not** guarantee crop yield or future market profit.

---

## Production Deployment Notes

This application uses Flask with server-side sessions, local SQLite storage (`instance/crop_planner.db`), and CSV upload storage (`uploads/`).

- **Recommended Hosting:** Deploy on a persistent Python web service such as **Render**, **Railway**, **Fly.io**, **PythonAnywhere**, or a **Linux VPS (Ubuntu + Nginx + Gunicorn)**.
- **Note on Serverless Platforms (e.g., Vercel):** A conventional persistent Flask + SQLite app cannot persist local SQLite writes across ephemeral serverless invocations on Vercel without migrating to an external managed database (e.g., PostgreSQL via `DATABASE_URL`) and adapting to WSGI serverless handlers.
- **Production Startup Command (Gunicorn):**
  ```bash
  export FLASK_ENV=production
  export SECRET_KEY="<your-64-char-random-secret>"
  export SESSION_COOKIE_SECURE=true
  gunicorn -w 2 -b 0.0.0.0:8000 app:app
  ```
- For multi-worker production deployments, set `DATABASE_URL` to a managed PostgreSQL URI so SQLite file locking does not bottleneck concurrent writes.
