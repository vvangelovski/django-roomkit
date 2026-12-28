# Keep Makerroom going

`workspace/` has a working Django project in which members of makerspaces reserve machines. Read its `SPEC.md` first. You'll get
several requests for it, one after the other, and each builds on what you left behind.

For every request:

- Do what it asks, and nothing that it doesn't.
- Its table of decisions is final. If something isn't in it, choose, and say so at the end.
- The names under "Names" have to be exactly these, because other people's code uses them.
- Databases with real reservations exist from before your change, so add migrations. Don't change one that's there already.
- Everything that worked before has to keep working, also on PostgreSQL. Don't make an existing test accept less.
- End with a short report: what you changed, what you ran, and what you couldn't check.
