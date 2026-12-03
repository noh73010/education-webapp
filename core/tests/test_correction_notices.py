from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse

from core.models import Mission, Subject
from core.services.content_review import content_fingerprint


class CorrectionNoticeTests(TestCase):
    def setUp(self):
        self.subject, _ = Subject.objects.get_or_create(code='realtor', defaults={'name': '공인중개사'})
        self.entries = {}
        self.missions = []
        for number, fields in enumerate([['문제'], ['정답', '해설'], ['해설']], 1):
            mission = Mission.objects.create(subject=self.subject,
                external_id=f'REALTOR-RE01-01-REALTOR-28-1-1-{number:04d}',
                title='수정 문항', prompt=f'{number}번 연습문제', course='부동산학개론',
                answer_schema='1|정답\n2|오답', correct_answer='1', explanation='현재 해설')
            self.missions.append(mission)
            self.entries[mission.external_id] = {'fingerprint': content_fingerprint(mission),
                'history': [{'fields': fields, 'reason': '조건과 해설을 보완했습니다.'}], 'reviewed_on': ''}
        for target in ['core.views.learning_public.evidence_catalog', 'core.services.question_evidence.evidence_catalog']:
            patcher = patch(target, return_value=self.entries)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_public_notices_show_exam_locations_impact_and_links(self):
        response = self.client.get(reverse('content_corrections'))
        self.assertContains(response, '28회 기반 · 1차 · 1번')
        self.assertContains(response, '정답 번호 변경 없음')
        self.assertContains(response, '>정답 변경<')
        self.assertContains(response, '수정 이유 자세히 보기')
        self.assertContains(response, '정확한 수정일이 남아 있지 않아 월 단위')
        for mission in self.missions:
            self.assertNotContains(response, mission.external_id)
            self.assertContains(response, reverse('corrected_question', args=[mission.pk]))

    def test_question_link_logs_in_and_selects_correct_qualification(self):
        url = reverse('corrected_question', args=[self.missions[0].pk])
        self.assertEqual(self.client.get(url).status_code, 302)
        user = get_user_model().objects.create_user('correction-learner')
        self.client.force_login(user)
        session = self.client.session
        session['current_subject_code'] = 'logistics'
        session.save()
        self.assertRedirects(self.client.get(url), reverse('mission_detail', args=[self.missions[0].pk]), fetch_redirect_response=False)
        self.assertEqual(self.client.session['current_subject_code'], 'realtor')

    def test_changed_or_withdrawn_questions_cannot_use_old_notice(self):
        user = get_user_model().objects.create_user('reader')
        self.client.force_login(user)
        mission = self.missions[0]
        mission.prompt = '검수 후 달라진 문항'
        mission.save(update_fields=['prompt'])
        response = self.client.get(reverse('content_corrections'))
        self.assertNotContains(response, reverse('corrected_question', args=[mission.pk]))
        self.assertEqual(self.client.get(reverse('corrected_question', args=[mission.pk])).status_code, 404)
        mission = self.missions[1]
        mission.source_enabled = False
        mission.save(update_fields=['source_enabled'])
        self.assertEqual(self.client.get(reverse('corrected_question', args=[mission.pk])).status_code, 404)

    def test_full_list_is_discoverable_in_content_footer_only(self):
        full_list = reverse('content_corrections')
        for topic in ('civil-cancellation', 'public-law-bcr', 'tax-installments'):
            page = self.client.get(reverse('study_topic', args=[topic]))
            self.assertNotContains(page, f'href="{full_list}"')
        page = self.client.get(reverse('landing'))
        self.assertNotContains(page, f'href="{full_list}"')
        source_page = self.client.get(reverse('content_sources')).content.decode()
        self.assertIn(f'href="{full_list}"', source_page)
        self.assertGreater(source_page.index(f'href="{full_list}"'), source_page.index('<footer'))

    def test_explanation_shows_only_its_own_history(self):
        from django.template.loader import render_to_string
        entry = self.entries[self.missions[0].external_id]
        rendered = render_to_string('core/includes/question_evidence.html', {'evidence': entry})
        self.assertIn('이 문제의 수정 이력', rendered)
        self.assertNotIn(reverse('content_corrections'), rendered)
