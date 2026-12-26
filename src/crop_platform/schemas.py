"""Validated request schemas for the public API."""

from datetime import datetime, UTC

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from typing import Literal


ShipmentStatus = Literal[
    "planned", "in_transit", "delivered", "exception", "cancelled"
]
ShipmentPriority = Literal["low", "normal", "high"]
AuditEventType = Literal[
    "shipment.created", "shipment.updated", "telemetry.recorded"
]
RiskLevel = Literal["unknown", "low", "moderate", "high", "critical"]


def require_timezone(value: datetime | None) -> datetime | None:
    if value is not None and value.tzinfo is None:
        raise ValueError("Datetime values must include a timezone offset.")
    if value is not None:
        return value.astimezone(UTC)
    return None


class ShipmentCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False, extra="forbid")

    reference: str = Field(min_length=2, max_length=40, pattern=r"^[A-Za-z0-9._-]+$")
    product_name: str = Field(min_length=2, max_length=120)
    origin: str = Field(min_length=2, max_length=120)
    destination: str = Field(min_length=2, max_length=120)
    carrier: str = Field(default="", max_length=120)
    status: ShipmentStatus = "planned"
    priority: ShipmentPriority = "normal"
    target_min_c: float = Field(ge=-80, le=80)
    target_max_c: float = Field(ge=-80, le=80)
    eta_utc: datetime | None = None

    @field_validator("eta_utc")
    @classmethod
    def normalize_eta(cls, value: datetime | None) -> datetime | None:
        return require_timezone(value)

    @model_validator(mode="after")
    def validate_temperature_band(self) -> "ShipmentCreate":
        if self.target_min_c >= self.target_max_c:
            raise ValueError("target_min_c must be lower than target_max_c.")
        return self


class ShipmentUpdate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, allow_inf_nan=False, extra="forbid")

    carrier: str | None = Field(default=None, max_length=120)
    status: ShipmentStatus | None = None
    priority: ShipmentPriority | None = None
    target_min_c: float | None = Field(default=None, ge=-80, le=80)
    target_max_c: float | None = Field(default=None, ge=-80, le=80)
    eta_utc: datetime | None = None

    @field_validator("eta_utc")
    @classmethod
    def normalize_eta(cls, value: datetime | None) -> datetime | None:
        return require_timezone(value)

    @model_validator(mode="after")
    def validate_temperature_band(self) -> "ShipmentUpdate":
        if (
            self.target_min_c is not None
            and self.target_max_c is not None
            and self.target_min_c >= self.target_max_c
        ):
            raise ValueError("target_min_c must be lower than target_max_c.")
        if not self.model_fields_set:
            raise ValueError("At least one field must be provided.")
        return self


class TelemetryCreate(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid")

    recorded_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
    temperature_c: float = Field(ge=-80, le=80)
    humidity_percent: float | None = Field(default=None, ge=0, le=100)
    door_open: bool = False
    source: str = Field(default="manual", min_length=2, max_length=40)

    @field_validator("recorded_at")
    @classmethod
    def normalize_recorded_at(cls, value: datetime) -> datetime:
        normalized = require_timezone(value)
        assert normalized is not None
        return normalized
