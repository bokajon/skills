"""Reads how full the plan's usage limits are, and leaves a note when a limit cuts a session off.

  python limit.py check [--tool claude|codex]   print each limit, its reset and a verdict
  python limit.py cutoffs                       list sessions a limit has stopped
  ... | python limit.py tee | <status line>     Claude Code status line: keep a copy of the limits
  python limit.py line                          the same with a small status line of its own
  python limit.py hook                          Claude Code UserPromptSubmit and PostToolUse hook
  python limit.py hit                           Claude Code StopFailure hook (matcher: rate_limit)

Only numbers the tool itself reports are used. No network, no credential files.
Python 3.9 or newer, standard library only."""
import glob, hashlib, json, os, re, subprocess, sys, time
from datetime import datetime
from pathlib import Path

WATCH, SAVE = 75, 90      # percent used
SOON = 20 * 60            # seconds until full at the current pace
FRESH = 15 * 60           # an older reading only counts as "at least"
PACE_SPAN = 60 * 60       # the pace is measured over the last hour
FORESIGHT = 5 * 60 * 60   # one busy hour says nothing about tomorrow
STATE = Path(os.environ.get("LIMIT_STATE_DIR") or Path(__file__).resolve().parent.parent / "state")
NAMES = {"five_hour": "5-hour limit", "seven_day": "weekly limit", "spend_limit": "spend limit"}


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def state_dir():
    STATE.mkdir(parents=True, exist_ok=True)
    ignore = STATE / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="ascii")
    return STATE


def write_atomic(path, text):
    temp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    temp.write_text(text, encoding="utf-8")
    try:
        temp.replace(path)
    except OSError:       # Windows refuses while another process reads the file
        temp.unlink(missing_ok=True)


def tail_lines(path, size):
    with open(path, "rb") as f:
        f.seek(0, 2)
        start = max(0, f.tell() - size)
        f.seek(start)
        lines = f.read().decode("utf-8", "replace").splitlines()
    return lines[1:] if start else lines


# ---- readings: {"t": seconds, "id": limit, "name": label, "used": percent, "reset": seconds or None}

def claude_readings():
    out = []
    try:
        lines = tail_lines(STATE / "claude.jsonl", 200_000)
    except OSError:
        return out
    for line in lines:
        try:
            row = json.loads(line)
            for key, (used, reset) in row["limits"].items():
                if number(used) is not None:
                    out.append({"t": row["t"], "id": key, "name": NAMES.get(key, key), "used": used, "reset": number(reset)})
        except (ValueError, KeyError, TypeError):
            continue
    return out


def span_name(minutes):
    if not minutes:
        return "limit"
    if minutes == 10080:
        return "weekly limit"
    return f"{minutes // 1440}-day limit" if minutes % 1440 == 0 else f"{round(minutes / 60)}-hour limit"


def codex_readings():
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    files = []
    for name in glob.glob(str(home / "sessions" / "**" / "rollout-*.jsonl"), recursive=True):
        try:
            files.append((os.path.getmtime(name), name))
        except OSError:
            continue
    out = []
    for _, name in sorted(files, reverse=True)[:12]:
        try:
            lines = tail_lines(name, 2_000_000)
        except OSError:
            continue
        for line in lines:
            if '"rate_limits"' not in line:
                continue
            try:
                row = json.loads(line)
                payload = row["payload"]
                if payload.get("type") != "token_count" or not payload.get("rate_limits"):
                    continue
                limits = payload["rate_limits"]
                when = datetime.fromisoformat(row["timestamp"].replace("Z", "+00:00")).timestamp()
                for part in ("primary", "secondary"):
                    window = limits.get(part) or {}
                    used = number(window.get("used_percent"))
                    if used is None:
                        continue
                    name_ = span_name(window.get("window_minutes"))
                    if limits.get("limit_name"):
                        name_ += f" ({limits['limit_name']})"
                    out.append({"t": when, "id": f"{limits.get('limit_id')}-{window.get('window_minutes')}",
                                "name": name_, "used": used, "reset": number(window.get("resets_at"))})
            except (ValueError, KeyError, TypeError, AttributeError):
                continue
    return out


