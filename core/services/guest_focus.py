"""A small curated first visit; findings describe this exercise, not overall ability."""
from collections import Counter
from datetime import timedelta

from django.utils import timezone
from core.models import Attempt, UserEvent

TITLE = "민법 · 무효와 취소"
# These audited questions and their alternatives test the same named distinction.
FOCUS = (
    ("36-0049", "32-0050", "무효인 행위의 추인", "무효인 행위의 추인과 취소할 수 있는 행위의 추인은 효과가 다릅니다."),
    ("36-0050", "35-0045", "취소의 효과와 행사기간", "취소의 소급효와 취소권 행사기간을 구분하세요."),
    ("36-0042", "35-0042", "허위표시와 제3자 보호", "당사자 사이의 무효와 선의의 제3자 보호를 나눠 판단하세요."),
    ("36-0045", "35-0044", "사기에 의한 취소", "상대방의 사기와 제3자의 사기를 구분하세요."),
    ("36-0046", "35-0043", "착오에 의한 취소", "착오의 중요부분·중과실·상대방의 이용 여부를 따로 확인하세요."),
)


DETAILS = {
    "36-0049": ("0f367e35eb71eb3aaf44e0fd2707fa862cb68f015580a30d295cf990bf0f17e3", "무효인 법률행위를 추인하는지, 취소할 수 있는 행위를 추인하는지를 먼저 구분합니다.", "민법 제139조"),
    "32-0050": ("d3ebb70637c4ca1874bd4dd016bfc0068945e2c3eb82e46cc8fef669978b244a", "당사자가 무효임을 알고, 무효원인이 소멸한 뒤 새로운 법률행위의 요건까지 갖추어 추인한 경우입니다.", "민법 제139조"),
    "36-0050": ("03f70314d630a684cc25f7afa802f1f0d5e1bd884b966a4529606dd25cd52517", "취소의 소급효, 취소권 행사기간, 제한능력자의 반환 범위를 각각 구분합니다.", "민법 제141조·제146조"),
    "35-0045": ("19609415c00d5f848fc2100fc6e6459e2d777a1099db0f5d6b430feb604bce9d", "강박에서 벗어났는지는 추인의 요건과 관련됩니다. 취소 자체의 요건 및 행사기간과 구분합니다.", "민법 제142조·제144조·제146조"),
    "36-0042": ("d43124913564c8313a4ae78638d42f2fbba773a9a3c910942c8257ae9f4564a1", "丙은 가장매매임을 몰랐지만, 알지 못한 데 과실은 있었다는 조건이 핵심입니다.", "민법 제108조 제2항"),
    "35-0042": ("6550c7faec57ce6bc706422565a1004a6f108a94d7af032e8055df3e630fc6ca", "가장매매임을 아는 丙을 거쳐, 그 사실을 모르는 丁에게 다시 매도한 경우입니다.", "민법 제108조 제2항"),
    "36-0045": ("223c89a79f48e4a30915a0279953d4b432668f2442f370807ba0687874eb1e99", "계약 상대방 乙은 제3자 丙의 사기를 알지 못했고, 알 수도 없었다는 조건이 핵심입니다.", "민법 제110조 제2항"),
    "35-0044": ("862e7aeb5105e845945c1d81959d8216972a458134f46a5d142a8ad5c799410b", "제3자가 아니라 계약 상대방인 분양사업자가, 고지의무가 있는 중요한 사실을 숨긴 경우입니다.", "민법 제110조"),
    "36-0046": ("0ea09f5df236d63477f5e113503a6699bcaf52165592270ca7a74a54360b19cb", "甲의 중대한 과실뿐 아니라, 상대방 乙이 착오를 알고 이용했다는 조건까지 확인해야 합니다.", "민법 제109조·관련 판례"),
    "35-0043": ("3439089f1fc129bb37a4a8daf391e54265664649f2e68df84041f20a005eece1", "착오를 알고 이용한 경우, 공통된 지번 오기, 선의의 제3자 보호를 각각 나눠 판단합니다.", "민법 제109조·관련 판례"),
}


def question_details(mission):
    from hashlib import sha256
    item = next((value for short, value in DETAILS.items() if identity(short) == mission.external_id), None)
    if not item or sha256(mission.prompt.encode()).hexdigest() != item[0]:
        return None
    return {"condition": item[1], "reference": item[2]}


def question_source(mission):
    import re
    match = re.search(r"REALTOR-(\d+)-([12])-([12])-(\d{4})$", mission.external_id or "")
    if not match:
        return "변형 연습문항"
    round_, stage, period, number = match.groups()
    session = "1차" if stage == "1" else "2차 " + period + "교시"
    return f"기출변형 · 제{round_}회 {session} {int(number)}번"


