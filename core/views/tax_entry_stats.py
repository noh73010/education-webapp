from django.http import HttpResponse, HttpResponseBadRequest
from django.views.decorators.http import require_POST
from core.services.tax_entry_stats import CLIENT_STAGES, record_stage


@require_POST
def tax_entry_event(request):
    stage = request.POST.get("stage")
    if stage not in CLIENT_STAGES:
        return HttpResponseBadRequest()
    record_stage(request, stage, request.POST.get("source"))
    return HttpResponse(status=204)
