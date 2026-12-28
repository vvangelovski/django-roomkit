# When an upgrade goes wrong

Work in the copy. Keep the whole output of the first failure before you try again.

## pip

| It says | Do |
|---|---|
| `ResolutionImpossible` | Read the lines above it: they name who asks for what. Ask pip for only those two packages, to see if that's all of it: `pip install --dry-run A==1 B==2` |
| `No matching distribution found` | First look for a network error further up: without a network pip says this too. Then whether that version exists for this Python (`pip index versions A`), and whether it's a prerelease |
| `requires a different Python` | The version of Python is an upgrade of its own. Do it first, or stay |
| `Failed building wheel`, `metadata-generation-failed` | Is a wheel missing for this Python or computer? Try in a clean environment before you suspect the package |
| Nothing, but another version is installed than you think | `python -c "import A; print(A.__file__)"`. A folder or an editable installation can hide it. For a commit, look at `direct_url.json` in the package's `dist-info` |

Don't reach for `--no-deps` or an override to get past a refusal. If you try it out of curiosity, say that nobody supports that pair.

## Django

| You see | Do |
|---|---|
| An error in `manage.py check` or on starting | Something that you import, override or pass has changed. In Makerroom, Backroom 0.1.0b5 fails with `action() got an unexpected keyword argument 'primary'` |
| Only a few tests fail | Run the same tests with the old versions, now. If they fail too, it isn't the upgrade |
| Tests pass, and the page is odd | Compare your overridden templates with the package's, between the two versions |
| Everything passes, but fewer tests ran | Read what was skipped. Races are skipped without PostgreSQL |
| Deprecation warnings | `python -W default manage.py test`. They're the list for the next upgrade, and no reason against this one |

## The database

| You see | Do |
|---|---|
| "No migrations to apply" after going back | The old code can't see the new migration. Compare `showmigrations` of both, and look at the tables |
| `IntegrityError` or a missing value while the *old* code writes | A new column without a default, or a new table that points here. Take the change back with the new code, or go forward again |
| A migration that can't be taken back | A backup is the only way. Then what was stored since is lost, so say how much time that is |
| It's slow in the copy | It will be slower with real data. Which locks does it take? `manage.py sqlmigrate <app> <name>` |

## Whose fault is it?

Usually you don't know yet, and you don't have to. Say: "with A at x it works, with A at y it doesn't, and nothing else changed".
To tell a maintainer, that sentence, the smallest example and the output are enough. Ask the person you work for before you send it.
