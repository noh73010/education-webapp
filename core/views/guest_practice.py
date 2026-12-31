from datetime import date, timedelta
from hashlib import sha256
from uuid import uuid4
from zoneinfo import ZoneInfo

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.views import redirect_to_login
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.http import JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_http_methods

from core.models import Attempt, Mission, UserEvent
from core.services.attempts import save_attempt
from core.services.blog_practice_catalog import ARTICLE_POSTS
from core.services.analytics import record_event
from core.services.guest_trial import choice_feedback, beginner_intro, bonus_context
from core.services.grading import parse_choice_schema
from core.services.guest_focus import TITLE as FOCUS_TITLE, focus_sample, focus_info, result_guidance, question_details, question_source, save_preview
from core.services.concept_lessons import PRACTICE_TARGETS
from core.services.logistics_curriculum import LOGISTICS_CURRICULUM
from core.services.realtor_curriculum import REALTOR_COURSES
from core.services.subjects import set_current_subject
from core.services.trial_analytics import (
    TRIAL_SESSION_KEY as KEY, UTM_SUBJECTS, excludes_trial_analytics, promotion_entry, promotion_entry_token, record_promotion_arrival,
    tax_campaign_arrival, track_trial,
)

SIZE = 5


BLOG_COURSES = {
    "management": "물류관리론", "transport": "화물운송론",
    "international": "국제물류론", "warehouse": "보관하역론",
    "law": "물류관련법규",
    "realtor-economics": "부동산학개론",
    "realtor-civil": "민법 및 민사특별법",
    "realtor-brokerage": "공인중개사법령 및 중개실무",
    "realtor-public-law": "부동산공법",
    "realtor-registration": "부동산공시법 및 부동산세법",
    "realtor-tax": "부동산공시법 및 부동산세법",
    "realtor-worker-plan": "부동산학개론",
    "realtor-land-zones": "부동산공법",
    "realtor-land-readjustment": "부동산공법",
    "realtor-quiz-zones": "부동산공법",
    "realtor-quiz-readjustment": "부동산공법",
    "realtor-free-economics": "부동산학개론",
    "realtor-free-civil": "민법 및 민사특별법",
    "realtor-free-law": "부동산공법",
    "realtor-naver-results": "부동산학개론",
    "realtor-naver-assistant": "공인중개사법령 및 중개실무",
    "realtor-naver-fees": "공인중개사법령 및 중개실무",
    "realtor-post-224485302550": "부동산공법",
    "realtor-post-224490657002": "공인중개사법령 및 중개실무",
    "realtor-post-224516463032": "민법 및 민사특별법",
    "realtor-post-224518112460": "부동산공법",
    "logistics-post-224375966307": "물류관리론",
}
BLOG_CHAPTERS = {
    "realtor-civil": "RE02-01",
    "realtor-public-law": "RE04-06",
    "realtor-registration": "RE05",
    "realtor-tax": "RE06",
    "realtor-land-zones": "RE04-02",
    "realtor-land-readjustment": "RE04-04",
    "realtor-quiz-zones": "RE04-02",
    "realtor-quiz-readjustment": "RE04-04",
    "realtor-free-civil": "RE02-01",
    "realtor-naver-assistant": "RE03-03",
    "realtor-naver-fees": "RE03-06",
    "realtor-post-224485302550": "RE04-04",
    "realtor-post-224516463032": "RE02-01",
    "realtor-post-224518112460": "RE04-04",
}
BLOG_LABELS = {
    "realtor-civil": "민법 총칙", "realtor-public-law": "건축법",
    "realtor-registration": "부동산공시법", "realtor-tax": "부동산세법",
    "realtor-land-zones": "용도지역·지구·구역 관련 단원",
    "realtor-land-readjustment": "도시개발법(환지방식 관련 단원)",
    "realtor-quiz-zones": "용도지역·지구·구역 관련 단원",
    "realtor-quiz-readjustment": "도시개발법(환지방식 관련 단원)",
    "realtor-free-civil": "민법 총칙",
    "realtor-naver-assistant": "중개업무 및 중개사무소 운영",
    "realtor-naver-fees": "중개보수 계산과 실비",
    "realtor-post-224485302550": "도시개발법(환지방식 관련 단원)",
    "realtor-post-224516463032": "민법 총칙(대리 관련 단원)",
    "realtor-post-224518112460": "도시개발법(환지 관련 단원)",
}
BLOG_REPORT_LABELS = {
    **BLOG_LABELS,
    "realtor-worker-plan": "직장인 공부 계획 · 부동산학개론",
    "realtor-land-zones": "네이버 글 · 용도지역·지구·구역",
    "realtor-land-readjustment": "네이버 글 · 수용·사용과 환지",
    "realtor-free-economics": "무료 5문제 안내 · 부동산학개론",
    "realtor-free-civil": "무료 5문제 안내 · 민법 총칙",
    "realtor-free-law": "무료 5문제 안내 · 부동산공법",
    "realtor-quiz-zones": "공개 퀴즈 · 용도지역·지구·구역",
    "realtor-quiz-readjustment": "공개 퀴즈 · 수용·사용과 환지",
    "realtor-naver-results": "네이버 글 · 합격 발표 날 확인할 3가지",
    "realtor-naver-assistant": "네이버 글 · 중개보조원 업무 범위 OX",
    "realtor-naver-fees": "네이버 글 · 중개보수 계산",
    "realtor-post-224485302550": "네이버 대표 글 · 수용·사용과 환지",
    "realtor-post-224490657002": "네이버 대표 글 · 중개사무소 이전·폐업",
    "realtor-post-224516463032": "네이버 대표 글 · 무권대리와 표현대리",
    "realtor-post-224518112460": "네이버 대표 글 · 환지예정지 지정과 환지처분",
    "logistics-post-224375966307": "네이버 대표 글 · 안전재고와 재주문점",
}
BLOG_SESSION = "guest_blog_course"
NAVER_ARTICLE_CODES = {"realtor-naver-results", "realtor-naver-assistant", "realtor-naver-fees",
                       "realtor-post-224485302550", "realtor-post-224490657002",
                       "realtor-post-224516463032", "realtor-post-224518112460",
                       "logistics-post-224375966307"}
