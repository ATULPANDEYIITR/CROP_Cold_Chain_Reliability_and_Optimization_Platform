"""Deterministic, explainable shipment risk heuristic.

This is an operational triage aid, not a validated food-safety or shelf-life model.
"""

from datetime import datetime, timezone
from typing import Any


METHOD_VERSION = "CROP-RISK-HEURISTIC-v1"


def _parse_datetime(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        parsed = value
    else:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def evaluate_shipment(
    shipment: dict[str, Any],
    readings: list[dict[str, Any]],
    now: datetime | None = None,
) -> dict[str, Any]:
    """Score one shipment from its target band, samples, door state, and ETA."""
    if not readings:
        return {
            "score": None,
            "level": "unknown",
            "method": METHOD_VERSION,
            "sample_count": 0,
            "excursion_samples": 0,
            "latest_temperature_c": None,
            "reasons": ["No telemetry has been recorded for this shipment."],
            "recommendations": ["Record a temperature reading to establish a baseline."],
        }

    current = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    low = float(shipment["target_min_c"])
    high = float(shipment["target_max_c"])
    width = max(high - low, 1.0)
    ordered = sorted(
        readings,
        key=lambda item: _parse_datetime(item["recorded_at"]) or datetime.min.replace(tzinfo=timezone.utc),
    )
    temperatures = [float(item["temperature_c"]) for item in ordered]
    outside = [value for value in temperatures if value < low or value > high]
    max_deviation = max(
        (max(low - value, value - high, 0.0) for value in temperatures),
        default=0.0,
    )
    latest = ordered[-1]
    latest_temperature = float(latest["temperature_c"])
    latest_outside = latest_temperature < low or latest_temperature > high
    latest_door_open = bool(latest.get("door_open", False))

    excursion_component = 40.0 * len(outside) / len(temperatures)
    deviation_component = min(25.0, 25.0 * max_deviation / width)
    score = excursion_component + deviation_component
    reasons: list[str] = []
    recommendations: list[str] = []

    if outside:
        reasons.append(f"{len(outside)} of {len(temperatures)} samples were outside the configured temperature band.")
        recommendations.append(
            "Inspect the refrigeration unit and verify probe calibration; follow the site's approved product-disposition SOP."
        )
    if latest_outside:
        score += 20.0
        reasons.append("The latest recorded temperature is outside the configured band.")
        recommendations.append("Take a confirmatory reading and escalate to the cold-chain supervisor.")
    if latest_door_open:
        score += 5.0
        reasons.append("The latest recorded sample reports an open door.")
        recommendations.append("Check door closure, seals, and loading practices.")
    eta = _parse_datetime(shipment.get("eta_utc"))
    if shipment.get("status") == "in_transit" and eta is not None and eta < current:
        score += 15.0
        reasons.append("The shipment ETA has passed while the shipment remains in transit.")
        recommendations.append("Contact the carrier and update the expected arrival time.")

    score = min(100, max(0, round(score)))
    if score >= 75:
        level = "critical"
    elif score >= 50:
        level = "high"
    elif score >= 25:
        level = "moderate"
    else:
        level = "low"

    if not reasons:
        reasons.append("Recorded samples are within the configured temperature band.")
        recommendations.append("Continue routine monitoring and maintain the configured sampling cadence.")

    return {
        "score": score,
        "level": level,
        "method": METHOD_VERSION,
        "sample_count": len(temperatures),
        "excursion_samples": len(outside),
        "latest_temperature_c": latest_temperature,
        "reasons": reasons,
        "recommendations": list(dict.fromkeys(recommendations)),
    }
