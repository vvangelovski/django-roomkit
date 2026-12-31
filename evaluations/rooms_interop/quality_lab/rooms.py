import json
from hashlib import sha256

from decisionroom.dsl import Rules, category, integer
from django.core.files.base import ContentFile
from ledgerroom import Event
from ledgerroom.django.store import DjangoStore
from mailroom.api import Route
from mailroom.planner import ledger_sender
from storeroom import documents

from .service import validate_stream


def publish(tenant, version, limits):
    data = json.dumps(limits).encode()
    intent = documents.reserve(
        tenant=tenant,
        key="pin-spec",
        request=f"issue-{version}",
        expected=version - 1,
        digest=sha256(data).hexdigest(),
        size=len(data),
    )
    if intent.state == "reserved":
        documents.write(tenant, intent.pk, ContentFile(data))
    return documents.finalize(
        tenant,
        intent.pk,
        authorize=lambda doc, _: doc.tenant == tenant and doc.key == "pin-spec",
    )


def read(tenant, version):
    return json.loads(documents.read_bytes(tenant, "pin-spec", version))


def sampling_policy():
    field = category("rating", "new", "rated")
    policy = (
        Rules("sampling", 1, field)
        .when("Enhanced", field.is_("new"), then=2)
        .when("Normal", then=1)
        .build()
    )
    return policy


def supplier(name):
    answer = sampling_policy().decide({"rating": name})
    return answer.value, answer.evidence


def gauge_policy(limits):
    low = integer("minimum", 0, 2000)
    high = integer("maximum", 0, 2000)
    policy = (
        Rules("gauge", 1, low, high)
        .when("Under", low < limits[0], then="fail")
        .when("Over", high > limits[1], then="fail")
        .when("In band", then="pass")
        .build()
    )
    return policy


def measure(values, limits):
    answer = gauge_policy(limits).decide(
        {"minimum": min(values), "maximum": max(values)}
    )
    return answer.value == "pass", answer.evidence


def record(lot, event, evidence):
    stream = f"lot:{lot.code}"
    body = json.dumps({"event": event, "decision": evidence}, sort_keys=True)
    DjangoStore().append(
        Event(
            lot.tenant,
            stream,
            lot.revision,
            f"{stream}:{lot.revision}",
            event["kind"],
            body,
        )
    )


def history(tenant, code):
    events = []
    proofs = []
    for entry in DjangoStore().read(tenant, f"lot:{code}"):
        data = json.loads(entry.body)
        event = data["event"]
        if event["revision"] != entry.revision or event["kind"] != entry.kind:
            raise ValueError("inconsistent envelope")
        events.append(event)
        proofs.append(data["decision"])
    limits = validate_stream(events, tenant, code, read)
    for event, proof in zip(events, proofs, strict=True):
        if event["kind"] == "receive":
            decision = sampling_policy().decide({"rating": event["supplier"]})
        elif event["kind"] == "sample":
            values = event["values"]
            decision = gauge_policy(limits).decide(
                {"minimum": min(values), "maximum": max(values)}
            )
        else:
            if proof is not None:
                raise ValueError("unexpected decision")
            continue
        # The approved rule, never the rule supplied by the stored receipt.
        if json.dumps(decision.evidence, sort_keys=True) != json.dumps(
            proof, sort_keys=True
        ):
            raise ValueError("incorrect decision")
    return events


def routes(entry):
    state = json.loads(entry.body)["event"]["state"]
    if state in ("quarantine", "released"):
        return [Route("v1", "quality", "notify", "desk:1", {"state": state})]
    return []


receive = ledger_sender(routes)
