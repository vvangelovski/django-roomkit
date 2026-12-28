from django.conf import settings
from django.contrib.auth import get_user_model
from fieldroom import FieldroomSite


class Site(FieldroomSite):
    def authenticate(self, request):
        pk = settings.ROOMS_TEST_TOKENS.get(request.headers.get("Authorization"))
        if pk is not None:
            return get_user_model().objects.filter(pk=pk).first()
