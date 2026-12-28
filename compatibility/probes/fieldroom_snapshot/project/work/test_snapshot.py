from django.contrib.auth import get_user_model
from django.test import TestCase

from .models import Visit


class SnapshotTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        users = get_user_model().objects
        cls.ana, cls.boris = users.create_user("ana"), users.create_user("boris")
        cls.hers = Visit.objects.create(place="Pump 3", visitor=cls.ana, private_note="Rude customer", revision=4)
        cls.his = Visit.objects.create(place="Fan 12", visitor=cls.boris, private_note="Other")

    def get(self, path, name="ana"):
        return self.client.get(f"/fieldroom/v1/{path}", headers={"Authorization": name})

    def test_the_configuration_names_what_was_declared(self):
        answer = self.get("manifest")
        self.assertEqual(answer.status_code, 200, answer.content)
        self.assertIn("visits", answer.content.decode())
        self.assertNotIn("private_note", answer.content.decode())

    def test_a_snapshot_has_only_ones_own_records_and_the_declared_fields(self):
        before = list(Visit.objects.order_by("pk").values())
        for name, visit in (("ana", self.hers), ("boris", self.his)):
            answer = self.get("resources/visits", name)
            self.assertEqual(answer.status_code, 200, answer.content)
            self.assertEqual(answer.json()["records"], [
                {"id": str(visit.pk), "revision": str(visit.revision), "values": {"place": visit.place}, "actions": []}])
        self.assertEqual(list(Visit.objects.order_by("pk").values()), before)

    def test_nobody_else_gets_in(self):
        for path in ("manifest", "resources/visits"):
            self.assertEqual(self.get(path, "nobody").status_code, 401)
