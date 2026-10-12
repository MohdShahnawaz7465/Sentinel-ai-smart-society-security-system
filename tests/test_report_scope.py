"""Disposable two-society report, actual dashboard and export regression tests."""
import ast
import csv
import importlib.util
import sys
import types
import unittest
from contextlib import closing
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, MagicMock, patch
import test_staff_profile_attendance_scope as fixture
from database import society_session as session
from database.report_scope import report_condition

ROOT=Path(__file__).resolve().parents[1]
stub=types.ModuleType('database.create_database')
stub.get_connection=lambda:(_ for _ in ()).throw(AssertionError('Live database blocked'))
spec=importlib.util.spec_from_file_location('isolated_report_db',ROOT/'database/report_db.py')
reports=importlib.util.module_from_spec(spec)
with patch.dict(sys.modules,{'database.create_database':stub}):spec.loader.exec_module(reports)


def actual_class(rel, class_name, names, context):
    tree=ast.parse((ROOT/rel).read_text(encoding='utf-8-sig'))
    old=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name==class_name)
    node=ast.ClassDef(name=class_name,bases=[],keywords=[],body=[n for n in old.body if isinstance(n,ast.FunctionDef) and n.name in names],decorator_list=[])
    code=ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[]))
    exec(compile(code,str(ROOT/rel),'exec'),context)
    return context[class_name]


