import sqlite3
from pathlib import Path


# Always use the society.db stored in the project root.
PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_NAME = str(PROJECT_ROOT / "society.db")


def get_connection():
    """Return a connection to the main Sentinel AI database."""
    conn = sqlite3.connect(DB_NAME, timeout=30)
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _ensure_staff_registration_pending_phone_index(cursor):
    """Keep the pending-phone index non-unique so uniqueness is society-local.

    Older versions created a global UNIQUE index, which incorrectly prevented
    two separate societies from receiving requests from the same phone number.
    Convert that index in-place once, and leave the non-unique index untouched
    on later application starts.
    """
    indexes = cursor.execute(
        "PRAGMA index_list('staff_registration_requests')"
    ).fetchall()
    existing = next((row for row in indexes if row[1] ==
                     'idx_staff_registration_pending_phone'), None)
    if existing is not None and bool(existing[2]):
        cursor.execute('DROP INDEX idx_staff_registration_pending_phone')

    cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_registration_pending_phone
        ON staff_registration_requests(LOWER(TRIM(phone)))
        WHERE UPPER(COALESCE(request_status, 'PENDING')) = 'PENDING'
    """)


def create_database():
    """Create every confirmed Sentinel AI table if it is missing."""
    conn = get_connection()
    cursor = conn.cursor()

    try:
        # Residents
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS residents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            flat_number TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            block TEXT,
            vehicle_number TEXT,
            emergency_contact TEXT,
            family_members INTEGER DEFAULT 1,
            photo TEXT,
            face_folder TEXT,
            status TEXT DEFAULT 'Active'
        )
        """)

        # Resident Portal accounts
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS resident_accounts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'RESIDENT',
            account_status TEXT DEFAULT 'ACTIVE',
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            last_login TEXT,
            FOREIGN KEY (resident_id) REFERENCES residents(id)
        )
        """)

        # Family members
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS family_members(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL,
            name TEXT NOT NULL,
            relation TEXT,
            phone TEXT,
            age INTEGER,
            gender TEXT,
            photo TEXT,
            face_folder TEXT,
            status TEXT DEFAULT 'Active',
            FOREIGN KEY (resident_id) REFERENCES residents(id)
        )
        """)

        # Visitors
        # Do not change this column order: existing UI uses SELECT * indexes.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS visitors(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            company TEXT,
            visitor_type TEXT,
            image_path TEXT,
            purpose TEXT,
            visiting_flat TEXT,
            vehicle_number TEXT,
            id_proof TEXT,
            face_folder TEXT,
            status TEXT DEFAULT 'Active',
            approval_status TEXT DEFAULT 'PENDING',
            approved_by TEXT,
            approval_time TEXT,
            email TEXT
        )
        """)

        # Visitor physical entry/exit logs
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS visit_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visitor_id INTEGER NOT NULL,
            flat_number TEXT,
            entry_time TEXT,
            exit_time TEXT,
            status TEXT DEFAULT 'IN',
            FOREIGN KEY (visitor_id) REFERENCES visitors(id)
        )
        """)

        # Returning visitor approval requests
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS visitor_visit_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visitor_id INTEGER NOT NULL,
            flat_number TEXT NOT NULL,
            request_time TEXT DEFAULT (datetime('now', 'localtime')),
            approval_status TEXT DEFAULT 'PENDING',
            approved_by TEXT,
            approval_time TEXT,
            FOREIGN KEY (visitor_id) REFERENCES visitors(id)
        )
        """)

        # QR guest-pass lifecycle
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS guest_pass_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visitor_id INTEGER NOT NULL,
            flat_number TEXT NOT NULL,
            qr_path TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            pass_status TEXT DEFAULT 'ACTIVE',
            FOREIGN KEY (visitor_id) REFERENCES visitors(id)
        )
        """)

        # Face dataset registry
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS face_registry(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name TEXT NOT NULL,
            person_type TEXT NOT NULL,
            person_id INTEGER NOT NULL,
            dataset_path TEXT NOT NULL,
            UNIQUE(person_type, person_id)
        )
        """)

        # Resident and family-member recognition IN/OUT logs
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS face_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name TEXT,
            person_type TEXT,
            person_id INTEGER,
            flat_number TEXT,
            entry_time TEXT,
            status TEXT,
            exit_time TEXT
        )
        """)

        # Unknown-person detections
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS unknown_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            image_path TEXT NOT NULL,
            date TEXT NOT NULL,
            time TEXT NOT NULL,
            gate TEXT DEFAULT 'Main Gate',
            status TEXT DEFAULT 'Pending'
        )
        """)

        # Visitor blacklist
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS blacklist(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            visitor_id INTEGER NOT NULL,
            reason TEXT NOT NULL,
            blocked_date TEXT,
            FOREIGN KEY (visitor_id) REFERENCES visitors(id)
        )
        """)

        # Security alerts displayed in the Security Alerts page
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_alerts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name TEXT NOT NULL,
            alert_type TEXT NOT NULL,
            reason TEXT,
            gate TEXT,
            alert_time TEXT DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # Resident profile-update approval requests
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS resident_update_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL,
            phone TEXT,
            email TEXT,
            vehicle_number TEXT,
            emergency_contact TEXT,
            reason TEXT,
            request_status TEXT DEFAULT 'PENDING',
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            reviewed_time TEXT,
            reviewed_by TEXT,
            FOREIGN KEY (resident_id) REFERENCES residents(id)
        )
        """)

        # Resident Notification Center
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS resident_notifications(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL,
            notification_type TEXT NOT NULL,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            reference_id INTEGER,
            is_read INTEGER DEFAULT 0,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (resident_id) REFERENCES residents(id)
        )
        """)

        # Resident-specific audit and personal activity history
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS resident_activity_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL,
            resident_name TEXT,
            flat_number TEXT,
            action_type TEXT NOT NULL,
            action_details TEXT,
            reference_type TEXT,
            reference_id INTEGER,
            result TEXT DEFAULT 'SUCCESS',
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE
        )
        """)

        # Society Manager accounts. Multiple societies may each have a Manager;
        # ownership is enforced through sentinel_society_managers.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_admins(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            singleton_key INTEGER NOT NULL DEFAULT 1,
            full_name TEXT NOT NULL,
            username TEXT NOT NULL UNIQUE COLLATE NOCASE,
            email TEXT UNIQUE COLLATE NOCASE,
            phone TEXT,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'SOCIETY_MANAGER',
            account_status TEXT NOT NULL DEFAULT 'ACTIVE',
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            last_login TEXT
        )
        """)

        # Immutable audit history for Society Manager authentication and
        # administrative operations.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS admin_activity_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            admin_id INTEGER,
            admin_name TEXT,
            action_type TEXT NOT NULL,
            action_details TEXT,
            target_type TEXT,
            target_id INTEGER,
            result TEXT NOT NULL DEFAULT 'SUCCESS',
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (admin_id)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Society-wide announcements created by the Society Manager.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_announcements(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            message TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'GENERAL',
            priority TEXT NOT NULL DEFAULT 'NORMAL',
            audience_type TEXT NOT NULL DEFAULT 'EVERYONE',
            target_value TEXT,
            publish_time TEXT,
            expiry_time TEXT,
            status TEXT NOT NULL DEFAULT 'DRAFT',
            created_by INTEGER,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (created_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Per-user delivery and read state for resident and staff recipients.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS announcement_recipients(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            announcement_id INTEGER NOT NULL,
            recipient_type TEXT NOT NULL,
            recipient_id INTEGER NOT NULL,
            is_read INTEGER NOT NULL DEFAULT 0,
            delivered_time TEXT DEFAULT (datetime('now', 'localtime')),
            read_time TEXT,
            UNIQUE(announcement_id, recipient_type, recipient_id),
            FOREIGN KEY (announcement_id)
                REFERENCES society_announcements(id)
                ON DELETE CASCADE
        )
        """)

        # Meetings scheduled for residents, security staff, or both.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_meetings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT NOT NULL,
            agenda TEXT,
            meeting_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT,
            venue TEXT,
            online_link TEXT,
            audience_type TEXT NOT NULL DEFAULT 'EVERYONE',
            target_value TEXT,
            priority TEXT NOT NULL DEFAULT 'NORMAL',
            status TEXT NOT NULL DEFAULT 'SCHEDULED',
            cancel_reason TEXT,
            completion_notes TEXT,
            created_by INTEGER,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (created_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Invitation, read and attendance-response state per participant.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS meeting_participants(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            meeting_id INTEGER NOT NULL,
            participant_type TEXT NOT NULL,
            participant_id INTEGER NOT NULL,
            response_status TEXT NOT NULL DEFAULT 'PENDING',
            response_note TEXT,
            invitation_read INTEGER NOT NULL DEFAULT 0,
            invitation_read_time TEXT,
            responded_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            UNIQUE(meeting_id, participant_type, participant_id),
            FOREIGN KEY (meeting_id)
                REFERENCES society_meetings(id)
                ON DELETE CASCADE
        )
        """)

        # General service workforce managed by the Society Manager.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_service_staff(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            email TEXT,
            staff_type TEXT NOT NULL,
            skills TEXT,
            photo TEXT,
            status TEXT NOT NULL DEFAULT 'ACTIVE',
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT
        )
        """)

        # Login accounts for maintenance, electrical, plumbing and
        # other non-security service workers.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS service_staff_accounts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER NOT NULL UNIQUE,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'SERVICE_STAFF',
            account_status TEXT NOT NULL DEFAULT 'ACTIVE',
            failed_attempts INTEGER NOT NULL DEFAULT 0,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            last_login TEXT,
            FOREIGN KEY (staff_id)
                REFERENCES society_service_staff(id)
                ON DELETE CASCADE
        )
        """)

        # Registration requests submitted from the public Society Staff
        # login screen. The Manager must approve a request before a profile,
        # login account or face dataset can be activated.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS staff_registration_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            full_name TEXT NOT NULL,
            phone TEXT NOT NULL,
            email TEXT,
            staff_group TEXT NOT NULL,
            staff_type TEXT NOT NULL,
            skills TEXT,
            address TEXT,
            photo_path TEXT,
            id_proof_path TEXT,
            request_status TEXT NOT NULL DEFAULT 'PENDING',
            manager_id INTEGER,
            manager_name TEXT,
            review_notes TEXT,
            approved_profile_id INTEGER,
            face_enrollment_status TEXT NOT NULL DEFAULT 'NOT_STARTED',
            face_folder TEXT,
            submitted_time TEXT DEFAULT (datetime('now', 'localtime')),
            reviewed_time TEXT,
            face_enrolled_time TEXT,
            FOREIGN KEY (manager_id)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # One physical society visit can contain work in several flats.
        # Staff references are polymorphic through staff_group + staff_id.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS service_staff_visit_sessions(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_group TEXT NOT NULL,
            staff_id INTEGER NOT NULL,
            staff_name TEXT,
            entry_time TEXT NOT NULL,
            exit_time TEXT,
            entry_gate TEXT DEFAULT 'Main Gate',
            exit_gate TEXT,
            entry_confidence REAL,
            exit_confidence REAL,
            entry_snapshot_path TEXT,
            exit_snapshot_path TEXT,
            status TEXT NOT NULL DEFAULT 'INSIDE',
            notes TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # Flat-by-flat assignments for Security or Service Staff. A worker
        # may have several work orders during the same society visit.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS service_work_orders(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            complaint_id INTEGER,
            society_visit_id INTEGER,
            staff_group TEXT NOT NULL,
            staff_id INTEGER NOT NULL,
            staff_name TEXT,
            resident_id INTEGER,
            resident_name TEXT,
            flat_number TEXT NOT NULL,
            work_type TEXT NOT NULL,
            description TEXT,
            priority TEXT NOT NULL DEFAULT 'NORMAL',
            scheduled_date TEXT,
            scheduled_start_time TEXT,
            scheduled_end_time TEXT,
            assignment_accepted_time TEXT,
            flat_entry_time TEXT,
            flat_exit_time TEXT,
            actual_start_time TEXT,
            actual_end_time TEXT,
            status TEXT NOT NULL DEFAULT 'ASSIGNED',
            assigned_by INTEGER,
            assigned_by_name TEXT,
            resident_confirmation TEXT NOT NULL DEFAULT 'PENDING',
            resident_access_confirmation TEXT NOT NULL DEFAULT 'PENDING',
            resident_feedback TEXT,
            resident_rating INTEGER,
            resident_confirmed_time TEXT,
            manager_approval TEXT NOT NULL DEFAULT 'PENDING',
            manager_notes TEXT,
            manager_reviewed_time TEXT,
            worker_notes TEXT,
            completion_submitted_time TEXT,
            cancelled_time TEXT,
            before_photo_path TEXT,
            after_photo_path TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (complaint_id)
                REFERENCES society_complaints(id)
                ON DELETE SET NULL,
            FOREIGN KEY (society_visit_id)
                REFERENCES service_staff_visit_sessions(id)
                ON DELETE SET NULL,
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE SET NULL,
            FOREIGN KEY (assigned_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Append-only audit timeline shared by Manager, Resident and Society
        # Staff portals. Portal queries restrict rows to the logged-in user.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS service_work_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            work_order_id INTEGER NOT NULL,
            society_visit_id INTEGER,
            staff_group TEXT NOT NULL,
            staff_id INTEGER NOT NULL,
            staff_name TEXT,
            resident_id INTEGER,
            flat_number TEXT NOT NULL,
            action_type TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT,
            action_details TEXT,
            attachment_path TEXT,
            performed_by_type TEXT NOT NULL,
            performed_by_id INTEGER,
            performed_by_name TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (work_order_id)
                REFERENCES service_work_orders(id)
                ON DELETE CASCADE,
            FOREIGN KEY (society_visit_id)
                REFERENCES service_staff_visit_sessions(id)
                ON DELETE SET NULL,
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE SET NULL
        )
        """)

        # Complaints and service requests submitted by residents.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_complaints(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL,
            resident_name TEXT,
            flat_number TEXT NOT NULL,
            category TEXT NOT NULL DEFAULT 'OTHER',
            subject TEXT NOT NULL,
            description TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'NORMAL',
            location TEXT,
            attachment_path TEXT,
            status TEXT NOT NULL DEFAULT 'OPEN',
            assigned_staff_id INTEGER,
            assigned_staff_name TEXT,
            assigned_by INTEGER,
            assigned_to_type TEXT,
            assigned_to_id INTEGER,
            assigned_to_name TEXT,
            resolution_notes TEXT,
            manager_approval_status TEXT NOT NULL DEFAULT 'NOT_SUBMITTED',
            manager_review_notes TEXT,
            manager_reviewed_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            resolved_time TEXT,
            closed_time TEXT,
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE,
            FOREIGN KEY (assigned_staff_id)
                REFERENCES security_staff(id)
                ON DELETE SET NULL,
            FOREIGN KEY (assigned_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Complete, append-only history for every complaint action.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS complaint_updates(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            complaint_id INTEGER NOT NULL,
            update_type TEXT NOT NULL DEFAULT 'COMMENT',
            old_status TEXT,
            new_status TEXT,
            message TEXT,
            actor_type TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT,
            attachment_path TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (complaint_id)
                REFERENCES society_complaints(id)
                ON DELETE CASCADE
        )
        """)

        # Monthly maintenance bills issued by the Society Manager.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS maintenance_bills(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            resident_id INTEGER NOT NULL,
            resident_name TEXT,
            flat_number TEXT NOT NULL,
            billing_month TEXT NOT NULL,
            bill_number TEXT NOT NULL UNIQUE,
            maintenance_amount REAL NOT NULL DEFAULT 0,
            water_amount REAL NOT NULL DEFAULT 0,
            parking_amount REAL NOT NULL DEFAULT 0,
            late_fee REAL NOT NULL DEFAULT 0,
            other_amount REAL NOT NULL DEFAULT 0,
            total_amount REAL NOT NULL DEFAULT 0,
            paid_amount REAL NOT NULL DEFAULT 0,
            balance_amount REAL NOT NULL DEFAULT 0,
            due_date TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'DRAFT',
            notes TEXT,
            issued_by INTEGER,
            issued_by_name TEXT,
            issued_time TEXT,
            paid_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE,
            FOREIGN KEY (issued_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL,
            UNIQUE(resident_id, billing_month)
        )
        """)

        # Payment details submitted by residents and verified by the Manager.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS maintenance_payments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_id INTEGER NOT NULL,
            resident_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            payment_method TEXT NOT NULL,
            transaction_reference TEXT,
            proof_path TEXT,
            resident_notes TEXT,
            payment_status TEXT NOT NULL DEFAULT 'SUBMITTED',
            submitted_time TEXT DEFAULT (datetime('now', 'localtime')),
            verified_by INTEGER,
            verified_by_name TEXT,
            verified_time TEXT,
            rejection_reason TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (bill_id)
                REFERENCES maintenance_bills(id)
                ON DELETE CASCADE,
            FOREIGN KEY (resident_id)
                REFERENCES residents(id)
                ON DELETE CASCADE,
            FOREIGN KEY (verified_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Append-only audit history for every bill and payment decision.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS maintenance_bill_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            bill_id INTEGER NOT NULL,
            payment_id INTEGER,
            action_type TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT,
            action_details TEXT,
            actor_type TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (bill_id)
                REFERENCES maintenance_bills(id)
                ON DELETE CASCADE,
            FOREIGN KEY (payment_id)
                REFERENCES maintenance_payments(id)
                ON DELETE SET NULL
        )
        """)

        # Emergency/SOS requests raised by residents or Society Staff.
        # Manager approval controls assignment and final closure.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS emergency_sos_requests(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            request_number TEXT NOT NULL UNIQUE,
            reporter_type TEXT NOT NULL,
            reporter_id INTEGER NOT NULL,
            reporter_name TEXT NOT NULL,
            reporter_phone TEXT,
            flat_number TEXT,
            emergency_type TEXT NOT NULL,
            priority TEXT NOT NULL DEFAULT 'HIGH',
            description TEXT NOT NULL,
            location TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'RAISED',
            assigned_staff_group TEXT,
            assigned_staff_id INTEGER,
            assigned_staff_name TEXT,
            assigned_by INTEGER,
            assigned_by_name TEXT,
            acknowledged_time TEXT,
            dispatched_time TEXT,
            arrived_time TEXT,
            resolution_notes TEXT,
            resolved_by INTEGER,
            resolved_by_name TEXT,
            resolved_time TEXT,
            cancellation_reason TEXT,
            cancelled_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (assigned_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL,
            FOREIGN KEY (resolved_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Append-only timeline of every SOS decision and response action.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS emergency_sos_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            sos_id INTEGER NOT NULL,
            action_type TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT,
            action_details TEXT,
            actor_type TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT,
            attachment_path TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (sos_id)
                REFERENCES emergency_sos_requests(id)
                ON DELETE CASCADE
        )
        """)

        # Society documents published and controlled by the Manager.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_documents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_number TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            description TEXT,
            category TEXT NOT NULL,
            audience TEXT NOT NULL DEFAULT 'ALL',
            file_path TEXT NOT NULL,
            original_filename TEXT,
            file_extension TEXT,
            file_size INTEGER NOT NULL DEFAULT 0,
            version_number INTEGER NOT NULL DEFAULT 1,
            requires_acknowledgement INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'DRAFT',
            effective_date TEXT,
            expiry_date TEXT,
            uploaded_by INTEGER,
            uploaded_by_name TEXT,
            published_time TEXT,
            archived_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (uploaded_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        )
        """)

        # Per-user document read, acknowledgement and download state.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_document_receipts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            recipient_type TEXT NOT NULL,
            recipient_id INTEGER NOT NULL,
            recipient_name TEXT,
            first_viewed_time TEXT,
            last_viewed_time TEXT,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            acknowledged_time TEXT,
            download_count INTEGER NOT NULL DEFAULT 0,
            last_download_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            UNIQUE(document_id, recipient_type, recipient_id),
            FOREIGN KEY (document_id)
                REFERENCES society_documents(id)
                ON DELETE CASCADE
        )
        """)

        # Append-only Manager audit history for document lifecycle changes.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS society_document_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            action_type TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT,
            action_details TEXT,
            actor_type TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (document_id)
                REFERENCES society_documents(id)
                ON DELETE CASCADE
        )
        """)

        # Security personnel
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_staff(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            shift TEXT,
            photo TEXT,
            status TEXT DEFAULT 'ACTIVE',
            created_time TEXT DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # Security Staff Portal login accounts
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_staff_accounts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER NOT NULL UNIQUE,
            username TEXT UNIQUE,
            password_hash TEXT NOT NULL,
            role TEXT DEFAULT 'SECURITY',
            account_status TEXT DEFAULT 'ACTIVE',
            failed_attempts INTEGER DEFAULT 0,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            last_login TEXT,
            FOREIGN KEY (staff_id)
                REFERENCES security_staff(id)
                ON DELETE CASCADE
        )
        """)

        # Security Staff audit and gate-operation activity history
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_staff_activity_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER,
            staff_name TEXT,
            action_type TEXT NOT NULL,
            action_details TEXT,
            gate TEXT DEFAULT 'Main Gate',
            target_type TEXT,
            target_id INTEGER,
            result TEXT DEFAULT 'SUCCESS',
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (staff_id)
                REFERENCES security_staff(id)
                ON DELETE SET NULL
        )
        """)

        # Society security gates
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_gates(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            gate_name TEXT NOT NULL UNIQUE,
            location TEXT,
            description TEXT,
            status TEXT DEFAULT 'ACTIVE',
            created_time TEXT DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # Guard shift assignment and duty-attendance history
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_staff_shifts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER NOT NULL,
            gate_id INTEGER NOT NULL,
            shift_name TEXT NOT NULL,
            duty_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            status TEXT DEFAULT 'ASSIGNED',
            assigned_by TEXT,
            notes TEXT,
            check_in_time TEXT,
            check_out_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (staff_id)
                REFERENCES security_staff(id)
                ON DELETE CASCADE,
            FOREIGN KEY (gate_id)
                REFERENCES security_gates(id)
                ON DELETE RESTRICT,
            UNIQUE(staff_id, duty_date, shift_name)
        )
        """)

        # Emergency incidents reported by Security Staff
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_incidents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            staff_id INTEGER,
            staff_name TEXT,
            gate_id INTEGER,
            gate_name TEXT,
            incident_type TEXT NOT NULL,
            severity TEXT DEFAULT 'MEDIUM',
            title TEXT NOT NULL,
            description TEXT NOT NULL,
            location TEXT,
            snapshot_path TEXT,
            status TEXT DEFAULT 'OPEN',
            reported_time TEXT DEFAULT (datetime('now', 'localtime')),
            reviewed_by TEXT,
            reviewed_time TEXT,
            resolution_notes TEXT,
            resolved_time TEXT,
            FOREIGN KEY (staff_id)
                REFERENCES security_staff(id)
                ON DELETE SET NULL,
            FOREIGN KEY (gate_id)
                REFERENCES security_gates(id)
                ON DELETE SET NULL
        )
        """)

        # Administrator-defined guard patrol routes
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS patrol_routes(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_name TEXT NOT NULL UNIQUE,
            description TEXT,
            estimated_minutes INTEGER DEFAULT 30,
            status TEXT DEFAULT 'ACTIVE',
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT
        )
        """)

        # Ordered physical checkpoints belonging to patrol routes
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS patrol_checkpoints(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL,
            checkpoint_name TEXT NOT NULL,
            location TEXT,
            sequence_number INTEGER NOT NULL,
            instructions TEXT,
            status TEXT DEFAULT 'ACTIVE',
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (route_id)
                REFERENCES patrol_routes(id)
                ON DELETE CASCADE,
            UNIQUE(route_id, sequence_number)
        )
        """)

        # Scheduled patrol duties assigned to Security Staff
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS patrol_assignments(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            route_id INTEGER NOT NULL,
            staff_id INTEGER NOT NULL,
            patrol_date TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            status TEXT DEFAULT 'ASSIGNED',
            assigned_by TEXT,
            notes TEXT,
            actual_start_time TEXT,
            actual_end_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (route_id)
                REFERENCES patrol_routes(id)
                ON DELETE RESTRICT,
            FOREIGN KEY (staff_id)
                REFERENCES security_staff(id)
                ON DELETE CASCADE,
            UNIQUE(route_id, staff_id, patrol_date, start_time)
        )
        """)

        # Individual checkpoint verification records for each patrol
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS patrol_checkpoint_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            assignment_id INTEGER NOT NULL,
            checkpoint_id INTEGER NOT NULL,
            staff_id INTEGER NOT NULL,
            result TEXT DEFAULT 'CLEAR',
            notes TEXT,
            snapshot_path TEXT,
            checked_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (assignment_id)
                REFERENCES patrol_assignments(id)
                ON DELETE CASCADE,
            FOREIGN KEY (checkpoint_id)
                REFERENCES patrol_checkpoints(id)
                ON DELETE CASCADE,
            FOREIGN KEY (staff_id)
                REFERENCES security_staff(id)
                ON DELETE CASCADE,
            UNIQUE(assignment_id, checkpoint_id)
        )
        """)

        # Generic access logs retained for compatibility
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS entry_logs(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_type TEXT,
            person_id INTEGER,
            entry_time TEXT,
            exit_time TEXT,
            gate TEXT,
            status TEXT
        )
        """)

        # General application alerts retained for compatibility
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS alerts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            title TEXT,
            description TEXT,
            created_at TEXT DEFAULT (datetime('now', 'localtime')),
            status TEXT DEFAULT 'ACTIVE'
        )
        """)

        # Application settings
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS settings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            setting_name TEXT UNIQUE NOT NULL,
            setting_value TEXT
        )
        """)

        # Manager-controlled Sentinel AI configuration.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS system_settings(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            setting_key TEXT NOT NULL UNIQUE,
            setting_value TEXT,
            category TEXT NOT NULL DEFAULT 'GENERAL',
            description TEXT,
            updated_by INTEGER,
            updated_by_name TEXT,
            updated_time TEXT DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # Read-only history for safe database backup files.
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS database_backups(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            backup_name TEXT NOT NULL,
            backup_path TEXT NOT NULL,
            file_size INTEGER NOT NULL DEFAULT 0,
            checksum_sha256 TEXT,
            backup_status TEXT NOT NULL DEFAULT 'COMPLETED',
            created_by INTEGER,
            created_by_name TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime'))
        )
        """)

        # Recognition event history used by Security Center
        cursor.execute("""
        CREATE TABLE IF NOT EXISTS security_events(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_name TEXT,
            person_type TEXT,
            confidence REAL,
            status TEXT,
            gate TEXT,
            snapshot_path TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            review_status TEXT DEFAULT 'NEW'
        )
        """)

        # --------------------------------------------------
        # Compatibility migrations for existing databases
        # --------------------------------------------------

        def column_exists(table_name, column_name):
            cursor.execute(f"PRAGMA table_info({table_name})")
            return any(
                column[1] == column_name
                for column in cursor.fetchall()
            )

        def add_column(table_name, column_name, definition):
            if not column_exists(table_name, column_name):
                cursor.execute(
                    f"ALTER TABLE {table_name} "
                    f"ADD COLUMN {column_name} {definition}"
                )
                print(f"✅ Added column: {table_name}.{column_name}")

        # Keep an older or partially created Society Manager table compatible.
        add_column("society_admins", "singleton_key", "INTEGER DEFAULT 1")
        add_column("society_admins", "full_name", "TEXT")
        add_column("society_admins", "username", "TEXT")
        add_column("society_admins", "email", "TEXT")
        add_column("society_admins", "phone", "TEXT")
        add_column("society_admins", "password_hash", "TEXT")
        add_column(
            "society_admins",
            "role",
            "TEXT DEFAULT 'SOCIETY_MANAGER'"
        )
        add_column(
            "society_admins",
            "account_status",
            "TEXT DEFAULT 'ACTIVE'"
        )
        add_column(
            "society_admins",
            "failed_attempts",
            "INTEGER DEFAULT 0"
        )
        add_column("society_admins", "created_time", "TEXT")
        add_column("society_admins", "updated_time", "TEXT")
        add_column("society_admins", "last_login", "TEXT")

        # Keep an older or partially created Admin audit table compatible.
        add_column("admin_activity_logs", "admin_id", "INTEGER")
        add_column("admin_activity_logs", "admin_name", "TEXT")
        add_column("admin_activity_logs", "action_type", "TEXT")
        add_column("admin_activity_logs", "action_details", "TEXT")
        add_column("admin_activity_logs", "target_type", "TEXT")
        add_column("admin_activity_logs", "target_id", "INTEGER")
        add_column(
            "admin_activity_logs",
            "result",
            "TEXT DEFAULT 'SUCCESS'"
        )
        add_column("admin_activity_logs", "event_time", "TEXT")

        # Keep an older or partially created Resident activity table
        # compatible with the personal Resident Activity page.
        add_column("resident_activity_logs", "resident_id", "INTEGER")
        add_column("resident_activity_logs", "resident_name", "TEXT")
        add_column("resident_activity_logs", "flat_number", "TEXT")
        add_column("resident_activity_logs", "action_type", "TEXT")
        add_column("resident_activity_logs", "action_details", "TEXT")
        add_column("resident_activity_logs", "reference_type", "TEXT")
        add_column("resident_activity_logs", "reference_id", "INTEGER")
        add_column(
            "resident_activity_logs",
            "result",
            "TEXT DEFAULT 'SUCCESS'"
        )
        add_column("resident_activity_logs", "event_time", "TEXT")

        # General service workforce compatibility columns.
        add_column("society_service_staff", "name", "TEXT")
        add_column("society_service_staff", "phone", "TEXT")
        add_column("society_service_staff", "email", "TEXT")
        add_column("society_service_staff", "staff_type", "TEXT")
        add_column("society_service_staff", "skills", "TEXT")
        add_column("society_service_staff", "photo", "TEXT")
        add_column(
            "society_service_staff", "status", "TEXT DEFAULT 'ACTIVE'"
        )
        add_column("society_service_staff", "created_time", "TEXT")
        add_column("society_service_staff", "updated_time", "TEXT")

        add_column("service_staff_accounts", "staff_id", "INTEGER")
        add_column("service_staff_accounts", "username", "TEXT")
        add_column("service_staff_accounts", "password_hash", "TEXT")
        add_column(
            "service_staff_accounts", "role", "TEXT DEFAULT 'SERVICE_STAFF'"
        )
        add_column(
            "service_staff_accounts", "account_status", "TEXT DEFAULT 'ACTIVE'"
        )
        add_column(
            "service_staff_accounts", "failed_attempts", "INTEGER DEFAULT 0"
        )
        add_column("service_staff_accounts", "created_time", "TEXT")
        add_column("service_staff_accounts", "updated_time", "TEXT")
        add_column("service_staff_accounts", "last_login", "TEXT")

        # Face enrollment links approved profiles back to their registration
        # request while retaining existing Security and Service Staff tables.
        add_column("society_service_staff", "face_folder", "TEXT")
        add_column(
            "society_service_staff",
            "face_status",
            "TEXT DEFAULT 'NOT_REGISTERED'"
        )
        add_column(
            "society_service_staff",
            "registration_request_id",
            "INTEGER"
        )
        add_column("security_staff", "face_folder", "TEXT")
        add_column(
            "security_staff",
            "face_status",
            "TEXT DEFAULT 'NOT_REGISTERED'"
        )
        add_column(
            "security_staff",
            "registration_request_id",
            "INTEGER"
        )

        # Keep partially created staff registration/workflow tables compatible.
        add_column("staff_registration_requests", "full_name", "TEXT")
        add_column("staff_registration_requests", "phone", "TEXT")
        add_column("staff_registration_requests", "email", "TEXT")
        add_column("staff_registration_requests", "staff_group", "TEXT")
        add_column("staff_registration_requests", "staff_type", "TEXT")
        add_column("staff_registration_requests", "skills", "TEXT")
        add_column("staff_registration_requests", "address", "TEXT")
        add_column("staff_registration_requests", "photo_path", "TEXT")
        add_column("staff_registration_requests", "id_proof_path", "TEXT")
        add_column(
            "staff_registration_requests",
            "request_status",
            "TEXT DEFAULT 'PENDING'"
        )
        add_column("staff_registration_requests", "manager_id", "INTEGER")
        add_column("staff_registration_requests", "manager_name", "TEXT")
        add_column("staff_registration_requests", "review_notes", "TEXT")
        add_column(
            "staff_registration_requests",
            "approved_profile_id",
            "INTEGER"
        )
        add_column(
            "staff_registration_requests",
            "face_enrollment_status",
            "TEXT DEFAULT 'NOT_STARTED'"
        )
        add_column("staff_registration_requests", "face_folder", "TEXT")
        add_column("staff_registration_requests", "submitted_time", "TEXT")
        add_column("staff_registration_requests", "reviewed_time", "TEXT")
        add_column("staff_registration_requests", "face_enrolled_time", "TEXT")

        add_column("service_staff_visit_sessions", "staff_group", "TEXT")
        add_column("service_staff_visit_sessions", "staff_id", "INTEGER")
        add_column("service_staff_visit_sessions", "staff_name", "TEXT")
        add_column("service_staff_visit_sessions", "entry_time", "TEXT")
        add_column("service_staff_visit_sessions", "exit_time", "TEXT")
        add_column(
            "service_staff_visit_sessions",
            "entry_gate",
            "TEXT DEFAULT 'Main Gate'"
        )
        add_column("service_staff_visit_sessions", "exit_gate", "TEXT")
        add_column("service_staff_visit_sessions", "entry_confidence", "REAL")
        add_column("service_staff_visit_sessions", "exit_confidence", "REAL")
        add_column("service_staff_visit_sessions", "entry_snapshot_path", "TEXT")
        add_column("service_staff_visit_sessions", "exit_snapshot_path", "TEXT")
        add_column(
            "service_staff_visit_sessions",
            "status",
            "TEXT DEFAULT 'INSIDE'"
        )
        add_column("service_staff_visit_sessions", "notes", "TEXT")
        add_column("service_staff_visit_sessions", "created_time", "TEXT")

        add_column("service_work_orders", "complaint_id", "INTEGER")
        add_column("service_work_orders", "society_visit_id", "INTEGER")
        add_column("service_work_orders", "staff_group", "TEXT")
        add_column("service_work_orders", "staff_id", "INTEGER")
        add_column("service_work_orders", "staff_name", "TEXT")
        add_column("service_work_orders", "resident_id", "INTEGER")
        add_column("service_work_orders", "resident_name", "TEXT")
        add_column("service_work_orders", "flat_number", "TEXT")
        add_column("service_work_orders", "work_type", "TEXT")
        add_column("service_work_orders", "description", "TEXT")
        add_column(
            "service_work_orders", "priority", "TEXT DEFAULT 'NORMAL'"
        )
        add_column("service_work_orders", "scheduled_date", "TEXT")
        add_column("service_work_orders", "scheduled_start_time", "TEXT")
        add_column("service_work_orders", "scheduled_end_time", "TEXT")
        add_column("service_work_orders", "assignment_accepted_time", "TEXT")
        add_column("service_work_orders", "flat_entry_time", "TEXT")
        add_column("service_work_orders", "flat_exit_time", "TEXT")
        add_column("service_work_orders", "actual_start_time", "TEXT")
        add_column("service_work_orders", "actual_end_time", "TEXT")
        add_column(
            "service_work_orders", "status", "TEXT DEFAULT 'ASSIGNED'"
        )
        add_column("service_work_orders", "assigned_by", "INTEGER")
        add_column("service_work_orders", "assigned_by_name", "TEXT")
        add_column(
            "service_work_orders",
            "resident_confirmation",
            "TEXT DEFAULT 'PENDING'"
        )
        add_column(
            "service_work_orders",
            "resident_access_confirmation",
            "TEXT DEFAULT 'PENDING'"
        )
        add_column("service_work_orders", "resident_feedback", "TEXT")
        add_column("service_work_orders", "resident_rating", "INTEGER")
        add_column("service_work_orders", "resident_confirmed_time", "TEXT")
        add_column(
            "service_work_orders",
            "manager_approval",
            "TEXT DEFAULT 'PENDING'"
        )
        add_column("service_work_orders", "manager_notes", "TEXT")
        add_column("service_work_orders", "manager_reviewed_time", "TEXT")
        add_column("service_work_orders", "worker_notes", "TEXT")
        add_column("service_work_orders", "completion_submitted_time", "TEXT")
        add_column("service_work_orders", "cancelled_time", "TEXT")
        add_column("service_work_orders", "before_photo_path", "TEXT")
        add_column("service_work_orders", "after_photo_path", "TEXT")
        add_column("service_work_orders", "created_time", "TEXT")
        add_column("service_work_orders", "updated_time", "TEXT")

        add_column("service_work_history", "work_order_id", "INTEGER")
        add_column("service_work_history", "society_visit_id", "INTEGER")
        add_column("service_work_history", "staff_group", "TEXT")
        add_column("service_work_history", "staff_id", "INTEGER")
        add_column("service_work_history", "staff_name", "TEXT")
        add_column("service_work_history", "resident_id", "INTEGER")
        add_column("service_work_history", "flat_number", "TEXT")
        add_column("service_work_history", "action_type", "TEXT")
        add_column("service_work_history", "old_status", "TEXT")
        add_column("service_work_history", "new_status", "TEXT")
        add_column("service_work_history", "action_details", "TEXT")
        add_column("service_work_history", "attachment_path", "TEXT")
        add_column("service_work_history", "performed_by_type", "TEXT")
        add_column("service_work_history", "performed_by_id", "INTEGER")
        add_column("service_work_history", "performed_by_name", "TEXT")
        add_column("service_work_history", "event_time", "TEXT")

        # Keep older or partially created complaint tables compatible.
        add_column("society_complaints", "resident_id", "INTEGER")
        add_column("society_complaints", "resident_name", "TEXT")
        add_column("society_complaints", "flat_number", "TEXT")
        add_column(
            "society_complaints",
            "category",
            "TEXT DEFAULT 'OTHER'"
        )
        add_column("society_complaints", "subject", "TEXT")
        add_column("society_complaints", "description", "TEXT")
        add_column(
            "society_complaints",
            "priority",
            "TEXT DEFAULT 'NORMAL'"
        )
        add_column("society_complaints", "location", "TEXT")
        add_column("society_complaints", "attachment_path", "TEXT")
        add_column(
            "society_complaints",
            "status",
            "TEXT DEFAULT 'OPEN'"
        )
        add_column("society_complaints", "assigned_staff_id", "INTEGER")
        add_column("society_complaints", "assigned_staff_name", "TEXT")
        add_column("society_complaints", "assigned_by", "INTEGER")
        add_column("society_complaints", "assigned_to_type", "TEXT")
        add_column("society_complaints", "assigned_to_id", "INTEGER")
        add_column("society_complaints", "assigned_to_name", "TEXT")
        add_column("society_complaints", "resolution_notes", "TEXT")
        add_column(
            "society_complaints",
            "manager_approval_status",
            "TEXT DEFAULT 'NOT_SUBMITTED'"
        )
        add_column("society_complaints", "manager_review_notes", "TEXT")
        add_column("society_complaints", "manager_reviewed_time", "TEXT")
        add_column("society_complaints", "created_time", "TEXT")
        add_column("society_complaints", "updated_time", "TEXT")
        add_column("society_complaints", "resolved_time", "TEXT")
        add_column("society_complaints", "closed_time", "TEXT")

        add_column("complaint_updates", "complaint_id", "INTEGER")
        add_column(
            "complaint_updates",
            "update_type",
            "TEXT DEFAULT 'COMMENT'"
        )
        add_column("complaint_updates", "old_status", "TEXT")
        add_column("complaint_updates", "new_status", "TEXT")
        add_column("complaint_updates", "message", "TEXT")
        add_column("complaint_updates", "actor_type", "TEXT")
        add_column("complaint_updates", "actor_id", "INTEGER")
        add_column("complaint_updates", "actor_name", "TEXT")
        add_column("complaint_updates", "attachment_path", "TEXT")
        add_column("complaint_updates", "created_time", "TEXT")

        # Older security_staff tables contained only basic profile fields.
        add_column(
            "security_staff",
            "status",
            "TEXT DEFAULT 'ACTIVE'"
        )
        add_column(
            "security_staff",
            "created_time",
            "TEXT"
        )

        # Keep an older or partially created account table compatible.
        add_column(
            "security_staff_accounts",
            "username",
            "TEXT"
        )
        add_column(
            "security_staff_accounts",
            "role",
            "TEXT DEFAULT 'SECURITY'"
        )
        add_column(
            "security_staff_accounts",
            "account_status",
            "TEXT DEFAULT 'ACTIVE'"
        )
        add_column(
            "security_staff_accounts",
            "failed_attempts",
            "INTEGER DEFAULT 0"
        )
        add_column(
            "security_staff_accounts",
            "created_time",
            "TEXT"
        )
        add_column(
            "security_staff_accounts",
            "updated_time",
            "TEXT"
        )
        add_column(
            "security_staff_accounts",
            "last_login",
            "TEXT"
        )

        # Keep older or partially created staff activity tables compatible.
        add_column(
            "security_staff_activity_logs",
            "staff_id",
            "INTEGER"
        )
        add_column(
            "security_staff_activity_logs",
            "staff_name",
            "TEXT"
        )
        add_column(
            "security_staff_activity_logs",
            "action_type",
            "TEXT"
        )
        add_column(
            "security_staff_activity_logs",
            "action_details",
            "TEXT"
        )
        add_column(
            "security_staff_activity_logs",
            "gate",
            "TEXT DEFAULT 'Main Gate'"
        )
        add_column(
            "security_staff_activity_logs",
            "target_type",
            "TEXT"
        )
        add_column(
            "security_staff_activity_logs",
            "target_id",
            "INTEGER"
        )
        add_column(
            "security_staff_activity_logs",
            "result",
            "TEXT DEFAULT 'SUCCESS'"
        )
        add_column(
            "security_staff_activity_logs",
            "event_time",
            "TEXT"
        )

        # Keep older or partially created gate tables compatible.
        add_column("security_gates", "location", "TEXT")
        add_column("security_gates", "description", "TEXT")
        add_column(
            "security_gates",
            "status",
            "TEXT DEFAULT 'ACTIVE'"
        )
        add_column("security_gates", "created_time", "TEXT")

        # Keep older or partially created staff-shift tables compatible.
        add_column("security_staff_shifts", "shift_name", "TEXT")
        add_column("security_staff_shifts", "duty_date", "TEXT")
        add_column("security_staff_shifts", "start_time", "TEXT")
        add_column("security_staff_shifts", "end_time", "TEXT")
        add_column(
            "security_staff_shifts",
            "status",
            "TEXT DEFAULT 'ASSIGNED'"
        )
        add_column("security_staff_shifts", "assigned_by", "TEXT")
        add_column("security_staff_shifts", "notes", "TEXT")
        add_column("security_staff_shifts", "check_in_time", "TEXT")
        add_column("security_staff_shifts", "check_out_time", "TEXT")
        add_column("security_staff_shifts", "created_time", "TEXT")
        add_column("security_staff_shifts", "updated_time", "TEXT")

        # Keep partially created incident tables compatible.
        add_column("security_incidents", "staff_id", "INTEGER")
        add_column("security_incidents", "staff_name", "TEXT")
        add_column("security_incidents", "gate_id", "INTEGER")
        add_column("security_incidents", "gate_name", "TEXT")
        add_column("security_incidents", "incident_type", "TEXT")
        add_column(
            "security_incidents",
            "severity",
            "TEXT DEFAULT 'MEDIUM'"
        )
        add_column("security_incidents", "title", "TEXT")
        add_column("security_incidents", "description", "TEXT")
        add_column("security_incidents", "location", "TEXT")
        add_column("security_incidents", "snapshot_path", "TEXT")
        add_column(
            "security_incidents",
            "status",
            "TEXT DEFAULT 'OPEN'"
        )
        add_column("security_incidents", "reported_time", "TEXT")
        add_column("security_incidents", "reviewed_by", "TEXT")
        add_column("security_incidents", "reviewed_time", "TEXT")
        add_column("security_incidents", "resolution_notes", "TEXT")
        add_column("security_incidents", "resolved_time", "TEXT")

        # Patrol route compatibility columns.
        add_column("patrol_routes", "route_name", "TEXT")
        add_column("patrol_routes", "description", "TEXT")
        add_column(
            "patrol_routes",
            "estimated_minutes",
            "INTEGER DEFAULT 30"
        )
        add_column(
            "patrol_routes",
            "status",
            "TEXT DEFAULT 'ACTIVE'"
        )
        add_column("patrol_routes", "created_time", "TEXT")
        add_column("patrol_routes", "updated_time", "TEXT")

        # Patrol checkpoint compatibility columns.
        add_column("patrol_checkpoints", "route_id", "INTEGER")
        add_column("patrol_checkpoints", "checkpoint_name", "TEXT")
        add_column("patrol_checkpoints", "location", "TEXT")
        add_column("patrol_checkpoints", "sequence_number", "INTEGER")
        add_column("patrol_checkpoints", "instructions", "TEXT")
        add_column(
            "patrol_checkpoints",
            "status",
            "TEXT DEFAULT 'ACTIVE'"
        )
        add_column("patrol_checkpoints", "created_time", "TEXT")

        # Patrol assignment compatibility columns.
        add_column("patrol_assignments", "route_id", "INTEGER")
        add_column("patrol_assignments", "staff_id", "INTEGER")
        add_column("patrol_assignments", "patrol_date", "TEXT")
        add_column("patrol_assignments", "start_time", "TEXT")
        add_column("patrol_assignments", "end_time", "TEXT")
        add_column(
            "patrol_assignments",
            "status",
            "TEXT DEFAULT 'ASSIGNED'"
        )
        add_column("patrol_assignments", "assigned_by", "TEXT")
        add_column("patrol_assignments", "notes", "TEXT")
        add_column("patrol_assignments", "actual_start_time", "TEXT")
        add_column("patrol_assignments", "actual_end_time", "TEXT")
        add_column("patrol_assignments", "created_time", "TEXT")
        add_column("patrol_assignments", "updated_time", "TEXT")

        # Patrol checkpoint-log compatibility columns.
        add_column("patrol_checkpoint_logs", "assignment_id", "INTEGER")
        add_column("patrol_checkpoint_logs", "checkpoint_id", "INTEGER")
        add_column("patrol_checkpoint_logs", "staff_id", "INTEGER")
        add_column(
            "patrol_checkpoint_logs",
            "result",
            "TEXT DEFAULT 'CLEAR'"
        )
        add_column("patrol_checkpoint_logs", "notes", "TEXT")
        add_column("patrol_checkpoint_logs", "snapshot_path", "TEXT")
        add_column("patrol_checkpoint_logs", "checked_time", "TEXT")

        # Safe indexes; these do not change table schemas.
        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_family_members_resident
        ON family_members(resident_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_visit_logs_visitor
        ON visit_logs(visitor_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_visit_requests_visitor
        ON visitor_visit_requests(visitor_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_guest_pass_visitor
        ON guest_pass_history(visitor_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_face_registry_person
        ON face_registry(person_type, person_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_face_logs_person
        ON face_logs(person_type, person_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_blacklist_visitor
        ON blacklist(visitor_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_notifications_resident
        ON resident_notifications(resident_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_security_events_person
        ON security_events(person_name, person_type)
        """)

        # Remove the legacy installation-wide singleton constraint. It prevents
        # registering a first Manager for every additional society.
        cursor.execute("DROP INDEX IF EXISTS idx_society_admin_singleton")

        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_society_admin_username
        ON society_admins(username COLLATE NOCASE)
        WHERE username IS NOT NULL
          AND TRIM(username) != ''
        """)

        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_society_admin_email
        ON society_admins(email COLLATE NOCASE)
        WHERE email IS NOT NULL
          AND TRIM(email) != ''
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_society_admin_status
        ON society_admins(account_status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_admin_activity_admin
        ON admin_activity_logs(admin_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_admin_activity_action
        ON admin_activity_logs(action_type)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_admin_activity_result
        ON admin_activity_logs(result)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_admin_activity_time
        ON admin_activity_logs(event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcements_status
        ON society_announcements(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcements_audience
        ON society_announcements(audience_type, target_value)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcements_publish_time
        ON society_announcements(publish_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcements_expiry_time
        ON society_announcements(expiry_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcements_priority
        ON society_announcements(priority)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcement_recipients_item
        ON announcement_recipients(announcement_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcement_recipients_person
        ON announcement_recipients(recipient_type, recipient_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_announcement_recipients_unread
        ON announcement_recipients(
            recipient_type,
            recipient_id,
            is_read
        )
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meetings_date
        ON society_meetings(meeting_date, start_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meetings_status
        ON society_meetings(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meetings_audience
        ON society_meetings(audience_type, target_value)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meetings_created_by
        ON society_meetings(created_by)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meeting_participants_item
        ON meeting_participants(meeting_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meeting_participants_person
        ON meeting_participants(participant_type, participant_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meeting_participants_response
        ON meeting_participants(response_status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_meeting_participants_unread
        ON meeting_participants(
            participant_type,
            participant_id,
            invitation_read
        )
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_resident
        ON society_complaints(resident_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_flat
        ON society_complaints(flat_number)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_status
        ON society_complaints(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_priority
        ON society_complaints(priority)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_category
        ON society_complaints(category)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_assigned_staff
        ON society_complaints(assigned_staff_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_assigned_worker
        ON society_complaints(assigned_to_type, assigned_to_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_manager_approval
        ON society_complaints(manager_approval_status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaints_created_time
        ON society_complaints(created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaint_updates_complaint
        ON complaint_updates(complaint_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaint_updates_actor
        ON complaint_updates(actor_type, actor_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_complaint_updates_time
        ON complaint_updates(created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_bills_resident
        ON maintenance_bills(resident_id, billing_month)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_bills_flat
        ON maintenance_bills(flat_number, billing_month)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_bills_status
        ON maintenance_bills(status, due_date)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_bills_due_date
        ON maintenance_bills(due_date)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_payments_bill
        ON maintenance_payments(bill_id, submitted_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_payments_resident
        ON maintenance_payments(resident_id, submitted_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_payments_status
        ON maintenance_payments(payment_status, submitted_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_history_bill
        ON maintenance_bill_history(bill_id, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_maintenance_history_action
        ON maintenance_bill_history(action_type, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_emergency_sos_reporter
        ON emergency_sos_requests(reporter_type, reporter_id, created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_emergency_sos_status
        ON emergency_sos_requests(status, priority, created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_emergency_sos_staff
        ON emergency_sos_requests(
            assigned_staff_group,
            assigned_staff_id,
            status
        )
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_emergency_sos_flat
        ON emergency_sos_requests(flat_number, created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_emergency_sos_history_request
        ON emergency_sos_history(sos_id, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_emergency_sos_history_action
        ON emergency_sos_history(action_type, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_society_documents_status
        ON society_documents(status, created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_society_documents_audience
        ON society_documents(audience, status, effective_date)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_society_documents_category
        ON society_documents(category, status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_society_documents_expiry
        ON society_documents(expiry_date, status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_document_receipts_recipient
        ON society_document_receipts(
            recipient_type,
            recipient_id,
            acknowledged
        )
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_document_receipts_document
        ON society_document_receipts(document_id, acknowledged)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_document_history_document
        ON society_document_history(document_id, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_document_history_action
        ON society_document_history(action_type, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_service_staff_type
        ON society_service_staff(staff_type)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_service_staff_status
        ON society_service_staff(status)
        """)

        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_service_staff_account_staff
        ON service_staff_accounts(staff_id)
        """)

        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_service_staff_account_username
        ON service_staff_accounts(username)
        WHERE username IS NOT NULL AND TRIM(username) != ''
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_service_staff_account_status
        ON service_staff_accounts(account_status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_registration_status
        ON staff_registration_requests(request_status, submitted_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_registration_group
        ON staff_registration_requests(staff_group, staff_type)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_registration_phone
        ON staff_registration_requests(phone)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_registration_face
        ON staff_registration_requests(face_enrollment_status)
        """)

        # Pending phone uniqueness is enforced by the selected-society query,
        # not by a global UNIQUE index that couples independent societies.
        _ensure_staff_registration_pending_phone_index(cursor)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_visit_person
        ON service_staff_visit_sessions(staff_group, staff_id, entry_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_visit_status
        ON service_staff_visit_sessions(status, entry_time)
        """)

        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS idx_staff_one_active_visit
        ON service_staff_visit_sessions(staff_group, staff_id)
        WHERE UPPER(COALESCE(status, 'INSIDE')) = 'INSIDE'
          AND exit_time IS NULL
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_staff
        ON service_work_orders(staff_group, staff_id, status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_resident
        ON service_work_orders(resident_id, created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_flat
        ON service_work_orders(flat_number, scheduled_date)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_visit
        ON service_work_orders(society_visit_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_complaint
        ON service_work_orders(complaint_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_schedule
        ON service_work_orders(scheduled_date, scheduled_start_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_flat_visit
        ON service_work_orders(flat_number, flat_entry_time, flat_exit_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_status_time
        ON service_work_orders(status, updated_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_orders_approvals
        ON service_work_orders(resident_confirmation, manager_approval)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_history_order
        ON service_work_history(work_order_id, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_history_staff
        ON service_work_history(staff_group, staff_id, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_history_resident
        ON service_work_history(resident_id, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_history_flat
        ON service_work_history(flat_number, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_work_history_action
        ON service_work_history(action_type, event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_resident_activity_resident
        ON resident_activity_logs(resident_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_resident_activity_flat
        ON resident_activity_logs(flat_number)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_resident_activity_action
        ON resident_activity_logs(action_type)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_resident_activity_result
        ON resident_activity_logs(result)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_resident_activity_time
        ON resident_activity_logs(event_time)
        """)

        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
        idx_security_staff_accounts_staff
        ON security_staff_accounts(staff_id)
        """)

        cursor.execute("""
        CREATE UNIQUE INDEX IF NOT EXISTS
        idx_security_staff_accounts_username
        ON security_staff_accounts(username)
        WHERE username IS NOT NULL
          AND TRIM(username) != ''
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_security_staff_accounts_status
        ON security_staff_accounts(account_status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_staff_activity_staff
        ON security_staff_activity_logs(staff_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_staff_activity_action
        ON security_staff_activity_logs(action_type)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_staff_activity_result
        ON security_staff_activity_logs(result)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS
        idx_staff_activity_time
        ON security_staff_activity_logs(event_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_security_gates_status
        ON security_gates(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_shifts_staff
        ON security_staff_shifts(staff_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_shifts_gate
        ON security_staff_shifts(gate_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_shifts_date
        ON security_staff_shifts(duty_date)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_staff_shifts_status
        ON security_staff_shifts(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_incidents_status
        ON security_incidents(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_incidents_severity
        ON security_incidents(severity)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_incidents_staff
        ON security_incidents(staff_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_incidents_time
        ON security_incidents(reported_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_patrol_routes_status
        ON patrol_routes(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_patrol_checkpoints_route
        ON patrol_checkpoints(route_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_patrol_assignments_staff
        ON patrol_assignments(staff_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_patrol_assignments_date
        ON patrol_assignments(patrol_date)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_patrol_assignments_status
        ON patrol_assignments(status)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_patrol_logs_assignment
        ON patrol_checkpoint_logs(assignment_id)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_system_settings_category
        ON system_settings(category)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_database_backups_time
        ON database_backups(created_time)
        """)

        cursor.execute("""
        CREATE INDEX IF NOT EXISTS idx_database_backups_status
        ON database_backups(backup_status)
        """)

        # Add the default gate only when it does not already exist.
        cursor.execute("""
        INSERT OR IGNORE INTO security_gates(
            gate_name,
            location,
            description,
            status
        )
        VALUES (
            'Main Gate',
            'Society Main Entrance',
            'Primary visitor and resident access gate',
            'ACTIVE'
        )
        """)

        conn.commit()
        print("✅ Sentinel AI database schema is ready")
        print(f"📁 Database location: {DB_NAME}")

    except Exception as error:
        conn.rollback()
        print("❌ Database schema creation failed")
        print(f"Error: {error}")
        raise

    finally:
        conn.close()


if __name__ == "__main__":
    create_database()
