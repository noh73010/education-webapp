from django.http import HttpResponse
from django.urls import reverse
from django.utils.html import escape
from django.views.decorators.http import require_safe
from django.views.generic import TemplateView


PUBLIC_PAGES = ("landing", "service_info", "study_examples", "realtor_study_kit", "reorder_point", "building_ratios", "land_zones", "land_readjustment", "content_sources", "privacy_info", "content_corrections")


class PublicSearchPage(TemplateView):
    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["canonical_url"] = self.request.build_absolute_uri(
            reverse(self.request.resolver_match.url_name)
        )
        return context


@require_safe
def ads_txt(request):
    return HttpResponse(
        "google.com, pub-7309766716223051, DIRECT, f08c47fec0942fa0\n",
        content_type="text/plain; charset=utf-8",
    )


@require_safe
def robots_txt(request):
    sitemap_url = request.build_absolute_uri(reverse("sitemap_xml"))
    return HttpResponse(
        f"User-agent: *\nAllow: /\nSitemap: {sitemap_url}\n",
        content_type="text/plain; charset=utf-8",
    )


# Only date substantive changes to the public text or its navigation. Do not
# substitute the request time, deployment time or a learner's activity here.
PUBLIC_REVISIONS = {
    "landing": "2026-12-30",
    "building_ratios": "2026-12-30",
    "study_examples": "2026-12-30",
    "reorder_point": "2026-12-30",
    "land_zones": "2026-12-30",
    "content_corrections": "2026-12-30",
    "civil-cancellation": "2026-12-30",
    "tax-installments": "2026-12-30",
}


@require_safe
def sitemap_xml(request):
    from core.services.study_topics import TOPICS

    def entry(key, path):
        location = escape(request.build_absolute_uri(path))
        revised = PUBLIC_REVISIONS.get(key)
        lastmod = f"<lastmod>{revised}</lastmod>" if revised else ""
        return f"<url><loc>{location}</loc>{lastmod}</url>"

    urls = "".join(entry(name, reverse(name)) for name in PUBLIC_PAGES)
    urls += "".join(entry(topic, reverse("study_topic", args=[topic])) for topic in TOPICS)
    return HttpResponse(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{urls}</urlset>",
        content_type="application/xml; charset=utf-8",
    )
