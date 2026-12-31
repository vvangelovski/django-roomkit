from decisionroom.dsl import Rules, boolean
from django import forms
from django.core.exceptions import PermissionDenied
from django.db import transaction
from fieldroom import Action, Resource, site
from flowroom import Conflict, Flow, end, first, task

from binding import advance, bind, cast, fingerprint, identical, verify_case
from bridge import publish, verify_event

from .models import Repair

halt = boolean("halt")
policy = (
    Rules("inspection", 1, halt)
    .when("Unsafe", halt.is_(True), then="isolate")
    .when("Safe", then="return")
    .build()
)
review = Flow(
    "inspection", 1, "review", review=task(first("technician"), "done"), done=end()
)


def snapshot(job, revision, result):
    return bind(
        job,
        revision,
        job.technician,
        {"asset": job.asset, "technician": job.technician, "result": result},
        policy,
        {"halt": result == "stop"},
        review,
    )


def verify(job, evidence):
    identical(job.evidence, evidence)
    identical(snapshot(job, job.revision - 1, job.result), evidence)
    verify_case(review, evidence, [("technician", job.technician)])


class Inspection(forms.Form):
    preview = forms.CharField(min_length=64, max_length=64, strip=False)
    result = forms.ChoiceField(
        choices=[("stop", "Stop motor"), ("pass", "Return to service")]
    )


@site.register
class Repairs(Resource):
    key = "repairs"
    model = Repair
    fields = ("asset", "result")

    def get_queryset(self, request):
        return Repair.objects.filter(
            tenant=site.get_workspace(request), technician=request.user.pk
        )

    @Action(key="inspect", form=Inspection, version=2, offline=True)
    def inspect(self, request, job, cleaned_data):
        if (
            job.result
            or not self.get_queryset(request)
            .filter(pk=job.pk, revision=job.revision)
            .exists()
        ):
            raise PermissionDenied
        try:
            identical(job.evidence, None)
            evidence = snapshot(job, job.revision, cleaned_data["result"])
            identical(cleaned_data["preview"], fingerprint(evidence))
            identical(cast(review, evidence, [("technician", request.user.pk)]), True)
            advance(job, result=cleaned_data["result"], evidence=evidence)
            verify(job, evidence)
            publish(job, "inspected", **inspection_facts(job, evidence))
            verify(Repair.objects.get(pk=job.pk), evidence)
            verify_event(job, "inspected", **inspection_facts(job, evidence))
        except Conflict as exc:
            raise PermissionDenied from exc


def inspection_facts(job, evidence):
    return {
        "result": job.result,
        "actor": job.technician,
        "route": evidence["decision"]["value"],
        "binding": fingerprint(evidence),
    }


@transaction.atomic
def recover(workspace, actor, pk, base_revision, preview):
    job = (
        Repair.objects.select_for_update()
        .filter(tenant=workspace, pk=pk, technician=actor.pk)
        .first()
    )
    if job is None or not job.result:
        raise Conflict("No matching inspection")
    evidence = snapshot(job, base_revision, job.result)
    identical(preview, fingerprint(evidence))
    verify(job, evidence)
    return verify_event(job, "inspected", **inspection_facts(job, evidence))
