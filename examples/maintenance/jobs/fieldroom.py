from importlib import import_module

from django.conf import settings
from django.core.exceptions import ValidationError
from fieldroom import Action, Resource, site

from .models import Job, Report, allowed


class ManualOrders(Resource):
    key = "orders"
    model = Job
    fields = ("asset", "state")

    def get_queryset(self, request):
        return Job.objects.filter(
            shop=site.get_workspace(request), tech=request.user.pk
        )

    def has_action_permission(self, request, record, action):
        return allowed(record, request.user.pk, action.key)

    @Action(key="inspect", form=Report, offline=True)
    def inspect(self, request, record, cleaned_data):
        request.workspace = site.get_workspace(request)
        execute = import_module("jobs." + settings.BACKEND).execute
        if (
            execute(
                request,
                record.pk,
                "inspect",
                record.revision,
                cleaned_data,
            )
            != "ok"
        ):
            raise ValidationError("Refresh the order.")


if settings.BACKEND == "simple":
    from fieldroom.engineroom import FromEngineroom
    from . import simple  # register the request API before Fieldroom checks forms

    @site.register
    class Orders(FromEngineroom):
        key = "orders"
        model = Job
        fields = ("asset", "state")
        offline = ("inspect",)

        def get_queryset(self, request):
            request.workspace = site.get_workspace(request)
            return simple.Orders().get_queryset(request).filter(tech=request.user.pk)
else:
    site.register(ManualOrders)
