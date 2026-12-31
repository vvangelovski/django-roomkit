from django.core.exceptions import PermissionDenied
from django.db import transaction
from engineroom import Resource, operation, register
from flowroom import Flow, end, quorum, task

from binding import cast

from .models import Lot
from .service import check_review

panel = Flow(
    "disposition", 1, "review", review=task(quorum(2, "qa", "lead"), "done"), done=end()
)


@register(Lot)
class Disposition(Resource):
    fields = ("code", "state")

    def get_queryset(self, request):
        return Lot.objects.filter(mode="rooms", tenant=request.workspace)

    def can_release(self, request, row):
        return (row.state, request.user.pk) in {
            ("eligible", row.qa),
            ("review", row.lead),
        }

    @operation
    def release(self, request, record):
        from .service import append

        with transaction.atomic():
            row = self.get_queryset(request).select_for_update().get(pk=record.pk)
            if row.revision != record.revision or not self.can_release(request, row):
                raise PermissionDenied
            history = check_review(row)
            votes = [("qa", row.qa)]
            if row.state == "review":
                votes.append(("lead", row.lead))
                history = history[:-1]
            snapshot = {
                "tenant": row.tenant,
                "record": "quality_lab.lot",
                "id": row.pk,
                "starter": row.qa,
                "history": history,
            }
            done = cast(panel, snapshot, votes)
            append(row, "vote", "released" if done else "review", actor=request.user.pk)