FEE_CALCULATION_IDS = (
    "REALTOR-RE03-06-REALTOR-33-2-1-0038",
    "REALTOR-RE03-06-REALTOR-34-2-1-0017",
)
ARTICLE_ANCHORS = {
    "realtor-naver-fees": FEE_CALCULATION_IDS,
    "realtor-post-224516463032": (
        "REALTOR-RE02-01-REALTOR-35-1-1-0047", "REALTOR-RE02-01-REALTOR-36-1-1-0043",
    ),
    "realtor-post-224518112460": (
        "REALTOR-RE04-04-REALTOR-34-2-1-0057", "REALTOR-RE04-04-REALTOR-35-2-1-0056",
    ),
}
ARTICLE_INTROS = {
    "realtor-naver-fees": "첫 문제는 중개보수 상한액 계산입니다. 이후에는 중개보수와 실비 단원의 다른 문제도 풀어봅니다.",
    "realtor-post-224516463032": "첫 문제는 무권대리 계약 사례입니다. 이어 민법 총칙의 다른 문제도 풀어봅니다.",
    "realtor-post-224518112460": "첫 문제는 환지예정지 지정 또는 환지처분의 효과입니다. 이어 도시개발법의 다른 문제도 풀어봅니다.",
}
# Keep each new article's target and promised first question in one reviewed catalog.
for _code, _route in ARTICLE_POSTS.items():
    BLOG_COURSES[_code] = _route.course
    BLOG_CHAPTERS[_code] = _route.chapter
    BLOG_LABELS[_code] = _route.label
    BLOG_REPORT_LABELS[_code] = f"네이버 대표 글 · {_route.report_title}"
    ARTICLE_ANCHORS[_code] = _route.anchors
    ARTICLE_INTROS[_code] = _route.intro
    NAVER_ARTICLE_CODES.add(_code)
REALTOR_SPLIT = {"부동산공시법": "RE05", "부동산세법": "RE06"}
PRACTICE_ORDER = {
    "realtor": (*REALTOR_COURSES[:-1], *REALTOR_SPLIT),
    "logistics": tuple(item["course"] for item in LOGISTICS_CURRICULUM),
}


def blog_subject(code):
    return "realtor" if (code or "").startswith("realtor-") else "logistics"


def track_blog(request, stage, course):
    if not excludes_trial_analytics(request, request.user):
        record_event(None, f"blog_guest_{stage}", page="guest_practice", metadata={"course": course})


def eligible():
    pilot_subjects = Q(subject__code__in=("logistics", "realtor"))
    return Mission.objects.select_related("subject").filter(
        pilot_subjects | Q(review_status=Mission.REVIEW_VERIFIED), subject__is_active=True,
        is_usable_for_set=True, source_enabled=True, question_type="choice_one", question_image__isnull=True,
    ).exclude(review_status=Mission.REVIEW_CONFIRMED_ERROR).exclude(course="").exclude(explanation="")


def current_guest_missions(state):
    """Resume only if every question is still available at the version served."""
    if not state:
        return {}
    questions = state["questions"]
    missions = eligible().in_bulk([pk for pk, _ in questions])
    return missions if all(pk in missions and missions[pk].content_version == version for pk, version in questions) else {}


