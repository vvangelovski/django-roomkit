# Does it work with Django 6.2, before it's released?

Observed at 2026-12-28T17:05:17Z (UTC), with Roomkit a2a6092ad3407b1d36a1d7e072e09eb5819b58c7. Advisory, and apart from the check of released versions. A pass here is no promise of support.

Django: 7f097d7c2c20b1cd09754ee737665317f1ccb17e, from django/django main.
Control: row RC-7 of 2026-12-28, with frontroom 0.1.0b1, backroom 0.1.0b10, django 6.1.4, wagtail 8.1.1.
Engineroom: f604b74f0ecdec915f654afaa2890685956f2ae7, in both.
Fieldroom: 25b50fe6a22a30bd8eba424c492b02ce0dc967f4, in both.

| Combination | Result | |
|---|---|---|
| primary | works | Everything that the probes look at works, here and at this commit or prerelease. It isn't support for a release that doesn't exist yet. |

## Primary: works

Changed: django from 6.1.4 to 7f097d7c2c20b1cd09754ee737665317f1ccb17e. Everything else was asked for as in the control.

| Probe | Control | With this Django | Once more | Result |
|---|---|---|---|---|
| frontroom_backroom | works | works | not needed | works |
| makerroom | works | works | not needed | works |
| two_ways | works | works | not needed | works |
| fieldroom_snapshot | works | works | not needed | works |

- frontroom_backroom: Publish, view, submit and read by staff, on a new site. Django's test client, SQLite.
- makerroom: Both pages of Makerroom, with a race for one slot on PostgreSQL. Django's test client, no browser.
- two_ways: Makerroom directly and through Engineroom: all its tests both ways, and 30 steps that have to leave the same words and rows. PostgreSQL.
- fieldroom_snapshot: Fieldroom's Django package by itself: what it offers, and one person's own records. It only reads. No app, SQLite.

### Deprecation warnings of Django

They're no failures. The place is the nearest line outside of Django, and the package is the one that it belongs to.

**frontroom_backroom**, kinds of warnings: 6 only with this Django, 1 with both, 0 only with the control.

| With | Package | Warning | First place | Places | |
|---|---|---|---|---|---|
| only this Django | backroom | RemovedInDjango2029Warning | backroom/listing.py:80 | 3 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | modelcluster | RemovedInDjango2029Warning | modelcluster/fields.py:261 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | modelsearch | RemovedInDjango2029Warning | modelsearch/backends/database/sqlite/sqlite.py:96 | 4 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | taggit | RemovedInDjango2029Warning | taggit/managers.py:733 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | telepath | RemovedInDjango2029Warning | telepath/\_\_init\_\_.py:288 | 1 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | wagtail | RemovedInDjango2029Warning | wagtail/actions/base.py:41 | 339 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| both | the project | RemovedInDjango2028Warning | manage.py:9 | 1 | The EMAIL\_BACKEND setting is deprecated. Migrate to MAILERS before Django 2028. |

**makerroom**, kinds of warnings: 6 only with this Django, 1 with both, 0 only with the control.

| With | Package | Warning | First place | Places | |
|---|---|---|---|---|---|
| only this Django | backroom | RemovedInDjango2029Warning | backroom/listing.py:80 | 3 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | modelcluster | RemovedInDjango2029Warning | modelcluster/fields.py:261 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | modelsearch | RemovedInDjango2029Warning | modelsearch/backends/database/postgres/postgres.py:219 | 6 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | taggit | RemovedInDjango2029Warning | taggit/managers.py:733 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | telepath | RemovedInDjango2029Warning | telepath/\_\_init\_\_.py:288 | 1 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | wagtail | RemovedInDjango2029Warning | wagtail/actions/base.py:41 | 336 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| both | the project | RemovedInDjango2028Warning | manage.py:13 | 1 | The EMAIL\_BACKEND setting is deprecated. Migrate to MAILERS before Django 2028. |

**two_ways**, kinds of warnings: 6 only with this Django, 1 with both, 0 only with the control.

| With | Package | Warning | First place | Places | |
|---|---|---|---|---|---|
| only this Django | backroom | RemovedInDjango2029Warning | backroom/listing.py:80 | 3 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | modelcluster | RemovedInDjango2029Warning | modelcluster/fields.py:261 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | modelsearch | RemovedInDjango2029Warning | modelsearch/backends/database/postgres/postgres.py:219 | 6 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | taggit | RemovedInDjango2029Warning | taggit/managers.py:733 | 2 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | telepath | RemovedInDjango2029Warning | telepath/\_\_init\_\_.py:288 | 1 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| only this Django | wagtail | RemovedInDjango2029Warning | wagtail/actions/base.py:41 | 336 | django.utils.functional.cached\_property is deprecated. Use functools.cached\_property instead. |
| both | the project | RemovedInDjango2028Warning | manage.py:13 | 1 | The EMAIL\_BACKEND setting is deprecated. Migrate to MAILERS before Django 2028. |

**fieldroom_snapshot**, kinds of warnings: 0 only with this Django, 0 with both, 0 only with the control.

## Not covered

- No browser, phone or screen reader: every probe uses Django's test client.
- One Python and one version of each database, those of the runs below.
- A project that already has data. Every database is new, also when going back to the Django from before.

