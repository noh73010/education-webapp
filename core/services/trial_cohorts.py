"""Count stages for the same runs, grouped by the date each run started."""
from collections import Counter, defaultdict
from datetime import timedelta

from django.utils import timezone
from core.models import Attempt, UserEvent
from core.services.study_topics import TOPICS
from core.services.tax_clinic import TOPIC as TAX_CLINIC_TOPIC
from core.services.trial_analytics import SOCIAL_PROVIDERS, SOCIAL_STAGES, TAX_CAMPAIGN, UTM_CHANNELS, UTM_CAMPAIGNS, UTM_CONTENTS
from core.services.visit_stats import external_activity

STAGES = ('start', 'first_answer', 'complete', 'followup_answer', 'save_click', 'auth_arrival', 'auth_success', 'auth_return', 'saved')


def trial_cohorts(start, end):
    starts = UserEvent.objects.filter(event_type='trial_start', created_at__date__range=(start, end)).order_by('created_at', 'pk')
    runs = {}
    for event in starts.iterator():
        run = event.metadata.get('run')
        if isinstance(run, str) and run and run not in runs:
            runs[run] = {'start': event.created_at, 'topic': event.metadata.get('topic', 'general'), 'source': event.metadata.get('entry_source', 'unknown'), 'experience': event.metadata.get('experience', 'legacy'), 'stages': {'start'}}
            runs[run]['promotion'] = event.metadata.get('promotion') or {}
            runs[run]['blog'] = event.metadata.get('blog')
            if isinstance(runs[run]['blog'], str) and runs[run]['blog']:
                runs[run]['source'] = 'blog-link'
            if runs[run]['topic'] == 'tax-installments' and event.metadata.get('campaign_arrival'):
                runs[run]['source'] = 'naver-tax-split'
    provider_runs = defaultdict(set)
    for event in UserEvent.objects.filter(event_type__in=['trial_' + stage for stage in STAGES + SOCIAL_STAGES + ("clinic_review", "clinic_transfer")],
                                         metadata__run__in=list(runs)).order_by('created_at', 'pk'):
        run = runs[event.metadata['run']]
        if event.created_at >= run['start']:
            stage = event.event_type.removeprefix('trial_')
            provider = event.metadata.get('provider')
            if stage in SOCIAL_STAGES and provider in SOCIAL_PROVIDERS:
                provider_runs[(provider, stage)].add(event.metadata['run'])
            else:
                run['stages'].add(stage)
                if run['topic'] == TAX_CLINIC_TOPIC:
                    day = timezone.localtime(event.created_at).date()
                    if stage == 'saved':
                        run.setdefault('clinic_saved_day', day)
                    elif stage == 'clinic_review' and 'clinic_saved_day' in run:
                        if day == run['clinic_saved_day'] + timedelta(days=1):
                            run['stages'].add('clinic_next_day_review')
    saves = external_activity(UserEvent.objects.filter(event_type__in=('guest_practice_saved', 'guest_first_saved'), metadata__run__in=list(runs), user__isnull=False)).order_by('created_at', 'pk')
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
        rows.append({'label': ('세법 분납 조건 비교 3문제' if code == TAX_CLINIC_TOPIC else TOPICS.get(code, {}).get('title', '일반 체험·기존 기록')), 'source': {'home': '홈', 'topic': '주제 페이지', 'naver': '네이버 표시 링크', 'naver-tax-split': '네이버 세법 분납 전용 링크', 'share': '공유 표시 링크', 'direct': '직접 시작', 'blog-link': '블로그·예제 표시 링크', 'concept': '개념 수업에서 이어 풀기'}.get(source, '이전 기록·미분류'), 'experience': {'beginner': '개념 먼저', 'practiced': '바로 풀이'}.get(experience, '기존 체험'), 'counts': counts,
                     'save_rate': round(counts[-1] / len(members) * 100, 1),
                     'eligible': sum(run.get('eligible', False) for run in members),
                     'reviewed': sum(run.get('reviewed', False) for run in members)})
    social_rows = [(label, [len(provider_runs[(provider, stage)]) for stage in SOCIAL_STAGES])
                   for provider, label in SOCIAL_PROVIDERS.items()]
    channels = dict(UTM_CHANNELS.values())
    promotion_groups = defaultdict(list)
    for run in runs.values():
        attrs = run['promotion']
        channel, campaign = attrs.get('channel'), attrs.get('campaign')
        content = attrs.get('content', '')
        if channel in channels and campaign in UTM_CAMPAIGNS and (not content or content in UTM_CONTENTS):
            promotion_groups[(channel, campaign, content)].append(run)
    promotion_rows = [(channels[channel], campaign, content or '기본',
                       [sum(stage in run['stages'] for run in members)
                        for stage in ('start', 'first_answer', 'complete')])
                      for (channel, campaign, content), members in sorted(promotion_groups.items())]
    blog_groups = defaultdict(list)
    for run in runs.values():
        if isinstance(run['blog'], str) and run['blog']:
            blog_groups[run['blog']].append(run)
    blog_rows = [(code, [sum(stage in run['stages'] for run in members)
                         for stage in ('start', 'first_answer', 'complete', 'saved')])
                 for code, members in sorted(blog_groups.items())]
    daily_rows = defaultdict(lambda: [0, 0, 0])
    for run in runs.values():
        day = timezone.localtime(run['start']).date()
        for index, stage in enumerate(('start', 'first_answer', 'complete')):
            daily_rows[day][index] += int(stage in run['stages'])
    clinic_counts = Counter(stage for run in runs.values() if run['topic'] == TAX_CLINIC_TOPIC
                           for stage in run['stages'])
    return {'rows': rows, 'total': len(runs), 'social_rows': social_rows, 'promotion_rows': promotion_rows, 'blog_rows': blog_rows, 'daily_rows': dict(daily_rows),
            'clinic_counts': dict(clinic_counts)}


