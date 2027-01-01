from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Count
from django.http import Http404
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST
from urllib.parse import urlencode

from core.models import Attempt, CourseFocus, Mission, MissionWork, RealtorStudyPath, Subject
from core.services.realtor_curriculum import (
    REALTOR_EXAM_GUIDE, REALTOR_LEARNING_AREAS, REALTOR_SUBJECT_CODE, area_for_focus, learning_area,
)
from core.services.theory import build_subject_theory_roadmap

from core.services.subjects import (
    CURRENT_SUBJECT_SESSION_KEY,
    get_active_subjects,
    set_current_subject,
)
from core.services.access import premium_gating_enabled
from core.services.content_sources import logistics_source_notices, realtor_source_notices
from core.services.exam_dates import exam_countdown
from core.services import tax_clinic
from core.services.tax_clinic import plan_for, plan_status


def latest_unfinished_work(user, subject):
    return MissionWork.objects.filter(
        user=user, mission__subject=subject, mission__source_enabled=True,
        mission__is_usable_for_set=True, attempt__isnull=True,
    ).exclude(mission__review_status=Mission.REVIEW_CONFIRMED_ERROR).order_by("-updated_at").first()


def landing(request):
    subjects = get_active_subjects()

    logistics_choices = ("A 10개 · B 10개", "A 20개 · B 40개", "A 40개 · B 20개")
    followup = (request.POST if request.method == "POST" else request.GET).get("case") == "safety"
    sample_url = "?workbook=logistics" + ("&case=safety" if followup else "")
    answer_key = "workbook_logistics_safety_answer" if followup else "workbook_logistics_answer"
    if followup:
        logistics_choices = ("A 20개 · B 40개", "A 25개 · B 45개", "A 30개 · B 50개")
    if request.method == "POST" and request.POST.get("action") == "logistics_sample":
        answer = request.POST.get("answer")
        if answer in logistics_choices:
            request.session[answer_key] = answer
            return redirect(reverse("landing") + sample_url + "&result=1#workbook-question")
        return redirect(reverse("landing") + sample_url + "#workbook-question")

    if request.method == "POST" and request.POST.get("action") == "onboarding_save":
        from core.views.guest_practice import practice_courses
        from core.services.course_focus import available_courses
        from core.models import SubjectStudyPlan
        subject_code = request.POST.get("subject", "").strip()
        subject = next((item for item in subjects if item.code == subject_code), None)
        course = request.POST.get("course", "").strip()
        stage = request.POST.get("stage", "").strip()
        choices = {row["course"] for row in practice_courses() if row["subject__code"] == subject_code}
        if stage in {"first", "second"} and subject_code == REALTOR_SUBJECT_CODE:
            choices &= {area["title"] for area in REALTOR_LEARNING_AREAS if area["stage"] == stage}
        question_choice = request.POST.get("daily_questions", "5")
        questions = (request.POST.get("custom_daily_questions", "")
                     if question_choice == "custom" else question_choice)
        try:
            questions = int(questions)
            minutes = int(request.POST.get("daily_minutes", "10"))
        except ValueError:
            questions, minutes = 0, 0
        if not subject or course not in choices or not 1 <= questions <= 30 or not 1 <= minutes <= 120:
            messages.warning(request, "시험과 과목, 공부 목표를 다시 확인해 주세요.")
            if subject and course in choices:
                setup_params = {"setup": "goal", "exam": subject.code, "course": course}
                if stage in {"first", "second", "both"}:
                    setup_params["stage"] = stage
                query = urlencode(setup_params)
                return redirect(f"{reverse('landing')}?{query}")
            return redirect("landing")
        if request.user.is_authenticated:
            available = {row["name"] for row in available_courses(subject)}
            area = next((item for item in REALTOR_LEARNING_AREAS if item["title"] == course), None) if subject.code == REALTOR_SUBJECT_CODE else None
            stored_course = area["course"] if area else course
            if stored_course not in available:
                messages.warning(request, "선택한 과목을 다시 확인해 주세요.")
                return redirect("landing")
            with transaction.atomic():
                CourseFocus.objects.update_or_create(
                    user=request.user, subject=subject,
                    defaults={"course": stored_course, "area_code": area["code"] if area else ""},
                )
                SubjectStudyPlan.objects.update_or_create(
                    user=request.user, subject=subject,
                    defaults={"daily_minutes": minutes, "daily_questions": questions, "all_courses": False},
                )
                if subject.code == REALTOR_SUBJECT_CODE and stage in {
                    RealtorStudyPath.FIRST, RealtorStudyPath.SECOND, RealtorStudyPath.BOTH,
                }:
                    RealtorStudyPath.objects.update_or_create(
                        user=request.user, defaults={"path": stage},
                    )
            set_current_subject(request, subject)
            return redirect("realtor_home" if subject.code == REALTOR_SUBJECT_CODE else "mission_list")
        request.session["passstep_onboarding_goal"] = {
            "subject": subject_code, "course": course, "daily_questions": questions,
            "daily_minutes": minutes,
        }
        return redirect("guest_practice")

    if request.method == "POST":
        subject_code = request.POST.get("subject_code", "").strip()
        subject = next((item for item in subjects if item.code == subject_code), None)

        if subject:
            set_current_subject(request, subject)
            return redirect("realtor_home" if subject.code == REALTOR_SUBJECT_CODE else "mission_list")

        messages.warning(request, "선택할 수 있는 과목을 다시 확인해 주세요.")

    from core.views.guest_practice import sample_questions, eligible, guest_resume, playable_guest_question
    from core.services.guest_focus import focus_sample

    exam_code = request.GET.get("exam", "")
    setup = request.GET.get("setup", "")
    if setup not in {"range", "goal"}:
        setup = ""
    workbook = request.GET.get("workbook")
    if workbook in {"realtor", "logistics"}:
        exam_code = workbook
    exam = next((item for item in subjects if item.code == exam_code), None)
    if exam_code and exam is None:
        raise Http404("선택할 수 없는 자격시험입니다.")

    resume = guest_resume(request)
    sample = []
    if exam and not workbook and not request.user.is_authenticated:
        if exam.code == "realtor":
            sample = focus_sample(eligible().filter(subject=exam), playable_guest_question)
        sample = sample or sample_questions(exam.code)

    resume_draft = None
    saved_review = None
    if request.user.is_authenticated and exam:
        from core.services.daily_review import review_plan
        resume_draft = latest_unfinished_work(request.user, exam)
        saved_review = {**review_plan(request.user, exam, limit=3, saved_trial=True), "subject_code": exam.code}

    from core.views.guest_practice import practice_courses
    onboarding_courses = [row for row in practice_courses() if exam and row["subject__code"] == exam.code]
    onboarding_stage = request.GET.get("stage", "")
    if onboarding_stage not in {"first", "second", "both"} or not exam or exam.code != REALTOR_SUBJECT_CODE:
        onboarding_stage = ""
    if onboarding_stage in {"first", "second"}:
        stage_courses = {area["title"] for area in REALTOR_LEARNING_AREAS if area["stage"] == onboarding_stage}
        onboarding_courses = [row for row in onboarding_courses if row["course"] in stage_courses]
    onboarding_daily_questions = 5
    onboarding_daily_minutes = 10
    if request.user.is_authenticated and exam and setup == "goal":
        from core.models import SubjectStudyPlan
        from core.services.guided_study import DEFAULT_QUESTIONS
        existing_plan = SubjectStudyPlan.objects.filter(user=request.user, subject=exam).first()
        if existing_plan:
            onboarding_daily_questions = existing_plan.daily_questions or DEFAULT_QUESTIONS.get(existing_plan.daily_minutes, 5)
            onboarding_daily_minutes = existing_plan.daily_minutes
    selected_course = request.GET.get("course", "")
    if selected_course and selected_course not in {row["course"] for row in onboarding_courses}:
        selected_course = ""
    if setup == "goal" and exam and (
        not request.user.is_authenticated or not selected_course
    ):
        # The goal step saves a member's persistent plan. Guests can start a
        # short trial from course selection; a direct URL must not show them a
        # goal form whose values are ignored by the guest-practice endpoint.
        query = f"?setup=range&exam={exam.code}"
        if onboarding_stage:
            query += f"&stage={onboarding_stage}"
        return redirect(f"{reverse('landing')}{query}")
    onboarding_progress_steps = []
    onboarding_progress_index = 0
    if not exam and not workbook:
        onboarding_progress_steps = ["시험", "과목", "목표" if request.user.is_authenticated else "체험"]
    elif setup:
        uses_realtor_stage = bool(
            exam and exam.code == REALTOR_SUBJECT_CODE
            and (onboarding_stage or setup == "range")
        )
        if uses_realtor_stage:
            onboarding_progress_steps = ["시험", "범위", "과목"]
            if request.user.is_authenticated:
                onboarding_progress_steps.append("목표")
            onboarding_progress_index = (
                len(onboarding_progress_steps) - 1
                if setup == "goal"
                else 2 if onboarding_stage else 1
            )
        else:
            onboarding_progress_steps = ["시험", "과목"]
            if request.user.is_authenticated:
                onboarding_progress_steps.append("목표")
            onboarding_progress_index = len(onboarding_progress_steps) - 1 if setup == "goal" else 1
    return render(request, "core/landing.html", {
        "onboarding_setup": setup,
        "onboarding_courses": onboarding_courses,
        "onboarding_stage": onboarding_stage,
        "onboarding_choose_stage": bool(setup == "range" and exam and exam.code == REALTOR_SUBJECT_CODE and not onboarding_stage),
        "onboarding_course": selected_course,
        "onboarding_daily_questions": onboarding_daily_questions,
        "onboarding_daily_minutes": onboarding_daily_minutes,
        "onboarding_progress_steps": onboarding_progress_steps,
        "onboarding_progress_index": onboarding_progress_index,
        "resume_draft": resume_draft,
        "saved_trial_review": saved_review,
        "tax_clinic_status": plan_status(plan_for(request.user)) if exam_code == "realtor" else None,
        "exam": exam,
        "can_try": bool(sample),
        "clinic_run": request.session.get(tax_clinic.SESSION_KEY),
        "clinic_question": tax_clinic.question(0),
        "show_workbook": workbook in {"realtor", "logistics"},
        "logistics_workbook": workbook == "logistics",
        "logistics_followup": followup,
        "logistics_choices": logistics_choices,
        "logistics_correct": logistics_choices[1],
        "logistics_answer": request.session.get(answer_key) if request.GET.get("result") == "1" else None,
        "subjects": subjects,
        "resume": resume,
        "canonical_url": request.build_absolute_uri(reverse("landing")),
    })


