from django.urls import path
from fieldroom import site

from integration.urls import urlpatterns as web

urlpatterns = [path("fieldroom/", site.urls), *web]
