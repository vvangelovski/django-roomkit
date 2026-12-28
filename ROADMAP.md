# Roadmap

[The README](README.md#what-there-is) says what exists. Nothing below does.

## Next

1. **A first evaluation.** Five pairs of runs with and without roomkit-integrate. [The scripts](evaluations/README.md) are
   there and were tried without a model. The runs need somebody's agent, and an independent reviewer. Until then we don't
   know whether the skills help.

2. **The other four steps of RK-02.** [They're specified](evaluations/tasks/RK-02/FUTURE.md), up to changing an old rule while keeping
   what was stored under it. They're worth building once somebody has gone through the first two for real.

## Later

- Engineroom with a caller that isn't a page, such as a terminal at a machine. For two pages,
  [the comparison](examples/makerroom-integrated/COMPARISON.md) says that it doesn't pay.
- Fieldroom, once it has something on its default branch to try.
- Engineroom in the [downstream check](compatibility/README.md#look-for-what-broke), and the weekly run turned on, once the runs by hand have
  shown that its findings can be trusted.

## Not planned

A command-line tool, an installer, an application generator, a specification language, a hosted agent, or anything that
an application needs at run time.
