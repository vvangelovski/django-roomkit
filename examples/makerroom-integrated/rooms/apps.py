import json

from django.apps import AppConfig
from django.db.models.signals import post_save


class RoomsConfig(AppConfig):
    name = "rooms"

    def ready(self):
        post_save.connect(record, sender="bookings.Reservation")


def record(sender, instance, created, raw, using, update_fields, **kwargs):
    """Makerroom's reserve and cancel services both save inside atomic()."""
    from ledgerroom import Event
    from ledgerroom.django.store import DjangoStore

    if raw or not (created or (update_fields and "status" in update_fields
                              and instance.status == sender.Status.CANCELLED)):
        return
    stream = f"reservation:{instance.pk}"
    DjangoStore(using=using).append(Event(
        str(instance.slot.machine.workshop_id), stream, 1 if created else 2,
        f"{stream}:{instance.status}", f"reservation.{instance.status}.v1",
        json.dumps({"slot": instance.slot_id}),
    ))
