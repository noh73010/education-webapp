from datetime import timedelta
from unittest.mock import patch

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.contrib.auth.models import User
from django.test import Client, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.models import Attempt, DailyVisit, DailyVisitTotal, Mission, Subject, UserEvent, VisitIPExclusion
from core.services.visit_stats import daily_visit_report, visit_client_ip, visit_ip_hash
from django.test import RequestFactory


@override_settings(VISITOR_STATS_OWNER_EMAIL="owner@example.com")
class VisitStatsTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", email="owner@example.com")
        EmailAddress.objects.create(user=self.owner, email="owner@example.com", verified=True)
        SocialAccount.objects.create(user=self.owner, provider="google", uid="owner-google")
        self.learner = User.objects.create_user(username="learner")

    def test_next_day_review_requires_same_account_and_saved_question(self):
        mission = Mission.objects.create(external_id="review-first", title="Review", prompt="Review")
        other_mission = Mission.objects.create(external_id="review-other", title="Another", prompt="Another")
        now = timezone.now()
        yesterday = timezone.localdate() - timedelta(days=1)
        save = UserEvent.objects.create(user=self.learner, event_type="guest_practice_saved", metadata={
            "course": "realtor-naver-fees", "review_missions": [mission.pk],
        })
        UserEvent.objects.filter(pk=save.pk).update(created_at=now - timedelta(days=1))
        Attempt.objects.create(user=self.owner, mission=mission, submitted_answer="1")
        Attempt.objects.create(user=self.learner, mission=other_mission, submitted_answer="1")
        same_day = Attempt.objects.create(user=self.learner, mission=mission, submitted_answer="1")
        Attempt.objects.filter(pk=same_day.pk).update(created_at=now - timedelta(days=1))
        self.client.force_login(self.owner)
        url = reverse("visit_stats")
        def reviews():
            response = self.client.get(url, {"funnel_days": "7", "funnel_end": yesterday.isoformat()})
            return dict(response.context["blog_rows"])["네이버 글 · 중개보수 계산"][-1]
        self.assertEqual(reviews(), 0)
        for _ in range(2):
            Attempt.objects.create(user=self.learner, mission=mission, submitted_answer="2")
        self.assertEqual(reviews(), 1)

    def test_owner_only_even_when_another_account_has_same_email(self):
        other = User.objects.create_user(username="other", email="owner@example.com", is_staff=True)
        SocialAccount.objects.create(user=other, provider="google", uid="other-google")
        url = reverse("visit_stats")
        self.assertEqual(self.client.get(url).status_code, 302)
        self.client.force_login(other)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(url).status_code, 200)
        self.assertContains(self.client.get(reverse("account_settings")), "방문 계정 통계 보기")

    @override_settings(VISITOR_STATS_OWNER_EMAIL="")
    def test_unconfigured_owner_is_denied(self):
        self.client.force_login(self.owner)
        self.assertEqual(self.client.get(reverse("visit_stats")).status_code, 404)

    def test_promotion_links_are_owner_only_and_point_to_supported_public_routes(self):
        url = reverse("visit_stats")
        self.client.force_login(self.learner)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.client.force_login(self.owner)
        report = self.client.get(url, {"campaign": "external.example"})
        self.assertContains(report, "홍보용 링크 복사")
        self.assertContains(report, 'id="promotion-builder"')
        self.assertContains(report, 'id="promotion-lesson"')
        self.assertContains(report, 'value="realtor-intro" data-campaign="realtor-practice"')
        self.assertContains(report, 'value="reorder-point" data-campaign="logistics-practice"')
        self.assertContains(report, '첫 제출률')
        self.assertContains(report, 'value="logistics-practice"')
        self.assertContains(report, 'value="learning"')
        self.assertNotContains(report, 'value="social-practice"')
        self.assertNotContains(report, "external.example")
        guest = Client()
        for label, link in report.context["promotion_links"]:
            self.assertTrue(link.startswith("http://testserver/"))
            response = guest.get(link.removeprefix("http://testserver"))
            self.assertEqual(response.status_code, 200, label)
        self.assertContains(report, "?post=224485302550")
        self.assertContains(report, "?post=224375966307")
        self.assertContains(report, "?blog=realtor-post-224490657002")

    def test_guest_daily_activity_uses_selected_window_and_separate_run_counts(self):
        today = timezone.localdate()
        UserEvent.objects.create(event_type="confirmed_guest_visit_day", metadata={"returning": False})
        UserEvent.objects.create(event_type="confirmed_guest_visit_day", metadata={"returning": True})
        UserEvent.objects.create(event_type="guest_visit_day")
        code = "realtor-post-224490657002"
        UserEvent.objects.create(event_type="trial_start", metadata={"run": "tagged", "blog": code})
        UserEvent.objects.create(event_type="trial_first_answer", metadata={"run": "tagged"})
        UserEvent.objects.create(event_type="trial_first_answer", metadata={"run": "tagged"})
        self.client.force_login(self.owner)
        response = self.client.get(reverse("visit_stats"), {"funnel_end": today.isoformat(), "funnel_days": "30"})
        self.assertEqual(response.context["funnel_days"], 30)
        self.assertEqual(len(response.context["daily_guest_activity"]), 30)
        self.assertEqual(response.context["daily_guest_activity"][0], (today, 2, 1, 1, 1, 0))
        self.assertEqual(response.context["blog_run_rows"], [("네이버 대표 글 · 중개사무소 이전·폐업", [1, 1, 0, 0])])
        self.assertContains(response, "날짜별 확인 방문과 실제 풀이")

    def test_guest_visit_is_deduplicated_and_next_day_is_returning(self):
        landing = reverse("landing")
        confirm = reverse("confirm_guest_visit")
        today = timezone.localdate()
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(client.post(confirm).status_code, 403)
        self.assertEqual(client.get(confirm).status_code, 405)
        self.assertContains(client.get(landing), 'id="guest-visit-check"')
        token = client.cookies['csrftoken'].value
        events = UserEvent.objects.filter(event_type="confirmed_guest_visit_day", user__isnull=True)
        self.assertFalse(events.exists())
        self.assertEqual(client.post(confirm, HTTP_X_CSRFTOKEN=token, HTTP_USER_AGENT="ExampleBot").status_code, 204)
        self.assertFalse(events.exists())
        with patch("core.views.visit_stats.timezone.localdate", return_value=today - timedelta(days=1)):
            client.post(confirm, HTTP_X_CSRFTOKEN=token)
            client.post(confirm, HTTP_X_CSRFTOKEN=token)
        client.post(confirm, HTTP_X_CSRFTOKEN=token)
        client.post(confirm, HTTP_X_CSRFTOKEN=token)
        self.assertEqual(events.count(), 2)
        self.assertEqual(events.filter(metadata__returning=True).count(), 1)
        UserEvent.objects.create(event_type="guest_visit_day")
        self.client.force_login(self.owner)
        report = self.client.get(reverse("visit_stats"))
        self.assertEqual(report.context["guest_visits"], 2)
        self.assertEqual(report.context["legacy_guest_visits"], 1)

    def test_visit_is_unique_per_account_and_day(self):
        self.client.force_login(self.learner)
        self.client.get(reverse("landing"))
        self.client.get(reverse("mission_list"))
        self.assertEqual(DailyVisit.objects.filter(user=self.learner).count(), 1)

        second_browser = self.client_class()
        second_browser.force_login(self.learner)
        second_browser.get(reverse("landing"))
        self.assertEqual(DailyVisit.objects.filter(user=self.learner).count(), 1)
        self.assertEqual(DailyVisitTotal.objects.get(day=timezone.localdate()).count, 1)

    def test_owner_can_see_registered_members_and_selected_day_visitors(self):
        self.learner.email = "learner@example.com"
        self.learner.save(update_fields=["email"])
        DailyVisit.objects.create(user=self.learner, day=timezone.localdate())
        DailyVisitTotal.objects.create(day=timezone.localdate(), count=1)
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse("visit_stats"),
            {"day": timezone.localdate().isoformat()},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "가입 회원 목록")
        self.assertContains(response, "learner@example.com")
        self.assertContains(response, "방문 회원")

    def test_other_member_cannot_access_member_or_visitor_lists(self):
        self.client.force_login(self.learner)

        response = self.client.get(reverse("visit_stats"))

        self.assertEqual(response.status_code, 404)

    def test_new_day_and_account_switch_are_recorded(self):
        today = timezone.localdate()
        with patch("core.middleware.timezone.localdate", return_value=today - timedelta(days=1)):
            self.client.force_login(self.learner)
            self.client.get(reverse("landing"))
        self.client.get(reverse("landing"))
        self.assertEqual(DailyVisit.objects.filter(user=self.learner).count(), 2)
        another_learner = User.objects.create_user(username="another_learner")
        self.client.force_login(another_learner)
        self.client.get(reverse("landing"))
        self.assertEqual(DailyVisit.objects.filter(user=another_learner).count(), 1)
        self.assertEqual(DailyVisitTotal.objects.get(day=today).count, 2)

    def test_staff_and_unauthenticated_requests_are_not_counted(self):
        self.client.get(reverse("landing"))
        staff = User.objects.create_user(username="staff", is_staff=True)
        self.client.force_login(staff)
        self.client.get(reverse("landing"))
        self.assertEqual(DailyVisit.objects.count(), 0)

    def test_old_event_counts_are_labeled_as_partial_not_exact(self):
        yesterday = timezone.localdate() - timedelta(days=1)
        old_event = UserEvent.objects.create(user=self.learner, event_type="login")
        UserEvent.objects.filter(pk=old_event.pk).update(created_at=timezone.now() - timedelta(days=1))
        other = UserEvent.objects.create(user=self.learner, event_type="finish_mission")
        UserEvent.objects.filter(pk=other.pk).update(created_at=timezone.now() - timedelta(days=1))
        DailyVisit.objects.create(user=self.learner, day=timezone.localdate())
        DailyVisitTotal.objects.create(day=timezone.localdate(), count=1)

        rows = daily_visit_report(days=2)
        self.assertEqual(rows[0]["count"], 1)
        self.assertTrue(rows[0]["exact"])
        self.assertEqual(rows[1]["day"], yesterday)
        self.assertEqual(rows[1]["count"], 1)
        self.assertFalse(rows[1]["exact"])

    def test_anonymous_total_survives_member_deletion(self):
        self.client.force_login(self.learner)
        self.client.get(reverse("landing"))
        self.learner.delete()

        self.assertEqual(DailyVisit.objects.count(), 0)
        self.assertEqual(daily_visit_report(days=1)[0]["count"], 1)


