"""Document ownership, recipients, file paths and actual page-action tests."""
import ast
import importlib.util
import os
import shutil
import sqlite3
import sys
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
import test_staff_profile_attendance_scope as fixture
from database import society_session as session
from database import document_scope as scope

ROOT = Path(__file__).resolve().parents[1]
stub=types.ModuleType('database.create_database')
stub.get_connection=lambda:(_ for _ in ()).throw(AssertionError('Live database blocked'))
notifications=types.ModuleType('database.resident_notification_db')
notifications.create_resident_notification=Mock()
spec=importlib.util.spec_from_file_location('isolated_document_db',ROOT/'database/society_document_db.py')
docs=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'database.create_database':stub,'database.resident_notification_db':notifications}):
    spec.loader.exec_module(docs)

SCHEMA=r"""
CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,flat_number TEXT,status TEXT);
INSERT INTO residents VALUES(1,'Resident A','101','ACTIVE');
INSERT INTO residents VALUES(2,'Resident B','101','ACTIVE');
CREATE TABLE society_admins(id INTEGER PRIMARY KEY,role TEXT,account_status TEXT);
INSERT INTO society_admins VALUES(1,'SOCIETY_MANAGER','ACTIVE');
INSERT INTO society_admins VALUES(2,'SOCIETY_MANAGER','ACTIVE');
CREATE TABLE IF NOT EXISTS society_documents(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_number TEXT NOT NULL UNIQUE,
            title TEXT NOT NULL,
            description TEXT,
            category TEXT NOT NULL,
            audience TEXT NOT NULL DEFAULT 'ALL',
            file_path TEXT NOT NULL,
            original_filename TEXT,
            file_extension TEXT,
            file_size INTEGER NOT NULL DEFAULT 0,
            version_number INTEGER NOT NULL DEFAULT 1,
            requires_acknowledgement INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'DRAFT',
            effective_date TEXT,
            expiry_date TEXT,
            uploaded_by INTEGER,
            uploaded_by_name TEXT,
            published_time TEXT,
            archived_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            FOREIGN KEY (uploaded_by)
                REFERENCES society_admins(id)
                ON DELETE SET NULL
        );
CREATE TABLE IF NOT EXISTS society_document_receipts(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            recipient_type TEXT NOT NULL,
            recipient_id INTEGER NOT NULL,
            recipient_name TEXT,
            first_viewed_time TEXT,
            last_viewed_time TEXT,
            acknowledged INTEGER NOT NULL DEFAULT 0,
            acknowledged_time TEXT,
            download_count INTEGER NOT NULL DEFAULT 0,
            last_download_time TEXT,
            created_time TEXT DEFAULT (datetime('now', 'localtime')),
            updated_time TEXT,
            UNIQUE(document_id, recipient_type, recipient_id),
            FOREIGN KEY (document_id)
                REFERENCES society_documents(id)
                ON DELETE CASCADE
        );
CREATE TABLE IF NOT EXISTS society_document_history(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            action_type TEXT NOT NULL,
            old_status TEXT,
            new_status TEXT,
            action_details TEXT,
            actor_type TEXT NOT NULL,
            actor_id INTEGER,
            actor_name TEXT,
            event_time TEXT DEFAULT (datetime('now', 'localtime')),
            FOREIGN KEY (document_id)
                REFERENCES society_documents(id)
                ON DELETE CASCADE
        );
"""


