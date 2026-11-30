from django import template
from core.services.question_evidence import question_evidence as get_evidence
from core.services.guest_focus import question_source

register = template.Library()


@register.inclusion_tag('core/includes/question_evidence.html')
def question_evidence(mission):
    return {'evidence': get_evidence(mission), 'source_label': question_source(mission)}
