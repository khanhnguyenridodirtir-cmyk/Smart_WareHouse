import sqlite3
from pathlib import Path

from app.config import DATABASE_PATH


class Database:
    def __init__(self):
        project_root = Path(__file__).resolve().parents[2]
        self.db_path = project_root / DATABASE_PATH
        self.db_dir = self.db_path.parent
        self.connection = None

    def connect(self):
        try:
            self.db_dir.mkdir(parents=True, exist_ok=True)
            self.connection = sqlite3.connect(
                self.db_path,
                check_same_thread=False,
            )
            self.connection.execute("PRAGMA foreign_keys = ON")
            self.connection.execute("PRAGMA journal_mode = WAL")

            print(f"[DATABASE] Connected: {self.db_path}")
            return True

        except sqlite3.Error as error:
            print(f"[DATABASE ERROR] {error}")
            self.connection = None
            return False

    def initialize(self):
        if self.connection is None:
            print("[DATABASE ERROR] Database is not connected")
            return False

        try:
            cursor = self.connection.cursor()

            cursor.executescript("""
                CREATE TABLE IF NOT EXISTS nodes (
                    node_id TEXT PRIMARY KEY,
                    node_type TEXT NOT NULL,
                    location TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS telemetry (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL,
                    gateway_id TEXT,
                    sequence INTEGER,
                    timestamp TEXT NOT NULL,
                    data TEXT NOT NULL,
                    received_at TEXT NOT NULL,

                    FOREIGN KEY (node_id)
                        REFERENCES nodes(node_id)
                );

                CREATE TABLE IF NOT EXISTS commands (
                    command_id TEXT PRIMARY KEY,
                    target_node_id TEXT NOT NULL,
                    command_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    source TEXT,
                    status TEXT NOT NULL DEFAULT 'sent',
                    created_at TEXT NOT NULL,
                    expires_at TEXT,

                    FOREIGN KEY (target_node_id)
                        REFERENCES nodes(node_id)
                );

                CREATE TABLE IF NOT EXISTS command_acks (
                    command_id TEXT PRIMARY KEY,
                    status TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    message TEXT,

                    FOREIGN KEY (command_id)
                        REFERENCES commands(command_id)
                );

                CREATE TABLE IF NOT EXISTS alerts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    node_id TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    message TEXT NOT NULL,
                    timestamp TEXT NOT NULL,
                    resolved INTEGER DEFAULT 0,

                    FOREIGN KEY (node_id)
                        REFERENCES nodes(node_id)
                );

                CREATE INDEX IF NOT EXISTS idx_telemetry_node_time
                ON telemetry(node_id, timestamp);

                CREATE INDEX IF NOT EXISTS idx_alerts_node_time
                ON alerts(node_id, timestamp);
            """)

            self._ensure_column(cursor, "commands", "status", "TEXT NOT NULL DEFAULT 'sent'")
            self._ensure_column(cursor, "command_acks", "message", "TEXT")

            self.connection.commit()
            print("[DATABASE] Tables initialized")
            return True

        except sqlite3.Error as error:
            self.connection.rollback()
            print(f"[DATABASE ERROR] {error}")
            return False

    @staticmethod
    def _ensure_column(cursor, table_name: str, column_name: str, column_def: str) -> None:
        cursor.execute(f"PRAGMA table_info({table_name})")
        existing_cols = {row[1] for row in cursor.fetchall()}
        if column_name not in existing_cols:
            cursor.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_def}")

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None
            print("[DATABASE] Disconnected")