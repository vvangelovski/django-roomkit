from typing import ClassVar

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True

    dependencies: ClassVar = []

    operations: ClassVar = [
        migrations.CreateModel(
            name="Ack",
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
                ("actor", models.IntegerField()),
                ("command", models.CharField(max_length=36)),
                ("body", models.JSONField()),
                ("revision", models.IntegerField()),
            ],
            options={
                "unique_together": {("tenant", "actor", "command")},
            },
        ),
        migrations.CreateModel(
            name="Lot",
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
                ("code", models.CharField(max_length=24)),
                ("mode", models.CharField(max_length=8)),
                ("supplier", models.CharField(max_length=16)),
                ("inspector", models.IntegerField()),
                ("qa", models.IntegerField()),
                ("lead", models.IntegerField()),
                ("spec", models.IntegerField()),
                ("count", models.IntegerField()),
                ("revision", models.IntegerField(default=0)),
                ("state", models.CharField(default="received", max_length=24)),
            ],
            options={
                "unique_together": {("tenant", "mode", "code")},
            },
        ),
        migrations.CreateModel(
            name="Spec",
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
                ("version", models.IntegerField()),
                ("limits", models.JSONField()),
            ],
            options={
                "unique_together": {("tenant", "version")},
            },
        ),
        migrations.CreateModel(
            name="Journal",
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
                ("revision", models.IntegerField()),
                ("payload", models.JSONField()),
                (
                    "lot",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        to="quality_lab.lot",
                    ),
                ),
            ],
            options={
                "unique_together": {("lot", "revision")},
            },
        ),
    ]
