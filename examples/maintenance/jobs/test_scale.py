from time import perf_counter
from django.contrib.auth.models import User
from django.db import connection
from django.test import TestCase, RequestFactory
from django.test.utils import CaptureQueriesContext
from engineroom import operations_for
from . import simple
from .models import Job, Rotation, Event
from .tests import Fixture, command


class Scale(Fixture, TestCase):
    def test_discovery(self):
        Job.objects.bulk_create(
            [
                Job(
                    shop="north",
                    tech=self.tech,
                    manager=self.lead,
                    asset=str(i),
                    state="reported" if i % 2 else "open",
                )
                for i in range(999)
            ]
        )
        ids = list(Job.objects.filter(shop="north").values_list("pk", flat=True))
        req = RequestFactory().get("/")
        req.user = User.objects.get(pk=self.lead)
        req.workspace = "north"

        def measure(label, call):
            with CaptureQueriesContext(connection) as sql:
                start = perf_counter()
                result = call()
                print(
                    connection.vendor,
                    label,
                    len(result),
                    len(sql),
                    "queries",
                    round(perf_counter() - start, 3),
                    "s",
                )
            return result, len(sql)

        before, n = measure(
            "single", lambda: {pk: simple.discover(req, pk) for pk in ids}
        )
        after, m = measure("batch", lambda: operations_for(req, Job, ids))
        self.assertEqual(before, after)
        self.assertEqual(len(after), 1000)
        self.assertLessEqual(m, 2)
        self.assertGreaterEqual(n, 1000)


class Handoff(Fixture, TestCase):
    def test_handoff(self):
        relief = User.objects.create(username="relief")
        supervisor = User.objects.create(username="supervisor")
        rotation = Rotation.objects.create(
            job=self.job, relief=relief, supervisor=supervisor
        )

        def post(token, action, revision, status):
            r = self.client.post(
                f"/desk/records/{self.job.pk}",
                dict(action=action, revision=revision, version=1, data={}),
                content_type="application/json",
                headers={"Authorization": "Bearer " + token},
            )
            self.assertEqual(r.status_code, status, r.content)

        post("demo", "reassign", 1, 403)
        post("lead", "reassign", 1, 200)
        self.assertNotEqual(self.send(command()).status_code, 200)
        post("lead", "reassign", 2, 403)
        self.assertEqual(
            self.send(command() | {"base_revision": "2"}, "relief").status_code, 200
        )
        post("lead", "escalate", 2, 409)
        post("lead", "escalate", 3, 200)
        post("lead", "approve", 4, 404)
        post("supervisor", "approve", 4, 200)
        rotation.refresh_from_db()
        self.assertTrue(rotation.reassigned and rotation.escalated)
        self.assertEqual(Event.objects.count(), 4)

    def test_rollback(self):
        from unittest.mock import patch

        rotation = Rotation.objects.create(
            job=self.job,
            relief=User.objects.create(username="relief"),
            supervisor=User.objects.create(username="supervisor"),
        )
        with patch.object(
            Event.objects, "create", side_effect=RuntimeError
        ), self.assertRaises(RuntimeError):
            self.client.post(
                f"/desk/records/{self.job.pk}",
                dict(action="reassign", revision=1, version=1, data={}),
                content_type="application/json",
                headers={"Authorization": "Bearer lead"},
            )
        rotation.refresh_from_db()
        self.job.refresh_from_db()
        self.assertFalse(rotation.reassigned)
        self.assertEqual(self.job.tech, self.tech)


class Snapshot(Fixture, TestCase):
    def test_mobile_discovery_does_not_query_per_record(self):
        from .tests import url, headers

        def read():
            with CaptureQueriesContext(connection) as queries:
                response = self.client.get(url, headers=headers)
                self.assertEqual(response.status_code, 200)
                rows = response.json()["records"]
            self.assertTrue(all(row["actions"] == ["inspect"] for row in rows))
            return len(queries), len(rows)

        self.client.get(url, headers=headers)
        cost, count = read()
        self.assertEqual(count, 1)
        Job.objects.bulk_create(
            [
                Job(shop="north", tech=self.tech, manager=self.lead, asset=str(i))
                for i in range(99)
            ]
        )
        self.assertEqual(read(), (cost, 100))
