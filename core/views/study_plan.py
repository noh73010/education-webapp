from django import forms
from django.contrib import messages
from django.db import transaction
from django.http import HttpResponseBadRequest
from django.utils import timezone
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect, render, get_object_or_404
from django.urls import reverse
from django.views.decorators.http import require_POST
from core.models import CourseFocus, SubjectStudyPlan, Subject, StudyProfile
from core.services.course_focus import available_courses
from core.services.subjects import LOGISTICS_SUBJECT_CODE, get_current_subject, set_current_subject
from core.services.guided_study import (
    DEFAULT_QUESTIONS, MAX_DAILY_MINUTES, MAX_DAILY_QUESTIONS, build_guided_plan,
)
from core.services.daily_review import start_study_queue
from core.services.analytics import record_event


class WorkloadForm(forms.Form):
    minutes = forms.IntegerField(min_value=1, max_value=MAX_DAILY_MINUTES, label="하루 공부 시간(분)")
    questions = forms.IntegerField(
        min_value=1, max_value=MAX_DAILY_QUESTIONS, required=False, label="하루 목표 문항 수",
    )
    scope = forms.ChoiceField(choices=[("selected", "선택한 과목"), ("all", "전체 과목")], label="공부할 범위")

    def __init__(self, *args, has_selected_course=True, **kwargs):
        super().__init__(*args, **kwargs)
        if not has_selected_course:
            self.fields["scope"].choices = [("all", "전체 과목")]


@login_required
@require_POST
def update_study_minutes(request):
    minutes = request.POST.get("minutes", "").strip()
    if minutes not in {"5", "10", "20"}:
        return HttpResponseBadRequest("선택할 수 없는 학습 시간입니다.")
    subject, _ = get_current_subject(request)
    profile, _ = StudyProfile.objects.get_or_create(user=request.user)
    profile.daily_minutes = int(minutes)
    profile.save(update_fields=["daily_minutes", "updated_at"])
    # Preserve question target and course scope; this control only changes time.
    SubjectStudyPlan.objects.update_or_create(
        user=request.user, subject=subject, defaults={"daily_minutes": int(minutes)},
    )
    return redirect(f"{reverse('mission_list')}?reset_daily=1")


@login_required
def study_plan(request):
    subject_code = (request.POST if request.method == "POST" else request.GET).get("subject")
    if subject_code:
        selected = get_object_or_404(Subject, code=subject_code, is_active=True)
        set_current_subject(request, selected)
    subject, _ = get_current_subject(request)
    setup = request.GET.get("setup") == "1"
    setup_course = request.GET.get("course", "") if setup else ""
    if setup_course and (subject.code != LOGISTICS_SUBJECT_CODE or
                         setup_course not in {row["name"] for row in available_courses(subject)}):
        return HttpResponseBadRequest("선택할 수 없는 과목입니다.")
    focused_course = CourseFocus.objects.filter(user=request.user, subject=subject).values_list(
        "course", flat=True,
    ).first()
    has_selected_course = bool(
        setup_course or focused_course in {row["name"] for row in available_courses(subject)}
    )
    if request.method == "POST":
        form = WorkloadForm(request.POST, has_selected_course=has_selected_course)
        if form.is_valid():
            data = form.cleaned_data
            count = data["questions"] or DEFAULT_QUESTIONS.get(data["minutes"], 5)
            with transaction.atomic():
                if setup_course:
                    CourseFocus.objects.update_or_create(
                        user=request.user, subject=subject, defaults={"course": setup_course, "area_code": ""},
                    )
                SubjectStudyPlan.objects.update_or_create(
                    user=request.user, subject=subject,
                    defaults={"daily_minutes": data["minutes"], "daily_questions": count,
                              "all_courses": not setup_course and data["scope"] == "all"},
                )
            messages.success(request, "학습 계획을 저장했어요.")
            return redirect("study_plan")
    plan = build_guided_plan(request.user, subject)
    if request.method != "POST":
        form = WorkloadForm(initial={
            "minutes": plan["minutes"], "questions": plan["limit"],
            "scope": "all" if plan["all_courses"] or not has_selected_course else "selected",
        }, has_selected_course=has_selected_course)
    record_event(request.user, "study_plan_view", page="study_plan", metadata={"subject": subject.code})
    return render(request, "core/study_plan.html", {
        "plan": plan, "current_subject": subject, "form": form,
        "show_settings": setup or form.is_bound or request.GET.get("settings") == "1",
        "setup": setup,
        "setup_course": setup_course,
    })


@login_required
@require_POST
def study_plan_start(request):
    subject_code = request.POST.get("subject")
    if subject_code:
        subject = get_object_or_404(Subject, code=subject_code, is_active=True)
        set_current_subject(request, subject)
    else:
        subject, _ = get_current_subject(request)
    portion = request.POST.get("portion")
    quick = {"minute": (1, 1), "one": (1, 1), "three": (5, 3)}.get(portion)
    plan = build_guided_plan(request.user, subject, workload=quick)
    if not plan['missions']:
        messages.info(request,'지금 필요한 추천 학습을 마쳤어요. 다음 복습 때 이어가세요.' if plan['has_content'] else '이 범위의 문제는 준비 중이에요. 다른 과목을 선택해 주세요.')
        return redirect('study_plan')
    missions = plan["missions"]
    record_event(request.user, "study_plan_start", page="study_plan", metadata={"subject":subject.code,"size":len(missions),"minutes":plan["minutes"],"all_courses":plan["all_courses"]})
    start_study_queue(request,subject,missions,label=plan['label'],mode='today',limit=plan['limit'])
    state=request.session['daily_review_state']
    state['reasons']={str(m.pk):m.plan_reason for m in missions}
    if portion == 'minute':
        state['quick_until'] = int(timezone.now().timestamp()) + 60
    request.session['daily_review_state']=state
    return redirect('mission_detail',mission_id=plan['missions'][0].pk)
