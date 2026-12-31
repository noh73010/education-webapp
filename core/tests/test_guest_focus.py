from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core.models import Attempt, Mission, Subject, UserEvent
from core.services.guest_focus import FOCUS, identity, trial_funnel


class GuestFocusTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        subject, _ = Subject.objects.get_or_create(code="realtor", defaults={"name": "공인중개사"})
        for source, alternative, title, _ in FOCUS:
            for short in (source, alternative):
                Mission.objects.get_or_create(external_id=identity(short), defaults=dict(
                    subject=subject, course="민법 및 민사특별법", chapter_code="RE02-01", chapter_name="민법 총칙",
                    title=title, prompt="사례 " + short, question_type="choice_one", correct_answer="1",
                    answer_schema="1|가\n2|나\n3|다\n4|라\n5|마", explanation="비공개 해설 " + short))
        cls.url = reverse("guest_practice")

    def setUp(self):
        from unittest.mock import patch
        from core.services.content_review import content_fingerprint
        groups = []
        for source, alternative, title, tip in FOCUS:
            missions = Mission.objects.filter(external_id__in=[identity(source), identity(alternative)])
            groups.append({'subject': 'realtor', 'title': title, 'comparison': tip,
                           'missions': {m.external_id: content_fingerprint(m) for m in missions}})
        patcher = patch('core.services.concept_catalog.catalog', return_value=groups)
        patcher.start()
        self.addCleanup(patcher.stop)

    def post(self, action, **data):
        return self.client.post(self.url, {"action": action, "run_id": self.client.session.get("guest_practice", {}).get("id", ""), **data})

    def complete(self, wrong=None, unsure=None):
        self.post("start", subject="realtor", entry_mode="focus")
        for step in range(5):
            self.post("answer", step=step, answer="2" if step == wrong else "1")
            if step == unsure:
                self.post("confidence", step=step, confidence="unsure")
            self.post("next", step=step)

    def test_curated_entry_and_no_preview_answer_leak(self):
        page = self.client.get(reverse("landing"), {"exam": "realtor"})
        self.assertContains(page, "추천 3문제 풀기")
        self.assertNotContains(page, "비공개 해설")
        self.post("start", subject="realtor", entry_mode="focus")
        state = self.client.session["guest_practice"]
        ids = [Mission.objects.get(pk=pk).external_id for pk, _ in state["questions"]]
        self.assertEqual(ids, [identity(x[0]) for x in FOCUS])
        self.assertNotContains(self.client.get(self.url), "비공개 해설")

    def test_wrong_takes_priority_and_bonus_is_new_and_not_spoiled(self):
        self.complete(wrong=2, unsure=0)
        page = self.client.get(self.url)
        self.assertEqual(page.context["guidance"]["title"], FOCUS[2][2])
        original = self.client.session["guest_practice"]["questions"]
        self.post("followup_start")
        page = self.client.get(self.url)
        self.assertEqual(page.context["bonus"]["mission"].external_id, identity(FOCUS[2][1]))
        self.assertNotContains(page, "비공개 해설 " + FOCUS[2][1])
        self.assertEqual(self.client.session["guest_practice"]["questions"], original)
        self.post("followup_answer", answer="1")
        self.assertContains(self.client.get(self.url), "비공개 해설 " + FOCUS[2][1])
        self.post("followup_answer", answer="2")
        self.assertTrue(self.client.session["guest_practice"]["followup"]["correct"])
        self.assertEqual(UserEvent.objects.filter(event_type="trial_followup_answer").count(), 1)

    def test_all_correct_challenge_without_claiming_weakness_and_no_forced_signup(self):
        self.complete()
        page = self.client.get(self.url)
        self.assertFalse(page.context["guidance"]["needs_review"])
        self.assertContains(page, "첫 5문제는 모두 정답이에요")
        self.assertContains(page, "선택한 답만으로 오답 원인이나 전체 실력을 단정하지 않아요")
        self.assertFalse(Attempt.objects.exists())
        self.assertEqual(UserEvent.objects.filter(event_type="trial_start").count(), 1)
        self.client.get(self.url)
        self.post("next", step=4)
        self.assertEqual(UserEvent.objects.filter(event_type="trial_complete").count(), 1)

    def test_login_save_includes_bonus_once_and_preserves_review_targets(self):
        self.complete(wrong=0)
        self.post("followup_start")
        self.post("followup_answer", answer="2")
        user = get_user_model().objects.create_user(username="focus-learner")
        self.client.force_login(user)
        response = self.post("save")
        self.assertEqual(response.status_code, 302)
        self.assertEqual(Attempt.objects.filter(user=user).count(), 6)
        save = UserEvent.objects.get(event_type="guest_practice_saved", user=user)
        self.assertEqual(len(save.metadata["review_missions"]), 2)
        self.assertEqual(save.metadata["entry_mode"], "focus")
        self.post("save")
        self.assertEqual(Attempt.objects.filter(user=user).count(), 6)
        self.assertEqual(UserEvent.objects.filter(event_type="trial_saved").count(), 1)

    def test_stale_bonus_does_not_discard_original_results_or_grade_old_content(self):
        self.complete(wrong=1)
        self.post("followup_start")
        pk = self.client.session["guest_practice"]["followup"]["pk"]
        Mission.objects.filter(pk=pk).update(content_version=2)
        page = self.client.get(self.url)
        self.assertContains(page, "추가 문제가 업데이트")
        self.assertEqual(len(self.client.session["guest_practice"]["answers"]), 5)
        self.assertIsNone(page.context["bonus"])
        self.post("followup_answer", answer="1")
        self.assertNotIn("followup", self.client.session["guest_practice"])

    def test_old_run_cannot_start_or_answer_followup(self):
        self.complete(wrong=1)
        old = self.client.session["guest_practice"]["id"]
        self.post("start", subject="realtor", entry_mode="focus", replace_run=old)
        for action in ("followup_start", "followup_answer"):
            self.assertEqual(self.post(action, run_id=old, answer="1").status_code, 409)

    def test_fallback_when_curated_set_incomplete_and_no_alternative(self):
        Mission.objects.all().delete()
        subject = Subject.objects.get(code="realtor")
        for i in range(5):
            Mission.objects.create(subject=subject, course="Fallback", title="Fallback", prompt="Question",
                external_id=f"fallback-{i}", question_type="choice_one", correct_answer="1",
                answer_schema="1|a\n2|b\n3|c\n4|d\n5|e", explanation="Explanation")
        self.complete(wrong=0)
        page = self.client.get(self.url)
        self.assertIsNone(page.context["guidance"]["alternative"])
        self.assertContains(page, "연결된 추가 문제는 아직 준비 중")
        self.assertEqual(self.client.session["guest_practice"]["entry_mode"], "daily")

    def test_next_day_review_excludes_today_and_requires_saved_target_attempt(self):
        self.complete(wrong=0)
        user = get_user_model().objects.create_user(username="return-learner")
        self.client.force_login(user)
        self.post("save")
        save = UserEvent.objects.get(event_type="guest_practice_saved")
        now = timezone.now()
        UserEvent.objects.filter(pk=save.pk).update(created_at=now-timedelta(days=2))
        attempt = Attempt.objects.get(user=user, mission_id=save.metadata["review_missions"][0])
        Attempt.objects.filter(pk=attempt.pk).update(created_at=now-timedelta(days=1))
        funnel = trial_funnel(timezone.localdate()-timedelta(days=4), timezone.localdate())
        self.assertEqual((funnel["next_day_review"], funnel["eligible_saves"]), (1, 1))

    def test_save_preview_has_exact_wrong_uncertain_and_bonus_counts(self):
        self.complete(wrong=0, unsure=1)
        page = self.client.get(self.url)
        preview = page.context['save_preview']
        self.assertEqual((preview['count'], preview['wrong'], preview['uncertain'], preview['total']), (2, 1, 1, 5))
        self.assertEqual([r['anchor'] for r in preview['rows']], ['review-1', 'review-2'])
        day = page.context['review_day']
        self.assertContains(page, f"{preview['rows'][0]['title']} · {day.month}월 {day.day}일부터")
        self.assertContains(page, '로그인하고 2문제 복습 준비')
        self.post('followup_start')
        self.post('followup_answer', answer='2')
        preview = self.client.get(self.url).context['save_preview']
        self.assertEqual((preview['count'], preview['wrong'], preview['uncertain'], preview['total']), (3, 2, 1, 6))
        self.assertEqual(preview['rows'][-1]['anchor'], 'trial-followup')

    def test_perfect_run_promises_records_and_review_not_fake_weaknesses(self):
        self.complete()
        page = self.client.get(self.url)
        self.assertEqual(page.context['save_preview']['count'], 0)
        self.assertContains(page, '오늘 풀이 5개를 남겨두세요')
        self.assertContains(page, '다음 복습 시점 안내')
        self.assertEqual(page.context['save_preview']['rows'], [])

    def test_precise_conditions_are_withheld_if_reviewed_prompt_changes(self):
        from hashlib import sha256
        from unittest.mock import patch
        from core.services.guest_focus import DETAILS, question_details
        mission = Mission.objects.get(external_id=identity(FOCUS[0][0]))
        with patch.dict(DETAILS, {FOCUS[0][0]: (sha256(mission.prompt.encode()).hexdigest(), '검증한 조건', '검증한 근거')}):
            self.assertEqual(question_details(mission)['condition'], '검증한 조건')
            mission.prompt = '수정된 다른 사례'
            self.assertIsNone(question_details(mission))

    def test_alternative_condition_is_not_revealed_until_submitted(self):
        from hashlib import sha256
        from unittest.mock import patch
        from core.services.guest_focus import DETAILS
        rows = {}
        for short, label in ((FOCUS[0][0], '앞 사례의 조건'), (FOCUS[0][1], '추가 사례의 조건')):
            mission = Mission.objects.get(external_id=identity(short))
            rows[short] = (sha256(mission.prompt.encode()).hexdigest(), label, '근거')
        with patch.dict(DETAILS, rows):
            self.complete(wrong=0)
            self.assertContains(self.client.get(self.url), '앞 사례의 조건')
            self.post('followup_start')
            self.assertNotContains(self.client.get(self.url), '추가 사례의 조건')
            self.post('followup_answer', answer='1')
            page = self.client.get(self.url)
            self.assertContains(page, '새 문제의 판단 조건')
            self.assertContains(page, '추가 사례의 조건')
            self.assertContains(page, '앞 문제는 오답, 새 사례는 정답이에요')

    def test_login_continues_only_explicit_save_intent_and_still_writes_via_post(self):
        self.complete(wrong=0)
        self.post('login')
        state = self.client.session['guest_practice']
        self.assertEqual(state['save_after_login'], state['id'])
        user = get_user_model().objects.create_user(username='save-intent')
        self.client.force_login(user)
        page = self.client.get(self.url)
        self.assertTrue(page.context['auto_save'])
        self.assertContains(page, 'data-auto-save')
        self.assertFalse(Attempt.objects.filter(user=user).exists())
        self.post('save')
        self.assertEqual(Attempt.objects.filter(user=user).count(), 5)
        self.assertNotIn('guest_practice', self.client.session)

    def test_logging_in_without_requesting_save_does_not_auto_save(self):
        self.complete(wrong=0)
        user = get_user_model().objects.create_user(username='no-save-intent')
        self.client.force_login(user)
        page = self.client.get(self.url)
        self.assertFalse(page.context['auto_save'])
        self.assertNotContains(page, 'data-auto-save')
        self.assertFalse(Attempt.objects.filter(user=user).exists())

    def test_preview_next_day_targets_match_real_saved_review_schedule(self):
        from core.services.review_schedule import get_mission_review_states
        self.complete(wrong=0, unsure=1)
        predicted = self.client.get(self.url).context['save_preview']['count']
        user = get_user_model().objects.create_user(username='schedule-preview')
        self.client.force_login(user)
        self.post('save')
        ids = list(Attempt.objects.filter(user=user).values_list('mission_id', flat=True))
        tomorrow = timezone.localdate() + timedelta(days=1)
        states = get_mission_review_states(user, ids, today=tomorrow)
        self.assertEqual(sum(s['is_due'] for s in states.values()), predicted)
        self.assertEqual(predicted, 2)
        later = get_mission_review_states(user, ids, today=tomorrow+timedelta(days=2))
        self.assertEqual(sum(s['is_due'] for s in later.values()), 5)

    def test_optional_confidence_can_be_cleared_and_stays_cleared_when_saved(self):
        self.post('start', subject='realtor', entry_mode='focus')
        self.post('answer', step=0, answer='1')
        response = self.post('confidence', step=0, confidence='guessed')
        self.assertEqual(self.client.session['guest_practice']['answers'][0][1], 'guessed')
        # The non-JavaScript form toggles the same choice off.
        self.post('confidence', step=0, confidence='guessed')
        self.assertEqual(self.client.session['guest_practice']['answers'][0][1], '')
        # AJAX sets an explicit desired state, including an idempotent empty value.
        self.client.post(self.url, {'action': 'confidence', 'run_id': self.client.session['guest_practice']['id'],
            'step': 0, 'confidence': 'unsure'}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        for _ in range(2):
            response = self.client.post(self.url, {'action': 'confidence', 'run_id': self.client.session['guest_practice']['id'],
                'step': 0, 'confidence': ''}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
            self.assertEqual(response.json(), {'saved': True, 'confidence': ''})
        self.post('next', step=0)
        for step in range(1, 5):
            self.post('answer', step=step, answer='1')
            self.post('next', step=step)
        page = self.client.get(self.url)
        self.assertEqual(page.context['uncertain'], 0)
        self.assertEqual(page.context['save_preview']['count'], 0)
        user = get_user_model().objects.create_user(username='cleared-confidence')
        self.client.force_login(user)
        self.post('save')
        self.assertFalse(Attempt.objects.filter(user=user, confidence_level__in=('guessed', 'unsure')).exists())

    def test_clear_confidence_rejects_wrong_answer_and_stale_question_step(self):
        self.post('start', subject='realtor', entry_mode='focus')
        self.post('answer', step=0, answer='2')
        response = self.client.post(self.url, {'action': 'confidence', 'run_id': self.client.session['guest_practice']['id'],
            'step': 0, 'confidence': ''}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 409)
        self.post('next', step=0)
        self.post('answer', step=1, answer='1')
        self.post('confidence', step=1, confidence='unsure')
        response = self.client.post(self.url, {'action': 'confidence', 'run_id': self.client.session['guest_practice']['id'],
            'step': 0, 'confidence': ''}, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(response.status_code, 409)
        self.assertEqual(self.client.session['guest_practice']['answers'][1][1], 'unsure')