def judge(readings, now=None):
    """Newest reading per limit, with pace and level. Limits whose reset has passed are dropped."""
    now = now or time.time()
    result = []
    for key in sorted({r["id"] for r in readings}):
        rows = sorted((r for r in readings if r["id"] == key), key=lambda r: r["t"])
        last = dict(rows[-1])
        same = [r for r in rows if last["t"] - r["t"] <= PACE_SPAN and abs((r["reset"] or 0) - (last["reset"] or 0)) < 600]
        last["used"] = max(r["used"] for r in same)   # an idle session can repeat an old, lower figure
        if last["reset"] and last["reset"] <= now:
            continue
        seconds, points = last["t"] - same[0]["t"], last["used"] - same[0]["used"]
        full = None
        if now - last["t"] <= FRESH and seconds >= 600 and points >= 2:
            full = last["t"] + (100 - last["used"]) * seconds / points
            if full > now + FORESIGHT or (last["reset"] and full >= last["reset"]):
                full = None
        last["full"] = full
        last["age"] = max(0, now - last["t"])
        if last["used"] >= SAVE or (full and full - now <= SOON):
            last["level"] = "save"
        elif last["used"] >= WATCH:
            last["level"] = "watch"
        else:
            last["level"] = "ok" if last["age"] <= FRESH else "unknown"
        result.append(last)
    return result


def span(seconds):
    minutes = max(0, round(seconds / 60))
    if minutes < 60:
        return f"{minutes} min"
    if minutes < 48 * 60:
        return f"{minutes // 60} h {minutes % 60} min"
    return f"{minutes // 1440} days"


def describe(row, now=None):
    now = now or time.time()
    text = f"{row['name']}: {'at least ' if row['age'] > FRESH else ''}{row['used']:.0f}% used"
    if row["reset"]:
        text += f", resets {datetime.fromtimestamp(row['reset']):%Y-%m-%d %H:%M} (in {span(row['reset'] - now)})"
    if row["full"]:
        text += f", full in about {span(row['full'] - now)} at the pace of the last hour"
    if row["age"] > FRESH:
        text += f", read {span(row['age'])} ago"
    return text


def check(tool):
    if not tool:
        tool = "claude" if os.environ.get("CLAUDECODE") else "codex" if os.environ.get("CODEX_THREAD_ID") else ""
    if tool not in ("claude", "codex"):
        print("Which tool? Add --tool claude or --tool codex. Other tools: not readable by this script.")
        return 2
    rows = judge(claude_readings() if tool == "claude" else codex_readings())
    if not rows:
        print("verdict: unknown")
        print("No current reading. " + (
            "Claude desktop app: use its get_usage tool. Terminal: the status line copy is not set up, or no reply has come in since the last reset."
            if tool == "claude" else "Codex writes one after each reply. An API key account has none."))
        return 0
    order = ["ok", "unknown", "watch", "save"]
    print("verdict: " + max((r["level"] for r in rows), key=order.index))
    for row in rows:
        print("- " + describe(row))
    return 0


# ---- Claude Code status line

def keep_copy(data):
    limits = {}
    for key, value in (data.get("rate_limits") or {}).items():
        if isinstance(value, dict) and number(value.get("used_percentage")) is not None:
            limits[key] = [value["used_percentage"], number(value.get("resets_at"))]
    if not limits:
        return
    path = state_dir() / "claude.jsonl"
    now = time.time()
    try:
        last = json.loads(tail_lines(path, 2_000)[-1])
        if last["limits"] == limits and now - last["t"] < 300:
            return
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        pass
    with open(path, "a", encoding="ascii") as f:
        f.write(json.dumps({"t": round(now), "limits": limits}) + "\n")
    if path.stat().st_size > 400_000:
        write_atomic(path, "\n".join(tail_lines(path, 100_000)) + "\n")


