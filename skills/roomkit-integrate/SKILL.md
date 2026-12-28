---
name: roomkit-integrate
description: Use when a Django project already does something in one place and has to offer it in a second one - "let members book on the website too", "staff should be able to do this from the admin", "add an API for the form we have" - to find the code that writes, keep its rules in one function, add the smallest adapter with Django, Backroom, Frontroom or something else, and prove with a race that both interfaces give one outcome. Not for a new application, and not for a page that only shows data.
---

# How do I add a second interface to an operation this project already performs?

The result is one function that decides, two thin callers, and a test in which both callers want the same thing at the
same moment.

## You need

- The project, with its tests running. Write down what passes and what's skipped **before** you change anything.
- The database that it uses in production, in a disposable copy. SQLite can't show a race for a row.
- What the new people may do, and with which records. If that isn't clear, use
  [roomkit-plan](../roomkit-plan/SKILL.md) first.

## Steps

1. **Find where it's written.** Start from the page that works and follow it to the `save()`, `create()` or `update()`.
   Then search for every other place that changes the same tables: views, admin classes, commands, signals, imports.
   - One function with all the rules: use it, and don't copy a line of it.
   - Rules in a view, a form or an admin class: move them to a function first, in a change of its own, with the old
     tests still passing.
2. **Name the actor and the beneficiary.** Who is doing it, and for whom? They're the same person on one interface and
   often not on the other. The function takes both. The actor always comes from the session or the credentials. The
   beneficiary does too, unless the actor has the right to choose, and then only from a list that's theirs.
3. **Ask the function three questions**, with a test for each. A second interface makes these more likely:
   - Is the right to act checked *after* the wait for a lock? Somebody can lose it while they wait. Try both orders.
   - What does a repeated request return to somebody who has lost that right since?
   - Does a refusal say something they can act on, without telling them about records of others?

   If an answer is wrong, fix it in the function and in a change of its own, before the new interface.
4. **Choose the smallest adapter.**

   | If the new people | Then |
   |---|---|
   | Need one page in the project | An ordinary Django view and form. Stop here: see [below](#when-an-ordinary-view-is-enough) |
   | Work in the admin all day | A button on the record, in Django's admin or in Backroom |
   | Come to a page that somebody writes | A block with a form, in Wagtail with Frontroom |
   | Are other programs | An endpoint that calls the function |

5. **Read the package's own instructions**, in the version that's installed.
   [This is where they are](../roomkit-plan/references/packages.md#where-their-own-instructions-are). For what they
   don't say, read the code or try it. These matter each time:
   - What runs before your code, and can it refuse first? Then nobody gets your message.
   - Is your code already inside a transaction?
   - Which answer shows a form again with its errors: an exception, a status, a return value?
   - Does your form get to know who is asking? If not, where do you add that?
   - Can the address or a link fill in fields, also hidden ones?
   - What does it offer by itself, such as editing, deleting, search, filters and history?
6. **Write the adapter.** It does four things, and nothing else: say who is acting, narrow the choices to what's theirs,
   call the function, and show a refusal with everything that was typed. Reuse the project's form by subclassing it.
   A check for a friendlier message is fine. The function still decides.
   - Keep the ID of the submission in the form when it comes back.
   - Don't hide or refuse the operation because it looks impossible now. Whoever comes second, or sends twice, needs the
     function's answer.
   - Keep what people fill in outside any part of the page that updates itself.
7. **Close the other ways in.** Whatever the package offers by itself goes around your function. Make the records
   read-only there, and limit the *queryset*, not only the list. Try it as a superuser.
8. **Leave the first interface alone.** Same addresses, same migrations, same tests, same list of dependencies. If the new
   one needs packages that not everybody wants, give it its own settings and requirements.
9. **Let both compete.** Through the real addresses, on the real kind of database:
   1. Each person gets their own form from the page.
   2. The test locks the row, sends both forms on connections of their own, and waits until the *database* says that
      both are blocked. Don't use a pause.
   3. It lets go. One succeeds, one gets a refusal they can correct, and one record is stored. Don't say who has to win.
   4. Then, without a race, let each interface lose once, and check what that person sees.

## Hand over

The function, both callers, the commands that somebody else can run, and what each kind of evidence shows. Keep these
apart: requests with a test client, a race in the database, and a real browser. Name what was skipped.

## Check it

- [ ] The old tests pass, unchanged, without the new packages.
- [ ] The rules are in one function. Searching for writes to its tables finds nothing else.
- [ ] Sending another person's ID does nothing for the sender, in each interface.
- [ ] Addresses, lists, search and choices show nothing of records that aren't theirs.
- [ ] The race ran, and wasn't skipped. Take out what prevents two winners, and it fails. If there's a lock and a unique
      constraint, that's both: each is enough alone.
- [ ] Each interface has lost once, and the note was still there.
- [ ] Somebody else can run it from a clean checkout with the commands you wrote down.

## When an ordinary view is enough

Makerroom's managers had no page at first, and then they needed one. The project has no website that somebody edits,
and nobody spends the day in an admin. [The whole second interface](../../examples/makerroom/bookings/views.py) is
`staff_reserve`: a check that they manage a workshop, a form with one more field, and the function that was there. It
needs no package and no block, and steps 1 to 3 and 9 are the same. Adding Backroom for this one form would bring lists,
search and editing that all have to be limited or closed again.

## Examples

- [How it went with Makerroom](references/walkthrough.md), step by step, also what was wrong at first
- [The finished code](../../examples/makerroom-integrated/README.md)
- [How to find out whether this skill helps](references/evaluation.md). Nobody has measured that yet
