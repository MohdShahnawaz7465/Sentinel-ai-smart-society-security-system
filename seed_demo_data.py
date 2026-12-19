"""Safe fictional demo dataset generator for Sentinel AI.

Populates realistic sample data (flats, residents, sample visitors, guards,
and announcements) for presentations and viva demos without using personal data.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent
DB_PATH = PROJECT_ROOT / "society.db"

sys.path.insert(0, str(PROJECT_ROOT))
from database.create_database import get_connection
from database.society_session import get_current_society, set_current_society


def seed_demo(dry_run: bool = False) -> None:
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # 1. Resolve active society
        cursor.execute("SELECT id, name, society_code FROM sentinel_societies WHERE status='ACTIVE' ORDER BY id LIMIT 1")
        society = cursor.fetchone()
        if not society:
            print("No active society found. Please run main.py and register a society first.")
            return

        society_id, society_name, society_code = society
        set_current_society(society_id)
        print(f"[*] Seeding demo records for Society: '{society_name}' ({society_code}) [ID: {society_id}]")

        # 2. Seed Residents if empty
        cursor.execute("SELECT COUNT(*) FROM residents")
        res_count = cursor.fetchone()[0]

        if res_count == 0:
            sample_residents = [
                ("Aarav Mehta", "Flat A-101", "Tower A", "9876543210", "aarav@example.com", "Active"),
                ("Priya Sharma", "Flat A-102", "Tower A", "9876543211", "priya@example.com", "Active"),
                ("Rohan Verma", "Flat B-201", "Tower B", "9876543212", "rohan@example.com", "Active"),
                ("Ananya Iyer", "Flat B-202", "Tower B", "9876543213", "ananya@example.com", "Active"),
            ]
            for name, flat, block, phone, email, status in sample_residents:
                if not dry_run:
                    cursor.execute(
                        """
                        INSERT INTO residents (name, flat_number, block_name, phone, email, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?)
                        """,
                        (name, flat, block, phone, email, status, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    )
                    res_id = cursor.lastrowid
                    cursor.execute(
                        """
                        INSERT OR IGNORE INTO sentinel_society_records (table_name, record_key, society_id)
                        VALUES ('residents', ?, ?)
                        """,
                        (str(res_id), society_id),
                    )
            print(f"  [+] Added {len(sample_residents)} sample residents.")
        else:
            print(f"  [-] Residents table already has {res_count} records. Skipped.")

        # 3. Seed Sample Visitors if empty
        cursor.execute("SELECT COUNT(*) FROM visitors")
        vis_count = cursor.fetchone()[0]

        if vis_count == 0:
            sample_visitors = [
                ("Ramesh Kumar", "9811223344", "Amazon Logistics", "Delivery", "Flat A-101", "Registered", "Approved"),
                ("Suresh Patel", "9822334455", "Urban Company", "Service", "Flat B-201", "Registered", "Approved"),
                ("Vikramaditya Roy", "9833445566", "Personal Guest", "Guest", "Flat A-102", "Registered", "Approved"),
            ]
            for name, phone, company, v_type, flat, reg_status, app_status in sample_visitors:
                if not dry_run:
                    cursor.execute(
                        """
                        INSERT INTO visitors (name, phone, company, visitor_type, visiting_flat, status, approval_status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (name, phone, company, v_type, flat, reg_status, app_status, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    )
                    vis_id = cursor.lastrowid
                    cursor.execute(
                        """
                        INSERT OR IGNORE INTO sentinel_society_records (table_name, record_key, society_id)
                        VALUES ('visitors', ?, ?)
                        """,
                        (str(vis_id), society_id),
                    )
            print(f"  [+] Added {len(sample_visitors)} sample visitors.")
        else:
            print(f"  [-] Visitors table already has {vis_count} records. Skipped.")

        # 4. Seed Security Gates & Staff if empty
        cursor.execute("SELECT COUNT(*) FROM security_gates")
        gate_count = cursor.fetchone()[0]
        if gate_count == 0:
            sample_gates = [("Main Entrance Gate 1",), ("Tower B Service Gate 2",)]
            for (gname,) in sample_gates:
                if not dry_run:
                    cursor.execute("INSERT INTO security_gates (name) VALUES (?)", (gname,))
                    gid = cursor.lastrowid
                    cursor.execute(
                        "INSERT OR IGNORE INTO sentinel_society_records (table_name, record_key, society_id) VALUES ('security_gates', ?, ?)",
                        (str(gid), society_id),
                    )
            print(f"  [+] Added {len(sample_gates)} security gates.")

        # 5. Seed Announcements if empty
        cursor.execute("SELECT COUNT(*) FROM society_announcements")
        ann_count = cursor.fetchone()[0]
        if ann_count == 0:
            sample_announcements = [
                ("Annual General Body Meeting", "The AGM will be held this Sunday at 10:00 AM in the Clubhouse.", "HIGH"),
                ("Scheduled Lift Maintenance", "Tower A passenger lift will undergo servicing on Wednesday 2-4 PM.", "NORMAL"),
            ]
            for title, content, priority in sample_announcements:
                if not dry_run:
                    cursor.execute(
                        """
                        INSERT INTO society_announcements (title, content, priority, created_at)
                        VALUES (?, ?, ?, ?)
                        """,
                        (title, content, priority, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    )
                    ann_id = cursor.lastrowid
                    cursor.execute(
                        "INSERT OR IGNORE INTO sentinel_society_records (table_name, record_key, society_id) VALUES ('society_announcements', ?, ?)",
                        (str(ann_id), society_id),
                    )
            print(f"  [+] Added {len(sample_announcements)} sample announcements.")

        if not dry_run:
            conn.commit()
            print("[✓] Demo data seeded cleanly and mapped to active society!")
        else:
            conn.rollback()
            print("[*] Dry run completed without saving changes.")

    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Seed fictional demo data for Sentinel AI")
    parser.add_argument("--dry-run", action="store_true", help="Simulate data seeding without saving to database")
    args = parser.parse_args()
    seed_demo(dry_run=args.dry_run)
