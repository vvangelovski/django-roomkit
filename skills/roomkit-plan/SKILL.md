---
name: roomkit-plan
description: Use when someone describes a Django application or a larger change to one in a few sentences and it isn't clear yet what to build - "build a makerspace application", "let members book online too", "do we need Wagtail for this?" - to turn the request into a short specification with people, rules, races, a justified choice of packages (often none) and acceptance tests. Not for a bug fix or a change that is already clear.
---

# From a request to a specification

The result is one Markdown file that the owner of the application can read in five minutes, and that tests can be
written from. It isn't code yet, and it doesn't need any of the Django Rooms packages.

## You need

- The request, in the words of whoever has it.
- The project, if there is one, with permission to read it.
- [The template](../../templates/SPEC.md). Without this repository at hand, use its headings: People and what they see,
  Records, Where it's written, Rules, At the same moment, Packages, Open decisions, Traceability.

If the task is a bug fix, or the change is clear and small, don't write a specification. Say so and do the task.

## Steps

1. **Read what's there.** The project's own instructions, installed versions, models, and tests. Look for the function
   that already does the thing, or the closest one: `grep -rn "\.save()\|\.create(\|atomic" --include=*.py .` is a
   start. Write down its path. If the rule lives in a view or an admin class, note that it has to move before a second
   interface can use it.
2. **Name the people.** For each one, what they can do, and *with which records*. "Managers can edit reservations" isn't
   finished until it says whose. Include visitors who aren't logged in.
3. **Write the rules.** One sentence each, with an ID such as `AB-01`, and how somebody could see it hold. Look for these,
   because requests rarely mention them:
   - who somebody is acting as, and whether they can say so themselves
   - records outside their reach, addressed directly by ID
   - the same form sent twice
   - a page that was opened before something changed
   - a rule that has to hold until later, such as a qualification that expires
4. **Ask what can happen at the same moment.** For each limit ("one per slot", "the last ticket"), say what enforces it
   in the database. A check in a form doesn't.
5. **Choose packages last**, from what the rules need. Read [what each is for](references/packages.md), and give a reason
   for each one, used or not. If Django's forms and admin are enough, choose nothing.
6. **Separate decisions from guesses.** What only the owner can decide goes under "Open decisions", with what you do until
   then. Don't take a policy from an example. Makerroom doesn't let staff waive a qualification, and another workshop may.
7. **Trace.** Every rule is once under Traceability. It's `planned` until a test with its ID exists and has passed.
8. **Name the smallest first slice**: usually one operation, one kind of person, and the tests of its rules.

## Hand over

The path of the specification, the open decisions as questions, and the first slice. Say which parts of the project you
read. Then wait for answers to the questions that change the first slice, and only for those.

## Check it

- [ ] Each rule can fail. "The system is secure" can't.
- [ ] Each kind of person has a rule about records they can't reach.
- [ ] Each limit names a constraint or a lock, and the database it has to be tested with.
- [ ] Every package has a reason that names a rule or a person.
- [ ] Nothing says `tested` without a test that ran.
- [ ] In a checkout of Roomkit, `python3 -m ops.docs_check` finds no rule without a line under Traceability. For a file
      elsewhere, compare the two tables yourself.

## Examples

- [A request that needs none of the packages](references/example.md), from the prompt to the result, with a version that
  goes wrong
- [Makerroom's specification](../../examples/makerroom/SPEC.md), with rules that are tested
