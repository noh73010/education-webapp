from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from core.models import UserEvent
from core.services.tax_entry_stats import EVENT, stage_counts


class TaxEntryTests(TestCase):
    def setUp(self):
        self.client.get(reverse("landing"))
        self.url = reverse("tax_entry_event")

    def send(self, stage, **headers):
        return self.client.post(self.url, {"stage": stage, "source": "home"},
                                HTTP_USER_AGENT="Mobile Safari", **headers)

    def test_distinct_days_and_server_verified_answer(self):
        for stage in ("home_prompt", "home_prompt", "home_open"):
            self.assertEqual(self.send(stage).status_code, 204)
        self.assertEqual(self.send("home_answer").status_code, 400)
        self.client.post(reverse("tax_clinic"), {"action":"start_answer", "answer":"1", "source":"home",
                         "surface":"home"}, HTTP_USER_AGENT="Mobile Safari")
        rows, _ = stage_counts(timezone.localdate(), timezone.localdate())
        self.assertEqual([n for _, n in rows][:3], [1, 1, 1])

    def test_opt_out_and_direct_arrival(self):
        self.send("home_prompt", HTTP_DNT="1")
        self.assertFalse(UserEvent.objects.filter(event_type=EVENT).exists())
        self.client.post(self.url, {"stage":"clinic_entry"}, HTTP_USER_AGENT="Mobile Safari")
        _, sources = stage_counts(timezone.localdate(), timezone.localdate())
        self.assertEqual(sources, [("direct", 1)])
