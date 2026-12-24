from datetime import datetime, timedelta, UTC

import pytest
from fastapi.testclient import TestClient

from src.crop_platform.api import create_app
from src.crop_platform.config import Settings


API_KEY = "test-api-key-which-is-long-enough-12345"


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        database_path=tmp_path / "crop-test.db",
        environment="test",
        api_key=API_KEY,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def shipment_payload(reference="SHP-TEST-001"):
    return {
        "reference": reference,
        "product_name": "Chilled produce",
        "origin": "Cold Store A",
        "destination": "Distribution Hub B",
        "carrier": "Test Carrier",
        "priority": "normal",
        "target_min_c": 2,
        "target_max_c": 8,
    }


def create_shipment(client, reference="SHP-TEST-001"):
    response = client.post(
        "/api/v1/shipments",
        json=shipment_payload(reference),
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 201
    return response.json()


def test_health_and_empty_dashboard(client):
    assert client.get("/health").json()["status"] == "ok"
    data = client.get("/api/v1/dashboard", headers={"X-API-Key": API_KEY}).json()
    assert data["metrics"]["total_shipments"] == 0
    assert data["metrics"]["temperature_compliance_pct"] is None
    assert data["attention_queue"] == []


def test_write_routes_require_api_key(client):
    response = client.post("/api/v1/shipments", json=shipment_payload())
    assert response.status_code == 401


def test_create_shipment_and_duplicate_reference(client):
    created = create_shipment(client)
    assert created["reference"] == "SHP-TEST-001"
    assert created["risk"]["level"] == "unknown"
    duplicate = client.post(
        "/api/v1/shipments",
        json=shipment_payload(),
        headers={"X-API-Key": API_KEY},
    )
    assert duplicate.status_code == 409


def test_invalid_temperature_band_is_rejected(client):
    payload = shipment_payload("SHP-BAD-BAND")
    payload["target_min_c"] = 8
    payload["target_max_c"] = 2
    response = client.post(
        "/api/v1/shipments",
        json=payload,
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 422


def test_telemetry_updates_risk_and_compliance(client):
    created = create_shipment(client)
    response = client.post(
        f"/api/v1/shipments/{created['id']}/telemetry",
        json={"temperature_c": 12.5, "humidity_percent": 65, "door_open": True},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 201
    detail = client.get(f"/api/v1/shipments/{created['id']}", headers={"X-API-Key": API_KEY}).json()
    assert detail["risk"]["level"] == "critical"
    assert detail["risk"]["excursion_samples"] == 1
    metrics = client.get("/api/v1/dashboard", headers={"X-API-Key": API_KEY}).json()["metrics"]
    assert metrics["telemetry_readings"] == 1
    assert metrics["excursion_readings"] == 1
    assert metrics["temperature_compliance_pct"] == 0.0


def test_status_transitions_are_enforced(client):
    created = create_shipment(client, "SHP-STATUS-001")
    headers = {"X-API-Key": API_KEY}
    invalid = client.patch(
        f"/api/v1/shipments/{created['id']}",
        json={"status": "delivered"},
        headers=headers,
    )
    assert invalid.status_code == 409
    moving = client.patch(
        f"/api/v1/shipments/{created['id']}",
        json={"status": "in_transit"},
        headers=headers,
    )
    assert moving.status_code == 200
    delivered = client.patch(
        f"/api/v1/shipments/{created['id']}",
        json={"status": "delivered"},
        headers=headers,
    )
    assert delivered.status_code == 200
    assert delivered.json()["delivered_at"] is not None


def test_future_telemetry_timestamp_is_rejected(client):
    created = create_shipment(client, "SHP-FUTURE-001")
    future = (datetime.now(UTC) + timedelta(days=1)).isoformat()
    response = client.post(
        f"/api/v1/shipments/{created['id']}/telemetry",
        json={"temperature_c": 4.0, "recorded_at": future},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 409


def test_missing_shipment_returns_not_found(client):
    response = client.get("/api/v1/shipments/not-a-real-id", headers={"X-API-Key": API_KEY})
    assert response.status_code == 404


def test_invalid_query_status_is_rejected(client):
    response = client.get("/api/v1/shipments?status=unknown", headers={"X-API-Key": API_KEY})
    assert response.status_code == 422


def test_read_api_routes_require_api_key(client):
    response = client.get("/api/v1/dashboard")
    assert response.status_code == 401
    allowed = client.get("/api/v1/dashboard", headers={"X-API-Key": API_KEY})
    assert allowed.status_code == 200



def test_batched_shipment_list_keeps_risk_isolated_per_shipment(client):
    first = create_shipment(client, "SHP-BATCH-001")
    second = create_shipment(client, "SHP-BATCH-002")
    client.post(
        f"/api/v1/shipments/{first['id']}/telemetry",
        json={"temperature_c": 14.0},
        headers={"X-API-Key": API_KEY},
    )

    response = client.get(
        "/api/v1/shipments",
        headers={"X-API-Key": API_KEY},
    )

    assert response.status_code == 200
    risks = {item["id"]: item["risk"] for item in response.json()["items"]}
    assert risks[first["id"]]["level"] == "critical"
    assert risks[second["id"]]["level"] == "unknown"



@pytest.mark.parametrize("temperature", [float("nan"), float("inf"), -float("inf")])
def test_non_finite_telemetry_temperatures_are_rejected(client, temperature):
    created = create_shipment(client, f"SHP-NONFINITE-{str(temperature)}")
    response = client.post(
        f"/api/v1/shipments/{created['id']}/telemetry",
        json={"temperature_c": temperature},
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 422


def test_unknown_shipment_fields_are_rejected(client):
    payload = shipment_payload("SHP-UNKNOWN-FIELD")
    payload["temprature_max_c"] = 100
    response = client.post(
        "/api/v1/shipments",
        json=payload,
        headers={"X-API-Key": API_KEY},
    )
    assert response.status_code == 422



@pytest.mark.parametrize("api_key", [None, "", " " * 32, "short"])
def test_production_requires_a_nonblank_long_api_key(tmp_path, api_key):
    settings = Settings(
        database_path=tmp_path / "production.db",
        environment="production",
        api_key=api_key,
    )
    with pytest.raises(ValueError, match="CROP_API_KEY"):
        settings.validate()
