from app.storage.database import Database
from app.storage.telemetry_repository import TelemetryRepository

from app.models.telemetry import OutdoorTelemetry
from datetime import datetime, timezone


# Initialize database
db = Database()

if not db.connect():
    raise RuntimeError("Cannot connect to database")

if not db.initialize():
    raise RuntimeError("Cannot initialize database")

repository = TelemetryRepository(db)

try:
    # Create test telemetry
    telemetry = OutdoorTelemetry(
        device_id="outdoor-test",
        timestamp=datetime.now(timezone.utc),
        temperature_out=32.5,
        humidity_out=75.0
    )

    # Save telemetry
    telemetry_id = repository.save(
        telemetry,
        gateway_id="gw-01",
        sequence=1
    )

    print("Saved ID:", telemetry_id)

    # Get latest telemetry
    result = repository.get_latest("outdoor-test")

    print("Latest telemetry:")
    print(result)

finally:
    db.close()