def guest_resume(request, *, state=None, missions=None):
    if request.user.is_authenticated:
        return None
    if state is None:
        state = request.session.get(KEY)
    if missions is None:
        missions = current_guest_missions(state)
    if not state or not missions:
        return None
    step = state["step"]
    total = len(state["questions"])
    mission = missions[state["questions"][min(step, total - 1)][0]]
    return {"id": state["id"], "topic": state.get("topic"), "subject": mission.subject.name,
            "subject_code": mission.subject.code, "label": state.get("practice_label") or mission.course, "number": min(step + 1, total),
            "size": total, "finished": step == total, "graded": len(state["answers"]) > step}


def practice_courses():
    rows = []
    for row in eligible().values("subject__code", "subject__name", "course").distinct():
        if row["subject__code"] == "realtor" and row["course"] == REALTOR_COURSES[-1]:
            rows.extend({**row, "course": label} for label in REALTOR_SPLIT)
        else:
            rows.append(row)
    def key(row):
        subject, course = row["subject__code"], row["course"]
        order = PRACTICE_ORDER.get(subject, ())
        return (subject != "realtor", order.index(course) if course in order else len(order), course)
    return sorted(rows, key=key)


def daily_sample(missions):
    if len(missions) < SIZE:
        return []
    # A stable shuffled pool rotates by five each Korean calendar day.
    # Unlike independently random daily draws, consecutive days cannot be identical
    # when more than five valid questions are available.
    pool = sorted(missions, key=lambda m: sha256(
        f"guest-daily-v1:{m.subject.code}:{m.course}:{m.pk}".encode()
    ).digest())
    start = timezone.localdate(timezone=ZoneInfo("Asia/Seoul")).toordinal() * SIZE % len(pool)
    return [pool[(start + index) % len(pool)] for index in range(SIZE)]


def article_sample(subject, course, chapter, source):
    sample = sample_questions(subject, course, chapter)
    anchor_ids = ARTICLE_ANCHORS.get(source)
    if not anchor_ids or not sample:
        return sample
    anchor = next((mission for mission in eligible().filter(
        subject__code=subject, course=course, chapter_code=chapter,
        external_id__in=anchor_ids,
    ).order_by("external_id") if playable_guest_question(mission)), None)
    return [anchor, *(mission for mission in sample if mission.pk != anchor.pk)][:SIZE] if anchor else []


def playable_guest_question(mission):
    choices = parse_choice_schema(mission.answer_schema)
    keys = {choice["key"] for choice in choices}
    return len(choices) == len(keys) == 5 and mission.correct_answer in keys and bool(mission.explanation.strip())


def sample_questions(subject, course="", chapter=""):
    candidates = eligible().filter(subject__code=subject)
    if chapter:
        candidates = candidates.filter(chapter_code__startswith=chapter + "-") if chapter in REALTOR_SPLIT.values() else candidates.filter(chapter_code=chapter)
    if course:
        candidates = candidates.filter(course=course)
    else:
        from django.db.models import Case, IntegerField, Value, When
        preferred = {"realtor": "부동산학개론", "logistics": "물류관리론"}.get(subject, "")
        candidates = candidates.annotate(priority=Case(
            When(course=preferred, then=Value(0)), default=Value(1), output_field=IntegerField(),
        )).order_by("priority", "course", "pk")
    if course:
        candidates = candidates.order_by("pk")
    selected = []
    current_course = None
    for mission in candidates.iterator():
        if mission.course != current_course:
            if len(selected) >= SIZE:
                return daily_sample(selected)
            selected = []
            current_course = mission.course
        if playable_guest_question(mission):
            selected.append(mission)
    return daily_sample(selected)


