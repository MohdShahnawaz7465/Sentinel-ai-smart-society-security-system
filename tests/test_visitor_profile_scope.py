"""Visitor profiles and counts: isolated temporary SQLite integration checks."""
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
stub=types.ModuleType('database.create_database')
stub.get_connection=lambda: (_ for _ in ()).throw(AssertionError('Live DB blocked'))
spec=importlib.util.spec_from_file_location('isolated_visitor_profiles',ROOT/'database/visitor_db.py')
visitors=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'database.create_database':stub}):spec.loader.exec_module(visitors)


class VisitorProfileScopeTests(unittest.TestCase):
    def setUp(self):
        temp=tempfile.TemporaryDirectory();self.addCleanup(temp.cleanup)
        self.path=Path(temp.name)/'society.db';self.addCleanup(session.clear_current_society)
        replacement=patch.object(visitors,'get_connection',self.connect)
        replacement.start();self.addCleanup(replacement.stop)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE visitors(id INTEGER PRIMARY KEY AUTOINCREMENT,name TEXT,phone TEXT,
                    company TEXT,visitor_type TEXT,image_path TEXT,purpose TEXT,visiting_flat TEXT,
                    vehicle_number TEXT,id_proof TEXT,face_folder TEXT,status TEXT,
                    approval_status TEXT DEFAULT 'PENDING',approved_by TEXT,approval_time TEXT,
                    email TEXT,created_time TEXT DEFAULT CURRENT_TIMESTAMP);
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,status TEXT);
                INSERT INTO residents VALUES(1,'A','Active');
                CREATE TABLE face_registry(id INTEGER PRIMARY KEY,person_type TEXT,person_id INTEGER);
                CREATE TABLE face_logs(id INTEGER PRIMARY KEY,entry_time TEXT,exit_time TEXT);
                CREATE TABLE visit_logs(id INTEGER PRIMARY KEY,visitor_id INTEGER REFERENCES visitors(id),
                    flat_number TEXT,entry_time TEXT,exit_time TEXT,status TEXT,entry_gate TEXT,exit_gate TEXT);
                CREATE TABLE blacklist(id INTEGER PRIMARY KEY,visitor_id INTEGER,reason TEXT,status TEXT);
            ''')
        self.a=registry.initialize_societies(self.path,'A',self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b=self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        session.set_current_society(self.b);self.vb=self.add('Visitor B')
        self.sql("INSERT INTO residents VALUES(2,'B','Active')")
        self.sql("INSERT INTO sentinel_society_records VALUES('residents','2',?)",(self.b,))
        session.set_current_society(self.a);self.va=self.add('Visitor A')

    def connect(self):
        conn=sqlite3.connect(self.path,timeout=30);conn.execute('PRAGMA foreign_keys=ON');return conn
    def sql(self,q,args=()):
        with closing(self.connect()) as conn,conn:return conn.execute(q,args).fetchall()
    def add(self,name,phone='123',id_proof='ID-1',status='Registered'):
        return visitors.add_visitor(name,phone=phone,company='Company',visiting_flat='101',purpose='Delivery',vehicle_number='CAR',id_proof=id_proof,status=status,email='same@mail')
    def update(self,key,name='Updated',phone='123',id_proof='ID-1'):
        return visitors.update_visitor(key,name,phone=phone,visiting_flat='101',id_proof=id_proof)

    def test_registration_and_owner_commit_together(self):
        self.assertEqual(registry.get_record_society('visitors',self.va,self.path),self.a)
        self.assertEqual(registry.get_record_society('visitors',self.vb,self.path),self.b)
    def test_same_contact_and_flat_available_in_both_societies(self):
        self.assertEqual(visitors.find_duplicate_visitor(phone='123')[0],self.va)
        session.set_current_society(self.b)
        self.assertEqual(visitors.find_duplicate_visitor(id_proof='id-1')[0],self.vb)
    def test_list_and_qr_return_original_tuple(self):
        rows=visitors.get_all_visitors();self.assertEqual([r[0] for r in rows],[self.va])
        self.assertEqual(len(rows[0]),17);self.assertEqual(rows[0][7],'101')
        self.assertEqual(visitors.search_visitor_by_qr(self.va),rows[0])
        self.assertIsNone(visitors.search_visitor_by_qr(self.vb))
    def test_search_all_or_branches_scoped(self):
        for term in ('Visitor','123','Company','Guest','Delivery','101','CAR','ID-1','same@mail'):
            self.assertEqual([r[0] for r in visitors.search_visitors(term)],[self.va])
        self.assertEqual(visitors.search_visitor('Visitor B'),[])
    def test_blank_duplicate_values_not_matches(self):
        self.assertIsNone(visitors.find_duplicate_visitor())
        self.assertIsNone(visitors.find_duplicate_visitor(phone='123',exclude_id=self.va))
    def test_own_update_keeps_approval_fields(self):
        visitors.approve_visitor(self.va,'Manager')
        self.assertEqual(self.update(self.va),1)
        row=visitors.get_visitor_by_id(self.va)
        self.assertEqual(row[1],'Updated');self.assertEqual(row[12:14],('APPROVED','Manager'))
    def test_same_society_duplicate_update_rejected(self):
        other=self.add('Other','456','ID-2')
        with self.assertRaises(ValueError):self.update(other)
        self.assertEqual(visitors.get_visitor_by_id(other)[1],'Other')
    def test_foreign_profile_mutations_rejected(self):
        self.assertEqual(self.update(self.vb),0)
        self.assertEqual(visitors.update_visitor_status(self.vb,'Inactive'),0)
        self.assertEqual(visitors.update_visitor_face_folder(self.vb,'wrong'),0)
        self.assertEqual(visitors.delete_visitor(self.vb),0)
        self.assertEqual(self.sql('SELECT name,status,face_folder FROM visitors WHERE id=?',(self.vb,)),[('Visitor B','Registered','')])
    def test_foreign_approval_mutations_rejected(self):
        for func,args in [(visitors.approve_visitor,(self.vb,'A')),(visitors.reject_visitor,(self.vb,'A','No')),(visitors.reset_visitor_approval,(self.vb,))]:
            self.assertEqual(func(*args),0)
        self.assertEqual(self.sql('SELECT approval_status FROM visitors WHERE id=?',(self.vb,)),[('PENDING',)])
    def test_approval_rejection_reset_workflow_preserved(self):
        self.assertEqual(visitors.approve_visitor(self.va,'Manager'),1)
        self.assertEqual(visitors.reject_visitor(self.va,'Manager','Reason'),1)
        self.assertEqual(visitors.get_visitor_by_id(self.va)[12],'REJECTED')
        self.assertEqual(visitors.reset_visitor_approval(self.va),1)
        self.assertEqual(visitors.get_visitor_by_id(self.va)[12:15],('PENDING',None,None))
    def test_unregistered_cannot_be_approved(self):
        visitors.update_visitor_status(self.va,'Pending')
        self.assertEqual(visitors.approve_visitor(self.va,'Manager'),0)
    def test_counts_and_pending_lists_scoped(self):
        self.assertEqual(visitors.total_visitors(),1);self.assertEqual(visitors.total_residents(),1)
        self.assertEqual(visitors.registered_visitor_count(),1);self.assertEqual(visitors.pending_visitor_count(),0)
        self.assertEqual(visitors.get_pending_visitor_count(),1)
        self.assertEqual([r[0] for r in visitors.get_pending_visitors()],[self.va])
        visitors.approve_visitor(self.va,'Manager');self.assertEqual(visitors.get_pending_visitor_count(),0)
    def test_status_and_face_folder_updates_preserved(self):
        self.assertEqual(visitors.update_visitor_status(self.va,'Inactive'),1)
        self.assertEqual(visitors.update_visitor_face_folder(self.va,'dataset/Visitor_A'),1)
        self.assertEqual(visitors.get_visitor_by_id(self.va)[10:12],('dataset/Visitor_A','Inactive'))
    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertEqual(visitors.get_all_visitors(),[]);self.assertEqual(visitors.total_visitors(),0)
        self.assertIsNone(visitors.find_duplicate_visitor(phone='123'))
        self.assertEqual(self.update(self.va),0)
        with self.assertRaises(ValueError):self.add('No context')
    def test_inactive_society_fails_closed(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(visitors.get_all_visitors(),[]);self.assertEqual(visitors.approve_visitor(self.va,'M'),0)
        with self.assertRaises(ValueError):self.add('Inactive')
    def test_unowned_profile_not_claimed_with_multiple_societies(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitors' AND record_key=?",(str(self.va),))
        self.assertIsNone(visitors.get_visitor_by_id(self.va));self.assertEqual(self.update(self.va),0)
        self.assertIsNone(registry.get_record_society('visitors',self.va,self.path))
    def test_registration_mapping_failure_rolls_back_insert(self):
        self.sql("CREATE TRIGGER fail_map BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='visitors' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):self.add('Failed')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM visitors'),[(2,)])
    def test_delete_preserves_inside_and_historical_visitors(self):
        self.sql("INSERT INTO visit_logs VALUES(1,?,'101','now',NULL,'Inside','Gate',NULL)",(self.va,))
        with self.assertRaises(ValueError):visitors.delete_visitor(self.va)
        self.sql("UPDATE visit_logs SET exit_time='now',status='OUT' WHERE id=1")
        with self.assertRaises(ValueError):visitors.delete_visitor(self.va)
        self.assertIsNotNone(visitors.get_visitor_by_id(self.va))
    def test_delete_configuration_and_maps_together(self):
        self.sql("INSERT INTO face_registry VALUES(5,'Visitor',?)",(self.va,))
        self.sql("INSERT INTO sentinel_society_records VALUES('face_registry','5',?)",(self.a,))
        self.assertEqual(visitors.delete_visitor(self.va),1)
        self.assertIsNone(registry.get_record_society('visitors',self.va,self.path))
        self.assertIsNone(registry.get_record_society('face_registry',5,self.path))
    def test_foreign_face_configuration_blocks_delete(self):
        self.sql("INSERT INTO face_registry VALUES(5,'Visitor',?)",(self.va,))
        self.sql("INSERT INTO sentinel_society_records VALUES('face_registry','5',?)",(self.b,))
        with self.assertRaises(ValueError):visitors.delete_visitor(self.va)
        self.assertIsNotNone(visitors.get_visitor_by_id(self.va))
        self.assertEqual(self.sql('SELECT COUNT(*) FROM face_registry'),[(1,)])
    def test_foreign_fk_child_blocks_cascade(self):
        self.sql('CREATE TABLE related(id INTEGER PRIMARY KEY,visitor_id INTEGER REFERENCES visitors(id) ON DELETE CASCADE)')
        self.sql('INSERT INTO related VALUES(8,?)',(self.va,))
        self.sql("INSERT INTO sentinel_society_records VALUES('related','8',?)",(self.b,))
        with self.assertRaises(ValueError):visitors.delete_visitor(self.va)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM related'),[(1,)])
    def test_own_cascade_removes_stale_child_maps(self):
        self.sql('CREATE TABLE related(id INTEGER PRIMARY KEY,visitor_id INTEGER REFERENCES visitors(id) ON DELETE CASCADE)')
        self.sql('INSERT INTO related VALUES(8,?)',(self.va,))
        self.sql("INSERT INTO sentinel_society_records VALUES('related','8',?)",(self.a,))
        self.assertEqual(visitors.delete_visitor(self.va),1)
        self.assertIsNone(registry.get_record_society('related',8,self.path))
    def test_delete_map_failure_rolls_back_configuration(self):
        self.sql("CREATE TRIGGER fail_delete BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='visitors' BEGIN SELECT RAISE(ABORT,'failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):visitors.delete_visitor(self.va)
        self.assertIsNotNone(visitors.get_visitor_by_id(self.va))
    def test_validation_preserved(self):
        with self.assertRaises(ValueError):visitors.add_visitor('',visiting_flat='101')
        with self.assertRaises(ValueError):visitors.add_visitor('Name')
        with self.assertRaises(ValueError):visitors.update_visitor_status(self.va,'')
    def test_daily_and_inside_statistics_scope_both_sources(self):
        self.sql("INSERT INTO face_logs VALUES(1,datetime('now','localtime'),datetime('now','localtime'))")
        self.sql("INSERT INTO face_logs VALUES(2,datetime('now','localtime'),NULL)")
        self.sql("INSERT INTO sentinel_society_records VALUES('face_logs','1',?)",(self.a,))
        self.sql("INSERT INTO sentinel_society_records VALUES('face_logs','2',?)",(self.b,))
        for key,person,owner,status in [(1,self.va,self.a,'IN'),(2,self.vb,self.b,'OUT')]:
            self.sql("INSERT INTO visit_logs VALUES(?,?, '101',datetime('now','localtime'),NULL,?,'Gate',NULL)",(key,person,status))
            self.sql("INSERT INTO sentinel_society_records VALUES('visit_logs',?,?)",(str(key),owner))
        self.sql("UPDATE visit_logs SET exit_time=datetime('now','localtime') WHERE id=2")
        self.assertEqual(visitors.visitors_inside(),1);self.assertEqual(visitors.visitors_outside(),0)
        self.assertEqual(visitors.todays_entries(),2);self.assertEqual(visitors.todays_exits(),1)
        session.set_current_society(self.b)
        self.assertEqual(visitors.visitors_inside(),0);self.assertEqual(visitors.visitors_outside(),1)
        self.assertEqual(visitors.todays_entries(),2);self.assertEqual(visitors.todays_exits(),1)
    def test_single_legacy_registration_bridge_preserved(self):
        self.sql('DELETE FROM visitors WHERE id=?',(self.vb,));self.sql('DELETE FROM residents WHERE id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visitors'")
        self.assertEqual(visitors.get_visitor_by_id(self.va)[1],'Visitor A')
        self.assertEqual(self.update(self.va),1)
        self.assertEqual(registry.get_record_society('visitors',self.va,self.path),self.a)

if __name__=='__main__':unittest.main()
