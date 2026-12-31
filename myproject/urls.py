from core.views.tax_entry_stats import tax_entry_event
from core.views import concept_lessons
from core.views.wrong_notes import wrong_review_next, wrong_review_start
from core.views.tax_clinic import tax_clinic, tax_clinic_review
from core.views.study_plan import study_plan, study_plan_start, update_study_minutes
from django.contrib import admin
from django.urls import include, path
from django.contrib.auth import views as auth_views

from core.views import (
    AnalyticsLoginView,
    admin_dashboard,
    inquiry,
    inquiry_done,
    my_inquiries,
    inquiry_detail,
    inquiry_inbox,
    inquiry_reply,
    landing,
    content_sources,
    service_info,
    privacy_info,
    select_subject,
    realtor_home,
    realtor_choose_path,
    realtor_choose_course,
    mission_list,
    mission_detail,
    stats,
    wrong_notes,
    daily_review_start, daily_review_result,
    pattern_training,

    exam_start,
    exam_create,
    exam_take,
    exam_submit,
    exam_result,
    exam_wrong_answers,
    exam_recommend_start,
    exam_history,

    premium_info,

    problem_set_list,
    problem_set_detail,
    problem_set_start,
    problem_set_result,
    problem_set_wrong_retry,
    problem_set_wrong_retry_result,
    signup,
    theory_chapter,
    chapter_practice_start,
)
from core.views.missions import (
    learning_type_training_start,
    learning_type_training_result,
)
from core.views.study_profile import study_profile
from core.views.final_cards import final_cards
from core.views.account_settings import account_settings
from core.views.learning_experience import problem_report, learning_start, diagnostic_result, save_mission_draft
from core.views.exams import exam_draft, exam_question_review
from core.views.seo import PublicSearchPage, ads_txt, robots_txt, sitemap_xml
from core.views.public_law_examples import public_law_example, reorder_point
from core.views.visit_stats import confirm_guest_visit, visit_stats
from core.views.stats import wrong_reason_attempts
from core.views.guest_practice import guest_practice

from core.views.efficient_learning import study_library, learning_signal, next_learning_mission

from core.views.learning_public import study_topic, content_corrections, corrected_question, study_card

from core.views.review_followup import review_calendar

