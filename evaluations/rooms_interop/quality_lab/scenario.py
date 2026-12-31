import json
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from django.contrib.auth.models import Permission, User
from django.test import Client, RequestFactory
from engineroom import execute
from ledgerroom.django.store import DjangoStore
from mailroom.models import Delivery

from . import plain, rooms, service
from .admin import SupplierResponse
from .models import Lot
from .oracle import audit


def actors():
    return [User.objects.create(username=name) for name in ("probe", "qa", "lead")]


def offline(actor, pk, step, revision, values, tenant="north"):
    client = Client(**{"lab.workspace": tenant, "lab.actor": actor})
    from demo import target_fields

    identity = {}
    if isinstance(pk, Lot):
        identity = target_fields(pk, actor, tenant)
        pk = pk.pk
    body = {
        **identity,
        "command_id": str(uuid5(NAMESPACE_URL, f"quality-lab/lot/{pk}/measure/{step}")),
        "base_revision": str(revision),
        "action_version": 1,
        "answers": {"readings": ",".join(map(str, values))},
    }
    return client.post(
        f"/field/v1/resources/lots/{pk}/actions/measure",
        body,
        content_type="application/json",
    )


def approve(actor, pk, revision, tenant="north"):
    request = RequestFactory().post("/")
    request.workspace = tenant
    request.user = actor
    return execute(request, Lot, pk, "release", revision=revision)


def interfaces(lot, qa):
    qa.is_staff = True
    qa.save()
    qa.user_permissions.add(Permission.objects.get(codename="view_lot"))
    client = Client(**{"lab.workspace": "north"})
    client.force_login(qa)
    for path in ("staff", "classic"):
        page = client.get(f"/{path}/quality_lab/lot/")
        assert page.status_code == 200 and b"quarantine" in page.content
        assert all(row.tenant == "north" for row in page.context_data["cl"].queryset)
    choices = Lot.objects.filter(
        mode="rooms", supplier=lot.supplier, tenant="north", state="quarantine"
    )
    assert SupplierResponse({"lot": lot.pk}, records=choices).is_valid()
    assert not SupplierResponse({"lot": lot.pk}, records=choices.none()).is_valid()


def exercise(mode, users):
    inspector, qa, lead = users
    api = service.adapter(mode)
    api.publish("north", 1, [995, 1005])
    lot = service.receive(mode, "north", "PIN-7", "new", [u.pk for u in users])

    def submit(step, revision, values):
        if mode == "plain":
            return plain.submit(
                "north", inspector.pk, lot.pk, str(step), revision, values
            )
        response = offline(inspector, lot, step, revision, values)
        assert response.status_code == 200, response.content
        return int(response.json()["revision"])

    assert submit(1, 1, [995, 1006]) == 2
    assert submit(1, 1, [995, 1006]) == 2
    if mode == "rooms":
        interfaces(lot, qa)
    service.act("north", qa.pk, lot.pk, 2, "correct", "Regrind pins")
    service.act("north", qa.pk, lot.pk, 3, "prevent", "Add tool-wear check")
    api.publish("north", 2, [996, 1004])
    assert submit(2, 4, [995, 1005]) == 5
    for revision, actor in [(5, qa), (6, lead)]:
        if mode == "rooms":
            assert approve(actor, lot.pk, revision).ok
        else:
            plain.vote("north", actor.pk, lot.pk, revision)
    history = api.history("north", "PIN-7")
    assert audit(history, api.read("north", 1))[-1] == "released"
    assert api.read("north", 2) == [996, 1004]
    return history


def demonstrate():
    users = actors()
    expected = json.loads(Path(__file__).with_name("expected.json").read_text())
    for mode in ("plain", "rooms"):
        history = exercise(mode, users)
        assert history == expected
        print(mode, " -> ".join(event["state"] for event in history))
    assert DjangoStore().drain(rooms.receive, limit=7) == 7
    planned = [job.payload["state"] for job in Delivery.objects.order_by("pk")]
    assert sorted(planned) == ["quarantine", "released"]
    print("Mailroom planned only", planned)
