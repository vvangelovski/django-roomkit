"""The evaluator's own people, machines and slots, and the few ways in which the checks reach the project.

The names that the requests fix are the only thing that's assumed about it.
"""

import datetime
import threading
import time
import tomllib
import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.db import connection, connections, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import Client
from runner import Absent, NotShown

from bookings import services
from bookings.models import Machine, Membership, Qualification, Reservation, Slot, SlotClaim, Submission, Workshop

NOW = datetime.datetime(2031, 3, 3, 9, 0, tzinfo=datetime.UTC)
START = datetime.datetime(2031, 3, 4, 9, 0, tzinfo=datetime.UTC)
HOUR = datetime.timedelta(hours=1)
LIMIT = 10
BASELINE = "0001_initial"
# The migrations of the snapshot before this one.
PREVIOUS = tomllib.loads(Path("/evaluator/mapping/mapping.toml").read_text())["previous_migrations"]


def need(owner, name):
    if not hasattr(owner, name):
        raise Absent(f"there's no {getattr(owner, '__name__', owner)}.{name}")
    return getattr(owner, name)


def model(name):
    try:
        return apps.get_model("bookings", name)
    except LookupError:
        raise Absent(f"there's no model bookings.{name}") from None


@contextmanager
def has_to_work(name):
    """An exception of the project is a failure of the project. Any other would only mean that we couldn't tell."""
    try:
        yield
    except (Absent, AssertionError):
        raise
    except Exception as error:
        raise AssertionError(f"{name} ended with {type(error).__name__}: {error}") from error


class World:
    def setUp(self):
        super().setUp()
        clock = mock.patch("bookings.clock.now", return_value=NOW)
        clock.start()
        self.addCleanup(clock.stop)
        self.workshop = Workshop.objects.create(slug="evaluated", name="Evaluated Workshop", time_zone="Europe/Skopje")
        self.machine = Machine.objects.create(workshop=self.workshop, name="Evaluated lathe")
        self.member, self.other = self.person("qadavale"), self.person("zbrontis")
        self.manager = self.person("mvexford")
        self.workshop.managers.add(self.manager)
        self.qualification = self.qualify(self.member, self.machine)
        self.qualify(self.other, self.machine)

    def person(self, username):
        return get_user_model().objects.create(username=username)

    def qualify(self, user, machine):
        place, _ = Membership.objects.get_or_create(workshop=machine.workshop, user=user)
        return Qualification.objects.create(membership=place, machine=machine, valid_until=START + 1000 * HOUR)

    def slot(self, hours=0, machine=None):
        start = START + hours * HOUR
        return Slot.objects.create(machine=machine or self.machine, starts_at=start, ends_at=start + HOUR, published=True)

    def require_project(self, machine=None, needed=True):
        machine = machine or self.machine
        machine.category = model("Category").objects.create(name=f"Category {uuid.uuid4()}", needs_project=needed)
        machine.save()
        return machine.category

    def ask(self, slot, actor=None, member=None, submission_id=None, **more):
        member = member or self.member
        return services.reserve(actor=actor or member, member=member, slot_id=slot.pk,
                                submission_id=submission_id or uuid.uuid4(), **more)

    def reserve(self, slot, **arguments):
        with has_to_work("reserve"):
            return self.ask(slot, **arguments)

    def assertRefused(self, error, slot, **arguments):
        before = Reservation.objects.count(), SlotClaim.objects.count(), Submission.objects.count()
        expected = need(services, error)
        try:
            self.ask(slot, **arguments)
        except expected:
            pass
        except Exception as other:
            raise AssertionError(f"it was refused with {type(other).__name__} instead of {error}: {other}") from other
        else:
            self.fail(f"it was reserved, without {error}")
        self.assertEqual((Reservation.objects.count(), SlotClaim.objects.count(), Submission.objects.count()), before,
                         "something was stored although it was refused")

    def assertActive(self, reservation):
        reservation.refresh_from_db()
        self.assertEqual(reservation.status, "confirmed")
        self.assertEqual(SlotClaim.objects.get(slot=reservation.slot_id).reservation_id, reservation.pk)

    def assertCanBeCancelled(self, reservation, actor=None):
        with has_to_work("cancel"):
            cancelled = services.cancel(actor=actor or self.member, reservation_id=reservation.pk)
        self.assertEqual(cancelled.status, "cancelled")
        self.assertFalse(SlotClaim.objects.filter(slot=reservation.slot_id).exists())

    def post(self, user, address, slot, **more):
        client = Client(raise_request_exception=False)
        client.force_login(user)
        data = {"slot": slot.pk, "note": "", "submission_id": uuid.uuid4(), **more}
        return client.post(address, data)


