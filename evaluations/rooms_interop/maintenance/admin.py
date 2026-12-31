from django.contrib import admin

from .models import Repair


@admin.register(Repair)
class Monitor(admin.ModelAdmin):
    list_display = ("asset", "result")

    def get_queryset(self, request):
        return (
            super()
            .get_queryset(request)
            .filter(tenant=request.environ["lab.workspace"], technician=request.user.pk)
        )

    def has_change_permission(self, request, obj=None):
        return False

    has_add_permission = has_delete_permission = has_change_permission
