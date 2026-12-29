from django.contrib.auth.models import User
from fieldroom import FieldroomSite


class Site(FieldroomSite):
    def authenticate(self, request):
        name = {
            "Bearer relief": "relief",
            "Bearer supervisor": "supervisor",
            "Bearer demo": "tech",
            "Bearer other": "other",
            "Bearer lead": "lead",
        }.get(request.headers.get("Authorization"))
        return User.objects.filter(username=name).first() if name else None

    def get_workspace(self, request):
        return "south" if request.user.username == "other" else "north"