def service_info(request):
    return render(request, "core/service_info.html", {
        "premium_gating_enabled": premium_gating_enabled(),
        "canonical_url": request.build_absolute_uri(reverse("service_info")),
    })


def privacy_info(request):
    return render(request, "core/privacy_info.html", {
        "canonical_url": request.build_absolute_uri(reverse("privacy_info")),
    })


def content_sources(request):
    coverage = (Mission.objects.filter(subject__code__in=("realtor", "logistics"),
                                     subject__is_active=True, source_enabled=True, is_usable_for_set=True)
                .exclude(review_status=Mission.REVIEW_CONFIRMED_ERROR).exclude(question_type="manual")
                .values("subject__name", "course", "chapter_code", "chapter_name")
                .annotate(total=Count("pk")).order_by("subject__name", "course", "chapter_code", "chapter_name"))
    return render(request, "core/content_sources.html", {
        "logistics_sources": logistics_source_notices(),
        "realtor_sources": realtor_source_notices(),
        "coverage": list(coverage),
        "canonical_url": request.build_absolute_uri(reverse("content_sources")),
    })


def select_subject(request, subject_code):
    subjects = get_active_subjects()
    subject = next((item for item in subjects if item.code == subject_code), None)

    if not subject:
        messages.warning(request, "선택할 수 없는 과목입니다. 다시 확인해 주세요.")
        return redirect("landing")

    set_current_subject(request, subject)
    if request.method == "POST" and request.user.is_authenticated and request.POST.get("action") == "resume":
        work = latest_unfinished_work(request.user, subject)
        if work:
            return redirect("mission_detail", mission_id=work.mission_id)
    return redirect("realtor_home" if subject.code == REALTOR_SUBJECT_CODE else "mission_list")


