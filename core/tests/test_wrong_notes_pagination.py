from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse

from core.models import Attempt, Mission, Subject, UserAccess
from core.services.subjects import CURRENT_SUBJECT_SESSION_KEY
from core.views.wrong_notes import WRONG_NOTES_PAGE_SIZE


class WrongNotesPaginationTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("wrong-note-user")
        UserAccess.objects.create(user=self.user, is_premium=False)
        self.subject, _ = Subject.objects.update_or_create(
            code="logistics",
            defaults={"name": "물류관리사", "is_active": True},
        )
        self.other_subject = Subject.objects.create(
            code="other-cert",
            name="다른 자격증",
            is_active=True,
        )
        self.client.force_login(self.user)
        session = self.client.session
        session[CURRENT_SUBJECT_SESSION_KEY] = self.subject.code
        session.save()

    def create_mission(self, number, *, subject=None, skill="LM01"):
        return Mission.objects.create(
            external_id=f"WRONG-PAGE-{number:03d}",
            subject=subject or self.subject,
            course="물류관리론",
            chapter_code=skill,
            chapter_name="물류관리총론",
            title=f"오답 페이지 문제 {number}",
            skill=skill,
            level=1,
            prompt=f"페이지네이션 확인용 문제 본문 {number}",
            answer_schema="1|보기 1|2|보기 2",
            correct_answer="1",
            explanation="해설",
            question_type="choice_one",
            is_usable_for_set=True,
        )

    def create_wrong_attempts(self, count, *, subject=None, skill="LM01", start=0):
        attempts = []
        for number in range(start, start + count):
            mission = self.create_mission(number, subject=subject, skill=skill)
            attempts.append(Attempt.objects.create(
                user=self.user,
                mission=mission,
                submitted_answer="2",
                is_correct=False,
            ))
        return attempts

    @override_settings(PREMIUM_GATING_ENABLED=False)
    def test_only_one_mobile_sized_page_is_rendered(self):
        self.create_wrong_attempts(205)

        response = self.client.get(reverse("wrong_notes"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="theme-logistics"')
        self.assertEqual(len(response.context["wrong_items"]), WRONG_NOTES_PAGE_SIZE)
        self.assertEqual(response.context["page_obj"].paginator.count, 205)
        self.assertEqual(response.context["page_obj"].paginator.num_pages, 11)
        self.assertEqual(
            response.content.count(b'<article class="notebook-entry"'),
            WRONG_NOTES_PAGE_SIZE,
        )
        self.assertContains(response, '<details class="card wrong-note-filters">')
        self.assertContains(response, "오답 필터 조정")
        self.assertContains(response, "미해결만")
        self.assertContains(response, 'class="card wrong-notes-header"')
        self.assertContains(response, 'aria-label="오답 상태"')
        self.assertContains(response, 'aria-current="true"')
        self.assertContains(response, "205문제")
        self.assertContains(response, f'href="{reverse("study_library")}?mode=review"')

    @override_settings(PREMIUM_GATING_ENABLED=False)
    def test_page_links_preserve_filters_and_second_page_has_only_its_items(self):
        attempts = self.create_wrong_attempts(25, skill="LM01")

        response = self.client.get(reverse("wrong_notes"), {
            "mode": "all",
            "days": "30",
            "skill": "LM01",
        })

        self.assertEqual(
            response.context["filter_query"],
            "mode=all&days=30&skill=LM01",
        )
        self.assertContains(response, "전체 오답")
        self.assertContains(response, "최근 30일")
        self.assertContains(response, "물류관리총론")
        self.assertContains(
            response,
            "?mode=all&amp;days=30&amp;skill=LM01&amp;page=2#wrong-note-list",
        )

        second_page = self.client.get(reverse("wrong_notes"), {
            "mode": "all",
            "days": "30",
            "skill": "LM01",
            "page": "2",
        })
        second_page_ids = [
            item["attempt"].id for item in second_page.context["wrong_items"]
        ]
        self.assertEqual(len(second_page_ids), 5)
        self.assertEqual(second_page_ids, [attempt.id for attempt in reversed(attempts[:5])])

    @override_settings(PREMIUM_GATING_ENABLED=False)
    def test_latest_attempt_state_drives_open_filter_and_actions_stay_distinct(self):
        mission = self.create_mission(1)
        old_wrong = Attempt.objects.create(
            user=self.user,
            mission=mission,
            submitted_answer="2",
            is_correct=False,
        )
        Attempt.objects.create(
            user=self.user,
            mission=mission,
            submitted_answer="1",
            is_correct=True,
        )

        open_response = self.client.get(reverse("wrong_notes"))
        self.assertEqual(open_response.context["wrong_items"], [])

        all_response = self.client.get(reverse("wrong_notes"), {"mode": "all"})
        self.assertEqual(len(all_response.context["wrong_items"]), 1)
        latest_attempt = all_response.context["wrong_items"][0]["attempt"]
        self.assertTrue(latest_attempt.is_correct)
        self.assertNotEqual(latest_attempt.id, old_wrong.id)
        self.assertContains(
            all_response,
            f'{reverse("mission_detail", args=[mission.id])}?attempt={latest_attempt.id}',
        )
        self.assertContains(all_response, ">다시 풀기</button>", html=False)

    @override_settings(PREMIUM_GATING_ENABLED=False)
    def test_attempts_from_another_subject_are_not_counted_or_rendered(self):
        own_attempt = self.create_wrong_attempts(1)[0]
        other_attempt = self.create_wrong_attempts(
            1,
            subject=self.other_subject,
            start=100,
        )[0]

        response = self.client.get(reverse("wrong_notes"))
        rendered_ids = [item["attempt"].id for item in response.context["wrong_items"]]

        self.assertEqual(rendered_ids, [own_attempt.id])
        self.assertNotContains(response, other_attempt.mission.prompt)

    @override_settings(PREMIUM_GATING_ENABLED=True)
    def test_future_free_policy_still_caps_wrong_notes_at_five(self):
        self.create_wrong_attempts(8)

        response = self.client.get(reverse("wrong_notes"), {"page": "2"})

        self.assertEqual(len(response.context["wrong_items"]), 5)
        self.assertTrue(response.context["is_limited"])
        self.assertFalse(response.context["has_full_access"])
        self.assertEqual(response.context["page_obj"].number, 1)
        self.assertEqual(response.context["page_obj"].paginator.num_pages, 1)
        self.assertContains(response, "무료 회원은 오답노트를 5개까지만")

    def test_recovered_filter_excludes_questions_never_answered_wrong(self):
        wrong, recovered = self.create_wrong_attempts(2)
        always_correct = self.create_mission(99)
        for mission in (recovered.mission, always_correct):
            Attempt.objects.create(user=self.user, mission=mission, submitted_answer="1", is_correct=True)
        for mode, expected in (("all", {wrong.mission_id, recovered.mission_id}),
                               ("open", {wrong.mission_id}), ("recovered", {recovered.mission_id})):
            response = self.client.get(reverse("wrong_notes"), {"mode": mode, "days": "7"})
            self.assertEqual({row["attempt"].mission_id for row in response.context["wrong_items"]}, expected)
            self.assertEqual(response.context["wrong_total"], 2)
            self.assertEqual(response.context["recovered"], 1)
            if mode == "recovered":
                self.assertContains(response, "복습 상태: 다시 맞힘")
                self.assertNotContains(response, "오답 원인:")
                self.assertNotContains(response, "원인 미기록")

    def test_empty_open_filter_links_to_recovered_questions(self):
        wrong = self.create_wrong_attempts(1)[0]
        Attempt.objects.create(
            user=self.user, mission=wrong.mission, submitted_answer="1", is_correct=True,
        )

        response = self.client.get(reverse("wrong_notes"), {"mode": "open"})

        self.assertEqual(response.context["wrong_items"], [])
        self.assertContains(response, "선택한 조건에 맞는 오답이 없습니다.")
        self.assertContains(response, "다시 맞힌 문제 보기")
        recovered = self.client.get(reverse("wrong_notes"), {"mode": "recovered"})
        self.assertEqual(len(recovered.context["wrong_items"]), 1)

    def test_wrong_note_excerpt_uses_question_instead_of_structured_context(self):
        mission = self.create_mission(90)
        mission.prompt = (
            "[CONTEXT]사례를 읽고 조건을 적용하시오.[/CONTEXT]\n"
            "[QUESTION]재주문점으로 옳은 것은?[/QUESTION]"
        )
        mission.save(update_fields=["prompt"])
        Attempt.objects.create(user=self.user, mission=mission, submitted_answer="2", is_correct=False)

        response = self.client.get(reverse("wrong_notes"))

        self.assertContains(response, "재주문점으로 옳은 것은?")
        self.assertNotContains(response, "사례를 읽고 조건을 적용하시오")

    def test_retry_stays_in_filtered_wrong_notes_and_counts_results(self):
        attempts = self.create_wrong_attempts(2)
        self.create_wrong_attempts(1, start=20, skill="LM02")
        first, second = [a.mission for a in attempts]
        for mission in (first, second):
            mission.answer_schema = "1|보기 1\n2|보기 2"
            mission.save()
        response = self.client.post(reverse("wrong_review_start", args=[first.pk]) + "?skill=LM01", follow=True)
        for mission, answer, label in [(first, "1", "다음 오답 풀기"), (second, "2", "오답 복습 결과 보기")]:
            self.assertEqual(response.context["mission"], mission)
            review = response.context["wrong_review"]
            payload = {"work_token": str(response.context["work"].pk), "wrong_review": review.pk, "submitted_answer": answer}
            url = reverse("mission_detail", args=[mission.pk])
            receipt = self.client.post(url, payload, follow=True)
            self.assertContains(receipt, label)
            self.assertEqual(self.client.post(url, payload).url, receipt.redirect_chain[0][0])
            response = self.client.get(receipt.context["continue_url"], follow=True)
        self.assertTemplateUsed(response, "core/wrong_review_result.html")
        self.assertEqual((response.context["correct"], response.context["wrong"]), (1, 1))
        self.assertEqual(response.context["reviewed_count"], 2)
        self.assertContains(response, "답안을 제출한 2문제")
        self.assertContains(response, "오답 노트로 돌아가기")
        self.assertContains(response, "학습 통계 보기")
        self.assertEqual(review.attempts.count(), 2)
        regular = self.client.get(reverse("next_learning_mission", args=[first.pk]))
        self.assertNotIn("wrong-notes", regular.get("Location", ""))

    def test_filtered_queue_has_one_action_to_start_continuous_review(self):
        selected = self.create_wrong_attempts(2, skill="LM01")
        self.create_wrong_attempts(1, start=30, skill="LM02")
        response = self.client.get(reverse("wrong_notes"), {
            "mode": "open", "days": "30", "skill": "LM01",
        })

        first_id = selected[-1].mission_id  # newest attempt is first in the list
        self.assertEqual(response.context["review_start_mission_id"], first_id)
        self.assertContains(response, "이 조건의 오답 연속 복습")
        start = self.client.post(
            reverse("wrong_review_start", args=[first_id]) + "?mode=open&days=30&skill=LM01",
            follow=True,
        )

        review = start.context["wrong_review"]
        self.assertEqual(set(review.mission_ids), {attempt.mission_id for attempt in selected})
        self.assertEqual(review.filter_query, "mode=open&days=30&skill=LM01")
        self.assertEqual(start.context["mission"].pk, first_id)

    def test_single_wrong_note_finishes_without_offering_an_unseen_question(self):
        mission = self.create_wrong_attempts(1)[0].mission
        self.create_mission(9)
        mission.answer_schema = "1|보기 1\n2|보기 2"
        mission.save()
        page = self.client.post(reverse("wrong_review_start", args=[mission.pk]), follow=True)
        review = page.context["wrong_review"]
        receipt = self.client.post(page.request["PATH_INFO"], {
            "wrong_review": review.pk, "work_token": page.context["work"].pk,
            "submitted_answer": "1",
        }, follow=True)
        self.assertContains(receipt, "오답 복습 결과 보기")
        self.assertNotContains(receipt, "다음 오답 풀기")
        result = self.client.get(receipt.context["continue_url"])
        self.assertEqual((result.context["correct"], result.context["wrong"]), (1, 0))
        self.client.force_login(get_user_model().objects.create_user("another-reviewer"))
        self.assertEqual(self.client.get(reverse("wrong_review_next", args=[review.pk])).status_code, 404)
