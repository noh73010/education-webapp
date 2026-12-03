"""Optional next-review tools available after an authenticated study session."""
from datetime import timedelta
import hashlib

from django.utils import timezone
from core.models import Attempt
from core.services.review_schedule import get_mission_review_states


def completed_review(request, subject):
    state = request.session.get('daily_review_state', {})
    if state.get('subject_id') != subject.pk:
        return [], {}, False
    attempts = list(Attempt.objects.valid_for_learning().filter(
        pk__in=state.get('attempt_ids', []), user=request.user, mission__subject=subject,
    ).select_related('mission'))
    count = len(state.get('mission_ids', []))
    complete = bool(count and len(attempts) + len(state.get('viewed_ids', [])) >= count)
    return attempts, state, complete


def next_review_day(user, subject):
    ids = Attempt.objects.valid_for_learning().filter(
        user=user, mission__subject=subject, mission__source_enabled=True,
        mission__is_usable_for_set=True,
    ).values_list('mission_id', flat=True).distinct()
    states = get_mission_review_states(user, ids)
    if not states:
        return None
    tomorrow = timezone.localdate() + timedelta(days=1)
    return max(tomorrow, min(state['due_date'] for state in states.values()))


def calendar_text(user_id, subject, day, url):
    def escape(value):
        return str(value).replace('\\', '\\\\').replace('\n', '\\n').replace('\r', '').replace(';', '\\;').replace(',', '\\,')

    def fold(line):
        parts, current = [], ''
        for character in line:
            if len((current + character).encode('utf-8')) > 74:
                parts.append(current)
                current = ' '
            current += character
        return '\r\n'.join(parts + [current])

    uid = hashlib.sha256(f'{user_id}:{subject.pk}:{day.isoformat()}'.encode()).hexdigest()
    lines = [
        'BEGIN:VCALENDAR', 'VERSION:2.0', 'PRODID:-//Passstep//Study Review//KO',
        'CALSCALE:GREGORIAN', 'BEGIN:VEVENT', f'UID:{uid}@passstep.onrender.com',
        'DTSTAMP:' + timezone.now().strftime('%Y%m%dT%H%M%SZ'),
        'DTSTART;VALUE=DATE:' + day.strftime('%Y%m%d'),
        'DTEND;VALUE=DATE:' + (day + timedelta(days=1)).strftime('%Y%m%d'),
        'SUMMARY:' + escape('합격한걸음 · ' + subject.name + ' 복습'),
        'DESCRIPTION:' + escape('내 공부 계획에서 복습할 문제와 추천 이유를 확인하세요.\n' + url),
        'URL:' + escape(url), 'END:VEVENT', 'END:VCALENDAR',
    ]
    return '\r\n'.join(fold(line) for line in lines) + '\r\n'
