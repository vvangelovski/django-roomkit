from backroom import site_urls
from django.contrib import admin
from django.urls import path
from fieldroom import site

urlpatterns = [
    path("classic/", admin.site.urls),
    path("staff/", site_urls(admin.site, name="staff")),
    path("field/", site.urls),
]
