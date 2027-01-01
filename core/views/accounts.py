from datetime import timedelta

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.signals import user_logged_in
from django.dispatch import receiver
from django.utils import timezone
from django.contrib.auth.views import LoginView
from django.db import transaction
from django.shortcuts import redirect, render
from django.urls import reverse
from django.utils.http import url_has_allowed_host_and_scheme

from core.forms import SignupForm
from core.models import UserAccess
from core.services.analytics import record_event
from core.services import tax_clinic
from core.services.tax_clinic import pending_trial as pending_tax_clinic
from core.services.trial_analytics import pending_trial_save, track_trial


def trial_save_context(request, next_url):
    if next_url == reverse("tax_clinic") and pending_tax_clinic(request):
        run = request.session[tax_clinic.SESSION_KEY]
        case = tax_clinic.question(tax_clinic.review_case(run["answers"]))
        return {"tax_clinic_save_pending": True, "clinic_save_case": case}
    state = pending_trial_save(request)
    if not state or next_url != reverse("guest_practice"):
        return {}
    return {
        "trial_save_pending": True,
        "trial_first_pending": state.get("save_first_pending"),
        "trial_save_topic": state.get("practice_label"),
        "trial_pending_review_count": state.get("pending_review_count"),
        "trial_review_day": timezone.localdate() + timedelta(days=1),
    }


@receiver(user_logged_in, dispatch_uid="trial_auth_success")
def track_trial_login(sender, request, user, **kwargs):
    state = pending_trial_save(request)
    if state:
        track_trial(request, state, "auth_success", user=user)
    clinic = pending_tax_clinic(request)
    if clinic:
        track_trial(request, clinic, "auth_success", user=user)


def signup(request):
    next_url = request.POST.get("next", request.GET.get("next", ""))
    if not (next_url.startswith("/") and not next_url.startswith("//") and
            url_has_allowed_host_and_scheme(next_url, allowed_hosts={request.get_host()})):
        next_url = ""
    if request.user.is_authenticated:
        return redirect(next_url) if next_url else redirect("mission_list")

    if request.method == "POST":
        form = SignupForm(request.POST)

        if form.is_valid():
            with transaction.atomic():
                user = form.save()
                UserAccess.objects.create(user=user)
            login(
                request,
                user,
                backend="django.contrib.auth.backends.ModelBackend",
            )
            record_event(
                user,
                "signup",
                page="signup",
                metadata={"source": "signup_form"},
            )
            messages.success(request, "회원가입이 완료되었습니다. 바로 학습을 시작할 수 있습니다.")
            return redirect(next_url) if next_url else redirect("mission_list")
    else:
        form = SignupForm()

    return render(request, "registration/signup.html", {
        **trial_save_context(request, next_url),
        "form": form,
        "next": next_url,
        "social_login_providers": settings.SOCIAL_LOGIN_PROVIDERS,
    })


class AnalyticsLoginView(LoginView):
    def get_form(self, form_class=None):
        form = super().get_form(form_class)
        form.fields["username"].widget.attrs.update(autocomplete="username", placeholder="아이디를 입력해 주세요")
        form.fields["username"].widget.attrs.pop("autofocus", None)
        form.fields["password"].widget.attrs.update(autocomplete="current-password", placeholder="비밀번호를 입력해 주세요")
        if form.is_bound and form.errors:
            for field in form.fields.values():
                field.widget.attrs["aria-invalid"] = "true"
                field.widget.attrs["aria-describedby"] = "login-error"
        return form

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["social_login_providers"] = settings.SOCIAL_LOGIN_PROVIDERS
        context.update(trial_save_context(self.request, context.get("next")))
        if context.get("tax_clinic_save_pending"):
            track_trial(self.request, pending_tax_clinic(self.request), "auth_arrival")
        if context.get("trial_save_pending"):
            track_trial(self.request, pending_trial_save(self.request), "auth_arrival")

        return context

    def form_valid(self, form):
        response = super().form_valid(form)
        record_event(
            self.request.user,
            "login",
            page="login",
            metadata={"source": "login_form"},
        )
        return response
