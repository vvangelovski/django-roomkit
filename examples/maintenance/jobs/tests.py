import json
import os
import subprocess
import tempfile
import unittest
from importlib import import_module
from uuid import uuid4

from django.conf import settings
from django.contrib.auth.models import User
from django.test import LiveServerTestCase, RequestFactory, TestCase

from .models import Event, Job

url = "/fieldroom/v1/resources/orders"
headers = {"Authorization": "Bearer demo"}


def command():
    return dict(
        command_id=str(uuid4()),
        base_revision="1",
        action_version=1,
        answers={"notes": "Loose belt"},
    )


class Fixture:
    def setUp(self):
        super().setUp()
        self.tech, self.lead, self.other = [
            User.objects.create(username=name).pk for name in ("tech", "lead", "other")
        ]
        self.job = Job.objects.create(
            shop="north", asset="Press 7", tech=self.tech, manager=self.lead
        )
        Job.objects.create(
            shop="south", asset="Press 8", tech=self.tech, manager=self.other
        )
        self.path = f"{url}/{self.job.pk}/actions/inspect"

    def send(self, cmd, token="demo"):
        return self.client.post(
            self.path,
            cmd,
            content_type="application/json",
            headers={"Authorization": "Bearer " + token},
        )

    def accepted(self, cmd):
        for _ in range(2):
            r = self.send(cmd)
            self.assertEqual(r.status_code, 200, r.content)
        self.assertEqual(Event.objects.count(), 1)
        self.job.refresh_from_db()
        self.assertEqual(
            (self.job.state, self.job.notes, self.job.revision),
            ("reported", "Loose belt", 2),
        )


