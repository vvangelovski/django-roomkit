# Do they still work together?

Observed at 2026-12-28T12:00:00Z (UTC). Advisory: nothing here blocks or changes anything.

| Channel | Result | |
|---|---|---|
| pinned | works | Everything that the probes look at works. |
| released | unavailable | Not tried: frontroom isn't published on PyPI, and its main branch isn't a release. This is no regression. |
| development | incompatible | frontroom\_backroom: works. makerroom: behavior differs, twice, and the known good versions work here. Changing only frontroom from 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 to 61cc56bd7749c6f88cb00b47a963381d4764d732 is enough to break it \(behavior differs\). Verified recovery: the failing combination with only frontroom going back from 61cc56bd7749c6f88cb00b47a963381d4764d732 to 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 works in every probe \(frontroom\_backroom: works, makerroom: works\). This doesn't say which side has to change. |

Looked up once, for the whole report:

- frontroom: frontroom isn't published on PyPI, and its main branch isn't a release
- vvangelovski/django-backroom: d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7
- vvangelovski/frontroom: 61cc56bd7749c6f88cb00b47a963381d4764d732

## Pinned

**works**. Everything that the probes look at works.

Last known good: row RC-4 of 2026-12-28, with frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, backroom 0.1.0b9, django 5.2.20, wagtail 8.1.1.

Tried: frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, backroom 0.1.0b9, django 5.2.20, wagtail 8.1.1.

### frontroom_backroom: works

Publish, view, submit and read by staff, on a new site. Django's test client, SQLite.

| | Result | Run |
|---|---|---|
| As tried | works | frontroom_backroom-fb07ada3 |

### makerroom: works

Both pages of Makerroom, with a race for one slot on PostgreSQL. Django's test client, no browser.

| | Result | Run |
|---|---|---|
| As tried | works | makerroom-fb07ada3 |

## Released

**unavailable**. Not tried: frontroom isn't published on PyPI, and its main branch isn't a release. This is no regression.

Last known good: row RC-4 of 2026-12-28, with frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, backroom 0.1.0b9, django 5.2.20, wagtail 8.1.1.

## Development

**incompatible**. frontroom\_backroom: works. makerroom: behavior differs, twice, and the known good versions work here. Changing only frontroom from 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 to 61cc56bd7749c6f88cb00b47a963381d4764d732 is enough to break it \(behavior differs\). Verified recovery: the failing combination with only frontroom going back from 61cc56bd7749c6f88cb00b47a963381d4764d732 to 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 works in every probe \(frontroom\_backroom: works, makerroom: works\). This doesn't say which side has to change.

Last known good: row RC-4 of 2026-12-28, with frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, backroom 0.1.0b9, django 5.2.20, wagtail 8.1.1.

Tried: frontroom 61cc56bd7749c6f88cb00b47a963381d4764d732, backroom d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7, django 5.2.20, wagtail 8.1.1.

### frontroom_backroom: works

Publish, view, submit and read by staff, on a new site. Django's test client, SQLite.

| | Result | Run |
|---|---|---|
| As tried | works | frontroom_backroom-a3fda747 |

### makerroom: incompatible

Both pages of Makerroom, with a race for one slot on PostgreSQL. Django's test client, no browser.

| | Result | Run |
|---|---|---|
| As tried | behavior differs | makerroom-a3fda747 |
| The same once more, with exact versions | behavior differs | makerroom-a3fda747-again |
| Known good, here | works | makerroom-fb07ada3 |

| Package | Known good | Tried | Known good with only this changed | Tried with only this going back |
|---|---|---|---|---|
| frontroom | 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 | 61cc56bd7749c6f88cb00b47a963381d4764d732 | behavior differs | works |
| backroom | 0.1.0b9 | d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7 | works | behavior differs |

Failed in only one of two equal runs: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot.

### Going back

As tried, with only this package going back. A recovery is complete if every probe works.

| Package | To | frontroom_backroom | makerroom | Complete |
|---|---|---|---|---|
| frontroom | 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 | works | works | yes |

## Every run

Each happened once, also if several parts above use it.

#### frontroom_backroom-a3fda747: works

