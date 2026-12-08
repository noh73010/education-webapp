from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST
from core.models import Subject
from core.services.subjects import get_current_subject, set_current_subject
from core.services.daily_review import review_plan, start_study_queue


@login_required
@require_POST
def daily_review_start(request):
    subject, _ = get_current_subject(request)
    saved_trial = request.POST.get("scope") == "saved-trial"
    if saved_trial and request.POST.get("subject"):
        subject = get_object_or_404(Subject, code=request.POST["subject"], is_active=True)
    plan = review_plan(request.user, subject, limit=3, saved_trial=True) if saved_trial else review_plan(request.user, subject)
    if not plan["mission_ids"]:
        messages.info(request, "선택한 과목에 지금 복습할 문제가 없어요. 오늘 학습으로 이어가세요.")
        return redirect("mission_list")
    if saved_trial:
        set_current_subject(request, subject)
        start_study_queue(request, subject, [attempt.mission for attempt in plan["attempts"]],
                          label=plan["label"], mode="review", limit=3)
        return redirect("mission_detail", mission_id=plan["mission_ids"][0])
    # One active learning pipeline per browser session; completed records stay intact.
    for key in list(request.session.keys()):
        if key.startswith(("problem_set_", "pattern_training_", "learning_type_training_", "review_")):
            request.session.pop(key, None)
    request.session["review_mission_ids"] = plan["mission_ids"]
    request.session["review_current_index"] = 0
    request.session["daily_review_state"] = {"subject_id": subject.pk, "label": plan["label"],
                                             "mission_ids": plan["mission_ids"], "attempt_ids": []}
    return redirect("mission_detail", mission_id=plan["mission_ids"][0])


@login_required
def daily_review_result(request):
    from core.services.review_followup import completed_review, next_review_day
    from core.services.study_topics import share_context
    subject, _ = get_current_subject(request)
    attempts, state, complete = completed_review(request, subject)
    return render(request, "core/daily_review_result.html", {
        "review_attempts": attempts, "study_complete": complete,
        "study_mode": state.get("study_mode", ""), "viewed_count": len(state.get("viewed_ids", [])),
        "review_correct": sum(a.is_correct for a in attempts), "review_total": len(state.get("mission_ids", [])),
        "next_review_day": next_review_day(request.user, subject) if complete and attempts else None,
        **(share_context(request, subject, [a.mission for a in attempts]) if complete and attempts else {}),
    })
