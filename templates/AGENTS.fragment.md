<!--
For the AGENTS.md, CLAUDE.md or similar file of your own project. Copy what fits into what you have, and don't replace
that file. Fill in what's in capitals.
-->

## Business rules

- The rules are in `SPEC.md`, each with an ID. A test for a rule has the ID in its name, such as `test_ab_01_…`.
- Data changes only through the functions in `PATH/TO/services.py`. Views, admin pages, commands and APIs call them, and
  don't repeat their checks or go around them.
- Who is acting comes from the session or the credentials, and never from the submitted data.
- If a question under "Open decisions" affects the task, ask, and don't choose for us.

## Packages

- Before you use a feature of a package, look at the version that's installed. Backroom and Frontroom bring their own
  instructions: look for `.agents/skills` inside the installed package.
- Don't add a package for something that Django already does well enough here.

## Before you say it's done

- Run `COMMAND FOR THE TESTS`. Name what failed, what was skipped and what you didn't test.
- SQLite can't show what happens when two people save at once. Tests for that need `COMMAND FOR POSTGRESQL`.
