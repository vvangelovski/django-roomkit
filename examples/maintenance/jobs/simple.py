from engineroom import Resource, available_operations, operation, register
from engineroom import execute as dispatch

from .models import Handoff, Changed, Job, Repair, Report, allowed, apply, visible


@register(Job)
class Orders(Resource):
    fields = ("state", "asset")
    conflict = Changed

    def get_queryset(self, request):
        return visible(request.workspace, request.user.pk)

    def can_inspect(self, request, job):
        return allowed(job, request.user.pk, "inspect")

    @operation(form=Report)
    def inspect(self, request, job, **values):
        apply(job, request.user.pk, "inspect", values)

    def can_approve(self, request, job):
        return allowed(job, request.user.pk, "approve")

    @operation
    def approve(self, request, job):
        apply(job, request.user.pk, "approve", {})

    def can_request_repair(self, request, job):
        return allowed(job, request.user.pk, "request_repair")

    @operation(form=Repair)
    def request_repair(self, request, job, **values):
        apply(job, request.user.pk, "request_repair", values)

    def can_reassign(self, request, job):
        return allowed(job, request.user.pk, "reassign")

    @operation(form=Handoff)
    def reassign(self, request, job, **values):
        apply(job, request.user.pk, "reassign", values)

    def can_escalate(self, request, job):
        return allowed(job, request.user.pk, "escalate")

    @operation(form=Handoff)
    def escalate(self, request, job, **values):
        apply(job, request.user.pk, "escalate", values)


def execute(request, key, action, revision, data, version=1):
    result = dispatch(
        request, Job, key, action, revision=revision, data=data, version=version
    )
    return result.status.value


def discover(request, key):
    return available_operations(request, Job, key)
