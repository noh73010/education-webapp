import csv
from datetime import timedelta
from pathlib import Path

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Mission, Subject, Attempt, UserEvent
from core.management.commands.import_missions import build_choice_schema
from core.services.concept_catalog import catalog, sync_guided_concepts
from core.services.study_topics import TOPICS
from core.services.trial_cohorts import home_resume_summary, tax_campaign_summary


class FirstVisitSequenceTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        subject, _ = Subject.objects.get_or_create(code='realtor', defaults={'name': '공인중개사'})
        ids = {pk for t in TOPICS.values() for pk in t['ids']}
        ids.update(pk for g in catalog() if g['subject'] == 'realtor' for pk in g['missions'])
        for path in (Path(__file__).resolve().parents[2] / 'generated/realtor').glob('*.csv'):
            for row in csv.DictReader(path.open(encoding='utf-8-sig')):
                if row['문항ID'] in ids:
                    Mission.objects.create(subject=subject, external_id=row['문항ID'], title=row['문제'][:100],
                        prompt=row['문제'], answer_schema=build_choice_schema(row), correct_answer=row['정답'],
                        explanation=row['해설'], course=row['과목'], chapter_code=row['챕터'], question_type='choice_one')
        sync_guided_concepts()

    def post(self, action, **data):
        return self.client.post(reverse('guest_practice'), {'action': action,
            'run_id': self.client.session.get('guest_practice', {}).get('id', ''), **data})

    def start(self, experience='practiced', topic='civil-cancellation'):
        self.post('start', topic=topic, experience=experience, entry_source='naver')

    def answer(self, step=0, wrong=False):
        state = self.client.session['guest_practice']
        mission = Mission.objects.get(pk=state['questions'][step][0])
        answer = next(x for x in '12345' if x != mission.correct_answer) if wrong else mission.correct_answer
        self.post('answer', step=step, answer=answer)

    def complete(self):
        for step in range(5):
            if len(self.client.session['guest_practice']['answers']) <= step:
                self.answer(step, wrong=step == 0)
            self.post('next', step=step)

    def test_first_answer_feedback_and_early_comparison_are_optional_and_exactly_once(self):
        self.start()
        self.assertNotContains(self.client.get(reverse('guest_practice')), 'id="trial-concept"')
        self.answer(wrong=True)
        page = self.client.get(reverse('guest_practice'))
        self.assertIsNotNone(page.context['choice_feedback'])
        self.assertContains(page, '조건을 바꾼 사례 1문제 풀기')
        self.post('followup_start')
        state = self.client.session['guest_practice']
        extra = state['followup']
        self.assertEqual(state['step'], 0)
        self.assertNotIn(extra['pk'], [pk for pk, _ in state['questions']])
        page = self.client.get(reverse('guest_practice'))
        self.assertFalse(page.context['early_bonus']['graded'])
        self.assertNotContains(page, '두 문제의 판단 조건 비교')
        target = Mission.objects.get(pk=extra['pk'])
        self.post('followup_answer', answer=target.correct_answer)
        self.post('followup_answer', answer='0')
        self.assertTrue(self.client.session['guest_practice']['followup']['correct'])
        self.assertContains(self.client.get(reverse('guest_practice')), '두 문제의 판단 조건 비교')
        self.complete()
        page = self.client.get(reverse('guest_practice'))
        self.assertEqual(page.context['bonus']['original'].pk, state['questions'][0][0])
        self.assertNotContains(page, 'value="followup_start"')
        self.assertEqual(UserEvent.objects.filter(event_type='trial_followup_answer').count(), 1)

    def test_skipping_first_comparison_does_not_offer_another_at_the_end(self):
        self.start()
        self.complete()
        page = self.client.get(reverse('guest_practice'))
        self.assertTrue(self.client.session['guest_practice']['comparison_skipped'])
        self.assertNotContains(page, 'value="followup_start"')

    def test_beginner_hints_are_saved_as_assisted_practice(self):
        self.start('beginner')
        self.assertContains(self.client.get(reverse('guest_practice')), 'id="trial-concept"')
        self.answer()
        self.post('followup_start')
        state = self.client.session['guest_practice']
        target = Mission.objects.get(pk=state['followup']['pk'])
        self.post('followup_answer', answer=target.correct_answer)
        self.complete()
        user = get_user_model().objects.create_user('assisted')
        self.client.force_login(user)
        self.post('save')
        attempts = Attempt.objects.filter(user=user)
        self.assertEqual(attempts.count(), 6)
        self.assertFalse(attempts.get(mission_id=state['questions'][0][0]).learning_evidence)
        self.assertFalse(attempts.get(mission=target).learning_evidence)
        self.assertTrue(attempts.get(mission_id=state['questions'][1][0]).learning_evidence)
        self.assertEqual(UserEvent.objects.get(event_type='guest_practice_saved').metadata['experience'], 'beginner')

    def test_save_preview_has_future_day_and_only_public_topic_share_link(self):
        self.start(topic='tax-installments')
        self.complete()
        page = self.client.get(reverse('guest_practice'))
        self.assertEqual(page.context['review_day'], timezone.localdate() + timedelta(days=1))
        self.assertContains(page, '로그인하고 1문제 복습 준비')
        self.assertIn('/study-cards/tax-installments/', page.context['share_url'])
        card = self.client.get(reverse('study_card', args=['tax-installments']))
        self.assertContains(card, '?source=share')
        self.assertNotContains(card, self.client.session['guest_practice']['id'])
        self.assertNotContains(card, '내 답')
        for route in ("study_card", "study_topic"):
            path = reverse(route, args=["tax-installments"])
            page = self.client.get(path, {"source": "share", "answer": "private-answer"})
            self.assertContains(page, f'property="og:url" content="http://testserver{path}"', count=1)
            self.assertContains(page, 'property="og:title"', count=1)
            self.assertNotContains(page, "private-answer")
            # The private resume form needs its run ID, the public preview must not.
            head = page.content.decode().partition("</head>")[0]
            self.assertNotIn(self.client.session["guest_practice"]["id"], head)
            self.assertIn('property="og:description"', head)

    def test_stale_comparison_does_not_save_old_answer(self):
        self.start()
        self.answer()
        self.post('followup_start')
        target = Mission.objects.get(pk=self.client.session['guest_practice']['followup']['pk'])
        target.explanation += ' 내용 업데이트'
        target.save()
        self.post('followup_answer', answer=target.correct_answer)
        self.assertNotIn('followup', self.client.session['guest_practice'])

    def test_new_course_chooser_keeps_level_and_course_selection(self):
        course = Mission.objects.get(external_id=TOPICS['civil-cancellation']['ids'][0]).course
        self.post('start', selection='realtor|' + course, experience='beginner')
        self.assertEqual(self.client.session['guest_practice']['experience'], 'beginner')
        self.assertEqual(self.client.session['guest_practice']['subject'], 'realtor')

    def test_tax_first_save_survives_login_and_continues_trial(self):
        self.start(topic='tax-installments')
        self.answer(wrong=True)
        self.assertContains(self.client.get(reverse('guest_practice')), '복습에 저장')
        response = self.post('save_first')
        self.assertContains(self.client.get(response['Location']), '다시 볼 문제 1개 저장')
        user = get_user_model().objects.create_user('partial-review')
        self.client.force_login(user)
        self.assertTrue(self.client.get(reverse('guest_practice')).context['auto_save_first'])
        self.post('save_first')
        self.post('save_first')
        self.assertEqual(Attempt.objects.filter(user=user).count(), 1)
        self.assertEqual(self.client.session['current_subject_code'], 'realtor')
        self.assert_saved_tax_review(user)
        self.assertEqual(self.client.session['guest_practice']['step'], 0)
        self.complete()
        self.post('save')
        self.assertEqual(Attempt.objects.filter(user=user).count(), 5)
        for stage in ('auth_arrival', 'auth_success', 'auth_return', 'saved'):
            self.assertTrue(UserEvent.objects.filter(event_type='trial_' + stage).exists())

    def assert_saved_tax_review(self, user):
        saved = self.client.get(reverse('guest_practice'))
        self.assertEqual(saved.context['first_saved_day'], timezone.localdate() + timedelta(days=1))
        self.assertContains(saved, '공인중개사 복습 목록 보기')
        review = self.client.get(reverse('study_library'), {'mode': 'review', 'course': saved.context['mission'].course,
                                                          'chapter': saved.context['mission'].chapter_code})
        self.assertEqual(review.context['subject'].code, 'realtor')
        attempt = Attempt.objects.get(user=user)
        self.assertIn(attempt.mission, review.context['study_missions'].object_list)

    def test_saved_question_starts_from_home_on_its_review_day(self):
        self.start(topic='tax-installments')
        self.answer(wrong=True)
        user = get_user_model().objects.create_user('next-day-review')
        self.client.force_login(user)
        self.post('save_first')
        attempt = Attempt.objects.get(user=user)
        home = reverse('realtor_home')
        self.assertNotContains(self.client.get(home), '저장한 1문제 복습 시작')
        Attempt.objects.filter(pk=attempt.pk).update(created_at=timezone.now() - timedelta(days=1))
        self.assertContains(self.client.get(home), '저장한 1문제 복습 시작')
        session = self.client.session
        session['current_subject_code'] = 'logistics'
        session.save()
        self.assertContains(self.client.get(reverse('landing'), {'exam': 'realtor'}), '저장한 1문제 복습 시작')
        self.assertRedirects(self.client.post(reverse('daily_review_start'), {'scope': 'saved-trial', 'subject': 'realtor'}),
                             reverse('mission_detail', args=[attempt.mission_id]), fetch_redirect_response=False)
        self.assertEqual(self.client.session['current_subject_code'], 'realtor')
        self.assertEqual(self.client.session['daily_review_state']['mission_ids'], [attempt.mission_id])
        Mission.objects.filter(pk=attempt.mission_id).update(source_enabled=False)
        self.assertNotContains(self.client.get(home), '저장한 1문제 복습 시작')

    def test_tax_first_save_switches_an_existing_logistics_learner_to_the_saved_subject(self):
        user = get_user_model().objects.create_user('returning-tax-learner')
        self.client.force_login(user)
        session = self.client.session
        session['current_subject_code'] = 'logistics'
        session.save()
        self.start(topic='tax-installments')
        self.answer()
        self.post('confidence', step=0, confidence='unsure')
        self.post('save_first')
        self.assert_saved_tax_review(user)

    def test_tax_campaign_links_confirmed_arrivals_to_starts_once_per_browser_session(self):
        landing = reverse('study_topic', args=['tax-installments'])
        params = {'source': 'naver', 'campaign': 'tax-split'}
        confirm = reverse('confirm_guest_visit')
        today = timezone.localdate()
        other = Client()
        for client in (self.client, other):
            page = client.get(landing, params)
            self.assertContains(page, 'data-campaign="tax-split"')
            for _ in range(2):
                client.post(confirm, {'campaign': 'tax-split'})
        self.start(topic='tax-installments')  # The untagged link does not contribute to the campaign.
        self.assertEqual(tax_campaign_summary(today, today), {'arrivals': 2, 'started': 0, 'start_rate': 0.0})
        for _ in range(2):
            self.post('start', topic='tax-installments', entry_source='naver', campaign='tax-split')
        self.assertEqual(tax_campaign_summary(today, today), {'arrivals': 2, 'started': 1, 'start_rate': 50.0})

        opted_out = Client(headers={'DNT': '1'})
        self.assertNotContains(opted_out.get(landing, params), 'data-campaign="tax-split"')
        opted_out.post(confirm, {'campaign': 'tax-split'})
        self.assertEqual(tax_campaign_summary(today, today)['arrivals'], 2)

    def test_home_and_matching_topic_resume_the_same_question_before_and_after_grading(self):
        self.start(topic='tax-installments')
        run = self.client.session['guest_practice']['id']
        practice = reverse('guest_practice')
        landing = reverse('landing') + '?exam=realtor'
        topic = reverse('study_topic', args=['tax-installments'])
        self.assertContains(self.client.get(landing), '답안 제출 전')
        for _ in range(2):
            self.client.post(reverse('confirm_guest_visit'), {'resume': run})
        self.assertRedirects(self.client.get(practice, {'resume': 'home'}), practice)
        self.answer(wrong=True)
        for url in (landing, topic):
            page = self.client.get(url)
            self.assertContains(page, '풀던 문제 이어하기')
            self.assertContains(page, '채점 완료')
        page = self.client.get(practice, {'resume': 'topic'}, follow=True)
        self.assertTrue(page.context['graded'])
        self.assertEqual(self.client.session['guest_practice']['id'], run)
        today = timezone.localdate()
        self.assertEqual(home_resume_summary(today, today), {'offered': 1, 'returned': 1, 'return_rate': 100.0})

    def test_start_requires_the_current_run_when_replacing_existing_answers(self):
        self.start(topic='tax-installments')
        self.answer(wrong=True)
        run = self.client.session['guest_practice']['id']
        topic = reverse('study_topic', args=['civil-cancellation'])
        self.assertContains(self.client.get(topic), f'name="replace_run" value="{run}"')
        self.assertContains(self.post('start', topic='civil-cancellation'), '이 브라우저에 풀던 문제가 있어요', status_code=409)
        self.assertEqual(self.client.session['guest_practice']['id'], run)
        self.post('start', topic='civil-cancellation', replace_run=run)
        self.assertEqual(self.client.session['guest_practice']['topic'], 'civil-cancellation')
        self.assertNotEqual(self.client.session['guest_practice']['id'], run)

    def test_stale_questions_are_not_offered_for_resume_and_can_restart_the_topic(self):
        self.start(topic='tax-installments')
        mission = Mission.objects.get(pk=self.client.session['guest_practice']['questions'][0][0])
        Mission.objects.filter(pk=mission.pk).update(content_version=mission.content_version + 1)
        self.assertNotContains(self.client.get(reverse('landing')), '풀던 문제 이어하기')
        page = self.client.get(reverse('guest_practice'))
        topic_url = reverse('study_topic', args=['tax-installments'])
        self.assertContains(page, f'<a class="sub-button" href="{topic_url}">같은 주제로 다시 시작</a>', html=True)

    def test_opt_in_concept_on_first_question_preserves_navigation_and_marks_assistance(self):
        self.start(topic='tax-installments')
        response = self.post('show_concept')
        self.assertRedirects(response, reverse('guest_practice') + '#trial-concept')
        self.assertContains(self.client.get(reverse('guest_practice')), 'id="trial-concept"')
        self.answer(wrong=True)
        self.post('save_first')
        signup = self.client.get(reverse('signup'), {'next': reverse('guest_practice')})
        self.assertContains(signup, '다시 볼 문제 1개 저장')
        self.assertContains(signup, '체험으로 돌아가기')
        user = get_user_model().objects.create_user('optional-concept-learner')
        self.client.force_login(user)
        self.post('save_first')
        self.assertFalse(Attempt.objects.get(user=user).learning_evidence)
