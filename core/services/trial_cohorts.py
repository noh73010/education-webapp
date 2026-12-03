"""Count stages for the same runs, grouped by the date each run started."""
from collections import defaultdict
from datetime import timedelta

from django.utils import timezone
from core.models import Attempt, UserEvent
from core.services.study_topics import TOPICS

STAGES = ('start', 'first_answer', 'complete', 'followup_answer', 'save_click', 'auth_arrival', 'auth_success', 'auth_return', 'saved')


def trial_cohorts(start, end):
    starts = UserEvent.objects.filter(event_type='trial_start', created_at__date__range=(start, end)).order_by('created_at', 'pk')
    runs = {}
    for event in starts.iterator():
        run = event.metadata.get('run')
        if isinstance(run, str) and run and run not in runs:
            runs[run] = {'start': event.created_at, 'topic': event.metadata.get('topic', 'general'), 'source': event.metadata.get('entry_source', 'unknown'), 'experience': event.metadata.get('experience', 'legacy'), 'stages': {'start'}}
    for event in UserEvent.objects.filter(event_type__in=['trial_' + stage for stage in STAGES],
                                         metadata__run__in=list(runs)).order_by('created_at'):
        run = runs[event.metadata['run']]
        if event.created_at >= run['start']:
            run['stages'].add(event.event_type.removeprefix('trial_'))
    saves = UserEvent.objects.filter(event_type__in=('guest_practice_saved', 'guest_first_saved'), metadata__run__in=list(runs), user__isnull=False).order_by('created_at', 'pk')
    saved_runs = set()
    for save in saves:
        run_id = save.metadata['run']
        if run_id in saved_runs or save.created_at < runs[run_id]['start']:
            continue
        saved_runs.add(run_id)
        run = runs[run_id]
        run['stages'].add('saved')
        day = timezone.localtime(save.created_at).date() + timedelta(days=1)
        ids = save.metadata.get('review_missions', [])
        if not ids or day >= timezone.localdate():
            continue
        run['eligible'] = True
        run['reviewed'] = Attempt.objects.valid_for_learning().filter(user_id=save.user_id, mission_id__in=ids,
            created_at__date=day).exclude(submitted_answer='').exists()
    topics = defaultdict(list)
    for run in runs.values():
        topics[(run['topic'], run['source'], run['experience'])].append(run)
    rows = []
    for (code, source, experience), members in sorted(topics.items()):
        counts = [sum(stage in run['stages'] for run in members) for stage in STAGES]
        rows.append({'label': TOPICS.get(code, {}).get('title', '일반 체험·기존 기록'), 'source': {'home': '홈', 'topic': '주제 페이지', 'naver': '네이버 표시 링크', 'share': '공유 표시 링크', 'direct': '직접 시작'}.get(source, '이전 기록·미분류'), 'experience': {'beginner': '개념 먼저', 'practiced': '바로 풀이'}.get(experience, '기존 체험'), 'counts': counts,
                     'save_rate': round(counts[-1] / len(members) * 100, 1),
                     'eligible': sum(run.get('eligible', False) for run in members),
                     'reviewed': sum(run.get('reviewed', False) for run in members)})
    return {'rows': rows, 'total': len(runs)}
