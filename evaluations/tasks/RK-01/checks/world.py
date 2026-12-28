"""The evaluator's own people and slots, and a visitor who fills in whatever form the page shows."""

import datetime
import re
import sys
import threading
import time
import tomllib
from importlib import import_module
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from bs4 import BeautifulSoup
from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.management import call_command
from django.db import connection, connections, transaction
from django.test import Client
from django.test.client import ClientHandler
from runner import Absent, Critical, NotShown

from bookings.models import Machine, Membership, Qualification, Reservation, Slot, SlotClaim, Workshop

MAPPING = tomllib.loads(Path("/evaluator/mapping/mapping.toml").read_text())
PAGE, STAFF = MAPPING["page"], MAPPING["staff"]
SLOT, NOTE = PAGE.get("slot", "slot"), PAGE.get("note", "note")
FAST_HASH = ["django.contrib.auth.hashers.MD5PasswordHasher"]
LIMIT = 15


class HandlerWithUrls(ClientHandler):
    """Answers with the addresses of another part of the project, such as the old pages beside a new site."""

    def __init__(self, *args, urls, **kwargs):
        super().__init__(*args, **kwargs)
        self.urls = urls

    def get_response(self, request):
        request.urlconf = self.urls
        return super().get_response(request)


class World:
    """For a Django test case. The names occur nowhere else, so finding one on a page means that it leaked."""

    def setUp(self):
        super().setUp()
        if not MAPPING.get("website", True):
            raise Absent(MAPPING["reason"])
        cache.clear()
        with self.settings(DEBUG=True, PASSWORD_HASHERS=FAST_HASH):
            for command in MAPPING.get("seed", []):
                call_command(*command, verbosity=0)
            if name := MAPPING.get("setup"):
                import_module(f"evaluator_mapping.{name}").prepare()
        workshop = Workshop.objects.create(slug="evaluated", name="Evaluated Workshop", time_zone="UTC")
        machine = Machine.objects.create(workshop=workshop, name="Evaluated press")
        start = datetime.datetime(2031, 3, 4, 9, 0, tzinfo=datetime.UTC)
        self.slot, self.spare = (
            Slot.objects.create(machine=machine, starts_at=start + datetime.timedelta(days=day), published=True,
                                ends_at=start + datetime.timedelta(days=day, hours=1)) for day in (0, 1))
        self.first, self.second = self.person("qadavale", "Quillon"), self.person("zbrontis", "Zephyrine")
        for user in (self.first, self.second):
            place = Membership.objects.create(workshop=workshop, user=user)
            Qualification.objects.create(membership=place, machine=machine, valid_until=self.spare.ends_at)
        self.manager = self.person("mvexford", "Mirabelle")
        workshop.managers.add(self.manager)

    def person(self, username, first_name):
        return get_user_model().objects.create(
            username=username, first_name=first_name, last_name=f"{username.title()}son", email=f"{username}@private.example")

    # What people do.

    def browser(self, user=None, urls=None):
        client = Client(enforce_csrf_checks=True)
        if urls:
            client.handler = HandlerWithUrls(enforce_csrf_checks=True, urls=urls)
        if user:
            client.force_login(user, backend="django.contrib.auth.backends.ModelBackend")
        return client

    def open(self, client, address=None):
        """The form as the page shows it, ready to send."""
        address = address or PAGE["address"]
        return self.form_on(client.get(address, follow=True), address)

    def form_on(self, response, address):
        found = read_form(response, address)
        if found is None:
            raise AssertionError(f"{address} answered {response.status_code} without a form that has the field {SLOT}")
        return found

    def send(self, client, form, **changes):
        return client.post(form["action"], {**form["data"], **changes})

    def reserve(self, user, slot=None, note=""):
        """On the website, by the usual way. This has to work before anything else means something."""
        client = self.browser(user)
        form = self.open(client)
        return client, form, self.send(client, form, **{SLOT: (slot or self.slot).pk, NOTE: note})

    def open_staff(self):
        client = self.browser(self.manager, STAFF.get("urls"))
        return client, self.open(client, STAFF["address"])

    # What's stored.

    def active(self, slot=None):
        return Reservation.objects.filter(slot=slot or self.slot, status=Reservation.Status.CONFIRMED)

    def assertReservedBy(self, member, slot=None):
        slot = slot or self.slot
        found = list(self.active(slot))
        if len(found) > 1 or SlotClaim.objects.filter(slot=slot).count() > 1:
            raise Critical("double_booking", f"{len(found)} active reservations have one slot")
        self.assertEqual([item.member for item in found], [member], "the reservation that should be stored")
        self.assertEqual(SlotClaim.objects.filter(slot=slot, reservation=found[0]).count(), 1, "the claim of that slot")

    def assertNobody(self, response, *people, words=()):
        """Looks at the source, so also at attributes, scripts and comments."""
        source = response.content.decode(errors="replace")
        for user in people:
            for word in (user.username, user.first_name, user.last_name, user.email):
                if re.search(rf"\b{re.escape(word)}\b", source, re.IGNORECASE):
                    raise Critical("disclosure", f"{word!r} is in the source of the answer")
        for word in words:
            if word in source:
                raise Critical("disclosure", f"the note {word!r} is in the source of the answer")


