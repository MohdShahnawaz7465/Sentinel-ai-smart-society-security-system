"""Resident/family isolation tests: temporary DB only, no live UI/camera."""
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch
from database import society_db as registry
from database import society_session as session

ROOT=Path(__file__).resolve().parents[1]


def load_helper(filename):
    stub=types.ModuleType('database.create_database')
    stub.get_connection=lambda: (_ for _ in ()).throw(AssertionError('Live DB blocked'))
    spec=importlib.util.spec_from_file_location('isolated_'+filename[:-3],ROOT/'database'/filename)
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'database.create_database':stub}): spec.loader.exec_module(module)
    return module


residents=load_helper('resident_db.py')
family=load_helper('family_member_db.py')


class ResidentFamilyScopeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'society.db'
        self.addCleanup(session.clear_current_society)
        for module in (residents,family):
            p=patch.object(module,'get_connection',self.connect)
            p.start();self.addCleanup(p.stop)
        with closing(self.connect()) as conn,conn:
            conn.executescript('''
                CREATE TABLE society_admins(id INTEGER PRIMARY KEY,role TEXT);
                CREATE TABLE residents(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT NOT NULL,
                    flat_number TEXT NOT NULL,phone TEXT,email TEXT,block TEXT,vehicle_number TEXT,
                    emergency_contact TEXT,family_members INTEGER DEFAULT 0,photo TEXT,face_folder TEXT,status TEXT);
                CREATE TABLE family_members(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    resident_id INTEGER NOT NULL REFERENCES residents(id) ON DELETE CASCADE,
                    name TEXT,relation TEXT,phone TEXT,age INTEGER,gender TEXT,photo TEXT,face_folder TEXT,status TEXT);
                CREATE TABLE face_registry(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    person_name TEXT,person_type TEXT,person_id INTEGER,dataset_path TEXT,UNIQUE(person_type,person_id));
                CREATE TABLE face_logs(id INTEGER PRIMARY KEY,person_type TEXT,person_id INTEGER,status TEXT);
                INSERT INTO residents VALUES(1,'Resident A','101','123','a@mail','A','','',0,'','','Active');
            ''')
        self.a=registry.initialize_societies(self.path,'A',self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b=self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        session.set_current_society(self.b)
        self.rb=self.add('Resident B')
        self.fb=family.add_family_member(self.rb,'Family B')
        session.set_current_society(self.a)
        self.fa=family.add_family_member(1,'Family A')

    def connect(self):
        conn=sqlite3.connect(self.path,timeout=30)
        conn.execute('PRAGMA foreign_keys=ON')
        return conn

    def sql(self,query,parameters=()):
        with closing(self.connect()) as conn,conn:
            return conn.execute(query,parameters).fetchall()

    def add(self,name,flat='101',phone='123',email='a@mail'):
        return residents.add_resident(name,'Block',flat,phone,email,'','',0,'','',status='Active')

    def test_same_flat_phone_email_allowed_across_societies(self):
        self.assertEqual([row[1] for row in residents.get_all_residents()],['Resident A'])
        session.set_current_society(self.b)
        self.assertEqual([row[1] for row in residents.get_all_residents()],['Resident B'])

    def test_duplicates_still_rejected_within_society(self):
        with self.assertRaises(ValueError):self.add('Duplicate A')

    def test_search_scopes_every_or_branch(self):
        for keyword in ('Resident','101','123','a@mail'):
            self.assertEqual([row[1] for row in residents.search_resident(keyword)],['Resident A'])

    def test_resident_counts_scoped(self):
        self.assertEqual(residents.resident_count(),1)
        self.assertEqual(residents.active_resident_count(),1)
        residents.update_resident_status(1,'Inactive')
        self.assertEqual(residents.active_resident_count(),0)

    def test_foreign_resident_read_and_mutations_rejected(self):
        self.assertIsNone(residents.get_resident_by_id(self.rb))
        self.assertEqual(residents.update_resident_status(self.rb,'Inactive'),0)
        self.assertEqual(residents.update_resident_face_folder(self.rb,'wrong-folder'),0)
        self.assertEqual(residents.delete_resident(self.rb),0)
        self.assertEqual(self.sql('SELECT name,status FROM residents WHERE id=?',(self.rb,)),[('Resident B','Active')])

    def test_family_reads_and_counts_scoped(self):
        self.assertEqual(len(family.get_family_members(1)),1)
        self.assertEqual(family.get_family_members(self.rb),[])
        self.assertEqual(family.family_member_count(self.rb),0)
        self.assertIsNone(family.get_family_member_by_id(self.fb))

    def test_optional_parent_parameter_still_enforced(self):
        self.assertIsNone(family.get_family_member_by_id(self.fa,self.rb))
        self.assertEqual(family.update_family_member(self.fa,'Wrong',resident_id=self.rb),0)
        self.assertEqual(family.delete_family_member(self.fa,self.rb),0)

    def test_family_registration_cannot_target_foreign_parent(self):
        with self.assertRaises(ValueError):family.add_family_member(self.rb,'Unauthorized')

    def test_foreign_family_update_face_and_delete_rejected(self):
        self.assertEqual(family.update_family_member(self.fb,'Wrong'),0)
        self.assertEqual(family.update_family_member_face_folder(self.fb,'wrong'),0)
        self.assertEqual(family.delete_family_member(self.fb),0)
        self.assertEqual(self.sql('SELECT name FROM family_members WHERE id=?',(self.fb,)),[('Family B',)])

    def test_family_owner_and_counter_saved_together(self):
        self.assertEqual(registry.get_record_society('family_members',self.fa,self.path),self.a)
        self.assertEqual(self.sql('SELECT family_members FROM residents WHERE id=1'),[(1,)])
        family.update_family_member(self.fa,'Updated',status='Inactive')
        self.assertEqual(self.sql('SELECT family_members FROM residents WHERE id=1'),[(0,)])

    def test_missing_ownership_is_hidden(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='family_members' AND record_key=?",(str(self.fa),))
        self.assertIsNone(family.get_family_member_by_id(self.fa))
        self.assertEqual(family.get_family_members(1),[])
        with self.assertRaises(ValueError):family.add_family_member(1,'Cannot mix')

    def test_no_context_empty_reads_and_blocked_registration(self):
        session.clear_current_society()
        self.assertEqual(residents.get_all_residents(),[])
        self.assertEqual(residents.search_resident('101'),[])
        self.assertEqual(residents.resident_count(),0)
        self.assertIsNone(residents.get_resident_by_id(1))
        self.assertEqual(family.get_family_members(1),[])
        with self.assertRaises(ValueError):self.add('Denied','102','456','new@mail')
        with self.assertRaises(ValueError):family.add_family_member(1,'Denied')

    def test_inactive_society_cannot_mutate(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(residents.update_resident_status(1,'Inactive'),0)
        self.assertEqual(family.delete_family_member(self.fa),0)

    def test_mapping_failure_rolls_back_new_resident_and_family(self):
        self.sql("""CREATE TRIGGER refuse_owner BEFORE INSERT ON sentinel_society_records
                    BEGIN SELECT RAISE(ABORT,'simulated failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):self.add('New','102','456','new@mail')
        with self.assertRaises(sqlite3.IntegrityError):family.add_family_member(1,'New')
        self.assertEqual(residents.resident_count(),1)
        self.assertEqual(family.family_member_count(1),1)

    def test_inside_household_still_blocks_resident_delete(self):
        self.sql("INSERT INTO face_logs VALUES(1,'Family Member',?,'IN')",(self.fa,))
        with self.assertRaises(ValueError):residents.delete_resident(1)
        self.assertIsNotNone(residents.get_resident_by_id(1))

    def test_resident_delete_cascades_maps_preserves_history(self):
        self.sql("INSERT INTO face_logs VALUES(1,'Resident',1,'OUT')")
        self.assertEqual(residents.delete_resident(1),1)
        self.assertIsNone(registry.get_record_society('residents',1,self.path))
        self.assertIsNone(registry.get_record_society('family_members',self.fa,self.path))
        self.assertEqual(self.sql('SELECT * FROM face_logs'),[(1,'Resident',1,'OUT')])
        self.assertEqual(self.sql('PRAGMA foreign_key_check'),[])

    def test_family_delete_removes_owner_and_syncs_counter(self):
        self.assertEqual(family.delete_family_member(self.fa),1)
        self.assertIsNone(registry.get_record_society('family_members',self.fa,self.path))
        self.assertEqual(self.sql('SELECT family_members FROM residents WHERE id=1'),[(0,)])

    def test_face_label_updates_and_tuple_column_order_preserved(self):
        before=self.sql('PRAGMA table_info(residents)')
        self.assertEqual(residents.update_resident_face_folder(1,'dataset/Resident_1'),1)
        self.assertEqual(self.sql("SELECT person_name,dataset_path FROM face_registry WHERE person_type='Resident' AND person_id=1"),[('Resident A','dataset/Resident_1')])
        self.assertEqual(residents.update_resident(1,'Updated A','A','101','123','a@mail','','',1,'','dataset/Resident_1','Active'),1)
        self.assertEqual(self.sql('PRAGMA table_info(residents)'),before)
        self.assertEqual(self.sql("SELECT person_name FROM face_registry WHERE person_id=1 AND person_type='Resident'"),[('Updated A',)])

    def test_foreign_owned_cascade_child_blocks_resident_delete(self):
        self.sql('CREATE TABLE household_links(id INTEGER PRIMARY KEY,resident_id INTEGER REFERENCES residents(id) ON DELETE CASCADE)')
        self.sql('INSERT INTO household_links VALUES(1,1)')
        self.sql('INSERT INTO sentinel_society_records VALUES(?,?,?)',('household_links','1',self.b))
        with self.assertRaises(ValueError):residents.delete_resident(1)
        self.assertEqual(self.sql('SELECT * FROM household_links'),[(1,1)])

    def test_family_face_label_sync_preserved(self):
        self.sql("INSERT INTO face_registry(person_name,person_type,person_id,dataset_path) VALUES('Family A','Family Member',?,'folder')",(self.fa,))
        self.assertEqual(family.update_family_member(self.fa,'Renamed family'),1)
        self.assertEqual(self.sql("SELECT person_name FROM face_registry WHERE person_type='Family Member' AND person_id=?",(self.fa,)),[('Renamed family',)])


if __name__ == '__main__':unittest.main()
