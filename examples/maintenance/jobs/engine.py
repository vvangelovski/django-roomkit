from uuid import uuid4

from engineroom import ActorRef, CallContext, Engine, ModelResource, operation

from .models import (
    Approval,
    Handoff,
    Changed,
    Job,
    Repair,
    Report,
    allowed,
    apply,
    visible,
)

engine = Engine()


@engine.register
class Orders(ModelResource):
    model = Job
    key = "orders"
    fields = ("state", "asset")
    revision_field = "revision"

    def scope(self, ctx):
        return visible(ctx.workspace, int(ctx.actor.key))

    @operation(
        key="inspect",
        version=1,
        form=Report,
        allowed=lambda c, j: allowed(j, int(c.actor.key), "inspect"),
        conflict=Changed,
    )
    def inspect(self, ctx, job, values):
        apply(job, int(ctx.actor.key), "inspect", values)

    @operation(
        key="approve",
        version=1,
        form=Approval,
        allowed=lambda c, j: allowed(j, int(c.actor.key), "approve"),
        conflict=Changed,
    )
    def approve(self, ctx, job, values):
        apply(job, int(ctx.actor.key), "approve", values)

    @operation(
        key="request_repair",
        version=1,
        form=Repair,
        allowed=lambda c, j: allowed(j, int(c.actor.key), "request_repair"),
        conflict=Changed,
    )
    def request_repair(self, ctx, job, values):
        apply(job, int(ctx.actor.key), "request_repair", values)

    @operation(
        key="reassign",
        version=1,
        form=Handoff,
        allowed=lambda c, j: allowed(j, int(c.actor.key), "reassign"),
        conflict=Changed,
    )
    def reassign(self, ctx, job, values):
        apply(job, int(ctx.actor.key), "reassign", values)

    @operation(
        key="escalate",
        version=1,
        form=Handoff,
        allowed=lambda c, j: allowed(j, int(c.actor.key), "escalate"),
        conflict=Changed,
    )
    def escalate(self, ctx, job, values):
        apply(job, int(ctx.actor.key), "escalate", values)


staff = engine.expose(
    name="staff",
    resource="orders",
    actors=("user",),
    fields=Orders.fields,
    operations=("escalate", "reassign", "inspect", "approve", "request_repair"),
)


def execute(request, key, action, revision, data, version=1):
    ctx = CallContext(
        ActorRef("user", "lab", str(request.user.pk)), request.workspace, str(uuid4())
    )
    return staff.execute(
        ctx,
        key,
        operation=action,
        version=version,
        expected_revision=revision,
        data=data,
        include_record=False,
    ).status.value


def discover(request, key):
    ctx = CallContext(
        ActorRef("user", "lab", str(request.user.pk)), request.workspace, str(uuid4())
    )
    record = staff.get(ctx, key)
    return list(record.operations) if record else None