@never_cache
@require_http_methods(["GET", "POST"])
def guest_practice(request):
    state = request.session.get(KEY)
    action = request.POST.get("action")
    error = ""
    recovery_topic = ""
    blog_code = request.GET.get("blog")
    preferred = BLOG_COURSES.get(blog_code)
    lesson = {"reorder-point": ("logistics", "물류관리론"),
              "realtor-intro": ("realtor", "부동산학개론"),
              "building-ratios": ("realtor", "부동산공법")}.get(request.GET.get("lesson"))
    concept_slug = request.GET.get("concept", "")
    concept = PRACTICE_TARGETS.get(concept_slug) if not blog_code and not lesson else None
    concept_exam = request.GET.get("exam", "")
    if concept_exam not in {"realtor", "logistics"} or (concept and concept[0] != concept_exam):
        concept_exam = ""
    campaign_subject = UTM_SUBJECTS.get(request.GET.get("utm_campaign")) if not blog_code and not lesson and not concept else None
    if lesson and not preferred:
        preferred = lesson[1]
    elif concept:
        preferred = concept[1]
    if request.method == "GET" and blog_code in BLOG_COURSES and not request.user.is_authenticated:
        if request.session.get(BLOG_SESSION) != blog_code:
            track_blog(request, "arrival", blog_code)
            request.session[BLOG_SESSION] = blog_code
    if request.user.is_authenticated and state and state.get("blog") and state["step"] == SIZE and not state.get("blog_login"):
        track_blog(request, "login", state["blog"])
        state["blog_login"] = True
        request.session[KEY] = state
    if action == "start":
        from core.services.study_topics import TOPICS, topic_sample
        if (state and state["answers"] and not request.user.is_authenticated
                and request.POST.get("replace_run") != state["id"] and current_guest_missions(state)):
            return render(request, "core/guest_practice_conflict.html", {
                "error": "이 브라우저에 풀던 문제가 있어요. 이어서 풀거나 다른 과목을 골라 새로 시작할 수 있어요.",
                "new_url": reverse("guest_practice") + "?choose=1",
            }, status=409)
        topic_code = request.POST.get("topic", "")
        topic = TOPICS.get(topic_code)
        experience = request.POST.get("experience", "legacy")
        if experience not in ("beginner", "practiced", "legacy"):
            experience = "legacy"
        entry_source = request.POST.get('entry_source', 'direct')
        if entry_source not in ('home', 'exam', 'topic', 'naver', 'share'):
            entry_source = 'direct'
        subject = request.POST.get("subject")
        course = request.POST.get("course", "")
        selection = request.POST.get('selection', '')
        if selection:
            available = {(item['subject__code'], item['course']) for item in practice_courses()}
            parts = tuple(selection.split('|', 1))
            if parts in available:
                subject, course = parts
            else:
                subject, course = '', ''
        chapter = REALTOR_SPLIT.get(course, "") if subject == "realtor" else ""
        if chapter:
            course = REALTOR_COURSES[-1]
        source = request.POST.get("blog")
        if source not in BLOG_COURSES or BLOG_COURSES[source] != course or blog_subject(source) != subject:
            source = None
        if topic:
            subject, course = "realtor", topic["course"]
            source = None
        concept_start = (not topic and not source and PRACTICE_TARGETS.get(request.POST.get("concept")) == (subject, course))
        if concept_start:
            entry_source = "concept"
        focused = request.POST.get("entry_mode") == "focus" and subject == "realtor" and not source and not course
        sample = focus_sample(eligible().filter(subject__code=subject), playable_guest_question) if focused else []
        focused = bool(sample)
        sample = topic_sample(topic_code, eligible(), playable_guest_question) if topic else sample or article_sample(subject, course, chapter or BLOG_CHAPTERS.get(source, ""), source)
        selected = [[mission.pk, mission.content_version] for mission in sample]
        if len(selected) == SIZE:
            short_count = {"1": 1, "3": 3}.get(request.POST.get("question_count"))
            short_run = bool(short_count and entry_source in {"home", "exam"} and not (topic or source or concept_start))
            if short_run:
                selected = selected[:short_count]
            blog = None if topic or short_run else request.session.get(BLOG_SESSION)
            # Only the explicitly selected recommendation may receive credit.
            # A later ordinary course selection must not inherit a past link.
            if request.user.is_authenticated or source != blog or sample[0].subject.code != blog_subject(blog) or BLOG_COURSES.get(blog) != sample[0].course:
                blog = None
            if blog:
                track_blog(request, "start", blog)
            practice_label = BLOG_LABELS.get(source) or next((label for label, prefix in REALTOR_SPLIT.items()
                                   if prefix == (chapter or BLOG_CHAPTERS.get(source))), "")
            if topic:
                practice_label = topic['title']
            elif focused:
                practice_label = FOCUS_TITLE
            request.session[KEY] = {
                'id': uuid4().hex, 'questions': selected, 'answers': [], 'step': 0,
                'blog': blog, 'practice_label': practice_label, 'subject': subject,
                'experience': experience, 'topic': topic_code if topic else 'general',
                'entry_source': entry_source, 'entry_mode': 'short' if short_run else ('focus' if focused else 'daily'),
                'concept_slug': request.POST.get("concept", "") if concept_start else "",
                'concept_exam': request.POST.get("exam", "") if concept_start and request.POST.get("exam") == subject else "",
            }
            arrival = tax_campaign_arrival(request, topic_code, entry_source, request.POST.get("campaign"))
            if arrival:
                request.session[KEY]["campaign_arrival"] = arrival
            promotion = promotion_entry(request) if not short_run and not topic and not blog and not source and not concept_start else None
            if promotion and promotion["campaign"] in ("guest-five", f"{subject}-practice"):
                record_promotion_arrival(promotion)
                request.session[KEY]["promotion"] = promotion
            track_trial(request, request.session[KEY], "start")
            return redirect("guest_practice")
        error = "이 과목의 맛보기 문제는 아직 준비 중입니다. 다른 과목을 선택해 주세요."
    if action in ("answer", "confidence", "next", "save", "followup_start", "followup_answer", "save_first", "show_concept") and (
        not state or request.POST.get("run_id") != state["id"]
    ):
        message = "다른 탭에서 맛보기를 다시 시작했거나 체험이 종료됐어요. 현재 체험으로 돌아가 주세요."
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return JsonResponse({"saved": False, "error": message}, status=409)
        return render(request, "core/guest_practice_conflict.html", {"error": message}, status=409)
    missions = current_guest_missions(state)
    if state and not missions:
        from core.services.study_topics import TOPICS
        recovery_topic = state.get("topic") if state.get("topic") in TOPICS else ""
        request.session.pop(KEY)
        state = None
        if not error:
            error = "문제가 업데이트됐어요. 같은 주제에서 새 체험을 시작할 수 있어요."
    choosing = request.method == "GET" and (request.GET.get("choose") == "1" or preferred or campaign_subject)
    if state and action != "start" and not choosing:
        total = len(state["questions"])
        step = state["step"]
        answers = state["answers"]
        assisted = state.get("experience") == "beginner" or state.get("concept_opened", False)
        if request.method == "GET" and not request.user.is_authenticated and request.GET.get("resume") in ("home", "topic", "chooser"):
            if step < total and request.GET.get("resume") == "home":
                track_trial(request, state, "resume_from_home")
            return redirect(request.path + ("#trial-followup" if state.get("followup", {}).get("early") and step == 0 else ""))
        pilot = state.get("topic") == "tax-installments"
        first_reviewable = pilot and step == 0 and bool(answers) and (
            not answers[0][2] or answers[0][1] in ("guessed", "unsure")
        )
        if request.method == "GET" and request.user.is_authenticated and state.get("save_after_login") == state["id"]:
            track_trial(request, state, "auth_return")
        if action == "save_first" and first_reviewable:
            if not request.user.is_authenticated:
                track_trial(request, state, "save_click")
                state["save_after_login"] = state["id"]
                state["save_first_pending"] = True
                state["pending_review_count"] = 1
                request.session[KEY] = state
                return redirect_to_login(request.path)
            first = missions[state["questions"][0][0]]
            answer, confidence, correct = answers[0]
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
                saved = UserEvent.objects.filter(user=request.user, event_type="guest_first_saved",
                                                 metadata__run=state["id"]).first()
                if saved is None:
                    attempt = save_attempt(user=request.user, mission=first, submitted_answer=answer,
                                           confidence_level=confidence, is_correct=correct)
                    if assisted:
                        attempt.learning_evidence = False
                        attempt.save(update_fields=["learning_evidence"])
                    saved = UserEvent.objects.create(user=request.user, event_type="guest_first_saved",
                        metadata={"run": state["id"], "review_missions": [first.pk], "answer": answer, "confidence": confidence,
                                  "analytics_excluded": excludes_trial_analytics(request, request.user)})
                    track_trial(request, state, "saved")
            set_current_subject(request, first.subject)
            state.pop("save_first_pending", None)
            state.pop("save_after_login", None)
            state.pop("pending_review_count", None)
            state["first_saved_user"] = request.user.pk
            state["first_saved_day"] = (timezone.localtime(saved.created_at).date() + timedelta(days=1)).isoformat()
            request.session[KEY] = state
            return redirect("guest_practice")
        if action == "login" and step == total and request.POST.get("run_id") == state["id"] and not request.user.is_authenticated:
            if not state.get("save_click"):
                track_trial(request, state, "save_click")
                state["save_click"] = True
                request.session[KEY] = state
            if state.get("blog") and not state.get("blog_login_click"):
                track_blog(request, "login_click", state["blog"])
                state["blog_login_click"] = True
                request.session[KEY] = state
            state["save_after_login"] = state["id"]
            comparison = state.get("followup", {})
            state["pending_review_count"] = sum(not correct or confidence in ("guessed", "unsure")
                                                for _, confidence, correct in answers)
            if "answer" in comparison and not comparison.get("correct"):
                state["pending_review_count"] += 1
            request.session[KEY] = state
            return redirect_to_login(request.path)
        if action == "save" and step == total:
            if not state.get("save_click"):
                track_trial(request, state, "save_click")
                state["save_click"] = True
                request.session[KEY] = state
            if not request.user.is_authenticated:
                return redirect_to_login(request.path)
            with transaction.atomic():
                get_user_model().objects.select_for_update().get(pk=request.user.pk)
                if not UserEvent.objects.filter(user=request.user, event_type="guest_practice_saved", metadata__run=state["id"]).exists():
                    saved_answers = [(missions[pk], answer, confidence, correct)
                                     for (pk, _), (answer, confidence, correct) in zip(state["questions"], answers)]
                    extra = state.get("followup", {})
                    extra_mission = eligible().filter(pk=extra.get("pk"), content_version=extra.get("version")).first()
                    if extra_mission and "answer" in extra:
                        saved_answers.append((extra_mission, extra["answer"], "", extra["correct"]))
                    assisted_ids = {state['questions'][0][0], extra.get('pk')}
                    first_saved = UserEvent.objects.filter(user=request.user, event_type="guest_first_saved",
                        metadata__run=state["id"]).first()
                    for saved_mission, answer, confidence, correct in saved_answers:
                        if (first_saved and saved_mission.pk == state["questions"][0][0]
                                and first_saved.metadata["answer"] == answer and first_saved.metadata["confidence"] == confidence):
                            continue
                        saved_attempt = save_attempt(user=request.user, mission=saved_mission, submitted_answer=answer,
                                     confidence_level=confidence, is_correct=correct)
                        if assisted and saved_mission.pk in assisted_ids:
                            saved_attempt.learning_evidence = False
                            saved_attempt.save(update_fields=['learning_evidence'])
                    metadata = {"run": state["id"], "entry_mode": state.get("entry_mode", "daily"),
                                "subject": state.get("subject", ""), "topic": state.get("topic", "general"), "experience": state.get("experience", "legacy"), "entry_source": state.get("entry_source", "unknown"),
                                "analytics_excluded": excludes_trial_analytics(request, request.user),
                                "review_missions": [m.pk for m, _, confidence, correct in saved_answers
                                                    if not correct or confidence in ("guessed", "unsure")]}
                    if state.get("blog"):
                        metadata.update(course=state["blog"])
                    UserEvent.objects.create(user=request.user, event_type="guest_practice_saved", metadata=metadata)
                    track_trial(request, state, "saved")
                    if state.get("blog"):
                        track_blog(request, "saved", state["blog"])
            set_current_subject(request, missions[state["questions"][0][0]].subject)
            request.session.pop(KEY, None)
            messages.success(request, "오늘 풀이를 내 학습 기록에 저장했어요. 오답과 헷갈린 정답은 저장 다음날부터 복습 대상으로 안내합니다.")
            needs_review = any(not correct or confidence in ("guessed", "unsure") for _, confidence, correct in answers)
            needs_review = needs_review or bool(state.get("followup", {}).get("answer") and not state["followup"].get("correct"))
            mode = "review" if needs_review else "history"
            return redirect("/study-library/?mode=" + mode)
        if step < total:
            mission = missions[state["questions"][step][0]]
            choices = parse_choice_schema(mission.answer_schema)
            graded = len(answers) > step
            early_guidance = None
            early_bonus = None
            if total == SIZE and step == 0 and graded and state.get('experience') in ('beginner', 'practiced'):
                first_review = [{'mission': mission, 'number': 1, 'answer': answers[0][0],
                    'correct': answers[0][2], 'uncertain': answers[0][1] in ('guessed', 'unsure')}]
                early_guidance = result_guidance(first_review,
                    eligible().exclude(pk__in=[pk for pk, _ in state['questions']]), playable_guest_question)
                if not early_guidance['same_concept']:
                    early_guidance = None
                extra = state.get('followup', {})
                extra_mission = eligible().filter(pk=extra.get('pk'), content_version=extra.get('version')).first()
                if extra and not extra_mission:
                    state.pop('followup', None)
                    request.session[KEY] = state
                    extra = {}
                    error = '비교 문제가 업데이트됐어요. 다시 확인해 주세요.'
                if action == 'followup_start' and early_guidance and early_guidance['alternative'] and not extra:
                    target = early_guidance['alternative']
                    state['followup'] = {'pk': target.pk, 'version': target.content_version,
                                         'source_pk': mission.pk, 'source_correct': answers[0][2], 'early': True}
                    request.session[KEY] = state
                    track_trial(request, state, 'followup_start')
                    return redirect(request.path + '#trial-followup')
                if action == 'followup_answer' and extra_mission and 'answer' not in extra:
                    answer = request.POST.get('answer')
                    if answer in {c['key'] for c in parse_choice_schema(extra_mission.answer_schema)}:
                        extra.update(answer=answer, correct=answer == extra_mission.correct_answer)
                        state['followup'] = extra
                        request.session[KEY] = state
                        track_trial(request, state, 'followup_answer')
                        return redirect(request.path + '#trial-followup')
                    error = '비교 문제의 답을 선택해 주세요.'
                early_bonus = bonus_context(extra, extra_mission, mission)
            if action == "show_concept" and step == 0 and not graded:
                state["concept_opened"] = True
                request.session[KEY] = state
                return redirect(request.path + "#trial-concept")
            if action == "answer" and not graded and request.POST.get("step") == str(step):
                answer = request.POST.get("answer")
                confidence = request.POST.get("confidence", "")
                if answer in {choice["key"] for choice in choices} and confidence in {"", *dict(Attempt.CONFIDENCE_CHOICES)}:
                    if step == 0:
                        if state.get("topic") == "tax-installments":
                            from core.services.tax_entry_stats import record_stage
                            record_stage(request, "five_answer", state.get("entry_source"))
                        track_trial(request, state, "first_answer")
                    if step == 0 and state.get("blog"):
                        track_blog(request, "first_answer", state["blog"])
                    answers.append([answer, confidence if answer == mission.correct_answer else "", answer == mission.correct_answer])
                    request.session[KEY] = state
                    return redirect("guest_practice")
                error = "답안을 선택해 주세요."
            if action == "confidence" and graded and answers[step][2] and request.POST.get("step") == str(step) and request.POST.get("confidence") in ("", "guessed", "unsure"):
                # AJAX sets an explicit state; the native form toggles a repeated choice.
                selected = request.POST["confidence"]
                if request.headers.get("X-Requested-With") != "XMLHttpRequest" and selected == answers[step][1]:
                    selected = ""
                answers[step][1] = selected
                if step == 0 and not selected and state.pop("save_first_pending", False):
                    state.pop("save_after_login", None)
                    state.pop("pending_review_count", None)
                request.session[KEY] = state
                if request.headers.get("X-Requested-With") == "XMLHttpRequest":
                    return JsonResponse({"saved": True, "confidence": answers[step][1]})
                return redirect("guest_practice")
            if action == "confidence" and request.headers.get("X-Requested-With") == "XMLHttpRequest":
                return JsonResponse({"saved": False, "error": "문제 상태가 변경됐어요. 새로고침 후 다시 선택해 주세요."}, status=409)
            if action == "next" and graded and request.POST.get("step") == str(step):
                if step == 0 and early_guidance and not state.get("followup"):
                    state["comparison_skipped"] = True
                if state.pop("save_first_pending", False):
                    state.pop("save_after_login", None)
                    state.pop("pending_review_count", None)
                state["step"] += 1
                if state["step"] == total:
                    track_trial(request, state, "complete")
                if state["step"] == total and state.get("blog"):
                    track_blog(request, "complete", state["blog"])
                request.session[KEY] = state
                return redirect("guest_practice")
            return render(request, "core/guest_practice.html", {
                "run_id": state["id"], "mission": mission, "choices": choices, "step": step, "number": step + 1, "total": total,
                "practice_label": state.get("practice_label"), "focus_info": focus_info(mission) if graded else None,
                "question_details": question_details(mission) if graded else None, "question_source": question_source(mission),
                "graded": graded, "correct": graded and answers[step][2],
                "selected_answer": answers[step][0] if graded else "",
                "confidence": answers[step][1] if graded else "", "error": error,
                "choice_feedback": choice_feedback(mission, answers[step][0]) if graded else None,
                "beginner_intro": beginner_intro(mission) if step == 0 and not graded and assisted else None,
                "early_guidance": early_guidance, "early_bonus": early_bonus,
                "pilot_first": pilot and step == 0,
                "first_reviewable": first_reviewable,
                "first_saved": request.user.is_authenticated and state.get("first_saved_user") == request.user.pk,
                "auto_save_first": first_reviewable and request.user.is_authenticated and state.get("save_first_pending"),
                "first_review_day": timezone.localdate() + timedelta(days=1),
                "first_saved_day": date.fromisoformat(state["first_saved_day"]) if state.get("first_saved_day") else None,
            })
        review = []
        for number, ((pk, _), (answer, confidence, correct)) in enumerate(zip(state["questions"], answers), 1):
            mission = missions[pk]
            review.append({
                "number": number, "mission": mission, "answer": answer,
                "correct": correct, "uncertain": correct and confidence in ("guessed", "unsure"),
                "confidence": dict(Attempt.CONFIDENCE_CHOICES).get(confidence, ""),
                "choices": parse_choice_schema(mission.answer_schema), "source": question_source(mission),
            })
        guidance = result_guidance(review, eligible(), playable_guest_question)
        if state.get("comparison_skipped") or total < SIZE:
            guidance["alternative"] = None
        extra = state.get("followup", {})
        extra_mission = eligible().filter(pk=extra.get("pk"), content_version=extra.get("version")).first()
        if extra and not extra_mission:
            state.pop("followup", None)
            request.session[KEY] = state
            error = "추가 문제가 업데이트되었어요. 다른 문제로 다시 확인해 주세요."
            extra = {}
        if action == "followup_start" and not extra and guidance["alternative"]:
            target = guidance["alternative"]
            state["followup"] = {"pk": target.pk, "version": target.content_version, "source_pk": guidance["mission"].pk, "source_correct": guidance["original_correct"]}
            request.session[KEY] = state
            track_trial(request, state, "followup_start")
            return redirect(request.path + "#trial-followup")
        if action == "followup_answer" and extra_mission and "answer" not in extra:
            answer = request.POST.get("answer")
            if answer in {c["key"] for c in parse_choice_schema(extra_mission.answer_schema)}:
                extra.update(answer=answer, correct=answer == extra_mission.correct_answer)
                state["followup"] = extra
                request.session[KEY] = state
                track_trial(request, state, "followup_answer")
                return redirect(request.path + "#trial-followup")
            error = "추가 문제의 답안을 선택해 주세요."
        source_mission = missions.get(extra.get('source_pk'), guidance['mission'])
        bonus = bonus_context(extra, extra_mission, source_mission)

        from core.services.study_topics import share_context
        return render(request, "core/guest_practice.html", {
            **share_context(request, review[0]["mission"].subject, [r["mission"] for r in review]),
            "run_id": state["id"], "review": review, "guidance": guidance, "bonus": bonus, "error": error,
            "save_preview": save_preview(review, bonus),
            "auto_save": request.user.is_authenticated and state.get("save_after_login") == state["id"], "course": state.get("practice_label") or review[0]["mission"].course,
            "share_realtor": review[0]["mission"].subject.code == "realtor",
            "review_count": sum(not row[2] or row[1] in ("guessed", "unsure") for row in answers) + int(bool(bonus and bonus["graded"] and not bonus["correct"])),
            "beginner_practice": assisted,
            "review_day": timezone.localdate() + timedelta(days=1),
            "comparison_skipped": state.get("comparison_skipped"),
            "concept_return_url": (reverse("concept_lesson", args=[state["concept_slug"]])
                + (f"?exam={state['concept_exam']}" if state.get("concept_exam") else ""))
                if state.get("concept_slug") in PRACTICE_TARGETS else "",
            "finished": True, "total": total, "score": sum(row[2] for row in answers),
            "wrong": sum(not row[2] for row in answers),
            "uncertain": sum(row[2] and row[1] in ("guessed", "unsure") for row in answers),
        })
    courses = practice_courses()
    chosen_exam = request.GET.get("exam", "") if request.GET.get("choose") == "1" else ""
    exam_courses = [item for item in courses if item["subject__code"] == chosen_exam]
    if exam_courses:
        courses = exam_courses
    if campaign_subject:
        targeted_courses = [item for item in courses if item["subject__code"] == campaign_subject]
        if targeted_courses:
            courses = targeted_courses
        else:
            campaign_subject = None
    article_practice_unavailable = blog_code in NAVER_ARTICLE_CODES and not article_sample(
        blog_subject(blog_code), preferred, BLOG_CHAPTERS.get(blog_code, ""), blog_code,
    )
    concept_practice_unavailable = bool(concept and not sample_questions(*concept))
    return render(request, "core/guest_practice.html", {"courses": courses, "error": error, "preferred": preferred,
                  "chosen_exam": chosen_exam if exam_courses else "",
                  "campaign_subject_name": courses[0]["subject__name"] if campaign_subject else "",
                  "promotion_entry_token": promotion_entry_token(request) if not blog_code and not concept else "",
                  "resume": guest_resume(request, state=state, missions=missions), "recovery_topic": recovery_topic,
                  "article_practice_unavailable": article_practice_unavailable or concept_practice_unavailable,
                  "article_intro": ARTICLE_INTROS.get(blog_code, "") if not article_practice_unavailable else "",
                  "preferred_label": BLOG_LABELS.get(blog_code, preferred), "preferred_blog": blog_code if blog_code in BLOG_COURSES else "",
                  "preferred_concept": concept_slug if concept else "",
                  "concept_exam": concept_exam if concept else "",
                  "preferred_subject": blog_subject(blog_code) if blog_code in BLOG_COURSES else (lesson[0] if lesson else (concept[0] if concept else "logistics"))})
