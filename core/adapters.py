from allauth.socialaccount.adapter import DefaultSocialAccountAdapter
from django.db import transaction
from django.contrib import messages
from django.shortcuts import redirect
from django.utils.http import url_has_allowed_host_and_scheme
from urllib.parse import urlencode
from allauth.core.exceptions import ImmediateHttpResponse
from allauth.socialaccount.providers.base import AuthError
from django.urls import reverse

from core.models import UserAccess
from core.services.analytics import record_event
from core.services.tax_clinic import pending_trial as pending_tax_clinic
from core.services.trial_analytics import SOCIAL_PROVIDERS, pending_trial_save, track_trial


class SocialAccountAdapter(DefaultSocialAccountAdapter):
    """Keep social signups consistent with the local signup flow."""

    def generate_state_param(self, state):
        request = self.request
        if request and request.resolver_match and request.resolver_match.url_name and request.method == "POST":
            provider = request.resolver_match.url_name.removesuffix("_login")
            target = state.get("next")
            trial = pending_tax_clinic(request) if target == reverse("tax_clinic") else (
                pending_trial_save(request) if target == reverse("guest_practice") else None
            )
            if provider in SOCIAL_PROVIDERS and trial and state.get("process") == "login":
                state["trial_run"] = trial["id"]
                track_trial(request, trial, "auth_provider_start", provider=provider)
        return super().generate_state_param(state)

    def save_user(self, request, sociallogin, form=None):
        with transaction.atomic():
            user = super().save_user(request, sociallogin, form)
            UserAccess.objects.get_or_create(user=user)

        record_event(
            user,
            "signup",
            page="social_signup",
            metadata={"source": sociallogin.account.provider},
        )
        return user

    def on_authentication_error(self, request, provider, error=None, exception=None, extra_context=None):
        state = (extra_context or {}).get("state") or {}
        target = state.get("next", "")
        if not (isinstance(target, str) and target.startswith("/") and not target.startswith("//")
                and url_has_allowed_host_and_scheme(target, allowed_hosts={request.get_host()})):
            target = ""
        cancelled = error == AuthError.CANCELLED
        trial = pending_tax_clinic(request) if target == reverse("tax_clinic") else pending_trial_save(request)
        provider_id = getattr(provider, "id", None)
        if provider_id in SOCIAL_PROVIDERS and trial and state.get("trial_run") == trial["id"]:
            track_trial(request, trial, "auth_cancelled" if cancelled else "auth_error", provider=provider_id)
        messages.info(request, "소셜 로그인을 취소했어요. 다시 로그인하거나 다른 방법을 선택해 주세요."
                      if cancelled else
                      "소셜 로그인을 완료하지 못했어요. 다시 시도하거나 다른 로그인 방법을 선택해 주세요.")
        destination = reverse("login") + ("?" + urlencode({"next": target}) if target else "")
        raise ImmediateHttpResponse(redirect(destination))

    def get_connect_redirect_url(self, request, socialaccount):
        return reverse("account_settings")
