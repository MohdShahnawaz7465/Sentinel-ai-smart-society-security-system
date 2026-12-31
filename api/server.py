"""Sentinel AI FastAPI Companion Backend for Resident Mobile & Web Access.

Run locally or on LAN:
    ./venv/Scripts/python.exe -m uvicorn api.server:app --host 0.0.0.0 --port 8000
"""

from __future__ import annotations

import base64
from contextlib import contextmanager
import os
from pathlib import Path
from typing import Optional

import cv2
import numpy as np

from fastapi import Depends, FastAPI, Header, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, Field

from api.auth import (
    create_guard_token,
    create_resident_token,
    verify_guard_token,
    verify_resident_token,
)
from database.blacklist_db import is_blacklisted
from database.communication_db import get_recipient_announcements
from database.complaint_db import create_complaint, get_resident_complaints
from database.create_database import get_connection
from database.db_helper import allow_visitor_entry, approve_visitor, reject_visitor
from database.emergency_sos_db import create_emergency_sos
from database.guest_pass_scope import latest_pass_on
from database.report_scope import report_condition
from database.resident_account_db import verify_resident_login
from database.resident_activity_db import log_guest_activity
from database.resident_notification_db import (
    create_resident_notification,
    get_resident_notifications_detailed,
)
from database.security_staff_account_db import verify_security_staff_login
from database.security_staff_activity_db import log_qr_scan
from database.society_access_db import unlock_portals
from database.society_db import find_societies, get_society
from database.society_session import (
    begin_account_scope,
    clear_current_society,
    get_current_society,
    set_current_society,
)
from database.staff_work_scope import _owner_condition
from database.visit_request_scope import (
    active_guest_pass_on,
    child_condition,
    create_visit_request_on,
    pending_requests_on,
    request_belongs_on,
    resident_request_reviewer,
    restore_request_on,
    save_guest_pass_on,
    verified_resident_on,
)
from database.visitor_db import add_visitor, get_visitor_by_id
from gate_pass.gate_pass_window import resolve_qr_path
from gate_pass.generate_qr import generate_gate_pass
from gate_pass.scan_qr import parse_guest_qr

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STATIC_INDEX = Path(__file__).resolve().parent / "static" / "index.html"
STATIC_GUARD = Path(__file__).resolve().parent / "static" / "guard.html"

app = FastAPI(
    title="Sentinel AI Companion API",
    description="Mobile & Web Resident Portal API for Sentinel AI Smart Society Security System",
    version="1.0.0",
)

