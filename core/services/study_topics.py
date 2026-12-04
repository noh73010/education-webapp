"""Small, explicit entry paths backed by inspected question versions."""
TOPICS = {
    'civil-cancellation': {
        'title': '민법 · 무효와 취소',
        'short_title': '민법',
        'description': '추인·취소·제3자 보호를 가르는 조건을 5문제로 확인해요.',
        'course': '민법 및 민사특별법',
        'ids': ['REALTOR-RE02-01-REALTOR-36-1-1-' + n for n in ('0049', '0050', '0042', '0045', '0046')],
    },
    'public-law-bcr': {
        'title': '공법 · 건폐율과 지역별 조건',
        'short_title': '공법',
        'description': '건폐율 특례와 지역·지구 조건을 구분하고 다른 사례에 적용해요.',
        'course': '부동산공법',
        'ids': ['REALTOR-RE04-02-REALTOR-' + n for n in ('36-2-1-0050', '35-2-1-0044', '36-2-1-0044', '36-2-1-0052', '35-2-1-0050')],
    },
    'tax-installments': {
        'title': '세법 · 분납과 납세의무자',
        'short_title': '세법',
        'description': '재산세와 종합부동산세의 분납기간, 납세의무자의 예외를 확인해요.',
        'course': '부동산공시법 및 부동산세법',
        'ids': ['REALTOR-RE06-' + n for n in ('04-REALTOR-36-2-2-0028', '04-REALTOR-36-2-2-0029', '02-REALTOR-35-2-2-0031', '02-REALTOR-35-2-2-0029', '05-REALTOR-35-2-2-0028')],
    },
}


def topic_sample(code, candidates, playable):
    from core.services.question_evidence import question_evidence
    topic = TOPICS.get(code)
    if not topic:
        return []
    rows = {m.external_id: m for m in candidates.filter(subject__code='realtor', external_id__in=topic['ids'])}
    sample = [rows.get(pk) for pk in topic['ids']]
    if not all(m and playable(m) and question_evidence(m) for m in sample):
        return []
    return sample


def share_context(request, subject, missions):
    """Share a public topic card, never user answers or a private result URL."""
    if subject.code != 'realtor':
        return {}
    identities = {mission.external_id for mission in missions}
    code = next((code for code, topic in TOPICS.items() if identities.intersection(topic['ids'])), None)
    if not code:
        from django.urls import reverse
        return {'share_url': reverse('guest_practice') + '?choose=1',
                'share_title': '공인중개사 무료 5문제 체험', 'share_tip': ''}
    from core.services.concept_catalog import inspected_group
    from core.models import Mission
    from core.services.grading import parse_choice_schema
    sample = topic_sample(code, Mission.objects.filter(source_enabled=True, is_usable_for_set=True),
                          lambda m: len(parse_choice_schema(m.answer_schema)) == 5)
    first = sample[0] if sample else None
    group = inspected_group(first) if first else None
    if not group:
        return {}
    from django.urls import reverse
    return {'share_url': request.build_absolute_uri(reverse('study_card', args=[code])),
            'share_title': TOPICS[code]['title'], 'share_tip': group['comparison']}
