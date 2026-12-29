from html.parser import HTMLParser
from xml.etree import ElementTree

from django.test import TestCase, override_settings
from django.urls import reverse
from core.models import UserEvent
from core.views.seo import PUBLIC_PAGES


class PublicDocument(HTMLParser):
    def __init__(self, response):
        super().__init__()
        self.links = set()
        self.headings = 0
        self.descriptions = []
        self.feed(response.content.decode())
        self.close()

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "a" and values.get("href"):
            self.links.add(values["href"])
        if tag == "h1":
            self.headings += 1
        if tag == "meta" and values.get("name") == "description":
            self.descriptions.append(values.get("content", ""))


class PublicSearchTests(TestCase):
    def test_discovered_pages_serve_distinct_public_html_without_scripts(self):
        civil = reverse("study_topic", args=["civil-cancellation"])
        tax = reverse("study_topic", args=["tax-installments"])
        examples = reverse("study_examples")
        urls = {
            examples: "대표 문제와 해설",
            reverse("reorder_point"): "하루 평균 수요량",
            reverse("land_zones"): "고도지구",
            reverse("content_corrections"): "정답 변경 여부",
            civil: "민법 제139조",
            tax: "지방세법 제118조",
        }
        sitemap = self.client.get(reverse("sitemap_xml"), secure=True)
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        entries = ElementTree.fromstring(sitemap.content).findall(ns + "url")
        revisions = {e.findtext(ns + "loc"): e.findtext(ns + "lastmod") for e in entries}
        descriptions = set()
        for path, explanation in urls.items():
            with self.subTest(path=path):
                canonical = "https://testserver" + path
                self.assertTrue(revisions.get(canonical))
                page = self.client.get(path, {"utm_source": "naver"}, secure=True)
                self.assertContains(page, explanation)
                self.assertContains(page, '<meta name="robots" content="index, follow">', count=1)
                self.assertNotIn("noindex", page.get("X-Robots-Tag", "").lower())
                self.assertContains(page, f'<link rel="canonical" href="{canonical}">', count=1)
                self.assertContains(page, f'property="og:url" content="{canonical}"', count=1)
                self.assertContains(page, 'property="og:title" content="', count=1)
                self.assertContains(page, 'property="og:description" content="', count=1)
                parsed = PublicDocument(page)
                self.assertEqual(parsed.headings, 1)
                self.assertEqual(len(parsed.descriptions), 1)
                self.assertTrue(parsed.descriptions[0].strip())
                descriptions.update(parsed.descriptions)
        self.assertEqual(len(descriptions), len(urls))
        for name, targets in (
            ("landing", [examples, civil, tax, reverse("reorder_point"), reverse("land_zones")]),
            ("study_examples", [civil, tax, reverse("reorder_point"), reverse("land_zones")]),
            ("building_ratios", [reverse("land_zones")]),
            ("content_sources", [reverse("content_corrections")]),
        ):
            self.assertTrue(set(targets) <= PublicDocument(self.client.get(reverse(name))).links, name)
        for fragment in ("contract", "inventory"):
            self.assertContains(self.client.get(examples), f'id="{fragment}"')
        self.assertContains(self.client.get(civil), f'href="{examples}#contract"')
        self.assertContains(self.client.get(reverse("reorder_point")), f'href="{examples}#inventory"')

    def test_default_home_preview_does_not_override_logistics_workbook(self):
        home = reverse("landing")
        default = self.client.get(home, secure=True)
        self.assertContains(default, 'property="og:title"', count=1)
        self.assertContains(default, 'property="og:description"', count=1)
        self.assertContains(default, f'property="og:url" content="https://testserver{home}"')
        special = self.client.get(home, {"workbook": "logistics"}, secure=True)
        self.assertContains(special, 'property="og:title"', count=1)
        self.assertContains(special, 'property="og:description"', count=1)
        self.assertContains(special, 'property="og:image"')
        self.assertNotContains(special, "공인중개사·물류관리사 무료 문제풀이")

    def test_public_quiz_and_practice_arrivals_are_separate(self):
        url = reverse("land_zones")
        campaign = "realtor-quiz-zones"
        self.client.head(url)
        self.assertFalse(UserEvent.objects.filter(event_type="blog_guest_quiz_arrival").exists())
        for _ in range(2):
            self.assertContains(self.client.get(url), f"?blog={campaign}")
        events = UserEvent.objects.filter(metadata__course=campaign)
        self.assertEqual(events.filter(event_type="blog_guest_quiz_arrival").count(), 1)

        self.assertEqual(events.filter(event_type="blog_guest_arrival").count(), 0)
        self.client.get(reverse("guest_practice"), {"blog": campaign})
        self.assertEqual(events.filter(event_type="blog_guest_arrival").count(), 1)
        self.assertContains(self.client.get(url, {"source": "naver"}), "?blog=realtor-land-zones")
        self.assertEqual(UserEvent.objects.filter(event_type="blog_guest_quiz_arrival", metadata__course="realtor-land-zones").count(), 1)
        self.assertEqual(events.filter(event_type="blog_guest_quiz_arrival").count(), 1)

    def test_law_quizzes_explain_practice_scope(self):
        for view, scope in (
            ("land_zones", "도시·군관리계획을 함께 다루는 단원"),
            ("land_readjustment", "도시개발사업의 시행 방식과 절차"),
        ):
            with self.subTest(view=view):
                response = self.client.get(reverse(view))
                self.assertContains(response, scope)
                self.assertContains(response, "무료 5문제 풀기")
                self.assertContains(response, "답을 제출하면 바로 정답과 해설")

    @override_settings(ALLOWED_HOSTS=["example.com", "testserver"])
    def test_public_pages_have_search_metadata(self):
        for name in PUBLIC_PAGES:
            with self.subTest(name=name):
                response = self.client.get(reverse(name), {"utm_source": "naver"}, HTTP_HOST="example.com")
                self.assertEqual(response.status_code, 200)
                self.assertContains(response, '<meta name="robots" content="index, follow">')
                self.assertContains(response, '<meta name="description" content="')
                self.assertContains(
                    response,
                    f'<link rel="canonical" href="http://example.com{reverse(name)}">',
                )
                self.assertContains(response, '<link rel="canonical"', count=1)

    def test_calculation_examples_point_to_distinct_followup_examples(self):
        examples = reverse("study_examples")
        for name, anchor, lesson in (("realtor_study_kit", "npv", "realtor-intro"),
                                     ("reorder_point", "eoq", "reorder-point")):
            page = self.client.get(reverse(name))
            self.assertContains(page, f'href="{examples}#{anchor}"')
            self.assertContains(self.client.get(examples), f'id="{anchor}"')
            self.assertContains(page, f'?lesson={lesson}')

    def test_login_is_not_marked_for_indexing(self):
        response = self.client.get(reverse("login"))

        self.assertContains(response, '<meta name="robots" content="noindex, nofollow">')
        self.assertNotContains(response, '<link rel="canonical"')

    @override_settings(ALLOWED_HOSTS=["example.com", "testserver"])
    def test_robots_points_to_sitemap(self):
        response = self.client.get(reverse("robots_txt"), HTTP_HOST="example.com")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("text/plain"))
        self.assertIn("Sitemap: http://example.com/sitemap.xml", response.content.decode())

    @override_settings(ALLOWED_HOSTS=["example.com", "testserver"])
    def test_sitemap_lists_only_public_pages(self):
        response = self.client.get(reverse("sitemap_xml"), HTTP_HOST="example.com")

        self.assertEqual(response.status_code, 200)
        self.assertTrue(response["Content-Type"].startswith("application/xml"))
        root = ElementTree.fromstring(response.content)
        namespace = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        locations = {
            node.text for node in root.findall(f"{namespace}url/{namespace}loc")
        }
        self.assertEqual(
            locations,
            {f"http://example.com{reverse(name)}" for name in (
                "landing", "service_info", "study_examples", "reorder_point", "building_ratios", "land_zones", "land_readjustment", "content_corrections",
                "content_sources", "privacy_info", "realtor_study_kit"
            )} | {f"http://example.com{reverse('study_topic', args=[code])}" for code in ("civil-cancellation", "public-law-bcr", "tax-installments")},
        )

    def test_realtor_quiz_links_guest_practice_without_login(self):
        response = self.client.get(reverse("realtor_study_kit"))
        self.assertContains(response, "<summary>정답과 풀이</summary>", count=3)
        self.assertContains(response, '?lesson=realtor-intro')
        self.assertContains(response, '?lesson=building-ratios')
        self.assertContains(self.client.get(reverse("landing")), reverse("realtor_study_kit"))
