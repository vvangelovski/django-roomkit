from django.contrib.auth.views import LoginView, LogoutView
from django.urls import path

from bookings import views

urlpatterns = [
    path("", views.openings, name="openings"),
    path("reserve/", views.reserve, name="reserve"),
    path("staff/reserve/", views.staff_reserve, name="staff_reserve"),
    path("reservations/<int:pk>/cancel/", views.cancel, name="cancel"),
    path("login/", LoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(), name="logout"),
]
