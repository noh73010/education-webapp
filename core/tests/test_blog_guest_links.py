from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import Mission, Subject, UserEvent
from core.services.blog_practice_catalog import ARTICLE_POSTS
from core.services.trial_cohorts import promotion_arrival_summary, trial_cohorts


class BlogGuestLinksTests(TestCase):
    def test_campaign_keeps_existing_trial_until_the_learner_starts_the_target_subject(self):
        courses = {"realtor": "부동산공법", "logistics": "물류관리론"}
        for code, course in courses.items():
            subject, _ = Subject.objects.get_or_create(code=code, defaults={"name": code})
            for index in range(5):
                Mission.objects.create(subject=subject, course=course, external_id=f"campaign-{code}-{index}",
                    title=course, prompt=course, question_type="choice_one", correct_answer="1",
                    answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
        url = reverse("guest_practice")
        self.client.post(url, {"action": "start", "subject": "realtor", "course": courses["realtor"]})
        original = self.client.session["guest_practice"]["id"]
        for step in range(5):
            for action in ("answer", "next"):
                self.client.post(url, {"action": action, "step": step, "run_id": original, "answer": "1"})
            response = self.client.get(url, {"utm_campaign": "logistics-practice"}, HTTP_DNT="1")
            self.assertEqual({row["subject__code"] for row in response.context["courses"]}, {"logistics"})
            self.assertEqual(response.context["resume"]["id"], original)
            self.assertEqual(response.context["resume"]["finished"], step == 4)
        self.assertEqual(self.client.session["guest_practice"]["id"], original)
        self.client.post(url, {"action": "start", "selection": "logistics|물류관리론", "replace_run": original})
        self.assertEqual(self.client.session["guest_practice"]["subject"], "logistics")

    def test_qualification_campaign_scopes_chooser_without_requiring_tracking(self):
        for code, name, course in (("realtor", "공인중개사", "부동산공법"),
                                   ("logistics", "물류관리사", "물류관리론")):
            subject, _ = Subject.objects.get_or_create(code=code, defaults={"name": name})
            Mission.objects.create(subject=subject, course=course, external_id=f"scope-{code}",
                title="Example", prompt="Example", question_type="choice_one",
                correct_answer="1", answer_schema="1|One", explanation="Explanation")
        url = reverse("guest_practice")
        response = self.client.get(url, {"utm_source": "youtube", "utm_medium": "social",
                                         "utm_campaign": "logistics-practice"}, HTTP_SEC_GPC="1")
        self.assertContains(response, "물류관리사 과목별 무료 5문제")
        self.assertContains(response, "다른 자격증도 보기")
        self.assertNotContains(response, 'value="realtor|부동산공법"')
        self.assertFalse(response.context["promotion_entry_token"])
        self.assertContains(self.client.get(url, {"utm_campaign": "social-practice"}), 'value="realtor|부동산공법"')

    def test_allowlisted_utm_survives_start_redirect_and_counts_same_run(self):
        subject, _ = Subject.objects.get_or_create(code="logistics", defaults={"name": "물류관리사"})
        course = "물류관리론"
        for i in range(5):
            Mission.objects.create(subject=subject, course=course, external_id=f"promo-{i}",
                title="Example", prompt="Example", question_type="choice_one", correct_answer="1",
                answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
        url = reverse("guest_practice")
        params = {"utm_source": "youtube", "utm_medium": "social", "utm_campaign": "guest-five",
                  "utm_content": "learning", "utm_term": "private@example.invalid"}
        self.assertFalse(self.client.get(url, dict(params, utm_source="untrusted")).context["promotion_entry_token"])
        self.assertFalse(self.client.get(url, params, HTTP_SEC_GPC="1").context["promotion_entry_token"])
        token = self.client.get(url, params).context["promotion_entry_token"]
        self.assertTrue(token)
        event = UserEvent.objects.filter(event_type="trial_promotion_arrival")
        confirm = reverse("confirm_guest_visit")
        today = timezone.localdate()
        self.assertFalse(event.exists())
        for _ in range(2):
            fresh_token = self.client.get(url, params).context["promotion_entry_token"]
            self.client.post(confirm, {"promotion_entry": fresh_token})
        self.assertEqual(event.count(), 1)
        self.assertEqual(promotion_arrival_summary(today, today), [("유튜브", "guest-five", "learning", 1, 0, 0.0, 0, 0.0, 1)])
        other = Client()
        other.get(url, params)
        other.post(confirm, {"promotion_entry": token})
        self.assertEqual(event.count(), 1)
        self.client.post(url, {"action": "start", "subject": subject.code, "course": course, "promotion_entry": token})
        run = self.client.session["guest_practice"]
        self.assertEqual(run["promotion"], {"channel": "youtube", "campaign": "guest-five", "content": "learning", "arrival": event.get().metadata["arrival"]})
        for step in range(5):
            for action in ("answer", "next"):
                self.client.post(url, {"action": action, "run_id": run["id"], "step": step, "answer": "1"})
        self.assertEqual(trial_cohorts(today, today)["promotion_rows"], [("유튜브", "guest-five", "learning", [1, 1, 1])])
        self.assertEqual(promotion_arrival_summary(today, today), [("유튜브", "guest-five", "learning", 1, 1, 100.0, 1, 100.0, 1)])

    def test_arrival_window_matches_runs_across_midnight_and_excludes_late_answers(self):
        at = timezone.localtime().replace(hour=23, minute=55) - timedelta(days=3)
        def emit(stage, key, minutes, run):
            attrs = {"channel": "youtube", "campaign": "realtor-practice", "arrival": key}
            meta = attrs if stage == "promotion_arrival" else {"promotion": attrs, "run": run}
            event = UserEvent.objects.create(event_type="trial_" + stage, metadata=meta)
            UserEvent.objects.filter(pk=event.pk).update(created_at=at + timedelta(minutes=minutes))

        for key in ("a", "b", "c"):
            emit("promotion_arrival", key, 0, "")
            emit("start", key, 6, key)
        emit("promotion_arrival", "a", 3, "")
        emit("first_answer", "a", 7, "a")
        emit("start", "a", 8, "again")
        emit("first_answer", "a", 9, "again")
        emit("first_answer", "b", 1440, "b")
        emit("first_answer", "c", 10, "unrelated")
        self.assertEqual(promotion_arrival_summary(at.date(), at.date()),
                         [("유튜브", "realtor-practice", "기본", 3, 3, 100.0, 1, 33.3, 0)])
        self.assertFalse(UserEvent.objects.filter(metadata__icontains="private@example.invalid").exists())

    def test_lesson_links_reach_first_submission_with_their_channel(self):
        url = reverse("guest_practice")
        cases = (
            ("youtube", "social", "realtor", "realtor-intro", "부동산학개론"),
            ("community", "referral", "logistics", "reorder-point", "물류관리론"),
            ("naver", "cafe", "realtor", "building-ratios", "부동산공법"),
        )
        for source, medium, code, lesson, course in cases:
            with self.subTest(lesson=lesson):
                guest = Client()
                subject, _ = Subject.objects.get_or_create(code=code, defaults={"name": code})
                for index in range(5):
                    Mission.objects.create(subject=subject, course=course, external_id=f"promo-{lesson}-{index}",
                        title="Example", prompt="Example", question_type="choice_one", correct_answer="1",
                        answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
                response = guest.get(url, {"lesson": lesson, "utm_source": source, "utm_medium": medium,
                                           "utm_campaign": f"{code}-practice", "utm_content": "learning"})
                self.assertContains(response, f"{course} 맛보기 5문제 시작")
                token = response.context["promotion_entry_token"]
                self.assertTrue(token)
                self.assertContains(response, f'name="promotion_entry" value="{token}"')
                guest.post(url, {"action": "start", "subject": code, "course": course, "promotion_entry": token})
                run = guest.session["guest_practice"]
                guest.post(url, {"action": "answer", "step": 0, "run_id": run["id"], "answer": "1"})
                self.assertTrue(UserEvent.objects.filter(event_type="trial_first_answer",
                    metadata__run=run["id"], metadata__promotion__campaign=f"{code}-practice").exists())

    def test_campaign_events_honor_browser_privacy_signals_without_breaking_navigation(self):
        for headers in ({"HTTP_DNT": "1"}, {"HTTP_SEC_GPC": "1"}):
            self.client.cookies.clear()
            code = "logistics-post-224375966307"
            self.assertContains(
                self.client.get(reverse("reorder_point"), {"post": "224375966307"}, **headers),
                f"?blog={code}",
            )
            self.assertEqual(self.client.get(reverse("guest_practice"), {"blog": code}, **headers).status_code, 200)
        self.assertFalse(UserEvent.objects.filter(event_type__startswith="blog_guest_").exists())

    def test_representative_post_links_count_the_first_answer_separately(self):
        cases = (
            ("land_readjustment", "224485302550", "realtor", "부동산공법", "RE04-04"),
            ("reorder_point", "224375966307", "logistics", "물류관리론", ""),
        )
        url = reverse("guest_practice")
        for example, post, subject_code, course, chapter in cases:
            self.client.cookies.clear()
            subject, _ = Subject.objects.get_or_create(code=subject_code, defaults={"name": subject_code})
            for index in range(5):
                Mission.objects.create(subject=subject, course=course, chapter_code=chapter,
                    external_id=f"{post}-{index}", title="Example", prompt="Example", question_type="choice_one",
                    correct_answer="1", answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
            code = f"{subject_code}-post-{post}"
            self.assertNotContains(self.client.get(reverse(example), {"post": "other"}), f"?blog={code}")
            events = UserEvent.objects.filter(event_type="blog_guest_quiz_arrival", metadata__course=code)
            self.client.head(reverse(example), {"post": post})
            self.assertFalse(events.exists())
            for _ in range(2):
                response = self.client.get(reverse(example), {"post": post})
                self.assertContains(response, f"?blog={code}")
                self.assertContains(response, f'<link rel="canonical" href="http://testserver{reverse(example)}">')
            self.assertEqual(events.count(), 1)
            self.assertContains(self.client.get(url, {"blog": code}), f'value="{code}"')
            self.client.post(url, {"action": "start", "subject": subject_code, "course": course, "blog": code})
            run = self.client.session["guest_practice"]
            self.assertEqual(run["blog"], code)
            for _ in range(2):
                self.client.post(url, {"action": "answer", "run_id": run["id"], "step": 0, "answer": "1"})
            self.assertEqual(UserEvent.objects.filter(event_type="blog_guest_first_answer", metadata__course=code).count(), 1)

    def test_fee_article_starts_with_calculation_and_counts_first_answer_once(self):
        subject, _ = Subject.objects.get_or_create(code="realtor", defaults={"name": "공인중개사"})
        course = "공인중개사법령 및 중개실무"
        ids = ["REALTOR-RE03-06-REALTOR-33-2-1-0038", *(f"fee-{i}" for i in range(6))]
        for external_id in ids:
            Mission.objects.create(subject=subject, course=course, chapter_code="RE03-06",
                external_id=external_id, title="Fee", prompt="Fee", question_type="choice_one",
                correct_answer="1", answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
        url, code = reverse("guest_practice"), "realtor-naver-fees"
        self.assertContains(self.client.get(url, {"blog": code}), "첫 문제는 중개보수 상한액 계산")
        self.client.post(url, {"action": "start", "subject": "realtor", "course": course, "blog": code})
        run = self.client.session["guest_practice"]
        self.assertEqual(Mission.objects.get(pk=run["questions"][0][0]).external_id, ids[0])
        events = UserEvent.objects.filter(event_type="blog_guest_first_answer", metadata__course=code)
        self.assertFalse(events.exists())
        for _ in range(2):
            self.client.post(url, {"action": "answer", "run_id": run["id"], "step": 0, "answer": "1"})
        self.assertEqual(events.count(), 1)

    def test_article_links_track_separately_and_do_not_offer_empty_set(self):
        url = reverse("guest_practice")
        for code in ("realtor-naver-results", "realtor-naver-assistant", "realtor-naver-fees"):
            response = self.client.get(url, {"blog": code})
            self.assertContains(response, "맞춤 5문제는 아직 준비 중")
            self.assertNotContains(response, 'name="blog"')
            self.assertEqual(UserEvent.objects.filter(event_type="blog_guest_arrival", metadata__course=code).count(), 1)

    def test_two_new_post_links_start_with_relevant_case_and_track_separately(self):
        subject, _ = Subject.objects.get_or_create(code="realtor", defaults={"name": "공인중개사"})
        cases = (
            ("realtor-post-224516463032", "민법 및 민사특별법", "RE02-01", "REALTOR-RE02-01-REALTOR-35-1-1-0047", "첫 문제는 무권대리 계약 사례"),
            ("realtor-post-224518112460", "부동산공법", "RE04-04", "REALTOR-RE04-04-REALTOR-34-2-1-0057", "첫 문제는 환지예정지 지정 또는 환지처분"),
        )
        url = reverse("guest_practice")
        for code, course, chapter, anchor, text in cases:
            self.client.cookies.clear()
            for external_id in (anchor, *(f"{code}-{i}" for i in range(7))):
                Mission.objects.create(subject=subject, course=course, chapter_code=chapter,
                    external_id=external_id, title=course, prompt=course, question_type="choice_one", correct_answer="1",
                    answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
            response = self.client.get(url, {"blog": code})
            self.assertContains(response, text)
            self.assertContains(response, f'value="{code}"')
            self.client.post(url, {"action": "start", "subject": "realtor", "course": course, "blog": code})
            run = self.client.session["guest_practice"]
            self.assertEqual(Mission.objects.get(pk=run["questions"][0][0]).external_id, anchor)
            self.assertEqual(run["blog"], code)
            for _ in range(2):
                self.client.post(url, {"action": "answer", "run_id": run["id"], "step": 0, "answer": "1"})
            self.assertEqual(UserEvent.objects.filter(event_type="blog_guest_first_answer", metadata__course=code).count(), 1)
        today = timezone.localdate()
        self.assertEqual(dict(trial_cohorts(today, today)["blog_rows"]), {case[0]: [1, 1, 0, 0] for case in cases})

    def test_valid_link_preselects_course_and_refresh_does_not_add_arrival(self):
        url = reverse("guest_practice")
        for _ in range(2):
            response = self.client.get(url, {"blog": "warehouse"})
            self.assertContains(response, "보관하역론 맛보기 5문제 시작")
        self.client.get(url, {"blog": "unrecognized"})
        self.assertEqual(UserEvent.objects.filter(event_type="blog_guest_arrival").count(), 1)

    def test_new_popular_article_routes_are_anchored_and_attributed(self):
        url = reverse("guest_practice")
        for code, route in ARTICLE_POSTS.items():
            with self.subTest(code=code):
                self.client.cookies.clear()
                subject_code = code.split("-")[0]
                subject, _ = Subject.objects.get_or_create(code=subject_code, defaults={"name": subject_code})
                def create_question(external_id, chapter):
                    return Mission.objects.create(subject=subject, course=route.course, chapter_code=chapter,
                        external_id=external_id, title=route.label, prompt=route.label, question_type="choice_one",
                        correct_answer="1", answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
                for index in range(5):
                    create_question(f"{code}-extra-{index}", route.chapter)
                create_question(f"{code}-wrong-chapter", "OTHER")
                unavailable = self.client.get(url, {"blog": code})
                self.assertContains(unavailable, "맞춤 5문제는 아직 준비 중")
                self.assertNotContains(unavailable, 'name="blog"')
                anchor = create_question(route.anchors[0], route.chapter)
                response = self.client.get(url, {"blog": code})
                self.assertContains(response, route.intro)
                self.assertContains(response, f'value="{code}"')
                self.client.post(url, {"action": "start", "subject": subject_code, "course": route.course, "blog": code})
                run = self.client.session["guest_practice"]
                self.assertEqual(run["questions"][0][0], anchor.pk)
                self.assertEqual(run["blog"], code)
                self.assertEqual(len({pk for pk, _ in run["questions"]}), 5)
                self.assertEqual(set(Mission.objects.filter(pk__in=[pk for pk, _ in run["questions"]]).values_list("chapter_code", flat=True)), {route.chapter})
                for _ in range(2):
                    self.client.post(url, {"action": "answer", "run_id": run["id"], "step": 0, "answer": "1"})
                self.assertEqual(UserEvent.objects.filter(event_type="blog_guest_first_answer", metadata__course=code).count(), 1)

    def test_post_link_counts_matching_runs_once_and_does_not_inherit_old_link(self):
        url = reverse("guest_practice")
        code = "realtor-post-224490657002"
        subject, _ = Subject.objects.get_or_create(code="realtor", defaults={"name": "공인중개사"})
        course = "공인중개사법령 및 중개실무"
        for index in range(5):
            Mission.objects.create(subject=subject, course=course, external_id=f"brokerage-post-{index}",
                title="Example", prompt="Example", question_type="choice_one", correct_answer="1",
                answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
        response = self.client.get(url, {"blog": code})
        self.assertContains(response, f'value="{code}"')
        self.assertContains(response, f"{course} 맛보기 5문제 시작")
        self.client.post(url, {"action": "start", "subject": subject.code, "course": course, "blog": code})
        tagged = self.client.session["guest_practice"]
        today = timezone.localdate()
        self.assertEqual(UserEvent.objects.get(event_type="trial_start").metadata["blog"], code)
        for step in range(5):
            for action in ("answer", "next"):
                self.client.post(url, {"action": action, "run_id": tagged["id"], "step": step, "answer": "1"})
        # Even if an event was repeated, each stage is counted once per run.
        first = UserEvent.objects.get(event_type="trial_first_answer")
        UserEvent.objects.create(event_type=first.event_type, metadata=first.metadata)
        self.assertEqual(trial_cohorts(today, today)["blog_rows"], [(code, [1, 1, 1, 0])])
        self.client.get(url, {"choose": "1"})
        self.client.post(url, {"action": "start", "subject": subject.code, "course": course,
                               "replace_run": tagged["id"]})
        self.assertIsNone(self.client.session["guest_practice"]["blog"])
        self.assertEqual(UserEvent.objects.filter(event_type="blog_guest_start", metadata__course=code).count(), 1)
        cohorts = trial_cohorts(today, today)
        self.assertEqual(cohorts["blog_rows"], [(code, [1, 1, 1, 0])])
        self.assertEqual(cohorts["daily_rows"][today], [2, 1, 1])

    def test_realtor_cadastral_link_excludes_tax_and_tracks_completion(self):
        url = reverse("guest_practice")
        subject, _ = Subject.objects.get_or_create(code="realtor", defaults={"name": "공인중개사"})
        course = "부동산공시법 및 부동산세법"
        for chapter in ("RE05-03", "RE06-02"):
            for index in range(5):
                Mission.objects.create(
                    subject=subject, course=course, chapter_code=chapter,
                    external_id=f"{chapter}-{index}", title="Preview", prompt="Preview",
                    question_type="choice_one", correct_answer="1",
                    answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation",
                )
        code = "realtor-registration"
        response = self.client.get(url, {"blog": code})
        self.assertContains(response, "부동산공시법 맛보기 5문제 시작")
        self.client.post(url, {"action": "start", "subject": "realtor", "course": course, "blog": code})
        state = self.client.session["guest_practice"]
        self.assertEqual(set(Mission.objects.filter(pk__in=[pk for pk, _ in state["questions"]]).values_list("chapter_code", flat=True)), {"RE05-03"})
        for step in range(5):
            for action in ("answer", "next"):
                self.client.post(url, {"action": action, "run_id": state["id"], "step": step, "answer": "1"})
        self.assertEqual(set(UserEvent.objects.filter(metadata__course=code).values_list("event_type", flat=True)), {
            "blog_guest_arrival", "blog_guest_start", "blog_guest_first_answer", "blog_guest_complete",
        })
        chooser = self.client.get(url, {"choose": "1"})
        self.assertEqual([row["course"] for row in chooser.context["courses"]], ["부동산공시법", "부동산세법"])
        self.client.post(url, {"action": "start", "subject": "realtor", "course": "부동산세법", "replace_run": state["id"]})
        state = self.client.session["guest_practice"]
        self.assertEqual(state["practice_label"], "부동산세법")
        self.assertEqual(set(Mission.objects.filter(pk__in=[pk for pk, _ in state["questions"]]).values_list("chapter_code", flat=True)), {"RE06-02"})
