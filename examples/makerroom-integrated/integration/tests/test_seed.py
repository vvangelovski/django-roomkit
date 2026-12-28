from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command
from django.test import TestCase
from wagtail.models import Page

from integration.models import BookingPage

from .base import Integrated


class SeedTests(Integrated, TestCase):
    def test_a_second_run_adds_nothing(self):
        def stored():
            return {model._meta.label: list(model.objects.order_by("pk").values()) for model in apps.get_models()}

        before = stored()
        with self.settings(DEBUG=True):
            call_command("seed_integration", verbosity=0)
        self.assertEqual(stored(), before)

    def test_who_there_is(self):
        self.assertEqual(
            set(get_user_model().objects.filter(is_staff=True).values_list("username", flat=True)),
            {"north-manager", "south-manager"},
        )
        self.assertFalse(get_user_model().objects.filter(is_superuser=True).exists())

    def test_refuses_to_run_without_debug(self):
        with self.settings(DEBUG=False), self.assertRaises(CommandError):
            call_command("seed_integration", verbosity=0)

    def test_leaves_a_website_with_pages_alone(self):
        BookingPage.objects.all().delete()
        root = Page.objects.get(depth=1)
        root.add_child(instance=Page(title="Theirs", slug="theirs"))
        Page.objects.get(slug="theirs").add_child(instance=Page(title="More", slug="more"))
        with self.settings(DEBUG=True), self.assertRaises(CommandError):
            call_command("seed_integration", verbosity=0)
        self.assertTrue(Page.objects.filter(slug="more").exists())


class ProjectTests(TestCase):
    def test_the_migrations_are_up_to_date(self):
        call_command("makemigrations", check=True, dry_run=True, verbosity=0)
