import uuid

from django.db import models


class Repair(models.Model):
    incarnation = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    tenant = models.CharField(max_length=16)
    asset = models.CharField(max_length=32)
    technician = models.IntegerField()
    revision = models.IntegerField(default=1)
    result = models.CharField(max_length=32, blank=True)
    evidence = models.JSONField(null=True)
