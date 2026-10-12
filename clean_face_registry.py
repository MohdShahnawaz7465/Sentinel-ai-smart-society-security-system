# clean_face_registry.py

import sqlite3

conn = sqlite3.connect("society.db")
cursor = conn.cursor()

cursor.execute("""
DELETE FROM face_registry
WHERE id NOT IN (
    SELECT MIN(id)
    FROM face_registry
    GROUP BY person_type, person_id
)
""")

conn.commit()
conn.close()

print("Duplicates Removed")