ALLOWED_ORIGINS = [
    o.strip()
    for o in os.environ.get("ALLOWED_ORIGINS", "http://localhost:8000,http://127.0.0.1:8000").split(",")
    if o.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def add_security_headers(request: Request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    # Guard portal uses browser camera for QR pass scanning
    response.headers.setdefault("Permissions-Policy", "camera=(self), microphone=(), geolocation=()")
    return response


@contextmanager
def society_scope(society_id: int):
    """Bind the ContextVar society session cleanly for the duration of an API call."""
    prev = get_current_society()
    set_current_society(int(society_id))
    try:
        yield
    finally:
        if prev is None:
            clear_current_society()
        else:
            set_current_society(prev)


# ==========================================================
# REQUEST / RESPONSE MODELS
# ==========================================================

class ResidentLoginRequest(BaseModel):
    society_id: int = Field(..., gt=0)
    society_pin: str = Field(..., min_length=4, max_length=12)
    login_id: str = Field(..., min_length=3, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


class DemoLoginRequest(BaseModel):
    society_id: int = Field(..., gt=0)


class RejectRequestBody(BaseModel):
    reason: str = Field(default="Declined via Resident Companion", max_length=250)


class PreInviteGuestBody(BaseModel):
    guest_name: str = Field(..., min_length=2, max_length=120)
    phone: str = Field(default="", max_length=20)
    purpose: str = Field(default="Pre-invited Guest", max_length=200)
    vehicle_number: str = Field(default="", max_length=30)


class ComplaintBody(BaseModel):
    category: str = Field(default="GENERAL", max_length=60)
    subject: str = Field(..., min_length=3, max_length=160)
    description: str = Field(..., min_length=5, max_length=1000)
    priority: str = Field(default="NORMAL", max_length=20)


class EmergencySosBody(BaseModel):
    emergency_type: str = Field(default="SECURITY", max_length=40)
    description: str = Field(..., min_length=5, max_length=500)
    location: str = Field(default="", max_length=160)
    priority: str = Field(default="HIGH", max_length=20)


# ==========================================================
# AUTH DEPENDENCY
# ==========================================================

def get_current_resident(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token.",
        )
    token = authorization.split(" ", 1)[1].strip()
    payload = verify_resident_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired or invalid. Please log in again.",
        )

    with society_scope(payload["sid"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="Selected society is unavailable.",
                )
            row = verified_resident_on(conn, payload["rid"])
            if not row:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Resident account is inactive or unavailable.",
                )
            return {
                "society_id": int(payload["sid"]),
                "resident_id": int(row[0]),
                "name": row[1],
                "flat_number": row[2],
                "phone": row[3],
                "email": row[4],
                "block": row[5],
            }
        finally:
            conn.close()


# ==========================================================
# PUBLIC & AUTH ROUTES
# ==========================================================

@app.get("/", response_class=HTMLResponse)
def serve_web_portal():
    if STATIC_INDEX.is_file():
        return HTMLResponse(content=STATIC_INDEX.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Sentinel AI Companion</h1><p>Web UI not found.</p>")


@app.get("/api/health")
def api_health():
    return {"status": "ok", "service": "Sentinel AI Companion API"}


@app.get("/api/logo")
def api_logo():
    logo_path = PROJECT_ROOT / "assets" / "sentinel_logo.png"
    if not logo_path.is_file():
        raise HTTPException(status_code=404, detail="Logo not found.")
    return FileResponse(str(logo_path), media_type="image/png")


@app.get("/api/societies")
def list_active_societies(q: str = ""):
    rows = find_societies(q)
    return {
        "societies": [
            {
                "id": row["id"],
                "name": row["name"],
                "society_code": row["society_code"],
            }
            for row in rows
        ]
    }


@app.post("/api/resident/login")
def resident_login(body: ResidentLoginRequest):
    pin_result = unlock_portals(body.society_id, body.society_pin)
    if pin_result.get("status") != "VERIFIED":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=pin_result.get("message") or "Invalid Society PIN.",
        )

    with society_scope(body.society_id):
        account = verify_resident_login(body.login_id.strip(), body.password)
        if not account:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid resident phone/email or password.",
            )
        society = get_society(body.society_id)
        token = create_resident_token(
            resident_id=account[0],
            society_id=body.society_id,
            flat_number=account[2],
            name=account[1],
        )
        return {
            "token": token,
            "society": {
                "id": body.society_id,
                "name": society["name"] if society else "Sentinel Society",
                "society_code": society["society_code"] if society else "",
            },
            "resident": {
                "id": account[0],
                "name": account[1],
                "flat_number": account[2],
                "phone": account[3],
                "email": account[4],
                "block": account[5],
                "role": account[6],
            },
        }


@app.post("/api/demo/resident-login")
def demo_resident_login(body: DemoLoginRequest):
    society = get_society(body.society_id)
    if not society or str(society.get("status", "")).upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active society not found.",
        )

    with society_scope(body.society_id):
        conn = get_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                f"""
                SELECT id, name, flat_number, phone, email, block
                FROM residents
                WHERE {_owner_condition('residents', 'residents')}
                ORDER BY CASE WHEN UPPER(COALESCE(status, '')) = 'ACTIVE' THEN 0 ELSE 1 END, id ASC
                LIMIT 1
                """
            )
            row = cur.fetchone()
        finally:
            conn.close()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No resident record found in this society for demo.",
        )

    token = create_resident_token(
        resident_id=row[0],
        society_id=body.society_id,
        flat_number=row[2],
        name=row[1],
    )
    return {
        "token": token,
        "demo": True,
        "society": {
            "id": body.society_id,
            "name": society["name"],
            "society_code": society["society_code"],
        },
        "resident": {
            "id": row[0],
            "name": row[1],
            "flat_number": row[2],
            "phone": row[3] or "",
            "email": row[4] or "",
            "block": row[5] or "",
            "role": "Resident",
        },
    }


