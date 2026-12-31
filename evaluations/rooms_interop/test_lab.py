import pytest
from django.contrib.auth.models import Permission
from django.db import transaction
from django.test import Client
from engineroom import Status
from fieldroom.models import Receipt
from flowroom.models import Entry
from hypothesis import given, settings
from hypothesis import strategies as st
from mailroom.api import reconcile, work
from mailroom.models import Attempt, Delivery, Plan
from storeroom import documents
from storeroom.models import Revision

from bridge import DjangoStore, receive
from demo import approve, inspect, purchase
from maintenance.forms import FollowUp
from maintenance.models import Repair
from procurement.operations import Conflict, panel, policy, vote


def repair(a, tenant="north"):
    return Repair.objects.create(asset=f"{tenant}-mill", tenant=tenant, technician=a.pk)


def test_scope(pair):
    a, b = pair
    mine = repair(a)
    other = repair(a, "south")
    repair(b)
    records = Repair.objects.filter(tenant="north", technician=a.pk)

    def check_scope(qs):
        assert FollowUp({"repair": mine.pk}, records=qs).is_valid()
        assert not FollowUp({"repair": other.pk}, records=qs).is_valid(), (
            "foreign choice"
        )

    check_scope(records)
    with pytest.raises(AssertionError, match="foreign choice"):
        check_scope(Repair.objects.all())
    assert not FollowUp(
        {"repair": mine.pk, "leave_empty": "bot"}, records=records
    ).is_valid()
    client = Client(**{"lab.workspace": "north"})
    a.is_staff = True
    a.save()
    client.force_login(a)
    path = "/staff/maintenance/repair/"
    assert client.get(path).status_code == 403
    a.user_permissions.add(Permission.objects.get(codename="view_repair"))
    page = client.get(path)
    assert page.status_code == 200
    assert b"north-mill" in page.content and b"south-mill" not in page.content
    classic = client.get("/classic/maintenance/repair/")
    assert classic.status_code == 200
    assert (
        list(page.context_data["cl"].queryset)
        == list(classic.context_data["cl"].queryset)
        == [mine]
    )
    assert (
        client.post(f"{path}{mine.pk}/change/", {"result": "pass"}).status_code == 403
    )


def test_receipt(pair):
    a, b = pair
    job = repair(a)
    assert (
        inspect(a, job, base_revision="2").json()["error"]["code"] == "stale_revision"
    )
    assert not Receipt.objects.exists()
    store = DjangoStore()
    stream = f"repair:{job.pk}"
    with transaction.atomic():
        first = inspect(a, job).json()
        assert first["revision"] == "2" and len(store.read("north", stream)) == 1
        transaction.set_rollback(True)
    job.refresh_from_db()
    assert job.revision == 1 and not job.result and not Receipt.objects.exists()
    assert store.read("north", stream) == ()
    assert inspect(a, job).json() == first == inspect(a, job).json()
    assert (
        inspect(a, job, answers={"result": "pass"}).json()["error"]["code"]
        == "command_id_reused"
    )
    assert inspect(b, job).status_code == inspect(a, job, "south").status_code == 404
    Repair.objects.filter(pk=job.pk).update(technician=b.pk, revision=3)
    if "intent" in first:
        assert inspect(a, job).status_code == 404
    else:
        assert inspect(a, job).json() == first
    assert (
        inspect(
            a, job, command_id="00000000-0000-4000-8000-000000000002", base_revision="3"
        ).status_code
        == 404
    )
    assert Receipt.objects.count() == len(store.read("north", stream)) == 1


@settings(max_examples=3, derandomize=True, database=None, deadline=None)
@given(st.integers(49999, 50001))
def test_policy(cents):
    decision = policy.decide({"amount": f"{cents // 100}.{cents % 100:02}"})
    assert decision.value == ("buyer" if cents < 50000 else "panel")
    assert policy.replay(decision.evidence) == decision


def test_identity():
    def separation(second):
        state = vote(panel.start(), "buyer", 1, 1)
        assert state.status == "running"
        with pytest.raises(Conflict, match="Distinct actor"):
            vote(state, "finance", second, 2)

    separation(1)
    # A broken mapping gives the same human another actor ID.
    alias = vote(vote(panel.start(), "buyer", 1, 1), "finance", "01", 2)
    with pytest.raises(AssertionError, match="alias"):
        assert alias.status == "running", "alias bypass"


def test_release(pair):
    a, b = pair
    row = purchase(a, b)
    assert approve(a, row, 1, "south").status == Status.UNAVAILABLE
    assert approve(b, row, 1).status == Status.FORBIDDEN
    assert approve(a, row, 1).ok
    assert approve(a, row, 2).status == Status.FORBIDDEN
    assert approve(b, row, 1).status == Status.CONFLICT
    store = DjangoStore()
    stream = f"purchase:{row.pk}"
    with transaction.atomic():
        assert approve(b, row, 2).ok
        assert Revision.objects.count() == len(store.read("north", stream)) == 1
        transaction.set_rollback(True)
    row.refresh_from_db()
    assert Entry.objects.count() == 2
    assert row.revision == 2 and not row.released
    assert not Revision.objects.exists() and not store.read("north", stream)
    assert approve(b, row, 2).ok
    assert not approve(b, row, 2).ok
    assert Entry.objects.count() == 3
    assert Revision.objects.count() == len(store.read("north", stream)) == 1
    key = f"quote-{row.pk}"
    assert documents.read_bytes("north", key, 1) == b"rotor quote"
    with pytest.raises(Revision.DoesNotExist):
        documents.read_bytes("south", key, 1)
    with pytest.raises(PermissionError):
        documents.finalize("north", row.quote, authorize=lambda *_: False)


def test_delivery(pair):
    a, b = pair
    row = purchase(a, b, 49999)
    assert approve(a, row, 1).ok
    store = DjangoStore()

    def drop(event):
        receive(event)
        raise TimeoutError

    with pytest.raises(TimeoutError):
        store.drain(drop, limit=1)
    assert Plan.objects.count() == 1
    assert store.drain(receive, limit=1) == 1
    assert Plan.objects.count() == Delivery.objects.count() == 1
    effects = []

    def provider(job):
        effects.append((job.plan.tenant, job.pk))
        raise TimeoutError

    with transaction.atomic(), pytest.raises(RuntimeError):
        work(send=provider, limit=1)
    work(send=provider, limit=1)
    work(send=provider, limit=1)
    assert Delivery.objects.get().state == "unknown" and len(effects) == 1
    token = Attempt.objects.get().token
    with pytest.raises(Attempt.DoesNotExist):
        reconcile(tenant="south", token=token, accepted=True, reference="desk-1")
    reconcile(tenant="north", token=token, accepted=True, reference="desk-1")
    assert Delivery.objects.get().state == "accepted"
    assert effects == [("north", Delivery.objects.get().pk)]


def test_false_sender(pair):
    a, b = pair
    assert approve(a, purchase(a, b, 49999), 1).ok
    DjangoStore().drain(receive, limit=1)
    work(send=lambda job: False, limit=1)
    with pytest.raises(AssertionError, match="unearned"):
        assert Delivery.objects.get().state != "accepted", "unearned acknowledgement"
