from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import UserEvent
from core.services import tax_clinic as clinic
from core.services.trial_cohorts import trial_cohorts


class TaxClinicTests(TestCase):
    def test_each_case_has_one_correct_combination_and_identifiable_dimensions(self):
        for case in range(len(clinic.CASES)):
            outcomes = [clinic.outcome(case, choice) for choice in range(4)]
            self.assertEqual({(row["amount_ok"], row["term_ok"]) for row in outcomes},
                             {(True, True), (True, False), (False, True), (False, False)})

    def completed_trial(self):
        url = reverse("tax_clinic")
        self.client.post(url, {"action": "start", "source": "naver"})
        run = self.client.session[clinic.SESSION_KEY]["id"]
        for step, answer in enumerate((0, 1, 0)):
            fields = {"run": run, "step": step}
            pending = self.client.get(url)
            self.assertContains(pending, "답안 제출")
            self.assertNotContains(pending, "470만 원")
            self.assertNotContains(pending, "정답 ")
            self.client.post(url, {**fields, "action": "answer", "answer": answer})
            self.client.post(url, {**fields, "action": "next"})
        result = self.client.get(url)
        self.assertEqual(result.context["amount_score"], 3)
        self.assertEqual(result.context["term_score"], 2)
        return {"run": run, "step": clinic.EXERCISE_SIZE, "action": "save"}

    def test_result_save_and_delayed_private_transfer(self):
        fields = self.completed_trial()
        url = reverse("tax_clinic")
        review = reverse("tax_clinic_review")
        response = self.client.post(url, fields)
        self.assertEqual(response.status_code, 302)
        self.assertContains(self.client.get(response["Location"]), "분납 복습 저장")
        self.assertTrue(self.client.session[clinic.SESSION_KEY]["pending_save"])
        user = get_user_model().objects.create_user("clinic-user")
        self.client.force_login(user)
        self.assertContains(self.client.get(url), "data-save-on-return")
        self.assertRedirects(self.client.post(url, fields), review)
        self.client.post(url, fields)
        saved = UserEvent.objects.get(user=user, event_type=clinic.SAVED)
        self.assertEqual(saved.metadata["review_case"], 1)
        self.assertEqual(self.client.post(review, {"plan": saved.pk, "answer": 3}).status_code, 400)
        UserEvent.objects.filter(pk=saved.pk).update(created_at=timezone.now() - timedelta(days=1))
        self.assertContains(self.client.get(reverse("landing")), "저장한 분납 문제 다시 풀기")
        self.assertContains(self.client.get(review), "종합부동산세 400만 원")
        self.client.post(review, {"plan": saved.pk, "answer": 3})
        self.assertNotContains(self.client.get(review + "?check=transfer"), "470만 원")
        UserEvent.objects.filter(pk=saved.pk).update(created_at=timezone.now() - timedelta(days=3))
        transfer = review + "?check=transfer"
        self.assertContains(self.client.get(transfer), "재산세 470만 원")
        self.client.post(transfer, {"plan": saved.pk, "answer": 1})
        self.client.post(transfer, {"plan": saved.pk, "answer": 0})
        self.assertEqual(UserEvent.objects.get(user=user, event_type=clinic.TRANSFERRED).metadata["answer"], 1)
        counts = trial_cohorts(timezone.localdate(), timezone.localdate())["clinic_counts"]
        self.assertEqual([counts[key] for key in ("start", "first_answer", "complete", "saved",
                                                 "clinic_review", "clinic_transfer")], [1] * 6)
        other = get_user_model().objects.create_user("other-clinic-user")
        self.client.force_login(other)
        self.assertRedirects(self.client.get(transfer), url)
