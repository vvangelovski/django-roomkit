from decimal import Decimal
from hashlib import sha256

from decisionroom.dsl import Rules, money
from django import forms
from django.core.files.base import ContentFile
from django.db import transaction
from engineroom import Resource, operation, register
from flowroom import Conflict, Flow, end, first, quorum, task
from storeroom import documents

from binding import advance, bind, cast, fingerprint, identical, verify_case
from bridge import publish, verify_event

from .models import Purchase

amount = money("amount", Decimal(0), Decimal(10000))
policy = (
    Rules("purchase", 1, amount)
    .when("Capital", amount >= Decimal(500), then="panel")
    .when("Small", then="buyer")
    .build()
)
panel = Flow(
    "purchase",
    1,
    "review",
    review=task(quorum(2, "buyer", "finance"), "done"),
    done=end(),
)


def stage(order, data):
    # Trusted fixture setup before the purchase is exposed.
    intent = documents.reserve(
        tenant=order.tenant,
        key=f"quote-{order.pk}",
        request="initial",
        expected=0,
        digest=sha256(data).hexdigest(),
        size=len(data),
    )
    if intent.state == "reserved":
        documents.write(order.tenant, intent.pk, ContentFile(data))
    if not Purchase.objects.filter(
        pk=order.pk,
        tenant=order.tenant,
        revision=order.revision,
        first_actor=None,
        released=False,
        item=order.item,
        cents=order.cents,
        buyer=order.buyer,
        finance=order.finance,
        quote__in=["", str(intent.pk)],
    ).update(quote=str(intent.pk)):
        raise Conflict("Quote already staged or order changed")
    order.refresh_from_db()


def vote(state, seat, actor, step):
    return panel.apply(
        state, "vote", now=step, path="review", seat=seat, actor=str(actor)
    )


single = Flow("small", 1, "review", review=task(first("buyer"), "done"), done=end())


class Approval(forms.Form):
    preview = forms.CharField(min_length=64, max_length=64, strip=False)


def snapshot(row, revision):
    terms = {
        "item": row.item,
        "cents": row.cents,
        "quote": row.quote,
        "buyer": row.buyer,
        "finance": row.finance,
    }
    units, cents = divmod(row.cents, 100)
    facts = {"amount": f"{units}.{cents:02d}"}
    flow = panel if policy.evaluate(facts) == "panel" else single
    return bind(row, revision, row.buyer, terms, policy, facts, flow)


def verify(row, evidence):
    base = evidence["revision"]
    identical(row.evidence, evidence)
    identical(snapshot(row, base), evidence)
    identical(row.first_actor, row.buyer)
    votes = [("buyer", row.buyer)]
    dual = evidence["decision"]["value"] == "panel"
    if dual and row.released:
        votes.append(("finance", row.finance))
    identical(row.revision, base + len(votes))
    identical(row.released, len(votes) == 2 or not dual)
    verify_case(panel if dual else single, evidence, votes)


@register(Purchase)
class Orders(Resource):
    fields = ("item", "cents", "released")
    conflict = Conflict

    def get_queryset(self, request):
        return Purchase.objects.filter(tenant=request.workspace)

    def can_approve(self, request, order):
        expected = order.finance if order.first_actor else order.buyer
        return bool(
            order.quote
            and not order.released
            and request.user.pk == expected
            and request.user.pk != order.first_actor
        )

    @operation(form=Approval, version=2)
    def approve(self, request, order, *, preview):
        with transaction.atomic():
            row = self.get_queryset(request).select_for_update().get(pk=order.pk)
            if row.revision != order.revision or not self.can_approve(request, row):
                raise Conflict("Changed purchase")
            identical(preview, fingerprint(snapshot(row, row.revision)))
            pending = row.first_actor is not None
            evidence = snapshot(row, row.revision - int(pending))
            if pending:
                verify(row, evidence)
            else:
                identical(row.evidence, None)
            dual = evidence["decision"]["value"] == "panel"
            votes = [("buyer", row.buyer)]
            if pending:
                votes.append(("finance", row.finance))
            released = cast(panel if dual else single, evidence, votes)
            advance(row, released=released, first_actor=row.buyer, evidence=evidence)
            verify(row, evidence)
            if row.released:
                rev = documents.finalize(
                    row.tenant,
                    row.quote,
                    authorize=lambda doc, upload: (
                        doc.key == f"quote-{row.pk}" and doc.tenant == request.workspace
                    ),
                )
                identical(rev.number, 1)
                publish(row, "released", **release_facts(row, evidence))
                verify(Purchase.objects.get(pk=row.pk), evidence)
                verify_event(row, "released", **release_facts(row, evidence))


def release_facts(row, evidence):
    route = evidence["decision"]["value"]
    return {
        "buyer": row.buyer,
        "last": row.finance if route == "panel" else row.buyer,
        "quote": 1,
        "route": route,
        "binding": fingerprint(evidence),
    }


@transaction.atomic
def recover(workspace, actor, pk, base_revision, preview):
    """Read-only confirmation using the original approval preview."""
    row = (
        Purchase.objects.select_for_update()
        .filter(tenant=workspace, pk=pk, released=True)
        .first()
    )
    if row is None:
        raise Conflict("No matching release")
    current = snapshot(row, base_revision)
    identical(preview, fingerprint(current))
    dual = current["decision"]["value"] == "panel"
    if actor.pk == row.buyer:
        evidence = current
    elif dual and actor.pk == row.finance:
        evidence = snapshot(row, base_revision - 1)
    else:
        raise Conflict("Not a voter")
    verify(row, evidence)
    return verify_event(row, "released", **release_facts(row, evidence))
