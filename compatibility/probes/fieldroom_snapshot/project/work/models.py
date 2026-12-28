from django.conf import settings
from django.db import models


class Visit(models.Model):
    place = models.CharField(max_length=100)
    visitor = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE)
    private_note = models.TextField()
    revision = models.PositiveIntegerField(default=1)
