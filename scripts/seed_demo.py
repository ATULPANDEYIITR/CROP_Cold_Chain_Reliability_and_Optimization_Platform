"""Insert clearly labelled synthetic shipments for a local demonstration."""

from datetime import timedelta

from src.crop_platform.config import Settings
from src.crop_platform.database import connect, initialize_database
from src.crop_platform.services import add_telemetry, create_shipment, utc_now


def main() -> None:
    settings = Settings.from_env()
    settings.validate()
    initialize_database(settings.database_path)
    connection = connect(settings.database_path)
    try:
        existing = connection.execute("SELECT COUNT(*) AS count FROM shipments").fetchone()["count"]
        if existing:
            raise SystemExit("Demo seeding requires an empty shipment database; no data was changed.")
        now = utc_now()
        examples = [
            {
                "reference": "DEMO-CHILL-001",
                "product_name": "Fresh produce (synthetic demo)",
                "origin": "Demo Cold Store",
                "destination": "Demo Distribution Hub",
                "carrier": "Demo Carrier",
                "status": "in_transit",
                "priority": "high",
                "target_min_c": 2.0,
                "target_max_c": 8.0,
                "eta_utc": now + timedelta(hours=5),
            },
            {
                "reference": "DEMO-FROZEN-002",
                "product_name": "Frozen goods (synthetic demo)",
                "origin": "Demo Freezer",
                "destination": "Demo Retail Hub",
                "carrier": "Demo Logistics",
                "status": "in_transit",
                "priority": "normal",
                "target_min_c": -25.0,
                "target_max_c": -18.0,
                "eta_utc": now + timedelta(hours=9),
            },
            {
                "reference": "DEMO-DAIRY-003",
                "product_name": "Dairy products (synthetic demo)",
                "origin": "Demo Dairy Plant",
                "destination": "Demo Market",
                "carrier": "Demo Fleet",
                "status": "planned",
                "priority": "normal",
                "target_min_c": 2.0,
                "target_max_c": 6.0,
                "eta_utc": now + timedelta(days=1),
            },
        ]
        created = []
        for example in examples:
            item = create_shipment(connection, example)
            created.append(item)
        add_telemetry(
            connection, created[0]["id"],
            {"recorded_at": now - timedelta(minutes=10), "temperature_c": 5.0,
             "humidity_percent": 75.0, "door_open": False, "source": "demo"},
        )
        add_telemetry(
            connection, created[0]["id"],
            {"recorded_at": now - timedelta(minutes=2), "temperature_c": 10.5,
             "humidity_percent": 79.0, "door_open": True, "source": "demo"},
        )
        add_telemetry(
            connection, created[1]["id"],
            {"recorded_at": now - timedelta(minutes=4), "temperature_c": -21.0,
             "humidity_percent": None, "door_open": False, "source": "demo"},
        )
        print("Inserted 3 synthetic demo shipments and 3 clearly labelled demo readings.")
    finally:
        connection.close()


if __name__ == "__main__":
    main()
