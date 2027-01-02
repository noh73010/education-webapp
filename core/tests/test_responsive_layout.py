from django.contrib.staticfiles import finders
from django.template.loader import render_to_string
from django.test import SimpleTestCase


class ResponsiveLayoutTests(SimpleTestCase):
    def test_base_loads_responsive_styles_after_existing_styles(self):
        html = render_to_string("core/base.html")
        self.assertLess(html.index("core/theory.css"), html.index("core/responsive.css"))
        self.assertNotIn("user-scalable=no", html)

    def test_stylesheet_is_available(self):
        self.assertIsNotNone(finders.find("core/responsive.css"))
        self.assertIsNotNone(finders.find("core/logistics.css"))
        self.assertIsNotNone(finders.find("core/design_refinements.css"))

    def test_inline_glossary_terms_do_not_inherit_large_action_buttons(self):
        html = render_to_string("core/includes/concept_help.html", {
            "lessons": [{"term": "위치 정보와 피킹", "answer": "피킹은 물품을 꺼내는 작업입니다."}],
            "terms": {"피킹": "주문에 맞게 물품을 꺼내는 작업"},
        })
        self.assertIn('class="concept-help"', html)
        self.assertIn("core/concept_glossary.js", html)
        with open(finders.find("core/theory.css"), encoding="utf-8") as stylesheet:
            rule = stylesheet.read().split("button.lesson-term {", 1)[1].split("}", 1)[0]
        for declaration in ("min-height: 0;", "padding: 0;", "background: transparent;",
                            "box-shadow: none;", "text-decoration: underline dotted;"):
            self.assertIn(declaration, rule)
        with open(finders.find("core/style.css"), encoding="utf-8") as stylesheet:
            self.assertNotIn("button:not(.link-button):not(.mobile-menu-toggle)", stylesheet.read())

    def test_refinements_keep_mobile_theory_art_compact(self):
        html = render_to_string("core/base.html")
        self.assertLess(html.index("core/logistics.css"), html.index("core/design_refinements.css"))
        with open(finders.find("core/design_refinements.css"), encoding="utf-8") as stylesheet:
            css = stylesheet.read()
        self.assertIn(".theory-lesson-art { width: min(36%, 120px)", css)
        self.assertIn(".learning-empty-state", css)

    def test_logistics_theme_is_scoped_and_loaded_after_responsive_rules(self):
        html = render_to_string("core/base.html")
        self.assertLess(html.index("core/responsive.css"), html.index("core/logistics.css"))
        with open(finders.find("core/logistics.css"), encoding="utf-8") as stylesheet:
            css = stylesheet.read()
        self.assertIn("body.theme-logistics .coach-summary-action", css)
        self.assertIn("body.theme-logistics .course-chapter-row::before", css)
        self.assertIn("body.theme-logistics .cbt-choice-option", css)
        self.assertIn("--log-brand: var(--passstep-brand", css)
        self.assertNotIn("linear-gradient(", css)

    def test_learning_coach_colors_layout_and_reduced_motion_are_defined(self):
        path = finders.find("core/style.css")
        with open(path, encoding="utf-8") as stylesheet:
            css = stylesheet.read()
        self.assertIn(".home-primary-grid", css)
        self.assertIn(".coach-summary-action", css)
        self.assertIn(".coach-summary-warning", css)
        self.assertIn(".coach-summary-success", css)
        self.assertIn("prefers-reduced-motion", css)
