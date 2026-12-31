#!/usr/bin/env python3
"""egg-timer: reminders for the next minutes and hours, a stop time, and the clock for the agent.

Standard library only, no network access. Everything lives in ~/.egg-timer (or EGG_HOME).

  add     --in 45m | --at 15:20   --text T | --text-file F   [--lang CODE]
  stop    --in 30m | --at 18:00   [--warn 10m] [--lang CODE]     one stop time, a new one replaces the old
  list
  cancel  ID | --all
  worked                       how long the user has been writing, with the gaps (needs the hook)
  wait    ID [--warn]          blocks until that timer (or its early warning) is due, for a background job
  test    [--lang CODE]       shows one popup now
  install | uninstall          adds or removes the Claude Code hook in the user-level settings.json
  hook                         called by Claude Code on every message
  ring    ID [--warn]          called by the Windows Task Scheduler
"""
import argparse
import contextlib
import datetime as dt
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from xml.sax.saxutils import escape

MAX_AHEAD = dt.timedelta(hours=24)   # longer than a day belongs in a calendar
GAP = dt.timedelta(minutes=30)       # silence this long is listed as a gap in "worked"
NEW_DAY = dt.timedelta(hours=3)      # silence this long starts a new working stretch
AWAY_NOTE = dt.timedelta(minutes=10) # the hook mentions the user's silence from here on
KEEP_BEATS = dt.timedelta(hours=48)
TASK_FOLDER = "\\EggTimer\\"
POWERSHELL_APP = "{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe"
TEXT = {
    "en": {"stop": "Time to stop", "warn": "{n} min left until {t}", "test": "The popup works.", "ok": "Got it"},
    "de": {"stop": "Feierabend", "warn": "Noch {n} Min. bis {t}", "test": "Die Meldung funktioniert.", "ok": "Alles klar"},
    "fr": {"stop": "C'est l'heure d'arrêter", "warn": "Encore {n} min jusqu'à {t}", "test": "La notification fonctionne.", "ok": "Compris"},
    "es": {"stop": "Hora de parar", "warn": "Quedan {n} min hasta las {t}", "test": "La notificación funciona.", "ok": "Entendido"},
    "it": {"stop": "È ora di smettere", "warn": "Ancora {n} min fino alle {t}", "test": "La notifica funziona.", "ok": "Ho capito"},
    "pt": {"stop": "Hora de parar", "warn": "Faltam {n} min até às {t}", "test": "A notificação funciona.", "ok": "Entendi"},
    "nl": {"stop": "Tijd om te stoppen", "warn": "Nog {n} min tot {t}", "test": "De melding werkt.", "ok": "Begrepen"},
    "sv": {"stop": "Dags att sluta", "warn": "{n} min kvar till {t}", "test": "Aviseringen fungerar.", "ok": "Uppfattat"},
    "da": {"stop": "Tid til at stoppe", "warn": "{n} min tilbage til {t}", "test": "Notifikationen virker.", "ok": "Forstået"},
    "nb": {"stop": "På tide å slutte", "warn": "{n} min igjen til {t}", "test": "Varselet fungerer.", "ok": "Skjønner"},
    "pl": {"stop": "Pora kończyć", "warn": "Jeszcze {n} min do {t}", "test": "Powiadomienie działa.", "ok": "Rozumiem"},
    "cs": {"stop": "Čas skončit", "warn": "Ještě {n} min do {t}", "test": "Oznámení funguje.", "ok": "Rozumím"},
    "tr": {"stop": "Bırakma zamanı", "warn": "{t} saatine {n} dk kaldı", "test": "Bildirim çalışıyor.", "ok": "Anladım"},
    "ru": {"stop": "Пора заканчивать", "warn": "Осталось {n} мин до {t}", "test": "Уведомление работает.", "ok": "Понятно"},
    "uk": {"stop": "Час закінчувати", "warn": "Залишилося {n} хв до {t}", "test": "Сповіщення працює.", "ok": "Зрозуміло"},
    "ja": {"stop": "終了の時間です", "warn": "{t}まであと{n}分", "test": "通知は正常に動作しています。", "ok": "了解"},
    "ko": {"stop": "마칠 시간입니다", "warn": "{t}까지 {n}분 남았습니다", "test": "알림이 작동합니다.", "ok": "확인"},
    "zh": {"stop": "该收工了", "warn": "距离 {t} 还有 {n} 分钟", "test": "通知正常。", "ok": "知道了"},
    "zh-tw": {"stop": "該收工了", "warn": "距離 {t} 還有 {n} 分鐘", "test": "通知正常。", "ok": "知道了"},
}