def promotion_arrival_summary(start, end):
    """Use the first confirmed arrival as the clock, not the calendar day of a run."""
    arrivals = {}
    channels = dict(UTM_CHANNELS.values())
    events = UserEvent.objects.filter(event_type="trial_promotion_arrival", created_at__date__range=(start, end))
    for event in events.order_by("created_at", "pk").iterator():
        attrs = event.metadata
        key = attrs.get("arrival")
        group = (attrs.get("channel"), attrs.get("campaign"), attrs.get("content", ""))
        if key and group[0] in channels and group[1] in UTM_CAMPAIGNS and (not group[2] or group[2] in UTM_CONTENTS):
            arrivals.setdefault(key, (group, event.created_at))
    if not arrivals:
        return []
    window = timedelta(hours=24)
    observed_at = timezone.now()
    starts = {}
    started, answered = set(), set()
    events = UserEvent.objects.filter(
        event_type__in=("trial_start", "trial_first_answer"),
        metadata__promotion__isnull=False,
        created_at__date__range=(start, end + timedelta(days=1)),
    ).order_by("created_at", "pk").values_list("event_type", "created_at", "metadata")
    for stage, at, attrs in events.iterator():
        key = (attrs.get("promotion") or {}).get("arrival")
        run = attrs.get("run")
        if not run or key not in arrivals or not arrivals[key][1] <= at < arrivals[key][1] + window:
            continue
        if stage == "trial_start":
            starts[run] = key
            started.add(key)
        elif starts.get(run) == key:
            answered.add(key)
    counts = defaultdict(lambda: [0, 0, 0, 0])
    for key, (group, at) in arrivals.items():
        counts[group][0] += 1
        counts[group][1] += key in started
        counts[group][2] += key in answered
        counts[group][3] += at + window > observed_at
    return [(channels[channel], campaign, content or "기본", total, count, round(100 * count / total, 1),
             submitted, round(100 * submitted / total, 1), pending)
            for (channel, campaign, content), (total, count, submitted, pending) in sorted(counts.items())]


def tax_campaign_summary(start, end):
    events = UserEvent.objects.filter(created_at__date__range=(start, end))
    arrivals = set(events.filter(event_type='trial_campaign_arrival', metadata__campaign=TAX_CAMPAIGN)
                   .values_list('metadata__arrival', flat=True))
    started = set(events.filter(event_type='trial_start', metadata__campaign_arrival__in=arrivals)
                  .values_list('metadata__campaign_arrival', flat=True))
    return {'arrivals': len(arrivals), 'started': len(started),
            'start_rate': round(len(started) / len(arrivals) * 100, 1) if arrivals else None}


def home_resume_summary(start, end):
    events = UserEvent.objects.filter(created_at__date__range=(start, end),
                                      event_type__in=('trial_home_resume_offered', 'trial_resume_from_home'))
    offered = set()
    resumed = set()
    for stage, run in events.values_list('event_type', 'metadata__run').iterator():
        if stage == 'trial_home_resume_offered':
            offered.add(run)
        else:
            resumed.add(run)
    returned = len(offered & resumed)
    return {'offered': len(offered), 'returned': returned,
            'return_rate': round(returned / len(offered) * 100, 1) if offered else None}
