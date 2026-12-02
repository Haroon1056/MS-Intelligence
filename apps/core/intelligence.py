"""Local aggregate reporting only: no Google network calls or raw link storage."""
from datetime import date, timedelta
from collections import Counter
from calendar import monthrange
from django.utils import timezone
from apps.clients.models import Client, MonthlyAllocation
from apps.staff.models import StaffProfile
from apps.backlinks.selectors import load_analytics_sources, aggregate_analytics
from apps.backlinks.engine import TYPE_GROUPS, OTHER_TYPE
from .models import DailyReport, AuditCase, CitationSite

def date_range(params, today=None):
    today = today or timezone.localdate()
    first = today.replace(day=1)
    period = params.get('period','this_month')
    month = params.get('month','')
    if period == 'all': return None,None,''
    if period == 'today': return today.isoformat(),today.isoformat(),''
    if period == 'yesterday':
        d=(today-timedelta(days=1)).isoformat(); return d,d,''
    if period == 'week': return (today-timedelta(days=today.weekday())).isoformat(),today.isoformat(),''
    if period == 'last_week':
        end=today-timedelta(days=today.weekday()+1)
        return (end-timedelta(days=6)).isoformat(),end.isoformat(),''
    if period in ('last_7','last_30','last_90'):
        return (today-timedelta(days=int(period.split('_')[1])-1)).isoformat(),today.isoformat(),''
    if period == 'year': return today.replace(month=1,day=1).isoformat(),today.isoformat(),''
    if period == 'custom':
        try:
            a,b=date.fromisoformat(params.get('start','')),date.fromisoformat(params.get('end',''))
            if a>b: raise ValueError
            return a.isoformat(),b.isoformat(),''
        except ValueError: return None,None,'Invalid custom dates; no report generated.'
    if period not in ('this_month','last_month','month'): return None,None,'Invalid reporting period; no report generated.'
    if period == 'last_month': first=(first-timedelta(days=1)).replace(day=1)
    if period == 'month':
        try: first=date.fromisoformat(month+'-01')
        except ValueError: return None,None,'Invalid reporting month; no report generated.'
    return first.isoformat(),first.replace(day=monthrange(first.year,first.month)[1]).isoformat(),''

def whole_month(start,end):
    if not start or not end: return ''
    a,b=date.fromisoformat(start),date.fromisoformat(end)
    return a.strftime('%Y-%m') if a.day==1 and b.year==a.year and b.month==a.month and b.day==monthrange(a.year,a.month)[1] else ''

def report_stats(sources,start=None,end=None,staff=(),categories=()):
    month=whole_month(start,end)
    if month:
        return aggregate_analytics(sources,month=month,staff_ids=staff,categories_selected=categories)
    return aggregate_analytics(sources,start=start,end=end,staff_ids=staff,categories_selected=categories)

def report_context(params, clients=None):
    available_clients=list(Client.objects.exclude(status=Client.Status.ARCHIVED).order_by('name') if clients is None else clients)
    chosen=params.getlist('clients')
    selected=[c for c in available_clients if not chosen or str(c.pk) in chosen]
    profiles=list(StaffProfile.objects.select_related('user').order_by('display_name'))
    staff_names={str(p.pk):p.display_name for p in profiles}
    staff_names.update({'blank':'Missing staff name','unmatched':'Unmatched staff'})
    staff=params.getlist('staff')
    categories=sorted([*TYPE_GROUPS,OTHER_TYPE]); types=params.getlist('types')
    start,end,error=date_range(params)
    if any(x not in staff_names for x in staff) or any(x not in categories for x in types): error='Invalid filter selection; no report generated.'
    if chosen and any(x not in {str(c.pk) for c in available_clients} for x in chosen): error='Invalid client selection; no report generated.'
    sources,coverage=load_analytics_sources(selected) if not error else ([],[])
    stats=report_stats(sources,start,end,staff,types)
    by_client={s['client_id']:s for s in sources}; states={c['client'].pk:c for c in coverage}
    month=whole_month(start,end)
    allocations=dict(MonthlyAllocation.objects.filter(client__in=selected,month=month+'-01').values_list('client_id','target_links')) if month and not staff and not types and not error else {}
    rows=[]
    for c in selected if not error else []:
        source=by_client.get(c.pk)
        state=states.get(c.pk,{})
        r=report_stats([source],start,end,staff,types) if source else None
        if r and r['legacy_skipped']: r=None
        target=allocations.get(c.pk)
        complete=bool(r is not None and state.get('status')=='Synchronised')
        achievement=round(100*r['unique_published']/target,1) if complete and target else None
        rows.append({'client':c,'stats':r,'target':target,'achievement':achievement,'status':state.get('status','Unavailable')})
    exact_missing=stats['legacy_skipped']
    usable_count=len(sources)-exact_missing
    full=bool(selected) and len(sources)==len(selected) and not stats['legacy_skipped'] and all(c['status']=='Synchronised' for c in coverage)
    target=sum(allocations.values()) if allocations else None
    achievement=round(100*stats['unique_published']/target,1) if full and len(allocations)==len(selected) and target else None
    staff_rows=[{'name':staff_names.get(k,'Unknown staff'), 'count':v} for k,v in sorted(stats['staff'].items(),key=lambda x:-x[1])]
    max_month=max((m['count'] for m in stats['months']), default=1) or 1
    for m in stats['months']: m['width']=round(m['count']/max_month*100)
    for c in stats['categories']: c['width']=round(c['count']/max(stats['records'],1)*100)
    weekly=Counter()
    for d in stats['days']:
        if d['day']=='undated': continue
        day=date.fromisoformat(d['day']); monday=day-timedelta(days=day.weekday()); weekly[monday.isoformat()]+=d['count']
    audit_cases=AuditCase.objects.filter(client__in=selected).exclude(status=AuditCase.Status.CLOSED) if not error else AuditCase.objects.none()
    daily=DailyReport.objects.filter(client__in=selected,approved=True) if not error else DailyReport.objects.none()
    if start: daily=daily.filter(day__gte=start)
    if end: daily=daily.filter(day__lte=end)
    if staff: daily=daily.filter(staff_id__in=[int(x) for x in staff if x.isdigit()])
    # Reports have no link-type allocation, so omit totals for type filters.
    if types: daily=daily.none()
    from django.db.models import Sum
    approved_hours=daily.aggregate(total=Sum('hours'))['total']
    return {'open_cases':audit_cases.count(),'overdue_cases':audit_cases.filter(due_date__lt=timezone.localdate()).count(),'approved_hours':approved_hours,'citation_count':CitationSite.objects.filter(approved=True).count(),'weeks':[{'week':k,'count':v} for k,v in sorted(weekly.items())],'usable_count':usable_count,'clients':available_clients,'selected_clients':chosen,'staff_options':staff_names,'selected_staff':staff,'type_options':categories,'selected_types':types,'period':params.get('period','this_month'),'month':params.get('month',''),'start':start,'end':end,'error':error,'stats':stats,'rows':rows,'coverage':coverage,'full_coverage':full,'source_count':len(sources),'selected_count':len(selected),'staff_rows':staff_rows,'target':target,'achievement':achievement,'active_clients':sum(c.status=='active' for c in selected),'staff_count':len(profiles)}
