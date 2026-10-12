import sqlite3

conn = sqlite3.connect("attendance.db")

cursor = conn.cursor()

cursor.execute("SELECT * FROM attendance")

rows = cursor.fetchall()

if len(rows) == 0:
    print("No attendance records found.")
else:
    for row in rows:
        print(row)

conn.close()