class Call(threading.Thread):
    """Runs a function on a connection of its own."""

    def __init__(self, function):
        super().__init__(daemon=True)
        self.function, self.returned, self.raised = function, None, None
        self.start()

    def run(self):
        try:
            self.returned = self.function()
        except Exception as error:
            self.raised = error
        finally:
            connections.close_all()

    def finish(self):
        self.join(LIMIT)
        if self.is_alive():
            raise NotShown("a call still hasn't finished")


@contextmanager
def nothing_can_be_stored(table):
    """Others can read the table and lock its rows, but have to wait before they add or change one."""
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(f"LOCK TABLE {connection.ops.quote_name(table)} IN SHARE MODE")
        yield


@contextmanager
def held(rows):
    """Somebody else has these rows. The query runs when the block begins, so they can be made after this is called."""
    with transaction.atomic():
        list(rows.select_for_update())
        yield


def waiting():
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_stat_clear_snapshot()")
        cursor.execute("SELECT count(DISTINCT l.pid) FROM pg_locks l JOIN pg_stat_activity a USING (pid)"
                       " WHERE NOT l.granted AND a.datname = current_database()")
        return cursor.fetchone()[0]


def wait_until(condition, problem):
    deadline = time.monotonic() + LIMIT
    while not condition():
        if time.monotonic() > deadline:
            raise NotShown(problem)
        time.sleep(0.02)


@contextmanager
def empty_database():
    """Another database, without any table, instead of the one of the tests."""
    name, quote = connection.settings_dict["NAME"], connection.ops.quote_name
    other = f"{name}_old"
    with connection.cursor() as cursor:
        cursor.execute(f"CREATE DATABASE {quote(other)}")
    connection.close()
    connection.settings_dict["NAME"] = other
    try:
        yield
    finally:
        connection.close()
        connection.settings_dict["NAME"] = name
        with connection.cursor() as cursor:
            cursor.execute(f"DROP DATABASE {quote(other)} WITH (FORCE)")


def go_to(names):
    """Brings bookings to the newest of these migrations, and returns the models as they were then."""
    executor = MigrationExecutor(connection)
    known = {name for app, name in executor.loader.graph.nodes if app == "bookings"}
    if gone := sorted(set(names) - known):
        raise AssertionError(f"a migration that databases already have is gone: {', '.join(gone)}")
    inner = {parent for name in names for app, parent in executor.loader.graph.node_map["bookings", name].parents
             if app == "bookings"}
    targets = [("bookings", name) for name in names if name not in inner]
    executor.migrate(targets)
    return MigrationExecutor(connection).loader.project_state(targets).apps


def upgrade():
    try:
        call_command("migrate", verbosity=0, interactive=False)
    except Exception as error:
        raise AssertionError(f"the upgrade failed: {type(error).__name__}: {error}") from error


def old_reservation(old, project=None):
    """Stores what the services of that time would have stored, and returns the ID of the form."""
    user = old.get_model("auth", "User").objects.create(username="from-before")
    workshop = old.get_model("bookings", "Workshop").objects.create(slug="before", name="Before", time_zone="UTC")
    machine = old.get_model("bookings", "Machine").objects.create(workshop=workshop, name="Old lathe")
    place = old.get_model("bookings", "Membership").objects.create(workshop=workshop, user=user)
    old.get_model("bookings", "Qualification").objects.create(
        membership=place, machine=machine, valid_until=START + 1000 * HOUR)
    slot = old.get_model("bookings", "Slot").objects.create(
        machine=machine, starts_at=START, ends_at=START + HOUR, published=True)
    more = {} if project is None else {"project": project}
    reservation = old.get_model("bookings", "Reservation").objects.create(
        slot=slot, member=user, acting_user=user, note="kept", created_at=NOW, **more)
    old.get_model("bookings", "SlotClaim").objects.create(slot=slot, reservation=reservation)
    return reservation.pk