## Repeat it

With exactly this Django, from the same commit of Roomkit:

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 -m ops.preview --django 7f097d7c2c20b1cd09754ee737665317f1ccb17e --baseline RC-7 --engineroom f604b74f0ecdec915f654afaa2890685956f2ae7 --fieldroom 25b50fe6a22a30bd8eba424c492b02ce0dc967f4 --out build/preview
```

## Every run

Each happened once, also if several parts above use it. preview.json has every installed package.

### fieldroom_snapshot-d2c96cf2: works

Ran 3 tests: 3 passed.

Has to pass: test\_the\_configuration\_names\_what\_was\_declared passed, test\_a\_snapshot\_has\_only\_ones\_own\_records\_and\_the\_declared\_fields passed, test\_nobody\_else\_gets\_in passed.

Installed: python 3.12.3, Django 6.2.dev20261228163449 at 7f097d7c2c20b1cd09754ee737665317f1ccb17e, django-fieldroom 0.0.0 at 25b50fe6a22a30bd8eba424c492b02ce0dc967f4, SQLite 3.45.1.

```sh
python3.12 compatibility/probes/fieldroom_snapshot/run.py --fieldroom 25b50fe6a22a30bd8eba424c492b02ce0dc967f4 --details --django 7f097d7c2c20b1cd09754ee737665317f1ccb17e
```

### fieldroom_snapshot-e1149d9a: works

Ran 3 tests: 3 passed.

Has to pass: test\_the\_configuration\_names\_what\_was\_declared passed, test\_a\_snapshot\_has\_only\_ones\_own\_records\_and\_the\_declared\_fields passed, test\_nobody\_else\_gets\_in passed.

Installed: python 3.12.3, Django 6.1.4 from the package index, django-fieldroom 0.0.0 at 25b50fe6a22a30bd8eba424c492b02ce0dc967f4, SQLite 3.45.1.

```sh
python3.12 compatibility/probes/fieldroom_snapshot/run.py --fieldroom 25b50fe6a22a30bd8eba424c492b02ce0dc967f4 --details --django 6.1.4
```

### frontroom_backroom-d2c96cf2: works

Ran 6 tests: 6 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, Django 6.2.dev20261228163449 at 7f097d7c2c20b1cd09754ee737665317f1ccb17e, wagtail 8.1.1 from the package index, django-backroom 0.1.0b10 from the package index, frontroom 0.1.0b1 from the package index, SQLite 3.45.1.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --details --frontroom 0.1.0b1 --backroom 0.1.0b10 --django 7f097d7c2c20b1cd09754ee737665317f1ccb17e --wagtail 8.1.1
```

### frontroom_backroom-e1149d9a: works

Ran 6 tests: 6 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, Django 6.1.4 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b10 from the package index, frontroom 0.1.0b1 from the package index, SQLite 3.45.1.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --details --frontroom 0.1.0b1 --backroom 0.1.0b10 --django 6.1.4 --wagtail 8.1.1
```

### makerroom-d2c96cf2: works

Ran 48 tests: 47 passed, 1 skipped.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, Django 6.2.dev20261228163449 at 7f097d7c2c20b1cd09754ee737665317f1ccb17e, wagtail 8.1.1 from the package index, django-backroom 0.1.0b10 from the package index, frontroom 0.1.0b1 from the package index, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --details --frontroom 0.1.0b1 --backroom 0.1.0b10 --django 7f097d7c2c20b1cd09754ee737665317f1ccb17e --wagtail 8.1.1
```

### makerroom-e1149d9a: works

Ran 48 tests: 47 passed, 1 skipped.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, Django 6.1.4 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b10 from the package index, frontroom 0.1.0b1 from the package index, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --details --frontroom 0.1.0b1 --backroom 0.1.0b10 --django 6.1.4 --wagtail 8.1.1
```

### two_ways-d2c96cf2: works

Ran 113 tests: 112 passed, 1 skipped.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_what\_happens passed, test\_who\_gets\_nowhere passed.

Installed: python 3.12.3, Django 6.2.dev20261228163449 at 7f097d7c2c20b1cd09754ee737665317f1ccb17e, wagtail 8.1.1 from the package index, django-backroom 0.1.0b10 from the package index, frontroom 0.1.0b1 from the package index, engineroom 0.1.0.dev0 at f604b74f0ecdec915f654afaa2890685956f2ae7, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/two_ways/run.py --engineroom f604b74f0ecdec915f654afaa2890685956f2ae7 --details --frontroom 0.1.0b1 --backroom 0.1.0b10 --django 7f097d7c2c20b1cd09754ee737665317f1ccb17e --wagtail 8.1.1
```

### two_ways-e1149d9a: works

Ran 113 tests: 112 passed, 1 skipped.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_what\_happens passed, test\_who\_gets\_nowhere passed.

Installed: python 3.12.3, Django 6.1.4 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b10 from the package index, frontroom 0.1.0b1 from the package index, engineroom 0.1.0.dev0 at f604b74f0ecdec915f654afaa2890685956f2ae7, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/two_ways/run.py --engineroom f604b74f0ecdec915f654afaa2890685956f2ae7 --details --frontroom 0.1.0b1 --backroom 0.1.0b10 --django 6.1.4 --wagtail 8.1.1
```
