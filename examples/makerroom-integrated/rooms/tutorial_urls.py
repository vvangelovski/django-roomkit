from django.contrib import admin
from django.urls import path
from backroom import site_urls
from storeroom.contrib.backroom import StoreroomMixin
from .urls import urlpatterns as web


class Documents(StoreroomMixin, admin.AdminSite):
    def storeroom_tenant(self, request):
        return "north" if request.user.username == "north-manager" else None


urlpatterns = [path("operations/", site_urls(Documents(name="documents"))), *web]