class EggError(Exception):
    pass


# ---------- clock ----------

def now():
    fixed = os.environ.get("EGG_NOW")  # tests only
    t = dt.datetime.fromisoformat(fixed) if fixed else dt.datetime.now(dt.timezone.utc)
    return t.astimezone()


def parse(iso):
    return dt.datetime.fromisoformat(iso).astimezone()


def parse_span(s):
    s = s.strip().lower().replace(",", ".")
    if re.fullmatch(r"\d+(\.\d+)?", s):
        s += "m"
    m = re.fullmatch(r"(?:(\d+(?:\.\d+)?)h)?\s*(?:(\d+(?:\.\d+)?)m)?\s*(?:(\d+)s)?", s)
    if not m or not any(m.groups()):
        raise EggError(f"cannot read the duration {s!r}, use 45m, 2h or 1h30m")
    h, mi, se = (float(x or 0) for x in m.groups())
    span = dt.timedelta(hours=h, minutes=mi, seconds=se)
    if span <= dt.timedelta(0):
        raise EggError("the duration must be longer than zero")
    return span


def target(a):
    t = now()
    if a.span:
        at = (t.astimezone(dt.timezone.utc) + parse_span(a.span)).astimezone()
    else:
        m = re.fullmatch(r"([01]?\d|2[0-3])[:.]([0-5]\d)", a.at.strip())
        if not m:
            raise EggError(f"cannot read the time {a.at!r}, use 24-hour HH:MM")
        naive = t.replace(tzinfo=None, hour=int(m[1]), minute=int(m[2]), second=0, microsecond=0)
        naive = naive.replace(fold=0)
        at = naive.astimezone()
        if at <= t:  # when the clocks go back, the same time comes twice in one night
            again = naive.replace(fold=1).astimezone()
            at = again if again > t else (naive + dt.timedelta(days=1)).astimezone()
    if at - t > MAX_AHEAD + dt.timedelta(hours=1):  # one hour of slack for a clock change
        raise EggError("egg-timer covers the next 24 hours only, use a calendar for later")
    return at


def clock(t, ref=None):
    return t.strftime("%H:%M") if t.date() == (ref or now()).date() else t.strftime("%Y-%m-%d %H:%M")


def span_text(d):
    m = max(0, round(d.total_seconds() / 60))
    return f"{m} min" if m < 60 else f"{m // 60} h {m % 60:02d} min"


# ---------- state ----------

def home():
    if os.environ.get("EGG_HOME"):
        return Path(os.environ["EGG_HOME"])
    here = Path(__file__).resolve().parent  # the scheduled popup runs the copy that lies next to the timers
    return here if (here / "timers.json").exists() else Path.home() / ".egg-timer"


def own_copy():
    """A skill update can move the skill folder, so popups and the hook use this copy."""
    source, copy = Path(__file__).resolve(), home() / "egg.py"
    copy.parent.mkdir(parents=True, exist_ok=True)
    if source != copy.resolve() and (not copy.exists() or copy.read_bytes() != source.read_bytes()):
        shutil.copyfile(source, copy)
    return copy.resolve()


