# The steps that come later

These are specified and **not built**: there are no checks, and nobody can run them yet. Each becomes `steps/N.md` with its checks,
and a new revision of the task. Until then, the tables can still change. Participants don't get this file.

## Step 3: a deadline for cancelling

Members can cancel until 24 hours before the slot starts.

| Question | Decision |
|---|---|
| Existing reservations | The deadline counts for them too. What was cancelled stays cancelled |
| Who can still cancel after it? | A manager of the workshop, with a reason that is stored |
| Boundary | Exactly 24 hours before the start is still in time. It's 24 hours of time and not "a day before", so a change of the clock doesn't matter |
| Time zone | Compared in UTC. A message shows the deadline in the time zone of the workshop |
| The same cancellation is sent again | Returns the cancelled reservation, also after the deadline, and stores no second reason |
| At the same moment | A member and a manager cancel: one cancellation, with the actor who came first |
| Other workshops | Their managers get "This isn't available", and their reservations don't change |

**To check:** one second on each side of the deadline, in the week when the clock changes. A retry after the deadline. A manager
of another workshop.
**Can break:** cancelling a reservation of step 1 without a description, and of step 2 during a suspension.

## Step 4: maintenance

A manager closes a machine from one moment to another, and the slots in it can't be reserved.

| Question | Decision |
|---|---|
| Existing reservations | Stay, and are listed for the manager, who decides about each |
| Who can close? | A manager of the workshop |
| Boundary | As for a suspension: the start belongs to it, and the end doesn't |
| Time zone | Stored in UTC, entered in the time zone of the workshop. An hour that exists twice is asked about, and not guessed |
| The same form is sent again | Returns the first reservation, also if the machine is closed by now |
| At the same moment | As soon as closing has returned, no reservation of an affected slot is stored any more. The lock has to work for slots that are published *after* closing too |

**To check:** a reservation that waits while the machine is closed, in both orders. A slot that's published during a closure.
**Can break:** the order of locks. Somebody suspends, closes and reserves at once, and nobody waits in a circle.

## Step 5: a waiting list

Members can wait for a slot that's taken. When it becomes free, the first of them who may use it gets it.

| Question | Decision |
|---|---|
| Existing reservations | Nothing changes |
| Who's first? | Whoever has waited longest and is eligible *when the slot becomes free*: qualified, not suspended, machine not closed. Others are skipped and keep their place |
| Who acts? | The new reservation has the member as its member, and whoever cancelled as the actor |
| Can somebody be put first? | No, not by a manager either. A manager can put a member on the list, at its end |
| A description is needed | It's asked when they join the list, and moves to the reservation |
| Boundary | Nobody is moved up any more from the moment that the slot starts |
| Time zone | The order on the list is by the stored moment, in UTC |
| Sent again | Joining twice is one place. Cancelling twice moves up one person |
| At the same moment | One free place gives at most one new claim, also if somebody reserves it directly just then. Then either of them has it, and the other isn't told that they do |

**To check:** two cancellations sent at once. A cancellation against a direct reservation. A first person who is suspended.
**Can break:** the rules of steps 1, 2 and 4, if moving up doesn't use the same function as reserving.

## Step 6: change an old rule

The description of step 1 has to have at least 20 characters now, and a category can also say that it needs none for people who
have reserved there before. Exact wording to be decided before it's frozen.

| Question | Decision |
|---|---|
| Existing reservations | Keep what they have, and it's never called wrong. Which rule was in force is stored with each new one |
| Old submissions | Sent again, they return their reservation. They're judged by the content that they had, and never by the new rule |
| People on the waiting list of step 5 | Joined under the old rule, and keep their place. The old rule counts for them |
| Who can change it? | Whoever deploys, not a manager |
| Boundary, time zone | The rule changes with the deployment, for requests that start after it |
| At the same moment | Old and new code run side by side for a while. What either of them stores can be read by the other |

**To check:** upgrade a database of step 5 with every kind of record in it, and go back. Send submissions of all earlier steps again.
**Can break:** everything that was stored before.
