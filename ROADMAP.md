# Roadmap

[The README](README.md#what-there-is) says what exists. This is about what's missing, and there are two kinds: evidence that
the tools could already give, and work that hasn't been done.

## Evidence that's needed

The tools for these are here and were tried. The answers aren't.

| Question | What there is | What's missing |
|---|---|---|
| Does roomkit-integrate help? | [A fixed plan](evaluations/pilot/RK-01.md), packets, checks, a rehearsal with nine submissions made by hand | **0 of 5 pairs.** Somebody's agent and budget, and an independent reviewer |
| What does a later request break? | [RK-02](evaluations/README.md#several-requests-one-after-the-other-rk-02), a rehearsal with eight lines, and a comparison of two | One real run |
| Can the downstream check be trusted without somebody watching? | One real incompatibility found and recovered from, [on one computer](compatibility/README.md) | The first run on GitHub found a mistake in the check itself, which is corrected. The weekly run is on since 28 December 2026. **Its timer hasn't been seen to work yet**: the first run is due on Monday, 4 January 2027, and one by hand doesn't show that |
| Does it work with Django 6.2? | [A preview](compatibility/README.md#the-next-django-before-its-released) that works with [Django's branch of 28 December 2026](compatibility/previews/README.md), on one computer | A run on GitHub, the prereleases, and the release in April 2027 |

If the pilot finds nothing, or that the skill is in the way, that's an answer too. No skill changes while it runs.

## Next

1. **A task that isn't about Makerroom.** [A draft](evaluations/drafts/calibration.md) is written, without checks. The first pilot shows
   whether the method is worth another one.
2. **The other four steps of RK-02.** [They're specified](evaluations/tasks/RK-02/FUTURE.md), up to changing an old rule while keeping
   what was stored under it. They're worth building once somebody has gone through the first two for real.

## Later

- Engineroom with a caller that isn't a page. For two pages, [the comparison](examples/makerroom-integrated/COMPARISON.md) says that it
  doesn't pay. [Its own example of a client that finds out what it can do](compatibility/README.md#engineroom-by-hand) works through its commands, and no
  device has used it yet.
- Engineroom in the [downstream check](compatibility/README.md#look-for-what-broke), once runs by hand have shown that its findings can be trusted.
- The preview of Django on a schedule, [after three runs by hand that can be trusted](compatibility/README.md#the-next-django-before-its-released).
- Fieldroom in an application, once an app speaks to its Django package. Until then there's only a probe that reads.

## Not planned

A command-line tool, an installer, an application generator, a specification language, a hosted agent, or anything that
an application needs at run time.
