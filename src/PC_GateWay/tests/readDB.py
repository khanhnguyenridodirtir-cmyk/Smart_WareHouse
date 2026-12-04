import sqlite3

connection = sqlite3.connect("data/warehouse.db")

cursor = connection.cursor()

cursor.execute("SELECT * FROM telemetry")

rows = cursor.fetchall()

for row in rows:
    print(row)

connection.close()