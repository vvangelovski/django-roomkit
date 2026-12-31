"""Frozen SQLite migration operations for the two lab resources."""

import uuid
from typing import Any

from django.db import migrations, models


def operations(app: str, model: str) -> list[Any]:
    def populate(apps: Any, editor: Any) -> None:
        rows = apps.get_model(app, model).objects.using(editor.connection.alias)
        for key in list(rows.values_list("pk", flat=True)):
            rows.filter(pk=key).update(incarnation=uuid.uuid4())

    def protect(apps: Any, editor: Any) -> None:
        if editor.connection.vendor != "sqlite":
            raise RuntimeError("Only rehearsed on SQLite")
        table = apps.get_model(app, model)._meta.db_table
        issued = f"{table}_issued"
        editor.execute(f"CREATE TABLE {issued} (token TEXT PRIMARY KEY NOT NULL)")
        editor.execute(f"INSERT INTO {issued} SELECT incarnation FROM {table}")
        editor.execute(f"""CREATE TRIGGER {table}_identity BEFORE UPDATE ON {table}
            WHEN NEW.id IS NOT OLD.id OR NEW.incarnation IS NOT OLD.incarnation
            BEGIN SELECT RAISE(ABORT,'immutable record identity'); END""")
        editor.execute(f"""CREATE TRIGGER {table}_reserve AFTER INSERT ON {table}
            BEGIN
            SELECT RAISE(ABORT,'invalid or retired identity')
            WHERE length(NEW.incarnation) != 32 OR NEW.incarnation GLOB '*[^0-9a-f]*'
            OR EXISTS (SELECT 1 FROM {issued} WHERE token=NEW.incarnation);
            INSERT INTO {issued} VALUES (NEW.incarnation);
            END""")

    return [
        migrations.AddField(
            model, "incarnation", models.UUIDField(null=True, editable=False)
        ),
        migrations.RunPython(populate),
        migrations.AlterField(
            model,
            "incarnation",
            models.UUIDField(default=uuid.uuid4, unique=True, editable=False),
        ),
        migrations.RunPython(protect),
    ]
