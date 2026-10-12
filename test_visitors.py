import sqlite3

conn = sqlite3.connect("society.db")
cursor = conn.cursor()

cursor.execute("SELECT * FROM visitors")

for row in cursor.fetchall():
    print(row)

conn.close()