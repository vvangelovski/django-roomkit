import zoneinfo

from django.conf import settings
from django.db import models

from . import clock


class Workshop(models.Model):
    slug = models.SlugField(unique=True)
    name = models.CharField(max_length=100)
    time_zone = models.CharField(max_length=50)
    managers = models.ManyToManyField(settings.AUTH_USER_MODEL, related_name="managed_workshops", blank=True)

    def __str__(self):
        return self.name


class Machine(models.Model):
    workshop = models.ForeignKey(Workshop, models.CASCADE, related_name="machines")
    name = models.CharField(max_length=100)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workshop", "name"], name="machine_once_per_workshop")]

    def __str__(self):
        return self.name


class Membership(models.Model):
    workshop = models.ForeignKey(Workshop, models.CASCADE, related_name="memberships")
    user = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="memberships")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["workshop", "user"], name="member_once_per_workshop")]

    def __str__(self):
        return f"{self.user} in {self.workshop}"


class Qualification(models.Model):
    """A member may use a machine until a moment."""

    membership = models.ForeignKey(Membership, models.CASCADE, related_name="qualifications")
    machine = models.ForeignKey(Machine, models.CASCADE, related_name="qualifications")
    valid_until = models.DateTimeField()

    class Meta:
        constraints = [models.UniqueConstraint(fields=["membership", "machine"], name="qualified_once_per_machine")]

    def __str__(self):
        return f"{self.membership}: {self.machine} until {self.valid_until:%Y-%m-%d %H:%M}"


class SlotQuerySet(models.QuerySet):
    def bookable(self):
        """Published, and still to come. Also the ones that are taken."""
        return self.filter(published=True, starts_at__gt=clock.now())

    def managed_by(self, user):
        return self.filter(machine__workshop__in=user.managed_workshops.all())


class Slot(models.Model):
    """A fixed time on one machine, made in advance."""

    machine = models.ForeignKey(Machine, models.CASCADE, related_name="slots")
    starts_at = models.DateTimeField()
    ends_at = models.DateTimeField()
    published = models.BooleanField(default=False)

    objects = SlotQuerySet.as_manager()

    class Meta:
        ordering = ["starts_at", "pk"]
        constraints = [
            models.UniqueConstraint(fields=["machine", "starts_at"], name="slot_once_per_start"),
            models.CheckConstraint(condition=models.Q(ends_at__gt=models.F("starts_at")), name="slot_ends_after_start"),
        ]

    def __str__(self):
        zone = zoneinfo.ZoneInfo(self.machine.workshop.time_zone)
        start, end = self.starts_at.astimezone(zone), self.ends_at.astimezone(zone)
        return f"{self.machine}, {self.machine.workshop}: {start:%d %B %Y, %H:%M} to {end:%H:%M}"

    @property
    def taken(self):
        return hasattr(self, "claim")


class Reservation(models.Model):
    """What was agreed, also after it was cancelled. Who has a slot now is in SlotClaim."""

    class Status(models.TextChoices):
        CONFIRMED = "confirmed"
        CANCELLED = "cancelled"

    slot = models.ForeignKey(Slot, models.PROTECT, related_name="reservations")
    member = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="reservations")
    acting_user = models.ForeignKey(settings.AUTH_USER_MODEL, models.PROTECT, related_name="+")
    status = models.CharField(max_length=20, choices=Status, default=Status.CONFIRMED)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(default=clock.now)
    cancelled_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return f"{self.member}: {self.slot} ({self.status})"


class SlotClaim(models.Model):
    """Who has a slot now. The database allows one for each slot."""

    slot = models.OneToOneField(Slot, models.PROTECT, related_name="claim")
    reservation = models.OneToOneField(Reservation, models.PROTECT, related_name="claim")

    def __str__(self):
        return str(self.reservation)


class Submission(models.Model):
    """A form that led to a reservation, so that sending it again doesn't lead to another."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, models.CASCADE, related_name="+")
    key = models.UUIDField()
    payload = models.JSONField()
    reservation = models.ForeignKey(Reservation, models.CASCADE, related_name="submissions")

    class Meta:
        constraints = [models.UniqueConstraint(fields=["actor", "key"], name="submission_once_per_actor")]

    def __str__(self):
        return str(self.key)
