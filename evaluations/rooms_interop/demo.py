import sys
from uuid import UUID

import django
from django.core.management import call_command


def setup():
    django.setup()
    call_command("migrate", run_syncdb=True, verbosity=0, interactive=False)


def actors():
    from django.contrib.auth.models import User

    return [User.objects.create(username=name) for name in ("ada", "ben")]


def target_fields(record, actor, workspace):
    """Only for composing a NEW fixture command from its original snapshot."""
    from fieldroom.protocol import Command

    if "account_id" in Command.__annotations__:
        from django.test import Client

        snapshot = (
            Client(**{"lab.actor": actor, "lab.workspace": workspace})
            .get("/field/v1/manifest")
            .json()
        )
        return {
            "incarnation": str(record.incarnation),
            "workspace": snapshot["workspace"],
            "account_id": snapshot["account"]["id"],
        }
    if "incarnation" in Command.__annotations__:
        return {"incarnation": str(record.incarnation)}
    return {}


def inspect(user, job, workspace="north", **changes):
    from django.test import Client

    from binding import fingerprint
    from maintenance.fieldroom import snapshot

    if "command_id" in changes and "answers" in changes:
        # An existing envelope must reach the protocol parser unchanged.
        command = changes
    else:
        command = {
            **target_fields(job, user, workspace),
            "command_id": str(UUID(int=job.pk, version=4)),
            "base_revision": "1",
            "action_version": 2,
            "answers": {"result": "stop"},
        }
        command.update(changes)
        answers = command["answers"].copy()
        if "preview" not in answers:
            # Reconstruct the demo envelope at the submitted base, even after reload.
            # Real callers should retain the exact answers from the first request.
            base = command["base_revision"]
            revision = (
                int(base)
                if isinstance(base, str)
                and base.isascii()
                and base.isdigit()
                and len(base) <= 10
                else job.revision
            )
            answers["preview"] = fingerprint(
                snapshot(job, revision, answers.get("result"))
            )
        command["answers"] = answers
    return Client(**{"lab.actor": user, "lab.workspace": workspace}).post(
        f"/field/v1/resources/repairs/{job.pk}/actions/inspect",
        command,
        content_type="application/json",
    )


def approve(actor, order, revision, workspace="north", preview=None):
    from django.test import RequestFactory
    from engineroom import execute

    from binding import fingerprint
    from procurement.operations import snapshot

    request = RequestFactory().post("/")
    request.user = actor
    request.workspace = workspace
    return execute(
        request,
        type(order),
        order.pk,
        "approve",
        revision=revision,
        version=2,
        data={
            "preview": fingerprint(snapshot(order, revision))
            if preview is None
            else preview
        },
    )


def purchase(a, b, cents=50000):
    from procurement.models import Purchase
    from procurement.operations import stage

    order = Purchase.objects.create(
        tenant="north", item="rotor", cents=cents, buyer=a.pk, finance=b.pk
    )
    stage(order, b"rotor quote")
    return order


def demo(domain):
    from mailroom.models import Delivery

    from bridge import DjangoStore, receive
    from maintenance.models import Repair

    a, b = actors()
    if domain == "maintenance":
        job = Repair.objects.create(tenant="north", asset="mill", technician=a.pk)
        print(inspect(a, job).json())
        job.refresh_from_db()
        assert job.result == "stop"
    elif domain == "procurement":
        job = purchase(a, b)
        for i, user in enumerate((a, b), 1):
            outcome = approve(user, job, i)
            job.refresh_from_db()
            print(outcome.status, job.revision, job.released)
            assert outcome.ok and job.released == (i == 2)
    else:
        raise ValueError(domain)
    count = DjangoStore().drain(receive, limit=1)
    print("planned", count, Delivery.objects.get().state)


if __name__ == "__main__":
    setup()
    demo(sys.argv[1])
