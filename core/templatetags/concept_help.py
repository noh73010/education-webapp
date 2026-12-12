from django import template
from core.services.concept_lessons import GLOSSARY, LESSONS

register = template.Library()


@register.inclusion_tag("core/includes/concept_help.html")
def concept_help(subject_code):
    subject = {"realtor": "공인중개사", "logistics": "물류관리사"}.get(subject_code)
    return {"terms": GLOSSARY.get(subject, {}), "lessons": [lesson for lesson in LESSONS if lesson.subject == subject]}
