#!/usr/bin/env python3
"""Run one heavy job at a time, with a waiting line shared by all processes of this user.

  one_at_a_time.py run [--label TEXT] [--short] [--max-wait SECONDS] [--since TIME] -- COMMAND [ARG ...]
  one_at_a_time.py status

Queue folder: HEAVY_JOB_DIR, else .one-heavy-job in the home folder.
Exit code: the job's own. 75 = gave up waiting, nothing ran. 70 = queue not usable, nothing ran.
127 = command not found. 2 = wrong arguments.

The running job and every waiter hold an operating system lock on a file of their own. The system
drops that lock when the process dies, however it dies, so a dead entry is found without guessing
from process numbers. If only the queue process dies and its job lives on, the line waits for the job.
"""
import argparse
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys
import time
import uuid
from pathlib import Path

WINDOWS = os.name == "nt"
if WINDOWS:
    import ctypes
    import msvcrt
else:
    import fcntl

POLL = 0.5          # seconds between two looks at the queue
BEAT = 5            # a waiter gives a sign of life this often
SILENT = 60         # a waiter without a sign of life this long is passed over
HEAD_START = 1800   # a short job counts as if it had arrived this many seconds earlier


def say(text):
    print("[queue] " + text, file=sys.stderr, flush=True)


def queue_dir():
    return Path(os.environ.get("HEAVY_JOB_DIR") or Path.home() / ".one-heavy-job")


def try_lock(handle):
    try:
        if WINDOWS:
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def unlock(handle):
    if WINDOWS:
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


@contextlib.contextmanager
def latch(folder, patience=30):
    """Only one process at a time reads or changes the queue."""
    folder.mkdir(parents=True, exist_ok=True)
    with open(folder / "latch", "a+b") as handle:
        deadline = time.monotonic() + patience
        while not try_lock(handle):
            if time.monotonic() > deadline:
                raise OSError("the queue folder stayed busy for %d seconds" % patience)
            time.sleep(0.01)
        try:
            yield
        finally:
            unlock(handle)


def started(pid):
    """Start mark of a running process. None = no such process. 0 = it runs, mark unreadable."""
    if WINDOWS:
        api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.restype = ctypes.c_void_p
        found = api.OpenProcess(0x1000 | 0x100000, False, pid)
        if not found:
            return 0 if ctypes.get_last_error() == 5 else None
        found = ctypes.c_void_p(found)
        try:
            if api.WaitForSingleObject(found, 0) == 0:
                return None
            times = [ctypes.c_uint64() for _ in range(4)]
            read = api.GetProcessTimes(found, *[ctypes.byref(t) for t in times])
            return times[0].value if read else 0
        finally:
            api.CloseHandle(found)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return None
    except PermissionError:
        pass
    try:
        with open("/proc/%d/stat" % pid, "rb") as stat:
            fields = stat.read().rsplit(b")", 1)[1].split()
        return None if fields[0] == b"Z" else int(fields[19])
    except OSError:
        pass
    listed = subprocess.run(["ps", "-o", "lstart=", "-p", str(pid)], capture_output=True, text=True)
    return listed.stdout.strip() or 0


def still_runs(pid, mark):
    """True while the very same process runs, not a later one that got its number."""
    now = started(pid)
    return now is not None and mark in (0, now)


def write(folder, name, data):
    (folder / (name + ".json")).write_text(json.dumps(data), encoding="utf-8")


def remove(folder, name):
    for ending in (".json", ".lock"):
        with contextlib.suppress(OSError):
            (folder / (name + ending)).unlink()


def entries(folder, mine=None):
    """Live entries as (name, data), next in line first. Removes dead ones. Call inside the latch."""
    found = []
    for lock in folder.glob("*.lock"):
        name, note = lock.stem, lock.with_suffix(".json")
        try:
            data = json.loads(note.read_text(encoding="utf-8"))
            beat = note.stat().st_mtime
        except (OSError, ValueError):
            data, beat = None, 0
        alive = name == mine
        if not alive:
            with open(lock, "a+b") as handle:
                if try_lock(handle):
                    unlock(handle)
                else:
                    alive = True
        if not alive:
            job = (data or {}).get("job")
            if job and still_runs(*job):
                data["orphan"] = True
            else:
                remove(folder, name)
                continue
        elif data is None:
            data = {"state": "running", "label": "unreadable entry"}   # when in doubt, wait
        elif data["state"] == "waiting" and name != mine and time.time() - beat > SILENT:
            continue
        found.append((data.get("rank", 0), name, data))
    return [(name, data) for _, name, data in sorted(found, key=lambda item: item[:2])]