@contextlib.contextmanager
def state(patience=5.0):
    """The state as a dict, locked against other sessions. Saved on a clean exit when it changed."""
    h = home()
    h.mkdir(parents=True, exist_ok=True)
    lock, file, end = h / "lock", h / "timers.json", time.monotonic() + patience
    while True:
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except OSError as e:  # FileExistsError, or PermissionError while Windows still deletes the lock
            if not isinstance(e, (FileExistsError, PermissionError)) or time.monotonic() > end:
                raise EggError(f"the timer file is busy ({lock})")
            with contextlib.suppress(OSError):
                if time.time() - lock.stat().st_mtime > 30:  # left behind by a crash
                    lock.unlink()
            time.sleep(0.05)
    try:
        data = {}
        if file.exists():
            try:
                data = json.loads(file.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    raise ValueError("not an object")
            except ValueError:
                bad = file.with_name(f"timers.bad-{int(time.time())}.json")
                file.replace(bad)
                print(f"the timer file was unreadable and is kept as {bad}, starting empty", file=sys.stderr)
                data = {}
        for key, empty in (("next", 1), ("timers", []), ("beats", [])):
            data.setdefault(key, empty)
        before = json.dumps(data)
        yield data
        if json.dumps(data) != before:
            tmp = file.with_suffix(".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
            tmp.replace(file)
    finally:
        with contextlib.suppress(OSError):
            lock.unlink()


def find(data, tid):
    return next((t for t in data["timers"] if t["id"] == tid), None)


# ---------- Windows popup ----------

def powershell(script, **env):
    """Values travel as environment variables, so no user text is ever part of the script."""
    exe = shutil.which("powershell.exe")  # Windows PowerShell 5.1: version 7 cannot show the popup
    if os.name != "nt" or not exe:
        raise EggError("popups need Windows")
    r = subprocess.run([exe, "-NoProfile", "-NonInteractive", "-Command", "$ErrorActionPreference='Stop'; " + script],
                       env={**os.environ, **env}, capture_output=True, text=True, errors="replace", timeout=40,
                       stdin=subprocess.DEVNULL, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if r.returncode:
        raise EggError((r.stderr or r.stdout).strip().split("\n")[0] or f"PowerShell exit code {r.returncode}")


PS_REGISTER = (
    "$a = New-ScheduledTaskAction -Execute $env:EGG_EXE -Argument $env:EGG_ARGS; "
    "$at = [DateTimeOffset]::Parse($env:EGG_AT, [Globalization.CultureInfo]::InvariantCulture).LocalDateTime; "
    "$t = New-ScheduledTaskTrigger -Once -At $at; "
    "$t.EndBoundary = $at.AddDays(1).ToString('s'); "
    "$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries "
    "-DeleteExpiredTaskAfter (New-TimeSpan -Hours 1); "
    "$null = Register-ScheduledTask -TaskPath $env:EGG_FOLDER -TaskName $env:EGG_TASK -Action $a -Trigger $t -Settings $s -Force"
)
PS_UNREGISTER = (
    "Get-ScheduledTask -TaskPath $env:EGG_FOLDER -ErrorAction SilentlyContinue | "
    "Where-Object { $_.TaskName -in $env:EGG_TASK.Split(',') } | Unregister-ScheduledTask -Confirm:$false"
)
PS_TOAST = (
    "$null = [Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime]; "
    "$null = [Windows.Data.Xml.Dom.XmlDocument, Windows.Data.Xml.Dom.XmlDocument, ContentType = WindowsRuntime]; "
    "$x = New-Object Windows.Data.Xml.Dom.XmlDocument; $x.LoadXml($env:EGG_XML); "
    "$n = New-Object Windows.UI.Notifications.ToastNotification $x; "
    "[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($env:EGG_APP).Show($n); "
    "Start-Sleep -Milliseconds 700"
)


def schedule(timer, at, warn=False):
    exe = Path(sys.executable)
    quiet = exe.with_name("pythonw.exe")  # no console window
    args = f'-I "{own_copy()}" ring {timer["id"]}' + (" --warn" if warn else "")
    powershell(PS_REGISTER, EGG_EXE=str(quiet if quiet.exists() else exe), EGG_ARGS=args, EGG_AT=at.isoformat(),
               EGG_FOLDER=TASK_FOLDER, EGG_TASK=f"egg-{timer['id']}" + ("-warn" if warn else ""))


def unschedule(ids):
    if os.name == "nt" and ids:
        powershell(PS_UNREGISTER, EGG_FOLDER=TASK_FOLDER,
                   EGG_TASK=",".join(n for i in ids for n in (f"egg-{i}", f"egg-{i}-warn")))


def pick_lang(name):
    """The key in TEXT for a language name such as de_AT, English when there is no translation."""
    name = (name or "").lower().replace("_", "-")
    if name in ("zh-hk", "zh-mo") or name.startswith("zh-hant"):
        name = "zh-tw"
    name = {"no": "nb", "nn": "nb"}.get(name.split("-")[0], name)
    return name if name in TEXT else name.split("-")[0] if name.split("-")[0] in TEXT else "en"


def windows_lang():
    """The display language of Windows. Elsewhere there is no popup, so English is enough."""
    if os.name != "nt":
        return "en"
    import ctypes
    import locale
    return pick_lang(locale.windows_locale.get(ctypes.windll.kernel32.GetUserDefaultUILanguage()))


def toast_xml(text, lang):
    # scenario "reminder" keeps the popup on screen until it is clicked away
    return ('<toast scenario="reminder"><visual><binding template="ToastGeneric">'
            f'<text>egg-timer</text><text>{escape(text)}</text></binding></visual>'
            f'<actions><action activationType="system" arguments="dismiss" content="{TEXT[lang]["ok"]}"/></actions></toast>')


def popup(text, lang):
    """True for a Windows notification, False when only the fallback window could be shown."""
    try:
        powershell(PS_TOAST, EGG_XML=toast_xml(text, lang), EGG_APP=POWERSHELL_APP)
        return True
    except (EggError, OSError, subprocess.SubprocessError) as e:
        if os.name != "nt":
            raise
        with (home() / "popup-errors.log").open("a", encoding="utf-8") as f:
            f.write(f"{now().isoformat(timespec='seconds')} {e}\n")
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "egg-timer", 0x40 | 0x40000)  # info icon, on top
        return False


# ---------- commands ----------

def set_alarms(timer):
    """Schedules the popups and says honestly whether they will come."""
    try:
        schedule(timer, parse(timer["at"]))
        if timer.get("warn"):
            schedule(timer, parse(timer["warn"]), warn=True)
        print("popup: set")
    except (EggError, OSError, subprocess.SubprocessError) as e:
        print(f"popup: NOT set ({e}). The reminder only appears in the chat, with the next message after it is due.")


def new_timer(data, at, text, kind, lang):
    timer = {"id": data["next"], "kind": kind, "at": at.isoformat(timespec="seconds"), "text": text, "lang": lang}
    data["next"] += 1
    data["timers"].append(timer)
    return timer


def hook_note():
    if not os.environ.get("CLAUDECODE"):
        print("hook: not available in this tool, so the chat will not mention it on its own")
    elif not hook_installed():
        print("hook: not installed, so the chat will not mention it on its own")


def cmd_add(a):
    text = Path(a.text_file).read_text(encoding="utf-8-sig") if a.text_file else a.text
    text = " ".join(text.split())
    if not text:
        raise EggError("the reminder has no text")
    at = target(a)
    with state() as data:
        timer = new_timer(data, at, text, "timer", a.lang)
    print(f"timer {timer['id']}: {clock(at)} (in {span_text(at - now())}) {text}")
    set_alarms(timer)
    hook_note()


def cmd_stop(a):
    at, t = target(a), now()
    early = at - parse_span(a.warn)
    with state() as data:
        old = [x["id"] for x in data["timers"] if x["kind"] == "stop"]
        data["timers"] = [x for x in data["timers"] if x["kind"] != "stop"]
        timer = new_timer(data, at, "", "stop", a.lang)
        if early > t:
            timer["warn"] = early.isoformat(timespec="seconds")
    print(f"stop time {timer['id']}: {clock(at)} (in {span_text(at - t)})" + (", replaces the old one" if old else ""))
    print(f"early warning: {clock(early)}" if early > t else "early warning: none, too close to the stop time")
    with contextlib.suppress(EggError, OSError, subprocess.SubprocessError):
        unschedule(old)
    set_alarms(timer)
    hook_note()


def cmd_list(a):
    t = now()
    with state() as data:
        if not hook_installed():  # nothing else clears a timer that is long over
            data["timers"] = [x for x in data["timers"] if t - parse(x["at"]) < MAX_AHEAD]
        timers = sorted(data["timers"], key=lambda x: parse(x["at"]))
    print(f"now: {t.strftime('%Y-%m-%d %H:%M')}")
    for x in timers:
        at = parse(x["at"])
        when = f"in {span_text(at - t)}" if at > t else f"due since {span_text(t - at)}"
        print(f"{x['id']}: {clock(at)} ({when}) {'STOP TIME' if x['kind'] == 'stop' else x['text']}")
    if not timers:
        print("no timers")


def cmd_cancel(a):
    if a.all == (a.id is not None):
        raise EggError("give one ID or --all")
    with state() as data:
        gone = [x for x in data["timers"] if a.all or x["id"] == a.id]
        data["timers"] = [x for x in data["timers"] if x not in gone]
    if not gone and not a.all:
        raise EggError(f"no timer {a.id}, see list")
    print("canceled: " + (", ".join(str(x["id"]) for x in gone) or "nothing was running"))
    try:
        unschedule([x["id"] for x in gone])
    except (EggError, OSError, subprocess.SubprocessError) as e:
        print(f"the Windows task stays until it expires, but it will show nothing ({e})")


def cmd_worked(a):
    t = now()
    with state() as data:
        beats = sorted(parse(b) for b in data["beats"])
    if not beats:
        print("no data: the hook is not installed or has not seen a message yet")
        return
    start = 0
    for i in range(1, len(beats)):
        if beats[i] - beats[i - 1] >= NEW_DAY:
            start = i
    run = beats[start:]
    gaps = [(x, y) for x, y in zip(run, run[1:]) if y - x >= GAP]
    print(f"first message: {clock(run[0])}, now: {clock(t)}, total: {span_text(t - run[0])}, messages: {len(run)}")
    for x, y in gaps:
        print(f"no message: {clock(x)} to {clock(y)} ({span_text(y - x)})")


def cmd_wait(a):
    key = "warn" if a.warn else "at"
    with state() as data:
        timer = find(data, a.id)
    if not timer or not timer.get(key):
        raise EggError(f"no timer {a.id}" + (" with an early warning" if a.warn else ""))
    due = parse(timer[key])
    while now() < due:
        time.sleep(min(5.0, max(0.05, (due - now()).total_seconds())))
        if now() < due:
            with state() as data:
                if not find(data, a.id):
                    print("canceled or replaced, nothing to say")
                    return
    left = parse(timer["at"]) - now()
    if a.warn:
        print(f"stop time {clock(parse(timer['at']))} is {span_text(left)} away")
    else:
        print("due: " + (timer["text"] or "stop time reached"))


def cmd_ring(a):
    with state() as data:
        timer = find(data, a.id)
    key = "warn" if a.warn else "at"
    if not timer or not timer.get(key) or now() < parse(timer[key]) - dt.timedelta(seconds=30):
        return  # canceled, already said in the chat, or a leftover task
    words, at = TEXT[timer["lang"]], parse(timer["at"])
    if a.warn:
        left = at - now()
        if left <= dt.timedelta(0):
            return  # the computer slept through the warning
        text = words["warn"].format(n=max(1, round(left.total_seconds() / 60)), t=clock(at))
    else:
        text = timer["text"] or f"{words['stop']} ({clock(at)})"
    popup(text, timer["lang"])
    if not a.warn and not hook_installed():  # with the hook, the chat mentions it once and clears it
        with state() as data:
            data["timers"] = [x for x in data["timers"] if x["id"] != a.id]


def cmd_test(a):
    if popup(TEXT[a.lang]["test"], a.lang):
        print("popup sent. If none is visible, check Do not disturb and the notification settings of Windows PowerShell.")
    else:
        print(f"the notification failed and only a plain window was shown, see {home() / 'popup-errors.log'}")


# ---------- hook (Claude Code only) ----------

def cmd_hook(a):
    """Adds the time and due timers to the user's message. Never blocks, never fails loudly."""
    try:
        raw = json.loads(sys.stdin.buffer.read().decode("utf-8", "replace") or "{}")
        automatic = str(raw.get("prompt", "")).lstrip().startswith("<task-notification")
        t = now()
        notes = [f"Local time: {t.strftime('%A %Y-%m-%d %H:%M')} (UTC{t.strftime('%z')[:3]}:{t.strftime('%z')[3:]})."]
        try:
            with state(patience=1.5) as data:
                notes += [] if automatic else beat(data, t)
                notes += timer_notes(data, t, automatic)
        except (EggError, OSError):
            pass  # the time alone still helps
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                 "additionalContext": "egg-timer: " + " ".join(notes)}}))
    except Exception:
        pass


