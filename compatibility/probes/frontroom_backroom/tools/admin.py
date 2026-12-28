from django.contrib import admin

from .models import Request, Tool

admin.site.register(Tool)
admin.site.register(Request)