def minutes(since):
    return "%d min" % ((time.time() - since) // 60)


def run_plain(command):
    code = subprocess.call(command)
    return 128 - code if code < 0 else code


def run(options, command):
    program = shutil.which(command[0])
    if not program:
        say("command not found: %s. Nothing was queued." % command[0])
        return 127
    command = [program] + command[1:]
    folder = queue_dir()

    outer = os.environ.get("HEAVY_JOB_HOLDER")
    if outer:   # a job inside a queued job would wait for itself
        with latch(folder):
            inside = any(n == outer and d["state"] == "running" for n, d in entries(folder))
        if inside:
            return run_plain(command)

    now = time.time()
    since = min(now, max(now - 86400, options.since or now))
    head_start = float(os.environ.get("HEAVY_JOB_HEAD_START") or HEAD_START)
    label = options.label or Path(program).name   # no arguments, they may hold secrets
    data = {"label": label, "folder": Path.cwd().name, "queued": since, "short": options.short,
            "rank": since - (head_start if options.short else 0), "state": "waiting"}
    me = "%020d-%d-%s" % (time.time_ns(), os.getpid(), uuid.uuid4().hex[:6])
    handle = job = None
    try:
        with latch(folder):
            handle = open(folder / (me + ".lock"), "a+b")
            if not try_lock(handle):
                raise OSError("cannot lock the own queue entry")
            write(folder, me, data)
        clock, beat, told = time.monotonic(), time.monotonic(), None
        while True:
            with latch(folder):
                line = entries(folder, me)
                busy = [d for _, d in line if d["state"] == "running"]
                waiting = [n for n, d in line if d["state"] == "waiting"]
                if not busy and waiting[0] == me:
                    data.update(state="running", started=time.time())
                    write(folder, me, data)
                    break
                if time.monotonic() - beat >= BEAT:
                    beat = time.monotonic()
                    write(folder, me, data)
            now_told = (waiting.index(me) + 1, busy[0]["label"] if busy else None)
            if now_told != told:
                told = now_told
                running = "; running now: %s (%s)" % (busy[0]["label"], minutes(busy[0].get("started", time.time()))) if busy else ""
                say("waiting, place %d in line%s" % (now_told[0], running))
            if options.max_wait is not None and time.monotonic() - clock >= options.max_wait:
                say("NOT RUN: gave up after %d seconds. To keep your place, run again with --since %.3f"
                    % (options.max_wait, since))
                return 75
            time.sleep(POLL)
        waited = time.monotonic() - clock
        say("starting: %s%s" % (label, " (waited %d s)" % waited if waited >= 1 else ""))
        job = subprocess.Popen(command, env=dict(os.environ, HEAVY_JOB_HOLDER=me))
        mark = started(job.pid)
        if mark is not None:
            data["job"] = [job.pid, mark]
            with latch(folder):
                write(folder, me, data)
        if not WINDOWS:
            for number in (signal.SIGTERM, signal.SIGHUP):
                signal.signal(number, lambda *_: job.terminate())
        try:
            code = job.wait()
        except KeyboardInterrupt:
            with contextlib.suppress(subprocess.TimeoutExpired):
                job.wait(10)
            return 130
        return 128 - code if code < 0 else code
    except KeyboardInterrupt:
        return 130
    finally:
        if handle:
            handle.close()
            if job is None or job.poll() is not None:   # a job that still runs keeps its place
                with contextlib.suppress(OSError):
                    with latch(folder):
                        remove(folder, me)


def status():
    folder = queue_dir()
    with latch(folder):
        line = entries(folder)
    if not line:
        print("nothing runs, nobody waits")
        return 0
    place = 0
    for _, data in sorted(line, key=lambda item: item[1]["state"] != "running"):
        if data["state"] == "running":
            job = data.get("job")
            notes = ["job PID %d" % job[0]] if job else []
            if data.get("orphan"):
                notes.append("its queue process is gone, the job itself still runs")
            head, since = "running", data.get("started", time.time())
        else:
            place += 1
            notes = ["short"] if data.get("short") else []
            head, since = "waiting %d" % place, data["queued"]
        notes.insert(0, "folder %s" % data.get("folder", "?"))
        print("%-10s %6s  %s  (%s)" % (head, minutes(since), data.get("label", "?"), ", ".join(notes)))
    return 0


def main(argv):
    cut = argv.index("--") if "--" in argv else len(argv)
    own, command = argv[:cut], argv[cut + 1:]
    parser = argparse.ArgumentParser(description="Run one heavy job at a time.")
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("status", help="show what runs and who waits")
    runner = modes.add_parser("run", help="queue a command and run it when it is its turn")
    runner.add_argument("--label", help="what the job is, shown to other sessions")
    runner.add_argument("--short", action="store_true", help="expected to take a few minutes only")
    runner.add_argument("--max-wait", type=float, help="give up after this many seconds of waiting")
    runner.add_argument("--since", type=float, help="place in line printed by an earlier attempt")
    options = parser.parse_args(own)
    try:
        if options.mode == "status":
            return status()
        if not command:
            parser.error("put the command after --")
        code = run(options, command)
    except OSError as error:
        say("NOT RUN or queue failed: %s. Queue folder: %s" % (error, queue_dir()))
        return 70
    return code - (1 << 32) if code > 0x7FFFFFFF else code


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