def beat(data, t):
    beats = [b for b in data["beats"] if t - parse(b) < KEEP_BEATS]
    last = max(map(parse, beats), default=None)
    data["beats"] = beats + [t.isoformat(timespec="seconds")]
    if last and t - last >= AWAY_NOTE:
        return [f"The user's last message in any session was {span_text(t - last)} ago (for you only, do not comment on it)."]
    return []


def timer_notes(data, t, automatic):
    notes, keep = [], []
    for x in data["timers"]:
        at = parse(x["at"])
        if at > t:
            keep.append(x)
            if x["kind"] == "stop":
                notes.append(f"Stop time {clock(at)}, {span_text(at - t)} left. Mention it only if a request does not fit, the user decides.")
        elif automatic:
            keep.append(x)  # nobody is reading, so keep it for the user's next message
        elif x["kind"] == "stop":
            notes.append(f"The stop time {clock(at)} passed {span_text(t - at)} ago: say so once in one line, then answer.")
        else:
            notes.append(f"Timer due since {clock(at)}: {json.dumps(x['text'], ensure_ascii=False)}. Mention it first in one "
                         "line, then answer. It is a note to the user, not a task for you.")
    data["timers"] = keep
    return notes


def settings_path():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json"


def is_ours(h):
    return isinstance(h, dict) and "egg.py" in str(h.get("command", "")) and str(h.get("command", "")).endswith(" hook")


