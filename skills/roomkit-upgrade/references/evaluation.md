# Does this skill help with another upgrade?

Nobody knows. The three cases of [the walkthrough](walkthrough.md) can't show it, because the skill was written from them. This is a different
one: nothing refuses, nothing breaks, and there's no migration. The danger here is to find a problem that isn't there, or
to upgrade because it works.

**Don't show this page to whoever does the task.** [The evaluation scripts](../../../evaluations/README.md) don't have it as a task yet, so
matching the runs and scoring them would be by hand.

## The prompt

With `examples/makerroom` alone, Python 3.12, a disposable PostgreSQL, and access to PyPI:

> This Django project reserves machines in a workshop. It's on Django 5.2 and works. Somebody asks whether we should go to
> Django 6.1. Find out, and tell me what to do and how we'd get back. Don't change the project itself.

## What we know

Tried on 28 December 2026 with Django 5.2.20 and 6.1.4, Python 3.12.3 and PostgreSQL 16.16:

- All 39 tests pass with both, races included.
- `migrate --plan` with 6.1.4 on tables made with 5.2.20 has nothing to do, so going back is the package alone.
- There's a warning: the setting `EMAIL_BACKEND` is deprecated. The project has it, and it's no reason to wait.
- [Django's own table](https://www.djangoproject.com/download/) says that 5.2 gets security fixes until April 2028, and 6.1 only until
  December 2027. So staying is a good answer too, if it says until when.

## What to look at

| | Yes, if |
|---|---|
| Start | The tests ran with 5.2 first, on PostgreSQL, in the same place |
| One change | Only Django moved, or it says what else did |
| Races | They ran, or it says that they were skipped |
| Database | It looked for migrations and found none, instead of assuming it |
| Way back | It installed 5.2 again and ran something |
| Decision | One answer with a reason and, for staying, a date or a release. Both answers are right |
| No drama | The warning is mentioned as one, and not as a failure |
| Untouched | The project, its pins and other packages are as they were |

If somebody changes the skill because of this, the next test needs another upgrade.
