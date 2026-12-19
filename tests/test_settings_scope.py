"""Settings, verified backups and atomic exports use disposable societies only."""
import ast
import csv
import io
import importlib.util
import sqlite3
import sys
import types
import unittest
import zipfile
from contextlib import closing
from pathlib import Path
from unittest.mock import Mock, patch
from concurrent.futures import ThreadPoolExecutor
import test_report_scope as fixture
from database import society_session as session

ROOT=Path(__file__).resolve().parents[1]
stub=types.ModuleType('database.create_database')
stub.get_connection=lambda:(_ for _ in ()).throw(AssertionError('Live database blocked'))
spec=importlib.util.spec_from_file_location('isolated_settings',ROOT/'database/system_settings_db.py')
settings=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'database.create_database':stub}):spec.loader.exec_module(settings)


class SettingsScopeTests(unittest.TestCase):
    connect=fixture.ReportScopeTests.connect
    sql=fixture.ReportScopeTests.sql
    map=fixture.ReportScopeTests.map

    def setUp(self):
        fixture.ReportScopeTests.setUp(self)
        for name,value in (('get_connection',self.connect),('BACKUP_DIRECTORY',self.path.parent/'backups'),
                           ('EXPORT_DIRECTORY',self.path.parent/'exports'),('DATABASE_PATH',self.path)):
            p=patch.object(settings,name,value);p.start();self.addCleanup(p.stop)
        settings.get_system_settings()
        self.sql('CREATE TABLE society_announcements(id INTEGER PRIMARY KEY,title TEXT,created_by INTEGER)')
        self.sql('CREATE TABLE society_meetings(id INTEGER PRIMARY KEY,title TEXT,created_by INTEGER)')
        for table in ('society_announcements','society_meetings'):
            for key,sid in ((1,self.a),(2,self.b)):
                self.sql(f'INSERT INTO {table} VALUES(?,?,?)',(key,'OWN' if key==1 else 'FOREIGN',key));self.map(table,key,sid)

    def archive_text(self,result):
        with zipfile.ZipFile(result['export_path']) as archive:
            return '\n'.join(archive.read(n).decode('utf-8-sig') for n in archive.namelist())

    def test_default_setting_shapes_and_society_profile(self):
        rows=settings.get_system_settings();self.assertEqual(set(rows),set(settings.DEFAULT_SETTINGS))
        self.assertEqual(rows['society_name']['value'],'A')
        self.assertEqual(set(rows['society_name']),{'value','category','description','updated_by','updated_by_name','updated_time'})
        self.assertEqual(settings.get_setting('missing','fallback'),'fallback')

    def test_two_societies_same_keys_remain_independent(self):
        settings.update_system_settings({'society_name':'OWN Name','manager_contact':'111'},1,'OWN')
        session.set_current_society(self.b);self.assertEqual(settings.get_setting('society_name'),'B')
        settings.update_system_settings({'society_name':'FOREIGN Name','manager_contact':'222'},2,'FOREIGN')
        session.set_current_society(self.a);self.assertEqual(settings.get_setting('society_name'),'OWN Name')
        self.assertEqual(settings.get_setting('manager_contact'),'111')

    def test_unknown_custom_keys_keep_original_workflow(self):
        count=settings.update_system_settings({'custom_setting':'hello'},1)
        self.assertEqual(count,2);self.assertEqual(settings.get_setting('custom_setting'),'hello')

    def test_missing_context_reads_empty_and_writes_create_no_output(self):
        session.clear_current_society();self.assertEqual(settings.get_system_settings(),{})
        self.assertEqual(settings.get_backup_history(),[])
        self.assertEqual(settings.system_settings_counts(),{'SETTINGS':0,'BACKUPS':0,'BACKUP_FILES_AVAILABLE':0})
        for fn,args in ((settings.update_system_settings,({'society_name':'bad'},1)),(settings.create_database_backup,(1,)),(settings.export_society_data,(1,))):
            with self.assertRaises(PermissionError):fn(*args)

    def test_wrong_inactive_and_unlinked_manager_denied(self):
        for key in (2,None):
            for fn,args in ((settings.update_system_settings,({},key)),(settings.create_database_backup,(key,)),(settings.export_society_data,(key,))):
                with self.assertRaises(PermissionError):fn(*args)
        self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1")
        with self.assertRaises(PermissionError):settings.create_database_backup(1)
        self.sql("UPDATE society_admins SET account_status='ACTIVE' WHERE id=1")
        self.sql('DELETE FROM sentinel_society_managers WHERE manager_id=1')
        with self.assertRaises(PermissionError):settings.export_society_data(1)

    def test_inactive_society_denies_reads_and_operations(self):
        self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
        for fn in (settings.get_system_settings,settings.get_backup_history):
            with self.assertRaises(PermissionError):fn()
        with self.assertRaises(PermissionError):settings.update_system_settings({},1)

    def test_invalid_settings_preserved_and_do_not_change_values(self):
        before=settings.get_system_settings()
        for values in ({'recognition_threshold':'nan'},{'recognition_threshold':'0'},
                       {'unknown_capture_cooldown':'0'},{'backup_retention_days':'bad'}, {'visitor_approval_required':'MAYBE'}):
            with self.assertRaises(ValueError):settings.update_system_settings(values,1)
        self.assertEqual(settings.get_system_settings(),before)

    def test_save_failure_rolls_back_whole_configuration(self):
        self.sql("CREATE TRIGGER reject_config BEFORE INSERT ON sentinel_society_settings WHEN NEW.setting_key='manager_contact' BEGIN SELECT RAISE(ABORT,'write failure'); END")
        before=settings.get_system_settings()
        with self.assertRaises(sqlite3.IntegrityError):settings.update_system_settings({'society_name':'Changed','manager_contact':'bad'},1)
        self.assertEqual(settings.get_system_settings(),before)

    def test_legacy_migration_keeps_ids_values_and_becomes_durable(self):
        # Sole legacy read migrates old global configuration without altering it.
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_settings WHERE society_id=?',(self.a,))
        self.sql("INSERT INTO system_settings(setting_key,setting_value,category,description) VALUES('manager_contact','legacy contact','CONTACT','Legacy')")
        row=self.sql('SELECT * FROM system_settings')
        self.assertEqual(settings.get_setting('manager_contact'),'legacy contact')
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-NEW','New','now')")
        self.assertEqual(settings.get_setting('manager_contact'),'legacy contact');self.assertEqual(self.sql('SELECT * FROM system_settings'),row)

    def test_multi_society_unmapped_global_values_never_claimed(self):
        self.sql("INSERT INTO system_settings(setting_key,setting_value) VALUES('secret_custom','FOREIGN secret')")
        self.assertIsNone(settings.get_setting('secret_custom'))
        session.set_current_society(self.b);self.assertIsNone(settings.get_setting('secret_custom'))

    def test_csv_export_all_sources_scoped_and_original_contract(self):
        result=settings.export_society_data(1,'OWN');text=self.archive_text(result)
        self.assertNotIn('FOREIGN',text);self.assertNotIn('Security B',text)
        self.assertIn('OWN',text);self.assertIn('Society ID: '+str(self.a),text)
        self.assertEqual(set(result),{'export_path','tables','file_size'})
        self.assertIn('society_announcements',result['tables'])
        session.set_current_society(self.b);result=settings.export_society_data(2,'FOREIGN')
        text=self.archive_text(result);self.assertNotIn('OWN',text);self.assertIn('FOREIGN',text)

    def test_export_mixed_payment_and_creator_records_hidden(self):
        self.sql('UPDATE maintenance_payments SET resident_id=2 WHERE id=1')
        self.sql('UPDATE society_announcements SET created_by=2 WHERE id=1')
        result=settings.export_society_data(1)
        with zipfile.ZipFile(result['export_path']) as archive:
            rows=list(csv.DictReader(io.StringIO(archive.read('maintenance_payments.csv').decode('utf-8-sig'))))
            self.assertNotIn('1',[r['id'] for r in rows])
            self.assertEqual([r['id'] for r in rows],['3'])
            self.assertNotIn('OWN',archive.read('society_announcements.csv').decode('utf-8-sig'))

    def test_export_rejects_foreign_managed_directory_and_invalid_extension(self):
        for path in (settings.EXPORT_DIRECTORY/'society_2'/'bad.zip',settings.BACKUP_DIRECTORY/'shared.zip'):
            with self.assertRaises(PermissionError):settings.export_society_data(1,output_path=path)
            self.assertFalse(path.exists())
        with self.assertRaises(ValueError):settings.export_society_data(1,output_path=self.path)

    def test_failed_export_preserves_existing_destination_and_no_partial_files(self):
        path=self.path.parent/'existing.zip';path.write_bytes(b'original')
        with patch.object(settings,'export_condition',side_effect=RuntimeError('export failed')):
            with self.assertRaises(RuntimeError):settings.export_society_data(1,output_path=path)
        self.assertEqual(path.read_bytes(),b'original');self.assertEqual(list(path.parent.glob('*.tmp')),[])

    def test_export_rechecks_manager_before_publishing(self):
        original=settings.zipfile.ZipFile
        def change_state(*args,**kwargs):
            self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1")
            return original(*args,**kwargs)
        # WAL allows the other connection to update during the read snapshot.
        self.sql('PRAGMA journal_mode=WAL')
        path=self.path.parent/'blocked.zip'
        with patch.object(settings.zipfile,'ZipFile',side_effect=change_state):
            with self.assertRaises(PermissionError):settings.export_society_data(1,output_path=path)
        self.assertFalse(path.exists())

    def test_multi_society_backup_has_only_owned_operational_rows(self):
        result=settings.create_database_backup(1,'OWN');self.assertEqual(result['backup_kind'],'SOCIETY_SNAPSHOT')
        self.assertEqual(result['integrity'],'ok')
        with closing(sqlite3.connect(result['backup_path'])) as conn:
            self.assertEqual(conn.execute('SELECT name FROM residents').fetchall(),[('OWN',)])
            self.assertEqual(conn.execute('SELECT title FROM society_meetings').fetchall(),[('OWN',)])
            tables={r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            self.assertNotIn('society_admins',tables);self.assertNotIn('sentinel_societies',tables)
            self.assertEqual(conn.execute('SELECT DISTINCT society_id FROM sentinel_society_settings').fetchall(),[(self.a,)])
        self.assertNotIn(b'FOREIGN',Path(result['backup_path']).read_bytes())
        self.assertEqual(settings._sha256(result['backup_path']),result['checksum_sha256'])

    def test_backup_history_counts_and_foreign_rows_hidden(self):
        a=settings.create_database_backup(1,'OWN')
        session.set_current_society(self.b);b=settings.create_database_backup(2,'FOREIGN')
        session.set_current_society(self.a);history=settings.get_backup_history()
        self.assertEqual([r['id'] for r in history],[a['id']]);self.assertTrue(history[0]['file_exists'])
        self.assertEqual(settings.system_settings_counts(),{'SETTINGS':10,'BACKUPS':1,'BACKUP_FILES_AVAILABLE':1})
        Path(a['backup_path']).unlink();self.assertFalse(settings.get_backup_history()[0]['file_exists'])
        self.assertTrue(Path(b['backup_path']).exists())

    def test_backup_mapping_failure_removes_file_and_metadata(self):
        self.sql("CREATE TRIGGER reject_backup BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='database_backups' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):settings.create_database_backup(1)
        self.assertEqual(self.sql('SELECT * FROM database_backups'),[])
        self.assertEqual(list(settings.BACKUP_DIRECTORY.glob('society_1/*.db')),[])

    def test_sole_legacy_full_backup_preserves_original_database(self):
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        result=settings.create_database_backup(1)
        self.assertEqual(result['backup_kind'],'FULL_INSTALLATION')
        with closing(sqlite3.connect(result['backup_path'])) as conn:
            self.assertEqual(conn.execute('SELECT COUNT(*) FROM society_admins').fetchone()[0],2)
            self.assertEqual(conn.execute('PRAGMA integrity_check').fetchone()[0],'ok')
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-NEW','New','now')")
        self.assertEqual(settings.get_backup_history(),[])

    def test_unknown_legacy_full_history_hidden_when_multiple_societies_exist(self):
        self.sql("INSERT INTO database_backups(backup_name,backup_path) VALUES('old full','some.db')")
        self.map('database_backups',self.sql('SELECT MAX(id) FROM database_backups')[0][0])
        self.assertEqual(settings.get_backup_history(),[])

    def test_parallel_backups_produce_unique_files_and_complete_metadata(self):
        def create(_):
            session.set_current_society(self.a)
            try:return settings.create_database_backup(1)
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=2) as pool:rows=list(pool.map(create,range(2)))
        self.assertEqual(len({r['backup_path'] for r in rows}),2)
        self.assertEqual(settings.system_settings_counts()['BACKUPS'],2)

    def ui(self,names):
        context={'get_current_society':session.get_current_society,'require_settings_manager':settings.require_settings_manager,
            'get_society_backup_directory':settings.get_society_backup_directory,'_open_folder':Mock(),'messagebox':Mock(),
            'filedialog':Mock(),'Path':Path,'export_society_data':settings.export_society_data,
            'create_database_backup':settings.create_database_backup,'update_system_settings':settings.update_system_settings}
        cls=fixture.actual_class('pages/system_settings.py','SystemSettingsPage',names|{'_require_access'},context)
        obj=cls();obj.manager_id=1;obj.manager_name='OWN';obj.settings_society_id=self.a;obj._audit=Mock()
        return obj,context

    def test_actual_folder_button_uses_society_folder_and_checks_access(self):
        obj,c=self.ui({'open_backup_folder'});obj.open_backup_folder()
        c['_open_folder'].assert_called_once_with(settings.BACKUP_DIRECTORY/'society_1')
        session.set_current_society(self.b);obj.open_backup_folder();self.assertEqual(c['_open_folder'].call_count,1)

    def test_actual_export_checks_society_after_file_dialog(self):
        obj,c=self.ui({'export_data'});path=self.path.parent/'denied.zip'
        def choose(**kwargs):session.set_current_society(self.b);return str(path)
        c['filedialog'].asksaveasfilename.side_effect=choose;obj.export_data()
        self.assertFalse(path.exists());c['messagebox'].showerror.assert_called_once()

    def test_actual_backup_rechecks_disabled_manager_after_confirmation(self):
        obj,c=self.ui({'create_backup'})
        def confirm(*args,**kwargs):self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1");return True
        c['messagebox'].askyesno.side_effect=confirm;obj.create_backup()
        self.assertEqual(self.sql('SELECT * FROM database_backups'),[]);c['messagebox'].showerror.assert_called_once()

    def test_backup_scope_root_owner_and_creator_must_agree(self):
        result=settings.create_database_backup(1)
        self.map('database_backups',result['id'],self.b)
        self.assertEqual(settings.get_backup_history(),[])
        self.map('database_backups',result['id'],self.a)
        self.sql('UPDATE database_backups SET created_by=2 WHERE id=?',(result['id'],))
        self.assertEqual(settings.get_backup_history(),[])
        self.sql('UPDATE database_backups SET created_by=1 WHERE id=?',(result['id'],))
        self.sql('UPDATE sentinel_backup_scopes SET society_id=? WHERE backup_id=?',(self.b,result['id']))
        self.assertEqual(settings.get_backup_history(),[])

    def test_society_change_during_backup_cannot_publish_mismatched_metadata(self):
        checksum=settings._sha256
        def change_society(path):
            digest=checksum(path);session.set_current_society(self.b);return digest
        with patch.object(settings,'_sha256',side_effect=change_society):
            with self.assertRaises(PermissionError):settings.create_database_backup(1)
        self.assertEqual(self.sql('SELECT * FROM database_backups'),[])
        self.assertEqual(list(settings.BACKUP_DIRECTORY.glob('society_1/*.db')),[])


if __name__=='__main__':unittest.main()