Ran 6 tests: 6 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 at d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7, frontroom 0.1.0a1 at 61cc56bd7749c6f88cb00b47a963381d4764d732, SQLite 3.45.1.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --frontroom 61cc56bd7749c6f88cb00b47a963381d4764d732 --backroom d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7 --django 5.2.20 --wagtail 8.1.1
```

#### frontroom_backroom-ccb1fc03: works

Ran 6 tests: 6 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 at d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, SQLite 3.45.1.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7 --django 5.2.20 --wagtail 8.1.1
```

#### frontroom_backroom-fb07ada3: works

Ran 6 tests: 6 passed.

Has to pass: test\_both\_directions passed.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 from the package index, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, SQLite 3.45.1.

```sh
python3.12 compatibility/probes/frontroom_backroom/run.py --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django 5.2.20 --wagtail 8.1.1
```

#### makerroom-0c63de40: behavior differs

5 of 48 tests failed.

Failed:

- test\_mr\_01\_a\_qualification\_has\_to\_last\_until\_the\_exact\_end
- test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told
- test\_mr\_05\_other\_content\_under\_the\_same\_id\_is\_refused
- test\_mr\_06\_an\_old\_page\_loses\_and\_keeps\_what\_was\_typed
- test\_mr\_08\_a\_refusal\_says\_nothing\_about\_who\_was\_first

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told error.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 from the package index, frontroom 0.1.0a1 at 61cc56bd7749c6f88cb00b47a963381d4764d732, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --frontroom 61cc56bd7749c6f88cb00b47a963381d4764d732 --backroom 0.1.0b9 --django 5.2.20 --wagtail 8.1.1
```

#### makerroom-a3fda747: behavior differs

6 of 48 tests failed.

Failed:

- test\_mr\_01\_a\_qualification\_has\_to\_last\_until\_the\_exact\_end
- test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told
- test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot
- test\_mr\_05\_other\_content\_under\_the\_same\_id\_is\_refused
- test\_mr\_06\_an\_old\_page\_loses\_and\_keeps\_what\_was\_typed
- test\_mr\_08\_a\_refusal\_says\_nothing\_about\_who\_was\_first

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot error, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told error.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 at d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7, frontroom 0.1.0a1 at 61cc56bd7749c6f88cb00b47a963381d4764d732, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --frontroom 61cc56bd7749c6f88cb00b47a963381d4764d732 --backroom d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7 --django 5.2.20 --wagtail 8.1.1
```

#### makerroom-a3fda747-again: behavior differs

5 of 48 tests failed.

Failed:

- test\_mr\_01\_a\_qualification\_has\_to\_last\_until\_the\_exact\_end
- test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told
- test\_mr\_05\_other\_content\_under\_the\_same\_id\_is\_refused
- test\_mr\_06\_an\_old\_page\_loses\_and\_keeps\_what\_was\_typed
- test\_mr\_08\_a\_refusal\_says\_nothing\_about\_who\_was\_first

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told error.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 at d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7, frontroom 0.1.0a1 at 61cc56bd7749c6f88cb00b47a963381d4764d732, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --frontroom 61cc56bd7749c6f88cb00b47a963381d4764d732 --backroom d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7 --django 5.2.20 --wagtail 8.1.1
```

#### makerroom-ccb1fc03: works

Ran 48 tests: 48 passed, 1 skipped.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 at d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom d3ed156d9c95fdd6a5ee41b6e44ba0b714769ec7 --django 5.2.20 --wagtail 8.1.1
```

#### makerroom-fb07ada3: works

Ran 48 tests: 48 passed, 1 skipped.

Has to pass: test\_mr\_02\_backroom\_and\_the\_website\_race\_for\_one\_slot passed, test\_mr\_02\_a\_member\_loses\_to\_staff\_and\_is\_told passed.

Installed: python 3.12.3, Django 5.2.20 from the package index, wagtail 8.1.1 from the package index, django-backroom 0.1.0b9 from the package index, frontroom 0.1.0a1 at 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774, PostgreSQL 16.16 \(Ubuntu 16.16-0ubuntu0.24.04.1\).

```sh
MAKERROOM_DATABASE=postgres PGHOST=localhost PGUSER=postgres python3.12 compatibility/probes/makerroom/run.py --frontroom 2dd068bbc96d5973d8e45c1cd35cc7d2bf21e774 --backroom 0.1.0b9 --django 5.2.20 --wagtail 8.1.1
```
