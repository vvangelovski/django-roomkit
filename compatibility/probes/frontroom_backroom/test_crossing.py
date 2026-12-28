"""One record, from Backroom to a Wagtail page, and one form, from that page to Backroom."""

from django.test import TestCase
from django.urls import reverse
from tools.models import Request, Tool

from frontroom.testing import SiteChecks
from website.models import ContentPage


class CrossingTests(SiteChecks, TestCase):
    seeds = ["seed_website"]

    def setUp(self):
        super().setUp()
        home = ContentPage.objects.get(slug="home")
        home.body = [("tools", {"heading": "Tools"})]
        home.save_revision().publish()
        self.block = ContentPage.objects.get(slug="home").body[0].id
        self.drill = Tool.objects.create(name="Probe drill")

    def ask(self):
        return self.client.post("/", {"block": self.block, "tool": self.drill.pk, "name": "Visitor Vera"})

    def assertFromBackroom(self, response):
        names = [template.name or "" for template in response.templates]
        self.assertTrue(any(name.startswith("backroom/") for name in names), names)

    def test_both_directions(self):
        self.assertNotContains(self.client.get("/"), "Probe drill")
        self.assertEqual(self.ask().status_code, 422)
        self.assertFalse(Request.objects.exists())

        self.log_in("admin")
        address = reverse("admin:tools_tool_change", args=[self.drill.pk])
        self.assertTrue(address.startswith("/data/"))
        self.assertFromBackroom(self.client.get(address))
        self.assertEqual(self.client.post(address, {"name": "Probe drill", "is_listed": "on"}).status_code, 302)
        self.drill.refresh_from_db()
        self.assertTrue(self.drill.is_listed)

        self.client.logout()
        self.assertContains(self.client.get("/"), "Probe drill")
        self.assertEqual(self.ask().status_code, 302)
        self.assertEqual(Request.objects.get().tool, self.drill)

        self.log_in("admin")
        page = self.client.get(reverse("admin:tools_request_changelist"))
        self.assertFromBackroom(page)
        self.assertContains(page, "Probe drill for Visitor Vera")
