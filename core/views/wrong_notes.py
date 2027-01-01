# core/views/wrong_notes.py

from core.services.daily_review import period_start
from urllib.parse import urlencode

from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import OuterRef, Subquery
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from django.utils import timezone

from core.models import Mission, Attempt, AttemptWrongReason, WrongNoteReview
from core.services.access import get_user_access, has_full_learning_access
from core.services.subjects import get_current_subject
from core.services.skill_labels import get_skill_label
from core.services.daily_review import review_plan


WRONG_NOTES_PAGE_SIZE = 20
FREE_WRONG_NOTES_LIMIT = 5


def _filtered_attempts(request, current_subject):
    # --- 필터 파라미터 ---
    mode = request.GET.get("mode", "open").strip()   # open(미해결) / all(전체)
    days = request.GET.get("days", "all").strip()    # all / 7 / 30
    skill = request.GET.get("skill", "").strip()     # '' or skill명

    if mode not in {"open", "all", "recovered"}:
        mode = "open"
    if days not in {"all", "7", "30"}:
        days = "all"

    since = period_start(days)

    # 1) 사용자 Attempt 전체(기간 필터는 여기서 적용)
    base_qs = Attempt.objects.valid_for_learning().filter(
        user=request.user, mission__subject=current_subject
    )
    has_wrong_history = base_qs.filter(is_correct=False).exists()
    wrong_history = base_qs.filter(is_correct=False)
    if since is not None:
        wrong_history = wrong_history.filter(created_at__gte=since)

    # 2) 기간 안에서 각 미션의 가장 최근 Attempt만 DB에서 고른다.
    # created_at이 같은 경우에도 pk가 큰 한 건만 선택해 중복 표시하지 않는다.
    latest_attempt_id = (
        base_qs
        .filter(mission_id=OuterRef("mission_id"))
        .order_by("-created_at", "-pk")
        .values("pk")[:1]
    )
    latest_attempts = (
        base_qs
        .filter(pk=Subquery(latest_attempt_id), mission_id__in=wrong_history.values("mission_id"))
        .select_related("mission")
        .order_by("-created_at", "-pk")
    )

    if skill:
        latest_attempts = latest_attempts.filter(mission__skill=skill)
    total = latest_attempts.count()
    recovered = latest_attempts.filter(is_correct=True).count()
    if mode != "all":
        latest_attempts = latest_attempts.filter(is_correct=(mode == "recovered"))

    return latest_attempts, mode, days, skill, since, total, recovered, has_wrong_history


@login_required
@require_POST
def wrong_review_start(request, mission_id):
    subject, _ = get_current_subject(request)
    rows, mode, days, skill, *_ = _filtered_attempts(request, subject)
    if not has_full_learning_access(request.user):
        rows = rows[:FREE_WRONG_NOTES_LIMIT]
    ids = [
        mission for mission, usable in rows.values_list("mission_id", "mission__is_usable_for_set")
        if usable
    ]
    filters = urlencode({"mode": mode, "days": days, "skill": skill})
    if mission_id not in ids:
        return redirect(reverse("wrong_notes") + "?" + filters)
    start = ids.index(mission_id)
    review = WrongNoteReview.objects.create(user=request.user, subject=subject,
        mission_ids=ids[start:] + ids[:start], filter_query=filters)
    return redirect("wrong_review_next", pk=review.pk)


@login_required
def wrong_review_next(request, pk):
    subject, _ = get_current_subject(request)
    review = get_object_or_404(WrongNoteReview, pk=pk, user=request.user, subject=subject)
    remaining = review.remaining_ids()
    if remaining:
        return redirect(reverse("mission_detail", args=[remaining[0]]) + f"?wrong_review={pk}")
    attempts = review.attempts.valid_for_learning()
    correct = attempts.filter(is_correct=True).count()
    wrong = attempts.filter(is_correct=False).count()
    return render(request, "core/wrong_review_result.html", {
        "correct": correct, "wrong": wrong,
        "reviewed_count": correct + wrong,
        "unavailable": len(review.mission_ids) - correct - wrong,
        "filter_query": review.filter_query,
    })


@login_required
def wrong_notes(request):
    current_subject, _ = get_current_subject(request)
    latest_attempts, mode, days, skill, since, total, recovered, has_wrong_history = _filtered_attempts(request, current_subject)
    access = get_user_access(request.user)
    has_full_access = has_full_learning_access(request.user)

    # 향후 무료 제한을 다시 켜더라도 기존 5개 정책을 그대로 적용한다. 제한 계정은
    # 6건까지만 읽어 제한 안내 여부를 판단하므로 전체 목록을 메모리에 올리지 않는다.
    is_limited = False
    paginated_attempts = latest_attempts
    page_size = WRONG_NOTES_PAGE_SIZE
    if not has_full_access:
        limited_attempts = list(latest_attempts[:FREE_WRONG_NOTES_LIMIT + 1])
        is_limited = len(limited_attempts) > FREE_WRONG_NOTES_LIMIT
        paginated_attempts = limited_attempts[:FREE_WRONG_NOTES_LIMIT]
        page_size = FREE_WRONG_NOTES_LIMIT

    # Start the filtered sequence from its first usable item. The POST endpoint
    # snapshots the ordered IDs, so the user can review the whole chosen queue
    # without opening each row first.
    review_start_mission_id = next(iter(
        latest_attempts.filter(mission__is_usable_for_set=True)
        .values_list("mission_id", flat=True)[:1]
    ), None)

    paginator = Paginator(paginated_attempts, page_size)
    page_obj = paginator.get_page(request.GET.get("page"))

    # 5) 현재 페이지의 오답 원인만 한 번에 조회한다.
    wrong_only = [a for a in page_obj.object_list if not a.is_correct]

    awr_qs = (
        AttemptWrongReason.objects
        .filter(attempt__in=wrong_only)
        .select_related("wrong_reason")
    )

    reasons_by_attempt_id = {}
    for awr in awr_qs:
        reasons_by_attempt_id.setdefault(awr.attempt_id, []).append(awr.wrong_reason.name)

    wrong_items = []
    for a in page_obj.object_list:
        wrong_items.append({
            "attempt": a,
            "skill_label": a.mission.chapter_name or get_skill_label(a.mission.skill),
            "reasons": reasons_by_attempt_id.get(a.id, []),  # 정답이면 빈 리스트
        })

    # 6) skill 드롭다운용 목록
    raw_skill_choices = (
        Mission.objects
        .filter(subject=current_subject)
        .values_list("skill", flat=True)
        .distinct()
        .order_by("skill")
    )
    skill_choices = [
        {"value": value, "label": get_skill_label(value)}
        for value in raw_skill_choices
    ]
    selected_skill_label = next(
        (choice["label"] for choice in skill_choices if choice["value"] == skill),
        skill,
    )

    filter_query = urlencode({
        "mode": mode,
        "days": days,
        "skill": skill,
    })

    return render(request, "core/wrong_notes.html", {
        "wrong_items": wrong_items, "wrong_total": total, "recovered": recovered, "still_open": total - recovered,
        "today_review": review_plan(request.user, current_subject),
        "page_obj": page_obj,
        "filter_query": filter_query,
        "mode": mode,
        "days": days,
        "since": since,
        "skill": skill,
        "skill_choices": skill_choices,
        "selected_skill_label": selected_skill_label,
        "is_premium": access.is_premium,
        "has_full_access": has_full_access,
        "is_limited": is_limited,
        "review_start_mission_id": review_start_mission_id,
        "current_subject": current_subject,
        "has_wrong_history": has_wrong_history,
    })