def status_line(show):
    raw = sys.stdin.buffer.read()
    data = {}
    try:
        data = json.loads(raw.decode("utf-8", "replace"))
        keep_copy(data)
        raw = json.dumps(data).encode("ascii")   # survives any shell's text encoding
    except Exception:
        pass                                     # the status line must never break
    if not show:
        sys.stdout.buffer.write(raw)
        return
    parts = [str((data.get("model") or {}).get("display_name", ""))]
    for key, short in (("five_hour", "5h"), ("seven_day", "7d")):
        used = number(((data.get("rate_limits") or {}).get(key) or {}).get("used_percentage"))
        if used is not None:
            parts.append(f"{short} {used:.0f}%")
    print(" | ".join(p for p in parts if p))


# ---- Claude Code hooks

def git(cwd, *args):
    done = subprocess.run(["git", "--no-optional-locks", "-C", cwd, *args], capture_output=True, timeout=8)
    return done.stdout if done.returncode == 0 else None


def snapshot(cwd):
    try:
        head = git(cwd, "rev-parse", "HEAD")
        status = git(cwd, "status", "--porcelain", "--branch")
        if status is None:
            return None
        lines = status.decode("utf-8", "replace").splitlines()
        return {"head": head.decode().strip() if head else "no commit yet", "branch": lines[0][3:] if lines else "",
                "files": lines[1:], "diff": hashlib.sha1(git(cwd, "diff", "HEAD") or b"").hexdigest()}
    except (OSError, subprocess.SubprocessError):
        return None


def safe(session):
    return re.sub(r"[^\w-]", "_", str(session or ""))[:100]


def hit(data):
    session = safe(data.get("session_id"))
    if not session or data.get("agent_id") or data.get("error") not in (None, "rate_limit"):
        return
    folder = STATE / "cutoffs"
    folder.mkdir(parents=True, exist_ok=True)
    note = folder / f"{session}.json"
    write_atomic(note, json.dumps({
        "session": session, "t": round(time.time()), "cwd": data.get("cwd") or os.getcwd(), "transcript": data.get("transcript_path"),
        "message": str(data.get("last_assistant_message") or "")[:200]}, indent=1))
    # Claude Code can exit before this hook ends and take it along. So the note comes first,
    # and a process of its own adds the slower git state.
    command = [sys.executable, "-B", os.path.abspath(__file__), "fill", str(note)]
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    if os.name != "nt":
        subprocess.Popen(command, start_new_session=True, **quiet)
        return
    flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    try:
        subprocess.Popen(command, creationflags=flags | subprocess.CREATE_BREAKAWAY_FROM_JOB, **quiet)
    except OSError:       # the job does not allow leaving it
        subprocess.Popen(command, creationflags=flags, **quiet)


def fill(path):
    """Adds the git state to a fresh cutoff note, unless the session already went on."""
    path = Path(path)
    state_dir()
    note = json.loads(path.read_text(encoding="utf-8"))
    note["git"] = snapshot(note["cwd"])
    if path.exists() and json.loads(path.read_text(encoding="utf-8"))["t"] == note["t"]:
        write_atomic(path, json.dumps(note, indent=1))


def listed(items):
    return ", ".join(items[:15]) + (f" and {len(items) - 15} more" if len(items) > 15 else "")


