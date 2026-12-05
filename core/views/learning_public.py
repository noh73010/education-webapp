import re

from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.views.decorators.http import require_safe

from core.models import Mission
from core.services.question_evidence import evidence_catalog, question_evidence
from core.services.study_topics import TOPICS, topic_sample
from core.services.trial_analytics import TAX_CAMPAIGN, tax_campaign_arrival


@require_safe
def study_topic(request, topic):
    definition = TOPICS.get(topic)
    if not definition:
        raise Http404
    from core.views.guest_practice import eligible, guest_resume, playable_guest_question
    sample = topic_sample(topic, eligible(), playable_guest_question)
    source = request.GET.get('source')
    campaign_arrival = request.method == 'GET' and sample and tax_campaign_arrival(
        request, topic, source, request.GET.get('campaign'), landing=True,
    )
    return render(request, 'core/study_topic.html', {
        'topic': definition, 'topic_code': topic, 'available': bool(sample),
        'resume': guest_resume(request),
        'entry_source': source if source in ('naver', 'share') else 'topic',
        'trial_campaign': TAX_CAMPAIGN if campaign_arrival else '',
        'canonical_url': request.build_absolute_uri(reverse('study_topic', args=[topic])),
    })


@require_safe
def content_corrections(request):
    rows = []
    entries = evidence_catalog()
    ids = [pk for pk, entry in entries.items() if entry['history']]
    for mission in Mission.objects.filter(external_id__in=ids, source_enabled=True, is_usable_for_set=True).select_related('question_image').order_by('external_id'):
        evidence = question_evidence(mission)
        if evidence:
            match = re.search(r"REALTOR-(\d+)-([12])-([12])-(\d{4})$", mission.external_id)
            if match:
                sitting = "1차" if match[2] == "1" else f"2차 {match[3]}교시"
                location = f"{match[1]}회 기반 · {sitting} · {int(match[4])}번"
            else:
                location = "기출변형 연습문제"
            fields = {field for item in evidence['history'] for field in item['fields']}
            answer_changed = '정답' in fields
            content_changed = any(field == '문제' or field.startswith('보기') or field == '문제 이미지' for field in fields)
            if answer_changed:
                summary = '정답 판정을 바로잡고 관련 해설을 수정했습니다.'
                guidance = '이전에 풀었다면 수정된 문제로 다시 확인해 주세요.'
            elif content_changed:
                summary = '판단에 필요한 조건이나 표현을 보완했습니다.'
                guidance = '정답 번호는 같습니다. 보완된 조건과 풀이를 함께 확인해 주세요.'
            else:
                summary = '해설의 설명을 바로잡거나 보완했습니다.'
                guidance = '정답 번호는 같습니다. 해설에서 수정된 설명을 확인해 주세요.'
            rows.append({'mission_id': mission.pk, 'course': mission.course, 'location': location,
                         'prompt': mission.prompt, 'history': evidence['history'],
                         'answer_changed': answer_changed, 'summary': summary, 'guidance': guidance,
                         'checked_on': evidence.get('reviewed_on', '')})
    return render(request, 'core/content_corrections.html', {
        'rows': rows,
        'canonical_url': request.build_absolute_uri(reverse('content_corrections')),
    })


@login_required
@require_safe
def corrected_question(request, mission_id):
    mission = get_object_or_404(Mission.objects.select_related('subject', 'question_image'),
        pk=mission_id, source_enabled=True, is_usable_for_set=True)
    evidence = question_evidence(mission)
    if not evidence or not evidence['history']:
        raise Http404
    from core.services.subjects import set_current_subject
    set_current_subject(request, mission.subject)
    return redirect('mission_detail', mission_id=mission.pk)


@require_safe
def study_card(request, topic):
    from core.services.concept_catalog import inspected_group
    from core.views.guest_practice import eligible, playable_guest_question
    sample = topic_sample(topic, eligible(), playable_guest_question)
    group = inspected_group(sample[0]) if sample else None
    if not group:
        raise Http404
    return render(request, 'core/study_card.html', {
        'topic': TOPICS[topic], 'topic_code': topic, 'group': group,
        'share_url': request.build_absolute_uri(reverse('study_card', args=[topic])),
        'share_title': TOPICS[topic]['title'], 'share_tip': group['comparison'],
    })
