from datetime import timedelta
from django.contrib.auth import get_user_model
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core.models import Attempt, Mission, Subject


class ReviewFollowupTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user('calendar-private-user')
        self.other = get_user_model().objects.create_user('other-calendar')
        self.subject, _ = Subject.objects.get_or_create(code='realtor', defaults={'name': '공인중개사'})
        self.mission = Mission.objects.create(subject=self.subject, title='개인 문제', prompt='개인 문제',
            answer_schema='1|정답\n2|오답', correct_answer='1', course='민법 및 민사특별법')
        self.client.force_login(self.user)
        session = self.client.session
        session['current_subject_code'] = 'realtor'
        session.save()

    def complete(self, user=None):
        attempt = Attempt.objects.create(user=user or self.user, mission=self.mission,
            submitted_answer='1', is_correct=True, confidence_level='unsure')
        session = self.client.session
        session['daily_review_state'] = {'subject_id': self.subject.pk, 'mission_ids': [self.mission.pk],
                                         'attempt_ids': [attempt.pk], 'study_mode': 'review'}
        session.save()
        return attempt

    def test_calendar_requires_own_completed_session(self):
        url = reverse('review_calendar')
        self.assertEqual(self.client.get(url).status_code, 404)
        self.complete(self.other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.logout()
        self.assertEqual(self.client.get(url).status_code, 302)

    def test_download_is_valid_private_all_day_event_without_answers(self):
        self.complete()
        response = self.client.get(reverse('review_calendar'))
        self.assertEqual(response.status_code, 200)
        text = response.content.decode()
        tomorrow = timezone.localdate() + timedelta(days=1)
        self.assertIn('DTSTART;VALUE=DATE:' + tomorrow.strftime('%Y%m%d'), text)
        self.assertIn('BEGIN:VEVENT\r\n', text)
        self.assertIn('?subject=realtor', text)
        self.assertIn('text/calendar', response['Content-Type'])
        self.assertIn('no-store', response['Cache-Control'])
        self.assertIn('attachment;', response['Content-Disposition'])
        self.assertNotIn(self.user.username, text)
        self.assertNotIn(self.mission.prompt, text)
        self.assertTrue(all(len(line.encode('utf-8')) <= 75 for line in text.split('\r\n')))
        page = self.client.get(reverse('daily_review_result'))
        self.assertContains(page, reverse('review_calendar'))
        self.assertContains(page, '다음 복습 예정')
        self.assertLess(page.content.decode().index('다음 복습 예정'), page.content.decode().index(self.mission.prompt))

    def test_incomplete_or_only_viewed_session_has_no_calendar(self):
        attempt = self.complete()
        session = self.client.session
        session['daily_review_state']['mission_ids'].append(self.mission.pk + 100)
        session.save()
        self.assertEqual(self.client.get(reverse('review_calendar')).status_code, 404)
        Attempt.objects.filter(pk=attempt.pk).update(grading_valid=False)
        self.assertNotContains(self.client.get(reverse('daily_review_result')), reverse('review_calendar'))
