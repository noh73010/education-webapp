from django.contrib.auth.decorators import login_required
from django.http import Http404, HttpResponseBadRequest
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from core.models import ConceptReading
from core.services.concept_lessons import BY_SLUG, DRILLS, LESSONS, PRACTICE_TARGETS, find_lessons


def library(request):
    query = request.GET.get("q", "").strip()[:160]
    exam = request.GET.get("exam", "")
    subject = {"realtor": "공인중개사", "logistics": "물류관리사"}.get(exam)
    lessons = find_lessons(query)
    readings = []
    if request.user.is_authenticated:
        readings = [(BY_SLUG[r.slug], r) for r in ConceptReading.objects.filter(user=request.user)
                    .order_by("-last_read") if r.slug in BY_SLUG]
    recent = ([lesson for lesson, _ in readings] if request.user.is_authenticated else
              [BY_SLUG[key] for key in request.session.get("recent_concept_lessons", []) if key in BY_SLUG])
    return render(request, "core/concept_library.html", {
        "lessons": [lesson for lesson in lessons if not subject or lesson.subject == subject],
        "query": query, "exam": exam if subject else "", "subject_name": subject,
        "recent": [lesson for lesson in recent if not subject or lesson.subject == subject],
        "saved_cards": [(lesson, r) for lesson, r in readings if r.saved and (not subject or lesson.subject == subject)],
    })


def lesson_page(request, slug):
    lesson = BY_SLUG.get(slug)
    if not lesson:
        raise Http404
    reading = None
    if request.user.is_authenticated:
        reading, _ = ConceptReading.objects.update_or_create(user=request.user, slug=slug)
    else:
        previous = request.session.get("recent_concept_lessons", [])
        request.session["recent_concept_lessons"] = [slug] + [key for key in previous if key != slug][:5]
    group = [item for item in LESSONS if item.subject == lesson.subject]
    following = group[group.index(lesson) + 1:]
    practice = PRACTICE_TARGETS.get(slug)
    exam_code = request.GET.get("exam", "")
    exam_subject = {"realtor": "공인중개사", "logistics": "물류관리사"}
    if exam_subject.get(exam_code) != lesson.subject:
        exam_code = ""
    return render(request, "core/concept_lesson.html", {
        "lesson": lesson, "reading": reading, "following": next(iter(following), None),
        "drill": DRILLS.get(slug), "practice_course": practice[1] if practice else "", "exam": exam_code,
    })


@login_required
@require_POST
def save_card(request, slug):
    if slug not in BY_SLUG:
        raise Http404
    action = request.POST.get("action")
    note = request.POST.get("note", "").strip()
    if action not in {"save", "remove"} or len(note) > 240:
        return HttpResponseBadRequest("저장 내용을 확인해 주세요.")
    ConceptReading.objects.update_or_create(user=request.user, slug=slug, defaults={
        "saved": action == "save", "note": note if action == "save" else "",
    })
    exam_code = request.POST.get("exam", "")
    lesson = BY_SLUG[slug]
    exam_subject = {"realtor": "공인중개사", "logistics": "물류관리사"}
    if exam_subject.get(exam_code) == lesson.subject:
        return redirect(f"{reverse('concept_lesson', args=[slug])}?exam={exam_code}")
    return redirect("concept_lesson", slug=slug)
