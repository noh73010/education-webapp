from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponse
from django.urls import reverse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

from core.services.subjects import get_current_subject
from core.services.review_followup import completed_review, next_review_day, calendar_text


@login_required
@never_cache
@require_safe
def review_calendar(request):
    subject, _ = get_current_subject(request)
    attempts, _, complete = completed_review(request, subject)
    day = next_review_day(request.user, subject) if complete and attempts else None
    if not day:
        raise Http404
    response = HttpResponse(calendar_text(request.user.pk, subject, day,
        request.build_absolute_uri(reverse('study_plan') + '?' + urlencode({'subject': subject.code}))), content_type='text/calendar; charset=utf-8')
    response['Content-Disposition'] = 'attachment; filename="passstep-review.ics"'
    return response
