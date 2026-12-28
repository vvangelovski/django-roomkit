import datetime

from django.contrib.auth.models import Group, Permission
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from frontroom.seeding import check_debug, make_website
from wagtail.models import Page

from bookings.management.commands.seed import START
from bookings.models import Machine, Slot, Workshop
from integration.models import BookingPage


class Command(BaseCommand):
    help = "Makerroom's made-up data, the rights of its managers in Backroom, and a website. Again changes nothing."

    @transaction.atomic
    def handle(self, **options):
        check_debug()
        call_command("seed", **{**options, "stdout": self.stdout})
        group, _ = Group.objects.get_or_create(name="Workshop managers")
        group.permissions.set(Permission.objects.filter(
            content_type__app_label="bookings", codename__in=["view_slot", "view_reservation"],
        ))
        for workshop in Workshop.objects.filter(slug__in=["north", "south"]):
            for manager in workshop.managers.filter(username=f"{workshop.slug}-manager", is_staff=False):
                manager.is_staff = True
                manager.save()
                manager.groups.add(group)
        # For whoever doesn't get the first one.
        starts_at = START + datetime.timedelta(days=1)
        Slot.objects.get_or_create(
            machine=Machine.objects.get(workshop__slug="north", name="Laser cutter"), starts_at=starts_at,
            defaults={"ends_at": starts_at + datetime.timedelta(hours=2), "published": True},
        )
        if not BookingPage.objects.exists():
            self.make_page()

    def make_page(self):
        # A new Wagtail has a root and a welcome page. make_website() deletes what's below the root.
        if Page.objects.count() > 2:
            raise CommandError("There's a website with other pages in this database. This is only for an empty one.")
        make_website("Makerroom", BookingPage(
            title="Reserve a machine", slug="home", intro="Somebody else can take a slot while you look at this page.",
            body=[("openings", {"heading": "Openings"})],
        ))
