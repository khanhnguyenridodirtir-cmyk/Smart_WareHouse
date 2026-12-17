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
            self._ensure_column(cursor, "nodes", "is_registered", "INTEGER NOT NULL DEFAULT 0")
            self._ensure_column(cursor, "nodes", "is_visible", "INTEGER NOT NULL DEFAULT 1")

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

    def list_registered_nodes(self, node_type: str = "grain") -> list[dict]:
        """Trả về danh sách các kho đã đăng ký trong DB kèm trạng thái hiển thị."""
        if self.connection is None:
            return []
        cursor = self.connection.cursor()
        cursor.execute(
            """
            SELECT node_id, node_type, is_visible
            FROM nodes
            WHERE is_registered = 1 AND node_type = ?
            ORDER BY created_at ASC, node_id ASC
            """,
            (node_type,),
        )
        rows = cursor.fetchall()
        return [
            {
                "node_id": row[0],
                "node_type": row[1],
                "is_visible": bool(row[2]),
            }
            for row in rows
        ]

    def register_node(self, node_id: str, node_type: str = "grain", is_visible: bool = True) -> bool:
        """Lưu/cập nhật kho đã đăng ký vào bảng nodes để không mất khi khởi động lại."""
        if self.connection is None:
            return False
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc).isoformat()
        vis = 1 if is_visible else 0
        try:
            cursor = self.connection.cursor()
            cursor.execute(
                """
                INSERT INTO nodes (node_id, node_type, location, created_at, is_registered, is_visible)
                VALUES (?, ?, NULL, ?, 1, ?)
                ON CONFLICT(node_id) DO UPDATE SET
                    node_type = excluded.node_type,
                    is_registered = 1,
                    is_visible = excluded.is_visible
                """,
                (node_id, node_type, now, vis),
            )
            self.connection.commit()
            return True
        except sqlite3.Error as error:
            self.connection.rollback()
            print(f"[DATABASE ERROR] register_node: {error}")
            return False

    def set_node_visibility(self, node_id: str, is_visible: bool) -> bool:
        """Lưu trạng thái hiện/ẩn của kho vào DB."""
        if self.connection is None:
            return False
        try:
            cursor = self.connection.cursor()
            cursor.execute(
                """
                UPDATE nodes
                SET is_visible = ?
                WHERE node_id = ? AND is_registered = 1
                """,
                (1 if is_visible else 0, node_id),
            )
            self.connection.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as error:
            self.connection.rollback()
            print(f"[DATABASE ERROR] set_node_visibility: {error}")
            return False

    def unregister_node(self, node_id: str) -> bool:
        """Xóa kho khỏi danh sách đăng ký (xóa dòng nếu chưa có dữ liệu lịch sử, hoặc gỡ cờ is_registered)."""
        if self.connection is None:
            return False
        try:
            cursor = self.connection.cursor()
            cursor.execute(
                """
                SELECT
                    (SELECT COUNT(*) FROM telemetry WHERE node_id = ?) +
                    (SELECT COUNT(*) FROM commands WHERE target_node_id = ?) +
                    (SELECT COUNT(*) FROM alerts WHERE node_id = ?) AS ref_count
                """,
                (node_id, node_id, node_id),
            )
            row = cursor.fetchone()
            ref_count = row[0] if row else 0
            if ref_count == 0:
                cursor.execute("DELETE FROM nodes WHERE node_id = ?", (node_id,))
            else:
                cursor.execute(
                    "UPDATE nodes SET is_registered = 0, is_visible = 0 WHERE node_id = ?",
                    (node_id,),
                )
            self.connection.commit()
            return cursor.rowcount > 0
        except sqlite3.Error as error:
            self.connection.rollback()
            print(f"[DATABASE ERROR] unregister_node: {error}")
            return False