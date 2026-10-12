"""PIN-gated access during the single-society migration stage.

Existing portal SQL is not yet scoped. Therefore these portals are available
only while exactly one society exists and it is the migrated legacy society.
Adding a second registry society deliberately blocks old portal access.
"""
from contextlib import closing
from database import society_db as registry


def portal_society_available(society_id, database_path=None):
    society_id = registry._society_id(society_id)
    with closing(registry._connect(database_path)) as conn:
        rows = conn.execute('SELECT id,status,is_legacy FROM sentinel_societies').fetchall()
        return (len(rows) == 1 and rows[0][0] == society_id
                and rows[0][1] == 'ACTIVE' and rows[0][2] == 1)


def unlock_portals(society_id, society_pin, database_path=None):
    if not portal_society_available(society_id, database_path):
        return {'status': 'ISOLATION_REQUIRED'}
    # Never use CAMERA purpose here; the camera PIN cannot unlock portals.
    return registry.verify_society_pin(society_id, society_pin, 'SOCIETY', database_path)
