"""Unit tests for Sentinel AI Companion API auth/routes and SFace deep face engine."""

from __future__ import annotations

import unittest
import numpy as np
from fastapi import HTTPException

from api.auth import (
    create_guard_token,
    create_resident_token,
    verify_guard_token,
    verify_resident_token,
)
from api.server import (
    _parse_qr_or_visitor_id,
    api_health,
    decode_qr_image_bytes,
    get_current_guard,
    get_current_resident,
    list_active_societies,
    serve_guard_portal,
    serve_web_portal,
)
from database.cloud_backend import (
    get_cloud_config,
    migrate_sqlite_to_postgres,
    translate_sqlite_ddl_to_postgres,
)
from security.sface_engine import (
    create_sface_recognizer,
    create_yunet_detector,
    extract_sface_feature,
    match_sface_embedding,
    sface_available,
)


class CompanionAuthAndApiTests(unittest.TestCase):
    def test_token_roundtrip_and_tamper_rejection(self):
        token = create_resident_token(
            resident_id=12,
            society_id=1,
            flat_number="A-101",
            name="Aarav Mehta",
        )
        payload = verify_resident_token(token)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["rid"], 12)
        self.assertEqual(payload["sid"], 1)
        self.assertEqual(payload["flat"], "A-101")

        # Tampered token must fail verification
        tampered = token[:-4] + "XXXX"
        self.assertIsNone(verify_resident_token(tampered))

    def test_expired_token_rejected(self):
        expired = create_resident_token(
            resident_id=5,
            society_id=1,
            flat_number="B-202",
            name="Test",
            ttl_seconds=-10,
        )
        self.assertIsNone(verify_resident_token(expired))

    def test_missing_bearer_raises_401(self):
        with self.assertRaises(HTTPException) as ctx:
            get_current_resident(authorization=None)
        self.assertEqual(ctx.exception.status_code, 401)

    def test_public_endpoints_and_web_portal(self):
        self.assertEqual(api_health()["status"], "ok")
        self.assertIn("societies", list_active_societies())
        html_resp = serve_web_portal()
        self.assertEqual(html_resp.status_code, 200)
        self.assertIn(b"Sentinel AI", html_resp.body)
        self.assertIn(b"Pre-Invite Guest", html_resp.body)
        self.assertIn(b"Emergency SOS", html_resp.body)

    def test_guard_token_and_portal_and_qr_parser(self):
        gtok = create_guard_token(staff_id=7, society_id=1, name="Guard One")
        self.assertIsNone(verify_resident_token(gtok))
        payload = verify_guard_token(gtok)
        self.assertIsNotNone(payload)
        self.assertEqual(payload["gid"], 7)
        self.assertEqual(payload["scope"], "guard")

        # Resident token must not pass guard verification and carries resident scope
        rtok = create_resident_token(resident_id=7, society_id=1, flat_number="A-1", name="Res")
        self.assertEqual(verify_resident_token(rtok)["scope"], "resident")
        self.assertIsNone(verify_guard_token(rtok))

        with self.assertRaises(HTTPException) as ctx:
            get_current_guard(authorization=None)
        self.assertEqual(ctx.exception.status_code, 401)

        guard_html = serve_guard_portal()
        self.assertEqual(guard_html.status_code, 200)
        self.assertIn(b"Security Gate Portal", guard_html.body)

        self.assertEqual(_parse_qr_or_visitor_id("GUEST|47"), 47)
        self.assertEqual(_parse_qr_or_visitor_id("47"), 47)
        self.assertIsNone(_parse_qr_or_visitor_id("INVALID|0"))

    def test_qr_frame_decode_and_cloud_migration_dry_run(self):
        import io
        import sqlite3
        import tempfile
        import qrcode

        # 1. Generate a real QR PNG in memory and verify OpenCV decode_qr_image_bytes
        buf = io.BytesIO()
        qrcode.make("GUEST|88").save(buf, format="PNG")
        self.assertEqual(decode_qr_image_bytes(buf.getvalue()), "GUEST|88")

        # 2. Verify cloud config defaults & SQLite -> PostgreSQL DDL + dry-run migration
        cfg = get_cloud_config()
        self.assertEqual(cfg.db_backend, "sqlite")
        self.assertEqual(cfg.storage_backend, "local")

        with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
            tmp_path = tmp.name
        conn = sqlite3.connect(tmp_path)
        try:
            conn.execute("CREATE TABLE residents (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT NOT NULL, balance REAL)")
            conn.execute("INSERT INTO residents (name, balance) VALUES ('Test', 12.5)")
            conn.commit()
            ddl = translate_sqlite_ddl_to_postgres("residents", conn)
            self.assertIn("BIGSERIAL PRIMARY KEY", ddl)
            self.assertIn("DOUBLE PRECISION", ddl)
        finally:
            conn.close()

        plan = migrate_sqlite_to_postgres(tmp_path, dry_run=True)
        self.assertEqual(plan["mode"], "dry_run")
        self.assertEqual(plan["tables"], 1)
        self.assertEqual(plan["total_rows"], 1)


class SFaceEngineTests(unittest.TestCase):
    @unittest.skipUnless(sface_available(), "SFace ONNX weights not present in workspace")
    def test_sface_models_loaded_and_embedding_normalized(self):
        self.assertTrue(sface_available())
        detector = create_yunet_detector()
        recognizer = create_sface_recognizer()
        blank = np.zeros((112, 112, 3), dtype=np.uint8)
        vec = extract_sface_feature(recognizer, detector, blank)
        self.assertIsNotNone(vec)
        self.assertEqual(vec.shape, (128,))
        self.assertAlmostEqual(float(np.linalg.norm(vec)), 1.0, places=4)

    def test_cosine_matching_accepts_close_and_rejects_unknown(self):
        v1 = np.zeros(128, dtype=np.float32)
        v1[0] = 1.0
        v2 = np.zeros(128, dtype=np.float32)
        v2[1] = 1.0

        gallery = np.stack([v1, v2], axis=0)
        label_ids = np.array([10, 20], dtype=np.int32)

        # Exact match -> label 10
        matched, score = match_sface_embedding(v1, gallery, label_ids)
        self.assertEqual(matched, 10)
        self.assertGreater(score, 0.99)

        # Orthogonal unknown -> None
        unknown = np.zeros(128, dtype=np.float32)
        unknown[2] = 1.0
        matched_u, score_u = match_sface_embedding(unknown, gallery, label_ids)
        self.assertIsNone(matched_u)
        self.assertLess(score_u, 0.1)


if __name__ == "__main__":
    unittest.main()
