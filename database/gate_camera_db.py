"""Separate Gate Camera PIN authorization; no camera or UI effects on import."""
from database.society_access_db import portal_society_available
from database.society_db import verify_society_pin


def authorize_gate_camera(society_id, pin, database_path=None):
    # Recognition still uses legacy paths; block multi-society until isolated.
    if not portal_society_available(society_id, database_path):
        return {'status': 'ISOLATION_REQUIRED'}
    return verify_society_pin(society_id, pin, 'CAMERA', database_path)
