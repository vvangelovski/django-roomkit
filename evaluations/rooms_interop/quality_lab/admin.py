from django import forms
from django.contrib import admin
from frontroom.forms import PublicFormMixin

from .models import Lot


class SupplierResponse(PublicFormMixin, forms.Form):
    lot = forms.ModelChoiceField(queryset=Lot.objects.none())

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lot"].queryset = self.records


@admin.register(Lot)
class Monitor(admin.ModelAdmin):
    list_display = ("code", "supplier", "state", "revision")

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .filter(tenant=request.environ["lab.workspace"], qa=request.user.pk)
        )

    def has_change_permission(self, request, obj=None):
        return False

    has_add_permission = has_delete_permission = has_change_permission
