from datetime import timedelta
from django.test import TestCase
from django.contrib.auth import get_user_model
from django.urls import reverse
from django.utils import timezone
from core.models import Attempt, LearningExposure, Mission, Subject
from core.services.attempts import save_attempt
from core.services.review_schedule import get_mission_review_states
from core.services.efficient_learning import suppressed_ids, alternatives
from core.services.exam_modes import select_questions


class EfficientLearningTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username='efficient', password='pw')
        self.subject, _ = Subject.objects.get_or_create(code='logistics', defaults={'name':'물류관리사'})
        self.missions = [Mission.objects.create(subject=self.subject, external_id=f'eff-{i}', title=f'Q{i}', prompt=f'문제 {i}', course='물류관리론', chapter_code='LM01', chapter_name='기본', question_type='choice_one', correct_answer='1', answer_schema='1|정답\n2|오답', explanation='정답 해설') for i in range(12)]
        self.client.force_login(self.user)
        session = self.client.session
        session['current_subject_code']='logistics'
        session.save()

    def attempts(self, mission, *, evidence=True, confidence=''):
        for days in (8,4,0):
            a = Attempt.objects.create(user=self.user, mission=mission, is_correct=True, learning_evidence=evidence, confidence_level=confidence)
            Attempt.objects.filter(pk=a.pk).update(created_at=timezone.now()-timedelta(days=days))

    def test_study_library_has_one_primary_start_and_collapses_secondary_modes(self):
        response = self.client.get(reverse('study_library'))

        self.assertContains(response, 'class="main-button study-library-primary"')
        self.assertContains(response, 'href="?mode=new&amp;start=1&amp;course=&amp;scope=&amp;chapter="')
        self.assertContains(response, '복습·지난 문제 다시 보기')
        self.assertContains(response, '오답과 헷갈린 문제 복습')
        self.assertContains(response, '풀었던 문제와 해설 다시 보기')
        self.assertContains(response, '단원별 문제 고르기')
        self.assertContains(response, '이 단원 새 문제 풀기')
        self.assertContains(response, '오답·헷갈림 복습')

    def test_passive_view_and_known_do_not_inflate_scores(self):
        mission=self.missions[0]
        response=self.client.post(reverse('learning_signal', args=[mission.pk]), {'action':'view'}, follow=True)
        self.assertContains(response, '해설 열람')
        self.assertContains(response, 'class="learning-explanation-page"')
        self.assertContains(response, 'class="learning-explanation-choices"')
        self.assertContains(response, '같은 개념의 다른 문제')
        self.assertContains(response, '이 내용은 이미 알고 있어요')
        self.assertFalse(Attempt.objects.exists())
        self.client.post(reverse('learning_signal',args=[mission.pk]), {'action':'known'})
        self.assertIn(mission.pk, suppressed_ids(self.user))
        self.assertNotIn(mission.pk,get_mission_review_states(self.user,[mission.pk]))
        new=self.client.get(reverse('study_library')+'?mode=new')
        self.assertNotIn(mission,new.context['study_missions'])

    def test_spaced_new_evidence_can_master_without_confidence_but_old_records_cannot(self):
        self.attempts(self.missions[0])
        self.attempts(self.missions[1], evidence=False)
        self.attempts(self.missions[2], confidence='guessed')
        states=get_mission_review_states(self.user,[m.pk for m in self.missions[:3]])
        self.assertEqual(states[self.missions[0].pk]['status'],'mastered')
        self.assertEqual(states[self.missions[1].pk]['status'],'confirm')
        self.assertEqual(states[self.missions[2].pk]['status'],'uncertain')
        self.assertIn(self.missions[0].pk,suppressed_ids(self.user))

    def test_one_click_submission_is_idempotent_and_confidence_is_optional(self):
        m=self.missions[0]
        url=reverse('mission_detail',args=[m.pk])
        page=self.client.get(url)
        token=page.context['work'].pk
        data={'submitted_answer':'1','work_token':str(token)}
        response=self.client.post(url,data)
        self.client.post(url,data)
        self.assertEqual(Attempt.objects.count(),1)
        a=Attempt.objects.get()
        self.assertTrue(a.learning_evidence)
        self.assertEqual(a.confidence_level,'')
        self.client.post(reverse('learning_signal',args=[m.pk]),{'action':'confidence','attempt':a.pk,'confidence':'unsure'})
        a.refresh_from_db()
        self.assertEqual(a.confidence_level,'unsure')

    def test_alternatives_need_explicit_concept_link(self):
        self.assertEqual(alternatives(self.user,self.missions[0]),[])
        from core.models import ConceptUnit
        unit = ConceptUnit.objects.create(subject=self.subject, title='검수 개념', comparison='개념 비교', reviewed_on=timezone.localdate())
        for m in self.missions[:2]:
            m.concept_unit=unit;m.save()
        self.assertEqual(alternatives(self.user,self.missions[0]),[self.missions[1]])

    def test_exam_practice_excludes_seen_but_assessment_can_include_them(self):
        m=self.missions[0]
        save_attempt(user=self.user,mission=m,is_correct=True)
        LearningExposure.objects.create(user=self.user,mission=self.missions[1])
        picked=select_questions(self.user,self.subject,10,purpose='practice')
        self.assertNotIn(m,picked)
        self.assertNotIn(self.missions[1],picked)
        self.assertEqual(len(select_questions(self.user,self.subject,12,purpose='assessment')),12)
        with self.assertRaises(ValueError):select_questions(self.user,self.subject,12,purpose='practice')

    def test_confidence_cannot_modify_someone_elses_attempt(self):
        other=get_user_model().objects.create_user(username='other')
        a=Attempt.objects.create(user=other,mission=self.missions[0],is_correct=True)
        response=self.client.post(reverse('learning_signal',args=[self.missions[0].pk]),{'action':'confidence','attempt':a.pk,'confidence':'certain'})
        self.assertEqual(response.status_code,404)

    def test_recommendations_mix_due_review_and_new_without_immediate_correct_repeat(self):
        from core.services.mission_cards import with_user_learning_state
        from core.services.recommendations import get_recommended_missions
        wrong=save_attempt(user=self.user,mission=self.missions[0],is_correct=False)
        Attempt.objects.filter(pk=wrong.pk).update(created_at=timezone.now()-timedelta(days=2))
        save_attempt(user=self.user,mission=self.missions[1],is_correct=True)
        qs=with_user_learning_state(Mission.objects.filter(subject=self.subject),self.user)
        selected,_=get_recommended_missions(self.user,qs,subject=self.subject)
        self.assertEqual(selected[0].pk,self.missions[0].pk)
        self.assertNotIn(self.missions[1],selected)
        self.assertEqual(len(selected),5)

    def test_problem_set_modes_keep_new_and_review_sessions_separate(self):
        from core.models import ProblemSet, ProblemSetItem, ProblemSetSession
        ps=ProblemSet.objects.create(title='Efficient set', skill_group='LM01', level=1, set_type='training')
        for i,m in enumerate(self.missions[:3],1):
            ProblemSetItem.objects.create(problem_set=ps,mission=m,order_no=i)
        save_attempt(user=self.user,mission=self.missions[0],is_correct=False)
        save_attempt(user=self.user,mission=self.missions[1],is_correct=True)
        url=reverse('problem_set_start',args=[ps.pk])
        self.client.get(url+'?mode=new')
        new=ProblemSetSession.objects.get(learning_mode='new')
        self.assertEqual(list(new.items.values_list('mission_id',flat=True)),[self.missions[2].pk])
        self.client.get(url+'?mode=review')
        review=ProblemSetSession.objects.get(learning_mode='review')
        self.assertEqual(list(review.items.values_list('mission_id',flat=True)),[self.missions[0].pk])
        self.assertNotEqual(new.pk,review.pk)

    def test_answer_seen_today_is_not_independent_mastery_evidence(self):
        LearningExposure.objects.create(user=self.user,mission=self.missions[0])
        a=save_attempt(user=self.user,mission=self.missions[0],is_correct=True)
        self.assertFalse(a.learning_evidence)

    def test_wrong_answer_shows_only_optional_reason_not_confidence_form(self):
        from core.models import WrongReason
        WrongReason.objects.get_or_create(name='개념을 몰랐음')
        mission=self.missions[0]
        url=reverse('mission_detail',args=[mission.pk])
        work=self.client.get(url).context['work']
        response=self.client.post(url,{'submitted_answer':'2','work_token':str(work.pk)},follow=True)
        self.assertContains(response,'어디서 헷갈렸나요?')
        self.assertContains(response,'오답으로 자동 기록했어요.')
        self.assertNotContains(response,'class="card confidence-result')
        self.assertNotContains(response,'name="confidence"')

    def test_next_problem_opens_question_directly_and_skips_known_questions(self):
        current=self.missions[0]
        save_attempt(user=self.user,mission=current,is_correct=True)
        LearningExposure.objects.create(user=self.user,mission=self.missions[1])
        response=self.client.get(reverse('next_learning_mission',args=[current.pk]))
        self.assertRedirects(response,reverse('mission_detail',args=[self.missions[2].pk]),fetch_redirect_response=False)

    def test_library_hides_question_inventory_and_total_pages(self):
        response=self.client.get(reverse('study_library')+'?mode=new')
        self.assertNotContains(response,'남은 새 문제')
        self.assertNotContains(response,'12개')
        self.assertNotContains(response,'미풀이 12')
        self.assertNotContains(response,'최대 30문제')
        self.assertRedirects(self.client.get(reverse('study_library')+'?mode=new&start=1'),reverse('mission_detail',args=[self.missions[0].pk]),fetch_redirect_response=False)

    def test_no_new_question_offers_pause_instead_of_known_question(self):
        for m in self.missions:
            save_attempt(user=self.user,mission=m,is_correct=True)
        response=self.client.get(reverse('next_learning_mission',args=[self.missions[0].pk]))
        self.assertContains(response,'정리해 볼까요')
        self.assertNotContains(response,'12개')

    def test_confidence_receipt_reflects_persisted_selection_and_can_change(self):
        a=save_attempt(user=self.user,mission=self.missions[0],is_correct=True)
        url=reverse('learning_signal',args=[a.mission_id])
        for value,label in [('unsure','헷갈렸어요'),('guessed','찍었어요')]:
            response=self.client.post(url,{'action':'confidence','attempt':a.pk,'confidence':value},follow=True)
            a.refresh_from_db()
            self.assertEqual(a.confidence_level,value)
            self.assertContains(response, 'role="status"')
            self.assertEqual(response.wsgi_request.path, reverse('mission_detail',args=[self.missions[1].pk]))
            self.assertContains(response,f'‘{label}’로 저장됐어요.')
            self.assertContains(self.client.get(reverse('mission_detail',args=[a.mission_id])+f'?attempt={a.pk}'),f'value="{value}" aria-pressed="true"')

    def test_latest_reasons_replace_previous_selection_and_previous_attempt(self):
        from core.models import WrongReason, AttemptWrongReason
        from core.views.stats import latest_reason_rows
        r1=WrongReason.objects.create(name='첫 번째 원인')
        r2=WrongReason.objects.create(name='두 번째 원인')
        m=self.missions[0]
        old=save_attempt(user=self.user,mission=m,is_correct=False)
        AttemptWrongReason.objects.create(attempt=old,wrong_reason=r1)
        latest=save_attempt(user=self.user,mission=m,is_correct=False)
        url=reverse('mission_detail',args=[m.pk])
        for reason in [r1,r2]:
            self.client.post(url,{'reason_attempt':latest.pk,'wrong_reason_ids':[reason.pk]})
        self.assertEqual(list(AttemptWrongReason.objects.filter(attempt=latest).values_list('wrong_reason_id',flat=True)),[r2.pk])
        rows=latest_reason_rows(self.user,self.subject)
        self.assertEqual(list(rows.values_list('attempt_id','wrong_reason_id')),[(latest.pk,r2.pk)])
        save_attempt(user=self.user,mission=m,is_correct=True)
        self.assertFalse(latest_reason_rows(self.user,self.subject).exists())

    def test_wrong_reason_success_is_announced_on_next_question(self):
        from core.models import WrongReason, AttemptWrongReason
        reason=WrongReason.objects.create(name='저장 확인 원인')
        m=self.missions[0]
        attempt=save_attempt(user=self.user,mission=m,is_correct=False)
        next_url=reverse('mission_detail',args=[self.missions[1].pk])
        response=self.client.post(reverse('mission_detail',args=[m.pk]),
            {'reason_attempt':attempt.pk,'wrong_reason_ids':[reason.pk],'next_url':next_url},follow=True)
        self.assertEqual(response.wsgi_request.path,next_url)
        self.assertContains(response,'오답 원인이 저장됐어요.')
        self.assertContains(response,'role="status"')
        self.assertTrue(AttemptWrongReason.objects.filter(attempt=attempt,wrong_reason=reason).exists())

    def test_manual_review_stays_in_review_queue_until_result(self):
        for m in self.missions[:2]:save_attempt(user=self.user,mission=m,is_correct=False)
        response=self.client.get(reverse('study_library')+'?mode=review&start=1')
        self.assertEqual(self.client.session['review_mission_ids'],[m.pk for m in self.missions[:2]])
        first=self.client.get(response.url)
        receipt=self.client.post(response.url,{'work_token':str(first.context['work'].pk),'submitted_answer':'1'})
        result=self.client.get(receipt.url)
        self.assertEqual(result.context['continue_url'],reverse('mission_detail',args=[self.missions[1].pk]))
        last=self.client.get(result.context['continue_url'])
        end=self.client.post(reverse('mission_detail',args=[self.missions[1].pk]),{'work_token':str(last.context['work'].pk),'submitted_answer':'2'})
        self.assertEqual(self.client.get(end.url).context['continue_url'],reverse('daily_review_result'))
        self.assertEqual(len(self.client.get(reverse('daily_review_result')).context['review_attempts']),2)

    def test_reveal_skips_within_queue_without_fabricating_a_score(self):
        self.client.get(reverse('study_library')+'?mode=new&start=1')
        before=Attempt.objects.count()
        response=self.client.post(reverse('learning_signal',args=[self.missions[0].pk]),{'action':'view'},follow=True)
        self.assertEqual(response.context['explanation_next'],reverse('mission_detail',args=[self.missions[1].pk]))
        self.assertEqual(Attempt.objects.count(),before)
        self.assertEqual(self.client.session['review_current_index'],1)
        self.client.post(reverse('learning_signal',args=[self.missions[0].pk]),{'action':'view'})
        self.assertEqual(self.client.session['review_current_index'],1)

    def test_unspecified_confidence_does_not_claim_the_learner_was_uncertain(self):
        from core.services.learning_experience import progress_evidence, summarize_attempt_evidence
        a=save_attempt(user=self.user,mission=self.missions[0],is_correct=True)
        self.assertNotIn('확신이 부족',progress_evidence(self.user,a)['message'])
        self.assertEqual(summarize_attempt_evidence([a])['status'],'correct')

    def test_new_wrong_answer_cancels_self_reported_known_period(self):
        exposure=LearningExposure.objects.create(user=self.user,mission=self.missions[0],known_until=timezone.now()+timedelta(days=7))
        save_attempt(user=self.user,mission=self.missions[0],is_correct=False)
        exposure.refresh_from_db();self.assertIsNone(exposure.known_until)

    def test_same_timestamp_uses_newest_attempt_as_current_state(self):
        first=save_attempt(user=self.user,mission=self.missions[0],is_correct=True,confidence_level='certain')
        last=save_attempt(user=self.user,mission=self.missions[0],is_correct=False)
        Attempt.objects.filter(pk__in=[first.pk,last.pk]).update(created_at=timezone.now())
        self.assertEqual(get_mission_review_states(self.user,[last.mission_id])[last.mission_id]['status'],'wrong')

    def test_stale_confidence_form_cannot_rewrite_old_learning_history(self):
        old=save_attempt(user=self.user,mission=self.missions[0],is_correct=True)
        latest=save_attempt(user=self.user,mission=self.missions[0],is_correct=False)
        response=self.client.post(reverse('learning_signal',args=[old.mission_id]),{'action':'confidence','attempt':old.pk,'confidence':'certain'})
        self.assertEqual(response.url,reverse('mission_detail',args=[old.mission_id])+f'?attempt={latest.pk}')
        old.refresh_from_db();self.assertEqual(old.confidence_level,'')

    def test_manual_review_includes_due_correct_but_skips_fresh_mastery(self):
        due = Attempt.objects.create(user=self.user, mission=self.missions[0], is_correct=True)
        Attempt.objects.filter(pk=due.pk).update(created_at=timezone.now()-timedelta(days=4))
        save_attempt(user=self.user, mission=self.missions[1], is_correct=True)
        self.attempts(self.missions[2])
        response = self.client.get(reverse('study_library')+'?mode=review')
        self.assertEqual([m.pk for m in response.context['study_missions']], [self.missions[0].pk])
        self.client.get(reverse('study_library')+'?mode=review&start=1')
        self.assertEqual(self.client.session['review_mission_ids'], [self.missions[0].pk])

    def test_library_action_links_preserve_selected_course_and_chapter(self):
        from html import unescape
        from urllib.parse import parse_qs, urlparse
        import re
        response = self.client.get(reverse('study_library'), {'mode':'history', 'course':'물류관리론', 'scope':'chapter', 'chapter':'LM01'})
        links = re.findall(r'href="([^"]+)"', response.content.decode())
        actions = [parse_qs(urlparse(unescape(link)).query) for link in links if '?mode=' in link]
        for mode in ('new', 'review', 'history'):
            query = next(q for q in actions if q.get('mode') == [mode])
            self.assertEqual(query['course'], ['물류관리론'])
            self.assertEqual(query['chapter'], ['LM01'])
            self.assertEqual(query['scope'], ['chapter'])
