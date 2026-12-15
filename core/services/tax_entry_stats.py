"""Anonymous browser-day counts for the two public tax exercises."""
from django.conf import settings
from django.db.models import Count
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.models import UserEvent
from core.services.analytics import record_event
from core.services.trial_analytics import excludes_trial_analytics

EVENT = "tax_entry_stage"
LABELS = {
    "home_prompt": "홈 · 첫 문제 버튼 노출",
    "home_open": "홈 · 첫 문제 펼침",
    "home_answer": "홈 · 첫 답안 제출",
    "clinic_link": "3문제 체험 링크 노출",
    "clinic_entry": "3문제 체험 화면 도착",
    "clinic_answer": "3문제 체험 화면에서 첫 제출",
    "five_link": "5문제 체험 링크 노출",
    "five_entry": "5문제 주제 화면 도착",
    "five_answer": "5문제 첫 답안 제출",
}
CLIENT_STAGES = set(LABELS) - {"home_answer", "clinic_answer", "five_answer"}


def record_stage(request, stage, source):
    cookie = request.COOKIES.get(settings.CSRF_COOKIE_NAME)
    if not cookie or request.user.is_authenticated or excludes_trial_analytics(request, request.user):
        return
    agent = request.headers.get("User-Agent", "").lower()
    if not agent or any(part in agent for part in ("crawler", "spider", "bot", "preview", "headless", "curl")):
        return
    day = timezone.localdate().isoformat()
    marker = salted_hmac("tax-entry-browser-day-v1", day + ":" + cookie, algorithm="sha256").hexdigest()
    source = source if source in {"home", "topic", "naver", "clinic"} else "direct"
    metadata = {"stage": stage, "source": source, "browser_day": marker}
    if not UserEvent.objects.filter(event_type=EVENT, metadata=metadata).exists():
        record_event(None, EVENT, page="tax_entry", metadata=metadata)


def stage_counts(start, end):
    rows = UserEvent.objects.filter(event_type=EVENT, created_at__date__range=(start, end))
    def counts(qs):
        return dict(qs.values("metadata__stage").annotate(n=Count("metadata__browser_day", distinct=True))
                    .values_list("metadata__stage", "n"))
    totals = counts(rows)
    stages = [(label, totals.get(key, 0)) for key, label in LABELS.items()]
    arrivals = rows.filter(metadata__stage="clinic_entry").values("metadata__source").annotate(
        n=Count("metadata__browser_day", distinct=True)).order_by("metadata__source")
    return stages, [(r["metadata__source"], r["n"]) for r in arrivals]
