from typing import ClassVar

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies: ClassVar = [
        ("maintenance", "0001_initial"),
    ]

    operations: ClassVar = [
        migrations.AddField(
            model_name="repair",
            name="evidence",
            field=models.JSONField(null=True),
        ),
    ]
