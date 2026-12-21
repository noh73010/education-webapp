from collections import Counter
from datetime import timedelta
from urllib.parse import urlencode

from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Q
from django.db.models.functions import TruncDate
from django.conf import settings
from django.http import Http404, HttpResponse, HttpResponseBadRequest
from django.shortcuts import render, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.http import require_POST

from core.models import Attempt, DailyVisit, UserEvent, VisitIPExclusion
from core.services.analytics import record_event
from core.services.guest_focus import trial_funnel
from core.services.trial_analytics import (
    TAX_CAMPAIGN, TRIAL_SESSION_KEY, UTM_CHANNELS, UTM_CAMPAIGN_LABELS, UTM_CONTENT_LABELS, confirm_tax_campaign_arrival, promotion_entry,
    record_promotion_arrival, track_trial,
)
from core.services.tax_entry_stats import stage_counts
from core.services.trial_cohorts import home_resume_summary, promotion_arrival_summary, tax_campaign_summary, trial_cohorts
from core.views.guest_practice import BLOG_COURSES, BLOG_REPORT_LABELS, SIZE
from core.services.blog_practice_catalog import ARTICLE_POSTS
from core.services.visit_stats import (
    daily_visit_report, is_visit_stats_owner, parse_report_end_day,
    is_visit_excluded, visit_exclusion_status, visit_ip_hash, external_activity,
    VISIT_EXCLUSION_COOKIE, VISIT_EXCLUSION_SALT, VISIT_EXCLUSION_MAX_AGE, VISIT_BROWSER_ONLY_TOKEN,
)


def promotion_links(request):
    """Only offer destinations already supported by the public practice flow."""
    examples = (
        ("realtor-post-224485302550", "land_readjustment", "224485302550"),
        ("logistics-post-224375966307", "reorder_point", "224375966307"),
    )
    yield "네이버 · 세법 분납 조건 비교 3문제", request.build_absolute_uri(reverse("tax_clinic") + "?source=naver")
    yield "네이버 · 세법 분납 실험", request.build_absolute_uri(
        reverse("study_topic", args=["tax-installments"]) + "?" + urlencode({"source": "naver", "campaign": TAX_CAMPAIGN})
    )
    practice = ("realtor-naver-fees", "realtor-naver-assistant", "realtor-post-224490657002",
                "realtor-post-224516463032", "realtor-post-224518112460", *ARTICLE_POSTS)
    for code, view, post in examples:
        yield BLOG_REPORT_LABELS[code], request.build_absolute_uri(
            reverse(view) + "?" + urlencode({"post": post})
        )
    for code in practice:
        yield BLOG_REPORT_LABELS[code], request.build_absolute_uri(
            reverse("guest_practice") + "?" + urlencode({"blog": code})
        )


def channel_links(request):
    for (source, medium), (_, label) in UTM_CHANNELS.items():
        params = {"utm_source": source, "utm_medium": medium, "utm_campaign": "guest-five"}
        yield label, request.build_absolute_uri(reverse("guest_practice") + "?" + urlencode(params))


@never_cache
@require_POST
@csrf_protect
def confirm_guest_visit(request):
    if (request.user.is_authenticated or not request.COOKIES.get(settings.CSRF_COOKIE_NAME)
            or is_visit_excluded(request)
            or request.headers.get("Sec-GPC") == "1" or request.headers.get("DNT") == "1"
            or any(term in request.headers.get("User-Agent", "").lower()
                   for term in ("bot", "crawler", "spider", "preview", "curl", "headless"))):
        return HttpResponse(status=204)
    day = timezone.localdate().isoformat()
    marker = "confirmed_guest_visit_day"
    previous = request.session.get(marker)
    if previous != day and record_event(None, marker, metadata={"returning": bool(previous)}):
        request.session[marker] = day
    confirm_tax_campaign_arrival(request)
    record_promotion_arrival(promotion_entry(request))
    resume_id = request.POST.get("resume")
    if resume_id:
        state = request.session.get(TRIAL_SESSION_KEY) or {}
        if state.get("id") == resume_id and state["step"] < SIZE:
            track_trial(request, state, "home_resume_offered")
    return HttpResponse(status=204)


def next_day_review_counts(start_day, end_day):
    counts = Counter()
    saves = external_activity(UserEvent.objects.filter(
        event_type="guest_practice_saved", user__isnull=False,
        metadata__course__in=tuple(BLOG_COURSES),
        created_at__date__range=(start_day, min(end_day, timezone.localdate() - timedelta(days=1))),
    )).values_list("user_id", "created_at", "metadata")
    for user_id, saved_at, metadata in saves.iterator():
        missions = metadata.get("review_missions")
        if missions and Attempt.objects.valid_for_learning().filter(
            user_id=user_id, mission_id__in=missions,
            created_at__date=timezone.localtime(saved_at).date() + timedelta(days=1),
        ).exclude(submitted_answer="").exists():
            counts[metadata["course"]] += 1
    return counts


