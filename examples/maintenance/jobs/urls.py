from django.conf import settings
from pathlib import Path

from django.http import HttpResponse
from django.urls import path
from fieldroom import site

from . import desk


def page(request, name):
    source = Path(__file__).with_name(name).read_text()
    if name == "index.html":
        from importlib.resources import files

        script = files("fieldroom").joinpath("static/fieldroom/outbox.js").read_text()
        import os
        from base64 import b64encode

        wasm = os.getenv("LAB_WASM")
        if wasm:
            data = b64encode(Path(wasm).read_bytes()).decode()
            script += (
                f'\nconst bytes=Uint8Array.from(atob("{data}"),c=>c.charCodeAt(0));'
            )
            script += "const nextStep=new WebAssembly.Instance(new WebAssembly.Module(bytes)).exports.next_step;"
        else:
            script += "\nconst nextStep=undefined;"
        source = source.replace("/* outbox */", script)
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
