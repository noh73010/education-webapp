from datetime import date, datetime, time, timedelta
from ipaddress import ip_address

from allauth.account.models import EmailAddress
from allauth.socialaccount.models import SocialAccount
from django.conf import settings
from django.db.models import Count, Min, Q
from django.db.models.functions import TruncDate
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.models import DailyVisitTotal, UserEvent, VisitIPExclusion


def is_visit_stats_owner(user):
    owner_email = settings.VISITOR_STATS_OWNER_EMAIL
    return bool(
        owner_email
        and user.is_authenticated
        and user.is_active
        and EmailAddress.objects.filter(user=user, email__iexact=owner_email, verified=True).exists()
        and SocialAccount.objects.filter(user=user, provider="google").exists()
    )


def external_activity(queryset):
    """Exclude identified internal activity without deleting learning records or guessing anonymous visits."""
    owner_email = settings.VISITOR_STATS_OWNER_EMAIL
    if owner_email:
        queryset = queryset.exclude(user__email__iexact=owner_email)
    return queryset.filter(Q(metadata__analytics_excluded__isnull=True) | Q(metadata__analytics_excluded=False))


def daily_visit_report(end_day=None, days=30):
    """Exact visits since tracking started; older event counts are only lower bounds."""
    end_day = end_day or timezone.localdate()
    start_day = end_day - timedelta(days=days - 1)
    current_timezone = timezone.get_current_timezone()
    start_time = timezone.make_aware(datetime.combine(start_day, time.min), current_timezone)
    end_time = timezone.make_aware(datetime.combine(end_day + timedelta(days=1), time.min), current_timezone)
    first_tracked_day = DailyVisitTotal.objects.aggregate(first=Min("day"))["first"]

    exact_counts = dict(
        DailyVisitTotal.objects.filter(day__range=(start_day, end_day))
        .values_list("day", "count")
    )
    observed_counts = dict(
        external_activity(UserEvent.objects.filter(
            created_at__gte=start_time,
            created_at__lt=end_time,
            user__is_staff=False,
        ))
        .annotate(day=TruncDate("created_at", tzinfo=current_timezone))
        .values("day").annotate(total=Count("user_id", distinct=True))
        .values_list("day", "total")
    )
    rows = []
    for offset in range(days):
        day = end_day - timedelta(days=offset)
        exact = first_tracked_day is not None and day >= first_tracked_day
        rows.append({
            "day": day,
            "count": exact_counts.get(day, 0) if exact else observed_counts.get(day, 0),
            "exact": exact,
        })
    return rows


def parse_report_end_day(raw_value):
    if not raw_value:
        return timezone.localdate()
    try:
        parsed = date.fromisoformat(raw_value)
    except ValueError:
        return timezone.localdate()
    return min(parsed, timezone.localdate())


VISIT_EXCLUSION_COOKIE = "visit_stats_exclusion"
VISIT_EXCLUSION_SALT = "core.visit_stats.exclusion"
VISIT_EXCLUSION_MAX_AGE = 365 * 24 * 60 * 60
VISIT_BROWSER_ONLY_TOKEN = "browser-only"


def visit_client_ip(request):
    """Read only the deployment-selected single-address header, never an XFF list.

    Render edge supplies CF-Connecting-IP. Missing/invalid/private proxy addresses
    fail closed, so registering an address cannot exclude a shared internal proxy.
    """
    header = settings.VISIT_CLIENT_IP_HEADER
    try:
        address = ip_address(request.META.get(header, "").strip())
    except ValueError:
        return None
    if getattr(address, "ipv4_mapped", None):
        address = address.ipv4_mapped
    if header != "REMOTE_ADDR" and not address.is_global:
        return None
    return str(address)


def visit_ip_hash(address):
    return salted_hmac("core.visit_stats.ip", address, algorithm="sha256").hexdigest()


def browser_visit_excluded(request):
    token = request.get_signed_cookie(
        VISIT_EXCLUSION_COOKIE, default="", salt=VISIT_EXCLUSION_SALT,
        max_age=VISIT_EXCLUSION_MAX_AGE,
    )
    return token == VISIT_BROWSER_ONLY_TOKEN or bool(
        token.isdecimal() and len(token) < 19 and VisitIPExclusion.objects.filter(pk=int(token)).exists()
    )


def visit_exclusion_status(request):
    address = visit_client_ip(request)
    current_ip_excluded = bool(address and VisitIPExclusion.objects.filter(ip_hash=visit_ip_hash(address)).exists())
    return address, current_ip_excluded, browser_visit_excluded(request)


def is_visit_excluded(request):
    _, ip_excluded, browser_excluded = visit_exclusion_status(request)
    return ip_excluded or browser_excluded
