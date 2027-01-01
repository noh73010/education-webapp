from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import (
    Attempt, AttemptWrongPattern, AttemptWrongReason, Mission, Subject, UserWeakness,
    WrongPattern, WrongReason,
)


@override_settings(PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class StatsNavigationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("stats-learner")
        self.other = get_user_model().objects.create_user("other-stats-learner")
        self.realtor = Subject.objects.get(code="realtor")
        self.logistics = Subject.objects.get(code="logistics")
        self.mission = Mission.objects.create(
            subject=self.realtor, external_id="stats-re05-03", title="지적공부 문제",
            course="부동산공시법 및 부동산세법", chapter_code="RE05-03",
            chapter_name="이전 데이터 단원명", skill="RE05-03",
            prompt="지적공부에서 확인할 사항은?", question_type="choice_one",
            answer_schema="1|정답\n2|오답", correct_answer="1", explanation="지적공부 해설",
        )
        self.reason, _ = WrongReason.objects.get_or_create(name="문제를 잘못 읽음")
        self.client.force_login(self.user)
        session = self.client.session
        session["current_subject_code"] = self.realtor.code
        session.save()

    def make_wrong(self, user=None, mission=None):
        attempt = Attempt.objects.create(
            user=user or self.user, mission=mission or self.mission,
            submitted_answer="2", is_correct=False,
        )
        AttemptWrongReason.objects.create(attempt=attempt, wrong_reason=self.reason)
        return attempt

    def test_realtor_scope_uses_subject_and_canonical_chapter_names(self):
        first = self.make_wrong()
        latest = self.make_wrong()
        response = self.client.get(reverse("stats"))
        self.assertContains(response, "부동산공시법")
        self.assertContains(response, "지적공부")
        self.assertNotContains(response, "RE05-03")
        self.assertEqual(response.context["current_summary"]["attempted"], 1)
        self.assertEqual(response.context["current_summary"]["open"], 1)
        self.assertNotContains(response, "최근 좋아진 내용")
        self.assertNotContains(response, "재평가가 필요한 내용")
        self.assertContains(response, "마지막 풀이에서 틀린 문제 보기")
        detail_url = reverse("mission_detail", args=[self.mission.pk]) + f"?attempt={latest.pk}"
        self.assertContains(response, detail_url.replace("&", "&amp;"))
        self.assertContains(self.client.get(detail_url), "지적공부 해설")

    def test_period_summary_shows_selected_range_and_accuracy_denominator(self):
        self.make_wrong()
        self.make_wrong()

        response = self.client.get(reverse("stats"), {"period": "7"})

        self.assertContains(response, '<a href="?period=7" aria-current="page">최근 7일</a>', html=True)
        self.assertContains(response, 'aria-label="선택 기간의 풀이 통계"')
        self.assertContains(response, "기간별 학습")
        self.assertContains(response, "총 풀이")
        self.assertContains(response, "정답률")
        self.assertContains(response, "정답 0회 / 총 풀이 2회 기준")

    def test_stats_summary_is_visible_and_secondary_history_is_collapsed(self):
        self.make_wrong()

        response = self.client.get(reverse("stats"))

        self.assertContains(response, 'class="card stats-period-summary"')
        self.assertContains(response, 'class="card stats-archive"')
        self.assertContains(response, "상세 기록 더 보기")
        self.assertNotContains(response, '<details class="card stats-archive" open>')

    def test_single_wrong_pattern_is_not_described_as_repeated(self):
        attempt = self.make_wrong()
        pattern = WrongPattern.objects.create(
            subject=self.realtor, code="RE05-03-READ", name="조건을 잘못 읽음", skill="RE05-03",
        )
        AttemptWrongPattern.objects.create(attempt=attempt, wrong_pattern=pattern)
        UserWeakness.objects.create(
            user=self.user, subject=self.realtor, wrong_pattern=pattern,
            status=UserWeakness.STATUS_ACTIVE, recent_failure_count=1,
        )

        response = self.client.get(reverse("stats"))

        self.assertContains(response, "최근 확인된 오답 패턴:")
        self.assertContains(response, "조건을 잘못 읽음")
        self.assertContains(response, "(1회)")
        self.assertNotContains(response, "가장 많이 반복된 약점:")

    def test_wrong_reason_problems_are_scoped_and_use_latest_attempt_only(self):
        mine = [self.make_wrong() for _ in range(23)]
        self.make_wrong(user=self.other)
        other_subject_mission = Mission.objects.create(
            subject=self.logistics, external_id="stats-logistics", title="물류 문제",
            skill="LM01", prompt="다른 자격증 문제", question_type="choice_one",
            answer_schema="1|정답\n2|오답", correct_answer="1",
        )
        self.make_wrong(mission=other_subject_mission)
        stats = self.client.get(reverse("stats"))
        self.assertContains(stats, "문제를 잘못 읽음 · 1문제")
        self.assertNotContains(stats, reverse("wrong_reason_attempts", args=[self.reason.pk]))

        url = reverse("wrong_reason_attempts", args=[self.reason.pk])
        first_page = self.client.get(url)
        self.assertEqual(first_page.context["page_obj"].paginator.count, 1)
        self.assertEqual(len(first_page.context["page_obj"].object_list), 1)
        self.assertContains(first_page, f"?attempt={mine[-1].pk}")
        second_page = self.client.get(url, {"page": "2"})
        self.assertEqual(len(second_page.context["page_obj"].object_list), 1)
        self.assertNotContains(first_page, "다른 자격증 문제")

        Attempt.objects.filter(pk=mine[-1].pk).update(created_at=timezone.now() - timedelta(days=40))
        recent = self.client.get(url, {"period": "7"})
        self.assertEqual(recent.context["page_obj"].paginator.count, 1)

    def test_changed_question_notice_is_personal_and_disappears_after_current_answer(self):
        Attempt.objects.create(user=self.user, mission=self.mission, submitted_answer='1', grading_valid=False)
        self.client.force_login(self.user)
        session = self.client.session
        session['current_subject_code'] = 'realtor'
        session.save()
        page = self.client.get(reverse('stats'))
        self.assertContains(page, '전에 푼 문제, 다시 확인해 주세요')
        self.assertEqual(page.context['changed_questions'], [self.mission])
        self.assertTrue(page.context['has_learning_history'])
        self.assertFalse(page.context['has_valid_learning_history'])
        self.assertContains(page, '현재 기준으로 분석할 풀이가 없어요')
        self.assertContains(page, '수정된 문제부터 풀기')
        self.assertNotContains(page, '첫 학습부터 시작해 볼까요?')
        Attempt.objects.create(user=self.user, mission=self.mission, submitted_answer='1',
            grading_valid=True, mission_content_version=self.mission.content_version)
        page = self.client.get(reverse('stats'))
        self.assertNotContains(page, '전에 푼 문제, 다시 확인해 주세요')

    def test_changed_question_notice_never_uses_another_learners_record(self):
        Attempt.objects.create(user=self.other, mission=self.mission, submitted_answer='1', grading_valid=False)
        self.client.force_login(self.user)
        session = self.client.session
        session['current_subject_code'] = 'realtor'
        session.save()
        page = self.client.get(reverse('stats'))
        self.assertEqual(page.context['changed_questions'], [])