# ==========================================================
# RESIDENT PROTECTED ROUTES
# ==========================================================

@app.get("/api/resident/me")
def resident_profile(resident=Depends(get_current_resident)):
    society = get_society(resident["society_id"])
    return {
        "resident": resident,
        "society": {
            "id": resident["society_id"],
            "name": society["name"] if society else "",
            "society_code": society["society_code"] if society else "",
        },
    }


@app.get("/api/resident/requests")
def get_pending_visitor_requests(resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                return {"requests": []}
            rows = pending_requests_on(conn, resident["resident_id"])
            return {
                "requests": [
                    {
                        "request_id": r[0],
                        "visitor_id": r[1],
                        "visitor_name": r[2],
                        "phone": r[3] or "",
                        "company": r[4] or "",
                        "visitor_type": r[5] or "Visitor",
                        "flat_number": r[6],
                        "request_time": str(r[7] or ""),
                        "approval_status": r[8],
                        "purpose": r[9] or "",
                        "vehicle_number": r[11] or "",
                    }
                    for r in rows
                ]
            }
        finally:
            conn.close()


@app.post("/api/resident/requests/{request_id}/approve")
def approve_visitor_request(request_id: int, resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                raise HTTPException(status_code=403, detail="Society inactive.")
            row = conn.execute(
                f"""SELECT req.id, req.visitor_id
                    FROM visitor_visit_requests req
                    WHERE req.id = ? AND {child_condition('visitor_visit_requests', 'req')}""",
                (request_id, resident["society_id"]),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Visit request not found.")
            visitor_id = int(row[1])
            req = request_belongs_on(conn, request_id, visitor_id, resident["resident_id"], require_pending=True)
            if not req:
                raise HTTPException(status_code=400, detail="Request is no longer pending or belongs to another flat.")
            visitor_name = req[5] or "Guest"
            visitor_type = str(req[6] or "Visitor")
            flat_number = req[2]
        finally:
            conn.close()

        with resident_request_reviewer(resident["resident_id"]):
            approved = approve_visitor(request_id, visitor_id, resident["name"])
            if not approved:
                raise HTTPException(status_code=400, detail="Unable to approve request.")

            pass_id = None
            qr_generated = False
            if visitor_type.strip().lower() == "guest":
                conn = get_connection()
                try:
                    begin_account_scope(conn)
                    existing = active_guest_pass_on(conn, visitor_id, request_id)
                    if existing:
                        pass_id = existing[0]
                        qr_generated = True
                    else:
                        qr_path = generate_gate_pass(visitor_name, visitor_id)
                        pass_id = save_guest_pass_on(conn, visitor_id, flat_number, request_id, qr_path)
                        conn.commit()
                        qr_generated = True
                except Exception as exc:
                    conn.rollback()
                    restore_request_on(conn, request_id, visitor_id)
                    conn.commit()
                    raise HTTPException(status_code=500, detail=f"Guest QR generation failed: {exc}")
                finally:
                    conn.close()

            try:
                log_guest_activity(
                    resident["resident_id"],
                    visitor_id,
                    "VISITOR_APPROVED",
                    f"Approved {visitor_type} {visitor_name} via Companion Portal",
                )
                create_resident_notification(
                    resident["resident_id"],
                    "VISITOR",
                    "Visitor Approved",
                    f"Approved {visitor_name} for Flat {flat_number}.",
                    visitor_id,
                )
            except Exception:
                pass

        return {
            "status": "APPROVED",
            "request_id": request_id,
            "visitor_id": visitor_id,
            "visitor_name": visitor_name,
            "guest_pass_id": pass_id,
            "qr_generated": qr_generated,
        }


@app.post("/api/resident/requests/{request_id}/reject")
def reject_visitor_request(
    request_id: int,
    body: RejectRequestBody = RejectRequestBody(),
    resident=Depends(get_current_resident),
):
    with society_scope(resident["society_id"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                raise HTTPException(status_code=403, detail="Society inactive.")
            row = conn.execute(
                f"""SELECT req.id, req.visitor_id
                    FROM visitor_visit_requests req
                    WHERE req.id = ? AND {child_condition('visitor_visit_requests', 'req')}""",
                (request_id, resident["society_id"]),
            ).fetchone()
            if not row:
                raise HTTPException(status_code=404, detail="Visit request not found.")
            visitor_id = int(row[1])
            req = request_belongs_on(conn, request_id, visitor_id, resident["resident_id"], require_pending=True)
            if not req:
                raise HTTPException(status_code=400, detail="Request is no longer pending or belongs to another flat.")
            visitor_name = req[5] or "Visitor"
        finally:
            conn.close()

        with resident_request_reviewer(resident["resident_id"]):
            rejected = reject_visitor(request_id, visitor_id, resident["name"], body.reason)
            if not rejected:
                raise HTTPException(status_code=400, detail="Unable to reject request.")
            try:
                log_guest_activity(
                    resident["resident_id"],
                    visitor_id,
                    "VISITOR_REJECTED",
                    f"Rejected {visitor_name} via Companion Portal ({body.reason})",
                )
            except Exception:
                pass
        return {"status": "REJECTED", "request_id": request_id}


@app.get("/api/resident/passes")
def list_guest_passes(resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                return {"passes": []}
            rows = conn.execute(
                f"""SELECT guest_pass_history.id, guest_pass_history.visitor_id, v.name,
                           guest_pass_history.flat_number, guest_pass_history.pass_status,
                           guest_pass_history.created_time, guest_pass_history.expiry_time,
                           guest_pass_history.qr_path
                    FROM guest_pass_history
                    JOIN visitors v ON v.id = guest_pass_history.visitor_id
                    WHERE LOWER(TRIM(guest_pass_history.flat_number)) = LOWER(TRIM(?))
                      AND {child_condition('guest_pass_history', 'guest_pass_history')}
                    ORDER BY guest_pass_history.id DESC
                    LIMIT 25""",
                (resident["flat_number"], resident["society_id"]),
            ).fetchall()
            return {
                "passes": [
                    {
                        "pass_id": r[0],
                        "visitor_id": r[1],
                        "visitor_name": r[2],
                        "flat_number": r[3],
                        "status": r[4],
                        "created_time": str(r[5] or ""),
                        "expiry_time": str(r[6] or ""),
                        "has_qr": bool(r[7] and os.path.isfile(resolve_qr_path(r[7]))),
                    }
                    for r in rows
                ]
            }
        finally:
            conn.close()


@app.get("/api/resident/passes/{pass_id}/qr")
def get_guest_pass_qr(pass_id: int, resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                raise HTTPException(status_code=403, detail="Society inactive.")
            row = conn.execute(
                f"""SELECT guest_pass_history.qr_path
                    FROM guest_pass_history
                    WHERE guest_pass_history.id = ?
                      AND LOWER(TRIM(guest_pass_history.flat_number)) = LOWER(TRIM(?))
                      AND {child_condition('guest_pass_history', 'guest_pass_history')}""",
                (pass_id, resident["flat_number"], resident["society_id"]),
            ).fetchone()
            if not row or not row[0]:
                raise HTTPException(status_code=404, detail="Guest pass QR not found.")
            full_path = resolve_qr_path(row[0])
            if not os.path.isfile(full_path):
                raise HTTPException(status_code=404, detail="QR image file missing on disk.")
            return FileResponse(full_path, media_type="image/png")
        finally:
            conn.close()


@app.get("/api/resident/notifications")
def list_resident_notifications(resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        rows = get_resident_notifications_detailed(resident["resident_id"], limit=30)
        return {
            "notifications": [
                {
                    "id": r[0],
                    "type": r[1],
                    "title": r[2],
                    "message": r[3],
                    "is_read": bool(r[4]),
                    "created_time": str(r[5] or ""),
                }
                for r in rows
            ]
        }


@app.get("/api/resident/announcements")
def list_resident_announcements(resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        try:
            rows = get_recipient_announcements("RESIDENT", resident["resident_id"], limit=25)
            return {
                "announcements": [
                    {
                        "id": r[0],
                        "title": r[1],
                        "message": r[2],
                        "category": r[3] or "General",
                        "priority": r[4] or "NORMAL",
                        "created_time": str(r[7] if len(r) > 7 else ""),
                    }
                    for r in rows
                ]
            }
        except Exception:
            return {"announcements": []}


@app.post("/api/resident/guests/invite")
def pre_invite_guest(body: PreInviteGuestBody, resident=Depends(get_current_resident)):
    guest_name = body.guest_name.strip()
    flat_number = resident["flat_number"]
    with society_scope(resident["society_id"]):
        try:
            visitor_id = add_visitor(
                name=guest_name,
                phone=body.phone.strip(),
                company="Personal Guest",
                visitor_type="Guest",
                purpose=body.purpose.strip() or "Pre-invited Guest",
                visiting_flat=flat_number,
                vehicle_number=body.vehicle_number.strip(),
                status="Registered",
            )
        except Exception as exc:
            raise HTTPException(status_code=400, detail=f"Unable to register guest: {exc}")

        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                raise HTTPException(status_code=403, detail="Society inactive.")
            request_id, _, _ = create_visit_request_on(conn, visitor_id, flat_number, body.purpose.strip())
            conn.commit()
        except Exception as exc:
            conn.rollback()
            raise HTTPException(status_code=400, detail=f"Unable to create visit request: {exc}")
        finally:
            conn.close()

        with resident_request_reviewer(resident["resident_id"]):
            approved = approve_visitor(request_id, visitor_id, resident["name"])
            if not approved:
                raise HTTPException(status_code=400, detail="Unable to approve pre-invited guest.")

            conn = get_connection()
            try:
                begin_account_scope(conn)
                qr_path = generate_gate_pass(guest_name, visitor_id)
                pass_id = save_guest_pass_on(conn, visitor_id, flat_number, request_id, qr_path)
                conn.commit()
            except Exception as exc:
                conn.rollback()
                restore_request_on(conn, request_id, visitor_id)
                conn.commit()
                raise HTTPException(status_code=500, detail=f"Guest QR generation failed: {exc}")
            finally:
                conn.close()

            try:
                log_guest_activity(
                    resident["resident_id"],
                    visitor_id,
                    "GUEST_PREINVITED",
                    f"Pre-invited Guest {guest_name} with QR Pass #{pass_id} via Companion Portal",
                )
            except Exception:
                pass

        return {
            "status": "INVITED",
            "visitor_id": visitor_id,
            "visitor_name": guest_name,
            "request_id": request_id,
            "guest_pass_id": pass_id,
            "qr_generated": True,
        }


@app.get("/api/resident/complaints")
def list_my_complaints(resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        try:
            rows = get_resident_complaints(resident["resident_id"], limit=30)
            return {
                "complaints": [
                    {
                        "id": r[0],
                        "category": r[1] if len(r) > 1 else "GENERAL",
                        "subject": r[2] if len(r) > 2 else "",
                        "description": r[3] if len(r) > 3 else "",
                        "status": r[5] if len(r) > 5 else "OPEN",
                        "created_time": str(r[6] if len(r) > 6 else ""),
                    }
                    for r in rows
                ]
            }
        except Exception:
            return {"complaints": []}


@app.post("/api/resident/complaints")
def raise_my_complaint(body: ComplaintBody, resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        try:
            complaint_id = create_complaint(
                resident_id=resident["resident_id"],
                category=body.category.strip() or "GENERAL",
                subject=body.subject.strip(),
                description=body.description.strip(),
                priority=body.priority.strip().upper() or "NORMAL",
                location=f"Flat {resident['flat_number']}",
            )
            return {"status": "CREATED", "complaint_id": complaint_id}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))


@app.post("/api/resident/sos")
def trigger_resident_sos(body: EmergencySosBody, resident=Depends(get_current_resident)):
    with society_scope(resident["society_id"]):
        try:
            sos_id = create_emergency_sos(
                reporter_type="RESIDENT",
                reporter_id=resident["resident_id"],
                reporter_name=resident["name"],
                emergency_type=body.emergency_type.strip().upper() or "SECURITY",
                description=body.description.strip(),
                location=body.location.strip() or f"Flat {resident['flat_number']}",
                priority=body.priority.strip().upper() or "HIGH",
                reporter_phone=resident.get("phone") or "",
                flat_number=resident["flat_number"],
            )
            return {"status": "DISPATCHED", "sos_id": sos_id}
        except Exception as exc:
            raise HTTPException(status_code=400, detail=str(exc))


# ==========================================================
# GUARD / GATE TABLET PORTAL MODELS & AUTH
# ==========================================================

class GuardLoginRequest(BaseModel):
    society_id: int = Field(..., gt=0)
    society_pin: str = Field(..., min_length=4, max_length=12)
    login_id: str = Field(..., min_length=2, max_length=120)
    password: str = Field(..., min_length=1, max_length=128)


class QrVerifyBody(BaseModel):
    qr_data: str = Field(..., min_length=1, max_length=120)


class QrAdmitBody(BaseModel):
    visitor_id: int = Field(..., gt=0)


def get_current_guard(authorization: Optional[str] = Header(default=None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing or invalid Bearer token.",
        )
    token = authorization.split(" ", 1)[1].strip()
    payload = verify_guard_token(token)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Guard session expired or invalid. Please log in again.",
        )
    return {
        "society_id": int(payload["sid"]),
        "staff_id": int(payload["gid"]),
        "name": payload["name"],
        "role": payload.get("role", "Security"),
    }


def _parse_qr_or_visitor_id(raw_text: str) -> Optional[int]:
    cleaned = str(raw_text or "").strip()
    parsed = parse_guest_qr(cleaned)
    if parsed is not None:
        return parsed
    if cleaned.isdigit() and int(cleaned) > 0:
        return int(cleaned)
    return None


@app.get("/guard", response_class=HTMLResponse)
def serve_guard_portal():
    if STATIC_GUARD.is_file():
        return HTMLResponse(content=STATIC_GUARD.read_text(encoding="utf-8"))
    return HTMLResponse("<h1>Sentinel AI Guard Portal</h1><p>Guard UI not found.</p>")


@app.post("/api/guard/login")
def guard_login(body: GuardLoginRequest):
    pin_result = unlock_portals(body.society_id, body.society_pin)
    if pin_result.get("status") != "VERIFIED":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=pin_result.get("message") or "Invalid Society PIN.",
        )

    with society_scope(body.society_id):
        staff = verify_security_staff_login(body.login_id.strip(), body.password)
        if not staff:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid guard username/phone or password.",
            )
        society = get_society(body.society_id)
        token = create_guard_token(
            staff_id=staff[0],
            society_id=body.society_id,
            name=staff[1],
            role=staff[6] or "Security",
        )
        return {
            "token": token,
            "society": {
                "id": body.society_id,
                "name": society["name"] if society else "Sentinel Society",
                "society_code": society["society_code"] if society else "",
            },
            "guard": {
                "staff_id": staff[0],
                "name": staff[1],
                "phone": staff[2],
                "shift": staff[3],
                "role": staff[6] or "Security",
            },
        }


@app.post("/api/demo/guard-login")
def demo_guard_login(body: DemoLoginRequest):
    society = get_society(body.society_id)
    if not society or str(society.get("status", "")).upper() != "ACTIVE":
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Active society not found.",
        )

    with society_scope(body.society_id):
        conn = get_connection()
        try:
            cur = conn.cursor()
            cur.execute(
                f"""
                SELECT id, name, phone, shift
                FROM security_staff
                WHERE {_owner_condition('security_staff', 'security_staff')}
                ORDER BY CASE WHEN UPPER(COALESCE(status, '')) = 'ACTIVE' THEN 0 ELSE 1 END, id ASC
                LIMIT 1
                """
            )
            row = cur.fetchone()
        finally:
            conn.close()

    if not row:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No security staff record found in this society for demo.",
        )

    token = create_guard_token(
        staff_id=row[0],
        society_id=body.society_id,
        name=row[1],
        role="Security",
    )
    return {
        "token": token,
        "demo": True,
        "society": {
            "id": body.society_id,
            "name": society["name"],
            "society_code": society["society_code"],
        },
        "guard": {
            "staff_id": row[0],
            "name": row[1],
            "phone": row[2] or "",
            "shift": row[3] or "Day",
            "role": "Security",
        },
    }


@app.get("/api/guard/me")
def guard_profile(guard=Depends(get_current_guard)):
    society = get_society(guard["society_id"])
    return {
        "guard": guard,
        "society": {
            "id": guard["society_id"],
            "name": society["name"] if society else "",
            "society_code": society["society_code"] if society else "",
        },
    }


@app.post("/api/guard/qr/verify")
def guard_verify_qr(body: QrVerifyBody, guard=Depends(get_current_guard)):
    visitor_id = _parse_qr_or_visitor_id(body.qr_data)
    if visitor_id is None:
        raise HTTPException(status_code=400, detail="Invalid QR format. Expected GUEST|<id> or positive Visitor ID.")

    with society_scope(guard["society_id"]):
        visitor = get_visitor_by_id(visitor_id)
        if visitor is None:
            raise HTTPException(status_code=404, detail=f"Visitor #{visitor_id} not found in this society.")

        blocked, reason = is_blacklisted(visitor_id)
        conn = get_connection()
        try:
            begin_account_scope(conn)
            pass_row = latest_pass_on(conn, visitor_id)
        finally:
            conn.close()

        pass_status = pass_row[1] if pass_row else "NO_PASS"
        is_expired = bool(pass_row[6]) if pass_row else False
        if is_expired and str(pass_status).upper() == "ACTIVE":
            pass_status = "EXPIRED"

        try:
            log_qr_scan(
                staff_id=guard["staff_id"],
                staff_name=guard["name"],
                visitor_id=visitor_id,
                details=f"Mobile Guard verified QR for {visitor[1]}",
                gate="Mobile Guard",
                result="BLOCKED" if blocked else "VERIFIED",
            )
        except Exception:
            pass

        return {
            "visitor_id": visitor[0],
            "name": visitor[1],
            "phone": visitor[2] or "",
            "visitor_type": visitor[4] or "Visitor",
            "visiting_flat": visitor[7] or "-",
            "approval_status": visitor[12] or "PENDING",
            "blacklisted": bool(blocked),
            "blacklist_reason": reason or "",
            "pass_id": pass_row[0] if pass_row else None,
            "pass_status": pass_status,
            "can_admit": (not blocked) and str(visitor[12] or "").upper() == "APPROVED",
        }


@app.post("/api/guard/qr/admit")
def guard_admit_visitor(body: QrAdmitBody, guard=Depends(get_current_guard)):
    with society_scope(guard["society_id"]):
        visitor = get_visitor_by_id(body.visitor_id)
        if visitor is None:
            raise HTTPException(status_code=404, detail="Visitor not found in this society.")

        status_code, detail = allow_visitor_entry(visitor)
        if status_code not in ("ALLOWED", "SUCCESS", "ENTERED"):
            raise HTTPException(status_code=400, detail=detail or f"Entry denied ({status_code}).")

        return {"status": "ADMITTED", "visitor_id": body.visitor_id, "detail": detail}


@app.get("/api/guard/sos")
def guard_active_sos(guard=Depends(get_current_guard)):
    with society_scope(guard["society_id"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                return {"sos": []}
            rows = conn.execute(
                f"""SELECT id, reporter_type, reporter_name, emergency_type,
                           description, location, priority, status, created_time
                    FROM emergency_sos_requests
                    WHERE {report_condition(conn, 'emergency_sos_requests')}
                      AND UPPER(COALESCE(status, '')) NOT IN ('RESOLVED', 'CLOSED', 'CANCELLED')
                    ORDER BY id DESC LIMIT 20"""
            ).fetchall()
            return {
                "sos": [
                    {
                        "id": r[0],
                        "reporter_type": r[1],
                        "reporter_name": r[2],
                        "emergency_type": r[3],
                        "description": r[4],
                        "location": r[5],
                        "priority": r[6],
                        "status": r[7],
                        "created_time": str(r[8] or ""),
                    }
                    for r in rows
                ]
            }
        except Exception:
            return {"sos": []}
        finally:
            conn.close()


@app.get("/api/guard/logs")
def guard_recent_logs(guard=Depends(get_current_guard)):
    with society_scope(guard["society_id"]):
        conn = get_connection()
        try:
            if begin_account_scope(conn) is None:
                return {"logs": []}
            rows = conn.execute(
                f"""SELECT vl.id, v.name, v.visitor_type, vl.flat_number, vl.status, vl.entry_time, vl.exit_time
                    FROM visit_logs vl
                    JOIN visitors v ON v.id = vl.visitor_id
                    WHERE {report_condition(conn, 'visit_logs')}
                    ORDER BY vl.id DESC LIMIT 20"""
            ).fetchall()
            return {
                "logs": [
                    {
                        "id": r[0],
                        "visitor_name": r[1],
                        "visitor_type": r[2] or "Visitor",
                        "flat_number": r[3] or "-",
                        "status": r[4],
                        "entry_time": str(r[5] or ""),
                        "exit_time": str(r[6] or ""),
                    }
                    for r in rows
                ]
            }
        except Exception:
            return {"logs": []}
        finally:
            conn.close()


class QrFrameDecodeBody(BaseModel):
    image_base64: str = Field(..., min_length=20)


def decode_qr_image_bytes(raw_bytes: bytes) -> Optional[str]:
    """Decode a QR payload from raw PNG/JPEG bytes using OpenCV QRCodeDetector."""
    if not raw_bytes:
        return None
    arr = np.frombuffer(raw_bytes, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None or getattr(img, "size", 0) == 0:
        return None
    detector = cv2.QRCodeDetector()
    data, _bbox, _straight = detector.detectAndDecode(img)
    cleaned = str(data or "").strip()
    return cleaned or None


@app.post("/api/guard/qr/decode-frame")
def guard_decode_qr_frame(body: QrFrameDecodeBody, guard=Depends(get_current_guard)):
    payload_str = body.image_base64.strip()
    if "," in payload_str and payload_str.startswith("data:"):
        payload_str = payload_str.split(",", 1)[1]
    try:
        raw_bytes = base64.b64decode(payload_str, validate=True)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid base64 image payload.")

    decoded = decode_qr_image_bytes(raw_bytes)
    if not decoded:
        return {"detected": False, "qr_data": None}
    return {"detected": True, "qr_data": decoded}
