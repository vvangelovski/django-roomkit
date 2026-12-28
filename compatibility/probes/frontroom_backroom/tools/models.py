from django.db import models


class Tool(models.Model):
    name = models.CharField(max_length=80)
    is_listed = models.BooleanField("on the website", default=False)

    def __str__(self):
        return self.name


class Request(models.Model):
    tool = models.ForeignKey(Tool, models.PROTECT)
    name = models.CharField(max_length=80)

    def __str__(self):
        return f"{self.tool} for {self.name}"