urlpatterns = [
    path("analytics/tax-entry/", tax_entry_event, name="tax_entry_event"),
    path("concepts/", concept_lessons.library, name="concept_library"),
    path("concepts/<slug:slug>/", concept_lessons.lesson_page, name="concept_lesson"),
    path("concepts/<slug:slug>/save/", concept_lessons.save_card, name="concept_save"),
    path("review/calendar/", review_calendar, name="review_calendar"),
    path("study-cards/<slug:topic>/", study_card, name="study_card"),
    path("study-topics/<slug:topic>/", study_topic, name="study_topic"),
    path("study-topics/tax-installments/clinic/", tax_clinic, name="tax_clinic"),
    path("study-topics/tax-installments/clinic/review/", tax_clinic_review, name="tax_clinic_review"),
    path("content-corrections/<int:mission_id>/practice/", corrected_question, name="corrected_question"),
    path("content-corrections/", content_corrections, name="content_corrections"),
    path("analytics/guest-visit/", confirm_guest_visit, name="confirm_guest_visit"),
    path("study-plan/", study_plan, name="study_plan"),
    path("study-plan/start/", study_plan_start, name="study_plan_start"),
    path("study-plan/time/", update_study_minutes, name="update_study_minutes"),
    path("missions/<int:mission_id>/next-learning/", next_learning_mission, name="next_learning_mission"),
    path("study-library/", study_library, name="study_library"),
    path("missions/<int:mission_id>/learning-signal/", learning_signal, name="learning_signal"),
    path("practice/", guest_practice, name="guest_practice"),
    path("study-examples/", PublicSearchPage.as_view(template_name="core/study_examples.html"), name="study_examples"),
    path("realtor/study-quiz/", PublicSearchPage.as_view(template_name="core/realtor_study_kit.html"), name="realtor_study_kit"),
    path("study-examples/reorder-point/", reorder_point, name="reorder_point"),
    path("study-examples/building-ratios/", PublicSearchPage.as_view(template_name="core/building_ratios.html"), name="building_ratios"),
    path("study-examples/land-zones/", public_law_example, {"topic": "land-zones"}, name="land_zones"),
    path("study-examples/land-readjustment/", public_law_example, {"topic": "land-readjustment"}, name="land_readjustment"),
    path("ads.txt", ads_txt, name="ads_txt"),
    path("robots.txt", robots_txt, name="robots_txt"),
    path("sitemap.xml", sitemap_xml, name="sitemap_xml"),
    path("exam/<int:exam_id>/<int:order_no>/review/", exam_question_review, name="exam_question_review"),
    path("exam/<int:exam_id>/<int:order_no>/draft/", exam_draft, name="exam_draft"),
    path("learning-start/", learning_start, name="learning_start"),
    path("learning-start/result/", diagnostic_result, name="diagnostic_result"),
    path("missions/<int:mission_id>/report/", problem_report, name="problem_report"),
    path("missions/<int:mission_id>/draft/", save_mission_draft, name="save_mission_draft"),
    path("account-settings/", account_settings, name="account_settings"),
    path("visit-stats/", visit_stats, name="visit_stats"),
    path("", landing, name="landing"),
    path("service/", service_info, name="service_info"),
    path("privacy/", privacy_info, name="privacy_info"),
    path("content-sources/", content_sources, name="content_sources"),
    path("study-profile/", study_profile, name="study_profile"),
    path("final-cards/", final_cards, name="final_cards"),
    path("subjects/<str:subject_code>/", select_subject, name="select_subject"),
    path("realtor/", realtor_home, name="realtor_home"),
    path("realtor/study-path/", realtor_choose_path, name="realtor_choose_path"),
    path("realtor/study-course/", realtor_choose_course, name="realtor_choose_course"),
    path("inquiry/", inquiry, name="inquiry"),
    path("inquiry/done/", inquiry_done, name="inquiry_done"),
    path("inquiry/mine/", my_inquiries, name="my_inquiries"),
    path("inquiry/inbox/", inquiry_inbox, name="inquiry_inbox"),
    path("inquiry/<int:inquiry_id>/", inquiry_detail, name="inquiry_detail"),
    path("inquiry/<int:inquiry_id>/reply/", inquiry_reply, name="inquiry_reply"),

    path("admin/", admin.site.urls),
    path("admin-dashboard/", admin_dashboard, name="admin_dashboard"),

    path(
        "login/",
        AnalyticsLoginView.as_view(
            template_name="registration/login.html"
        ),
        name="login",
    ),

    path(
        "logout/",
        auth_views.LogoutView.as_view(),
        name="logout",
    ),

    path("signup/", signup, name="signup"),
    path("accounts/", include("allauth.urls")),

    # missions
    path("missions/", mission_list, name="mission_list"),

    # theory roadmap
    path(
        "roadmap/<str:chapter_slug>/",
        theory_chapter,
        name="theory_chapter",
    ),
    path(
        "roadmap/<str:chapter_slug>/practice/",
        chapter_practice_start,
        name="chapter_practice_start",
    ),
    
    path(
        "missions/learning-type/<str:skill>/<str:learning_type>/start/",
        learning_type_training_start,
        name="learning_type_training_start",
    ),
    
    path(
        "missions/learning-type/<str:skill>/<str:learning_type>/result/",
        learning_type_training_result,
        name="learning_type_training_result",
    ),

    path(
        "missions/<int:mission_id>/",
        mission_detail,
        name="mission_detail",
    ),

    # problem sets
    path(
        "problem-sets/",
        problem_set_list,
        name="problem_set_list",
    ),

    path(
        "problem-sets/<int:set_id>/",
        problem_set_detail,
        name="problem_set_detail",
    ),

    path(
        "problem-sets/<int:set_id>/start/",
        problem_set_start,
        name="problem_set_start",
    ),

    path(
        "problem-sets/result/<int:session_id>/",
        problem_set_result,
        name="problem_set_result",
    ),

    path(
        "problem-sets/result/<int:session_id>/wrong-retry/",
        problem_set_wrong_retry,
        name="problem_set_wrong_retry",
    ),

    path(
        "problem-sets/result/<int:session_id>/wrong-retry/result/",
        problem_set_wrong_retry_result,
        name="problem_set_wrong_retry_result",
    ),

    # pattern training
    path(
        "pattern-training/<str:pattern_code>/start/",
        pattern_training.pattern_training_start,
        name="pattern_training_start",
    ),

    path(
        "pattern-training/<str:pattern_code>/result/",
        pattern_training.pattern_training_result,
        name="pattern_training_result",
    ),
    path(
        "pattern-training/<str:pattern_code>/retry-wrong/",
        pattern_training.pattern_training_retry_wrong,
        name="pattern_training_retry_wrong",
    ),

    # stats
    path("stats/", stats, name="stats"),
    path("daily-review/start/", daily_review_start, name="daily_review_start"),
    path("daily-review/result/", daily_review_result, name="daily_review_result"),
    path("stats/wrong-reasons/<int:reason_id>/", wrong_reason_attempts, name="wrong_reason_attempts"),

    path(
        "wrong-notes/",
        wrong_notes,
        name="wrong_notes",
    ),

    path("wrong-notes/retry/<int:mission_id>/", wrong_review_start, name="wrong_review_start"),
    path("wrong-notes/review/<int:pk>/", wrong_review_next, name="wrong_review_next"),

    # exams
    path("exam/", exam_start, name="exam_start"),

    path(
        "exam/create/",
        exam_create,
        name="exam_create",
    ),

    path(
        "exam/<int:exam_id>/<int:order_no>/",
        exam_take,
        name="exam_take",
    ),

    path(
        "exam/<int:exam_id>/submit/",
        exam_submit,
        name="exam_submit",
    ),

    path(
        "exam/<int:exam_id>/result/",
        exam_result,
        name="exam_result",
    ),

    path(
        "exam/<int:exam_id>/wrong-answers/",
        exam_wrong_answers,
        name="exam_wrong_answers",
    ),

    path(
        "exam/<int:exam_id>/recommend-start/",
        exam_recommend_start,
        name="exam_recommend_start",
    ),

    path(
        "exam/history/",
        exam_history,
        name="exam_history",
    ),

    # premium
    path(
        "premium/",
        premium_info,
        name="premium_info",
    ),
]
