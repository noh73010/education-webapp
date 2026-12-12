from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from core.models import Attempt, ConceptReading
from core.services.concept_lessons import LESSONS


class ConceptLessonTests(TestCase):
    def test_public_search_and_both_drills(self):
        response = self.client.get(reverse("concept_library"), {"q": "빈 선반"})
        self.assertContains(response, LESSONS[3].title)
        for lesson in LESSONS:
            response = self.client.get(reverse("concept_lesson", args=[lesson.slug]))
            self.assertContains(response, lesson.answer)
            if lesson.slug in ("land-use", "warehouse-space"):
                self.assertContains(response, "혼자 확인하기")
        self.assertFalse(ConceptReading.objects.exists())
        self.assertFalse(Attempt.objects.exists())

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
