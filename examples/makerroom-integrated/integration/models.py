from django.db import models
from frontroom.datablocks import DataPageMixin
from wagtail import blocks
from wagtail.admin.panels import FieldPanel
from wagtail.fields import StreamField
from wagtail.models import Page

from .blocks import OpeningsBlock


class BookingPage(DataPageMixin, Page):
    """A page that somebody writes in Wagtail. Reservations aren't in it: they're records of bookings."""

    intro = models.CharField(max_length=250, blank=True)
    body = StreamField([("text", blocks.RichTextBlock()), ("openings", OpeningsBlock())], blank=True)

    content_panels = [*Page.content_panels, FieldPanel("intro"), FieldPanel("body")]
    template = "frontroom/page.html"
