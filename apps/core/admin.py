from django.contrib import admin
from .models import DailyReport, AuditCase, CitationSite
@admin.register(DailyReport)
class DailyReportAdmin(admin.ModelAdmin):
    list_display=('day','staff','client','hours','completed','approved')
    list_filter=('approved','day','client')
@admin.register(AuditCase)
class AuditCaseAdmin(admin.ModelAdmin):
    list_display=('title','client','severity','status','due_date')
    list_filter=('severity','status')
@admin.register(CitationSite)
class CitationSiteAdmin(admin.ModelAdmin):
    list_display=('name','industry','location','cost','quality','approved')
    list_filter=('approved','cost','quality')
    search_fields=('name','industry','location','site_url')
