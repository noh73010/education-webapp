from types import SimpleNamespace
from urllib.parse import parse_qs, urlencode, urlparse
from unittest.mock import patch

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount, SocialLogin
from django.contrib.auth import get_user_model
from django.test import RequestFactory, TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from core.adapters import SocialAccountAdapter
from core.forms import SocialSignupForm
from core.models import UserAccess, UserEvent
from core.services import tax_clinic
from core.services.trial_cohorts import trial_cohorts


User = get_user_model()
SOCIAL_PROVIDER_SETTINGS = {
    "SOCIAL_LOGIN_PROVIDERS": ("google", "naver", "kakao"),
    "SOCIALACCOUNT_PROVIDERS": {
        provider: {
            "APP": {"client_id": "test", "secret": "test", "key": ""}
        }
        for provider in ("google", "naver", "kakao")
    },
}


class SocialLoginTests(TestCase):
    def pending_sociallogin(self, email=""):
        email_addresses = []
        if email:
            email_addresses.append(
                EmailAddress(email=email, verified=True, primary=True)
            )
        return SocialLogin(
            user=User(username="", email=email),
            account=SocialAccount(provider="naver", uid="pending-naver-user"),
            email_addresses=email_addresses,
            provider=SocialAccountAdapter().get_provider(
                RequestFactory().get("/"), "naver"
            ),
        )

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_login_page_has_all_social_login_posts(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        for provider in ("google", "naver", "kakao"):
            self.assertContains(response, reverse(f"{provider}_login"))
        self.assertContains(response, 'method="post"', count=4)
        self.assertContains(response, "소셜 계정을 처음 연결하면 회원가입이 진행되고")

    @override_settings(
        SOCIAL_LOGIN_PROVIDERS=("google", "naver"),
        SOCIALACCOUNT_PROVIDERS=SOCIAL_PROVIDER_SETTINGS["SOCIALACCOUNT_PROVIDERS"],
    )
    def test_login_copy_does_not_advertise_unavailable_kakao(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, "간편 로그인")
        self.assertNotContains(response, "카카오")

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_signup_page_has_all_social_signup_posts(self):
        response = self.client.get(reverse("signup"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "간편 회원가입")
        self.assertContains(response, "소셜 계정을 처음 연결하면 회원가입이 진행되고")
        for provider in ("google", "naver", "kakao"):
            self.assertContains(response, reverse(f"{provider}_login"))
        self.assertContains(response, 'method="post"', count=4)

    @override_settings(
        **SOCIAL_PROVIDER_SETTINGS,
        ALLOWED_HOSTS=["127.0.0.1"],
    )
    def test_naver_login_uses_local_request_origin_for_callback(self):
        response = self.client.post(
            reverse("naver_login"),
            HTTP_HOST="127.0.0.1:8888",
        )

        self.assertEqual(response.status_code, 302)
        authorization_url = urlparse(response["Location"])
        query = parse_qs(authorization_url.query)
        self.assertEqual(authorization_url.netloc, "nid.naver.com")
        self.assertEqual(
            query["redirect_uri"],
            ["http://127.0.0.1:8888/accounts/naver/login/callback/"],
        )

    @override_settings(
        **SOCIAL_PROVIDER_SETTINGS,
        ALLOWED_HOSTS=["comhal-study.onrender.com"],
        SECURE_PROXY_SSL_HEADER=("HTTP_X_FORWARDED_PROTO", "https"),
    )
    def test_naver_login_uses_https_callback_behind_render_proxy(self):
        response = self.client.post(
            reverse("naver_login"),
            HTTP_HOST="comhal-study.onrender.com",
            HTTP_X_FORWARDED_PROTO="https",
        )

        self.assertEqual(response.status_code, 302)
        query = parse_qs(urlparse(response["Location"]).query)
        self.assertEqual(
            query["redirect_uri"],
            [
                "https://comhal-study.onrender.com/"
                "accounts/naver/login/callback/"
            ],
        )

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_duplicate_social_email_shows_connection_guidance_without_form(self):
        User.objects.create_user(
            username="existing-social-member",
            email="same@example.com",
        )
        session = self.client.session
        session["socialaccount_sociallogin"] = self.pending_sociallogin(
            "same@example.com"
        ).serialize()
        session.save()

        response = self.client.get(reverse("socialaccount_signup"))

        self.assertEqual(response.status_code, 200)
        self.assertTemplateUsed(response, "socialaccount/signup.html")
        self.assertContains(response, "이미 사용 중인 회원 정보예요")
        self.assertContains(response, "계정 관리 → 로그인 방법")
        self.assertNotContains(response, 'name="username"')
        self.assertNotContains(response, 'name="email"')

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_social_signup_fallback_does_not_accept_manual_account_fields(self):
        sociallogin = self.pending_sociallogin()
        form = SocialSignupForm(
            data={"username": "manual", "email": "manual@example.com"},
            sociallogin=sociallogin,
        )

        self.assertFalse(form.is_valid())
        self.assertIn("필요한 계정 정보를 받지 못했습니다", str(form.errors))

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_account_settings_offers_explicit_provider_connection(self):
        user = User.objects.create_user(username="connected-member")
        SocialAccount.objects.create(user=user, provider="google", uid="google-user")
        self.client.force_login(user)

        response = self.client.get(reverse("account_settings"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "로그인 방법")
        self.assertContains(response, "Google")
        self.assertContains(response, "연결됨")
        self.assertContains(response, "네이버 연결하기")
        self.assertContains(response, "/accounts/naver/login/?process=connect")

    def test_connected_provider_returns_to_account_settings(self):
        redirect_url = SocialAccountAdapter().get_connect_redirect_url(
            RequestFactory().get("/accounts/naver/login/callback/"),
            SimpleNamespace(provider="naver"),
        )

        self.assertEqual(redirect_url, reverse("account_settings"))

    @override_settings(SOCIAL_LOGIN_PROVIDERS=())
    def test_login_page_works_without_social_credentials(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "social-login-section")
        self.assertContains(response, 'name="username"')

    @override_settings(SOCIAL_LOGIN_PROVIDERS=())
    def test_signup_page_works_without_social_credentials(self):
        response = self.client.get(reverse("signup"))

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "social-login-section")
        self.assertContains(response, 'name="username"')

    @patch("allauth.socialaccount.adapter.DefaultSocialAccountAdapter.save_user")
    def test_social_signup_creates_access_and_signup_event(self, save_user):
        user = User.objects.create_user(username="social-user")
        save_user.return_value = user
        sociallogin = SimpleNamespace(
            account=SimpleNamespace(provider="google"),
        )

        result = SocialAccountAdapter().save_user(
            RequestFactory().get("/accounts/google/login/callback/"),
            sociallogin,
        )

        self.assertEqual(result, user)
        self.assertTrue(UserAccess.objects.filter(user=user).exists())
        self.assertTrue(
            UserEvent.objects.filter(
                user=user,
                event_type="signup",
                metadata__source="google",
            ).exists()
        )

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_cancel_and_invalid_state_keep_safe_guest_return_without_creating_account(self):
        from urllib.parse import urlencode
        before = User.objects.count()
        for provider in ('naver', 'google', 'kakao'):
            with self.subTest(provider=provider):
                start = self.client.post(reverse(f'{provider}_login')+'?'+urlencode({'next': '/practice/'}))
                state = parse_qs(urlparse(start['Location']).query)['state'][0]
                result = self.client.get(reverse(f'{provider}_callback'), {'state': state, 'error': 'access_denied'}, follow=True)
                self.assertEqual(result.status_code, 200)
                self.assertContains(result, '소셜 로그인을 취소했어요')
                self.assertEqual(result.context['next'], '/practice/')
                replay = self.client.get(reverse(f'{provider}_callback'), {'state': state, 'error': 'access_denied'}, follow=True)
                self.assertContains(replay, '소셜 로그인을 완료하지 못했어요')
        self.assertEqual(User.objects.count(), before)

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_cancelled_provider_reopens_clinic_login_with_the_result_intact(self):
        url = reverse("tax_clinic")
        run = {"id": "clinic-cancel", "version": tax_clinic.VERSION, "source": "home",
               "step": tax_clinic.EXERCISE_SIZE, "answers": [0, 1, 0], "pending_save": True}
        session = self.client.session
        session[tax_clinic.SESSION_KEY] = run
        session.save()

        start = self.client.post(reverse("google_login"), {"next": url})
        state = parse_qs(urlparse(start["Location"]).query)["state"][0]
        callback = self.client.get(reverse("google_callback"), {"state": state, "error": "access_denied"}, follow=True)
        self.assertContains(callback, "소셜 로그인을 취소했어요")
        self.assertContains(callback, "분납 체험으로 돌아가기")
        self.assertContains(self.client.get(url), "다시 볼 해설", count=1)
        self.assertEqual(self.client.session[tax_clinic.SESSION_KEY], run)
        self.assertTrue(UserEvent.objects.filter(event_type="trial_auth_cancelled",
                                                metadata__run=run["id"], metadata__provider="google").exists())

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_social_error_never_redirects_to_external_next(self):
        from urllib.parse import urlencode
        start = self.client.post(reverse('google_login')+'?'+urlencode({'next': '//example.com/'}))
        state = parse_qs(urlparse(start['Location']).query)['state'][0]
        result = self.client.get(reverse('google_callback'), {'state': state, 'error': 'access_denied'})
        self.assertEqual(result['Location'], reverse('login'))

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_pending_trial_distinguishes_verified_provider_callbacks_in_report(self):
        run = 'pending-review-test'
        session = self.client.session
        session['guest_practice'] = {'id': run, 'save_after_login': run}
        session.save()
        UserEvent.objects.create(event_type='trial_start', metadata={'run': run})

        for provider, error in (('google', 'access_denied'), ('google', 'access_denied'), ('naver', 'server_error')):
            started = self.client.post(reverse(f'{provider}_login'), {'next': reverse('guest_practice')})
            state = parse_qs(urlparse(started['Location']).query)['state'][0]
            self.client.get(reverse(f'{provider}_callback'), {'state': state, 'error': error})

        today = timezone.localdate()
        self.assertEqual(trial_cohorts(today, today)['social_rows'], [('Google', [1, 1, 0]), ('네이버', [1, 0, 1])])

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_provider_success_and_relogin_keep_guest_return_without_duplicate_user(self):
        for provider, name in (('google', 'GoogleOAuth2Adapter'), ('naver', 'NaverOAuth2Adapter')):
            email = f'verified-{provider}@example.com'
            adapter = f'allauth.socialaccount.providers.{provider}.views.{name}'
            for _ in range(2):
                self.client.logout()
                session = self.client.session
                session['guest_practice'] = {'id': provider, 'save_after_login': provider, 'save_first_pending': True}
                session.save()
                identity = SocialLogin(user=User(email=email), account=SocialAccount(provider=provider, uid='verified-audit-uid'),
                    email_addresses=[EmailAddress(email=email, verified=True, primary=True)],
                    provider=SocialAccountAdapter().get_provider(RequestFactory().get('/'), provider))
                start = self.client.post(reverse(f'{provider}_login'), {'next': reverse('guest_practice')})
                state = parse_qs(urlparse(start['Location']).query)['state'][0]
                with patch(f'{adapter}.get_access_token_data', return_value={'access_token': 'local-test-token'}), \
                        patch(f'{adapter}.complete_login', return_value=identity):
                    result = self.client.get(reverse(f'{provider}_callback'), {'state': state, 'code': 'local-test-code'})
                self.assertEqual(result.status_code, 302)
                self.assertEqual(result['Location'], reverse('guest_practice'))
                self.assertIn('_auth_user_id', self.client.session)
                self.assertTrue(self.client.session['guest_practice']['save_first_pending'])
            self.assertEqual(SocialAccount.objects.filter(provider=provider, uid='verified-audit-uid').count(), 1)
            self.assertEqual(User.objects.filter(email=email).count(), 1)

    @override_settings(**SOCIAL_PROVIDER_SETTINGS)
    def test_login_has_compact_accessible_fields_and_preserves_destination(self):
        response = self.client.get(reverse('login'), {'next': reverse('guest_practice')})
        self.assertContains(response, 'class="auth-panel"')
        self.assertContains(response, 'data-password-toggle')
        self.assertContains(response, 'autocomplete="username"')
        self.assertContains(response, 'autocomplete="current-password"')
        self.assertContains(response, 'name="next" value="' + reverse('guest_practice') + '"')
        self.assertNotContains(response, 'autofocus')
        self.assertContains(response, '합격한걸음 아이디로 로그인')

    def test_bad_login_retains_username_and_reports_error_in_panel(self):
        response = self.client.post(reverse('login'), {'username': 'not-a-real-user', 'password': 'wrong'})
        self.assertContains(response, 'id="login-error"')
        self.assertContains(response, 'role="alert"')
        self.assertContains(response, 'aria-invalid="true"')
        self.assertContains(response, 'aria-describedby="login-error"')
        self.assertContains(response, 'value="not-a-real-user"')
