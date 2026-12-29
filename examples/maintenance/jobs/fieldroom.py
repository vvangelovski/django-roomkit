from importlib import import_module

from django.conf import settings
from django.core.exceptions import ValidationError
from fieldroom import Action, Resource, site

from .models import Job, Report, allowed


@site.register
class Orders(Resource):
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
