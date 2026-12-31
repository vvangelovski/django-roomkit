from django.db import models


class Purchase(models.Model):
    tenant = models.CharField(max_length=16)
    item = models.CharField(max_length=32)
    cents = models.PositiveIntegerField()
    buyer = models.IntegerField()
    finance = models.IntegerField()
    revision = models.IntegerField(default=1)
    first_actor = models.IntegerField(null=True)
    released = models.BooleanField(default=False)
    quote = models.CharField(max_length=128, blank=True)
    evidence = models.JSONField(null=True)