class Contract(Fixture, TestCase):
    def check_path(self, backend):
        module = import_module("jobs." + backend)
        execute = module.execute

        users = User.objects.in_bulk()

        def request(actor, shop="north"):
            req = RequestFactory().post("/")
            req.user = users[actor]
            req.workspace = shop
            return req

        def options(actor):
            return module.discover(request(actor), self.job.pk)

        self.assertIsNone(options(self.other))
        self.assertEqual(options(self.lead), [])
        (form,) = options(self.tech)
        self.assertEqual((form["key"], form["version"]), ("inspect", 1))
        keys = ["notes", "photo_token"] if settings.LAB_ROOMS else ["notes"]
        self.assertEqual([item["key"] for item in form["inputs"]], keys)
        field = form["inputs"][0]
        self.assertEqual(
            (field["key"], field["required"], field["max_length"]), ("notes", True, 300)
        )

        def run(
            actor, action="inspect", revision=1, data=None, shop="north", version=1
        ):
            return execute(
                request(actor, shop),
                self.job.pk,
                action,
                revision,
                {} if data is None else data,
                version,
            )

        for expected, actual in [
            ("unavailable", run(self.other)),
            ("unavailable", run(self.tech, shop="south")),
            ("unsupported_version", run(self.tech, version=2)),
            ("invalid", run(self.tech)),
            ("invalid", run(self.tech, data={"notes": "x", "manager": 3})),
            ("conflict", run(self.tech, revision=0)),
            ("forbidden", run(self.lead)),
            ("forbidden", run(self.lead, "approve")),
            ("unavailable", run(self.tech, "erase")),
        ]:
            self.assertEqual(actual, expected)
        self.assertFalse(Event.objects.exists())
        from django.db import connection
        from django.test.utils import CaptureQueriesContext

        with CaptureQueriesContext(connection) as sql:
            self.assertEqual(run(self.tech, data={"notes": "Leak"}), "ok")
        print(backend, "inspect SQL including savepoints", len(sql))
        self.assertEqual(options(self.tech), [])
        self.assertEqual(
            {op["key"] for op in options(self.lead)}, {"approve", "request_repair"}
        )
        self.assertEqual(run(self.tech), "conflict")
        self.assertEqual(run(self.tech, "approve", 2), "forbidden")
        repair = next(op for op in options(self.lead) if op["key"] == "request_repair")
        reason, priority = repair["inputs"]
        self.assertEqual(
            (reason["key"], reason["required"], reason["max_length"]),
            ("reason", True, 240),
        )
        self.assertEqual(
            (priority["key"], priority["type"], priority["required"]),
            ("priority", "choice", True),
        )
        self.assertEqual(
            priority["choices"],
            [
                {"value": "normal", "label": "Normal"},
                {"value": "urgent", "label": "Urgent"},
            ],
        )
        payload = {"reason": " Replace belt ", "priority": "urgent"}

        def repair_as(actor, revision=2, values=payload, shop="north"):
            return run(actor, "request_repair", revision, values, shop)

        self.assertEqual(repair_as(self.tech), "forbidden")
        self.assertEqual(repair_as(self.lead, shop="south"), "unavailable")
        self.assertEqual(repair_as(self.lead, 1), "conflict")
        for bad in (
            {"priority": "now"},
            {"reason": "   "},
            {"reason": "x" * 241},
            {"actor": 0},
        ):
            self.assertEqual(repair_as(self.lead, values=payload | bad), "invalid")
        self.assertEqual(Event.objects.count(), 1)
        with CaptureQueriesContext(connection) as sql:
            self.assertEqual(repair_as(self.lead), "ok")
        print(backend, "repair SQL including savepoints", len(sql))
        self.assertEqual(repair_as(self.lead), "conflict")
        self.assertEqual(repair_as(self.lead, 3), "forbidden")
        self.assertEqual(run(self.lead, "approve", 3), "forbidden")
        self.job.refresh_from_db()
        self.assertEqual((self.job.state, self.job.revision), ("repair_requested", 3))
        event = Event.objects.get(action="request_repair")
        self.assertEqual((event.reason, event.priority), ("Replace belt", "urgent"))
        self.assertEqual([op["key"] for op in options(self.tech)], ["inspect"])
        self.assertEqual(run(self.tech, revision=3, data={"notes": "Fixed"}), "ok")
        self.assertEqual(run(self.lead, "approve", 4), "ok")
        self.job.refresh_from_db()
        self.assertEqual(
            (self.job.state, self.job.revision, self.job.notes), ("closed", 5, "Fixed")
        )
        self.assertEqual(options(self.lead), [])
        self.assertEqual(run(self.lead, "approve", 5), "forbidden")
        self.assertEqual(
            list(Event.objects.order_by("pk").values_list("actor", "action")),
            [
                (self.tech, "inspect"),
                (self.lead, "request_repair"),
                (self.tech, "inspect"),
                (self.lead, "approve"),
            ],
        )

    def test_plain(self):
        self.check_path("plain")

    def test_simple(self):
        self.check_path("simple")

    def test_engine(self):
        self.check_path("engine")

    def test_fieldroom(self):
        self.assertEqual(self.client.get(url).status_code, 401)
        rows = self.client.get(url, headers=headers).json()["records"]
        self.assertEqual([r["values"]["asset"] for r in rows], ["Press 7"])
        cmd = command()
        self.assertEqual(self.send(cmd, "other").status_code, 404)
        self.assertEqual(self.send(dict(cmd, base_revision="0")).status_code, 409)
        self.assertEqual(self.send(dict(cmd, answers={})).status_code, 422)
        self.accepted(cmd)
        self.assertEqual(
            self.send(dict(cmd, answers={"notes": "Changed"})).status_code, 409
        )

    def test_manager_and_fieldroom(self):
        execute = import_module("jobs." + settings.BACKEND).execute
        manager = RequestFactory().post("/")
        manager.user = User.objects.get(pk=self.lead)
        manager.workspace = "north"
        first = command()
        self.accepted(first)
        self.assertEqual(
            execute(
                manager,
                self.job.pk,
                "request_repair",
                2,
                {"reason": "Loose belt", "priority": "urgent"},
            ),
            "ok",
        )
        self.assertEqual(self.send(first).json()["revision"], "2")
        rows = self.client.get(url, headers=headers).json()["records"]
        self.assertEqual(rows[0]["actions"], ["inspect"])
        followup = dict(
            command(), base_revision=rows[0]["revision"], answers={"notes": "Fixed"}
        )
        self.assertEqual(self.send(followup).json()["revision"], "4")
        self.assertEqual(execute(manager, self.job.pk, "approve", 4, {}), "ok")
        self.assertEqual(Event.objects.count(), 4)

    def test_direct_approval(self):
        self.accepted(command())
        manager = RequestFactory().post("/")
        manager.user = User.objects.get(pk=self.lead)
        manager.workspace = "north"
        execute = import_module("jobs." + settings.BACKEND).execute
        self.assertEqual(execute(manager, self.job.pk, "approve", 2, {}), "ok")
        self.job.refresh_from_db()
        self.assertEqual(self.job.state, "closed")

    def test_reassigned(self):
        cmd = command()
        Job.objects.filter(pk=self.job.pk).update(tech=self.lead, revision=2)
        self.assertEqual(self.send(cmd).status_code, 404)
        self.assertFalse(Event.objects.exists())