class ReportScopeTests(unittest.TestCase):
    connect=fixture.StaffProfileAttendanceScopeTests.connect
    sql=fixture.StaffProfileAttendanceScopeTests.sql
    map=fixture.StaffProfileAttendanceScopeTests.map

    def setUp(self):
        fixture.StaffProfileAttendanceScopeTests.setUp(self)
        self.today=date.today().isoformat();self.old=(date.today()-timedelta(days=90)).isoformat()
        with closing(self.connect()) as conn:
            conn.executescript('''
                CREATE TABLE residents(id INTEGER PRIMARY KEY,name TEXT,status TEXT,flat_number TEXT);
                CREATE TABLE family_members(id INTEGER PRIMARY KEY,resident_id INTEGER,status TEXT);
                CREATE TABLE visitors(id INTEGER PRIMARY KEY,name TEXT,status TEXT);
                CREATE TABLE face_logs(id INTEGER PRIMARY KEY,person_type TEXT,person_id INTEGER,entry_time TEXT);
                CREATE TABLE visit_logs(id INTEGER PRIMARY KEY,visitor_id INTEGER,entry_time TEXT,status TEXT,exit_time TEXT);
                CREATE TABLE security_events(id INTEGER PRIMARY KEY,person_type TEXT,person_id INTEGER,person_name TEXT,status TEXT,event_time TEXT);
                CREATE TABLE society_complaints(id INTEGER PRIMARY KEY,resident_id INTEGER,assigned_staff_id INTEGER,
                    assigned_to_type TEXT,assigned_to_id INTEGER,flat_number TEXT,created_time TEXT,resolved_time TEXT);
                CREATE TABLE maintenance_bills(id INTEGER PRIMARY KEY,resident_id INTEGER,total_amount REAL,created_time TEXT);
                CREATE TABLE maintenance_payments(id INTEGER PRIMARY KEY,bill_id INTEGER,resident_id INTEGER,
                    amount REAL,submitted_time TEXT,payment_status TEXT,transaction_reference TEXT);
                CREATE TABLE emergency_sos_requests(id INTEGER PRIMARY KEY,reporter_type TEXT,reporter_id INTEGER,
                    reporter_name TEXT,assigned_staff_group TEXT,assigned_staff_id INTEGER,status TEXT,created_time TEXT,resolved_time TEXT);
                CREATE TABLE society_admins(id INTEGER PRIMARY KEY,full_name TEXT,role TEXT,account_status TEXT);
                CREATE TABLE admin_activity_logs(id INTEGER PRIMARY KEY,admin_id INTEGER,admin_name TEXT,action_type TEXT,event_time TEXT);
                CREATE TABLE visitor_visit_requests(id INTEGER PRIMARY KEY,visitor_id INTEGER,resident_id INTEGER,approval_status TEXT);
                CREATE TABLE resident_update_requests(id INTEGER PRIMARY KEY,resident_id INTEGER,request_status TEXT);
                CREATE TABLE security_gates(id INTEGER PRIMARY KEY,name TEXT);
                CREATE TABLE security_staff_shifts(id INTEGER PRIMARY KEY,staff_id INTEGER,gate_id INTEGER,shift_status TEXT);
                CREATE TABLE security_incidents(id INTEGER PRIMARY KEY,staff_id INTEGER,gate_id INTEGER,incident_status TEXT);
                CREATE TABLE patrol_routes(id INTEGER PRIMARY KEY,name TEXT);
                CREATE TABLE patrol_assignments(id INTEGER PRIMARY KEY,staff_id INTEGER,route_id INTEGER,patrol_status TEXT);
                ALTER TABLE service_work_orders ADD COLUMN resident_id INTEGER;
                ALTER TABLE service_work_orders ADD COLUMN complaint_id INTEGER;
                ALTER TABLE service_work_orders ADD COLUMN resident_confirmation TEXT;
                ALTER TABLE service_work_orders ADD COLUMN manager_approval TEXT;
            ''')
        tables=('residents','family_members','visitors','face_logs','visit_logs','security_events','society_complaints',
                'maintenance_bills','maintenance_payments','emergency_sos_requests','admin_activity_logs','visitor_visit_requests',
                'resident_update_requests','security_gates','security_staff_shifts','security_incidents','patrol_routes','patrol_assignments','service_work_orders')
        for sid,key in ((self.a,1),(self.b,2)):
            label='OWN' if key==1 else 'FOREIGN'
            data={
              'residents':(key,label,'Active','101'),'family_members':(key,key,'Active'),'visitors':(key,label,'Registered'),
              'face_logs':(key,'Resident',key,self.today),'visit_logs':(key,key,self.today,'IN',None),
              'security_events':(key,'Unknown',None,label,'ALERT',self.today),
              'society_complaints':(key,key,None,None,None,'101',self.today,self.today),
              'maintenance_bills':(key,key,100*key,self.today),
              'maintenance_payments':(key,key,key,40*key,self.today,'VERIFIED',label),
              'emergency_sos_requests':(key,'RESIDENT',key,label,None,None,'CLOSED',self.today,self.today),
              'admin_activity_logs':(key,key,label,'REPORT',self.today),'visitor_visit_requests':(key,key,key,'PENDING'),
              'resident_update_requests':(key,key,'PENDING'),'security_gates':(key,label),
              'security_staff_shifts':(key,key,key,'ON_DUTY'),'security_incidents':(key,key,key,'OPEN'),
              'patrol_routes':(key,label),'patrol_assignments':(key,key,key,'ASSIGNED')}
            for table,values in data.items():self.sql(f"INSERT INTO {table} VALUES({','.join('?' for _ in values)})",values)
            self.sql('INSERT INTO society_admins VALUES(?,?,?,?)',(key,label,'SOCIETY_MANAGER','ACTIVE'))
            self.sql('INSERT INTO sentinel_society_managers(society_id,manager_id) VALUES(?,?)',(sid,key))
            self.sql('INSERT INTO service_work_orders(id,society_visit_id,staff_group,staff_id,flat_number,work_type,status,resident_id,complaint_id,resident_confirmation,manager_approval) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (key,key,'SERVICE_STAFF',key,'101','REPAIR','SUBMITTED',key,key,'PENDING','PENDING'))
            for table in tables:self.map(table,key,sid)
        self.sql('UPDATE security_staff_activity_logs SET event_time=?',(self.today,))
        self.sql('INSERT INTO maintenance_payments VALUES(3,1,1,10,?,?,?)',(self.old,'PENDING','OWN pending'));self.map('maintenance_payments',3)
        self.sql('INSERT INTO security_events VALUES(3,?,?,?,?,?)',('Resident',1,'OWN resident','IN',self.today));self.map('security_events',3)
        patcher=patch.object(reports,'get_connection',self.connect);patcher.start();self.addCleanup(patcher.stop)
        session.set_current_society(self.a)

    def summary(self):return reports.get_manager_report_summary(self.today,self.today,'CUSTOM')

    def count(self,table):
        with closing(self.connect()) as conn:
            return conn.execute(f'SELECT COUNT(*) FROM {table} WHERE {report_condition(conn,table)}').fetchone()[0]

    def test_summary_metrics_and_original_contract(self):
        s=self.summary()
        expected={'ACTIVE_RESIDENTS':1,'VISITOR_ENTRIES':1,'RESIDENT_ENTRIES':1,'TOTAL_ENTRIES':2,
          'SECURITY_ALERTS':2,'UNKNOWN_DETECTIONS':1,'COMPLAINTS_RAISED':1,'COMPLAINTS_RESOLVED':1,
          'MAINTENANCE_BILLED':100.0,'MAINTENANCE_COLLECTED':40.0,'PENDING_PAYMENTS':1,
          'SOS_RAISED':1,'SOS_RESOLVED':1,'STAFF_ACTIONS':1}
        self.assertEqual(set(s),set(expected)|{'START_DATE','END_DATE'})
        for key,value in expected.items():self.assertEqual(s[key],value,key)
        self.assertEqual((s['START_DATE'],s['END_DATE']),(self.today,self.today))

    def test_two_societies_same_dates_choose_correct_totals(self):
        session.set_current_society(self.b);s=self.summary()
        self.assertEqual(s['MAINTENANCE_BILLED'],200);self.assertEqual(s['MAINTENANCE_COLLECTED'],80)
        self.assertEqual(s['SECURITY_ALERTS'],1);self.assertEqual(s['PENDING_PAYMENTS'],0)
        self.assertTrue(all('OWN' not in r['name'] for r in reports.get_recent_report_activity(self.today,self.today)))

    def test_daily_zeros_order_and_original_contract(self):
        rows=reports.get_daily_entry_report((date.today()-timedelta(days=2)).isoformat(),self.today)
        self.assertEqual(len(rows),3);self.assertEqual(rows[0]['total_entries'],0)
        self.assertEqual(rows[-1],{'date':self.today,'resident_entries':1,'visitor_entries':1,'total_entries':2})
        self.assertEqual([r['date'] for r in rows],sorted(r['date'] for r in rows))

    def test_recent_activity_all_sources_order_limit_and_contract(self):
        rows=reports.get_recent_report_activity(self.today,self.today)
        self.assertEqual({r['activity_type'] for r in rows},{'SECURITY','SOS','PAYMENT','STAFF','MANAGER'})
        self.assertTrue(all('FOREIGN' not in r['name'] and ' B' not in r['name'] for r in rows))
        self.assertTrue(all(set(r)=={'event_time','activity_type','name','status'} for r in rows))
        self.assertEqual(len(reports.get_recent_report_activity(self.today,self.today,2)),2)
        self.assertEqual(len(reports.get_recent_report_activity(self.today,self.today,0)),1)
        self.assertEqual([r['event_time'] for r in rows],sorted((r['event_time'] for r in rows),reverse=True))

    def test_missing_context_and_inactive_society_fail_closed(self):
        for state in ('missing','inactive'):
            if state=='missing':session.clear_current_society()
            else:
                session.set_current_society(self.a);self.sql("UPDATE sentinel_societies SET status='INACTIVE' WHERE id=?",(self.a,))
            s=self.summary();self.assertTrue(all(v==0 for k,v in s.items() if k not in ('START_DATE','END_DATE')))
            self.assertEqual(reports.get_recent_report_activity(self.today,self.today),[])
            self.assertEqual(reports.get_daily_entry_report(self.today,self.today)[0]['total_entries'],0)
            with self.assertRaises(PermissionError):reports.get_authorized_manager_report(1)

    def test_manager_active_link_and_role_rechecked(self):
        with self.assertRaises(PermissionError):reports.get_authorized_manager_report(2)
        for query in ("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1",
                      "UPDATE society_admins SET role='RESIDENT' WHERE id=1",
                      'DELETE FROM sentinel_society_managers WHERE manager_id=1'):
            self.sql(query)
            with self.assertRaises(PermissionError):reports.get_authorized_manager_report(1)
            self.sql("UPDATE society_admins SET account_status='ACTIVE',role='SOCIETY_MANAGER' WHERE id=1")

    def test_missing_root_maps_hidden_without_adoption(self):
        before=self.sql('SELECT COUNT(*) FROM sentinel_society_records')[0][0]
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visit_logs' AND record_key='1'")
        self.assertEqual(self.summary()['VISITOR_ENTRIES'],0)
        self.assertEqual(self.sql('SELECT COUNT(*) FROM sentinel_society_records')[0][0],before-1)

    def test_mixed_bill_resident_and_request_parents_hidden(self):
        self.sql('UPDATE maintenance_bills SET resident_id=2 WHERE id=1')
        self.sql('UPDATE visitor_visit_requests SET visitor_id=2 WHERE id=1')
        self.sql('UPDATE resident_update_requests SET resident_id=2 WHERE id=1')
        s=self.summary()
        for key in ('MAINTENANCE_BILLED','MAINTENANCE_COLLECTED','PENDING_PAYMENTS'):self.assertEqual(s[key],0)
        self.assertEqual(self.count('visitor_visit_requests'),0);self.assertEqual(self.count('resident_update_requests'),0)

    def test_mismatched_payment_bill_resident_hidden(self):
        self.sql('UPDATE maintenance_payments SET resident_id=2 WHERE id=1')
        self.assertEqual(self.summary()['MAINTENANCE_COLLECTED'],0)
        self.assertNotIn('OWN',[r['name'] for r in reports.get_recent_report_activity(self.today,self.today) if r['activity_type']=='PAYMENT'])

    def test_foreign_face_identity_and_household_hidden(self):
        self.sql("UPDATE face_logs SET person_type='Family Member',person_id=1 WHERE id=1")
        self.assertEqual(self.summary()['RESIDENT_ENTRIES'],1)
        self.sql('UPDATE family_members SET resident_id=2 WHERE id=1')
        self.assertEqual(self.summary()['RESIDENT_ENTRIES'],0);self.assertEqual(self.count('family_members'),0)
        self.sql("UPDATE face_logs SET person_type='Resident',person_id=2 WHERE id=1")
        self.assertEqual(self.summary()['RESIDENT_ENTRIES'],0)

    def test_deleted_historical_identity_preserved(self):
        self.sql('DELETE FROM residents WHERE id=1')
        self.assertEqual(self.summary()['RESIDENT_ENTRIES'],1);self.assertEqual(self.summary()['ACTIVE_RESIDENTS'],0)

    def test_foreign_security_identity_hides_event(self):
        self.sql('UPDATE security_events SET person_id=2 WHERE id=3')
        self.assertEqual(self.summary()['SECURITY_ALERTS'],1)

    def test_staff_and_manager_audit_actor_scope(self):
        self.sql('UPDATE security_staff_activity_logs SET staff_id=2 WHERE id=?',(self.la,))
        self.sql('UPDATE admin_activity_logs SET admin_id=2 WHERE id=1')
        self.assertEqual(self.summary()['STAFF_ACTIONS'],0)
        self.assertFalse(any(r['activity_type'] in ('STAFF','MANAGER') for r in reports.get_recent_report_activity(self.today,self.today)))

    def test_foreign_sos_and_complaint_reporter_hidden(self):
        self.sql('UPDATE emergency_sos_requests SET reporter_id=2 WHERE id=1')
        self.sql('UPDATE society_complaints SET resident_id=2 WHERE id=1')
        self.assertEqual(self.summary()['SOS_RAISED'],0);self.assertEqual(self.summary()['COMPLAINTS_RAISED'],0)

    def test_date_status_and_active_resident_filters_preserved(self):
        self.sql("UPDATE residents SET status='Inactive' WHERE id=1")
        self.sql("UPDATE maintenance_payments SET payment_status='REJECTED' WHERE id=1")
        self.sql('UPDATE visit_logs SET entry_time=? WHERE id=1',(self.old,))
        s=self.summary()
        for key in ('ACTIVE_RESIDENTS','VISITOR_ENTRIES','MAINTENANCE_COLLECTED'):self.assertEqual(s[key],0)
        self.assertEqual(s['PENDING_PAYMENTS'],1)

    def test_optional_modules_and_legacy_complaint_table(self):
        self.sql('DROP TABLE maintenance_payments');self.sql('DROP TABLE emergency_sos_requests');self.sql('DROP TABLE society_complaints')
        self.sql('CREATE TABLE complaints(id INTEGER PRIMARY KEY,resident_id INTEGER,created_time TEXT,resolved_time TEXT)')
        for key,sid in ((1,self.a),(2,self.b)):
            self.sql('INSERT INTO complaints VALUES(?,?,?,?)',(key,key,self.today,self.today));self.map('complaints',key,sid)
        s=self.summary();self.assertEqual(s['SOS_RAISED'],0);self.assertEqual(s['MAINTENANCE_COLLECTED'],0)
        self.assertEqual(s['COMPLAINTS_RAISED'],1)
        self.sql('DROP TABLE complaints');self.sql('CREATE TABLE society_complaints(id INTEGER PRIMARY KEY,created_time TEXT)')
        self.sql('INSERT INTO society_complaints VALUES(1,?)',(self.today,))
        self.assertEqual(self.summary()['COMPLAINTS_RAISED'],0)

    def test_missing_registry_does_not_expose_global_rows(self):
        self.sql('DROP TABLE sentinel_society_records')
        self.assertEqual(self.summary()['TOTAL_ENTRIES'],0);self.assertEqual(reports.get_recent_report_activity(self.today,self.today),[])

    def test_sole_legacy_bridge_reads_logs_without_claiming(self):
        self.sql('DELETE FROM sentinel_society_managers WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_society_records WHERE society_id=?',(self.b,))
        self.sql('DELETE FROM sentinel_societies WHERE id=?',(self.b,));self.sql('DELETE FROM visit_logs WHERE id=2')
        self.sql("DELETE FROM sentinel_society_records WHERE table_name='visit_logs' AND record_key='1'")
        self.assertEqual(self.summary()['VISITOR_ENTRIES'],1)
        self.assertEqual(self.sql("SELECT * FROM sentinel_society_records WHERE table_name='visit_logs' AND record_key='1'"),[])

    def test_all_report_sections_share_one_read_snapshot(self):
        self.sql('PRAGMA journal_mode=WAL');daily=reports._daily_on
        def concurrent_change(conn,start,end):
            self.sql('DELETE FROM visit_logs WHERE id=1');return daily(conn,start,end)
        with patch.object(reports,'_daily_on',side_effect=concurrent_change):
            result=reports.get_authorized_manager_report(1,self.today,self.today,'CUSTOM')
        self.assertEqual(result['summary']['VISITOR_ENTRIES'],1);self.assertEqual(result['daily_entries'][0]['visitor_entries'],1)
        self.assertEqual(self.summary()['VISITOR_ENTRIES'],0)

    def test_reads_never_write_ownership(self):
        before=self.sql('SELECT * FROM sentinel_society_records ORDER BY table_name,record_key')
        reports.get_complete_manager_report(self.today,self.today,'CUSTOM');reports.get_authorized_manager_report(1,self.today,self.today,'CUSTOM')
        self.assertEqual(before,self.sql('SELECT * FROM sentinel_society_records ORDER BY table_name,record_key'))

    def test_date_validation_and_periods_preserved(self):
        for period in reports.REPORT_PERIODS[:-1]:
            start,end=reports.normalize_date_range(period=period);self.assertLessEqual(start,end)
        with self.assertRaises(ValueError):reports.normalize_date_range('bad',self.today,'CUSTOM')
        with self.assertRaises(ValueError):reports.normalize_date_range(self.today,self.old,'CUSTOM')

    def test_unknown_sql_identifier_rejected(self):
        with closing(self.connect()) as conn:
            with self.assertRaises(ValueError):report_condition(conn,'residents; DROP TABLE residents')

    def modern(self):
        context={'get_connection':self.connect,'report_condition':report_condition}
        cls=actual_class('ui/modern_dashboard.py','ModernDashboard',{'_table_exists','_table_columns','_safe_count','get_manager_summary'},context)
        return cls()

    def test_actual_modern_dashboard_operation_counts(self):
        s=self.modern().get_manager_summary()
        self.assertEqual(s,{'VISITORS_INSIDE':1,'VISITOR_REQUESTS':1,'PROFILE_REQUESTS':1,'STAFF_ON_DUTY':1,
          'ACTIVE_INCIDENTS':1,'ACTIVE_PATROLS':1,'SOCIETY_STAFF_INSIDE':1,'ACTIVE_WORK_ORDERS':1,
          'WORK_AWAITING_RESIDENT':1,'WORK_AWAITING_APPROVAL':0})
        session.clear_current_society();self.assertTrue(all(v==0 for v in self.modern().get_manager_summary().values()))

    def test_actual_dashboard_mixed_gate_route_and_work_hidden(self):
        self.sql('UPDATE security_staff_shifts SET gate_id=2 WHERE id=1')
        self.sql('UPDATE patrol_assignments SET route_id=2 WHERE id=1')
        self.sql('UPDATE service_work_orders SET society_visit_id=2 WHERE id=1')
        s=self.modern().get_manager_summary()
        for key in ('STAFF_ON_DUTY','ACTIVE_PATROLS','ACTIVE_WORK_ORDERS','WORK_AWAITING_RESIDENT'):self.assertEqual(s[key],0)

    def ui(self,names):
        dialogs=Mock();dialogs.asksaveasfilename.return_value=str(self.path.parent/'report.csv');messages=Mock()
        context={'get_current_society':session.get_current_society,'get_authorized_manager_report':reports.get_authorized_manager_report,
                 'filedialog':dialogs,'messagebox':messages,'csv':csv,'datetime':datetime,'Path':Path}
        cls=actual_class('pages/manager_reports.py','ManagerReportsPage',names|{'_fresh_export_report','_default_filename'},context)
        obj=cls();obj.manager_id=1;obj.manager_name='Own Manager';obj.report_society_id=self.a
        obj.report_data=reports.get_complete_manager_report(self.today,self.today,'CUSTOM');obj._log_export=Mock()
        return obj,dialogs,messages

    def test_actual_csv_reloads_and_excludes_cached_foreign_data(self):
        obj,dialogs,messages=self.ui({'export_csv'})
        obj.report_data['recent_activity'].append({'event_time':self.today,'activity_type':'MANAGER','name':'FOREIGN SECRET','status':'PRIVATE'})
        obj.export_csv();content=Path(dialogs.asksaveasfilename.return_value).read_text(encoding='utf-8-sig')
        self.assertNotIn('FOREIGN',content);self.assertIn('Resident Entries',content)
        obj._log_export.assert_called_once();messages.showerror.assert_not_called()

    def test_actual_csv_society_switch_in_dialog_denied(self):
        obj,dialogs,messages=self.ui({'export_csv'});path=self.path.parent/'denied.csv'
        def choose(**kwargs):session.set_current_society(self.b);return str(path)
        dialogs.asksaveasfilename.side_effect=choose;obj.export_csv()
        self.assertFalse(path.exists());obj._log_export.assert_not_called();messages.showerror.assert_called_once()

    def test_actual_csv_manager_disabled_after_dialog_denied(self):
        obj,dialogs,messages=self.ui({'export_csv'});path=self.path.parent/'denied.csv'
        def choose(**kwargs):self.sql("UPDATE society_admins SET account_status='INACTIVE' WHERE id=1");return str(path)
        dialogs.asksaveasfilename.side_effect=choose;obj.export_csv()
        self.assertFalse(path.exists());messages.showerror.assert_called_once()

    def test_actual_pdf_checks_access_before_dialog_or_import(self):
        obj,dialogs,messages=self.ui({'export_pdf'});session.set_current_society(self.b);obj.export_pdf()
        dialogs.asksaveasfilename.assert_not_called();messages.showerror.assert_called_once()

    def test_actual_pdf_rechecks_access_after_dialog(self):
        obj,dialogs,messages=self.ui({'export_pdf'});path=self.path.parent/'denied.pdf'
        def choose(**kwargs):session.set_current_society(self.b);return str(path)
        dialogs.asksaveasfilename.side_effect=choose;modules={}
        for name in ('reportlab','reportlab.lib','reportlab.lib.pagesizes','reportlab.lib.styles','reportlab.lib.units','reportlab.platypus'):
            modules[name]=types.ModuleType(name)
        modules['reportlab.lib'].colors=Mock();modules['reportlab.lib.pagesizes'].A4=(1,1)
        modules['reportlab.lib.styles'].getSampleStyleSheet=Mock();modules['reportlab.lib.units'].mm=1
        for key in ('Paragraph','SimpleDocTemplate','Spacer','Table','TableStyle'):setattr(modules['reportlab.platypus'],key,Mock())
        with patch.dict(sys.modules,modules):obj.export_pdf()
        self.assertFalse(path.exists());modules['reportlab.platypus'].SimpleDocTemplate.assert_not_called();messages.showerror.assert_called_once()

    def test_actual_failed_load_clears_previous_report(self):
        obj,dialogs,messages=self.ui({'load_report','_clear'})
        obj.start_entry=Mock();obj.start_entry.get.return_value=self.today;obj.end_entry=Mock();obj.end_entry.get.return_value=self.today
        obj._period_code=lambda:'CUSTOM';obj.card_values={'TOTAL_ENTRIES':Mock()};obj.range_label=Mock();obj.finance_label=Mock()
        obj.daily_scroll=Mock();obj.activity_scroll=Mock()
        obj.daily_scroll.winfo_children.return_value=[Mock()];obj.activity_scroll.winfo_children.return_value=[Mock()]
        session.set_current_society(self.b);obj.load_report()
        self.assertIsNone(obj.report_data);obj.daily_scroll.winfo_children.return_value[0].destroy.assert_called_once();messages.showerror.assert_called_once()

    def chart_context(self):
        return {'get_connection':self.connect,'report_condition':report_condition,'COLORS':{k:'color' for k in ('surface','primary','resident','text','text_secondary')},
                '_style_axes':Mock(),'plt':MagicMock(),'Figure':MagicMock(),'FigureCanvasTkAgg':MagicMock()}

    def test_actual_analytics_all_queries_and_union_branches_scoped(self):
        context=self.chart_context();cls=actual_class('ui/analytics.py','Analytics',{'show_visitor_chart','show_pie_chart','show_entries_chart'},context)
        obj=cls();obj.clear_chart=Mock();obj.chart_frame=Mock();axes=context['plt'].Figure.return_value.add_subplot.return_value
        obj.show_visitor_chart();self.assertEqual(axes.plot.call_args.args[1],[1])
        obj.show_pie_chart();self.assertEqual(axes.pie.call_args.args[0],[2,1])
        obj.show_entries_chart();self.assertEqual(axes.bar.call_args.args[1],[2])
        session.clear_current_society();axes.reset_mock();obj.show_entries_chart();axes.bar.assert_not_called()

    def test_actual_legacy_chart_counts_scoped(self):
        self.sql("UPDATE face_logs SET person_type='Visitor' WHERE id=1")
        context=self.chart_context();cls=actual_class('ui/charts.py','DashboardCharts',{'refresh'},context)
        obj=cls();obj.pie_frame=Mock();obj.bar_frame=Mock();obj.pie_frame.winfo_children.return_value=[];obj.bar_frame.winfo_children.return_value=[]
        obj.refresh();axes=context['Figure'].return_value.add_subplot.return_value
        self.assertEqual(axes.pie.call_args.args[0],[1,1]);self.assertEqual(axes.bar.call_args.args[1],[1])

    def test_actual_standalone_visitor_chart_scoped(self):
        context=self.chart_context();tree=ast.parse((ROOT/'pages/helpers/dashboard_charts.py').read_text(encoding='utf-8-sig'))
        node=next(n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='visitors_chart')
        exec(compile(ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[])),'chart','exec'),context)
        context['visitors_chart']();self.assertEqual(context['plt'].bar.call_args.args[1],[1])

    def main_helpers(self):
        # Add the legacy presentation columns used by main.py, with real rows.
        for table,column,kind in (('family_members','name','TEXT'),('face_logs','person_name','TEXT'),
                                 ('face_logs','flat_number','TEXT'),('face_logs','status','TEXT'),
                                 ('face_logs','exit_time','TEXT'),('visit_logs','flat_number','TEXT')):
            self.sql(f'ALTER TABLE {table} ADD COLUMN {column} {kind}')
        self.sql("UPDATE face_logs SET person_name=CASE id WHEN 1 THEN 'OWN' ELSE 'FOREIGN' END,status='IN',flat_number='101'")
        self.sql("UPDATE family_members SET name='SAME'")
        self.sql("UPDATE visit_logs SET flat_number='101'")
        self.sql('CREATE TABLE blacklist(id INTEGER PRIMARY KEY,visitor_id INTEGER,status TEXT)')
        self.sql("INSERT INTO blacklist VALUES(1,1,'ACTIVE')");self.map('blacklist',1)
        self.sql("INSERT INTO blacklist VALUES(2,2,'ACTIVE')");self.map('blacklist',2,self.b)
        tree=ast.parse((ROOT/'main.py').read_text(encoding='utf-8-sig'))
        names={'get_dashboard_data','get_recent_activity','find_people_by_name'}
        context={'get_connection':self.connect,'report_condition':report_condition}
        nodes=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in names]
        exec(compile(ast.fix_missing_locations(ast.Module(body=nodes,type_ignores=[])),'actual_main_helpers','exec'),context)
        return context

    def test_actual_main_dashboard_seven_value_contract_and_scope(self):
        main=self.main_helpers()
        self.assertEqual(main['get_dashboard_data'](),(1,1,1,1,1,2,0))
        self.sql('UPDATE blacklist SET visitor_id=2 WHERE id=1')
        self.assertEqual(main['get_dashboard_data']()[2],0)
        session.clear_current_society();self.assertEqual(main['get_dashboard_data'](),(0,)*7)

    def test_actual_main_recent_activity_both_union_branches_scoped(self):
        main=self.main_helpers();rows=main['get_recent_activity']()
        self.assertEqual(len(rows),2);self.assertTrue(all(len(r)==6 and r[0]=='OWN' for r in rows))
        self.assertEqual(len(main['get_recent_activity'](1)),1)
        self.sql('UPDATE visit_logs SET visitor_id=2 WHERE id=1')
        self.assertEqual(len(main['get_recent_activity']()),1)
        session.set_current_society(self.b);self.assertTrue(all(r[0]=='FOREIGN' for r in main['get_recent_activity']()))

    def test_actual_main_name_lookup_never_guesses_foreign_same_name(self):
        main=self.main_helpers();self.sql("UPDATE residents SET name='SAME'");self.sql("UPDATE visitors SET name='SAME'")
        rows=main['find_people_by_name']('same')
        self.assertEqual({(r[0],r[1]) for r in rows},{('Resident',1),('Family Member',1),('Visitor',1)})
        self.assertEqual(main['find_people_by_name']("' OR 1=1 --"),[])
        self.sql('UPDATE family_members SET resident_id=2 WHERE id=1')
        self.assertEqual(len(main['find_people_by_name']('same')),2)

    def test_main_gate_and_society_functions_remain_available(self):
        tree=ast.parse((ROOT/'main.py').read_text(encoding='utf-8-sig'))
        names={n.name for n in tree.body if isinstance(n,ast.FunctionDef)}
        self.assertTrue({'request_gate_pin','recognize_visitor','stop_gate_camera',
                         'show_society_selection','show_portal_selection'}.issubset(names))

    def test_optional_security_schema_missing_type_fails_closed(self):
        self.sql('DROP TABLE security_events')
        self.sql('CREATE TABLE security_events(id INTEGER PRIMARY KEY,person_id INTEGER,person_name TEXT,status TEXT,event_time TEXT)')
        self.sql("INSERT INTO security_events VALUES(1,1,'OWN','IN',?)",(self.today,))
        self.assertEqual(self.summary()['SECURITY_ALERTS'],0)


if __name__=='__main__':unittest.main()
