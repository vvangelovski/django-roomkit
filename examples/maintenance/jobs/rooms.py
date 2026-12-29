"""Optional evidence and local dispatch for the synthetic maintenance lab."""

from hashlib import sha256
from io import BytesIO
from uuid import UUID

from django.conf import settings
from django.core.files.base import ContentFile
from django.db import transaction
from django.http import JsonResponse, FileResponse, Http404
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_http_methods
from PIL import Image
from mailroom.api import Adapter, Rejected, Route, enqueue, work
from storeroom import documents
from storeroom.models import Upload, Revision

from .desk import authenticate
from .models import Changed, Evidence, Job, Notice, Event, allowed, visible


def key(job):
    return f"job-{job.pk}-inspection-{job.revision}"


@never_cache
@require_http_methods(["PUT"])
def stage(request, pk, revision, command_id):
    if not authenticate(request):
        raise Http404
    job = Job.objects.filter(shop=request.workspace, pk=pk, revision=revision).first()
    if not job or not allowed(job, request.user.pk, "inspect"):
        raise Http404
    data = request.read(524289)
    if len(data) > 524288:
        return JsonResponse({"error": "too_large"}, status=413)
    try:
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as image:
            if image.width * image.height > 4000000:
                raise ValueError
            suffix = image.format.lower()
            image.verify()
        with Image.open(BytesIO(data), formats=["JPEG", "PNG"]) as image:
            image.load()
    except (OSError, ValueError, SyntaxError, Image.DecompressionBombError):
        return JsonResponse({"error": "invalid_image"}, status=400)
    try:
        intent = documents.reserve(
            tenant=job.shop,
            key=key(job),
            request=str(command_id),
            expected=0,
            digest=sha256(data).hexdigest(),
            size=len(data),
            filename=f"inspection-{pk}-{revision}.{suffix}",
            content_type=f"image/{suffix}",
            author=str(request.user.pk),
        )
        if intent.state == "reserved":
            documents.write(job.shop, intent.pk, ContentFile(data))
        elif intent.state != "stored":
            raise documents.Conflict
    except documents.Conflict:
        return JsonResponse({"error": "review"}, status=409)
    return JsonResponse({"token": str(intent.pk)})


def record(job, event, token):
    payload = {"job": job.pk, "event": event.pk, "action": event.action}
    if token:
        try:
            staged = Upload.objects.get(
                pk=UUID(token),
                document__tenant=job.shop,
                document__key=key(job),
                author=str(event.actor),
                state="stored",
            )
            revision = documents.finalize(
                job.shop,
                staged.pk,
                authorize=lambda doc, row: (
                    doc.key == key(job)
                    and row.author == str(event.actor)
                    and allowed(job, event.actor, "inspect")
                ),
            )
        except (
            ValueError,
            Upload.DoesNotExist,
            documents.Conflict,
            documents.Unverified,
            PermissionError,
        ) as exc:
            raise Changed from exc
        Evidence.objects.create(event=event, revision=revision)
        payload["photo"] = {
            "key": revision.document.key,
            "number": revision.number,
            "digest": revision.upload.digest,
        }
    recipient = job.manager if event.action in ("inspect", "escalate") else job.tech
    enqueue(
        tenant=job.shop,
        source="maintenance",
        event_id=str(event.pk),
        event=payload,
        routes=lambda: [Route("v1", "dispatch", "notify", str(recipient), payload)],
    )
    if settings.LAB_LEDGER:
        from .history import append

        append(job, event, payload.get("photo"))
    if settings.LAB_DELIVER:
        transaction.on_commit(work, robust=True)


class Receiver:
    def observed(self, message):
        return Notice.objects.filter(
            identity=message.idempotency_key,
            event_id=message.payload["event"],
            event__job__shop=message.tenant,
            recipient=message.target,
        ).exists()

    def deliver(self, message):
        event = Event.objects.select_related("job").get(
            pk=message.payload["event"], job__shop=message.tenant
        )
        recipient = (
            event.job.manager
            if event.action in ("inspect", "escalate")
            else event.job.tech
        )
        if str(recipient) != message.target:
            raise Rejected
        Notice.objects.get_or_create(
            identity=message.idempotency_key, event=event, recipient=recipient
        )


def destination():
    return Adapter(provider=Receiver())


def describe(record, job):
    if settings.LAB_LEDGER:
        from .history import timeline

        record["details"]["History"] = timeline(job)
    event = job.event_set.order_by("-pk").first()
    if event:
        record["details"]["Dispatch"] = (
            "Delivered locally" if hasattr(event, "notice") else "No receipt"
        )
    report = job.event_set.filter(action="inspect").order_by("-pk").first()
    if report and hasattr(report, "evidence"):
        upload = report.evidence.revision.upload
        if not upload.withdrawn:
            record["attachment"] = {"event": report.pk, "label": upload.filename}


@never_cache
@require_GET
def download(request, pk, event_id):
    if not authenticate(request):
        raise Http404
    try:
        evidence = Evidence.objects.get(
            event_id=event_id,
            event__job_id=pk,
            event__job__in=visible(request.workspace, request.user.pk),
        )
        rev = evidence.revision
        stream = documents.open_revision(
            request.workspace, rev.document.key, rev.number
        )
    except (
        Evidence.DoesNotExist,
        Revision.DoesNotExist,
        documents.Unverified,
        FileNotFoundError,
    ):
        raise Http404 from None
    response = FileResponse(
        stream,
        as_attachment=True,
        filename=rev.upload.filename,
        content_type="application/octet-stream",
    )
    response["X-Content-Type-Options"] = "nosniff"
    return response
