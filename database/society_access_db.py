"""PIN-gated access for society portals with support for multi-society onboarding.

During initial setup, portals require active societies with configured credentials.
Unconfigured societies or corrupt registrations safely block access with
ISOLATION_REQUIRED, while fully registered and onboarded societies can independently
unlock and operate their respective portals.
"""
from contextlib import closing
from database import society_db as registry


def portal_society_available(society_id, database_path=None):
    """Check if the given society is active and eligible to open portals."""
    society_id = registry._society_id(society_id)
    with closing(registry._connect(database_path)) as conn:
        all_rows = conn.execute(
            'SELECT id, status, is_legacy, society_pin_hash FROM sentinel_societies'
        ).fetchall()

        target = [r for r in all_rows if r[0] == society_id]
        if not target or target[0][1] != 'ACTIVE':
            return False

        # If exactly one society exists and it is legacy, allow it directly
        if len(all_rows) == 1 and target[0][2] == 1:
            return True

        # Newly registered non-legacy societies with configured PINs are fully supported
        if target[0][2] == 0 and target[0][3]:
            return True

        # For legacy societies when multiple societies exist:
        # If any society was raw-injected without PIN credentials, enforce migration barrier
        if any(not r[3] for r in all_rows):
            return False

        return bool(target[0][3])


def unlock_portals(society_id, society_pin, database_path=None):
    """Verify the 6-digit Society PIN and unlock the portals."""
    if not portal_society_available(society_id, database_path):
        return {'status': 'ISOLATION_REQUIRED'}
    # Never use CAMERA purpose here; the camera PIN cannot unlock portals.
    return registry.verify_society_pin(society_id, society_pin, 'SOCIETY', database_path)
