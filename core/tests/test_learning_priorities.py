import csv
import hashlib
import tempfile
from types import SimpleNamespace
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Mission, Subject, UserEvent, Attempt
from core.management.commands.import_missions import build_choice_schema
from core.services.question_evidence import question_evidence, evidence_catalog
from core.services.study_topics import TOPICS
from core.services.concept_catalog import catalog, inspected_group, sync_guided_concepts
from core.services.learning_experience import progress_evidence
from core.services.trial_cohorts import trial_cohorts


class LearningPriorityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        root = Path(__file__).resolve().parents[2]
        ids = set(pk for topic in TOPICS.values() for pk in topic['ids'])
        ids.update(pk for group in catalog() if group['subject'] == 'realtor' for pk in group['missions'])
        subject, _ = Subject.objects.get_or_create(code='realtor', defaults={'name': '공인중개사'})
        for path in (root / 'generated/realtor').glob('*.csv'):
            for row in csv.DictReader(path.open(encoding='utf-8-sig')):
                if row['문항ID'] in ids:
                    Mission.objects.create(subject=subject, external_id=row['문항ID'],
                        title=row['문제'][:100], prompt=row['문제'], answer_schema=build_choice_schema(row),
                        correct_answer=row['정답'], explanation=row['해설'], course=row['과목'],
                        chapter_code=row['챕터'], question_type='choice_one')
        sync_guided_concepts()

    def test_audit_notes_disappear_when_any_graded_content_changes(self):
        mission = Mission.objects.get(external_id=TOPICS['civil-cancellation']['ids'][0])
        self.assertEqual(len(question_evidence(mission)['choices']), 5)
        for field in ('prompt', 'answer_schema', 'correct_answer', 'explanation'):
            before = getattr(mission, field)
            setattr(mission, field, before + 'changed')
            self.assertIsNone(question_evidence(mission))
            self.assertIsNone(inspected_group(mission))
            setattr(mission, field, before)

    def test_changed_figure_hides_old_notes(self):
        mission = Mission.objects.get(external_id=TOPICS['civil-cancellation']['ids'][0])
        entry = dict(question_evidence(mission))
        entry['image'] = {'path': 'images/questions/test.png', 'sha256': hashlib.sha256(b'old').hexdigest()}
        proxy = SimpleNamespace(external_id=mission.external_id, prompt=mission.prompt,
            answer_schema=mission.answer_schema, correct_answer=mission.correct_answer,
            explanation=mission.explanation, question_image=SimpleNamespace(static_path=entry['image']['path']))
        with tempfile.NamedTemporaryFile() as image:
            image.write(b'new')
            image.flush()
            with patch('core.services.question_evidence.evidence_catalog', return_value={mission.external_id: entry}), patch('core.services.question_evidence.finders.find', return_value=image.name):
                self.assertIsNone(question_evidence(proxy))

    def test_topics_start_with_the_promised_anchor_and_no_answer_leak(self):
        for code, topic in TOPICS.items():
            self.client.cookies.clear()
            response = self.client.get(reverse('study_topic', args=[code]), {'source': 'naver'})
            self.assertContains(response, f'{topic["short_title"]} 5문제 풀기')
            self.assertNotContains(response, '보기별 판단 근거')
            self.client.post(reverse('guest_practice'), {'action': 'start', 'topic': code, 'entry_source': 'naver'})
            state = self.client.session['guest_practice']
            self.assertEqual(state['topic'], code)
            first = Mission.objects.get(pk=state['questions'][0][0])
            self.assertEqual(first.external_id, topic['ids'][0])
            for index, (pk, _) in enumerate(state['questions']):
                mission = Mission.objects.get(pk=pk)
                answer = next(key for key in '12345' if key != mission.correct_answer) if index == 0 else mission.correct_answer
                self.client.post(reverse('guest_practice'), {'action': 'answer', 'run_id': state['id'], 'step': index, 'answer': answer})
                graded = self.client.get(reverse('guest_practice'))
                self.assertContains(graded, '보기별 판단 근거')
                self.client.post(reverse('guest_practice'), {'action': 'next', 'run_id': state['id'], 'step': index})
            response = self.client.get(reverse('guest_practice'))
            alternative = response.context['guidance']['alternative']
            self.assertTrue(response.context['guidance']['same_concept'])
            self.assertIsNotNone(alternative)
            self.assertNotIn(alternative.pk, [pk for pk, _ in state['questions']])
            self.assertEqual(inspected_group(first), inspected_group(alternative))

    def test_delayed_new_case_counts_for_uncertain_correct_and_not_seen_case(self):
        user = get_user_model().objects.create_user('transfer')
        group = next(g for g in catalog() if g['title'] == '재산세와 종합부동산세의 분납 구분')
        missions = list(Mission.objects.filter(external_id__in=group['missions']).order_by('pk'))
        old = Attempt.objects.create(user=user, mission=missions[0], is_correct=True, confidence_level='unsure', learning_evidence=True)
        Attempt.objects.filter(pk=old.pk).update(created_at=timezone.now() - timedelta(days=4))
        new = Attempt.objects.create(user=user, mission=missions[1], is_correct=True, confidence_level='certain', learning_evidence=True)
        self.assertEqual(progress_evidence(user, new)['label'], '다른 문제에서도 확인했어요')
        duplicate = Attempt.objects.create(user=user, mission=missions[1], is_correct=True, learning_evidence=True)
        self.assertNotEqual(progress_evidence(user, duplicate)['label'], '다른 문제에서도 확인했어요')

    def test_cohort_joins_cross_date_stages_and_ignores_orphans_and_duplicates(self):
        today = timezone.localdate()
        start = UserEvent.objects.create(event_type='trial_start', metadata={'run': 'a', 'topic': 'tax-installments', 'entry_source': 'naver'})
        UserEvent.objects.filter(pk=start.pk).update(created_at=timezone.now() - timedelta(days=2))
        for _ in range(2):
            UserEvent.objects.create(event_type='trial_complete', metadata={'run': 'a'})
        UserEvent.objects.create(event_type='trial_saved', metadata={'run': 'orphan'})
        result = trial_cohorts(today - timedelta(days=2), today - timedelta(days=1))
        self.assertEqual(result['total'], 1)
        self.assertEqual(result['rows'][0]['counts'], [1, 0, 1, 0, 0, 0, 0, 0, 0])
        self.assertEqual(result['rows'][0]['source'], '네이버 표시 링크')

    def test_current_notes_exist_for_every_catalogued_csv_row(self):
        self.assertEqual(len(evidence_catalog()), 1800)
        for mission in Mission.objects.all():
            self.assertIsNotNone(question_evidence(mission), mission.external_id)
        self.assertContains(self.client.get(reverse('content_corrections')), '공개 정오표')
