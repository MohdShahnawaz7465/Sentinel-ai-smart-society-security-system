# debug_face_registry.py

import sqlite3

conn = sqlite3.connect("society.db")
cursor = conn.cursor()

cursor.execute("SELECT person_name FROM face_registry")

for row in cursor.fetchall():
    print(row)

conn.close()