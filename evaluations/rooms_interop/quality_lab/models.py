import uuid

from django.db import models


class Lot(models.Model):
    incarnation = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    tenant = models.CharField(max_length=16)
    code = models.CharField(max_length=24)
    mode = models.CharField(max_length=8)
    supplier = models.CharField(max_length=16)
    inspector = models.IntegerField()
    qa = models.IntegerField()
    lead = models.IntegerField()
    spec = models.IntegerField()
    count = models.IntegerField()
    revision = models.IntegerField(default=0)
    state = models.CharField(max_length=24, default="received")

    class Meta:
        unique_together = (("tenant", "mode", "code"),)


class Journal(models.Model):
    lot = models.ForeignKey(Lot, on_delete=models.PROTECT)
    revision = models.IntegerField()
    payload = models.JSONField()

    class Meta:
        unique_together = (("lot", "revision"),)


class Spec(models.Model):
    tenant = models.CharField(max_length=16)
    version = models.IntegerField()
    limits = models.JSONField()

    class Meta:
        unique_together = (("tenant", "version"),)


class Ack(models.Model):
    tenant = models.CharField(max_length=16)
    actor = models.IntegerField()
    command = models.CharField(max_length=36)
    body = models.JSONField()
    revision = models.IntegerField()

    class Meta:
        unique_together = (("tenant", "actor", "command"),)
