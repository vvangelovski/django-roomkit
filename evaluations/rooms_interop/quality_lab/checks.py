"""Opt-in probes. Never collected by the existing host's default pytest run."""

import json
from pathlib import Path
from unittest.mock import patch as override

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import transaction
from engineroom import Status
from fieldroom.models import Receipt
from flowroom.models import Entry
from ledgerroom.django.models import Pending
from ledgerroom.django.store import DjangoStore
from mailroom.models import Delivery, Plan

from demo import inspect
from maintenance.models import Repair

from . import plain, rooms, service
from .models import Ack, Lot
from .oracle import audit
from .scenario import actors, approve, exercise, offline


@pytest.fixture
def people():
    call_command("flush", verbosity=0, interactive=False)
    return actors()


def start(mode, people, name="new"):
    api = service.adapter(mode)
    api.publish("north", 1, [995, 1005])
    return service.receive(mode, "north", "PIN-7", name, [u.pk for u in people])


def test_history(people):
    expected = json.loads(Path(__file__).with_name("expected.json").read_text())
    for mode in ("plain", "rooms"):
        api = service.adapter(mode)
        history = exercise(mode, people)
        assert history == expected
        Lot.objects.filter(mode=mode).update(state="received")
        assert api.history("north", "PIN-7") == expected
        assert api.history("south", "PIN-7") == []
        with pytest.raises(ValueError):
            audit(history, api.read("north", 2))
        history[1]["values"] = [995, 1005]
        with pytest.raises(ValueError):
            audit(history, [995, 1005])
    store = DjangoStore()

    def drop(entry):
        rooms.receive(entry)
        raise TimeoutError

    with pytest.raises(TimeoutError):
        store.drain(drop, limit=1)
    assert store.drain(rooms.receive, limit=7) == 7
    assert Plan.objects.count() == 7
    assert sorted(job.payload["state"] for job in Delivery.objects.all()) == [
        "quarantine",
        "released",
    ]


@pytest.mark.parametrize("mode", ["rooms", "plain"])
def test_scopes_and_rollback(people, mode):
    row = start(mode, people)
    user, qa, lead = people
    if mode == "rooms":
        assert offline(user, row, 1, 1, [995]).status_code == 422
        assert offline(user, row, 1, 2, [995, 1005]).status_code == 409
        assert offline(user, row, 1, 1, [995, 1005], "south").status_code == 404
        assert offline(qa, row, 1, 1, [995, 1005]).status_code == 404
        assert approve(qa, row.pk, 1).status == Status.FORBIDDEN

        def submit():
            assert offline(user, row, 1, 1, [995, 1005]).status_code == 200

        receipts = Receipt
    else:

        def submit():
            assert plain.submit("north", user.pk, row.pk, "1", 1, [995, 1005]) == 2

        with pytest.raises(ValueError):
            plain.submit("north", user.pk, row.pk, "1", 1, [995])
        with pytest.raises(ValueError):
            plain.submit("north", user.pk, row.pk, "1", 2, [995, 1005])
        with pytest.raises(Lot.DoesNotExist):
            plain.submit("south", user.pk, row.pk, "1", 1, [995, 1005])
        with pytest.raises(Lot.DoesNotExist):
            plain.submit("north", qa.pk, row.pk, "1", 1, [995, 1005])
        with pytest.raises(PermissionDenied):
            plain.vote("north", qa.pk, row.pk, 1)
        receipts = Ack
    assert not receipts.objects.exists()
    with transaction.atomic():
        submit()
        transaction.set_rollback(True)
    row.refresh_from_db()
    assert row.revision == 1 and not receipts.objects.exists()
    assert len(service.adapter(mode).history("north", row.code)) == 1
    assert Pending.objects.count() == (1 if mode == "rooms" else 0)
    assert not Plan.objects.exists() and not Delivery.objects.exists()
    submit()
    submit()
    assert receipts.objects.count() == 1
    if mode == "rooms":
        assert (
            offline(user, row, 1, 1, [995, 1006]).json()["error"]["code"]
            == "command_id_reused"
        )
        assert approve(qa, row.pk, 2).ok
        assert approve(qa, row.pk, 3).status == Status.FORBIDDEN
        assert approve(lead, row.pk, 2).status == Status.CONFLICT
        assert approve(lead, row.pk, 3, "south").status == Status.UNAVAILABLE
        with transaction.atomic():
            assert approve(lead, row.pk, 3).ok
            transaction.set_rollback(True)
        assert Entry.objects.count() == 2
        assert len(rooms.history("north", row.code)) == Pending.objects.count() == 3
        assert not Plan.objects.exists() and not Delivery.objects.exists()
        assert approve(lead, row.pk, 3).ok
    else:
        with pytest.raises(ValueError):
            plain.submit("north", user.pk, row.pk, "1", 1, [995, 1006])
        plain.vote("north", qa.pk, row.pk, 2)
        with pytest.raises(PermissionDenied):
            plain.vote("north", qa.pk, row.pk, 3)
        with pytest.raises(PermissionDenied):
            plain.vote("north", lead.pk, row.pk, 2)
        with pytest.raises(Lot.DoesNotExist):
            plain.vote("south", lead.pk, row.pk, 3)
        with transaction.atomic():
            plain.vote("north", lead.pk, row.pk, 3)
            transaction.set_rollback(True)
        assert len(plain.history("north", row.code)) == 3
        assert not Pending.objects.exists()
        plain.vote("north", lead.pk, row.pk, 3)
    events = service.adapter(mode).history("north", "PIN-7")
    assert audit(events, [995, 1005]) == ["received", "eligible", "review", "released"]


