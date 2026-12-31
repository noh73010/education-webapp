from uuid import uuid4

from django.core import signing
from django.utils import timezone
from django.utils.crypto import salted_hmac

from core.models import UserEvent
from core.services.analytics import record_event
from core.services.visit_stats import is_visit_excluded, is_visit_stats_owner

TRIAL_SESSION_KEY = "guest_practice"
SOCIAL_PROVIDERS = {"google": "Google", "naver": "네이버"}
SOCIAL_STAGES = ("auth_provider_start", "auth_cancelled", "auth_error")
TAX_CAMPAIGN = "tax-split"
CAMPAIGN_SESSION_KEY = "tax_campaign_arrival"
UTM_SALT = "guest-practice-utm-v1"
UTM_SESSION = "guest_promotion_seed"
UTM_CHANNELS = {
    ("naver", "blog"): ("naver-blog", "네이버 블로그"),
    ("naver", "cafe"): ("naver-cafe", "네이버 카페"),
    ("naver", "organic"): ("naver-organic", "네이버 검색 표시"),
    ("google", "organic"): ("google-organic", "Google 검색 표시"),
    ("youtube", "social"): ("youtube", "유튜브"),
    ("instagram", "social"): ("instagram", "인스타그램"),
    ("kakao", "share"): ("kakao", "카카오톡"),
    ("community", "referral"): ("community", "커뮤니티"),
}
UTM_CAMPAIGN_LABELS = {
    "guest-five": "공인중개사·물류관리사",
    "realtor-practice": "공인중개사",
    "logistics-practice": "물류관리사",
}
UTM_CONTENT_LABELS = {
    "convenience": "가입 없이 시작",
    "variation": "기출변형 연습",
    "learning": "헷갈린 개념 확인",
}
UTM_CAMPAIGNS = UTM_CAMPAIGN_LABELS.keys()
UTM_CONTENTS = UTM_CONTENT_LABELS.keys()
UTM_SUBJECTS = {"realtor-practice": "realtor", "logistics-practice": "logistics"}


def promotion_entry_token(request):
    if request.method != "GET" or request.user.is_authenticated or excludes_trial_analytics(request, request.user):
        return ""
    channel = UTM_CHANNELS.get((request.GET.get("utm_source"), request.GET.get("utm_medium")))
    campaign = request.GET.get("utm_campaign")
    if not channel or campaign not in UTM_CAMPAIGNS:
        return ""
    attribution = {"channel": channel[0], "campaign": campaign}
    if request.GET.get("utm_content") in UTM_CONTENTS:
        attribution["content"] = request.GET["utm_content"]
    seed = request.session.get(UTM_SESSION)
    if not seed:
        seed = request.session[UTM_SESSION] = uuid4().hex
    day = timezone.localdate().isoformat()
    attribution["arrival"] = promotion_arrival_key(seed, attribution, day)
    attribution["day"] = day
    return signing.dumps(attribution, salt=UTM_SALT)


def promotion_arrival_key(seed, attrs, day):
    dimensions = (seed, day, attrs["channel"], attrs["campaign"], attrs.get("content", ""))
    return salted_hmac(UTM_SALT, "|".join(dimensions), algorithm="sha256").hexdigest()


def promotion_entry(request):
    token = request.POST.get("promotion_entry", "")
    if not token or len(token) > 400 or request.user.is_authenticated or excludes_trial_analytics(request, request.user):
        return None
    try:
        attrs = signing.loads(token, salt=UTM_SALT, max_age=7200)
    except signing.BadSignature:
        return None
    seed = request.session.get(UTM_SESSION)
    day = attrs.pop("day", None)
    if not seed or not day or attrs.get("arrival") != promotion_arrival_key(seed, attrs, day):
        return None
    return attrs


def record_promotion_arrival(promotion):
    if promotion and not UserEvent.objects.filter(
        event_type="trial_promotion_arrival", metadata__arrival=promotion["arrival"]
    ).exists():
        record_event(None, "trial_promotion_arrival", page="guest_practice", metadata=promotion)


def pending_trial_save(request):
    state = request.session.get(TRIAL_SESSION_KEY) or {}
    return state if state.get("id") and state.get("save_after_login") == state["id"] else None


def excludes_trial_analytics(request, user):
    return (is_visit_excluded(request) or is_visit_stats_owner(user)
            or request.headers.get("DNT") == "1" or request.headers.get("Sec-GPC") == "1")


def track_trial(request, state, stage, *, user=None, provider=None):
    user = user if user is not None else request.user
    if excludes_trial_analytics(request, user):
        return
    metadata = {
        "run": state["id"], "entry_mode": state.get("entry_mode", "daily"),
        "subject": state.get("subject", ""), "topic": state.get("topic", "general"),
        "experience": state.get("experience", "legacy"), "entry_source": state.get("entry_source", "unknown"),
    }
    if stage == "start" and state.get("campaign_arrival"):
        metadata["campaign_arrival"] = state["campaign_arrival"]
    if stage == "start" and state.get("blog"):
        # guest_practice has already matched the allowlisted recommendation
        # to the current selection and the recorded entry.
        metadata["blog"] = state["blog"]
    if state.get("promotion"):
        metadata["promotion"] = state["promotion"]
    if provider in SOCIAL_PROVIDERS:
        metadata["provider"] = provider
    if metadata["entry_mode"] == "short":
        metadata["question_count"] = len(state["questions"])
        record_event(user, "short_practice_" + stage, page="guest_practice", metadata=metadata)
    else:
        record_event(user, "trial_" + stage, page="guest_practice", metadata=metadata)


def tax_campaign_arrival(request, topic, source, campaign, *, landing=False):
    if (topic, source, campaign) != ("tax-installments", "naver", TAX_CAMPAIGN):
        return None
    if request.user.is_authenticated or excludes_trial_analytics(request, request.user):
        return None
    day = timezone.localdate().isoformat()
    marker = request.session.get(CAMPAIGN_SESSION_KEY) or {}
    if marker.get("day") == day:
        return marker["id"]
    if landing:
        arrival = uuid4().hex
        request.session[CAMPAIGN_SESSION_KEY] = {"day": day, "id": arrival}
        return arrival
    return None


def confirm_tax_campaign_arrival(request):
    arrival = tax_campaign_arrival(request, "tax-installments", "naver", request.POST.get("campaign"))
    if arrival and not UserEvent.objects.filter(event_type="trial_campaign_arrival", metadata__arrival=arrival).exists():
        record_event(None, "trial_campaign_arrival", page="study_topic",
                     metadata={"campaign": TAX_CAMPAIGN, "arrival": arrival})
