from django.contrib.auth import get_user_model
from fieldroom import FieldroomSite


class Site(FieldroomSite):
    def authenticate(self, request):
        """The name is the token. That's enough for a test, and for nothing else."""
        return get_user_model().objects.filter(username=request.headers.get("Authorization", "")).first()
