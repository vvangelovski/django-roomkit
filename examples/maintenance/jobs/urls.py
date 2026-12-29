from pathlib import Path

from django.http import HttpResponse
from django.urls import path
from fieldroom import site

from . import desk


def page(request, name):
    return HttpResponse(
        Path(__file__).with_name(name).read_text(),
        content_type="text/javascript" if name.endswith(".js") else "text/html",
    )


urlpatterns = [
    path("desk/", page, {"name": "desk.html"}),
    path("desk/profiles", desk.profiles),
    path("desk/records", desk.records),
    path("desk/records/<int:pk>", desk.submit),
    path("fieldroom/", site.urls),
    path("", page, {"name": "index.html"}),
    path("worker.js", page, {"name": "worker.js"}),
]
