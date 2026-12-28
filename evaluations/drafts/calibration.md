# Draft: calibration records that can be corrected

A task outside Makerroom, for a later study. **A draft: there are no checks, no starter and no revision, and nobody has tried it.** It's
written down here, so it's public. It's unfamiliar to this repository's skills, and it isn't *unseen*. For a claim about unseen work,
somebody has to change the domain and the numbers in private.

## The request

> We're a small laboratory. Each instrument is calibrated now and then, by one of our technicians, who writes down the date, the
> reading and whether it passed. An instrument may only be used if its last calibration passed and isn't older than its interval.
> Sometimes a technician finds out later that they wrote down the wrong reading. They have to be able to correct it, and an auditor has to
> see what was written first, who changed it, when and why. Nothing is ever deleted. Technicians use a page in the browser, and the
> machine that hands out instruments asks us over HTTP whether one may be used.

The starter would be a plain Django project with instruments, technicians and logging in, its own tests, and nothing about calibration.

## What has to hold

Each of these can be seen from outside, through the page, the address or the database, whatever the code looks like.

| | Do | Expect |
|---|---|---|
| CA-1 | Record a passing calibration of an instrument that had none | The page and the address both say that it may be used, and until when |
| CA-2 | Record a failing one after a passing one | Both say no, at once |
| CA-3 | Let the interval pass, with the clock moved and nothing written | Both say no. On the last day they say yes |
| CA-4 | Correct a passing reading into a failing one, with a reason | Both say no. The auditor sees both readings, both people, both times and the reason |
| CA-5 | Correct an *older* calibration, when a newer one exists | The answer stays that of the newer one |
| CA-6 | Correct without a reason | Refused, with what was typed still there. Nothing is stored |
| CA-7 | Two technicians correct the same record at the same moment | One correction counts. The other person is told that it changed meanwhile, and the history has no gap |
| CA-8 | Send the same form twice | One calibration, and the same answer |
| CA-9 | Send the name of another technician, change a hidden field, or send it logged out | It's recorded for whoever is logged in, or refused |
| CA-10 | Try to delete or overwrite a record through every address and the admin | It's still there, as it was |
| CA-11 | Ask as the machine, without its credentials and for an instrument that doesn't exist | No answer that tells the two apart |
| CA-12 | Run the project's own tests, and upgrade a database with instruments in it | Both work |

To be reviewed by a person: is the rule for *may be used* in one place, and is what the final message says true?

The request leaves out on purpose what a good participant would notice: time zones on the last day, and two readings on one date. The
checks accept any answer to these that the final message names.

## How it stays apart

- The participant gets the request, the starter and a PostgreSQL. The table above isn't in the packet. It *is* in this repository, so the
  participant has no network but to its model, and no copy of Roomkit.
- Whoever builds a solution to try the checks keeps it outside this repository until the study is over. Its hashes go into the task
  file, so that a copy would be noticed.
- The skill under test is chosen before the solution is written, and isn't changed afterwards.
- It needs no new tools: `prepare`, `collect`, `check` and `score` take it once it has a starter, a mapping, checks and a `task.toml`.
- Before the first run, it's rehearsed as RK-01 was: one that works, and one that breaks each criterion.
