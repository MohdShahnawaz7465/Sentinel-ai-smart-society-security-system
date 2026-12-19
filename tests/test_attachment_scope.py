"""Society-owned attachment storage regression tests on disposable databases."""
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import test_staff_work_scope as fixture
from database import attachment_scope as attachments
from database import society_session as session


class AttachmentScopeTests(unittest.TestCase):
    connect = fixture.StaffWorkScopeTests.connect
    sql = fixture.StaffWorkScopeTests.sql
    map = fixture.StaffWorkScopeTests.map
    reject_mapping = fixture.StaffWorkScopeTests.reject_mapping

    def create(self, **kwargs):
        return fixture.StaffWorkScopeTests.create(self, **kwargs)

    def setUp(self):
        fixture.StaffWorkScopeTests.setUp(self)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project_root = Path(temp.name) / "project"
        self.project_root.mkdir()

        project_patcher = patch.object(attachments, "PROJECT_ROOT", self.project_root)
        project_patcher.start()
        self.addCleanup(project_patcher.stop)
        connection_patcher = patch.object(attachments, "get_connection", self.connect)
        connection_patcher.start()
        self.addCleanup(connection_patcher.stop)
        session.set_current_society(self.a)

    def source_file(self, name="source.jpg", data=b"image bytes"):
        path = self.project_root / name
        path.write_bytes(data)
        return path

    def test_new_file_is_written_and_resolved_only_for_selected_society(self):
        source = self.source_file()
        saved = attachments.store_society_attachment(
            source,
            "complaint_attachment",
            prefix="resident-1",
            allowed_extensions=(".jpg", ".png"),
            max_bytes=1024,
        )
        path = Path(saved.replace("\\", "/"))
        self.assertEqual(path.parts[:2], ("complaint_attachments", f"society_{self.a}"))
        resolved = attachments.resolve_society_attachment(saved, "complaint_attachment")
        self.assertTrue(resolved.is_file())
        self.assertEqual(resolved.read_bytes(), b"image bytes")

        session.set_current_society(self.b)
        with self.assertRaises(PermissionError):
            attachments.resolve_society_attachment(saved, "complaint_attachment")

    def test_shared_legacy_file_is_hidden_when_multiple_societies_exist(self):
        root = self.project_root / "complaint_attachments"
        root.mkdir(parents=True)
        old_file = root / "legacy_complaint.jpg"
        old_file.write_bytes(b"legacy")
        with self.assertRaises(PermissionError):
            attachments.resolve_society_attachment(old_file, "complaint_attachment")

    def test_shared_legacy_file_is_allowed_for_the_sole_legacy_society_only(self):
        self.sql("DELETE FROM sentinel_society_records WHERE society_id=?", (self.b,))
        self.sql("DELETE FROM sentinel_society_managers WHERE society_id=?", (self.b,))
        self.sql("DELETE FROM sentinel_societies WHERE id=?", (self.b,))
        root = self.project_root / "complaint_attachments"
        root.mkdir(parents=True)
        old_file = root / "historic.jpg"
        old_file.write_bytes(b"legacy")
        self.assertEqual(
            attachments.resolve_society_attachment(old_file, "complaint_attachment"),
            old_file.resolve(),
        )

    def test_missing_context_and_inactive_society_are_denied(self):
        session.clear_current_society()
        with self.assertRaises(PermissionError):
            attachments.store_society_attachment(self.source_file(), "complaint_attachment")

        session.set_current_society(self.a)
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?", (self.a,))
        with self.assertRaises(PermissionError):
            attachments.store_society_attachment(self.source_file(), "complaint_attachment")

    def test_unsupported_type_and_oversize_are_rejected(self):
        txt = self.source_file("source.txt", b"text")
        with self.assertRaisesRegex(ValueError, "file types"):
            attachments.store_society_attachment(
                txt, "complaint_attachment", allowed_extensions=(".jpg",), max_bytes=1024
            )
        large = self.source_file("large.jpg", b"x" * 100)
        with self.assertRaisesRegex(ValueError, "size"):
            attachments.store_society_attachment(
                large, "complaint_attachment", allowed_extensions=(".jpg",), max_bytes=10
            )

    def test_path_traversal_and_unapproved_category_are_rejected(self):
        with self.assertRaises(PermissionError):
            attachments.resolve_society_attachment("../society.db", "complaint_attachment", require_exists=False)
        with self.assertRaises(ValueError):
            attachments.store_society_attachment(self.source_file(), "../../society.db")

    def test_symlinked_society_directory_cannot_escape_storage(self):
        source = self.source_file()
        root = self.project_root / "complaint_attachments"
        root.mkdir(parents=True)
        external = self.project_root / "outside"
        external.mkdir()
        folder = root / f"society_{self.a}"
        try:
            folder.symlink_to(external, target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest("Symbolic links are not available in this environment.")
        with self.assertRaises(PermissionError):
            attachments.store_society_attachment(source, "complaint_attachment")


if __name__ == "__main__":
    unittest.main()
