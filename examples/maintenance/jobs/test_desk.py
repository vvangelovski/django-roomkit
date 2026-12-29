import os
import unittest
from pathlib import Path
from unittest.mock import patch

from django import forms
from django.test import LiveServerTestCase, TestCase

from .models import Event, Repair
from .tests import Fixture, command, headers


class Desk(Fixture, TestCase):
    def test_boundary(self):
        url = "/desk/records"
        self.assertEqual(self.client.get(url).status_code, 401)
        response = self.client.get(url, headers=headers)
        self.assertIn("no-store", response["Cache-Control"])
        (row,) = response.json()["records"]
        self.assertEqual(row["title"], "Press 7")
        self.assertEqual([op["key"] for op in row["operations"]], ["inspect"])
        self.assertNotIn("manager", row)
        other = self.client.get(url, headers={"Authorization": "Bearer other"}).json()
        self.assertEqual([r["title"] for r in other["records"]], ["Press 8"])

        def post(body, token="demo"):
            return self.client.post(
                f"{url}/{self.job.pk}",
                body,
                content_type="application/json",
                headers={"Authorization": "Bearer " + token},
            ).status_code

        payload = dict(action="inspect", version=1, revision=1, data={"notes": "Check"})
        self.assertEqual(post(payload, "other"), 404)
        self.assertEqual(post(payload, "lead"), 403)
        self.assertEqual(post(payload | {"workspace": "south"}), 400)
        self.assertEqual(post(payload | {"version": True}), 400)
        self.assertEqual(post(payload | {"version": 2}), 409)
        self.assertEqual(post(payload | {"data": {"notes": "   "}}), 422)
        self.assertEqual(post(payload | {"data": {"notes": "OK", "tech": "1"}}), 422)
        self.assertFalse(Event.objects.exists())
        self.assertEqual(post(payload), 200)
        self.assertEqual(post(payload), 409)
        self.assertEqual(Event.objects.count(), 1)

    def test_client_has_no_workflow_names(self):
        client = Path(__file__).with_name("desk.html").read_text().lower()
        for name in (
            "inspect",
            "approve",
            "request_repair",
            "priority",
            "urgent",
            "technician",
            "manager",
            "fieldroom",
            "engineroom",
        ):
            self.assertNotIn(name, client)


@unittest.skipUnless(os.getenv("BROWSER"), "Run verify.sh")
class DeskBrowser(Fixture, LiveServerTestCase):
    def test_live_discovery(self):
        from playwright.sync_api import sync_playwright

        self.accepted(command())
        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))

            def open_manager(width):
                page = browser.new_page(viewport={"width": width, "height": 800})
                page.set_default_timeout(6000)
                page.goto(self.live_server_url + "/desk/")
                page.get_by_text("No actions available.").wait_for()
                page.get_by_label("View as").select_option(label="Manager")
                page.get_by_role("button", name="Approve").wait_for()
                return page

            page = open_manager(390)
            stale = open_manager(1280)
            self.assertEqual(page.locator("option[value=expedite]").count(), 0)
            # Change the actual server form while both clients are running.
            extra = forms.ChoiceField(
                choices=[("expedite", "Same shift"), ("normal", "Normal")]
            )
            with patch.dict(Repair.base_fields, priority=extra):
                page.get_by_role("button", name="Refresh").click()
                page.locator("option[value=expedite]").wait_for(state="attached")
                page.get_by_label("Priority").select_option(label="Same shift")
                page.get_by_label("Reason").fill("Replace belt")
                page.get_by_role("button", name="Request repair").click()
                page.get_by_text("REVISION 3").wait_for()
            stale.get_by_role("button", name="Approve").click()
            stale.get_by_text("The form or record changed.", exact=False).wait_for()
            self.assertEqual(stale.locator("form").count(), 0)
            page.get_by_label("View as").select_option(label="Technician")
            page.get_by_label("Notes").fill("Belt replaced")
            page.get_by_role("button", name="Inspect").click()
            page.get_by_text("REVISION 4").wait_for()
            stale.get_by_role("button", name="Refresh").click()
            stale.get_by_role("button", name="Approve").click()
            stale.get_by_text("REVISION 5").wait_for()
            self.assertEqual(stale.locator("form").count(), 0)
            stale.get_by_label("View as").select_option(label="Other workshop")
            stale.get_by_text("Press 8").wait_for()
            self.assertEqual(stale.get_by_text("Press 7").count(), 0)
            browser.close()
        self.assertEqual(
            Event.objects.get(action="request_repair").priority, "expedite"
        )
        self.assertEqual(
            list(Event.objects.order_by("pk").values_list("action", flat=True)),
            ["inspect", "request_repair", "inspect", "approve"],
        )
        self.job.refresh_from_db()
        self.assertEqual((self.job.state, self.job.revision), ("closed", 5))
