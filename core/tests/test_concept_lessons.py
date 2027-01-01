from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from unittest.mock import patch
from core.models import Attempt, ConceptReading, Mission, Subject, UserEvent
from core.services.concept_lessons import LESSONS, PRACTICE_TARGETS
from core.services.subjects import seed_platform_subjects
from core.services.trial_cohorts import trial_cohorts


class ConceptLessonTests(TestCase):
    def seed_practice(self, subject_code, course, count=5):
        subject, _ = Subject.objects.get_or_create(code=subject_code, defaults={"name": subject_code})
        for index in range(count):
            Mission.objects.create(subject=subject, course=course, external_id=f"concept-{subject_code}-{course}-{index}",
                title=course, prompt=course, question_type="choice_one", correct_answer="1",
                answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")

    def test_public_search_and_both_drills(self):
        response = self.client.get(reverse("concept_library"), {"q": "빈 선반"})
        self.assertContains(response, "개념을 짧게 익혀요")
        self.assertContains(response, "검색 결과 2개")
        self.assertContains(response, 'type="search"')
        self.assertContains(response, LESSONS[3].title)
        detail = self.client.get(reverse("concept_lesson", args=[LESSONS[0].slug]))
        self.assertEqual(detail.content.decode().count('class="concept-back-link"'), 1)
        self.assertContains(detail, "다음 개념 읽기")
        for lesson in LESSONS:
            response = self.client.get(reverse("concept_lesson", args=[lesson.slug]))
            self.assertContains(response, lesson.answer)
            self.assertContains(response, f"?concept={lesson.slug}")
            self.assertContains(response, f"{PRACTICE_TARGETS[lesson.slug][1]} 무료 5문제 풀기")
            if lesson.slug in ("land-use", "warehouse-space"):
                self.assertContains(response, "혼자 확인하기")
        self.assertFalse(ConceptReading.objects.exists())
        self.assertFalse(Attempt.objects.exists())

    def test_library_keeps_saved_and_recent_content_secondary(self):
        user = get_user_model().objects.create_user("concept-library-saved-reader")
        lesson = LESSONS[3]
        ConceptReading.objects.create(user=user, slug=lesson.slug, saved=True)
        self.client.force_login(user)

        response = self.client.get(reverse("concept_library"))

        self.assertContains(response, "저장한 개념 · 1")
        self.assertContains(response, "최근 읽은 개념")
        self.assertContains(response, f'href="{reverse("concept_lesson", args=[lesson.slug])}"')

    @patch("core.views.problem_sets.get_problem_set_recommendations")
    def test_learning_hub_keeps_current_certificate_on_concept_link(self, recommendations):
        recommendations.return_value = {"today_sets": [], "review_sets": [], "weak_sets": [], "weak_skills": []}
        seed_platform_subjects()
        user = get_user_model().objects.create_user("concept-hub-reader")
        self.client.force_login(user)
        session = self.client.session
        session["current_subject_code"] = "realtor"
        session.save()

        hub = self.client.get(reverse("problem_set_list"))

        concept_url = f'{reverse("concept_library")}?exam=realtor'
        self.assertContains(hub, f'href="{concept_url}"')
        filtered = self.client.get(concept_url)
        self.assertTrue(filtered.context["lessons"])
        self.assertEqual({lesson.subject for lesson in filtered.context["lessons"]}, {"공인중개사"})

    def test_exam_filter_is_preserved_while_opening_and_saving_a_lesson(self):
        library_url = reverse("concept_library")
        lesson_url = reverse("concept_lesson", args=["land-use"])
        filtered = self.client.get(library_url, {"exam": "realtor"})
        self.assertContains(filtered, f'href="{lesson_url}?exam=realtor"')
        lesson = self.client.get(lesson_url, {"exam": "realtor"})
        self.assertContains(lesson, f'href="{library_url}?exam=realtor"')
        self.assertContains(lesson, "?concept=land-use&amp;exam=realtor")
        self.assertContains(lesson, "← 공인중개사 개념 목록")

        user = get_user_model().objects.create_user("concept-filter-reader")
        self.client.force_login(user)
        saved = self.client.post(reverse("concept_save", args=["land-use"]), {
            "action": "save", "note": "다시 볼 점", "exam": "realtor",
        })
        self.assertRedirects(saved, f"{lesson_url}?exam=realtor", fetch_redirect_response=False)

    def test_concept_recommendation_preserves_scope_and_counts_one_real_run(self):
        for subject, course in set(PRACTICE_TARGETS.values()):
            self.seed_practice(subject, course)
        url = reverse("guest_practice")
        for slug, (subject, course) in PRACTICE_TARGETS.items():
            response = self.client.get(url, {"concept": slug})
            self.assertContains(response, f"{course} 맛보기 5문제 시작")
            self.assertEqual(response.context["preferred_subject"], subject)
            self.assertEqual(response.context["preferred_concept"], slug)
            self.assertContains(response, 'value="practiced" checked')
        # A previously visited blog URL must not get credited for this route.
        self.client.get(url, {"blog": "warehouse"})
        response = self.client.get(url, {"concept": "warehouse-place", "exam": "logistics", "utm_source": "youtube",
                                         "utm_medium": "social", "utm_campaign": "guest-five"})
        self.assertEqual(response.context["concept_exam"], "logistics")
        self.assertFalse(response.context["promotion_entry_token"])
        self.client.post(url, {"action": "start", "subject": "logistics", "course": "보관하역론",
                               "concept": "warehouse-place", "exam": "logistics", "experience": "practiced"})
        run = self.client.session["guest_practice"]
        self.assertEqual(run["entry_source"], "concept")
        self.assertIsNone(run["blog"])
        self.assertNotIn("promotion", run)
        self.assertEqual(set(Mission.objects.filter(pk__in=[q[0] for q in run["questions"]]).values_list("course", flat=True)), {"보관하역론"})
        result = None
        for step in range(5):
            for action in ("answer", "next"):
                result = self.client.post(url, {"action": action, "step": step, "run_id": run["id"], "answer": "1"})
        if result.status_code == 302:
            result = self.client.get(result.url)
        self.assertTrue(result.context["finished"])
        self.assertContains(result, "읽은 개념 다시 보기")
        self.assertContains(result, f"{reverse('concept_lesson', args=['warehouse-place'])}?exam=logistics")
        today = timezone.localdate()
        rows = trial_cohorts(today, today)["rows"]
        self.assertEqual([(r["source"], r["counts"][:3]) for r in rows], [("개념 수업에서 이어 풀기", [1, 1, 1])])
        self.assertFalse(UserEvent.objects.filter(event_type="blog_guest_start").exists())
        self.assertContains(self.client.get(url, {"concept": "land-use"}), "기존 결과 보기")
        self.assertEqual(self.client.session["guest_practice"]["id"], run["id"])

    def test_concept_with_unavailable_or_mismatched_course_does_not_get_credit(self):
        self.seed_practice("realtor", "부동산공법", 4)
        self.seed_practice("logistics", "보관하역론")
        url = reverse("guest_practice")
        response = self.client.get(url, {"concept": "land-use"})
        self.assertContains(response, "맞춤 5문제는 아직 준비 중이에요")
        self.assertNotContains(response, "부동산공법 맛보기 5문제 시작")
        self.assertFalse(self.client.get(url, {"concept": "unpublished"}).context["preferred_concept"])
        self.client.post(url, {"action": "start", "subject": "logistics", "course": "보관하역론",
                               "concept": "land-use", "entry_source": "concept"})
        self.assertEqual(self.client.session["guest_practice"]["entry_source"], "direct")

    def test_read_save_edit_remove_without_changing_grades(self):
        user = get_user_model().objects.create_user("reader")
        self.client.force_login(user)
        url = reverse("concept_save", args=["land-use"])
        self.client.get(reverse("concept_lesson", args=["land-use"]))
        entry = ConceptReading.objects.get(user=user)
        self.assertFalse(entry.saved)
        for note in ("처음", "수정"):
            self.client.post(url, {"action": "save", "note": note})
            entry.refresh_from_db()
            self.assertEqual(entry.note, note)
            self.assertTrue(entry.saved)
        self.client.post(url, {"action": "remove"})
        entry.refresh_from_db()
        self.assertFalse(entry.saved)
        self.assertEqual(entry.note, "")
        self.assertFalse(Attempt.objects.exists())