@pytest.mark.parametrize("mode", ["rooms", "plain"])
def test_rated_quarantine(people, mode):
    lot = start(mode, people, "rated")
    user, qa, _ = people
    assert lot.count == 1
    if mode == "rooms":
        assert offline(user, lot, 1, 1, [994]).status_code == 200
        assert approve(qa, lot.pk, 2).status == Status.FORBIDDEN
    else:
        plain.submit("north", user.pk, lot.pk, "1", 1, [994])
        with pytest.raises(PermissionDenied):
            plain.vote("north", qa.pk, lot.pk, 2)
    with pytest.raises(PermissionDenied):
        service.act("north", qa.pk, lot.pk, 2, "prevent", "skip")
    lot.refresh_from_db()
    assert lot.state == "quarantine"


def legacy_writes():
    # Seed invalid histories as they could have existed before the write guard.
    # Always restore the real checker before reading history or attempting votes.
    return override.object(service, "check_review", return_value=None)


def test_broken_adapter(people, monkeypatch):
    lot = start("rooms", people)
    original = rooms.measure

    def ignore_last(values, limits):
        return original(values[:1], limits)

    monkeypatch.setattr(rooms, "measure", ignore_last)
    assert offline(people[0], lot, 1, 1, [995, 1006]).status_code == 403
    lot.refresh_from_db()
    assert lot.state == "received" and not Receipt.objects.exists()


def test_host_reload(people):
    actor = people[0]
    job = Repair.objects.create(tenant="north", technician=actor.pk, asset="mill")
    original = inspect(actor, job)
    assert original.status_code == 200
    job.refresh_from_db()
    retry = inspect(actor, job)
    assert retry.json() == original.json()


def test_plain_changed_type(people):
    lot = start("plain", people, "rated")
    user = people[0]
    assert plain.submit("north", user.pk, lot.pk, "1", 1, [995]) == 2
    try:
        plain.submit("north", user.pk, lot.pk, "1", 1, [995.0])
    except ValueError:
        return
    raise AssertionError("different type received prior receipt")


def test_original_preview(people):
    from binding import fingerprint
    from maintenance.fieldroom import snapshot

    actor = people[0]
    job = Repair.objects.create(tenant="north", technician=actor.pk, asset="mill")
    preview = fingerprint(snapshot(job, 1, "stop"))
    first = inspect(actor, job)
    job.refresh_from_db()
    retry = inspect(actor, job, answers={"result": "stop", "preview": preview})
    assert first.status_code == retry.status_code == 200
    assert retry.json() == first.json()
    assert Receipt.objects.count() == 1


def test_changed_numeric_control(people):
    row = start("rooms", people, "rated")
    assert offline(people[0], row, 1, 1, [995]).status_code == 200
    assert (
        offline(people[0], row, 1, 1, [995.0]).json()["error"]["code"]
        == "command_id_reused"
    )
    with pytest.raises(ValueError):
        other = start("plain", people, "rated")
        plain.submit("north", people[0].pk, other.pk, "fresh", 1, [995.0])


def test_wrong_policy_injection(people, monkeypatch):
    """Q3 characterize a broken local adapter, without changing any Room."""
    lot = start("rooms", people, "rated")
    original = rooms.measure
    assert original([1006], [995, 1005])[0] is False
    with legacy_writes(), monkeypatch.context() as patch:
        patch.setattr(
            rooms, "measure", lambda values, limits: original(values, [995, 1006])
        )
        assert offline(people[0], lot, 1, 1, [1006]).status_code == 200
    assert approve(people[1], lot.pk, 2).status == Status.FORBIDDEN
    assert not Entry.objects.exists()
    with pytest.raises(ValueError):
        rooms.history("north", lot.code)