@override_settings(VISITOR_STATS_OWNER_EMAIL="owner@example.com", VISIT_CLIENT_IP_HEADER="REMOTE_ADDR")
class VisitExclusionTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(username="owner", email="owner@example.com")
        EmailAddress.objects.create(user=self.owner, email="owner@example.com", verified=True)
        SocialAccount.objects.create(user=self.owner, provider="google", uid="owner")
        self.url = reverse("visit_stats")
        self.confirm = reverse("confirm_guest_visit")

    def register(self, client, address="8.8.8.8"):
        client.force_login(self.owner)
        client.get(self.url)
        return client.post(self.url, {"action": "exclude_current_ip"},
                           HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value, REMOTE_ADDR=address)

    def confirm_guest(self, client, address):
        client.get(reverse("landing"))
        return client.post(self.confirm, HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value,
                           REMOTE_ADDR=address, HTTP_USER_AGENT="Mozilla/5.0")

    def test_browser_only_exclusion_preserves_other_visitors_on_same_ip(self):
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        client.get(self.url)
        response = client.post(self.url, {"action": "exclude_this_browser"},
                               HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value, REMOTE_ADDR="8.8.8.8")
        self.assertEqual(response.status_code, 302)
        self.assertFalse(VisitIPExclusion.objects.exists())
        self.assertTrue(client.get(self.url).context["visit_browser_excluded"])
        client.post(reverse("account_logout"), HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.confirm_guest(client, "8.8.8.8")
        self.confirm_guest(client, "1.1.1.1")
        self.assertFalse(UserEvent.objects.filter(event_type="confirmed_guest_visit_day").exists())
        client.get(reverse("guest_practice"), {"blog": "realtor-post-224516463032"})
        self.assertFalse(UserEvent.objects.filter(event_type="blog_guest_arrival").exists())
        other = Client(enforce_csrf_checks=True)
        self.confirm_guest(other, "8.8.8.8")
        self.assertEqual(UserEvent.objects.filter(event_type="confirmed_guest_visit_day").count(), 1)
        client.force_login(self.owner)
        client.get(self.url)
        self.assertEqual(client.post(self.url, {"action": "clear_browser_exclusion"},
                         HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value).status_code, 302)
        self.assertFalse(client.get(self.url).context["visit_browser_excluded"])

    def test_browser_only_requires_owner_and_csrf(self):
        other = User.objects.create_user(username="other")
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.url, {"action": "exclude_this_browser"}).status_code, 404)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.owner)
        self.assertEqual(client.post(self.url, {"action": "exclude_this_browser"}).status_code, 403)

    def test_browser_only_trial_excludes_answers_and_saves_without_discarding_learning(self):
        from core.services.visit_stats import external_activity
        subject, _ = Subject.objects.get_or_create(code="realtor", defaults={"name": "공인중개사"})
        for index in range(5):
            Mission.objects.create(subject=subject, course="부동산학개론", external_id=f"excluded-{index}",
                title="Example", prompt="Example", question_type="choice_one", correct_answer="1",
                answer_schema="1|One\n2|Two\n3|Three\n4|Four\n5|Five", explanation="Explanation")
        client = Client()
        client.force_login(self.owner)
        client.post(self.url, {"action": "exclude_this_browser"})
        client.post(reverse("account_logout"))
        url = reverse("guest_practice")
        client.get(url, {"blog": "realtor-economics"})
        client.post(url, {"action": "start", "subject": "realtor", "course": "부동산학개론", "blog": "realtor-economics"})
        run = client.session["guest_practice"]["id"]
        for step in range(5):
            for action in ("answer", "next"):
                client.post(url, {"action": action, "step": step, "run_id": run, "answer": "2"})
        learner = User.objects.create_user(username="test-learner")
        client.force_login(learner)
        client.get(url)
        client.post(url, {"action": "save", "run_id": run})
        self.assertEqual(Attempt.objects.filter(user=learner).count(), 5)
        self.assertFalse(DailyVisit.objects.filter(user=learner).exists())
        event = UserEvent.objects.get(event_type="guest_practice_saved", user=learner)
        self.assertTrue(event.metadata["analytics_excluded"])
        self.assertFalse(external_activity(UserEvent.objects.filter(pk=event.pk)).exists())
        self.assertFalse(UserEvent.objects.filter(event_type__startswith="trial_").exists())
        self.assertFalse(UserEvent.objects.filter(event_type__startswith="blog_guest_").exists())

    def test_owner_ip_and_browser_survive_logout_and_network_change(self):
        client = Client(enforce_csrf_checks=True)
        self.assertEqual(self.register(client).status_code, 302)
        exclusion = VisitIPExclusion.objects.get()
        self.assertEqual(exclusion.ip_hash, visit_ip_hash("8.8.8.8"))
        self.assertNotIn("8.8.8.8", exclusion.ip_hash)
        cookie = client.cookies["visit_stats_exclusion"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        # Real logout preserves the separate opt-out cookie (Client.logout clears all cookies).
        response = client.post(reverse("account_logout"), HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        self.assertEqual(response.status_code, 302)
        self.confirm_guest(client, "1.1.1.1")
        self.assertFalse(UserEvent.objects.filter(event_type="confirmed_guest_visit_day").exists())
        self.confirm_guest(Client(enforce_csrf_checks=True), "8.8.8.8")
        self.assertFalse(UserEvent.objects.filter(event_type="confirmed_guest_visit_day").exists())
        self.confirm_guest(Client(enforce_csrf_checks=True), "9.9.9.9")
        event = UserEvent.objects.get(event_type="confirmed_guest_visit_day")
        self.assertEqual(event.metadata, {"returning": False})

    def test_clear_revokes_other_browser_cookies_and_preserves_history(self):
        first, second = Client(), Client()
        self.register(first)
        self.register(second, "1.1.1.1")
        self.register(first)  # Re-registering an address doesn't duplicate it.
        self.assertEqual(VisitIPExclusion.objects.count(), 2)
        historical = UserEvent.objects.create(event_type="confirmed_guest_visit_day", metadata={"returning": False})
        self.assertEqual(first.post(self.url, {"action": "clear_exclusions"}).status_code, 302)
        self.assertFalse(VisitIPExclusion.objects.exists())
        second.post(reverse("account_logout"))
        self.confirm_guest(second, "9.9.9.9")
        self.assertEqual(UserEvent.objects.filter(event_type="confirmed_guest_visit_day").count(), 2)
        self.assertTrue(UserEvent.objects.filter(pk=historical.pk).exists())

    def test_permissions_csrf_invalid_actions_and_unreadable_ip(self):
        self.assertEqual(self.client.post(self.url, {"action": "exclude_current_ip"}).status_code, 302)
        other = User.objects.create_user(username="other", email="owner@example.com", is_staff=True)
        self.client.force_login(other)
        self.assertEqual(self.client.post(self.url, {"action": "exclude_current_ip"}).status_code, 404)
        secure = Client(enforce_csrf_checks=True)
        secure.force_login(self.owner)
        self.assertEqual(secure.post(self.url, {"action": "exclude_current_ip"}).status_code, 403)
        self.client.force_login(self.owner)
        self.assertEqual(self.client.post(self.url, {"action": "unknown"}).status_code, 400)
        with override_settings(VISIT_CLIENT_IP_HEADER="HTTP_CF_CONNECTING_IP"):
            self.assertEqual(self.client.post(self.url, {"action": "exclude_current_ip"}).status_code, 400)
        self.assertFalse(VisitIPExclusion.objects.exists())

    def test_render_header_cannot_fall_back_to_shared_proxy_or_forged_xff(self):
        factory = RequestFactory()
        with override_settings(VISIT_CLIENT_IP_HEADER="HTTP_CF_CONNECTING_IP"):
            for header in ("", "broken", "10.0.0.1", "8.8.8.8, 1.1.1.1"):
                request = factory.get("/", REMOTE_ADDR="10.0.0.1", HTTP_CF_CONNECTING_IP=header,
                                      HTTP_X_FORWARDED_FOR="8.8.8.8")
                self.assertIsNone(visit_client_ip(request))
            self.assertEqual(visit_client_ip(factory.get("/", HTTP_CF_CONNECTING_IP="::ffff:8.8.8.8")), "8.8.8.8")
        self.assertEqual(visit_client_ip(factory.get("/", REMOTE_ADDR="1.1.1.1", HTTP_CF_CONNECTING_IP="8.8.8.8")), "1.1.1.1")

    def test_tampered_and_expired_cookies_do_not_exclude_visitors(self):
        client = Client(enforce_csrf_checks=True)
        client.cookies["visit_stats_exclusion"] = "forged"
        self.confirm_guest(client, "9.9.9.9")
        self.assertEqual(UserEvent.objects.filter(event_type="confirmed_guest_visit_day").count(), 1)
        client = Client(enforce_csrf_checks=True)
        self.register(client)
        client.post(reverse("account_logout"), HTTP_X_CSRFTOKEN=client.cookies["csrftoken"].value)
        with patch("django.core.signing.time.time", return_value=timezone.now().timestamp() + 366 * 86400):
            self.confirm_guest(client, "1.1.1.1")
        self.assertEqual(UserEvent.objects.filter(event_type="confirmed_guest_visit_day").count(), 2)
