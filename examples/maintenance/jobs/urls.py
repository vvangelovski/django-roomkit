from django.conf import settings
from pathlib import Path

from django.http import HttpResponse
from django.urls import path
from fieldroom import site

from . import desk


def page(request, name):
    source = Path(__file__).with_name(name).read_text()
    if settings.LAB_ROOMS and name == "index.html":
        source = source.replace(
            "<!-- optional upload -->",
            '<label>Inspection photo (optional)<input type="file" accept="image/png,image/jpeg"></label>',
        )
    return HttpResponse(
        source,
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

if settings.LAB_ROOMS:
    from . import rooms

    urlpatterns += [
        path("evidence/<int:pk>/<int:revision>/<uuid:command_id>", rooms.stage),
        path("desk/records/<int:pk>/evidence/<int:event_id>", rooms.download),
    ]
