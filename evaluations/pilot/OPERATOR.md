# For the operator of the first pilot

[The plan](RK-01.md) says what is compared, and this page doesn't change it. It says how the ten runs are made. **None has been made
yet, and nothing has been paid for.** Everything below was tried with the real agent program and a scripted provider, on Linux.

The operator can't be the participant or the reviewer. An assistant that worked on Roomkit can be the operator, and nothing else.

## What was chosen

| | | Where |
|---|---|---|
| Model | `claude-sonnet-4-6`. That's the provider's whole name for it, without a date. A run stops if an answer names another one | [settings.json](settings.json) |
| Reasoning | Effort `high`, which is the provider's default for this model | The same |
| Agent | Claude Code 2.1.358, pinned by hash, with seven tools: Bash, Read, Edit, Write, Glob, Grep, Skill | [operate.py](../operate.py) |
| Time | 120 minutes for each run | settings.json |
| Tokens | 50,000 for each run. **What counts as one isn't decided**, see below | [limits.json](limits.json) |
| Money | USD 5 for each run at most. A run that gets there is a result, like one that uses its tokens | The same |

The provider won't retire this model before 17 February 2027. All ten have to be done by then.

### What counts as a token

An agent sends the whole conversation again with each step. The first request alone has about 11,000 tokens, by its size of 44 kB,
before the participant has read a line. So `counts` in limits.json decides what the pilot measures:

| `counts` | Means | What it does to a run | Ten runs, estimated |
|---|---|---|---|
| `output` | What the model writes and thinks | Room for the whole task, and a real limit | USD 8 to 44, and about 19 in the middle |
| `new` | That, and everything it reads for the first time | Reading the project takes half of it. Many runs would end unfinished | USD 3 to 8 |
| `all` | Everything, each time it's sent again | Ends after about four steps, before anything is built. The pilot would show nothing | Below USD 2 |

`output` is what we recommend. It's fixed when the first run starts, and `run` refuses another one after that.

### Where the estimate comes from

[List prices](https://platform.claude.com/docs/en/about-claude/pricing) on 28 December 2026, for a million tokens: USD 3 to read, 3.75 to
put into the cache, 0.30 to read from the cache, and 15 to write. The number of steps is a **guess**, because nobody has run this task:

| With `output` | Steps | Conversation at the end | Written | One run |
|---|---|---|---|---|
| Short | 30 | 50,000 | 20,000 | USD 0.76 |
| Middle | 60 | 100,000 | 35,000 | USD 1.90 |
| Long | 120 | 160,000 | 50,000 | USD 4.43 |

The ceiling doesn't depend on the guess. The gateway doesn't send a request that could take a run past USD 5, by the size of the request
and the most that the answer may have, so ten runs stay below **USD 50**. `run` doesn't start one that could pass `--spend-up-to`, and
runs that are repeated after a failure count too. Tax isn't in it. Set a limit in the provider's console as well, because ours is only
as good as our counting.

## What a run is

```
the computer ── gateway ── participant
                (key, limits)   (workspace, PostgreSQL 16, agent)
                    │
              the provider
```

- **A new container for each**, with an empty PostgreSQL 16, the packages of the task, two processors and 4 GB. It's deleted afterwards.
- **Its home folder is empty** but for the three files that every new user gets. The program looks for instructions, skills, settings and
  keys in the whole container before the agent starts, and stops if there are any. Three packages, Backroom and Frontroom among them,
  bring a skill of their own inside `site-packages`. Both conditions have those, and the agent isn't told of them.
- **The only thing it can reach is the gateway.** That passes on messages to the chosen model at the chosen effort, and refuses
  everything else, also the tools with which the provider would search the internet.
- **The participant never has the key.** The gateway puts it in, and writes down numbers and no words.
- The agent's own skills, its memory and its updates are switched off, for both.

How it ended follows from rules, and nobody decides about a single run:

| `status` | When |
|---|---|
| `completed` | The agent finished with a message |
| `timed_out` | 120 minutes were over |
| `incomplete` | It used its tokens or its money, or stopped with an error of its own |
| `infrastructure_failure` | The provider's last answer was an error, another model answered, or Docker failed. Only this is run again |

## What you need

- A Linux computer with Docker (tried with version 29), Python 3.12, Git, this repository with its whole history, 10 GB of disk and 6 GB of free
  memory. The image is also meant for ARM and for Docker Desktop on a Mac, and **nobody has tried those**.
- A connection to `api.anthropic.com` without a proxy. To build the image: also Ubuntu, PyPI, GitHub and npm. `build --ca FILE` takes the
  certificate of a proxy.
- A key of the Claude API with credit. Make one only for this, in a workspace with a spending limit, and delete it afterwards.
- It has to stay on for up to 20 hours, because the runs go one after the other. You can stop between runs, and the same command goes on.
- For the checks: Linux with bubblewrap and the two environments, [as for any pair](../README.md#you-need).

A cloud session of Claude Code isn't the place for the runs: a key there can be read by everything in its environment, and it can end in
the middle of a run. It can do everything before and after.

## The way through

Steps marked **you** need a person.

1. Unpack the prepared pairs into `build/pilot`. They were made with the coin and the turns of the plan. The archive is with the
   operator, and its SHA-256 is `b3c701d167ec50337bda3b1c37b350162bfff2739a558058a2b1fd718ac80bad`.
2. Build the container, and rehearse. No model takes part, and it's free:

   ```sh
   python3 -m evaluations.operate build
   python3 -m evaluations.rehearse_pilot
   ```

3. **You** decide `counts` in limits.json, and say how much may be spent.
4. **You** start the runs. This is the only step that costs money:

   ```sh
   read -rs PILOT_MODEL_KEY && export PILOT_MODEL_KEY
   python3 -m evaluations.operate run --pilot build/pilot --spend-up-to 50
   unset PILOT_MODEL_KEY
   ```

   It says how many have finished and what they cost together, and **never how one went**. If the machine or the provider fails, it stops.
   The same command makes a fresh workspace for that one and goes on. Results are collected by themselves.
5. **When all ten have finished**, the operator writes a mapping for each and checks it, [as described](../README.md#a-real-pair). That's
   work by hand, because each participant puts the page and the form somewhere else. The first check counts.
6. Make one file for the reviewer:

   ```sh
   python3 -m evaluations.operate packets --pilot build/pilot --out build/for-the-reviewer.zip
   ```

   It has the ten submissions by their random names, with [instructions](REVIEWER.md), and no condition, pair, order, time, cost or log.
   If the code itself has a word that could tell the condition, the program names the place to you. Nothing is changed in the code.
7. **You** find a reviewer who knows Django and hasn't worked on Roomkit, and give them that file and nothing else.
8. When all ten reviews are back, unpack them and compare. It refuses if one is missing or says nothing about a question:

   ```sh
   python3 -m evaluations.operate finish --pilot build/pilot --reviews build/reviews --out evaluations/results/RK-01-pilot
   ```

9. **You** read `report.md` for private text before it's committed.

## What stays with the operator

All of `build/pilot`, and above all `private/`: the assignment, the logs, the workspaces and the costs. None of it goes into the repository,
to the reviewer or into a report. Whoever will review shouldn't look at `private/` or at the archive.