def compare(note):
    if "git" not in note:
        return "The git state of that moment was not saved, so check git status and the last commit by hand."
    then = note["git"]
    if not then:
        return "The folder had no readable git state, so check the files by hand."
    now = snapshot(note["cwd"])
    if not now:
        return "Git cannot be read there now, so check the files by hand."
    changes = []
    if now["head"] != then["head"]:
        moved = git(note["cwd"], "diff", "--name-only", then["head"], now["head"]) if " " not in then["head"] else None
        names = (moved or b"").decode("utf-8", "replace").splitlines()
        changes.append(f"the commit went from {then['head'][:9]} to {now['head'][:9]}" + (f" ({listed(names)})" if names else ""))
    if now["branch"] != then["branch"]:
        changes.append(f"the branch line went from '{then['branch']}' to '{now['branch']}'")
    new, gone = sorted(set(now["files"]) - set(then["files"])), sorted(set(then["files"]) - set(now["files"]))
    for label, items in (("now also changed", new), ("no longer listed as changed", gone)):
        if items:
            changes.append(f"{label}: {listed(items)}")
    if not new and not gone and now["head"] == then["head"] and now["diff"] != then["diff"]:
        changes.append("the content of the changed files is different")
    if not changes:
        return (f"Git shows no change since then: commit {now['head'][:9]}, {len(now['files'])} uncommitted files "
                "(edits inside untracked files are not compared).")
    return "Changed since then, by someone else or by a job that kept running: " + "; ".join(changes) + "."


def hook(data):
    session = safe(data.get("session_id"))
    event = data.get("hook_event_name")
    if not session or data.get("agent_id") or event not in ("UserPromptSubmit", "PostToolUse"):
        return
    notes = []
    skill = Path(__file__).resolve().parent.parent.name
    cut = STATE / "cutoffs" / f"{session}.json"
    if cut.exists():
        note = json.loads(cut.read_text(encoding="utf-8"))
        cut.replace(cut.with_suffix(".seen"))
        cause = "the usage limit" if "hit your" in note["message"] else "a rate limit, possibly a short one,"
        notes.append(f"{skill}: {cause} stopped this session at {datetime.fromtimestamp(note['t']):%Y-%m-%d %H:%M}. "
                     f"{compare(note)} Before going on with that work, follow 'After the reset' in the {skill} skill.")
    for row in judge(claude_readings()):
        if row["level"] not in ("watch", "save"):
            continue
        told = state_dir() / "told"
        told.mkdir(exist_ok=True)
        mark = told / f"{session}-{safe(row['id'])}-{round((row['reset'] or 0) / 600)}-{row['level']}"
        try:
            os.close(os.open(mark, os.O_CREAT | os.O_EXCL))
        except FileExistsError:
            continue
        step = "Save now" if row["level"] == "save" else "Watch"
        notes.append(f"{skill}: {describe(row)}. Follow '{step}' in the {skill} skill.")
        for old in told.iterdir():
            if time.time() - old.stat().st_mtime > 9 * 86400:
                old.unlink(missing_ok=True)
    if notes:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": "\n".join(notes)}}))


def cutoffs():
    files = [f for f in (STATE / "cutoffs").glob("*") if f.suffix in (".json", ".seen") and time.time() - f.stat().st_mtime < 14 * 86400]
    files.sort(key=os.path.getmtime, reverse=True)
    if not files:
        print("No cutoff notes from the last 14 days.")
    for file in files[:20]:
        note = json.loads(file.read_text(encoding="utf-8"))
        print(f"{datetime.fromtimestamp(note['t']):%Y-%m-%d %H:%M}  session {note['session']}  {note['cwd']}" + ("  (session went on since)" if file.suffix == ".seen" else ""))
        print(f"  tool's message: {note['message']!r}")
        print(f"  {compare(note)}")


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    command = argv[0] if argv else ""
    if command == "check":
        return check(argv[argv.index("--tool") + 1] if "--tool" in argv[:-1] else "")
    if command == "cutoffs":
        cutoffs()
    elif command in ("tee", "line"):
        status_line(command == "line")
    elif command == "fill" and len(argv) > 1:   # started by hit
        fill(argv[1])
    elif command in ("hook", "hit"):
        try:
            {"hook": hook, "hit": hit}[command](json.loads(sys.stdin.buffer.read().decode("utf-8", "replace")))
        except Exception as error:      # a hook must never stop the user's work
            print(f"{command}: {error}", file=sys.stderr)
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
