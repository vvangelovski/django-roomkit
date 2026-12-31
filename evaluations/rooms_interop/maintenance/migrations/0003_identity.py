from typing import ClassVar

from django.db import migrations

from lifetime_migration_v1 import operations


class Migration(migrations.Migration):
    dependencies: ClassVar = [("maintenance", "0002_repair_evidence")]
    operations: ClassVar = operations("maintenance", "repair")
