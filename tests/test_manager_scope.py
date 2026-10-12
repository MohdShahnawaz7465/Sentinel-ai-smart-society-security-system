"""Manager account and audit isolation against disposable SQLite databases."""
import ast
import csv
import importlib.util
import sqlite3
import sys
import tempfile
import types
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, patch
from database import society_db as registry
from database import society_session as session

ROOT=Path(__file__).resolve().parents[1]
stub=types.ModuleType('database.create_database')
stub.get_connection=lambda:(_ for _ in ()).throw(AssertionError('Live database blocked'))

def load(name,extra=None):
    spec=importlib.util.spec_from_file_location('isolated_'+name,ROOT/'database'/f'{name}.py')
    module=importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules,{'database.create_database':stub,**(extra or {})}):spec.loader.exec_module(module)
    return module

accounts=load('society_admin_account_db')
activity=load('admin_activity_db',{'database.society_admin_account_db':accounts})


class ManagerScopeTests(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory();self.addCleanup(temporary.cleanup)
        self.path=Path(temporary.name)/'society.db'
        self.addCleanup(session.clear_current_society);self.addCleanup(accounts.clear_active_admin_session)
        session.clear_current_society();accounts.clear_active_admin_session()
        for module in (accounts,activity):
            p=patch.object(module,'get_connection',self.connect);p.start();self.addCleanup(p.stop)
        p=patch.object(accounts,'PBKDF2_ITERATIONS',1000);p.start();self.addCleanup(p.stop)
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE society_admins(id INTEGER PRIMARY KEY AUTOINCREMENT,singleton_key INTEGER DEFAULT 1,
                    full_name TEXT,username TEXT,email TEXT,phone TEXT,password_hash TEXT,role TEXT,
                    account_status TEXT,failed_attempts INTEGER DEFAULT 0,
                    created_time TEXT DEFAULT CURRENT_TIMESTAMP,updated_time TEXT,last_login TEXT);
                CREATE TABLE admin_activity_logs(id INTEGER PRIMARY KEY AUTOINCREMENT,
                    admin_id INTEGER,admin_name TEXT,action_type TEXT,action_details TEXT,
                    target_type TEXT,target_id INTEGER,result TEXT,event_time TEXT,
                    FOREIGN KEY(admin_id) REFERENCES society_admins(id) ON DELETE SET NULL);
            ''')
        self.a=registry.initialize_societies(self.path,'A',self.path.parent/'backups')['society']['id']
        self.sql("INSERT INTO sentinel_societies(society_code,name,created_time) VALUES('SOC-B','B','now')")
        self.b=self.sql("SELECT id FROM sentinel_societies WHERE society_code='SOC-B'")[0][0]
        hashed=accounts.hash_admin_password('Manager1!')
        for sid,key,label in ((self.a,1,'OWN'),(self.b,2,'FOREIGN')):
            self.sql('INSERT INTO society_admins(id,singleton_key,full_name,username,email,phone,password_hash,role,account_status) VALUES(?,?,?,?,?,?,?,?,?)',
                     (key,key,label,'manager_'+label.lower(),'same@example.com','123',hashed,'SOCIETY_MANAGER','ACTIVE'))
            self.sql('INSERT INTO sentinel_society_managers(society_id,manager_id) VALUES(?,?)',(sid,key))
            self.map('society_admins',key,sid);session.set_current_society(sid)
            first=accounts.log_admin_activity(key,'PROFILE_UPDATE',label+' details','RESIDENT',key,'SUCCESS')
            second=accounts.log_admin_activity(key,'LOGIN',label+' old attempt',result='FAILED')
            self.sql("UPDATE admin_activity_logs SET event_time='2000-01-01 00:00:00' WHERE id=?",(second,))
            if key==1:self.aa,self.old_a=first,second
            else:self.bb,self.old_b=first,second
        session.set_current_society(self.a)
        self.system=accounts.log_admin_activity(None,'SYSTEM','OWN system',result='INFO',admin_name='System')

    def connect(self):
        conn=sqlite3.connect(self.path,timeout=30);conn.execute('PRAGMA foreign_keys=ON');return conn

    def sql(self,query,args=()):
        with closing(self.connect()) as conn,conn:return conn.execute(query,args).fetchall()

    def map(self,table,key,sid=None):
        self.sql('INSERT OR REPLACE INTO sentinel_society_records VALUES(?,?,?)',(table,str(key),sid or self.a))

    def reject_mapping(self):
        self.sql("CREATE TRIGGER reject_mapping BEFORE INSERT ON sentinel_society_records WHEN NEW.table_name='admin_activity_logs' BEGIN SELECT RAISE(ABORT,'mapping failure'); END")

    def own_session(self):
        status,data=accounts.verify_society_admin_login('manager_own','Manager1!');self.assertEqual(status,'SUCCESS');return data

    def test_login_email_and_username_resolve_selected_society(self):
        for login in ('MANAGER_OWN','SAME@example.com'):
            status,data=accounts.verify_society_admin_login(login,'Manager1!')
            self.assertEqual(status,'SUCCESS');self.assertEqual(data[0],1);self.assertEqual(len(data),7)
            self.assertNotIn('$',str(data))
        session.set_current_society(self.b)
        self.assertEqual(accounts.verify_society_admin_login('same@example.com','Manager1!')[1][0],2)

    def test_foreign_username_never_increments_failure_or_logs(self):
        before=self.sql('SELECT COUNT(*) FROM admin_activity_logs')[0][0]
        self.assertEqual(accounts.verify_society_admin_login('manager_foreign','wrong'),('INVALID_CREDENTIALS',None))
        self.assertEqual(self.sql('SELECT failed_attempts FROM society_admins WHERE id=2'),[(0,)])
        self.assertEqual(self.sql('SELECT COUNT(*) FROM admin_activity_logs')[0][0],before)

    def test_missing_context_and_inactive_society_reject_login_and_profile_reads(self):
        for mode in ('missing','inactive'):
            if mode=='missing':session.clear_current_society()
            else:
                session.set_current_society(self.a);self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
            self.assertEqual(accounts.verify_society_admin_login('manager_own','Manager1!'),('INVALID_CREDENTIALS',None))
            self.assertIsNone(accounts.get_society_admin(1));self.assertFalse(accounts.society_admin_exists())
            self.assertEqual(activity.get_all_admin_activities(),[])

    def test_unlinked_inactive_link_or_wrong_role_reject_login(self):
        for query,restore in (
            ("UPDATE sentinel_society_managers SET status='INACTIVE' WHERE manager_id=1","UPDATE sentinel_society_managers SET status='ACTIVE' WHERE manager_id=1"),
            ("UPDATE society_admins SET role='RESIDENT' WHERE id=1","UPDATE society_admins SET role='SOCIETY_MANAGER' WHERE id=1")):
            self.sql(query);self.assertEqual(accounts.verify_society_admin_login('manager_own','Manager1!')[0],'INVALID_CREDENTIALS');self.sql(restore)
        self.sql('DELETE FROM sentinel_society_managers WHERE manager_id=1')
        self.assertEqual(accounts.verify_society_admin_login('manager_own','Manager1!')[0],'INVALID_CREDENTIALS')

    def test_lockout_after_five_and_recovery_preserved(self):
        for i in range(5):
            status,data=accounts.verify_society_admin_login('manager_own','bad')
            self.assertEqual(status,'LOCKED' if i==4 else 'INVALID_CREDENTIALS')
        self.assertEqual(accounts.verify_society_admin_login('manager_own','Manager1!')[0],'LOCKED')
        self.assertTrue(accounts.unlock_society_admin_account(1))
        self.assertEqual(accounts.verify_society_admin_login('manager_own','Manager1!')[0],'SUCCESS')
        self.assertEqual(self.sql('SELECT failed_attempts FROM society_admins WHERE id=1'),[(0,)])

    def test_parallel_wrong_attempts_do_not_bypass_lockout(self):
        def attempt(_):
            session.set_current_society(self.a)
            try:return accounts.verify_society_admin_login('manager_own','bad')[0]
            finally:session.clear_current_society()
        with ThreadPoolExecutor(max_workers=6) as pool:results=list(pool.map(attempt,range(6)))
        self.assertEqual(self.sql('SELECT failed_attempts,account_status FROM society_admins WHERE id=1'),[(5,'LOCKED')])
        self.assertEqual(results.count('LOCKED'),2)

    def test_profile_reads_and_original_eleven_column_contract(self):
        row=accounts.get_society_admin();self.assertEqual(row[0],1);self.assertEqual(len(row),11)
        self.assertIsNone(accounts.get_society_admin(2));self.assertTrue(accounts.society_admin_exists())
        self.assertNotIn('pbkdf2',str(row))

    def test_foreign_profile_password_unlock_and_status_writes_denied(self):
        before=self.sql('SELECT * FROM society_admins WHERE id=2')
        self.assertFalse(accounts.update_society_admin_profile(2,'Changed','other'))
        self.assertEqual(accounts.change_society_admin_password(2,'Manager1!','Changed1!')[0],'NOT_FOUND')
        self.assertFalse(accounts.unlock_society_admin_account(2));self.assertFalse(accounts.set_society_admin_status(2,'INACTIVE'))
        self.assertEqual(before,self.sql('SELECT * FROM society_admins WHERE id=2'))

    def test_own_profile_password_status_and_hash_security_preserved(self):
        self.assertTrue(accounts.update_society_admin_profile(1,'New Name','new_user','own@example.com','987'))
        self.assertEqual(accounts.get_society_admin(1)[1:5],('New Name','new_user','own@example.com','987'))
        self.assertEqual(accounts.change_society_admin_password(1,'wrong','Changed1!')[0],'WRONG_PASSWORD')
        self.assertEqual(accounts.change_society_admin_password(1,'Manager1!','Changed1!')[0],'CHANGED')
        stored=self.sql('SELECT password_hash FROM society_admins WHERE id=1')[0][0]
        self.assertNotEqual(stored,'Changed1!');self.assertTrue(accounts.verify_admin_password('Changed1!',stored))
        self.assertTrue(accounts.set_society_admin_status(1,'INACTIVE'))
        self.assertEqual(accounts.verify_society_admin_login('new_user','Changed1!')[0],'INACTIVE')

    def test_session_bound_to_society_and_live_account_state(self):
        data=self.own_session();self.assertEqual(accounts.set_active_admin_session(data),data)
        session.set_current_society(self.b);self.assertIsNone(accounts.get_active_admin_session())
        self.assertIsNone(accounts.log_current_admin_activity('STALE'))
        session.set_current_society(self.a);self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1")
        self.assertIsNone(accounts.get_active_admin_session())
        self.assertIsNone(accounts.set_active_admin_session(data))

    def test_session_snapshot_uses_live_profile_and_foreign_session_rejected(self):
        data=self.own_session();spoof=(1,'Spoof Name',*data[2:])
        self.assertEqual(accounts.set_active_admin_session(spoof)[1],'OWN')
        self.sql("UPDATE society_admins SET full_name='Fresh Name' WHERE id=1")
        self.assertEqual(accounts.get_active_admin_session()[1],'Fresh Name')
        self.assertIsNone(accounts.set_active_admin_session((2,'FOREIGN','foreign','','','SOCIETY_MANAGER','ACTIVE')))
        self.assertIsNone(accounts.get_active_admin_session())

    def test_logger_record_and_mapping_commit_together(self):
        key=accounts.log_admin_activity(1,'CUSTOM','details','VISITOR',1,'DENIED')
        self.assertEqual(registry.get_record_society('admin_activity_logs',key,self.path),self.a)
        self.assertEqual(activity.get_admin_activity_by_id(key)[2:8],('OWN','CUSTOM','details','VISITOR',1,'DENIED'))
        self.reject_mapping();before=self.sql('SELECT COUNT(*) FROM admin_activity_logs')[0][0]
        with self.assertRaises(sqlite3.IntegrityError):accounts.log_admin_activity(1,'FAIL_MAPPING')
        self.assertEqual(self.sql('SELECT COUNT(*) FROM admin_activity_logs')[0][0],before)

    def test_logger_foreign_actor_or_missing_context_denied(self):
        with self.assertRaises(PermissionError):accounts.log_admin_activity(2,'FOREIGN')
        session.clear_current_society()
        with self.assertRaises(PermissionError):accounts.log_admin_activity(None,'SYSTEM')

    def test_login_audit_mapping_failure_rolls_back_failure_counter_and_success(self):
        self.reject_mapping()
        for password in ('wrong','Manager1!'):
            with self.assertRaises(sqlite3.IntegrityError):accounts.verify_society_admin_login('manager_own',password)
        self.assertEqual(self.sql('SELECT failed_attempts,last_login FROM society_admins WHERE id=1'),[(0,None)])

    def test_profile_and_password_audit_failure_roll_back_all_changes(self):
        self.reject_mapping();before=self.sql('SELECT * FROM society_admins WHERE id=1')
        with self.assertRaises(sqlite3.IntegrityError):accounts.update_society_admin_profile(1,'Changed','changed')
        with self.assertRaises(sqlite3.IntegrityError):accounts.change_society_admin_password(1,'Manager1!','Changed1!')
        self.assertEqual(before,self.sql('SELECT * FROM society_admins WHERE id=1'))

    def test_logout_and_current_session_audit_keep_alias_contracts(self):
        data=self.own_session();accounts.set_active_admin_session(data)
        key=accounts.log_current_admin_activity('VIEW','Opened history');self.assertEqual(activity.get_admin_activity_by_id(key)[3],'VIEW')
        key=accounts.log_society_admin_logout(data);self.assertEqual(activity.get_admin_activity_by_id(key)[3],'LOGOUT')
        accounts.clear_active_admin_session();self.assertIsNone(accounts.safe_log_current_admin_activity('VIEW'))
        self.assertIs(accounts.verify_admin_login,accounts.verify_society_admin_login)
        self.assertIs(activity.create_admin_activity,accounts.log_admin_activity)

    def test_activity_lists_counts_and_nine_column_format(self):
        rows=activity.get_all_admin_activities();self.assertEqual({r[0] for r in rows},{self.aa,self.old_a,self.system})
        self.assertTrue(all(len(r)==9 for r in rows))
        self.assertIsNone(activity.get_admin_activity_by_id(self.bb))
        self.assertEqual(activity.admin_activity_counts(),{'ALL':3,'TODAY':2,'SUCCESS':1,'FAILED':1,'DENIED':0,'LOGIN':1})
        self.assertEqual(activity.total_admin_activities(),3);self.assertEqual(activity.todays_admin_activity_count(),2)
        self.assertEqual(set(activity.get_admin_action_types()),{'PROFILE_UPDATE','LOGIN','SYSTEM'})

    def test_activity_combined_filters_dates_and_validation(self):
        self.assertEqual([r[0] for r in activity.get_admin_activities(action_type='login',result='FAILED',date_to='2001-01-01')],[self.old_a])
        self.assertEqual(activity.get_admin_activity_history(2),[])
        self.assertEqual(len(activity.get_todays_admin_activities()),2)
        self.assertEqual(len(activity.get_all_admin_activities(limit=1)),1)
        for kwargs in ({'date_from':'bad'},{'date_from':'2020-01-02','date_to':'2020-01-01'},{'limit':0},{'result':'BAD'}):
            with self.assertRaises(ValueError):activity.get_admin_activities(**kwargs)

    def test_all_keyword_or_branches_scoped(self):
        for column in ('admin_name','action_type','action_details','target_type'):
            old=self.sql(f'SELECT {column} FROM admin_activity_logs WHERE id=?',(self.bb,))[0][0]
            self.sql(f'UPDATE admin_activity_logs SET {column}=? WHERE id=?',('FOREIGN_MARKER',self.bb))
            self.assertEqual(activity.search_admin_activities('FOREIGN_MARKER'),[])
            self.sql(f'UPDATE admin_activity_logs SET {column}=? WHERE id=?',(old,self.bb))
        self.sql('UPDATE admin_activity_logs SET target_id=999999 WHERE id=?',(self.bb,))
        self.assertEqual(activity.search_admin_activities('999999'),[])
        self.assertEqual(activity.search_admin_activities('FOREIGN'),[])

    def test_foreign_unmapped_and_mixed_actor_rows_hidden(self):
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='admin_activity_logs' AND record_key=?",(str(self.aa),))
        self.assertIsNone(activity.get_admin_activity_by_id(self.aa))
        self.sql('UPDATE admin_activity_logs SET admin_id=2 WHERE id=?',(self.old_a,))
        self.assertIsNone(activity.get_admin_activity_by_id(self.old_a))
        self.assertEqual(activity.admin_activity_counts()['ALL'],1)

    def test_deleted_actor_audit_snapshot_preserved(self):
        self.sql('DELETE FROM sentinel_society_managers WHERE manager_id=1')
        self.sql('DELETE FROM society_admins WHERE id=1')
        self.assertEqual(activity.get_admin_activity_by_id(self.aa)[2],'OWN')

    def test_single_delete_and_bulk_retention_preserve_foreign_records(self):
        self.assertFalse(activity.delete_admin_activity(self.bb))
        self.assertEqual(activity.delete_admin_activities_before('2001-01-01'),1)
        self.assertIsNotNone(self.sql('SELECT id FROM admin_activity_logs WHERE id=?',(self.old_b,)))
        self.assertIsNone(registry.get_record_society('admin_activity_logs',self.old_a,self.path))
        self.assertEqual(activity.clear_admin_activity_history(2),0)
        self.assertEqual(activity.clear_admin_activity_history(1),1)
        self.assertEqual(activity.admin_activity_counts()['ALL'],1)

    def test_retention_mapping_failure_rolls_back_deleted_record(self):
        self.sql("CREATE TRIGGER reject_delete BEFORE DELETE ON sentinel_society_records WHEN OLD.table_name='admin_activity_logs' BEGIN SELECT RAISE(ABORT,'mapping deletion failure'); END")
        with self.assertRaises(sqlite3.IntegrityError):activity.delete_admin_activity(self.aa)
        with self.assertRaises(sqlite3.IntegrityError):activity.delete_admin_activities_before('2001-01-01')
        self.assertIsNotNone(activity.get_admin_activity_by_id(self.aa));self.assertIsNotNone(activity.get_admin_activity_by_id(self.old_a))

    def test_missing_context_cannot_delete_logs(self):
        session.clear_current_society()
        for function,args in ((activity.delete_admin_activity,(self.aa,)),(activity.delete_admin_activities_before,('2001-01-01',)),(activity.clear_admin_activity_history,(1,))):
            with self.assertRaises(PermissionError):function(*args)

    def sole_empty_society(self):
        self.sql('DELETE FROM admin_activity_logs');self.sql('DELETE FROM sentinel_society_managers')
        self.sql('DELETE FROM sentinel_society_records');self.sql('DELETE FROM society_admins')
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,));session.set_current_society(self.a)

    def test_legacy_first_account_setup_links_owner_and_preserves_create_contract(self):
        self.sole_empty_society();status,key=accounts.create_society_admin('First Manager','first','Manager1!')
        self.assertEqual(status,'CREATED')
        self.assertEqual(registry.get_record_society('society_admins',key,self.path),self.a)
        self.assertEqual(accounts.get_society_admin()[0],key)
        self.assertEqual(accounts.create_society_admin('Second','second','Manager1!')[0],'EXISTS')
        self.assertEqual(activity.get_all_admin_activities()[0][3],'ACCOUNT_CREATED')

    def test_setup_mapping_failure_rolls_back_account_and_manager_link(self):
        self.sole_empty_society();self.reject_mapping()
        with self.assertRaises(sqlite3.IntegrityError):accounts.create_society_admin('First Manager','first','Manager1!')
        self.assertEqual(self.sql('SELECT * FROM society_admins'),[]);self.assertEqual(self.sql('SELECT * FROM sentinel_society_managers'),[])

    def test_setup_does_not_enable_multiple_societies_or_missing_context(self):
        self.assertEqual(accounts.create_society_admin('New','new_user','Manager1!')[0],'INVALID')
        session.clear_current_society();self.assertEqual(accounts.create_society_admin('New','new_user','Manager1!')[0],'INVALID')

    def test_sole_legacy_unmapped_audit_bridge_keeps_snapshot_without_adoption(self):
        self.sql('DELETE FROM admin_activity_logs WHERE admin_id=2')
        self.sql('DELETE FROM sentinel_society_managers WHERE manager_id=2')
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,))
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='admin_activity_logs' AND record_key=?",(str(self.aa),))
        self.assertIsNotNone(activity.get_admin_activity_by_id(self.aa))
        self.assertIsNone(registry.get_record_society('admin_activity_logs',self.aa,self.path))

    def test_original_password_and_status_validation_preserved(self):
        self.assertEqual(accounts.create_society_admin('','short','bad')[0],'INVALID')
        self.assertFalse(accounts.validate_admin_password('weak')[0])
        self.assertFalse(accounts.verify_admin_password('x','malformed'))
        self.assertEqual(accounts.change_society_admin_password(1,'Manager1!','bad')[0],'INVALID')
        with self.assertRaises(ValueError):accounts.set_society_admin_status(1,'BAD')
        with self.assertRaises(ValueError):accounts.log_admin_activity(1,'')

    def ui(self,names):
        tree=ast.parse((ROOT/'pages/admin_activity.py').read_text(encoding='utf-8-sig'))
        cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='AdminActivityPage')
        node=ast.ClassDef(name=cls.name,bases=[],keywords=[],body=[n for n in cls.body if isinstance(n,ast.FunctionDef) and n.name in names|{'_require_manager_access'}],decorator_list=[])
        context={'get_current_society':session.get_current_society,'get_society_admin':accounts.get_society_admin,
          '_session_value':lambda data,key,index=None,default=None:data[index] if index is not None and len(data)>index else default,
          'get_admin_activity_by_id':activity.get_admin_activity_by_id,'get_admin_activities':activity.get_admin_activities,
          'delete_admin_activity':activity.delete_admin_activity,'admin_activity_counts':activity.admin_activity_counts,
          'csv':csv,'datetime':datetime,'messagebox':Mock(),'filedialog':Mock()}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'actual_admin_activity','exec'),context)
        obj=context['AdminActivityPage']();obj.admin_session=(1,'OWN','manager_own','same@example.com','123','SOCIETY_MANAGER','ACTIVE')
        obj.activity_society_id=self.a;obj.loaded_activities=activity.get_all_admin_activities()
        obj._filter_values=lambda:{};obj.load_activities=Mock() if 'load_activities' not in names else obj.load_activities
        return obj,context

    def test_actual_page_csv_fresh_rows_exclude_foreign_cached_data(self):
        obj,c=self.ui({'export_csv'});obj.loaded_activities.append(self.sql('SELECT * FROM admin_activity_logs WHERE id=?',(self.bb,))[0])
        path=self.path.parent/'audit.csv';c['filedialog'].asksaveasfilename.return_value=str(path)
        obj.export_csv();self.assertNotIn('FOREIGN',path.read_text(encoding='utf-8-sig'));c['messagebox'].showerror.assert_not_called()

    def test_actual_page_csv_switch_during_dialog_writes_nothing(self):
        obj,c=self.ui({'export_csv'});path=self.path.parent/'denied.csv'
        def choose(**kwargs):session.set_current_society(self.b);return str(path)
        c['filedialog'].asksaveasfilename.side_effect=choose;obj.export_csv()
        self.assertFalse(path.exists());c['messagebox'].showerror.assert_called_once()

    def test_actual_page_details_rechecks_foreign_record_before_window(self):
        obj,c=self.ui({'show_activity_details'});obj.show_activity_details((self.bb,))
        c['messagebox'].showerror.assert_called_once()

    def test_actual_page_disabled_manager_cannot_delete_after_confirmation(self):
        obj,c=self.ui({'remove_activity'})
        def confirm(*args,**kwargs):self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1");return True
        c['messagebox'].askyesno.side_effect=confirm;obj.remove_activity(self.aa)
        self.assertIsNotNone(activity.get_admin_activity_by_id(self.aa));c['messagebox'].showerror.assert_called_once()

    def test_actual_page_failed_load_clears_counts_and_cached_rows(self):
        obj,c=self.ui({'load_activities'})
        obj.activity_container=Mock();obj.activity_container.winfo_children.return_value=[]
        obj.stat_value_labels={'ALL':Mock()};obj.result_summary=Mock();obj._show_empty_state=Mock()
        session.set_current_society(self.b);obj.load_activities()
        self.assertEqual(obj.loaded_activities,[]);obj.stat_value_labels['ALL'].configure.assert_called_with(text='0')

    def test_first_run_bootstrap_without_context_creates_only_sole_legacy_manager(self):
        self.sole_empty_society();session.clear_current_society()
        self.assertFalse(accounts.installation_has_manager())
        status,key=accounts.create_society_admin('First Manager','first','Manager1!')
        self.assertEqual(status,'CREATED');self.assertIsNone(session.get_current_society())
        self.assertTrue(accounts.installation_has_manager());self.assertFalse(accounts.society_admin_exists())
        self.assertIsNone(accounts.get_society_admin(key))
        session.set_current_society(self.a)
        self.assertEqual(accounts.get_society_admin(key)[1],'First Manager')
        self.assertEqual(activity.get_all_admin_activities()[0][3],'ACCOUNT_CREATED')

    def test_bootstrap_failure_clears_temporary_context_and_rolls_back(self):
        self.sole_empty_society();session.clear_current_society();self.reject_mapping()
        with self.assertRaises(sqlite3.IntegrityError):accounts.create_society_admin('First Manager','first','Manager1!')
        self.assertIsNone(session.get_current_society());self.assertFalse(accounts.installation_has_manager())
        self.assertEqual(self.sql('SELECT * FROM sentinel_society_managers'),[])

    def test_actual_main_startup_presence_check_does_not_authenticate_manager(self):
        tree=ast.parse((ROOT/'main.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='start_secure_application')
        context={'installation_has_manager':accounts.installation_has_manager,'show_society_selection':Mock(),
                 'show_manager_setup':Mock(),'messagebox':Mock()}
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'actual_startup','exec'),context)
        session.clear_current_society();context['start_secure_application']()
        context['show_society_selection'].assert_called_once();context['show_manager_setup'].assert_not_called()
        self.assertIsNone(accounts.get_active_admin_session())
        self.sole_empty_society();session.clear_current_society();context['start_secure_application']()
        context['show_manager_setup'].assert_called_once()


if __name__=='__main__':unittest.main()
