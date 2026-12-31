from typing import ClassVar

from django.db import migrations

from lifetime_migration_v1 import operations


class Migration(migrations.Migration):
    dependencies: ClassVar = [("quality_lab", "0001_initial")]
    operations: ClassVar = operations("quality_lab", "lot")
