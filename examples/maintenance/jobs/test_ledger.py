import unittest
from django.conf import settings

if not settings.LAB_LEDGER:
    raise unittest.SkipTest("Run verify-ledger.sh")
from django.db import transaction
from django.contrib.auth.models import User
from ledgerroom.django.models import Record, Pending
from ledgerroom.django.projections import resume_rebuild
from ledgerroom.django.store import DjangoStore
from mailroom.models import Plan
from mailroom.api import work
from storeroom.models import Revision
from .history import summary, stream, timeline
from .models import Rotation
from .test_rooms import Integration


class History(Integration):
    def test_photo_recovery(self):
        self.stage()
        with transaction.atomic():
            self.assertEqual(self.send(self.cmd).status_code, 200)
            self.assertEqual(Record.objects.count(), 1)
            transaction.set_rollback(True)
        for model in (Record, Pending, Plan, Revision):
            self.assertFalse(model.objects.exists())
        self.accepted(self.cmd)
        self.assertEqual(Record.objects.count(), 1)
        self.assertNotIn("Loose belt", Record.objects.get().body)
        work()
        self.assertIn("1 attempt", timeline(self.job))
        rebuilt = resume_rebuild(summary, "north", stream(self.job), generation="demo")
        self.assertEqual(
            rebuilt.state["photo"]["digest"], Revision.objects.get().upload.digest
        )
        self.assertEqual(rebuilt, summary.run(DjangoStore(), "north", stream(self.job)))
        self.assertEqual(DjangoStore().read("south", stream(self.job)), ())

    def test_reason(self):
        Rotation.objects.create(
            job=self.job,
            relief=User.objects.create(username="relief"),
            supervisor=User.objects.create(username="supervisor"),
        )
        result = self.client.post(
            f"/desk/records/{self.job.pk}",
            dict(action="reassign", revision=1, version=1, data={"reason": "shift"}),
            content_type="application/json",
            headers={"Authorization": "Bearer lead"},
        )
        self.assertEqual(result.status_code, 200, result.content)
        self.assertIn(f"by #{self.lead} shift", timeline(self.job))

        def desk(token):
            return self.client.get(
                "/desk/records", headers={"Authorization": "Bearer " + token}
            ).json()["records"]

        self.assertEqual(desk("demo"), [])
        self.assertIn("shift", desk("lead")[0]["details"]["History"])
        self.assertNotIn("shift", str(desk("other")))
