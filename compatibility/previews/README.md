# Previews worth keeping

Each is about one Django that wasn't released, on the day in its name. They're history, they aren't rows of [the table](../README.md), and none of them is support.
[How to make one](../README.md#the-next-django-before-its-released) is beside the table.

| Date | Django | Compared with | Result |
|---|---|---|---|
| [2026-12-28](2026-12-28/preview.md) | 6.2 alpha, `main` at `7f097d7` | Row RC-7, with Django 6.1.4 | Works. The new warnings are about one thing |

## 2026-12-28

There was no prerelease of 6.2 on PyPI and no branch `stable/6.2.x`, so this is `main` of django/django. Frontroom 0.1.0b1, Backroom 0.1.0b10 and Wagtail 8.1.1 are the
newest releases, and none of them limits Django from above. Nothing had to be forced, and pip changed no other package.

| | Django 6.1.4 | Django 6.2 alpha |
|---|---|---|
| Frontroom and Backroom, a new site | works, 6 tests | works, 6 tests |
| Makerroom, with its race on PostgreSQL | works, 47 passed and 1 skipped | the same |
| Makerroom directly and through Engineroom `f604b74` | works, 30 equal steps | works, 30 equal steps |
| Fieldroom's Django package at `25b50fe`, only reading | works, 3 tests | works, 3 tests |

- **What's new are warnings, and all say the same:** `django.utils.functional.cached_property` is deprecated in favor of `functools.cached_property`, and goes in Django 2029. Wagtail
  has over 300 places. Of our packages, only Backroom has any: 3, the first at `backroom/listing.py:80`.
- `EMAIL_BACKEND` is deprecated with both versions, and goes in Django 2028. A new Frontroom site and Makerroom both set it, and
  Frontroom's own check of the mail settings reads it, at `frontroom/checks.py:249`.
- The skipped tests are those of Engineroom when Makerroom runs without it.
- **No failure of Django 6.2 has been seen yet**, so `regression` and going back were only tried with made-up results. `blocked` was tried for real, with Wagtail 6.0.
- Python 3.12.3, SQLite 3.45.1 and PostgreSQL 16.16, on one computer. The branch moves every day.
