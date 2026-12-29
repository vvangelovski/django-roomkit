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


class Report(forms.Form):
    notes = forms.CharField(max_length=300)


class Approval(forms.Form):
    pass


class Changed(Exception):
    pass


def visible(shop, actor):
    return Job.objects.filter(models.Q(tech=actor) | models.Q(manager=actor), shop=shop)


def allowed(job, actor, action):
    if action == "inspect":
        return job.tech == actor and job.state == "open"
    return (
        action == "approve"
        and job.manager == actor
        and actor != job.tech
        and job.state == "reported"
    )


@transaction.atomic
def apply(job, actor, action, values):
    changes = {
        "state": "reported" if action == "inspect" else "closed",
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
    Event.objects.create(job=job, actor=actor, action=action)
