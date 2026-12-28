from django.urls import path
from fieldroom import site

urlpatterns = [path("fieldroom/", site.urls)]
