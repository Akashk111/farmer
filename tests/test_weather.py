from datetime import date
import json
from unittest.mock import patch

from backend.live_weather import fetch_historical_year_rainfall
from backend.models import RainfallData


class _FakeHTTPResponse:
    def __init__(self, payload: dict):
        self._body = json.dumps(payload).encode("utf-8")
        self.status = 200
        self.headers = {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_weather_year_selection_2021_to_2026_and_current_year(client):
    """Verify /weather and /api/weather support 2021-2026 and dynamically identify current year."""
    current_year = date.today().year
    expected_years = list(range(current_year, 2020, -1))

    resp = client.get("/api/weather?district=Udupi")
    assert resp.status_code == 200
    data = resp.get_json()
    assert data["current_year"] == current_year
    assert data["selected_year"] == current_year
    assert data["available_years"] == expected_years

    # Test each year 2021..2026 separately
    for yr in [2021, 2022, 2023, 2024, 2025, current_year]:
        api_r = client.get(f"/api/weather?district=Dakshina+Kannada&year={yr}")
        assert api_r.status_code == 200
        assert api_r.get_json()["selected_year"] == yr

        page_r = client.get(f"/weather?district=Dakshina+Kannada&year={yr}")
        assert page_r.status_code == 200
        assert str(yr).encode("utf-8") in page_r.data

    # 2024 & 2025 have seeded historical DB records
    r2024 = client.get("/api/weather?district=Dakshina+Kannada&year=2024").get_json()
    assert len(r2024["records"]) >= 1
    assert r2024["year_stats"]["total_rainfall_mm"] > 0

    r2025 = client.get("/api/weather?district=Dakshina+Kannada&year=2025").get_json()
    assert len(r2025["records"]) >= 1
    assert r2025["year_stats"]["total_rainfall_mm"] > 0


def test_weather_historical_archive_and_2026_ytd_aggregation(app):
    """Verify Open-Meteo Archive aggregation for 2021-2023 historical and 2026 YTD observations."""
    current_year = date.today().year
    mock_archive = {
        "daily": {
            "time": [f"{current_year}-01-05", f"{current_year}-01-06", f"{current_year}-02-10"],
            "precipitation_sum": [12.4, 0.0, 25.6],
            "temperature_2m_mean": [26.0, 27.0, 28.0],
        }
    }
    with patch("urllib.request.urlopen", return_value=_FakeHTTPResponse(mock_archive)):
        ytd = fetch_historical_year_rainfall(
            "Kodagu",
            current_year,
            app.config["DATASETS_FOLDER"],
            allow_network=True,
        )
    assert ytd["available"] is True
    assert ytd["is_ytd"] is True
    assert ytd["ytd_total_mm"] == 38.0
    assert ytd["ytd_rainy_days"] == 2
    assert ytd["latest_observation_date"] == f"{current_year}-02-10"
    assert len(ytd["months"]) == 2

    # Offline/test mode must never fabricate numbers
    off = fetch_historical_year_rainfall(
        "Kodagu",
        2021,
        app.config["DATASETS_FOLDER"],
        allow_network=False,
    )
    assert off["available"] is False
    assert off["ytd_total_mm"] is None
    assert off["error"]
