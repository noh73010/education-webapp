"""Versioned study cases based on the reviewed property-tax comparison."""
from datetime import timedelta

from django.utils import timezone

from core.models import UserEvent

VERSION = 1
TOPIC = "tax-clinic"
SESSION_KEY = "tax_clinic"
SAVED = "tax_clinic_saved"
REVIEWED = "tax_clinic_reviewed"
TRANSFERRED = "tax_clinic_transferred"

# The third case crosses the 500만원 boundary in 지방세법 시행령 제116조.
# Leave the last case out of the public exercise and its result pages.
CASES = (
    ("재산세", 400, 3),
    ("종합부동산세", 400, 6),
    ("재산세", 600, 3),
    ("재산세", 470, 3),
)
EXERCISE_SIZE = len(CASES) - 1
SOURCES = (
    ("지방세법 제118조", "https://www.law.go.kr/lsLinkCommonInfo.do?lsJoLnkSeq=1029491453"),
    ("지방세법 시행령 제116조", "https://www.law.go.kr/LSW/lsLinkCommonInfo.do?chrClsCd=010202&lsJoLnkSeq=1031061423"),
    ("종합부동산세 분납 안내 · 국세청", "https://www.nts.go.kr/nts/cm/cntnts/cntntsView.do?cntntsId=7739"),
)


def trial_context(run):
    return {"id": run["id"], "topic": TOPIC, "entry_mode": "clinic",
            "subject": "realtor", "entry_source": run["source"]}


def pending_trial(request):
    run = request.session.get(SESSION_KEY) or {}
    if run.get("version") == VERSION and run.get("pending_save") and run.get("step") == EXERCISE_SIZE:
        return trial_context(run)
    return None


def question(case):
    tax, total, months = CASES[case]
    upper_band = total > 500
    maximum = total // 2 if upper_band else total - 250
    amounts = [maximum, total - 250 if upper_band else 250]
    if case in (1, 3):
        amounts.reverse()
    pairs = [(amount, deadline) for deadline in (3, 6) for amount in amounts]
    return {"number": case + 1, "version": VERSION,
            "sources": SOURCES[2:] if tax == "종합부동산세" else SOURCES[:2],
            "tax": tax, "total": total, "months": months, "maximum": maximum, "upper_band": upper_band,
            "choices": [(i, amount, deadline) for i, (amount, deadline) in enumerate(pairs)]}


def outcome(case, choice):
    case_question = question(case)
    selected = case_question["choices"][choice]
    return {"amount_ok": selected[1] == case_question["maximum"],
            "term_ok": selected[2] == case_question["months"],
            "question": case_question, "choice": selected}


def review_case(answers):
    for case, answer in enumerate(answers):
        result = outcome(case, answer)
        if not (result["amount_ok"] and result["term_ok"]):
            return case
    return 0


def plan_for(user):
    if not user.is_authenticated:
        return None
    return UserEvent.objects.filter(user=user, event_type=SAVED, metadata__version=VERSION).first()


def plan_status(plan):
    if not plan:
        return None
    events = {event.event_type: event for event in UserEvent.objects.filter(
        user_id=plan.user_id, event_type__in=(REVIEWED, TRANSFERRED), metadata__plan=plan.pk)}
    saved_day = timezone.localtime(plan.created_at).date()
    today = timezone.localdate()
    return {
        "review": events.get(REVIEWED), "transfer": events.get(TRANSFERRED),
        "review_day": saved_day + timedelta(days=1), "transfer_day": saved_day + timedelta(days=3),
        "review_open": today >= saved_day + timedelta(days=1),
        "transfer_open": REVIEWED in events and today >= saved_day + timedelta(days=3),
    }