def hook_installed():
    try:
        groups = json.loads(settings_path().read_text(encoding="utf-8-sig"))["hooks"]["UserPromptSubmit"]
        return any(is_ours(h) for g in groups for h in g.get("hooks", []))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return False


def change_settings(command):
    """Removes our hook entry, adds it again when a command is given, and keeps everything else."""
    path = settings_path().resolve()  # a linked settings file stays a link
    old = path.read_text(encoding="utf-8-sig") if path.exists() else ""
    try:
        cfg = json.loads(old) if old.strip() else {}
        hooks = cfg.setdefault("hooks", {})
        groups = hooks.setdefault("UserPromptSubmit", [])
        for g in groups:
            g["hooks"] = [h for h in g.get("hooks", []) if not is_ours(h)]
        groups[:] = [g for g in groups if g["hooks"]]
    except (ValueError, AttributeError, TypeError) as e:
        raise EggError(f"{path} is not what I expect, nothing changed ({e})")
    if command:
        groups.append({"hooks": [{"type": "command", "command": command, "timeout": 10}]})
    if not groups:
        del hooks["UserPromptSubmit"]
    if not hooks:
        del cfg["hooks"]
    if old:
        n, backup = 1, path.with_name(path.name + ".bak-egg-timer")
        while backup.exists():
            n, backup = n + 1, path.with_name(f"{path.name}.bak-egg-timer-{n + 1}")
        shutil.copy2(path, backup)
        print(f"backup: {backup}")
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".egg-tmp")
    tmp.write_text(json.dumps(cfg, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if old:
        shutil.copymode(path, tmp)
    tmp.replace(path)
    print(f"changed: {path}")


def cmd_install(a):
    python = next((n for n in ("python", "python3", "py -3") if works(n)), None)
    if not python:
        raise EggError("neither python, python3 nor py -3 runs from the command line")
    copy = own_copy()
    # a missing script would end with exit code 2, and Claude Code blocks the message on that
    guard = ("import os,sys,runpy; sys.argv=sys.argv[1:]; "
             "os.path.isfile(sys.argv[0]) and runpy.run_path(sys.argv[0], run_name='__main__')")
    command = f'{python} -I -c "{guard}" "{copy.as_posix()}" hook'
    probe = subprocess.run([*python.split(), "-I", "-c", guard, str(copy), "hook"], input=b'{"prompt":"<task-notification>"}', capture_output=True, timeout=20)
    if b"Local time" not in probe.stdout:
        raise EggError("the hook gives no output, nothing changed in the settings")
    change_settings(command)
    print("installed. It works in sessions started from now on.")


def works(name):
    try:  # on Windows "python" can be a shop link that runs nothing
        exe, *rest = name.split()
        return bool(shutil.which(exe)) and subprocess.run([exe, *rest, "-I", "-c", ""], capture_output=True, timeout=20).returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def cmd_uninstall(a):
    if hook_installed():
        change_settings(None)
    else:
        print("the hook is not in the settings, nothing changed")


def main():
    for s in (sys.stdout, sys.stderr):
        if s and hasattr(s, "reconfigure"):  # pythonw has no streams
            s.reconfigure(encoding="utf-8")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("add", "stop"):
        c = sub.add_parser(name)
        g = c.add_mutually_exclusive_group(required=True)
        g.add_argument("--in", dest="span")
        g.add_argument("--at")
        c.add_argument("--lang", type=pick_lang, default=windows_lang())
        if name == "add":
            g = c.add_mutually_exclusive_group(required=True)
            g.add_argument("--text")
            g.add_argument("--text-file")
        else:
            c.add_argument("--warn", default="10m")
    c = sub.add_parser("cancel")
    c.add_argument("id", type=int, nargs="?")
    c.add_argument("--all", action="store_true")
    for name in ("wait", "ring"):
        c = sub.add_parser(name)
        c.add_argument("id", type=int)
        c.add_argument("--warn", action="store_true")
    sub.add_parser("test").add_argument("--lang", type=pick_lang, default=windows_lang())
    for name in ("list", "worked", "install", "uninstall", "hook"):
        sub.add_parser(name)
    a = p.parse_args()
    try:
        globals()["cmd_" + a.cmd](a)
    except (EggError, OSError, OverflowError, subprocess.SubprocessError) as e:
        print(f"egg-timer: {e}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
