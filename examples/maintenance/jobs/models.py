from django.conf import settings
from django import forms
from django.db import models, transaction


class Job(models.Model):
    shop = models.CharField(max_length=40)
    asset = models.CharField(max_length=80)
    tech = models.IntegerField()
    manager = models.IntegerField()
    state = models.CharField(max_length=20, default="open")
    revision = models.IntegerField(default=1)
    notes = models.TextField(default="")


class Event(models.Model):
    job = models.ForeignKey(Job, on_delete=models.CASCADE)
    actor = models.IntegerField()
    action = models.CharField(max_length=16)
    reason = models.CharField(max_length=240, default="")
    priority = models.CharField(max_length=10, default="")


if settings.LAB_ROOMS:

    class Notice(models.Model):
        identity = models.CharField(max_length=64, unique=True)
        event = models.OneToOneField(Event, on_delete=models.PROTECT)
        recipient = models.IntegerField()

    class Evidence(models.Model):
        event = models.OneToOneField(Event, on_delete=models.PROTECT)
        revision = models.OneToOneField("storeroom.Revision", on_delete=models.PROTECT)


class Report(forms.Form):
    notes = forms.CharField(max_length=300)
    if settings.LAB_ROOMS:
        photo_token = forms.CharField(max_length=36, required=False)


class Approval(forms.Form):
    pass


class Repair(forms.Form):
    reason = forms.CharField(max_length=240)
    priority = forms.ChoiceField(choices=[("normal", "Normal"), ("urgent", "Urgent")])


class Changed(Exception):
    pass


def visible(shop, actor):
    return Job.objects.filter(models.Q(tech=actor) | models.Q(manager=actor), shop=shop)


def allowed(job, actor, action):
    if action == "inspect":
        return job.tech == actor and job.state in ("open", "repair_requested")
    return (
        action in ("approve", "request_repair")
        and job.manager == actor
        and actor != job.tech
        and job.state == "reported"
    )


@transaction.atomic
def apply(job, actor, action, values):
    changes = {
        "state": {
            "inspect": "reported",
            "approve": "closed",
            "request_repair": "repair_requested",
        }[action],
        "revision": job.revision + 1,
    }
    if action == "inspect":
        changes["notes"] = values["notes"]
    if not allowed(job, actor, action) or not Job.objects.filter(
        pk=job.pk,
        shop=job.shop,
        tech=job.tech,
        manager=job.manager,
        state=job.state,
        revision=job.revision,
    ).update(**changes):
        raise Changed
    event = Event.objects.create(
        job=job,
        actor=actor,
        action=action,
        **(values if action == "request_repair" else {}),
    )
    if settings.LAB_ROOMS:
        from .rooms import record

        record(job, event, values.get("photo_token"))
