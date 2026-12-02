import csv
from datetime import date
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.http import HttpResponse
from django.shortcuts import render, redirect, get_object_or_404
from django.utils import timezone
from django.db.models import Sum
from django.core.exceptions import ValidationError
import re
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_POST, require_http_methods
from apps.clients.models import Client
from apps.clients.permissions import can_manage_clients, can_view_clients, client_view_required
from apps.staff.models import StaffProfile
from apps.staff.selectors import assigned_clients_for
from apps.staff.permissions import is_backlinker
from apps.backlinks.selectors import load_analytics_sources
from apps.backlinks.engine import referring_domain
from .intelligence import report_context, report_stats
from .models import DailyReport, AuditCase, CitationSite

def no_links(value):
    if re.search(r"(?:https?://|www\.)", value or "", re.I): raise ValidationError("Use aggregate notes only; do not enter URLs or credentials.")
    return value

class DailyForm(forms.ModelForm):
    class Meta:
        model=DailyReport
        fields=['staff','client','day','hours','completed','pending','corrections','notes']
        widgets={'day':forms.DateInput(attrs={'type':'date'}), 'notes':forms.Textarea(attrs={'rows':3})}
    def __init__(self,*args,user,**kwargs):
        super().__init__(*args,**kwargs)
        self.user=user
        if not can_view_clients(user):
            self.fields['staff'].queryset=StaffProfile.objects.filter(user=user)
            self.fields['client'].queryset=assigned_clients_for(user)
        else:
            self.fields['client'].queryset=Client.objects.exclude(status='archived')
        self.fields['day'].initial=timezone.localdate()
    def clean_notes(self): return no_links(self.cleaned_data['notes'])
    def clean(self):
        d=super().clean(); staff=d.get('staff'); client=d.get('client'); day=d.get('day')
        if day and day>timezone.localdate(): self.add_error('day','Future reports are not allowed.')
        if staff and client and day and not can_view_clients(self.user) and not assigned_clients_for(self.user,on_date=day).filter(pk=client.pk).exists(): self.add_error('client','No authorised assignment on this date.')
        return d

class AuditForm(forms.ModelForm):
    class Meta:
        model=AuditCase
        fields=['client','staff','title','severity','status','evidence','action','due_date']
        widgets={'due_date':forms.DateInput(attrs={'type':'date'}),'evidence':forms.Textarea(attrs={'rows':3}),'action':forms.Textarea(attrs={'rows':3})}

    def clean_title(self): return no_links(self.cleaned_data['title'])
    def clean_evidence(self): return no_links(self.cleaned_data['evidence'])
    def clean_action(self): return no_links(self.cleaned_data['action'])

class CitationForm(forms.ModelForm):
    class Meta:
        model=CitationSite
        fields='__all__'

def reviewer(user): return can_view_clients(user)

@login_required
@client_view_required
@never_cache
def intelligence(request):
    return render(request,'core/intelligence.html',report_context(request.GET))

@login_required
@client_view_required
@never_cache
def export_report(request):
    ctx=report_context(request.GET)
    if ctx['error']: return HttpResponse(ctx['error'],status=400,content_type='text/plain')
    response=HttpResponse(content_type='text/csv; charset=utf-8')
    response['Content-Disposition']='attachment; filename="ms-management-report.csv"'
    writer=csv.writer(response)
    def safe(v):
        if v is None: return 'Unavailable'
        if isinstance(v,str) and v.lstrip().startswith(('=','+','-','@','\t','\r','\n')): return "'"+v
        return v
    writer.writerow(['Period start',ctx['start'] or 'All dates','Period end',ctx['end'] or 'All dates'])
    writer.writerow(['Client','Source status','Recorded rows','Unique published URLs (historical deduplication)','Target','Achievement %','Flagged records'])
    for row in ctx['rows']:
        s=row['stats']; writer.writerow([safe(row['client'].name),row['status'],s['records'] if s else 'Unavailable',s['unique_published'] if s else 'Unavailable',safe(row['target']),safe(row['achievement']),s['flagged_records'] if s else 'Unavailable'])
    return response

@login_required
@never_cache
@require_http_methods(['GET','POST'])
def daily_reports(request):
    manage=reviewer(request.user)
    if not manage and not is_backlinker(request.user): raise PermissionDenied
    qs=DailyReport.objects.select_related('staff','client')
    if not manage: qs=qs.filter(staff__user=request.user,client__in=assigned_clients_for(request.user))
    # Staff may create their own reports; managers may record reports; auditors may review.
    form=DailyForm(request.POST or None,user=request.user)
    if request.method=='POST' and form.is_valid():
        with transaction.atomic():
            r=form.save(commit=False)
            # ModelForm uniqueness validation plus DB constraint prevents duplicate reports.
            from django.db import IntegrityError
            try:
                with transaction.atomic(): r.save(force_insert=True)
            except IntegrityError: form.add_error(None,'A report already exists for this staff member, client and date.')
            else:
                messages.success(request,'Daily report recorded locally.'); return redirect('core:daily_reports')
    month=request.GET.get('month',timezone.localdate().strftime('%Y-%m'))
    try:
        selected=date.fromisoformat(month+'-01')
        qs=qs.filter(day__year=selected.year,day__month=selected.month)
    except ValueError:
        qs=qs.none()
    approved=qs.filter(approved=True).aggregate(hours=Sum('hours'),completed=Sum('completed'))
    hours=approved['hours'] or 0
    productivity=round(approved['completed']/hours,2) if hours and approved['completed'] is not None else None
    rows=list(qs[:200])
    if manage:
        sources,coverage=load_analytics_sources(list({r.client_id:r.client for r in rows}.values()))
        current={r['client'].pk for r in coverage if r['status']=='Synchronised'}
        by={s['client_id']:s for s in sources if s['client_id'] in current}
        for r in rows:
            s=by.get(r.client_id); day=r.day.isoformat()
            st=report_stats([s],day,day,(str(r.staff_id),)) if s else None
            r.recorded=st['records'] if st is not None and not st['legacy_skipped'] else None
            r.difference=r.completed-r.recorded if r.recorded is not None else None
    return render(request,'core/daily.html',{'form':form,'rows':rows,'manage':manage,'month':month,'approved':approved,'productivity':productivity})