@login_required
@never_cache
@csrf_protect
def visit_stats(request):
    if not is_visit_stats_owner(request.user):
        raise Http404

    address, ip_excluded, browser_excluded = visit_exclusion_status(request)
    if request.method == "POST":
        action = request.POST.get("action")
        response = redirect("visit_stats")
        if action in ("exclude_current_ip", "exclude_this_browser"):
            if action == "exclude_current_ip" and not address:
                return HttpResponseBadRequest("접속 IP를 확인할 수 없습니다. 제외 설정은 변경하지 않았습니다.")
            token = VISIT_BROWSER_ONLY_TOKEN
            if action == "exclude_current_ip":
                exclusion, _ = VisitIPExclusion.objects.get_or_create(ip_hash=visit_ip_hash(address))
                token = str(exclusion.pk)
            response.set_signed_cookie(
                VISIT_EXCLUSION_COOKIE, token, salt=VISIT_EXCLUSION_SALT,
                max_age=VISIT_EXCLUSION_MAX_AGE, httponly=True,
                secure=request.is_secure() or settings.SESSION_COOKIE_SECURE, samesite="Lax",
            )
        elif action == "clear_browser_exclusion":
            response.delete_cookie(VISIT_EXCLUSION_COOKIE, samesite="Lax")
        elif action == "clear_exclusions":
            VisitIPExclusion.objects.all().delete()
            response.delete_cookie(VISIT_EXCLUSION_COOKIE, samesite="Lax")
        else:
            return HttpResponseBadRequest("잘못된 제외 설정입니다.")
        return response

    end_day = parse_report_end_day(request.GET.get("before"))
    selected_day = parse_report_end_day(request.GET.get("day"))
    rows = daily_visit_report(end_day=end_day)
    daily_visitors = (
        DailyVisit.objects
        .filter(day=selected_day)
        .select_related("user")
        .order_by("user__username")
    )
    User = get_user_model()
    member_page = Paginator(
        User.objects.only(
            "username", "email", "date_joined", "last_login", "is_active", "is_staff"
        ).order_by("-date_joined"),
        50,
    ).get_page(request.GET.get("member_page"))
    funnel_days = {"7": 7, "14": 14, "30": 30}.get(request.GET.get("funnel_days"), 14)
    funnel_end = parse_report_end_day(request.GET.get("funnel_end") or request.GET.get("before"))
    funnel_start = funnel_end - timedelta(days=funnel_days - 1)
    stages = ("quiz_arrival", "arrival", "start", "first_answer", "complete", "login_click", "login", "saved")
    guest_visits = UserEvent.objects.filter(event_type="confirmed_guest_visit_day", created_at__date__range=(funnel_start, funnel_end))
    legacy_guest_visits = UserEvent.objects.filter(
        event_type="guest_visit_day", created_at__date__range=(funnel_start, funnel_end),
    )
    counts = {(row["metadata__course"], row["event_type"]): row["total"] for row in
              UserEvent.objects.filter(
                  created_at__date__range=(funnel_start, funnel_end),
                  event_type__in=[f"blog_guest_{stage}" for stage in stages],
              ).values("metadata__course", "event_type").annotate(total=Count("pk"))}
    tax_stages, tax_sources = stage_counts(funnel_start, funnel_end)
    reviews = next_day_review_counts(funnel_start, funnel_end)
    cohorts = trial_cohorts(funnel_start, funnel_end)
    daily_guests = {row["day"]: (row["total"], row["returns"]) for row in
                    guest_visits.annotate(day=TruncDate("created_at")).values("day")
                    .annotate(total=Count("pk"), returns=Count("pk", filter=Q(metadata__returning=True)))}
    daily_activity = []
    for offset in range(funnel_days):
        day = funnel_end - timedelta(days=offset)
        visits, returns = daily_guests.get(day, (0, 0))
        daily_activity.append((day, visits, returns, *cohorts["daily_rows"].get(day, [0, 0, 0])))
    return render(request, "core/visit_stats.html", {
        "tax_stages": tax_stages, "tax_sources": tax_sources,
        "rows": rows,
        "visit_client_ip": address,
        "visit_ip_excluded": ip_excluded,
        "visit_browser_excluded": browser_excluded,
        "visit_exclusion_count": VisitIPExclusion.objects.count(),
        "trial_funnel": trial_funnel(funnel_start, funnel_end),
        "trial_cohorts": cohorts,
        "daily_guest_activity": daily_activity,
        "blog_run_rows": [(BLOG_REPORT_LABELS.get(code, BLOG_COURSES[code]), counts)
                          for code, counts in cohorts["blog_rows"] if code in BLOG_COURSES],
        "promotion_arrivals": promotion_arrival_summary(funnel_start, funnel_end),
        "tax_campaign": tax_campaign_summary(funnel_start, funnel_end),
        "home_resume": home_resume_summary(funnel_start, funnel_end),
        "logged_in_learners": User.objects.filter(last_login__isnull=False, is_staff=False).exclude(email__iexact=settings.VISITOR_STATS_OWNER_EMAIL).count(),
        "funnel_days": funnel_days,
        "funnel_start": funnel_start,
        "funnel_end": funnel_end,
        "guest_visits": guest_visits.count(),
        "legacy_guest_visits": legacy_guest_visits.count(),
        "guest_returns": guest_visits.filter(metadata__returning=True).count(),
        "blog_rows": [(BLOG_REPORT_LABELS.get(code, name), [counts.get((code, f"blog_guest_{stage}"), 0) for stage in stages] + [reviews[code]])
                      for code, name in BLOG_COURSES.items()],
        "promotion_links": list(promotion_links(request)),
        "channel_links": list(channel_links(request)),
        "campaign_types": UTM_CAMPAIGN_LABELS.items(),
        "campaign_content_types": UTM_CONTENT_LABELS.items(),
        "today": daily_visit_report(days=1)[0],
        "yesterday": daily_visit_report(end_day=parse_report_end_day(None) - timedelta(days=1), days=1)[0],
        "selected_day": selected_day,
        "daily_visitors": daily_visitors,
        "member_page": member_page,
        "older_end_day": (rows[-1]["day"] - timedelta(days=1)).isoformat(),
        "newer_end_day": min(rows[0]["day"] + timedelta(days=30), parse_report_end_day(None)).isoformat(),
        "has_newer": rows[0]["day"] < parse_report_end_day(None),
    })
