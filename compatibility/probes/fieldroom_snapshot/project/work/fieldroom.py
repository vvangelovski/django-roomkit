from fieldroom import Resource, site

from .models import Visit


@site.register
class MyVisits(Resource):
    """No actions, so nothing can be written through it."""

    key = "visits"
    model = Visit
    fields = ("place",)

    def get_queryset(self, request):
        return Visit.objects.filter(visitor=request.user).order_by("pk")