class Native(Fixture, TestCase):
    @unittest.skipUnless(os.getenv("DRAFT"), "Run rust.sh")
    def test_restart(self):
        with tempfile.TemporaryDirectory() as folder:
            args = [
                os.environ["DRAFT"],
                folder + "/draft.db",
                f"north/{self.tech}/{self.job.pk}",
            ]
            cmd = command()
            subprocess.run(args + ["save"], input=json.dumps(cmd).encode(), check=True)
            stored = json.loads(subprocess.check_output(args + ["read"]))
            self.assertEqual(stored, cmd)

            def step(flags):
                return int(
                    subprocess.check_output([args[0], args[1], str(flags), "step"])
                )

            self.assertEqual(step(1), 1)
            self.assertEqual(step(2), 2)
            self.assertEqual(step(12), 0)
            self.assertEqual(step(0), 2)
            self.accepted(stored)
            self.assertEqual(step(28), 3)


@unittest.skipUnless(os.getenv("BROWSER"), "Set BROWSER=1 with Playwright installed")
class Browser(Fixture, LiveServerTestCase):
    def test_shell(self):
        from urllib.request import urlopen

        with urlopen(self.live_server_url + "/worker.js", timeout=5) as response:
            self.assertIn(b"self.onfetch", response.read())

    def test_mobile_width(self):
        self.roundtrip(390)

    def test_desktop_width(self):
        self.roundtrip(1280)

    def roundtrip(self, width):
        from playwright.sync_api import sync_playwright

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=os.getenv("CHROME"))
            context = browser.new_context(viewport={"width": width, "height": 800})
            page = context.new_page()
            page.set_default_timeout(5000)
            page.goto(self.live_server_url)
            page.get_by_text("Ready", exact=True).wait_for()
            page.evaluate("() => navigator.serviceWorker.ready.then(() => true)")
            page.locator("textarea").fill("Loose belt")
            context.set_offline(True)
            page.locator("button").click()
            page.get_by_text("Pending on this device").wait_for()
            page.close()
            page = context.new_page()
            page.set_default_timeout(5000)
            page.goto(self.live_server_url)
            page.get_by_text("Pending on this device").wait_for()
            self.assertEqual(page.locator("textarea").input_value(), "Loose belt")
            context.set_offline(False)
            # Drop the reply after the real server committed.
            page.evaluate("""() => {
              const send=window.fetch;
              window.fetch=async (...args)=>{
                const response=await send(...args);
                window.fetch=send;
                window.lost=response.ok;
                throw Error("lost response");
              };
            }""")
            page.locator("button").click()
            page.wait_for_function("window.lost === true")
            page.locator("button").click()
            page.get_by_text("Inspection accepted").wait_for()
            self.assertEqual(page.evaluate("queue.list()"), [])
            context.close()
            browser.close()
        self.assertEqual(Event.objects.count(), 1)
