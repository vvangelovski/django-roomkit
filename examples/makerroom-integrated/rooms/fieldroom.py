from django.db.models import CharField, Exists, OuterRef, Value
from django.db.models.functions import Cast, Concat
from fieldroom import Resource, site
from ledgerroom.django.models import Record

from bookings.models import Reservation


@site.register
class History(Resource):
    key = "history"
    model = Record
    fields = ("stream", "kind")

    def get_queryset(self, request):
        owned = Reservation.objects.filter(member=request.user).annotate(
            key=Concat(Value("reservation:"), Cast("pk", CharField())),
            workspace=Cast("slot__machine__workshop_id", CharField()),
        ).filter(key=OuterRef("stream"), workspace=OuterRef("tenant"))
        return Record.objects.filter(
            Exists(owned), kind__in=["reservation.confirmed.v1", "reservation.cancelled.v1"]
        ).order_by("pk")
