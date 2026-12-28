# Does it work with Django 6.2, before it's released?

Observed at 2026-12-28T12:00:00Z (UTC). Advisory, and apart from the check of released versions. A pass here is no promise of support.

Django: dddddddddddddddddddddddddddddddddddddddd, from django/django main.
Control: row RC-4 of 2026-12-28, with frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, backroom 0.1.0b9, django 5.2.20, wagtail 8.1.1.

| Combination | Result | |
|---|---|---|
| primary | regression | frontroom\_backroom: works. makerroom: behavior differs, twice, and the known good versions work here. Changing only django from 5.2.20 to dddddddddddddddddddddddddddddddddddddddd is enough to break it \(behavior differs\). Verified recovery: with only django back from dddddddddddddddddddddddddddddddddddddddd to 5.2.20, frontroom\_backroom: works, makerroom: works. This doesn't say which side has to change. |

## Primary: regression

Changed: django from 5.2.20 to dddddddddddddddddddddddddddddddddddddddd. Everything else was asked for as in the control.

| Probe | Control | With this Django | Once more | Result |
|---|---|---|---|---|
| frontroom_backroom | works | works | not needed | works |
| makerroom | works | behavior differs | behavior differs | regression |

- frontroom_backroom: Publish, view, submit and read by staff, on a new site. Django's test client, SQLite.
- makerroom: Both pages of Makerroom, with a race for one slot on PostgreSQL. Django's test client, no browser.

Verified recovery: django back to 5.2.20. frontroom_backroom: works (frontroom_backroom-fb07ada3-again), makerroom: works (makerroom-fb07ada3-again).

### Deprecation warnings of Django

They're no failures. The place is the nearest line outside of Django, and the package is the one that it belongs to.

**frontroom_backroom**, kinds of warnings: 1 only with this Django, 1 with both, 0 only with the control.

| With | Package | Warning | First place | Places | |
|---|---|---|---|---|---|
| only this Django | wagtail | RemovedInDjango2029Warning | wagtail/fields.py:142 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| both | the project | RemovedInDjango2028Warning | manage.py:13 | 1 | The EMAIL\_BACKEND setting is deprecated. Migrate to MAILERS before Django 2028. |

**makerroom**, kinds of warnings: 1 only with this Django, 1 with both, 0 only with the control.

| With | Package | Warning | First place | Places | |
|---|---|---|---|---|---|
| only this Django | wagtail | RemovedInDjango2029Warning | wagtail/fields.py:142 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| both | the project | RemovedInDjango2028Warning | manage.py:13 | 1 | The EMAIL\_BACKEND setting is deprecated. Migrate to MAILERS before Django 2028. |

## Not covered

- Engineroom wasn't tried. Name a commit of it with --engineroom.
- Fieldroom wasn't tried. Name a commit of it with --fieldroom.
- No browser, phone or screen reader: every probe uses Django's test client.
- One Python and one version of each database, those of the runs below.
- A project that already has data. Every database is new, also when going back to the Django from before.

## Repeat it

With exactly this Django, from the same commit of Roomkit:

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 -m ops.preview --django dddddddddddddddddddddddddddddddddddddddd --baseline RC-4 --out build/preview
```

## Every run

Each happened once, also if several parts above use it. preview.json has every installed package.

### frontroom_backroom-26b9907e: works

Ran 1 tests: 1 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, django-backroom 0.1.0b9 from the package index, Django 6.2.dev1 at dddddddddddddddddddddddddddddddddddddddd, wagtail 8.1.1 from the package index, unknown database.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --details --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django dddddddddddddddddddddddddddddddddddddddd --wagtail 8.1.1
```

### frontroom_backroom-fb07ada3: works

Ran 1 tests: 1 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, django-backroom 0.1.0b9 from the package index, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, unknown database.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --details --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django 5.2.20 --wagtail 8.1.1
```

### frontroom_backroom-fb07ada3-again: works

Ran 1 tests: 1 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, django-backroom 0.1.0b9 from the package index, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, unknown database.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --details --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django 5.2.20 --wagtail 8.1.1
```

### makerroom-26b9907e: behavior differs

1 of 3 tests failed.

Failed:

- test\_mr\_01\_a\_member\_reserves

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, django-backroom 0.1.0b9 from the package index, Django 6.2.dev1 at dddddddddddddddddddddddddddddddddddddddd, wagtail 8.1.1 from the package index, unknown database.

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --details --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django dddddddddddddddddddddddddddddddddddddddd --wagtail 8.1.1
```

### makerroom-26b9907e-again: behavior differs

1 of 3 tests failed.

Failed:

- test\_mr\_01\_a\_member\_reserves

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, django-backroom 0.1.0b9 from the package index, Django 6.2.dev1 at dddddddddddddddddddddddddddddddddddddddd, wagtail 8.1.1 from the package index, unknown database.

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --details --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django dddddddddddddddddddddddddddddddddddddddd --wagtail 8.1.1
```

### makerroom-fb07ada3: works

Ran 2 tests: 2 passed.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, django-backroom 0.1.0b9 from the package index, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, unknown database.

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --details --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django 5.2.20 --wagtail 8.1.1
```

### makerroom-fb07ada3-again: works

Ran 2 tests: 2 passed.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, django-backroom 0.1.0b9 from the package index, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, unknown database.

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --details --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django 5.2.20 --wagtail 8.1.1
```
