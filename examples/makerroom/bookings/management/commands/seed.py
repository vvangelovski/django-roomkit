import datetime

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from bookings.models import Machine, Membership, Qualification, Slot, Workshop

START = datetime.datetime(2030, 6, 3, 8, 0, tzinfo=datetime.UTC)
END = START + datetime.timedelta(hours=2)


class Command(BaseCommand):
    help = "Fills the database with made-up workshops and people. Running it again changes nothing."

    @transaction.atomic
    def handle(self, **options):
        if not settings.DEBUG:
            raise CommandError("These accounts have a known password, so this needs DEBUG.")
        north = self.workshop("north", "North Workshop", "Europe/Skopje", "Laser cutter")
        self.workshop("south", "South Workshop", "Europe/Lisbon", "Kiln")
        self.member("ada", north, END + datetime.timedelta(days=200))
        self.member("ben", north, END + datetime.timedelta(days=100))
        # Runs out in the middle of the slot.
        self.member("cleo", north, START + datetime.timedelta(hours=1))
        if options["verbosity"]:
            self.stdout.write("Log in as ada, ben, cleo, north-manager or south-manager, with the password demo.")

    def workshop(self, slug, name, time_zone, machine_name):
        workshop, _ = Workshop.objects.get_or_create(slug=slug, defaults={"name": name, "time_zone": time_zone})
        workshop.managers.add(self.user(f"{slug}-manager"))
        machine, _ = Machine.objects.get_or_create(workshop=workshop, name=machine_name)
        Slot.objects.get_or_create(machine=machine, starts_at=START, defaults={"ends_at": END, "published": True})
        return machine

    def member(self, username, machine, valid_until):
        membership, _ = Membership.objects.get_or_create(workshop=machine.workshop, user=self.user(username))
        Qualification.objects.get_or_create(
            membership=membership, machine=machine, defaults={"valid_until": valid_until},
        )

    def user(self, username):
        user, created = get_user_model().objects.get_or_create(username=username)
        if created:
            user.set_password("demo")
            user.save()
        return user
