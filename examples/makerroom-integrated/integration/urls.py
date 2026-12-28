from django.contrib import admin
from django.contrib.auth.views import LogoutView
from django.urls import path
from django.views.generic import RedirectView
from frontroom.urls import site_patterns

from bookings import views

admin.site.site_header = admin.site.site_title = "Makerroom"

urlpatterns = [
    # Makerroom's own view for cancelling. It goes on to "openings", which is the first page here.
    path("reservations/<int:pk>/cancel/", views.cancel, name="cancel"),
    path("openings/", RedirectView.as_view(url="/"), name="openings"),
    path("logout/", LogoutView.as_view(), name="logout"),
    # Backroom at /data/, Wagtail at /cms/, and its pages everywhere else, so this comes last.
    *site_patterns(admin.site),
]
