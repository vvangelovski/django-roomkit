from typing import ClassVar

from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies: ClassVar = []

    operations: ClassVar = [
        migrations.CreateModel(
            name="Repair",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                ("tenant", models.CharField(max_length=16)),
                ("asset", models.CharField(max_length=32)),
                ("technician", models.IntegerField()),
                ("revision", models.IntegerField(default=1)),
                ("result", models.CharField(blank=True, max_length=32)),
            ],
        ),
    ]
