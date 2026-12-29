"""Local experiment only. The demo tokens are public and grant no real identity."""

import json
from importlib import import_module

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST
from fieldroom import site

from .models import visible


def authenticate(request):
    request.user = site.authenticate(request)
    if not request.user or not request.user.is_active:
        return False
    request.workspace = site.get_workspace(request)
    return True


@require_GET
def profiles(request):
    return JsonResponse(
        {
            "Technician": "demo",
            "Relief": "relief",
            "Supervisor": "supervisor",
            "Manager": "lead",
            "Other workshop": "other",
        }
    )


@never_cache
@require_GET
def records(request):
    if not authenticate(request):
        return JsonResponse({"status": "unauthorized"}, status=401)
    backend = import_module("jobs." + settings.BACKEND)
    results = []
    jobs = list(visible(request.workspace, request.user.pk).order_by("pk"))
    batch = None
    if settings.BACKEND == "simple":
        from engineroom import operations_for
        from .models import Job

        batch = operations_for(request, Job, [job.pk for job in jobs])
    for job in jobs:
        operations = (
            batch.get(job.pk)
            if batch is not None
            else backend.discover(request, job.pk)
        )
        if operations is None:
            continue
        details = {"Latest report": job.notes}
        if job.state == "repair_requested":
            repair = job.event_set.filter(action="request_repair").latest("pk")
            details.update(
                {"Requested work": repair.reason, "Urgency": repair.priority}
            )
        results.append(
            {
                "id": job.pk,
                "revision": job.revision,
                "title": job.asset,
                "state": job.state,
                "details": details,
                "operations": operations,
            }
        )
        if settings.LAB_ROOMS:
            from .rooms import describe

            # The offline client alone supplies an upload token.
            for operation in operations:
                operation["inputs"] = [
                    field
                    for field in operation["inputs"]
                    if field["key"] != "photo_token"
                ]
            describe(results[-1], job)
    return JsonResponse({"records": results})


@never_cache
@require_POST
def submit(request, pk):
    if not authenticate(request):
        return JsonResponse({"status": "unauthorized"}, status=401)
    if request.content_type != "application/json":
        return JsonResponse({"status": "invalid"}, status=415)
    try:
        body = json.loads(request.body)
    except (ValueError, RecursionError):
        body = None
    if (
        not isinstance(body, dict)
        or set(body) != {"action", "version", "revision", "data"}
        or not isinstance(body["action"], str)
        or any(type(body[k]) is not int or body[k] < 1 for k in ("version", "revision"))
        or not isinstance(body["data"], dict)
        or not all(isinstance(v, str) for v in body["data"].values())
    ):
        return JsonResponse({"status": "invalid"}, status=400)
    backend = import_module("jobs." + settings.BACKEND)
    status = backend.execute(
        request,
        pk,
        body["action"],
        body["revision"],
        body["data"],
        version=body["version"],
    )
    code = {
        "ok": 200,
        "conflict": 409,
        "unsupported_version": 409,
        "unavailable": 404,
        "forbidden": 403,
        "invalid": 422,
    }[status]
    return JsonResponse({"status": status}, status=code)
