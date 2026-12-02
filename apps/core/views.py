from django.contrib.auth.decorators import login_required

from django.http import JsonResponse

from django.shortcuts import render
from django.views.decorators.cache import never_cache

@login_required
@never_cache
def dashboard(request):

    from apps.clients.permissions import can_view_clients
    if can_view_clients(request.user):
        from .intelligence import report_context
        return render(request, "core/intelligence.html", report_context(request.GET))
    return render(request, "core/dashboard.html")

def health(request):

    return JsonResponse(
        {
            "status": "ok",
            "module": "foundation",
        }
    )