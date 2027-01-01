from django.contrib.auth.models import User
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse

from core.models import CourseFocus, Mission, RealtorStudyPath, Subject, SubjectStudyPlan
from core.services.realtor_curriculum import REALTOR_COURSES, REALTOR_LEARNING_AREAS

from core.services.subjects import (
    CURRENT_SUBJECT_SESSION_KEY,
    LOGISTICS_SUBJECT_CODE,
    get_default_subject,
    seed_platform_subjects,
)


class LandingPageTests(TestCase):
    def test_guest_course_choice_starts_short_trial_without_unsaved_goal_step(self):
        subject = Subject.objects.get(code="logistics")
        for index in range(5):
            Mission.objects.create(
                subject=subject, external_id=f"guest-range-question-{index}", title="과목 선택 확인",
                course="물류관리론", prompt=f"과목 선택 확인 {index}", question_type="choice_one",
                answer_schema="1|정답\n2|오답\n3|오답\n4|오답\n5|오답", correct_answer="1", explanation="조건을 확인합니다.",
            )

        page = self.client.get(reverse("landing"), {"setup": "range", "exam": "logistics"})

        self.assertContains(page, "물류관리사 · 2/2")
        self.assertContains(page, "과목을 고르면 바로 3문제를 풀 수 있어요.")
        self.assertContains(page, 'name="selection" value="logistics|물류관리론"')
        self.assertContains(page, 'name="question_count" value="3"')
        self.assertNotContains(page, "3 목표")
        self.assertNotContains(page, "하루 목표")
        started = self.client.post(reverse("guest_practice"), {
            "action": "start", "entry_source": "home",
            "selection": "logistics|물류관리론", "question_count": "3",
        })
        self.assertEqual(started.status_code, 302)
        self.assertEqual(len(self.client.session["guest_practice"]["questions"]), 3)

    def test_guest_cannot_open_member_goal_step_that_does_not_save_the_goal(self):
        response = self.client.get(reverse("landing"), {
            "setup": "goal", "exam": "realtor", "course": "부동산학개론", "stage": "first",
        })

        self.assertRedirects(
            response,
            reverse("landing") + "?setup=range&exam=realtor&stage=first",
            fetch_redirect_response=False,
        )

    def test_member_without_selected_course_returns_to_course_selection(self):
        user = User.objects.create_user(username="goal-without-course")
        self.client.force_login(user)

        response = self.client.get(reverse("landing"), {"setup": "goal", "exam": "logistics"})

        self.assertRedirects(
            response,
            reverse("landing") + "?setup=range&exam=logistics",
            fetch_redirect_response=False,
        )

    def test_existing_custom_plan_is_shown_and_preserved_during_goal_setup(self):
        user = User.objects.create_user(username="goal-learner", password="pass12345")
        subject = Subject.objects.get(code="logistics")
        course = "물류관리론"
        Mission.objects.create(
            subject=subject, external_id="goal-setup-question", title="목표 설정 확인",
            course=course, prompt="목표 설정 확인", question_type="choice_one",
            answer_schema="1|정답\n2|오답", correct_answer="1", explanation="조건을 확인합니다.",
        )
        SubjectStudyPlan.objects.create(
            user=user, subject=subject, daily_questions=12, daily_minutes=27, all_courses=True,
        )
        self.client.force_login(user)

        url = reverse("landing")
        page = self.client.get(url, {"setup": "goal", "exam": "logistics", "course": course})
        self.assertContains(page, 'name="daily_questions" value="custom" checked')
        self.assertContains(page, 'name="custom_daily_questions" min="1" max="30" value="12"')
        self.assertContains(page, 'name="daily_minutes" value="27"')

        saved = self.client.post(url, {
            "action": "onboarding_save", "subject": subject.code, "course": course,
            "daily_questions": "custom", "custom_daily_questions": "14", "daily_minutes": "27",
        })
        self.assertRedirects(saved, reverse("mission_list"), fetch_redirect_response=False)
        plan = SubjectStudyPlan.objects.get(user=user, subject=subject)
        self.assertEqual((plan.daily_questions, plan.daily_minutes), (14, 27))
        invalid = self.client.post(url, {
            "action": "onboarding_save", "subject": subject.code, "course": course,
            "daily_questions": "custom", "custom_daily_questions": "31", "daily_minutes": "27",
        }, follow=True)
        self.assertContains(invalid, "시험과 과목, 공부 목표를 다시 확인해 주세요.")
        self.assertTrue(invalid.context["onboarding_setup"] == "goal")
        self.assertEqual(invalid.context["onboarding_course"], course)
        plan.refresh_from_db()
        self.assertEqual((plan.daily_questions, plan.daily_minutes), (14, 27))

    def test_landing_page_is_public(self):
        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "재산세 400만 원의 분납 한도와 기간은?")
        self.assertNotContains(response, "core/illustrations/learning-journey.png")
        self.assertContains(response, f'href="{reverse("guest_practice")}"')
        self.assertContains(response, "자격증 선택")
        self.assertContains(response, "물류관리사")
        self.assertContains(response, "공인중개사")
        self.assertContains(response, 'aria-label="3단계 진행"')
        self.assertContains(response, 'class="is-current" aria-current="step">1 시험</span>')
        self.assertContains(response, "3 체험")
        self.assertNotContains(response, "3 목표")
        self.assertContains(response, 'href="?exam=logistics"')
        self.assertContains(response, 'href="?exam=realtor"')
        self.assertNotContains(response, "컴활 2급")
        self.assertNotContains(response, 'name="question_count"')
        self.assertNotContains(response, "추천 3문제 풀기")
        self.assertContains(response, reverse("signup"))
        self.assertContains(response, reverse("login"))

    def test_realtor_onboarding_progress_matches_scope_and_course_steps(self):
        subject = Subject.objects.get(code="realtor")
        Mission.objects.create(
            subject=subject, external_id="realtor-progress-course", title="온보딩 진행 확인",
            course="부동산학개론", prompt="선택한 과목을 확인합니다.", question_type="choice_one",
            answer_schema="1|정답\n2|오답", correct_answer="1", explanation="과목 선택을 확인합니다.",
        )
        scope = self.client.get(reverse("landing"), {"setup": "range", "exam": "realtor"})
        self.assertContains(scope, 'aria-label="3단계 진행"')
        self.assertContains(scope, 'class="is-current" aria-current="step">2 범위</span>')
        self.assertNotContains(scope, 'class="is-current" aria-current="step">2 과목</span>')

        course = self.client.get(reverse("landing"), {
            "setup": "range", "exam": "realtor", "stage": "first",
        })
        self.assertContains(course, "공인중개사 · 1차 · 3/3")
        self.assertContains(course, 'class="is-current" aria-current="step">3 과목</span>')

        user = User.objects.create_user(username="realtor-progress-member")
        self.client.force_login(user)
        member_course = self.client.get(reverse("landing"), {
            "setup": "range", "exam": "realtor", "stage": "first",
        })
        self.assertContains(member_course, "공인중개사 · 1차 · 3/4")
        self.assertContains(member_course, 'aria-label="4단계 진행"')
        self.assertContains(member_course, 'class="is-current" aria-current="step">3 과목</span>')

        goal = self.client.get(reverse("landing"), {
            "setup": "goal", "exam": "realtor", "course": "부동산학개론", "stage": "first",
        })
        self.assertContains(goal, 'class="is-current" aria-current="step">4 목표</span>')

    def test_member_onboarding_preserves_separate_realtor_tax_scope(self):
        subject = Subject.objects.get(code="realtor")
        Mission.objects.create(
            subject=subject, external_id="onboarding-tax", title="세법", course=REALTOR_COURSES[-1],
            chapter_code="RE06-01", prompt="문제", question_type="choice_one",
            answer_schema="1|정답\n2|오답", correct_answer="1", explanation="해설",
        )
        user = User.objects.create_user("onboarding-tax")
        self.client.force_login(user)
        url = reverse("landing")
        payload = {"action": "onboarding_save", "subject": "realtor", "course": "부동산세법",
                   "daily_minutes": "27", "daily_questions": "5"}
        bad = self.client.post(url, {**payload, "daily_minutes": "²"})
        self.assertRedirects(bad, url + "?setup=goal&exam=realtor&course=%EB%B6%80%EB%8F%99%EC%82%B0%EC%84%B8%EB%B2%95",
                             fetch_redirect_response=False)
        self.assertFalse(CourseFocus.objects.filter(user=user).exists())
        saved = self.client.post(url, payload)
        self.assertRedirects(saved, reverse("realtor_home"), fetch_redirect_response=False)
        focus = CourseFocus.objects.get(user=user, subject=subject)
        self.assertEqual((focus.course, focus.area_code), (REALTOR_COURSES[-1], "RE06"))

    def test_realtor_onboarding_filters_courses_by_exam_stage(self):
        user = User.objects.create_user("onboarding-stage")
        subject = Subject.objects.get(code="realtor")
        for course in REALTOR_COURSES:
            for index in range(5):
                Mission.objects.create(
                    subject=subject, external_id=f"onboarding-stage-{course}-{index}", title=course,
                    course=course, prompt=f"{course} 문제 {index}", question_type="choice_one",
                    answer_schema="1|정답\n2|오답", correct_answer="1", explanation="해설",
                )
        self.client.force_login(user)
        url = reverse("landing")
        stages = self.client.get(url, {"setup": "range", "exam": "realtor"})
        self.assertContains(stages, "어느 시험 범위를")
        self.assertContains(stages, "1차와 2차 전체")
        first = self.client.get(url, {"setup": "range", "exam": "realtor", "stage": "first"})
        self.assertContains(first, "부동산학개론")
        self.assertContains(first, "민법 및 민사특별법")
        self.assertNotContains(first, "공인중개사법령 및 중개실무")
        second = self.client.get(url, {"setup": "range", "exam": "realtor", "stage": "second"})
        self.assertContains(second, "부동산공시법")
        self.assertContains(second, "부동산세법")
        self.assertNotContains(second, "부동산학개론")

        second_course = next(area["title"] for area in REALTOR_LEARNING_AREAS if area["stage"] == "second")
        self.client.post(url, {
            "action": "onboarding_save", "subject": "realtor", "course": second_course,
            "stage": "second", "daily_minutes": "20", "daily_questions": "10",
        })
        self.assertEqual(RealtorStudyPath.objects.get(user=user).path, RealtorStudyPath.SECOND)
        home = self.client.get(reverse("realtor_home"))
        self.assertEqual(home.context["filter_stage"], "second")
        self.assertEqual({area["stage"] for area in home.context["areas"]}, {"second"})
        all_courses = self.client.get(reverse("realtor_home"), {"stage": "all"})
        self.assertEqual(all_courses.context["filter_stage"], "all")

        first_course = next(area["title"] for area in REALTOR_LEARNING_AREAS if area["stage"] == "first")
        both_course = next(area["title"] for area in REALTOR_LEARNING_AREAS if area["stage"] == "second")
        for stage, course, expected_home_stage in (
            ("first", first_course, "first"),
            ("both", both_course, "all"),
        ):
            with self.subTest(saved_stage=stage):
                self.client.post(url, {
                    "action": "onboarding_save", "subject": "realtor", "course": course,
                    "stage": stage, "daily_minutes": "20", "daily_questions": "10",
                })
                self.assertEqual(RealtorStudyPath.objects.get(user=user).path, stage)
                home = self.client.get(reverse("realtor_home"))
                self.assertEqual(home.context["filter_stage"], expected_home_stage)
                self.assertEqual(
                    {area["stage"] for area in home.context["areas"]},
                    {expected_home_stage} if expected_home_stage != "all" else {"first", "second"},
                )

    def test_logistics_workbook_grades_on_submit_without_starting_a_five_question_run(self):
        url = reverse("landing")
        self.assertNotContains(self.client.get(url, {"workbook": "logistics"}), "내 답 ·")
        result = self.client.post(url, {"action": "logistics_sample", "answer": "A 20개 · B 40개"}, follow=True)
        self.assertContains(result, "맞혔어요")
        self.assertContains(result, f'href="{reverse("guest_practice")}?lesson=reorder-point"')
        self.assertContains(result, "다른 과목 고르기")
        self.assertNotIn("guest_practice", self.client.session)
        self.assertNotContains(self.client.get(url, {"workbook": "logistics"}), "내 답 ·")

    def test_landing_page_keeps_learning_navigation_out_of_intro(self):
        user = User.objects.create_user(username="learner", password="pass12345")
        self.client.force_login(user)

        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="nav-learning"')
        self.assertNotContains(response, "학습 홈")
        self.assertContains(response, 'class="nav-utility-menu"')
        self.assertContains(response, "로그아웃")

        learning_response = self.client.get(reverse("mission_list"))
        self.assertContains(learning_response, 'class="nav-learning"')
        self.assertContains(learning_response, "학습 홈")

    def test_empty_learning_stats_shows_start_illustration(self):
        user = User.objects.create_user(username="new-learner", password="pass12345")
        self.client.force_login(user)

        response = self.client.get(reverse("stats"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "첫 학습부터 시작해 볼까요?")
        self.assertContains(response, "core/illustrations/learning-start.png")
        self.assertIsNotNone(finders.find("core/illustrations/learning-start.png"))

    def test_new_learner_home_compacts_empty_insight_cards(self):
        user = User.objects.create_user(username="new-home-learner", password="pass12345")
        self.client.force_login(user)

        response = self.client.get(reverse("mission_list"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "coach-summary-warning is-empty")
        self.assertNotContains(response, "coach-summary-success is-empty")
        self.assertContains(response, "오늘 학습 시작")

    def test_landing_post_stores_subject_in_session(self):
        subject = get_default_subject()

        response = self.client.post(
            reverse("landing"),
            {"subject_code": subject.code},
        )

        self.assertRedirects(response, reverse("mission_list"), fetch_redirect_response=False)
        self.assertEqual(
            self.client.session[CURRENT_SUBJECT_SESSION_KEY],
            subject.code,
        )

    def test_subject_select_url_stores_subject_in_session(self):
        subject = get_default_subject()

        response = self.client.post(reverse("select_subject", args=[subject.code]))

        self.assertRedirects(response, reverse("mission_list"), fetch_redirect_response=False)
        self.assertEqual(
            self.client.session[CURRENT_SUBJECT_SESSION_KEY],
            subject.code,
        )

    def test_landing_page_shows_logistics_after_subject_seed(self):
        seed_platform_subjects()

        response = self.client.get(reverse("landing"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "물류관리사")
        self.assertContains(response, LOGISTICS_SUBJECT_CODE)
        self.assertContains(response, 'href="?exam=logistics"')

    def test_new_active_certificate_is_listed_without_changing_logistics(self):
        from core.models import Subject
        Subject.objects.create(code="new-cert", name="새 자격증", is_active=True)

        response = self.client.get(reverse("landing"))

        self.assertContains(response, "물류관리사")
        self.assertContains(response, "새 자격증")

    def test_mission_list_still_requires_login(self):
        response = self.client.get(reverse("mission_list"))

        self.assertRedirects(
            response,
            f"{reverse('login')}?next={reverse('mission_list')}",
        )