class DocumentScopeTests(unittest.TestCase):
    connect=fixture.StaffProfileAttendanceScopeTests.connect
    sql=fixture.StaffProfileAttendanceScopeTests.sql
    map=fixture.StaffProfileAttendanceScopeTests.map
    reject_mapping=fixture.StaffProfileAttendanceScopeTests.reject_mapping

    def setUp(self):
        fixture.StaffProfileAttendanceScopeTests.setUp(self)
        with closing(self.connect()) as conn:conn.executescript(SCHEMA)
        self.map('residents',1,self.a);self.map('residents',2,self.b)
        self.sql("INSERT INTO sentinel_society_managers VALUES(?,1,'ACTIVE')",(self.a,))
        self.sql("INSERT INTO sentinel_society_managers VALUES(?,2,'ACTIVE')",(self.b,))
        self.project=self.path.parent/'project';self.project.mkdir()
        self.storage=self.project/'society_documents'
        for obj,name,value in [(docs,'get_connection',self.connect),(scope,'PROJECT_ROOT',self.project),(scope,'DOCUMENT_STORAGE',self.storage)]:
            p=patch.object(obj,name,value);p.start();self.addCleanup(p.stop)
        p=patch.object(docs,'create_resident_notification',Mock())
        self.notify=p.start();self.addCleanup(p.stop)
        self.serial=0
        self.da=self.create()
        self.draft=self.create(publish=False)
        session.set_current_society(self.b)
        self.db=self.create(manager=2)
        self.draft_b=self.create(manager=2,publish=False)
        session.set_current_society(self.a)
        self.notify.reset_mock()

    def file(self,manager=1,filename=None):
        self.serial+=1
        folder=docs.get_document_upload_directory(manager)
        folder.mkdir(parents=True,exist_ok=True)
        path=folder/(filename or f'file_{self.serial}.pdf')
        path.write_bytes(b'%PDF-test')
        return str(path.relative_to(self.project))

    def create(self,manager=1,audience='ALL',publish=True,effective=None,expiry=None):
        return docs.create_society_document('Document '+str(self.serial),'Description','POLICY',audience,
            self.file(manager),'policy.pdf','.pdf',9,manager,requires_acknowledgement=True,
            effective_date=effective,expiry_date=expiry,publish_immediately=publish)

    def parallel(self,fn):
        def call(_):
            session.set_current_society(self.a)
            try:return fn()
            except ValueError:return 'DENIED'
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=2) as pool:return list(pool.map(call,range(2)))

    def test_list_count_dictionary_and_alias_contracts(self):
        self.assertEqual({r['id'] for r in docs.get_all_society_documents()},{self.da,self.draft})
        self.assertEqual(len(docs.get_society_document_by_id(self.da)),21)
        rows=docs.get_accessible_documents('RESIDENT',1)
        self.assertEqual([r['id'] for r in rows],[self.da]);self.assertEqual(len(rows[0]),25)
        self.assertEqual(docs.society_document_counts(),{'ALL':2,'DRAFT':1,'PUBLISHED':1,'ARCHIVED':0,'EXPIRED':0,'ACK_REQUIRED':1})
        self.assertEqual(docs.society_document_counts('RESIDENT',1),{'ALL':1,'UNREAD':1,'ACK_REQUIRED':1,'ACKNOWLEDGED':0})
        self.assertIs(docs.create_document,docs.create_society_document)
        self.assertIs(docs.get_documents,docs.get_all_society_documents)
        self.assertIs(docs.get_my_documents,docs.get_accessible_documents)
        self.assertIs(docs.mark_document_read,docs.record_document_view)

    def test_foreign_reads_history_receipts_and_counts_hidden(self):
        with self.assertRaises(ValueError):docs.get_society_document_by_id(self.db)
        self.assertEqual(docs.get_document_history(self.db),[])
        self.assertEqual(docs.get_document_receipts(self.db),[])
        self.assertEqual(docs.get_accessible_documents('RESIDENT',2),[])
        self.assertEqual(docs.society_document_counts('RESIDENT',2)['ALL'],0)
        self.assertEqual(docs.get_accessible_documents('MANAGER',2),[])

    def test_every_search_or_branch_scoped(self):
        for field in ('title','description','document_number','original_filename'):
            before=self.sql(f'SELECT {field} FROM society_documents WHERE id=?',(self.db,))[0][0]
            self.sql(f'UPDATE society_documents SET {field}=? WHERE id=?',('FOREIGN_MARKER',self.db))
            self.assertEqual(docs.get_all_society_documents(keyword='FOREIGN_MARKER'),[])
            self.assertEqual(docs.get_accessible_documents('RESIDENT',1,keyword='FOREIGN_MARKER'),[])
            self.sql(f'UPDATE society_documents SET {field}=? WHERE id=?',(before,self.db))

    def test_foreign_lifecycle_and_recipient_actions_denied(self):
        calls=[lambda:docs.publish_document(self.draft_b,1),lambda:docs.archive_document(self.db,1,reason='Archive'),
            lambda:docs.delete_draft_document(self.draft_b,1),
            lambda:docs.update_document_metadata(self.db,'New title','','POLICY','ALL',True,None,None,1),
            lambda:docs.replace_document_version(self.db,self.file(),'new.pdf','.pdf',9,1),
            lambda:docs.record_document_view(self.db,'RESIDENT',1),lambda:docs.acknowledge_document(self.db,'RESIDENT',1),
            lambda:docs.record_document_download(self.db,'RESIDENT',1)]
        for call in calls:
            with self.assertRaises(PermissionError):call()
        self.notify.assert_not_called()

    def test_foreign_manager_and_recipient_identity_denied(self):
        with self.assertRaises(PermissionError):docs.publish_document(self.draft,2)
        with self.assertRaises(PermissionError):docs.archive_document(self.da,2,reason='Archive')
        for kind,key in [('RESIDENT',2),('SECURITY_STAFF',self.sb),('SERVICE_STAFF',self.wb),('MANAGER',2)]:
            self.assertEqual(docs.get_accessible_documents(kind,key),[])
            with self.assertRaises(PermissionError):docs.record_document_view(self.da,kind,key)

    def test_inactive_manager_recipient_and_society_checks(self):
        self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1")
        with self.assertRaises(PermissionError):docs.publish_document(self.draft,1)
        self.sql("UPDATE society_admins SET account_status='ACTIVE',role='RESIDENT' WHERE id=1")
        with self.assertRaises(PermissionError):docs.publish_document(self.draft,1)
        self.sql("UPDATE society_admins SET role='SOCIETY_MANAGER' WHERE id=1")
        self.sql("UPDATE residents SET status='INACTIVE' WHERE id=1")
        self.assertEqual(docs.get_accessible_documents('RESIDENT',1),[])
        with self.assertRaises(PermissionError):docs.acknowledge_document(self.da,'RESIDENT',1)
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        self.assertEqual(docs.get_all_society_documents(),[])
        with self.assertRaises(PermissionError):docs.publish_document(self.draft,1)

    def test_missing_context_fails_closed(self):
        session.clear_current_society()
        self.assertEqual(docs.get_all_society_documents(),[])
        self.assertEqual(docs.get_accessible_documents('RESIDENT',1),[])
        self.assertEqual(docs.society_document_counts()['ALL'],0)
        with self.assertRaises(PermissionError):docs.get_document_upload_directory(1)
        with self.assertRaises(PermissionError):docs.record_document_view(self.da,'RESIDENT',1)

    def test_audience_publication_effective_and_expiry_rules_preserved(self):
        staff_doc=self.create(audience='SOCIETY_STAFF')
        resident_doc=self.create(audience='RESIDENT')
        manager_doc=self.create(audience='MANAGER')
        future=self.create(effective='2099-01-01')
        expired=self.create(expiry='2000-01-01')
        self.assertEqual({r['id'] for r in docs.get_accessible_documents('RESIDENT',1)},{self.da,resident_doc})
        self.assertEqual({r['id'] for r in docs.get_accessible_documents('SECURITY_STAFF',self.sa)},{self.da,staff_doc})
        self.assertEqual({r['id'] for r in docs.get_accessible_documents('SERVICE_STAFF',self.wa)},{self.da,staff_doc})
        self.assertEqual({r['id'] for r in docs.get_accessible_documents('MANAGER',1)},{self.da,staff_doc,resident_doc,manager_doc})
        for key in (self.draft,staff_doc,manager_doc,future,expired):
            with self.assertRaises(PermissionError):docs.record_document_view(key,'RESIDENT',1)

    def test_security_and_service_receipts_separate_for_same_numeric_id(self):
        self.assertEqual(self.sa,self.wa)
        docs.acknowledge_document(self.da,'SECURITY_STAFF',self.sa,'Security A')
        docs.record_document_download(self.da,'SERVICE_STAFF',self.wa,'Worker A')
        receipts=docs.get_document_receipts(self.da)
        self.assertEqual(len(receipts),2);self.assertEqual(len(receipts[0]),13)
        self.assertEqual({r['recipient_type'] for r in receipts},{'SECURITY_STAFF','SERVICE_STAFF'})
        self.assertEqual(docs.get_accessible_documents('SERVICE_STAFF',self.wa)[0]['recipient_acknowledged'],0)
        self.assertEqual(docs.get_accessible_documents('SECURITY_STAFF',self.sa)[0]['recipient_download_count'],0)
        with self.assertRaises(PermissionError):docs.acknowledge_document(self.da,'SOCIETY_STAFF',self.sa)

    def test_view_acknowledgement_and_download_contracts(self):
        path=docs.get_society_document_by_id(self.da)['file_path']
        self.assertEqual(docs.record_document_view(self.da,'RESIDENT',1),path)
        self.assertTrue(docs.acknowledge_document(self.da,'RESIDENT',1))
        self.assertEqual(docs.record_document_download(self.da,'RESIDENT',1),path)
        self.assertEqual(docs.record_document_download(self.da,'RESIDENT',1),path)
        receipt=docs.get_document_receipts(self.da)[0]
        self.assertEqual((receipt['acknowledged'],receipt['download_count']),(1,2))
        self.assertTrue(receipt['first_viewed_time']);self.assertTrue(receipt['acknowledged_time'])
        self.assertEqual(docs.society_document_counts('RESIDENT',1),{'ALL':1,'UNREAD':0,'ACK_REQUIRED':0,'ACKNOWLEDGED':1})

    def test_receipt_and_history_ownership_atomic(self):
        docs.record_document_view(self.da,'RESIDENT',1)
        for table,rows in [('society_documents',[{'id':self.da}]),('society_document_receipts',docs.get_document_receipts(self.da)),('society_document_history',docs.get_document_history(self.da))]:
            for row in rows:self.assertEqual(self.sql('SELECT society_id FROM sentinel_society_records WHERE table_name=? AND record_key=?',(table,str(row['id'])))[0][0],self.a)

    def test_document_and_history_mapping_failure_roll_back_creation(self):
        for table in ('society_documents','society_document_history'):
            count=len(self.sql('SELECT id FROM society_documents'))
            self.reject_mapping(table)
            with self.assertRaises(sqlite3.IntegrityError):self.create()
            self.assertEqual(len(self.sql('SELECT id FROM society_documents')),count)
            self.sql('DROP TRIGGER reject_mapping')
        self.notify.assert_not_called()

    def test_receipt_mapping_failure_rolls_back_view_ack_and_download(self):
        self.reject_mapping('society_document_receipts')
        for fn in (docs.record_document_view,docs.acknowledge_document,docs.record_document_download):
            with self.assertRaises(sqlite3.IntegrityError):fn(self.da,'RESIDENT',1)
        self.assertEqual(docs.get_document_receipts(self.da),[])

    def test_history_failure_rolls_back_publish_replace_and_archive(self):
        self.reject_mapping('society_document_history')
        with self.assertRaises(sqlite3.IntegrityError):docs.publish_document(self.draft,1)
        with self.assertRaises(sqlite3.IntegrityError):docs.replace_document_version(self.da,self.file(),'new.pdf','.pdf',9,1)
        with self.assertRaises(sqlite3.IntegrityError):docs.archive_document(self.da,1,reason='Archive')
        self.assertEqual(docs.get_society_document_by_id(self.draft)['status'],'DRAFT')
        self.assertEqual(docs.get_society_document_by_id(self.da)['version_number'],1)
        self.assertEqual(docs.get_society_document_by_id(self.da)['status'],'PUBLISHED')

    def test_foreign_receipt_not_joined_or_overwritten(self):
        docs.acknowledge_document(self.da,'RESIDENT',1)
        key=docs.get_document_receipts(self.da)[0]['id']
        self.map('society_document_receipts',key,self.b)
        row=docs.get_accessible_documents('RESIDENT',1)[0]
        self.assertEqual(row['recipient_acknowledged'],0);self.assertIsNone(row['first_viewed_time'])
        self.assertEqual(docs.get_document_receipts(self.da),[])
        for fn in (docs.record_document_view,docs.acknowledge_document,docs.record_document_download):
            with self.assertRaises(PermissionError):fn(self.da,'RESIDENT',1)
        self.assertEqual(self.sql('SELECT acknowledged,download_count FROM society_document_receipts WHERE id=?',(key,)),[(1,0)])

    def test_missing_receipt_mapping_not_claimed_with_multiple_societies(self):
        docs.record_document_view(self.da,'RESIDENT',1)
        key=docs.get_document_receipts(self.da)[0]['id']
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='society_document_receipts' AND record_key=?",(str(key),))
        with self.assertRaises(PermissionError):docs.acknowledge_document(self.da,'RESIDENT',1)
        self.assertEqual(docs.get_accessible_documents('RESIDENT',1)[0]['recipient_acknowledged'],0)

    def test_foreign_history_blocks_lifecycle_and_cascade_deletion(self):
        history=docs.get_document_history(self.draft)[0]['id']
        self.map('society_document_history',history,self.b)
        self.assertEqual(docs.get_document_history(self.draft),[])
        with self.assertRaises(PermissionError):docs.publish_document(self.draft,1)
        with self.assertRaises(PermissionError):docs.delete_draft_document(self.draft,1)
        self.assertIsNotNone(docs.get_society_document_by_id(self.draft))

    def test_mixed_recipient_profile_or_document_owners_hidden(self):
        docs.record_document_view(self.da,'RESIDENT',1)
        self.map('residents',1,self.b)
        self.assertEqual(docs.get_document_receipts(self.da),[])
        self.assertEqual(docs.get_accessible_documents('RESIDENT',1),[])
        self.map('residents',1,self.a)
        self.map('society_documents',self.da,self.b)
        self.assertEqual(docs.get_document_receipts(self.da),[])
        self.assertEqual(docs.get_document_history(self.da),[])
        with self.assertRaises(PermissionError):docs.record_document_view(self.da,'RESIDENT',1)

    def test_parallel_downloads_increment_same_receipt_without_loss(self):
        paths=self.parallel(lambda:docs.record_document_download(self.da,'RESIDENT',1))
        self.assertEqual(len(set(paths)),1)
        self.assertEqual(len(docs.get_document_receipts(self.da)),1)
        self.assertEqual(docs.get_document_receipts(self.da)[0]['download_count'],2)

    def test_parallel_publish_only_once(self):
        results=self.parallel(lambda:docs.publish_document(self.draft,1))
        self.assertEqual(results.count(True),1);self.assertEqual(results.count('DENIED'),1)
        self.assertEqual(sum(r['action_type']=='DOCUMENT_PUBLISHED' for r in docs.get_document_history(self.draft)),1)

    def test_parallel_versions_use_fresh_counter(self):
        first,second=self.file(),self.file()
        iterator=iter((first,second))
        results=self.parallel(lambda:docs.replace_document_version(self.da,next(iterator),'version.pdf','.pdf',9,1))
        self.assertEqual(set(results),{2,3})
        self.assertEqual(docs.get_society_document_by_id(self.da)['version_number'],3)

    def test_version_metadata_and_archive_workflow_preserved(self):
        docs.acknowledge_document(self.da,'RESIDENT',1)
        self.assertTrue(docs.update_document_metadata(self.da,'New title','Notes','FORM','RESIDENT',True,None,None,1))
        self.assertEqual(docs.replace_document_version(self.da,self.file(),'new.pdf','.pdf',9,1),2)
        self.assertEqual(docs.get_document_receipts(self.da)[0]['acknowledged'],1)
        self.assertTrue(docs.archive_document(self.da,1,reason='Outdated'))
        self.assertEqual(docs.get_accessible_documents('RESIDENT',1),[])
        with self.assertRaises(ValueError):docs.replace_document_version(self.da,self.file(),'new.pdf','.pdf',9,1)

    def test_delete_cleans_maps_and_returns_original_path(self):
        path=docs.get_society_document_by_id(self.draft)['file_path']
        self.assertEqual(docs.delete_draft_document(self.draft,1),path)
        self.assertTrue((self.project/path).is_file())
        self.assertTrue(docs.remove_unused_document_file(path))
        self.assertFalse((self.project/path).exists())
        self.assertEqual(self.sql("SELECT record_key FROM sentinel_society_records WHERE table_name='society_documents' AND record_key=?",(str(self.draft),)),[])

    def test_delete_mapping_failure_restores_rows_and_preserves_file(self):
        path=docs.get_society_document_by_id(self.draft)['file_path']
        self.sql("CREATE TRIGGER reject_delete BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='society_documents' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):docs.delete_draft_document(self.draft,1)
        self.assertTrue((self.project/path).is_file())
        self.assertIsNotNone(docs.get_society_document_by_id(self.draft))

    def test_files_owned_per_society_and_manager_read_rechecks_identity(self):
        path=docs.get_manager_document_file(self.da,1)
        self.assertIn('society_'+str(self.a),path)
        with self.assertRaises(ValueError):docs.get_manager_document_file(self.db,1)
        with self.assertRaises(PermissionError):docs.get_manager_document_file(self.da,2)
        self.assertEqual(docs.get_recipient_document_file(self.da,'RESIDENT',1),path)
        with self.assertRaises(PermissionError):docs.get_recipient_document_file(self.da,'RESIDENT',2)

    def test_foreign_storage_file_cannot_be_borrowed_or_deleted(self):
        foreign=self.sql('SELECT file_path FROM society_documents WHERE id=?',(self.db,))[0][0]
        with self.assertRaises(PermissionError):docs.replace_document_version(self.da,foreign,'foreign.pdf','.pdf',9,1)
        with self.assertRaises(PermissionError):docs.remove_unused_document_file(foreign)
        self.sql('UPDATE society_documents SET file_path=? WHERE id=?',(foreign,self.da))
        with self.assertRaises(PermissionError):docs.record_document_view(self.da,'RESIDENT',1)
        self.assertTrue((self.project/foreign).is_file())

    def test_path_traversal_external_files_and_missing_files_denied(self):
        outside=self.project/'outside.pdf';outside.write_bytes(b'private')
        with self.assertRaises(PermissionError):docs.replace_document_version(self.da,str(outside),'outside.pdf','.pdf',7,1)
        with self.assertRaises(PermissionError):docs.remove_unused_document_file(str(outside))
        self.sql('UPDATE society_documents SET file_path=? WHERE id=?',('society_documents/../outside.pdf',self.da))
        with self.assertRaises(PermissionError):docs.get_manager_document_file(self.da,1)
        own=self.file();(self.project/own).unlink()
        with self.assertRaises(FileNotFoundError):docs.replace_document_version(self.da,own,'missing.pdf','.pdf',0,1)
        self.assertTrue(outside.is_file())

    def test_symlink_escape_denied_before_upload(self):
        folder=self.storage/('society_'+str(self.a))
        outside=self.project/'outside.pdf';outside.write_bytes(b'private')
        link=folder/'escape.pdf'
        try:link.symlink_to(outside)
        except OSError:self.skipTest('Symlinks unavailable in this environment')
        with self.assertRaises(PermissionError):docs.replace_document_version(self.da,str(link),'escape.pdf','.pdf',7,1)

    def test_legacy_document_storage_preserved_for_owned_existing_files(self):
        old=self.storage/'legacy.pdf';old.write_bytes(b'%PDF-old')
        self.sql('UPDATE society_documents SET file_path=? WHERE id=?',('society_documents/legacy.pdf',self.da))
        self.assertEqual(docs.record_document_view(self.da,'RESIDENT',1),'society_documents/legacy.pdf')
        self.sql('UPDATE society_documents SET file_path=? WHERE id=?',('society_documents/legacy.pdf',self.db))
        with self.assertRaises(PermissionError):docs.record_document_view(self.da,'RESIDENT',1)

    def test_referenced_file_never_removed_as_cleanup(self):
        path=docs.get_society_document_by_id(self.da)['file_path']
        with self.assertRaises(PermissionError):docs.remove_unused_document_file(path)
        self.assertTrue((self.project/path).is_file())
        self.sql('UPDATE society_documents SET file_path=? WHERE id=?',(path,self.draft))
        with self.assertRaises(PermissionError):docs.delete_draft_document(self.draft,1)
        self.assertTrue((self.project/path).is_file())

    def test_deleted_recipient_audit_preserved_but_no_new_actions(self):
        docs.record_document_view(self.da,'RESIDENT',1)
        self.sql('DELETE FROM residents WHERE id=1')
        self.assertEqual(len(docs.get_document_receipts(self.da)),1)
        with self.assertRaises(PermissionError):docs.acknowledge_document(self.da,'RESIDENT',1)

    def test_notification_only_selected_active_residents_and_commit_survives_offline(self):
        self.notify.side_effect=RuntimeError('Offline')
        self.assertTrue(docs.publish_document(self.draft,1))
        self.assertEqual(docs.get_society_document_by_id(self.draft)['status'],'PUBLISHED')
        self.assertEqual(self.notify.call_count,1)
        self.assertEqual(self.notify.call_args.kwargs['resident_id'],1)

    def test_stale_notification_cannot_cross_societies(self):
        document=docs.get_society_document_by_id(self.da)
        session.set_current_society(self.b)
        self.assertEqual(docs._notify_residents(document),0)
        self.notify.assert_not_called()

    def actual_class(self,page,methods,context):
        tree=ast.parse((ROOT/'pages'/page).read_text(encoding='utf-8-sig'))
        original=next(n for n in tree.body if isinstance(n,ast.ClassDef))
        selected=[n for n in original.body if isinstance(n,ast.FunctionDef) and n.name in methods]
        cls=ast.ClassDef(name='ActualActions',bases=[],keywords=[],body=selected,decorator_list=[])
        module=ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[]))
        exec(compile(module,page,'exec'),context)
        return context['ActualActions']()

    def test_actual_manager_open_rechecks_fresh_path_and_foreign_id(self):
        opened=Mock();messagebox=Mock()
        obj=self.actual_class('society_document_management.py',{'open_file'},{'get_manager_document_file':docs.get_manager_document_file,'_open_local_file':opened,'messagebox':messagebox})
        obj.manager_id=1
        obj.open_file({'id':self.da,'file_path':'cached_foreign_path.pdf'})
        opened.assert_called_once_with(docs.get_society_document_by_id(self.da)['file_path'])
        opened.reset_mock();obj.open_file({'id':self.db,'file_path':'cached.pdf'})
        opened.assert_not_called();messagebox.showerror.assert_called_once()

    def test_actual_manager_copy_uses_own_folder_and_blocks_foreign_source(self):
        obj=self.actual_class('society_document_management.py',{'_copy_document'},
            {'Path':Path,'shutil':shutil,'os':os,'datetime':datetime,'PROJECT_ROOT':self.project,'ALLOWED_EXTENSIONS':docs.ALLOWED_EXTENSIONS,
             'get_document_upload_directory':docs.get_document_upload_directory,'validate_document_upload_source':docs.validate_document_upload_source})
        obj.manager_id=1
        source=self.project/'upload.pdf';source.write_bytes(b'%PDF-upload')
        path=obj._copy_document(source)
        self.assertIn('society_'+str(self.a),path);self.assertEqual((self.project/path).read_bytes(),b'%PDF-upload')
        foreign=self.project/self.sql('SELECT file_path FROM society_documents WHERE id=?',(self.db,))[0][0]
        with self.assertRaises(PermissionError):obj._copy_document(foreign)

    def test_actual_recipient_download_checks_authority_before_file_dialog(self):
        chooser=Mock();errors=Mock()
        obj=self.actual_class('society_documents.py',{'download_document'},
            {'get_recipient_document_file':docs.get_recipient_document_file,'_project_path':lambda p:self.project/p,
             'filedialog':chooser,'messagebox':errors,'shutil':shutil,'record_document_download':docs.record_document_download})
        obj.recipient_type='RESIDENT';obj.recipient_id=1
        obj.download_document({'id':self.db,'file_path':'foreign.pdf'})
        chooser.asksaveasfilename.assert_not_called();errors.showerror.assert_called_once()

    def test_actual_service_document_activity_never_impersonates_security(self):
        security_log=Mock();resident_log=Mock()
        obj=self.actual_class('society_documents.py',{'_log_action'},
            {'log_security_staff_activity':security_log,'safe_log_resident_activity':resident_log})
        obj.recipient_type='SERVICE_STAFF';obj.recipient_id=self.wa;obj.recipient_name='Worker A'
        obj._log_action('DOCUMENT_VIEWED','Details',self.da)
        security_log.assert_not_called();resident_log.assert_not_called()
        obj.recipient_type='SECURITY_STAFF';obj._log_action('DOCUMENT_VIEWED','Details',self.da)
        security_log.assert_called_once()

    def test_single_legacy_society_bridge_and_old_receipts_preserved(self):
        self.sql('DELETE FROM society_documents WHERE id IN (?,?)',(self.db,self.draft_b))
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        docs.record_document_view(self.da,'RESIDENT',1)
        self.sql("DELETE FROM sentinel_society_records WHERE table_name IN ('society_documents','society_document_receipts','society_document_history')")
        self.assertEqual(len(docs.get_all_society_documents()),2)
        self.assertTrue(docs.acknowledge_document(self.da,'RESIDENT',1))
        self.assertEqual(len(docs.get_document_receipts(self.da)),1)
        self.assertTrue(docs.publish_document(self.draft,1))

    def test_original_input_validation_preserved(self):
        with self.assertRaises(ValueError):docs.create_society_document('x','','POLICY','ALL','x.pdf','x.pdf','.pdf',9,1)
        with self.assertRaises(ValueError):docs.replace_document_version(self.da,self.file(),'x.exe','.exe',9,1)
        with self.assertRaises(ValueError):docs.update_document_metadata(self.da,'Title','','POLICY','ALL',True,'2026-12-01','2026-11-01',1)
        with self.assertRaises(ValueError):docs.archive_document(self.da,1)
        with self.assertRaises(ValueError):docs.get_accessible_documents('INVALID',1)


if __name__ == '__main__':
    unittest.main()