@pytest.mark.parametrize(
    "index,patch",
    [
        (1, {"values": [995, 2001]}),
        (2, {"action": "  "}),
        (0, {"roles": [1, 2, 3, 1]}),
        (1, {"actor": True}),
        (0, {"roles": [True, 2, 3]}),
        (0, {"revision": True}),
    ],
)
def test_bad_history(index, patch):
    events = json.loads(Path(__file__).with_name("expected.json").read_text())
    assert audit(events, [995, 1005])[-1] == "released"
    events[index].update(patch)
    with pytest.raises(ValueError):
        audit(events, [995, 1005])


@pytest.mark.parametrize("mode", ["rooms", "plain"])
@pytest.mark.parametrize("fault", ["tenant", "code", "eligible"])
def test_corrupt_writer(mode, fault, people, monkeypatch):
    api = service.adapter(mode)
    original = api.record

    def corrupt(lot, event, proof):
        if event["kind"] == "receive" and fault != "eligible":
            event[fault] = "south"
        if event["kind"] == "sample" and fault == "eligible":
            assert event["ncr"] == "NCR-1"
            event["state"] = "eligible"
            Lot.objects.filter(pk=lot.pk).update(state="eligible")
        original(lot, event, proof)

    with legacy_writes(), monkeypatch.context() as patch:
        patch.setattr(api, "record", corrupt)
        lot = start(mode, people)
        readings = [995, 1006 if fault == "eligible" else 1005]
        if mode == "rooms":
            assert offline(people[0], lot, 1, 1, readings).status_code == 200
        else:
            plain.submit("north", people[0].pk, lot.pk, "1", 1, readings)
    if mode == "rooms":
        assert approve(people[1], lot.pk, 2).status == Status.FORBIDDEN
    else:
        with pytest.raises(PermissionDenied):
            plain.vote("north", people[1].pk, lot.pk, 2)
    assert not Entry.objects.exists()
    lot.refresh_from_db()
    assert lot.revision == 2
    with pytest.raises(ValueError):
        api.history("north", lot.code)


def test_plain_boolean_revision(people):
    lot = start("plain", people, "rated")
    assert plain.submit("north", people[0].pk, lot.pk, "1", 1, [995]) == 2
    with pytest.raises(ValueError):
        plain.submit("north", people[0].pk, lot.pk, "1", True, [995])


def test_wrong_policy_same_outcome(people, monkeypatch):
    lot = start("rooms", people, "rated")
    original = rooms.measure
    with legacy_writes(), monkeypatch.context() as patch:
        patch.setattr(
            rooms, "measure", lambda values, limits: original(values, [995, 1006])
        )
        assert offline(people[0], lot, 1, 1, [1000]).status_code == 200
    assert approve(people[1], lot.pk, 2).status == Status.FORBIDDEN
    assert not Entry.objects.exists()


@pytest.mark.parametrize("mode", ["rooms", "plain"])
def test_corrupt_final_vote(people, monkeypatch, mode):
    api = service.adapter(mode)
    row = start(mode, people, "rated")
    user, qa, lead = people
    if mode == "rooms":
        assert offline(user, row, 1, 1, [1000]).status_code == 200
        assert approve(qa, row.pk, 2).ok
    else:
        plain.submit("north", user.pk, row.pk, "1", 1, [1000])
        plain.vote("north", qa.pk, row.pk, 2)
    original = api.record

    def corrupt(lot, event, proof):
        event["actor"] = qa.pk
        original(lot, event, proof)

    monkeypatch.setattr(api, "record", corrupt)
    if mode == "rooms":
        assert approve(lead, row.pk, 3).status == Status.FORBIDDEN
        assert Entry.objects.count() == 2
    else:
        with pytest.raises(PermissionDenied):
            plain.vote("north", lead.pk, row.pk, 3)
    row.refresh_from_db()
    assert row.state == "review" and row.revision == 3
    assert len(api.history("north", row.code)) == 3


def test_no_unsafe_projection(people, monkeypatch):
    lot = start("rooms", people, "rated")
    original = rooms.measure
    with monkeypatch.context() as patch:
        patch.setattr(
            rooms, "measure", lambda values, limits: original(values, [995, 1006])
        )
        assert offline(people[0], lot, 1, 1, [1006]).status_code == 403
    lot.refresh_from_db()
    assert lot.state == "received" and not Receipt.objects.exists()
    assert len(rooms.history("north", lot.code)) == 1
    assert offline(people[0], lot, 1, 1, [1006]).status_code == 200
    lot.refresh_from_db()
    assert lot.state == "quarantine"


def test_shared_device(people):
    actor = people[0]
    repair = Repair.objects.create(tenant="north", asset="motor", technician=actor.pk)
    lot = start("rooms", people, "rated")
    first = inspect(actor, repair)
    assert first.status_code == 200
    second = offline(actor, lot, 1, 1, [1000])
    assert second.status_code == 200, second.json()
    assert first.json()["command_id"] != second.json()["command_id"]
    assert offline(actor, lot, 1, 1, [1000]).json() == second.json()
