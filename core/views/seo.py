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


@require_safe
def sitemap_xml(request):
    urls = "".join(
        f"<url><loc>{escape(request.build_absolute_uri(reverse(name)))}</loc></url>"
        for name in PUBLIC_PAGES
    )
    from core.services.study_topics import TOPICS
    for topic in TOPICS:
        urls += f"<url><loc>{escape(request.build_absolute_uri(reverse('study_topic', args=[topic])))}</loc></url>"
    return HttpResponse(
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        f"{urls}</urlset>",
        content_type="application/xml; charset=utf-8",
    )