def save_preview(review, bonus=None):
    rows = []
    for item in review:
        if not item["correct"] or item["uncertain"]:
            mission = item["mission"]
            info = focus_info(mission)
            rows.append({"title": info["title"] if info else mission.chapter_name or mission.course,
                         "status": "오답" if not item["correct"] else "헷갈린 정답",
                         "why": "이번에 틀린 내용" if not item["correct"] else item.get("confidence") or "확신이 부족했던 정답",
                         "anchor": "review-" + str(item["number"]), "number": str(item["number"])})
    extra_graded = bool(bonus and bonus["graded"])
    if extra_graded and not bonus["correct"]:
        rows.append({"title": bonus.get("topic") or bonus["mission"].title, "status": "추가 문제 오답", "anchor": "trial-followup", "number": "추가"})
    return {"rows": rows, "count": len(rows), "wrong": sum(item["status"] != "헷갈린 정답" for item in rows),
            "uncertain": sum(item["status"] == "헷갈린 정답" for item in rows), "total": len(review) + int(extra_graded)}


def identity(short):
    year, number = short.split("-")
    return f"REALTOR-RE02-01-REALTOR-{year}-1-1-{number}"


def focus_info(mission):
    return next(({"title": title, "tip": tip, "alternative": identity(other)}
                 for source, other, title, tip in FOCUS if mission.external_id == identity(source)), None)


def focus_sample(candidates, playable):
    rows = {m.external_id: m for m in candidates.filter(external_id__in=[identity(x[0]) for x in FOCUS])}
    sample = [rows.get(identity(x[0])) for x in FOCUS]
    return sample if all(m and playable(m) for m in sample) else []


def result_guidance(review, candidates, playable):
    # A wrong answer takes precedence over a correct-but-uncertain answer.
    needs_review = [r for r in review if not r["correct"]] + [r for r in review if r["uncertain"]]
    focus = needs_review[0] if needs_review else review[0]
    mission = focus["mission"]
    from core.services.concept_catalog import inspected_group, inspected_alternative
    group = inspected_group(mission)
    if group:
        info = {"title": group["title"], "tip": group["comparison"]}
        alternative = inspected_alternative(mission, candidates, [r["mission"].pk for r in review])
        if alternative and not playable(alternative):
            alternative = None
    else:
        info = {"title": mission.chapter_name or mission.course,
                "tip": "아래 해설에서 판단에 필요한 조건을 확인하고, 같은 단원의 다른 문제에 적용해 보세요."}
        alternative = None
        if mission.chapter_code:
            alternative = next((m for m in candidates.filter(subject=mission.subject, course=mission.course,
                chapter_code=mission.chapter_code).exclude(pk__in=[r["mission"].pk for r in review])
                .order_by("pk") if playable(m)), None)
    return {"title": info["title"], "tip": info["tip"], "number": focus["number"],
            "needs_review": bool(needs_review), "alternative": alternative,
            "same_concept": bool(group), "details": question_details(mission),
            "source": question_source(mission), "answer": focus["answer"],
            "correct_answer": mission.correct_answer, "original_correct": focus["correct"], "mission": mission}


def trial_funnel(start, end):
    from core.services.visit_stats import external_activity
    stages = ("start", "first_answer", "complete", "followup_start", "followup_answer", "save_click", "saved")
    counts = Counter(UserEvent.objects.filter(created_at__date__range=(start, end),
        event_type__in=["trial_" + s for s in stages]).values_list("event_type", flat=True))
    returns = 0
    eligible_saves = 0
    for save in external_activity(UserEvent.objects.filter(event_type="guest_practice_saved", user__isnull=False,
            created_at__date__range=(start, end), metadata__entry_mode__in=("focus", "daily"))).iterator():
        day = timezone.localtime(save.created_at).date() + timedelta(days=1)
        if day >= timezone.localdate():
            continue  # Do not count an incomplete next day as a failure.
        ids = save.metadata.get("review_missions", [])
        if not ids:
            continue
        eligible_saves += 1
        if Attempt.objects.valid_for_learning().filter(user_id=save.user_id, mission_id__in=ids, created_at__date=day).exists():
            returns += 1
    return {"rows": [{"label": label, "count": counts["trial_" + stage]} for stage, label in zip(stages,
        ("5문제 시작", "첫 답안 제출", "5문제 완료", "추가 문제 시작", "추가 문제 답안 제출", "저장 버튼 클릭", "학습 기록 저장"))],
        "next_day_review": returns, "eligible_saves": eligible_saves}
