"""Run explicitly with LAB_ROOMS=1 and the receipt-capable Mailroom checkout."""

import json
from datetime import timedelta
from time import perf_counter
from unittest.mock import patch

from django.db import connection, transaction
from django.test import TransactionTestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from mailroom.api import Adapter, Receipt, Retryable, Route, enqueue, observe, work
from mailroom.models import Attempt, Delivery, Window

from .models import Event, Notice
from .tests import Fixture, command


class WorkerStopped(BaseException):
    """Simulate process loss without being caught as an adapter error."""


class Receiver:
    """Non-deduplicating sink. Its journal is outside Django's transaction."""

    def __init__(self, fault):
        self.fault = fault
        self.effects = []
        self.calls = 0

    def send(self, event, recipient, key):
        self.calls += 1
        if self.calls == 1 and self.fault == "throttle":
            raise Retryable(after=30)
        if self.calls == 1 and self.fault == "no_write":
            raise TimeoutError
        self.effects.append((event, recipient, key))
        if self.calls == 1:
            if self.fault == "crash":
                raise WorkerStopped
            if self.fault in ("lost_reply", "superseded", "delayed"):
                raise TimeoutError

    def deliver(self, message):
        self.send(
            message.payload["event"], int(message.target), message.idempotency_key
        )

    def lookup_receipt(self, message):
        if self.fault == "delayed":
            return None
        if self.fault == "superseded":
            return Receipt("newer-write", "remote:2")
        for index, (event, target, key) in enumerate(self.effects, 1):
            if (event, str(target)) == (message.payload["event"], message.target):
                return Receipt(key, f"remote:{index}")
        return None


class Dispatch(Fixture, TransactionTestCase):
    def test_independent_dispatch(self):
        from .rooms import destination

        remote = Receiver("delayed")

        def fanout(*, routes, **kwargs):
            local = routes()[0]
            crm = Route("crm", "crm", "update", local.target, local.payload)
            return enqueue(routes=lambda: [local, crm], **kwargs)

        config = {
            ("north", "dispatch"): {"adapter": destination},
            ("north", "crm"): {"adapter": Adapter, "options": {"provider": remote}},
        }
        with (
            self.settings(MAILROOM_DESTINATIONS=config),
            patch("jobs.rooms.enqueue", fanout),
        ):
            self.accepted(command())
            self.assertEqual(work(), {"expired": 0, "accepted": 1, "unknown": 1})
            self.assertEqual(Notice.objects.count(), 1)
            self.assertEqual(list(observe("north", apply=True))[0]["status"], "held")
            remote.fault = None
            self.assertEqual(
                list(observe("north", apply=True))[0]["status"], "confirmed"
            )
            self.assertEqual(work(), {"expired": 0})
            self.assertEqual(
                Delivery.objects.filter(state="accepted", attempts=1).count(), 2
            )
            self.assertEqual(remote.calls, 1)
            self.assertEqual(Notice.objects.count(), 1)

    def baseline(self, strategy):
        def schedule(**kwargs):
            if strategy == "callback":
                transaction.on_commit(lambda: send(Event.objects.get()))

        def send(event):
            try:
                self.remote.send(event.pk, event.job.manager, str(event.pk))
            except (TimeoutError, Retryable, WorkerStopped):
                return
            Notice.objects.create(
                event=event, recipient=event.job.manager, identity=str(event.pk)
            )

        # Event is the durable outbox, Notice is the local acknowledgement.
        with patch("jobs.rooms.enqueue", schedule):
            self.accepted(command())
        if strategy == "outbox":
            for _ in range(2):
                for event in Event.objects.filter(notice__isnull=True):
                    send(event)
        return "accepted" if Notice.objects.exists() else "unacknowledged"

    def dispatch(self, fault):
        config = {
            ("north", "dispatch"): {
                "adapter": Adapter,
                "options": {"provider": self.remote},
            }
        }
        with self.settings(MAILROOM_DESTINATIONS=config):
            self.accepted(command())
            if fault == "crash":
                with self.assertRaises(WorkerStopped):
                    work()
                self.assertEqual(Delivery.objects.get().state, "sending")
                Delivery.objects.update(due=timezone.now() - timedelta(seconds=1))
                self.assertEqual(work()["expired"], 1)
            else:
                work()
            if fault == "throttle":
                self.assertGreater(
                    Delivery.objects.get().due, timezone.now() + timedelta(seconds=25)
                )
                work()
                self.assertEqual(self.remote.calls, 1)
                Delivery.objects.update(due=timezone.now())
                Window.objects.update(available=timezone.now())
            work()
            if fault == "delayed":
                self.assertEqual(
                    list(observe("north", apply=True))[0]["status"], "held"
                )
                self.remote.fault = None
            list(observe("north", apply=True))
            work()
            if fault in ("lost_reply", "crash", "delayed"):
                self.assertEqual(Attempt.objects.get().resolution, "remote:1")
            return Delivery.objects.get().state

    def run_case(self, strategy, fault):
        self.remote = Receiver(fault)
        start = perf_counter()
        with CaptureQueriesContext(connection) as queries:
            state = (
                self.dispatch(fault)
                if strategy == "mailroom"
                else self.baseline(strategy)
            )
        elapsed = perf_counter() - start
        effects = self.remote.effects
        event = Event.objects.get()
        for pk, recipient, _ in effects:
            self.assertEqual((pk, recipient), (event.pk, self.lead))
        report = dict(
            strategy=strategy,
            fault=fault,
            calls=self.remote.calls,
            effects=len(effects),
            duplicates=max(0, len(effects) - 1),
            missing=int(not effects),
            false_accept=int(state == "accepted" and not effects),
            state=state,
            queries=len(queries),
            ms=round(elapsed * 1000, 2),
        )
        print(json.dumps(report))
        self.assertEqual(report["false_accept"], 0)
        if strategy == "mailroom":
            self.assertEqual(len(effects), int(fault != "no_write"))
            self.assertEqual(
                state, "unknown" if fault in ("superseded", "no_write") else "accepted"
            )
            self.assertEqual(self.remote.calls, 2 if fault == "throttle" else 1)
        elif strategy == "outbox":
            self.assertEqual(state, "accepted")
            self.assertEqual(
                len(effects),
                2 if fault in ("lost_reply", "crash", "delayed", "superseded") else 1,
            )
        else:
            self.assertEqual(len(effects), int(fault not in ("throttle", "no_write")))
            self.assertEqual(self.remote.calls, 1)


for strategy in ("callback", "outbox", "mailroom"):
    for fault in (
        "ok",
        "throttle",
        "lost_reply",
        "crash",
        "delayed",
        "superseded",
        "no_write",
    ):
        setattr(
            Dispatch,
            f"test_{strategy}_{fault}",
            lambda self, s=strategy, f=fault: self.run_case(s, f),
        )
