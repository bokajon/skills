---
name: bouncer
license: MIT
description: "Lets only one heavy job run at a time on this computer, across all agent sessions and terminals of one user account: a bundled script makes every other heavy command wait in line, lets short runs go first and recovers when a queued process dies. Use before starting a large local build, full test suite, render, bake, video encode, training or local model run when other sessions may work on the same machine, when the machine froze or ran out of memory from parallel runs, or when the user asks to stop sessions from running heavy jobs at the same time. Not about access rights or entry checks, not for server or CI job queues, not for keeping sessions' git changes apart (that is /lanes), and not for light commands, dev servers or watchers."
compatibility: "Python 3, standard library only. Tested on Windows. The macOS and Linux code paths have not been run."
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Bouncer

Goal: at most one heavy job runs on this computer at a time. Every other one waits in line and starts by itself. The line only holds back jobs that are started through the bundled script, so start every heavy job through it, even when nothing else seems to run.

## What counts as heavy

Full builds, full test suites, renders and bakes, video encodes, model training, local model runs, and anything else that needs more than a few gigabytes of memory. The user's or project's own definition wins.

Run everything else directly: editing, searching, git, a single test file, linting. Dev servers, watchers and apps that stay open also run directly, because in the queue they would hold the line until someone closes them. The same goes for a model server that stays loaded, but tell the user it is up before you start another heavy job, and if you started it, stop it once you no longer need it.

## Run a job

```
python "<skill folder>/scripts/one_at_a_time.py" run --label "release build" -- npm run build
```

- `<skill folder>` is the folder this file is in, written as a full path. Use `python3` or `py -3` where `python` is missing.
- Everything after `--` is the command. It runs in the current folder and its exit code is passed through.
- `--label` says what the job is. Other sessions see it and it is stored in the queue folder, so keep secrets out. Command arguments are not stored.
- Add `--short` for a job that takes under 5 minutes. It goes ahead of waiting jobs that arrived less than 30 minutes before it. It never interrupts the running job.
- A chain or a pipe goes into one shell, or only its first part waits in line. Single-quote it and make a failed step stop it. Windows: `-- powershell -NoProfile -Command 'step1; if ($LASTEXITCODE) { exit $LASTEXITCODE }; step2; exit $LASTEXITCODE'`. macOS and Linux: `-- bash -c 'set -eo pipefail; step1; step2 | step3'`.
- A queued job that calls the script again runs at once, so nested build scripts do not block themselves.

## Waiting

The wait can take hours. Start the whole command in your tool's background mode, do light work meanwhile, and read the result when the tool reports that it finished. The job reads the files as they are when it starts, so do not change them or switch branches in that folder while it waits or runs. The script prints `[queue] waiting, place 2 in line` and `[queue] starting: ...` on its error output. A job counts as done only when you have its exit code.

Run it in the foreground instead when your tool has no background mode, or when background commands end with your turn (one-shot and scripted runs). Set the tool's time limit as high as it goes, and `--max-wait <seconds>` to that limit minus a generous estimate of the job's run time. If the job may not fit into the limit, tell the user instead of starting it.

Exit code 75 with `NOT RUN` means the wait ran out and nothing ran. Run it again with the `--since <number>` it printed, placed before `--`, to keep your place. After three such give-ups, tell the user what `status` shows.

After a `[queue] starting:` line the exit code is your command's, whatever the number, unless a `[queue] NOT RUN or queue failed` line follows. Without a `starting:` line it comes from the script: 75 gave up waiting, 127 command not found, 2 wrong arguments, 70 queue folder not usable. Fix the cause and run through the queue again. A sandbox that forbids writing to the home folder gives 70: ask the user for approval to write there. If the same cause comes back or approval is refused, stop and tell the user. Run a heavy job outside the queue only if the user says so.

## While another job runs

```
python "<skill folder>/scripts/one_at_a_time.py" status
```

It shows what runs, for how long, from which folder, and who waits. Let the line take its course. Never kill another job, delete queue files or start your job outside the queue to get ahead. If the running job looks hung, tell the user its label, age and process ID and let them decide.

A queue process that dies, however it dies, gives up its place. If its job is still running, the line waits for that job.

Before you queue a job again after a restart or a lost result, run `status`: if your job is already listed, do not add a second one. To cancel your own job, stop the background command you started, then check `status`. If it says the queue process is gone and your job still runs, stop that job and its child processes by the process ID shown.

## Make every session use it

Another session only waits if it knows about the queue. Right after you have started your first queued job, check the user-wide instructions file your tool reads for every project. If it has no line about bouncer and the skill folder holds no file named `setup-declined`, ask once:

"Should I add one line to <file> so that every session queues its heavy jobs? Without it, only sessions that happen to load this skill wait in line."

- Yes: if the file exists, first copy it to the same name plus `.bak-bouncer`, never over an older backup. If it does not exist, create it. Append the line below with the blanks filled in (`<python>` is the interpreter that worked), and show the user the line and the backup.
- No: create the empty file `setup-declined` in the skill folder.
- Nobody can answer (a one-shot run): change nothing and mention the option in your report.

```
Heavy jobs (full builds, full test suites, renders, video encodes, training, local model runs) go through the bouncer skill. Load it first. If you cannot, run <python> "<skill folder>/scripts/one_at_a_time.py" run --label "what it is" -- <command> in background mode, never under a short time limit. Never start them outside the queue. If the script is missing, tell the user.
```

Each tool needs the line in its own instructions file. All of them share the one queue of the user account.

## Limits

- One queue per user account and computer. Other accounts, containers, virtual machines, WSL and remote machines each have their own.
- The queue only sees jobs started through the script, not other locks. Only those jobs wait or show up in `status`, and processes a job leaves running behind are not watched.
- Home folders on network drives may not lock reliably.
- `HEAVY_JOB_DIR` moves the queue folder (by default `.one-heavy-job` in the home folder). All sessions need the same value.
