#!/usr/bin/env python3
"""Jot: append dated entries to separate Markdown books, one private diary and one file per project.

Standard library only, no network access. The data folder comes from JOT_ROOT, else from the
"root" field of the config file (JOT_CONFIG, else ~/.jot/config.json), else ~/Jot.
The data folder must not be inside a git working tree.

  python -I jot.py add --diary --text "..." [--kind goodnight] [--mood 6]
  python -I jot.py add --project "Harbor App" --kind decision --text-file note.txt [--new]
  python -I jot.py show --diary [--last 5]
  python -I jot.py show --project "Harbor App" [--last 5]
  python -I jot.py list
  python -I jot.py where
"""
import argparse
import datetime as dt
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

KINDS = ["entry", "mistake", "chat-error", "decision", "insight", "goodnight"]
LABELS = {
    "en": {"entry": "Entry", "mistake": "My mistake", "chat-error": "Chat error", "decision": "Decision",
           "insight": "Insight", "goodnight": "Good night", "mood": "Mood", "diary": "Diary", "project": "Project",
           "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]},
    "de": {"entry": "Eintrag", "mistake": "Eigener Fehler", "chat-error": "Chatfehler", "decision": "Entscheidung",
           "insight": "Erkenntnis", "goodnight": "Gute Nacht", "mood": "Stimmung", "diary": "Tagebuch", "project": "Projekt",
           "days": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"]},
}
NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                "eight": "8", "nine": "9", "ten": "10", "eins": "1", "zwei": "2", "drei": "3", "vier": "4",
                "fuenf": "5", "sechs": "6", "sieben": "7", "acht": "8", "neun": "9", "zehn": "10"}


class JotError(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


def fold(s):
    s = s.replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    s = s.replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return s.casefold()


def norm_name(s):
    words = re.findall(r"[a-z0-9]+", fold(s))
    return " ".join(NUMBER_WORDS.get(w, w) for w in words)


def slug(s):
    return norm_name(s).replace(" ", "-") or "project"


def load_config():
    path = Path(os.environ.get("JOT_CONFIG") or Path.home() / ".jot" / "config.json")
    cfg = {}
    if path.is_file():
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            raise JotError(f"cannot read config {path}: {e}")
    root = os.environ.get("JOT_ROOT") or cfg.get("root") or str(Path.home() / "Jot")
    lang = cfg.get("lang", "en")
    if lang not in LABELS:
        raise JotError(f"config lang must be one of {sorted(LABELS)}")
    return path, Path(root).expanduser().resolve(), lang, cfg.get("projects", {})


def inside_git(p):
    for d in [p, *p.parents]:
        if (d / ".git").exists():
            return d
    return None


def check_root(root, create):
    repo = inside_git(root)
    if repo:
        raise JotError(f"refusing: data folder {root} is inside the git working tree {repo}. "
                       "Choose a folder outside any repository in the config.", 3)
    if create:
        (root / "projects").mkdir(parents=True, exist_ok=True)


def now():
    fixed = os.environ.get("JOT_NOW")
    if fixed:
        return dt.datetime.fromisoformat(fixed)
    return dt.datetime.now().astimezone()


def title_of(f):
    try:
        with f.open(encoding="utf-8") as h:
            first = h.readline().strip()
    except OSError:
        return f.stem
    return first[2:].split(": ", 1)[-1].strip() if first.startswith("# ") else f.stem


def projects(root):
    d = root / "projects"
    return {title_of(f): f for f in sorted(d.glob("*.md"))} if d.is_dir() else {}


def resolve_project(root, name, aliases, new):
    want = norm_name(name)
    if not want:
        raise JotError("empty project name")
    configured = False
    for canon, alist in aliases.items():
        if want in {norm_name(canon), *(norm_name(a) for a in alist)}:
            name, want, configured = canon, norm_name(canon), True
            break
    existing = projects(root)
    for t, f in existing.items():
        if norm_name(t) == want:
            return t, f
    if not (new or configured):
        known = ", ".join(existing) or "none yet"
        raise JotError(f"unknown project '{name}'. Existing projects: {known}. Add --new to start it.", 4)
    return name.strip(), root / "projects" / f"{slug(name)}.md"


def book(args, root, lang, aliases, create):
    if args.diary:
        return LABELS[lang]["diary"], root / "diary.md", f"# {LABELS[lang]['diary']}"
    title, f = resolve_project(root, args.project, aliases, getattr(args, "new", False) and create)
    if not create and not f.exists():
        return title, f, None
    return title, f, f"# {LABELS[lang]['project']}: {title}"


def read_text(args):
    if args.text_file:
        raw = Path(args.text_file).read_bytes()
        text = raw.decode("utf-8-sig")
    else:
        text = args.text or ""
    text = text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not text.strip():
        raise JotError("nothing to write: the text is empty")
    return text


def cmd_add(args):
    _, root, lang, aliases = load_config()
    check_root(root, create=True)
    title, f, header = book(args, root, lang, aliases, create=True)
    text = read_text(args)
    if args.mood is not None and not 1 <= args.mood <= 10:
        raise JotError("mood must be a whole number from 1 to 10")
    t = now()
    L = LABELS[lang]
    day = t.strftime("%Y-%m-%d")
    old = f.read_text(encoding="utf-8") if f.exists() else ""
    days = re.findall(r"^## (\d{4}-\d{2}-\d{2})", old, re.M)
    parts = []
    if not old:
        parts.append(header + "\n")
    if not days or days[-1] != day:
        parts.append(f"\n## {day} · {L['days'][t.weekday()]}\n")
    head = f"### {t.strftime('%H:%M')} · {L[args.kind]}"
    if args.mood is not None:
        head += f" · {L['mood']} {args.mood}/10"
    quoted = "\n".join(("> " + line).rstrip() for line in text.split("\n"))
    block = f"\n{head}\n\n{quoted}\n"
    parts.append(block)
    if old and not old.endswith("\n"):
        parts.insert(0, "\n")
    with f.open("a", encoding="utf-8", newline="\n") as h:
        h.write("".join(parts))
    print(f"Saved to {f}")
    print(block.strip("\n"))


def entries(text):
    out, day = [], None
    for chunk in re.split(r"^(?=## |### )", text, flags=re.M):
        if chunk.startswith("## "):
            day = chunk[3:].split("\n", 1)[0].strip()
        elif chunk.startswith("### "):
            out.append((day, chunk.rstrip("\n")))
    return out


def cmd_show(args):
    _, root, lang, aliases = load_config()
    check_root(root, create=False)
    title, f, _ = book(args, root, lang, aliases, create=False)
    if not f.exists():
        print(f"No entries yet in {title} ({f}).")
        return
    items = entries(f.read_text(encoding="utf-8"))[-args.last:]
    print(f"{title}: last {len(items)} entries from {f}")
    shown = None
    for day, e in items:
        if day != shown:
            print(f"\n## {day}")
            shown = day
        print("\n" + e)


def cmd_list(args):
    _, root, _, _ = load_config()
    check_root(root, create=False)
    diary = root / "diary.md"
    print(f"Diary: {'exists' if diary.exists() else 'not started'}")
    names = list(projects(root))
    print("Projects: " + (", ".join(names) if names else "none yet"))


def cmd_where(args):
    cfg, root, lang, _ = load_config()
    print(f"Config: {cfg} ({'found' if cfg.is_file() else 'not found, defaults in use'})")
    print(f"Data folder: {root}")
    print(f"Labels: {lang}")
    repo = inside_git(root)
    print("Git check: " + (f"FAIL, inside {repo}" if repo else "ok, outside any git working tree"))


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="jot", description="Separate Markdown diary and project logs.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def target(sp):
        g = sp.add_mutually_exclusive_group(required=True)
        g.add_argument("--diary", action="store_true", help="the private diary")
        g.add_argument("--project", help="one project log, by name or alias")

    a = sub.add_parser("add", help="append one entry")
    target(a)
    a.add_argument("--kind", choices=KINDS, default="entry")
    a.add_argument("--mood", type=int)
    t = a.add_mutually_exclusive_group(required=True)
    t.add_argument("--text")
    t.add_argument("--text-file")
    a.add_argument("--new", action="store_true", help="start a project log that does not exist yet")
    a.set_defaults(fn=cmd_add)
    s = sub.add_parser("show", help="print the last entries of one book")
    target(s)
    s.add_argument("--last", type=int, default=5)
    s.set_defaults(fn=cmd_show)
    sub.add_parser("list", help="name the books without reading them").set_defaults(fn=cmd_list)
    sub.add_parser("where", help="print config and data folder").set_defaults(fn=cmd_where)
    args = p.parse_args(argv)
    try:
        args.fn(args)
    except JotError as e:
        print(f"jot: {e}", file=sys.stderr)
        return e.code
    except OSError as e:
        print(f"jot: cannot access {e.filename or 'the data folder'}: {e.strerror or e}. Nothing was saved.", file=sys.stderr)
        return 5
    return 0


if __name__ == "__main__":
    sys.exit(main())
