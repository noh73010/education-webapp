from django.http import Http404
from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_safe

from core.models import Mission
from core.services.question_evidence import evidence_catalog, question_evidence
from core.services.study_topics import TOPICS, topic_sample


@require_safe
def study_topic(request, topic):
    definition = TOPICS.get(topic)
    if not definition:
        raise Http404
    from core.views.guest_practice import eligible, playable_guest_question
    sample = topic_sample(topic, eligible(), playable_guest_question)
    return render(request, 'core/study_topic.html', {
        'topic': definition, 'topic_code': topic, 'available': bool(sample),
        'entry_source': request.GET.get('source') if request.GET.get('source') in ('naver', 'share') else 'topic',
        'canonical_url': request.build_absolute_uri(reverse('study_topic', args=[topic])),
    })


@require_safe
def content_corrections(request):
    rows = []
    entries = evidence_catalog()
    ids = [pk for pk, entry in entries.items() if entry['history']]
    for mission in Mission.objects.filter(external_id__in=ids).order_by('external_id'):
        evidence = question_evidence(mission)
        if evidence:
            rows.append({'id': mission.external_id, 'course': mission.course,
                         'history': evidence['history']})
    return render(request, 'core/content_corrections.html', {'rows': rows})
