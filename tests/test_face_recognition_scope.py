"""Tests for society-isolated face recognition datasets, models and normalization."""

import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from database import face_recognition_scope as scope
from database import face_registry_db as registry_db
from database import society_session as session


class FaceRecognitionScopeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp_dir.cleanup)
        self.root = Path(self.temp_dir.name)
        (self.root / "dataset").mkdir(parents=True)
        (self.root / "trainer1").mkdir(parents=True)
        (self.root / "labels.json").touch()
        (self.root / "trainer1" / "trainer.yml").touch()

        self.db_path = self.root / "test.db"
        self.conn = sqlite3.connect(self.db_path)
        self.addCleanup(self.conn.close)

        # Setup schema
        self.conn.executescript("""
            CREATE TABLE sentinel_societies(
                id INTEGER PRIMARY KEY,
                name TEXT,
                status TEXT DEFAULT 'ACTIVE',
                is_legacy INTEGER DEFAULT 0
            );
            CREATE TABLE sentinel_society_records(
                table_name TEXT,
                record_key TEXT,
                society_id INTEGER,
                PRIMARY KEY (table_name, record_key)
            );
            CREATE TABLE residents(id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE visitors(id INTEGER PRIMARY KEY, name TEXT);
            CREATE TABLE face_registry(
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                person_name TEXT NOT NULL,
                person_type TEXT NOT NULL,
                person_id INTEGER NOT NULL,
                dataset_path TEXT NOT NULL,
                UNIQUE(person_type, person_id)
            );
            INSERT INTO sentinel_societies(id, name, status, is_legacy) VALUES (1, 'Legacy Society', 'ACTIVE', 1);
            INSERT INTO sentinel_societies(id, name, status, is_legacy) VALUES (2, 'New Society', 'ACTIVE', 0);
        """)
        self.conn.commit()

        # Patch project root and connection helpers
        self.root_patch = patch.object(scope, "PROJECT_ROOT", self.root)
        self.root_patch.start()
        self.addCleanup(self.root_patch.stop)

        connect_fn = lambda: sqlite3.connect(self.db_path)
        self.db_patch1 = patch.object(registry_db, "get_connection", connect_fn)
        self.db_patch1.start()
        self.addCleanup(self.db_patch1.stop)

        self.db_patch2 = patch("database.create_database.get_connection", connect_fn)
        self.db_patch2.start()
        self.addCleanup(self.db_patch2.stop)

        session.clear_current_society()

    def test_legacy_society_fallback_paths(self):
        session.set_current_society(1)
        dataset_dir = scope.get_society_dataset_dir(1)
        self.assertEqual(dataset_dir, self.root / "dataset")

        trainer_dir = scope.get_society_trainer_dir(1)
        self.assertEqual(trainer_dir, self.root / "trainer1")

        model_path = scope.get_society_model_path(1)
        self.assertEqual(model_path, self.root / "trainer1" / "trainer.yml")

        labels_path = scope.get_society_labels_path(1)
        self.assertEqual(labels_path, self.root / "labels.json")

    def test_new_society_isolated_paths(self):
        session.set_current_society(2)
        dataset_dir = scope.get_society_dataset_dir(2)
        self.assertEqual(dataset_dir, self.root / "dataset" / "society_2")
        self.assertTrue(dataset_dir.is_dir())

        trainer_dir = scope.get_society_trainer_dir(2)
        self.assertEqual(trainer_dir, self.root / "trainer1" / "society_2")
        self.assertTrue(trainer_dir.is_dir())

        model_path = scope.get_society_model_path(2)
        self.assertEqual(model_path, trainer_dir / "trainer.yml")

        labels_path = scope.get_society_labels_path(2)
        self.assertEqual(labels_path, trainer_dir / "labels.json")

    def test_person_in_society_isolation(self):
        # Resident 1 belongs to Society 1
        self.conn.execute("INSERT INTO residents(id, name) VALUES (1, 'Alice')")
        self.conn.execute("INSERT INTO sentinel_society_records VALUES ('residents', '1', 1)")

        # Resident 2 belongs to Society 2
        self.conn.execute("INSERT INTO residents(id, name) VALUES (2, 'Bob')")
        self.conn.execute("INSERT INTO sentinel_society_records VALUES ('residents', '2', 2)")
        self.conn.commit()

        # Validate Alice belongs only to Society 1
        self.assertTrue(scope.is_person_in_society(self.conn, "Resident", 1, 1))
        self.assertFalse(scope.is_person_in_society(self.conn, "Resident", 1, 2))

        # Validate Bob belongs only to Society 2
        self.assertFalse(scope.is_person_in_society(self.conn, "Resident", 2, 1))
        self.assertTrue(scope.is_person_in_society(self.conn, "Resident", 2, 2))

    def test_face_registry_ownership_mapping(self):
        session.set_current_society(2)
        reg_id = registry_db.save_face_registry(
            person_name="Bob",
            person_type="Resident",
            person_id=2,
            dataset_path="dataset/society_2/Resident_2",
            society_id=2,
        )
        self.assertIsNotNone(reg_id)

        # Check sentinel_society_records
        row = self.conn.execute(
            "SELECT society_id FROM sentinel_society_records WHERE table_name = 'face_registry' AND record_key = ?",
            (str(reg_id),)
        ).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], 2)

        # Deletion cleans up both tables atomically
        registry_db.delete_face_registry("Resident", 2)
        reg_row = self.conn.execute("SELECT 1 FROM face_registry WHERE id = ?", (reg_id,)).fetchone()
        self.assertIsNone(reg_row)
        own_row = self.conn.execute(
            "SELECT 1 FROM sentinel_society_records WHERE table_name = 'face_registry' AND record_key = ?",
            (str(reg_id),)
        ).fetchone()
        self.assertIsNone(own_row)


if __name__ == "__main__":
    unittest.main()