@login_required
def realtor_home(request):
    from core.services.daily_review import resumable_daily_question, review_plan, weekly_changes
    from core.services.exams import ongoing_exam_context
    from core.services.guided_study import build_guided_plan
    subject = Subject.objects.filter(code=REALTOR_SUBJECT_CODE, is_active=True).first()
    if subject is None:
        return redirect("landing")
    set_current_subject(request, subject)
    preference = RealtorStudyPath.objects.filter(user=request.user).first()
    path = preference.path if preference else ""
    default_stage = path if path in {RealtorStudyPath.FIRST, RealtorStudyPath.SECOND} else "all"
    filter_stage = request.GET.get("stage", default_stage)
    if filter_stage not in {"all", "first", "second"}:
        filter_stage = "all"
    eligible = Mission.objects.filter(subject=subject, is_usable_for_set=True).exclude(
        review_status=Mission.REVIEW_CONFIRMED_ERROR,
    )
    attempts = Attempt.objects.valid_for_learning().filter(user=request.user, mission__subject=subject)
    chapter_groups = build_subject_theory_roadmap(request.user, subject)
    focus = CourseFocus.objects.filter(user=request.user, subject=subject).first()
    recent_any_attempt = attempts.select_related("mission").order_by("-created_at").first()
    pending_work = MissionWork.objects.filter(
        user=request.user, attempt__isnull=True, mission__subject=subject,
    ).select_related("mission").order_by("-updated_at").first()
    area_codes = {area["code"] for area in REALTOR_LEARNING_AREAS}
    saved_area = area_for_focus(focus)
    selected_area_code = saved_area["code"] if saved_area else ""
    if not selected_area_code:
        source = pending_work.mission if pending_work else (recent_any_attempt.mission if recent_any_attempt else None)
        candidate = source.chapter_code[:4] if source else ""
        selected_area_code = candidate if candidate in area_codes else ""
    selected_area = learning_area(selected_area_code)
    if pending_work and not pending_work.mission.chapter_code.startswith(selected_area_code):
        pending_work = None
    recent_attempt = attempts.filter(mission__chapter_code__startswith=selected_area_code).order_by("-created_at").first() if selected_area else None
    areas = [
        {**area, "display_number": number,
         "available": eligible.filter(chapter_code__startswith=area["code"]).count()}
        for number, area in enumerate(REALTOR_LEARNING_AREAS, start=1)
        if filter_stage == "all" or area["stage"] == filter_stage
    ]
    recommended_area = next(
        (area for area in areas if area["available"] and area["code"] != selected_area_code),
        None,
    )
    selected_area_number = next(
        (number for number, area in enumerate(REALTOR_LEARNING_AREAS, start=1)
         if area["code"] == selected_area_code), None,
    )
    selected_group = next((group for group in chapter_groups if group["area_code"] == selected_area_code), None)
    first_visit = not selected_area and not recent_any_attempt and not pending_work
    daily_resume = resumable_daily_question(request, subject)
    if daily_resume and selected_area and not Mission.objects.filter(
        pk=daily_resume["mission_id"], chapter_code__startswith=selected_area["code"] + "-",
    ).exists():
        # A queue from a different selected area must not look like today's
        # next action after the learner changes subjects on the home screen.
        daily_resume = None
    return render(request, "core/realtor_home.html", {
        "current_subject": subject,
        "daily_resume": daily_resume,
        "ongoing_exam": ongoing_exam_context(request.user, subject),
        "today_review": review_plan(request.user, subject),
        "tax_clinic_status": plan_status(plan_for(request.user)),
        "saved_trial_review": review_plan(request.user, subject, limit=3, saved_trial=True),
        "weekly_changes": weekly_changes(request.user, subject),
        "study_path": path,
        "filter_stage": filter_stage,
        "areas": areas,
        "selected_area": selected_area,
        "selected_area_number": selected_area_number,
        "selected_group": selected_group,
        "selected_group_has_content": bool(selected_group and any(
            chapter["has_theory"] or chapter["total_count"]
            for chapter in selected_group["chapters"]
        )),
        "recommended_area": recommended_area,
        "has_focus": bool(saved_area),
        "plan_all_courses": request.user.subjectstudyplan_set.filter(subject=subject, all_courses=True).exists(),
        "recent_attempt": recent_attempt,
        "pending_work": pending_work,
        "first_visit": first_visit,
        "exam_guide_url": REALTOR_EXAM_GUIDE,
        "exam_countdown": exam_countdown(request.user, subject),
        "guided_plan": build_guided_plan(request.user, subject),
    })


