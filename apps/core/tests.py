from datetime import date
from django.test import TestCase, SimpleTestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from django.http import QueryDict
from apps.clients.models import Client, MonthlyAllocation
from apps.staff.models import StaffProfile, ClientAssignment
from apps.sources.models import SourceConfig, SyncRun
from apps.sources.selectors import source_signature
from apps.backlinks.engine import AnalyticsAccumulator
from apps.backlinks.selectors import aggregate_analytics
from .intelligence import date_range, report_context
from .models import DailyReport, CitationSite, AuditCase

class ReportingDatesTests(SimpleTestCase):
    def test_dates(self):
        self.assertEqual(date_range({'period':'last_month'}, date(2026,1,5)),('2025-12-01','2025-12-31',''))
        self.assertEqual(date_range({'period':'week'}, date(2026,12,2)),('2026-11-30','2026-12-02',''))
        self.assertTrue(date_range({'period':'custom','start':'2026-12-03','end':'2026-12-01'})[2])
    def test_legacy_snapshot_excluded_from_exact_dates(self):
        source={'client_id':1,'client_name':'Demo','analytics':{'cells':[{'month':'2026-12','staff':'1','category':'Local Citation','counts':{'records':4},'domains':{},'flags':{},'targets':{}}]}}
        self.assertEqual(aggregate_analytics([source],month='2026-12')['records'],4)
        result=aggregate_analytics([source],start='2026-12-01',end='2026-12-01')
        self.assertEqual(result['records'],0); self.assertEqual(result['legacy_skipped'],1)
    def test_day_filters_and_privacy(self):
        e=AnalyticsAccumulator();r={'staff':'Worker','link_type':'Local Citation','published_url':'https://example.com/private-path','website_url':'https://example.com/'}
        e.add(r,staff_id=1,working_date=date(2026,12,1));e.add({**r,'published_url':'https://example.org/other'},staff_id=2,working_date=date(2026,12,2))
        import json
        self.assertNotIn('private-path',json.dumps(e.export()))
        s={'client_id':1,'client_name':'Demo','analytics':e.export()}
        self.assertEqual(aggregate_analytics([s],start='2026-12-01',end='2026-12-01',staff_ids=['1'])['records'],1)
        self.assertEqual(aggregate_analytics([s],staff_ids=['1','2'])['records'],2)

class OperationsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        U=get_user_model();cls.manager=U.objects.create_user(email='manager-v06@example.test',role='management',password='ExamplePass!1');cls.worker=U.objects.create_user(email='worker-v06@example.test',role='backlinker',password='ExamplePass!1')
        cls.staff=StaffProfile.objects.create(user=cls.worker,display_name='Worker')
        cls.a=Client.objects.create(name='Assigned',website='https://example.com/',industry='Plumbing',state='NSW',source_sheet_url='https://docs.google.com/spreadsheets/d/demo_source_a/edit')
        cls.b=Client.objects.create(name='Unassigned',website='https://example.org/',industry='Plumbing',state='NSW')
        cls.today=timezone.localdate();ClientAssignment.objects.create(client=cls.a,staff=cls.staff,starts_on=cls.today)
        cfg=SourceConfig.objects.create(client=cls.a)
        e=AnalyticsAccumulator();e.add({'staff':'Worker','published_url':'https://example.com/link','website_url':'https://example.com/','link_type':'Local Citation'},staff_id=cls.staff.pk,working_date=cls.today)
        SyncRun.objects.create(client=cls.a,source_signature=source_signature(cls.a,cfg),status='success',finished_at=timezone.now(),summary={'analytics':e.export()})
        MonthlyAllocation.objects.create(client=cls.a,month=cls.today.replace(day=1),target_links=10)
        CitationSite.objects.create(name='Already used',site_url='https://example.com/',industry='Plumbing',location='NSW',approved=True)
        CitationSite.objects.create(name='Approved opportunity',site_url='https://example.net/',industry='Plumbing',location='NSW',approved=True)
        CitationSite.objects.create(name='Unapproved opportunity',site_url='https://example.org/',industry='General',location='Australia',approved=False)
    def test_management_dashboard_and_csv(self):
        self.client.force_login(self.manager)
        r=self.client.get(reverse('core:dashboard'),{'clients':[str(self.a.pk)]})
        self.assertEqual(r.status_code,200);self.assertEqual(r.context['stats']['records'],1);self.assertEqual(r.context['achievement'],10)
        self.assertNotContains(r,self.a.source_sheet_url)
        self.assertEqual(self.client.get(reverse('core:export_report'),{'clients':self.a.pk}).status_code,200)
    def test_partial_coverage_no_achievement(self):
        self.client.force_login(self.manager);r=self.client.get(reverse('core:dashboard'))
        self.assertIsNone(r.context['achievement'])
    def test_worker_scope(self):
        self.client.force_login(self.worker)
        for name in ('core:intelligence','core:audits','core:export_report'):
            self.assertEqual(self.client.get(reverse(name)).status_code,403)
        self.assertEqual(self.client.get(reverse('core:citations'),{'client':self.b.pk}).status_code,404)
        r=self.client.get(reverse('core:citations'),{'client':self.a.pk});self.assertContains(r,'Approved opportunity');self.assertNotContains(r,'Already used');self.assertNotContains(r,'Unapproved opportunity')
        payload={'staff':self.staff.pk,'client':self.b.pk,'day':self.today.isoformat(),'hours':'2','completed':7,'pending':0,'corrections':0,'notes':''}
        self.client.post(reverse('core:daily_reports'),payload);self.assertEqual(DailyReport.objects.count(),0)
        payload['client']=self.a.pk;self.client.post(reverse('core:daily_reports'),payload);self.assertEqual(DailyReport.objects.count(),1)
        self.client.post(reverse('core:daily_reports'),payload);self.assertEqual(DailyReport.objects.count(),1)
        r=DailyReport.objects.first();self.assertEqual(self.client.post(reverse('core:review_report',args=[r.pk]),{'decision':'approve'}).status_code,403)
    def test_approval_requires_post_and_manager(self):
        r=DailyReport.objects.create(staff=self.staff,client=self.a,day=self.today,hours=1,completed=1)
        self.client.force_login(self.manager);url=reverse('core:review_report',args=[r.pk]);self.assertEqual(self.client.get(url).status_code,405)
        self.client.post(url,{'decision':'approve'});r.refresh_from_db();self.assertTrue(r.approved)


class CitationUploadTests(TestCase):
    def setUp(self):
        U = get_user_model()
        self.admin_user = U.objects.create_user(email='upload-admin@example.test', role='admin', password='ExamplePass!1')
        self.manager_user = U.objects.create_user(email='upload-manager@example.test', role='management', password='ExamplePass!1')
        self.url = reverse('core:upload_citations')
    def upload(self, raw=b'Site Name,Site URL\nExample,https://example.net/\n', **kwargs):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return self.client.post(self.url, {'citation_csv': SimpleUploadedFile('citations.csv', raw), **kwargs})
    def test_admin_upload_unapproved_and_no_duplicate(self):
        self.client.force_login(self.admin_user)
        self.assertEqual(self.upload().status_code, 302)
        self.assertFalse(CitationSite.objects.get().approved)
        self.upload(approve_reviewed='yes')
        self.assertEqual(CitationSite.objects.count(), 1)
        self.assertFalse(CitationSite.objects.get().approved)
    def test_admin_reviewed_upload(self):
        self.client.force_login(self.admin_user)
        self.assertEqual(self.upload(approve_reviewed='yes').status_code, 302)
        self.assertTrue(CitationSite.objects.get().approved)
    def test_manager_cannot_upload(self):
        self.client.force_login(self.manager_user)
        self.assertEqual(self.upload().status_code, 403)
        self.assertEqual(CitationSite.objects.count(), 0)
    def test_missing_or_wrong_header(self):
        self.client.force_login(self.admin_user)
        self.assertEqual(self.client.post(self.url, {}).status_code, 302)
        self.assertEqual(self.upload(b'Wrong,Header\nA,B\n').status_code, 302)
        self.assertEqual(CitationSite.objects.count(), 0)
    def test_invalid_url(self):
        self.client.force_login(self.admin_user)
        self.upload(b'Site Name,Site URL\nInvalid,javascript:alert(1)\n')
        self.assertEqual(CitationSite.objects.count(), 0)
