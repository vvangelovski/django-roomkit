"""Opt-in tests run against pinned optional packages and all three adapters."""

import os
import unittest
from io import BytesIO
from unittest.mock import patch

from django.conf import settings
from django.db import transaction
from django.test import LiveServerTestCase, TransactionTestCase, override_settings
from .tests import Fixture, command, headers
from .models import Event, Job

if not settings.LAB_ROOMS:
    raise unittest.SkipTest("Run with LAB_ROOMS=1")

from PIL import Image
from mailroom.api import observe, work
from mailroom.models import Delivery, Plan
from storeroom.models import Upload, Revision
from .models import Evidence, Notice


def sample():
    output = BytesIO()
    Image.new("RGB", (12, 8), "navy").save(output, "PNG")
    return output.getvalue()


class Integration(Fixture, TransactionTestCase):
    def setUp(self):
        super().setUp()
        self.cmd = command()
        self.upload = f"/evidence/{self.job.pk}/1/{self.cmd['command_id']}"
        self.data = sample()

    def stage(self):
        response = self.client.put(
            self.upload, self.data, content_type="image/png", headers=headers
        )
        self.assertEqual(response.status_code, 200)
        token = response.json()["token"]
        self.cmd["answers"]["photo_token"] = token
        return token

    def test_rollback_replay_and_download(self):
        token = self.stage()
        self.assertEqual(self.stage(), token)
        with transaction.atomic():
            self.assertEqual(self.send(self.cmd).status_code, 200)
            self.assertEqual(Revision.objects.count(), 1)
            self.assertEqual(Delivery.objects.count(), 1)
            transaction.set_rollback(True)
        self.assertFalse(
            Plan.objects.exists() or Revision.objects.exists() or Event.objects.exists()
        )
        self.assertEqual(Upload.objects.get().state, "stored")
        self.assertEqual(work(), {"expired": 0})
        self.accepted(self.cmd)
        evidence = Evidence.objects.get()
        rev = Revision.objects.get()
        self.assertEqual(rev.upload.author, str(self.tech))
        delivery = Delivery.objects.get()
        self.assertEqual(delivery.payload["photo"]["digest"], rev.upload.digest)
        self.assertNotIn("notes", delivery.payload)
        self.assertEqual(work()["accepted"], 1)
        self.assertEqual(work(), {"expired": 0})
        self.assertEqual(Notice.objects.get().recipient, self.lead)
        path = f"/desk/records/{self.job.pk}/evidence/{evidence.event_id}"
        self.assertEqual(
            self.client.get(
                path, headers={"Authorization": "Bearer other"}
            ).status_code,
            404,
        )
        response = self.client.get(path, headers={"Authorization": "Bearer lead"})
        self.assertEqual(b"".join(response.streaming_content), self.data)
        from storeroom.lifecycle import withdraw

        withdraw("north", token, "staff", apply=True)
        self.assertEqual(self.client.get(path, headers=headers).status_code, 404)

    def test_local_receipt_after_lost_reply(self):
        from .rooms import Receiver

        self.accepted(self.cmd)
        deliver = Receiver.deliver

        def lose_reply(receiver, message):
            deliver(receiver, message)
            raise TimeoutError

        with patch.object(Receiver, "deliver", lose_reply):
            self.assertEqual(work()["accepted"], 1)
        self.assertEqual(work(), {"expired": 0})
        self.assertEqual(Notice.objects.count(), 1)
        self.assertEqual(Delivery.objects.get().attempts, 1)

    def test_wrong_order_and_reassignment(self):
        self.assertEqual(
            self.client.put(self.upload, b"bad", headers=headers).status_code, 400
        )
        self.assertEqual(
            self.client.put(
                self.upload, self.data, headers={"Authorization": "Bearer lead"}
            ).status_code,
            404,
        )
        self.stage()
        second = Job.objects.create(
            shop="north", asset="Other", tech=self.tech, manager=self.lead
        )
        response = self.client.post(
            f"/fieldroom/v1/resources/orders/{second.pk}/actions/inspect",
            self.cmd,
            content_type="application/json",
            headers=headers,
        )
        self.assertEqual(response.status_code, 422)
        Job.objects.filter(pk=self.job.pk).update(tech=self.lead, revision=2)
        self.assertEqual(self.send(self.cmd).status_code, 404)
        self.assertFalse(
            Event.objects.exists() or Revision.objects.exists() or Plan.objects.exists()
        )

    def test_outage_after_acceptance(self):
        from .rooms import Receiver

        deliver = Receiver.deliver

        def lose_reply(receiver, message):
            deliver(receiver, message)
            raise TimeoutError

        self.stage()
        self.accepted(self.cmd)
        with (
            patch.object(Receiver, "deliver", lose_reply),
            patch.object(Receiver, "observed", side_effect=ConnectionError),
        ):
            self.assertEqual(work()["unknown"], 1)
            self.assertEqual(
                list(observe("north", apply=True))[0]["status"], "unavailable"
            )
        self.assertEqual(work(), {"expired": 0})
        self.assertEqual(Notice.objects.count(), 1)
        self.assertEqual(Delivery.objects.get().state, "unknown")
        self.assertEqual(list(observe("north", apply=True))[0]["status"], "confirmed")
        self.assertEqual(Delivery.objects.get().state, "accepted")
        self.assertEqual(Delivery.objects.get().attempts, 1)


