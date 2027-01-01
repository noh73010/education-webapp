from django import template

register = template.Library()


HOME_ROUTES = {"realtor_home", "mission_list"}
PRACTICE_ROUTES = {
    "problem_set_list",
    "problem_set_detail",
    "problem_set_start",
    "problem_set_result",
    "study_plan",
    "study_plan_start",
    "study_library",
    "concept_library",
    "concept_lesson",
    "study_card",
    "study_topic",
    "study_examples",
    "realtor_study_kit",
    "reorder_point",
    "building_ratios",
    "land_zones",
    "land_readjustment",
    "tax_clinic",
    "tax_clinic_review",
    "theory_chapter",
    "chapter_practice_start",
    "learning_type_training_start",
    "learning_type_training_result",
    "learning_start",
    "pattern_training_start",
    "pattern_training_result",
    "pattern_training_retry_wrong",
    "corrected_question",
}
MOBILE_LEARNING_ROUTES = PRACTICE_ROUTES | {
    "exam_start",
    "exam_history",
    "exam_recommend_start",
}
REVIEW_ROUTES = {
    "wrong_notes",
    "wrong_review_start",
    "wrong_review_next",
    "wrong_reason_attempts",
    "daily_review_start",
    "daily_review_result",
    "review_calendar",
    "final_cards",
    "problem_set_wrong_retry",
    "problem_set_wrong_retry_result",
    "exam_wrong_answers",
}
RECORD_ROUTES = {"stats", "exam_result", "exam_question_review", "diagnostic_result"}
EXAM_ROUTES = {"exam_start", "exam_history", "exam_recommend_start"}
SETTINGS_ROUTES = {"account_settings", "study_profile"}

ROUTE_GROUPS = {
    "home": HOME_ROUTES,
    "practice": PRACTICE_ROUTES,
    "mobile_learning": MOBILE_LEARNING_ROUTES,
    "review": REVIEW_ROUTES,
    "record": RECORD_ROUTES,
    "exam": EXAM_ROUTES,
    "settings": SETTINGS_ROUTES,
}


@register.filter
def nav_active(route_name, section):
    """Return whether a route belongs to one of the primary navigation sections."""
    return route_name in ROUTE_GROUPS.get(section, set())
