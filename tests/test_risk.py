from datetime import datetime, timedelta, timezone

from src.crop_platform.risk import evaluate_shipment


def shipment(**overrides):
    value = {
        "target_min_c": 2.0,
        "target_max_c": 8.0,
        "status": "in_transit",
        "eta_utc": None,
    }
    value.update(overrides)
    return value


def reading(temperature, *, door_open=False, recorded_at=None):
    return {
        "temperature_c": temperature,
        "door_open": door_open,
        "recorded_at": recorded_at or datetime.now(timezone.utc).isoformat(),
    }


def test_no_samples_is_unknown_not_zero_risk():
    result = evaluate_shipment(shipment(), [])
    assert result["score"] is None
    assert result["level"] == "unknown"
    assert result["sample_count"] == 0


def test_in_band_samples_produce_low_risk():
    result = evaluate_shipment(shipment(), [reading(4.0), reading(5.5)])
    assert result["score"] == 0
    assert result["level"] == "low"
    assert result["excursion_samples"] == 0


def test_out_of_band_latest_sample_escalates_risk():
    result = evaluate_shipment(shipment(), [reading(4.0), reading(12.0)])
    assert result["excursion_samples"] == 1
    assert result["score"] >= 50
    assert result["level"] in {"high", "critical"}
    assert any("outside" in reason for reason in result["reasons"])


def test_latest_door_open_and_overdue_increase_score():
    now = datetime.now(timezone.utc)
    eta = (now - timedelta(minutes=20)).isoformat()
    baseline = evaluate_shipment(
        shipment(status="in_transit", eta_utc=eta),
        [reading(5.0, door_open=False)],
        now=now,
    )
    with_door = evaluate_shipment(
        shipment(status="in_transit", eta_utc=eta),
        [reading(5.0, door_open=True)],
        now=now,
    )
    assert with_door["score"] > baseline["score"]
    assert any("ETA" in reason for reason in with_door["reasons"])


def test_delivered_shipment_is_not_scored_as_overdue():
    now = datetime.now(timezone.utc)
    eta = (now - timedelta(days=1)).isoformat()
    result = evaluate_shipment(
        shipment(status="delivered", eta_utc=eta),
        [reading(5.0)],
        now=now,
    )
    assert result["score"] == 0
    assert not any("ETA" in reason for reason in result["reasons"])
