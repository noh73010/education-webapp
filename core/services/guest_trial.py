"""Feedback and comparison data tied to the question the learner actually answered."""
from core.services.concept_catalog import inspected_group
from core.services.grading import parse_choice_schema
from core.services.guest_focus import question_details, question_source
from core.services.question_evidence import question_evidence


def choice_feedback(mission, answer):
    evidence = question_evidence(mission)
    if not evidence:
        return None
    row = next((row for row in evidence['choices'] if str(row['option']) == answer), None)
    if not row or any(term in row['truth'] for term in ('보류', '잠정', '확인 필요', '확인필요')):
        return None
    return {'number': answer, 'reason': row['reason'], 'correct': answer == mission.correct_answer}


def beginner_intro(mission):
    group = inspected_group(mission)
    return group['comparison'] if group else '발문이 옳은 것과 틀린 것 중 무엇을 묻는지 확인해 보세요. 보기의 주체와 시점, 예외 조건을 읽고 답을 선택합니다.'


def bonus_context(extra, mission, source):
    if not mission:
        return None
    group = inspected_group(source)
    same_concept = bool(group and inspected_group(mission) == group)
    return {
        'same_concept': same_concept,
        'mission': mission, 'choices': parse_choice_schema(mission.answer_schema),
        'graded': 'answer' in extra, 'correct': extra.get('correct'),
        'answer': extra.get('answer'), 'details': question_details(mission),
        'source': question_source(mission), 'topic': group['title'] if same_concept else source.chapter_name or source.course,
        'original_correct': extra.get('source_correct'), 'original': source, 'original_details': question_details(source), 'feedback': choice_feedback(mission, extra.get('answer', '')),
    }
