"""Authenticated, atomic society profile and PIN configuration.

No migration, camera initialization, or database creation occurs on import.
This configures the registry; existing portals are not yet society isolated.
"""
from contextlib import closing
import time
from database import society_db as registry


def configure_society(society_id, manager_login, manager_password, name, address,
                      society_pin, camera_pin, database_path=None):
    """Commit the profile and both PINs together after linked-manager authentication.

    Manager username/email are accepted. Failed authentication uses the same
    persistent MANAGER lockout as registry PIN changes. Secrets are never
    returned or logged. Existing account passwords and business rows are untouched.
    """
    society_id = registry._society_id(society_id)
    name = str(name or '').strip()
    address = str(address or '').strip()
    login = str(manager_login or '').strip()
    if not name or len(name) > 150:
        raise ValueError('Society name must contain 1–150 characters.')
    if len(address) > 1000:
        raise ValueError('Address must contain at most 1000 characters.')
    registry._validate_pin(society_pin)
    registry._validate_pin(camera_pin)
    if society_pin == camera_pin:
        raise ValueError('Society PIN and Gate Camera PIN must be different.')
    with closing(registry._connect(database_path)) as conn, conn:
        conn.execute('BEGIN IMMEDIATE')
        society = conn.execute('SELECT status FROM sentinel_societies WHERE id=?',
                               (society_id,)).fetchone()
        if not society or society[0] != 'ACTIVE':
            return {'status': 'UNAVAILABLE'}
        now = time.time()
        failures, locked = registry._lock_status(conn, society_id, 'MANAGER', now)
        if locked:
            return {'status': 'LOCKED', 'retry_after': max(1, int(locked-now)+1)}
        # Resolve credentials only among managers linked to the selected society.
        row = conn.execute('''SELECT a.id FROM society_admins a
            JOIN sentinel_society_managers m ON m.manager_id=a.id
            WHERE m.society_id=? AND m.status='ACTIVE'
              AND (a.username=? COLLATE NOCASE OR a.email=? COLLATE NOCASE)
            ORDER BY a.id LIMIT 1''', (society_id, login, login)).fetchone()
        if not row or not registry._manager_is_owner(conn, society_id, row[0], manager_password):
            lock = registry._record_failure(conn, society_id, 'MANAGER', failures, now)
            return {'status': 'LOCKED' if lock else 'DENIED',
                    'attempts_remaining': max(0, registry.MAX_FAILED_ATTEMPTS-failures-1)}
        conn.execute('''UPDATE sentinel_societies SET name=?,address=?,
            society_pin_hash=?,camera_pin_hash=?,updated_time=? WHERE id=?''',
            (name, address, registry._hash_pin(society_pin),
             registry._hash_pin(camera_pin), registry._now_text(), society_id))
        conn.execute('DELETE FROM sentinel_pin_attempts WHERE society_id=?', (society_id,))
        return {'status': 'UPDATED', 'society_id': society_id}