@login_required
@client_view_required
@require_POST
def review_report(request,pk):
    if request.user.role not in ('admin','management','auditor') and not request.user.is_superuser: raise PermissionDenied
    r=get_object_or_404(DailyReport,pk=pk)
    if request.POST.get('decision') not in ('approve','reopen'): return HttpResponse('Invalid decision',status=400)
    r.approved=request.POST.get('decision')=='approve';r.reviewed_by=request.user;r.save(update_fields=['approved','reviewed_by','updated_at'])
    messages.success(request,'Report review saved. Approval is not independent backlink verification.')
    return redirect('core:daily_reports')

@login_required
@client_view_required
@never_cache
@require_http_methods(['GET','POST'])
def audits(request):
    case=get_object_or_404(AuditCase,pk=request.GET['edit']) if request.GET.get('edit','').isdigit() else None
    form=AuditForm(request.POST or None,instance=case)
    if request.method=='POST' and form.is_valid():
        row=form.save(commit=False)
        if not case: row.created_by=request.user
        row.save();messages.success(request,'Audit case saved locally.');return redirect('core:audits')
    ctx=report_context(request.GET)
    cases=AuditCase.objects.select_related('client','staff')
    if ctx['selected_clients']: cases=cases.filter(client_id__in=ctx['selected_clients']) if not ctx['error'] else cases.none()
    return render(request,'core/audits.html',{'form':form,'cases':cases[:200],'stats':ctx['stats'],'coverage':ctx['coverage'],'source_count':ctx['source_count'],'error':ctx['error']})

@login_required
@never_cache
@require_http_methods(['GET','POST'])
def citations(request):
    manager=can_view_clients(request.user); admin=can_manage_clients(request.user)
    if not manager and not is_backlinker(request.user): raise PermissionDenied
    clients=Client.objects.exclude(status='archived').order_by('name') if manager else assigned_clients_for(request.user)
    client=None; result=[]; searched=False; note='Choose a client and search to see approved opportunities.'
    cid=request.GET.get('client',''); q=request.GET.get('q','').strip()[:100]; industry=request.GET.get('industry','').strip()[:100]; location=request.GET.get('location','').strip()[:100]; cost=request.GET.get('cost',''); quality=request.GET.get('quality','')
    if cid:
        if not cid.isdigit(): return HttpResponse('Invalid client',status=400)
        client=get_object_or_404(clients,pk=cid)
        searched=True
        from django.db.models import Q
        sites=CitationSite.objects.filter(approved=True)
        # Scope every staff search to a client, industry and location; no unrestricted library endpoint.
        industry=(industry if manager else '') or client.industry; location=(location if manager else '') or client.state or client.country
        sites=sites.filter(Q(industry__icontains=industry)|Q(industry__iexact='General')) if industry else sites.filter(industry__iexact='General')
        sites=sites.filter(Q(location__icontains=location)|Q(location__iexact='Australia')) if location else sites.none()
        if q: sites=sites.filter(Q(name__icontains=q)|Q(industry__icontains=q))
        if cost in ('free','paid','unknown'): sites=sites.filter(cost=cost)
        if quality in ('high','medium','unrated'): sites=sites.filter(quality=quality)
        sources,coverage=load_analytics_sources([client]); used=set()
        if sources:
            for cell in sources[0]['analytics']['cells']: used.update(cell['domains'])
        returned_domains=set()
        for site in sites[:1000]:
            try: domain=referring_domain(site.site_url)
            except ValueError: continue
            if domain and domain not in used and domain not in returned_domains:
                result.append(site); returned_domains.add(domain)
            if len(result)>=20: break
        note='Up to 20 approved matches. Recorded domains excluded where a snapshot exists; listing availability and NAP must be verified manually.' if sources and coverage[0]['status']=='Synchronised' else 'No current successful source coverage; results cannot establish unused domains reliably.'
    form=CitationForm(request.POST or None) if admin else None
    if request.method=='POST':
        if not admin: raise PermissionDenied
        if form.is_valid(): form.save();messages.success(request,'Citation site saved locally.');return redirect('core:citations')
    return render(request,'core/citations.html',{'clients':clients,'client':client,'rows':result,'searched':searched,'note':note,'form':form,'q':q,'industry':industry,'location':location,'cost':cost,'quality':quality})


@login_required
@require_POST
def upload_citations(request):
    if not can_manage_clients(request.user):
        raise PermissionDenied
    from .citation_import import import_citation_csv, MAX_BYTES
    uploaded = request.FILES.get('citation_csv')
    if not uploaded or not uploaded.name.lower().endswith('.csv') or uploaded.size > MAX_BYTES:
        messages.error(request, 'Choose a CSV file of up to 5 MB.')
        return redirect('core:citations')
    try:
        result = import_citation_csv(uploaded.read(MAX_BYTES + 1), approve=request.POST.get('approve_reviewed') == 'yes')
    except ValidationError as exc:
        messages.error(request, '; '.join(exc.messages))
    else:
        messages.success(request, 'CSV import: {created} created, {duplicates} duplicates skipped, {invalid} invalid rows skipped. Existing sites unchanged.'.format(**result))
    return redirect('core:citations')
