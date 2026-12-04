import json
import sqlite3

from datetime import datetime, timezone

from app.models.telemetry import (
    OutdoorTelemetry,
    GrainTelemetry
)


class TelemetryRepository:
    def __init__(self, database):
        self.database = database

    # --------------------------------------
    # Get database connection
    # --------------------------------------
    def _get_connection(self):
        connection = self.database.connection

        if connection is None:
            raise RuntimeError("Database is not connected")

        return connection

    # --------------------------------------
    # Convert database row to dictionary
    # --------------------------------------
    @staticmethod
    def _row_to_dict(row, columns):
        result = dict(zip(columns, row))

        # Convert JSON string back to dictionary
        result["data"] = json.loads(result["data"])

        return result

    # --------------------------------------
    # Save telemetry
    # --------------------------------------
    def save(self, telemetry, gateway_id=None, sequence=None):
        if not isinstance(
            telemetry,
            (OutdoorTelemetry, GrainTelemetry)
        ):
            raise TypeError("Invalid telemetry model")

        connection = self._get_connection()

        # Identify node type
        if isinstance(telemetry, OutdoorTelemetry):
            node_type = "outdoor"
        else:
            node_type = "grain"

        # Extract sensor data
        sensor_data = telemetry.model_dump(
            mode="json",
            exclude={"device_id", "timestamp"}
        )

        data_json = json.dumps(sensor_data)

        timestamp = telemetry.timestamp.isoformat()

        received_at = datetime.now(
            timezone.utc
        ).isoformat()

        try:
            with connection:
                cursor = connection.cursor()

                # Register node if it does not exist
                cursor.execute("""
                    INSERT OR IGNORE INTO nodes (
                        node_id,
                        node_type,
                        location,
                        created_at
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    telemetry.device_id,
                    node_type,
                    None,
                    received_at
                ))

                # Insert telemetry
                cursor.execute("""
                    INSERT INTO telemetry (
                        node_id,
                        gateway_id,
                        sequence,
                        timestamp,
                        data,
                        received_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    telemetry.device_id,
                    gateway_id,
                    sequence,
                    timestamp,
                    data_json,
                    received_at
                ))

                telemetry_id = cursor.lastrowid

            print(
                f"[STORAGE] Telemetry saved: "
                f"{telemetry.device_id}"
            )

            return telemetry_id

        except sqlite3.Error as error:
            print(f"[STORAGE ERROR] {error}")
            raise

    # --------------------------------------
    # Get telemetry by node
    # --------------------------------------
    def get_by_node(self, device_id):
        connection = self._get_connection()

        cursor = connection.cursor()

        cursor.execute("""
            SELECT *
            FROM telemetry
            WHERE node_id = ?
            ORDER BY timestamp DESC, id DESC
        """, (device_id,))

        rows = cursor.fetchall()

        columns = [
            description[0]
            for description in cursor.description
        ]

        return [
            self._row_to_dict(row, columns)
            for row in rows
        ]

    # --------------------------------------
    # Get latest telemetry
    # --------------------------------------
    def get_latest(self, device_id):
        connection = self._get_connection()

        cursor = connection.cursor()

        cursor.execute("""
            SELECT *
            FROM telemetry
            WHERE node_id = ?
            ORDER BY timestamp DESC, id DESC
            LIMIT 1
        """, (device_id,))

        row = cursor.fetchone()

        if row is None:
            return None

        columns = [
            description[0]
            for description in cursor.description
        ]

        return self._row_to_dict(row, columns)

    # --------------------------------------
    # Get telemetry by time range
    # --------------------------------------
    def get_by_time_range(
        self,
        start_time,
        end_time,
        device_id=None
    ):
        connection = self._get_connection()

        # Convert datetime to ISO string if necessary
        if isinstance(start_time, datetime):
            start_time = start_time.isoformat()

        if isinstance(end_time, datetime):
            end_time = end_time.isoformat()

        cursor = connection.cursor()

        if device_id is not None:
            cursor.execute("""
                SELECT *
                FROM telemetry
                WHERE timestamp BETWEEN ? AND ?
                AND node_id = ?
                ORDER BY timestamp ASC, id ASC
            """, (
                start_time,
                end_time,
                device_id
            ))
        else:
            cursor.execute("""
                SELECT *
                FROM telemetry
                WHERE timestamp BETWEEN ? AND ?
                ORDER BY timestamp ASC, id ASC
            """, (
                start_time,
                end_time
            ))

        rows = cursor.fetchall()

        columns = [
            description[0]
            for description in cursor.description
        ]

        return [
            self._row_to_dict(row, columns)
            for row in rows
        ]
    def cleanup_old_records(self, days: int = 30) -> int:
        cursor = self.database.connection.cursor()
        with self.database.connection:
            cursor.execute(
                "DELETE FROM telemetry WHERE timestamp < datetime('now', ?)",
                (f"-{days} days",),
            )
        return cursor.rowcount