@login_required
@require_POST
def realtor_choose_path(request):
    subject = Subject.objects.filter(code=REALTOR_SUBJECT_CODE, is_active=True).first()
    if subject is None:
        return redirect("landing")
    path = request.POST.get("path", "")
    if path not in dict(RealtorStudyPath.PATH_CHOICES):
        messages.warning(request, "공부할 시험 단계를 다시 선택해 주세요.")
        return redirect("realtor_home")
    RealtorStudyPath.objects.update_or_create(user=request.user, defaults={"path": path})
    set_current_subject(request, subject)
    messages.success(request, "학습 목표를 저장했습니다. 언제든 이 화면에서 바꿀 수 있어요.")
    return redirect("realtor_home")


@login_required
@require_POST
def realtor_choose_course(request):
    subject = Subject.objects.filter(code=REALTOR_SUBJECT_CODE, is_active=True).first()
    if subject is None:
        return redirect("realtor_home")
    area = learning_area(request.POST.get("area_code", "").strip())
    if area is None:
        messages.warning(request, "공부할 과목을 다시 골라 주세요.")
        return redirect("realtor_home")
    CourseFocus.objects.update_or_create(
        user=request.user, subject=subject,
        defaults={"course": area["course"], "area_code": area["code"]},
    )
    set_current_subject(request, subject)
    if request.POST.get("start") == "1":
        return redirect(f"{reverse('mission_list')}?start=1")
    return redirect("realtor_home")
