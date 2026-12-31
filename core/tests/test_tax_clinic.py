from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Inquiry, UserEvent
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
            self.assertNotContains(pending, "적용 근거")
            self.client.post(url, {**fields, "action": "answer", "answer": answer})
            feedback = self.client.get(url)
            self.assertContains(feedback, "적용 근거")
            if step == 1:
                self.assertContains(feedback, "종합부동산세 분납 안내")
                self.assertNotContains(feedback, "지방세법 제118조")
            self.client.post(url, {**fields, "action": "next"})
        result = self.client.get(url)
        self.assertEqual(result.context["amount_score"], 3)
        self.assertEqual(result.context["term_score"], 2)
        self.assertContains(result, "이번 3문제에서 1문제의 분납기간을 정답과 다르게 골랐어요.")
        self.assertContains(result, "다시 볼 해설", count=1)
        return {"run": run, "step": clinic.EXERCISE_SIZE, "action": "save"}

    def test_result_save_and_delayed_private_transfer(self):
        fields = self.completed_trial()
        url = reverse("tax_clinic")
        review = reverse("tax_clinic_review")
        response = self.client.post(url, fields)
        self.assertEqual(response.status_code, 302)
        login = self.client.get(response["Location"])
        self.assertContains(login, "분납 복습 저장")
        self.assertContains(login, "같은 문제 복습을 마치면 저장일 기준 3일 뒤부터")
        self.assertContains(login, "개인정보 안내")
        signup = self.client.get(reverse("signup"), {"next": url})
        self.assertContains(signup, "같은 문제 복습을 마치면 저장일 기준 3일 뒤부터")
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
        self.assertContains(self.client.get(reverse("landing"), {"exam": "realtor"}), "저장한 분납 문제 다시 풀기")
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
        self.assertEqual([counts[key] for key in ("start", "first_answer", "complete", "save_click",
                                                 "auth_arrival", "auth_success", "saved",
                                                 "clinic_review", "clinic_transfer")], [1] * 9)
        other = get_user_model().objects.create_user("other-clinic-user")
        self.client.force_login(other)
        self.assertRedirects(self.client.get(transfer), url)


    def test_clinic_report_preserves_case_version(self):
        fields = {"inquiry_type": "bug", "contact": "guest@example.com", "message": "분납기간 확인 요청"}
        url = reverse("inquiry")
        report = f"{url}?clinic_case=2&clinic_version={clinic.VERSION}"
        self.assertContains(self.client.get(report), "세법 분납 조건 비교, 사례 2")
        self.assertRedirects(self.client.post(report, fields), reverse("inquiry_done"))
        self.assertEqual(Inquiry.objects.get().message,
                         f"[세법 분납 조건 비교 · 사례 2 · 버전 {clinic.VERSION}]\n분납기간 확인 요청")
        stale = f"{url}?clinic_case=2&clinic_version={clinic.VERSION + 1}"
        self.assertNotContains(self.client.get(stale), "제보 대상")

    def test_first_answer_from_entry_is_graded_once_and_can_resume(self):
        url = reverse("tax_clinic")
        page = self.client.get(url)
        self.assertContains(page, 'value="start_answer"')
        self.assertNotContains(page, "적용 근거")
        self.assertNotIn(clinic.SESSION_KEY, self.client.session)
        fields = {"source": "naver", "action": "start_answer", "answer": "0"}
        self.assertContains(self.client.post(url, fields, follow=True), "적용 근거")
        self.client.post(url, {**fields, "answer": "2"})
        self.assertEqual(self.client.session[clinic.SESSION_KEY]["answers"], [0])
        self.assertEqual(UserEvent.objects.filter(event_type="trial_first_answer").count(), 1)