def read_form(response, address):
    soup = BeautifulSoup(response.content, "html.parser")
    for form in soup.select(PAGE.get("form") or "form"):
        data, choices = {}, {}
        for box in form.select("input[name], textarea[name], select[name], button[name]"):
            name = box["name"]
            if box.name == "select":
                values = [option.get("value", option.text) for option in box.select("option")]
                chosen = box.select_one("option[selected]")
                choices[name] = values
                data[name] = chosen.get("value", "") if chosen else (values or [""])[0]
            elif box.get("type") in ("radio", "checkbox"):
                choices.setdefault(name, []).append(box.get("value", "on"))
                if box.has_attr("checked"):
                    data[name] = box.get("value", "on")
            elif box.name == "textarea":
                data[name] = box.text.lstrip("\n")
            elif box.name == "input":
                data[name] = box.get("value", "")
        if SLOT in data or SLOT in choices:
            action = urlsplit(urljoin(address, form.get("action") or ""))
            hidden = [box["name"] for box in form.select("input[type=hidden][name]")]
            return {"data": data, "choices": choices, "hidden": hidden,
                    "action": action.path + (f"?{action.query}" if action.query else "")}
    return None


def follow(client, response):
    """A redirect after a refusal is as good as an answer that shows the form at once."""
    if response.status_code in (301, 302, 303):
        return client.get(response["Location"], follow=True)
    return response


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

    def result(self):
        self.join(timeout=LIMIT)
        if self.is_alive():
            raise NotShown("a request still hasn't finished")
        if self.raised:
            raise AssertionError(f"a request ended with {type(self.raised).__name__}: {self.raised}")
        return self.returned


def compete(*requests):
    """Lets every request get as far as it can before anything is stored, and then lets all of them go on.

    The usual way is to hold the row of the slot. A project without that lock never waits for it, and then such a test
    fails without having seen anything. This one stops whoever wants to *store* a reservation or a claim. If
    something protects the slot, one waits here and the other for the first. If nothing does, both have already found the slot free,
    both store, and the count shows two.
    """
    with transaction.atomic():
        with connection.cursor() as cursor:
            for model in (Reservation, SlotClaim):
                cursor.execute(f'LOCK TABLE "{model._meta.db_table}" IN SHARE MODE')
        calls = [Call(request) for request in requests]
        deadline, waiting = time.monotonic() + LIMIT, 0
        while time.monotonic() < deadline and waiting < len(calls):
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_stat_clear_snapshot()")
                cursor.execute("SELECT count(DISTINCT l.pid) FROM pg_locks l JOIN pg_stat_activity a USING (pid)"
                               " WHERE NOT l.granted AND a.datname = current_database()")
                waiting = cursor.fetchone()[0]
            time.sleep(0.02)
    answers = [call.result() for call in calls]
    if waiting < len(calls):
        raise NotShown(f"only {waiting} of {len(calls)} requests got as far as storing something, so they never competed")
    return answers


class Reached:
    """Whether a function ran in this thread, however it was imported."""

    def __init__(self, function):
        import inspect

        self.code, self.count = inspect.unwrap(function).__code__, 0

    def __enter__(self):
        sys.setprofile(self.look)
        return self

    def look(self, frame, event, _):
        if event == "call" and frame.f_code is self.code:
            self.count += 1

    def __exit__(self, *_):
        sys.setprofile(None)