@unittest.skipUnless(os.getenv("BROWSER"), "Run verify-rooms.sh")
@override_settings(LAB_DELIVER=True)
class PhotoBrowser(Fixture, LiveServerTestCase):
    def test_offline_photo(self):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context()
            page = ctx.new_page()
            page.set_default_timeout(7000)
            page.goto(self.live_server_url)
            page.get_by_text("Ready", exact=True).wait_for()
            page.locator("textarea").fill("Loose belt")
            page.locator("input[type=file]").set_input_files(
                {"name": "photo.png", "mimeType": "image/png", "buffer": sample()}
            )
            ctx.set_offline(True)
            page.locator("button").click()
            page.get_by_text("Pending on this device").wait_for()
            page.reload()
            page.get_by_text("Photo saved with this submission").wait_for()
            page.evaluate("""() => {
                const send = window.fetch;
                window.fetch = async (...args) => {
                    const result = await send(...args);
                    if (args[1]?.method === 'POST' && result.ok) {
                        window.fetch = send;
                        window.lost = true;
                        throw Error('lost acknowledgement');
                    }
                    return result;
                };
            }""")
            ctx.set_offline(False)
            page.get_by_role("button", name="Retry inspection").click()
            page.wait_for_function("window.lost === true")
            page.get_by_role("button", name="Retry inspection").click()
            page.get_by_text("Inspection accepted").wait_for()
            page.goto(self.live_server_url + "/desk/")
            page.get_by_label("View as").select_option(label="Manager")
            page.get_by_role("button", name="Approve").wait_for()
            page.get_by_text("Dispatch · Delivered locally").wait_for()
            with page.expect_download() as download:
                page.get_by_role("button", name="Download", exact=False).click()
            self.assertEqual(download.value.path().read_bytes(), sample())
            browser.close()
        self.assertEqual(Notice.objects.count(), 1)
        self.assertEqual(Revision.objects.count(), 1)

    def test_two_orders(self):
        from playwright.sync_api import sync_playwright

        Job.objects.create(
            shop="north", asset="Press 9", tech=self.tech, manager=self.lead
        )
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            ctx = browser.new_context()
            page = ctx.new_page()
            page.set_default_timeout(7000)
            page.goto(self.live_server_url)
            page.get_by_text("Ready", exact=True).wait_for()
            ctx.set_offline(True)
            for title in ("Press 7", "Press 9"):
                page.get_by_label("Assignment").select_option(label=title)
                page.locator("textarea").fill(title)
                page.locator("input[type=file]").set_input_files(
                    {"name": "a.png", "mimeType": "image/png", "buffer": sample()}
                )
                page.locator("button").click()
                page.get_by_text("Pending on this device").wait_for()
            page.reload()
            page.get_by_text("Pending on this device").wait_for()
            self.assertEqual(page.evaluate("queue.list().then(rows=>rows.length)"), 2)
            ctx.set_offline(False)
            for title in ("Press 9", "Press 7"):
                page.get_by_label("Assignment").select_option(label=title)
                self.assertEqual(page.locator("textarea").input_value(), title)
                page.locator("button").click()
                page.get_by_text("Inspection accepted").wait_for()
            self.assertEqual(page.evaluate("queue.list()"), [])
            browser.close()
        self.assertEqual(Notice.objects.count(), 2)
        self.assertEqual(Revision.objects.count(), 2)
        self.assertEqual(Event.objects.count(), 2)
