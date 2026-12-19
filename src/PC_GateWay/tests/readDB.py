import sqlite3
from pathlib import Path

from app.config import DATABASE_PATH

db_path = Path(__file__).resolve().parents[1] / DATABASE_PATH
connection = sqlite3.connect(db_path)

cursor = connection.cursor()
cursor.execute("SELECT * FROM telemetry")

rows = cursor.fetchall()
for row in rows:
    print(row)

connection.close()
