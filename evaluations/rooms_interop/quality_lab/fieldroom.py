from django import forms
from django.core.exceptions import ValidationError
from fieldroom import Action, Resource, site

from .models import Lot
from .service import sample


class Gauge(forms.Form):
    readings = forms.CharField(max_length=9)


@site.register
class Inspections(Resource):
    key = "lots"
    model = Lot
    fields = ("code", "spec", "count", "state")

    def get_queryset(self, request):
        return Lot.objects.filter(
            mode="rooms", tenant=site.get_workspace(request), inspector=request.user.pk
        )

    @Action(key="measure", form=Gauge, offline=True)
    def measure(self, request, lot, cleaned_data):
        parts = cleaned_data["readings"].split(",")
        if any(not x.isascii() or not x.isdecimal() for x in parts):
            raise ValidationError("Whole micrometres required")
        try:
            sample(lot, request.user.pk, [int(x) for x in parts])
        except ValueError as exc:
            raise ValidationError("Check count and range") from exc
