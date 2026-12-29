# Book a machine and deliver its inspection record

## Roomkit

Use Python 3.12, Git and a clean checkout. From the Roomkit root run
`bash compatibility/tutorial.sh`. It creates a temporary environment and
installs the seven pinned projects. It runs these Python blocks in sequence
as a Django test with an isolated database and in-memory files. The case
fixture seeds two workshops and supplies authenticated Django test clients.
See [the fixture](integration/tests/base.py). No email or cloud credentials
are needed. The checks simulate web requests and the Fieldroom server API.
They do not launch a browser or mobile client.

## Frontroom

Ada submits a booking through the rendered member form. A second submission
of the same form must return to the booking without creating a duplicate.

```python
from bookings.models import Reservation

member = case.visitor(case.ada)
form = case.open_member(member)
for _ in range(2):
    case.assertEqual(case.member_sends(member, form).status_code, 302)
booking = Reservation.objects.get()
case.assertEqual(booking.member_id, case.ada.pk)
```

## Fieldroom

The server exchanges a test bearer token for the current user. Compare the
same history request from a member of another workshop. For a device use
the real authentication backend in place of the test mapping.

```python
url = "/fieldroom/v1/resources/history"
with case.settings(ROOMS_TEST_TOKENS={"Bearer ada": case.ada.pk, "Bearer other": case.cleo.pk}):
    def history(actor):
        return member.get(url, HTTP_AUTHORIZATION="Bearer " + actor).json()["records"]
    case.assertEqual(history("other"), [])
    case.assertEqual(history("ada")[0]["values"]["kind"], "reservation.confirmed.v1")
```

## Storeroom

A manager stages an inspection. The server derives the document key from
the booking. An upload remains provisional until the business action commits.

```python
from hashlib import sha256
from django.core.files.base import ContentFile
from storeroom import documents

data = b"Inspection completed"
key = f"inspection-{booking.pk}"
intent = documents.reserve(tenant="north", key=key, request="device-42",
    expected=0, digest=sha256(data).hexdigest(), size=len(data))
documents.write("north", intent.pk, ContentFile(data))
```

## Engineroom

Use the existing Makerroom actor context. Restrict the resource to the
manager's workshop. The test closes over one pre-authorized upload token.
A real form must resolve its token against the current booking and tenant.

```python
from django import forms
from engineroom import Engine, ModelResource, operation
from integration.engineroom_way import context
from integration.operations import ISSUER
from mailroom.planner import Route
from storeroom.contrib.rooms import publish, open_reference

engine = Engine()
class Confirm(forms.Form):
    pass

@engine.register
class Inspections(ModelResource):
    key = "inspections"
    model = Reservation
    fields = ("status",)

    def scope(self, ctx):
        if ctx.actor.issuer != ISSUER:
            return Reservation.objects.none()
        return Reservation.objects.filter(slot__machine__workshop__slug=ctx.workspace,
                                          slot__machine__workshop__managers=ctx.actor.key)

    @operation(key="confirm", version=1, form=Confirm, allowed=lambda ctx, obj: True)
    def confirm(self, ctx, obj, values):
        return publish(ctx.workspace, intent.pk,
            authorize=lambda doc, row: doc.key == f"inspection-{obj.pk}" and self.scope(ctx).filter(pk=obj.pk).exists(),
            routes=lambda ref: [Route("v1", "archive", "copy", "inspector", ref)])

staff = engine.expose(name="staff", resource="inspections", actors=("user",),
                      fields=Inspections.fields, operations=("confirm",))
def confirm(user):
    return staff.execute(context(user, "north"), booking.pk, operation="confirm",
                         version=1, data={}, include_record=False)
case.assertFalse(confirm(case.south_manager).ok)
```

## Ledgerroom

Roll back a successful action. The file stays staged. Its publication,
history entry and planned outbound call must all roll back. Replay twice
and check that there is still only one event for the inspection.

```python
from django.db import transaction
from ledgerroom.django.models import Record
from storeroom.models import Revision
from mailroom.models import Delivery

events = Record.objects.filter(kind="document.published.v1")
with transaction.atomic():
    case.assertTrue(confirm(case.north_manager).ok)
    transaction.set_rollback(True)
case.assertFalse(events.exists() or Revision.objects.exists() or Delivery.objects.exists())
for _ in range(2):
    case.assertTrue(confirm(case.north_manager).ok)
case.assertEqual(events.count(), 1)
case.assertEqual(Revision.objects.count(), 1)
```

## Mailroom

A synthetic receiver checks the intended revision again at dispatch. It
returns normally only after reading the verified snapshot. Repeating the
worker must leave the accepted delivery alone.

```python
from mailroom.worker import work

received = []
def receive(job):
    with open_reference(job.plan.tenant, job.payload,
                        authorize=lambda rev: rev.document.key == key) as snapshot:
        received.append(snapshot.read())
work(receive)
work(receive)
case.assertEqual(received, [data])
case.assertEqual(Delivery.objects.get().state, "accepted")
```

## Backroom

Grant the operator read access to the upload dashboard. The site also
checks tenant membership before rendering upload metadata.

```python
from django.contrib.auth.models import Permission

case.north_manager.user_permissions.add(Permission.objects.get(
    content_type__app_label="storeroom", codename="view_upload"))
dashboard = "/operations/storeroom/uploads/"
case.assertContains(case.visitor(case.north_manager).get(dashboard), str(intent.pk))
case.assertEqual(case.visitor(case.south_manager).get(dashboard).status_code, 403)
```

A passing walkthrough proves this single configuration. It uses a synthetic
receiver, Django test clients and test-only tenant resolution. Keep the
[original five-project baseline](../../compatibility/README.md) for upgrade comparisons.
