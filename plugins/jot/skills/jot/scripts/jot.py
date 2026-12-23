#!/usr/bin/env python3
"""Jot: dated entries in separate Markdown books, one private diary and one file per project.

Standard library only, no network access. The data folder comes from JOT_ROOT, else from the
"root" field of the config file (JOT_CONFIG, else ~/.jot/config.json), else ~/Jot.
The data folder must not be inside a git working tree. Every command works on one book only.

  add       --diary | --project NAME  --text T | --text-file F  [--kind K] [--mood 1-10] [--title T] [--new]
  amend     --diary | --project NAME  [--mood N] [--append-text T | --append-file F] [--expect ID]
  show      --diary | --project NAME  [--last N] [--kind K,K] [--id ID]
  search    --diary | --project NAME  --query WORDS [--kind K,K] [--after DATE] [--before DATE] [--last N]
  link      --diary | --project NAME  --from ID --to ID
  onthisday --diary | --project NAME  [--years 1,2] [--exclude WORD,WORD]
  view      --diary | --project NAME  [--out FILE.html]
  draft     start (--diary | --project NAME) | add (--text T | --text-file F) | status | save [--kind K] [--mood N] [--title T] | discard
  list | where

Entry IDs look like "2026-03-02 21:14", a second entry in the same minute gets "#2".
"""
import argparse
import datetime as dt
import html
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

KINDS = ["entry", "mistake", "chat-error", "decision", "insight", "good", "solved", "goodnight"]
LABELS = {
    "en": {"entry": "Entry", "mistake": "My mistake", "chat-error": "Chat error", "decision": "Decision",
           "insight": "Insight", "good": "Went well", "solved": "Solved", "goodnight": "Good night",
           "mood": "Mood", "diary": "Diary", "project": "Project", "added": "Added", "continued": "Continued",
           "follows": "Follows", "morning": "Morning", "midday": "Midday", "evening": "Evening",
           "no_mood": "no mood given", "entries": "entries",
           "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
           "months": ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                      "October", "November", "December"]},
    "de": {"entry": "Eintrag", "mistake": "Eigener Fehler", "chat-error": "Chatfehler", "decision": "Entscheidung",
           "insight": "Erkenntnis", "good": "Lief gut", "solved": "Gelöst", "goodnight": "Gute Nacht",
           "mood": "Stimmung", "diary": "Tagebuch", "project": "Projekt", "added": "Ergänzt", "continued": "Fortsetzung",
           "follows": "Anschluss an", "morning": "Morgens", "midday": "Mittags", "evening": "Abends",
           "no_mood": "keine Stimmung angegeben", "entries": "Einträge",
           "days": ["Montag", "Dienstag", "Mittwoch", "Donnerstag", "Freitag", "Samstag", "Sonntag"],
           "months": ["Januar", "Februar", "März", "April", "Mai", "Juni", "Juli", "August", "September",
                      "Oktober", "November", "Dezember"]},
}
LABEL_TO_KIND = {L[k]: k for L in LABELS.values() for k in KINDS}
MOOD_WORDS = {L["mood"] for L in LABELS.values()}
NUMBER_WORDS = {"one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
                "eight": "8", "nine": "9", "ten": "10", "eins": "1", "zwei": "2", "drei": "3", "vier": "4",
                "fuenf": "5", "sechs": "6", "sieben": "7", "acht": "8", "neun": "9", "zehn": "10"}


class JotError(Exception):
    def __init__(self, msg, code=2):
        super().__init__(msg)
        self.code = code


# ---------- names, config, folder ----------

def fold(s):
    s = s.replace("ß", "ss").replace("ä", "ae").replace("ö", "oe").replace("ü", "ue")
    s = s.replace("Ä", "Ae").replace("Ö", "Oe").replace("Ü", "Ue")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    return s.casefold()


def norm_name(s):
    return " ".join(NUMBER_WORDS.get(w, w) for w in re.findall(r"[a-z0-9]+", fold(s)))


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
    return {"path": path, "root": Path(root).expanduser().resolve(), "lang": lang,
            "aliases": cfg.get("projects", {}), "exclude": cfg.get("onthisday_exclude", [])}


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
    return dt.datetime.fromisoformat(fixed) if fixed else dt.datetime.now().astimezone()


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


class Book:
    def __init__(self, cfg, diary, project, new=False):
        self.cfg, self.lang, self.L = cfg, cfg["lang"], LABELS[cfg["lang"]]
        root = cfg["root"]
        if diary:
            self.kind, self.title, self.file = "diary", self.L["diary"], root / "diary.md"
            self.header = f"# {self.L['diary']}"
        else:
            self.title, self.file = resolve_project(root, project, cfg["aliases"], new)
            self.kind = "project"
            self.header = f"# {self.L['project']}: {self.title}"

    def text(self):
        return self.file.read_text(encoding="utf-8") if self.file.exists() else ""

    def write(self, text):
        tmp = self.file.with_name(self.file.name + ".tmp")
        if self.file.exists():
            self.file.with_name(self.file.name + "~").write_text(self.text(), encoding="utf-8", newline="\n")
        tmp.write_text(text, encoding="utf-8", newline="\n")
        os.replace(tmp, self.file)


def open_book(args, create):
    cfg = load_config()
    check_root(cfg["root"], create=False)
    book = Book(cfg, args.diary, args.project, getattr(args, "new", False))
    if create:
        check_root(cfg["root"], create=True)
    return book


# ---------- parsing ----------

def parse(text):
    """Entries in file order: dict(id, day, time, kind, label, mood, title, start, end, body)."""
    out, day, seen = [], None, {}
    lines = text.splitlines(keepends=True)
    pos, cur = 0, None

    def close(end):
        if cur:
            cur["end"] = end
            cur["body"] = text[cur["body_start"]:end].strip("\n")
            out.append(cur)

    for line in lines:
        s = line.rstrip("\n")
        if s.startswith("## ") and not s.startswith("### "):
            close(pos)
            cur = None
            m = re.match(r"## (\d{4}-\d{2}-\d{2})", s)
            day = m.group(1) if m else day
        elif s.startswith("### "):
            close(pos)
            m = re.match(r"### (\d{2}:\d{2}) · (.*)$", s)
            cur = None
            if m and day:
                parts = m.group(2).split(" · ")
                label, mood, title = parts[0], None, ""
                rest = parts[1:]
                if rest:
                    mm = re.fullmatch(r"(\S+) (\d{1,2})/10", rest[0])
                    if mm and mm.group(1) in MOOD_WORDS:
                        mood, rest = int(mm.group(2)), rest[1:]
                title = " · ".join(rest)
                key = f"{day} {m.group(1)}"
                seen[key] = seen.get(key, 0) + 1
                eid = key if seen[key] == 1 else f"{key} #{seen[key]}"
                cur = {"id": eid, "day": day, "time": m.group(1), "label": label,
                       "kind": LABEL_TO_KIND.get(label, "entry"), "mood": mood, "title": title,
                       "start": pos, "body_start": pos + len(line)}
        pos += len(line)
    close(pos)
    return out


def words_of(body):
    """The user's own words: the quoted lines, without metadata lines."""
    return "\n".join(l[2:] if l.startswith("> ") else "" for l in body.splitlines() if l.startswith(">")).strip()


def heading(L, time, kind, mood, title):
    h = f"### {time} · {L[kind]}"
    if mood is not None:
        h += f" · {L['mood']} {mood}/10"
    if title:
        h += f" · {title}"
    return h


def quote(text):
    return "\n".join(("> " + line).rstrip() for line in text.split("\n"))


def read_text(text, path):
    if path:
        text = Path(path).read_bytes().decode("utf-8-sig")
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n").strip("\n")
    if not text.strip():
        raise JotError("nothing to write: the text is empty")
    return text


def check_mood(m):
    if m is not None and not 1 <= m <= 10:
        raise JotError("mood must be a whole number from 1 to 10")


def check_title(t):
    if t is not None and ("\n" in t or not t.strip()):
        raise JotError("a title is one non-empty line")
    return t.strip() if t else ""


def append_entry(book, kind, mood, title, text):
    check_mood(mood)
    title = check_title(title)
    t = now()
    day = t.strftime("%Y-%m-%d")
    old = book.text()
    days = re.findall(r"^## (\d{4}-\d{2}-\d{2})", old, re.M)
    parts = []
    if old and not old.endswith("\n"):
        parts.append("\n")
    if not old:
        parts.append(book.header + "\n")
    if not days or days[-1] != day:
        parts.append(f"\n## {day} · {book.L['days'][t.weekday()]}\n")
    block = f"\n{heading(book.L, t.strftime('%H:%M'), kind, mood, title)}\n\n{quote(text)}\n"
    parts.append(block)
    with book.file.open("a", encoding="utf-8", newline="\n") as h:
        h.write("".join(parts))
    eid = parse(book.text())[-1]["id"]
    print(f"Saved to {book.title} ({book.file}), ID {eid}")
    print(block.strip("\n"))
    return eid


def kinds_arg(s):
    if not s:
        return None
    ks = [k.strip() for k in s.split(",") if k.strip()]
    bad = [k for k in ks if k not in KINDS]
    if bad:
        raise JotError(f"unknown kind {bad}, use {KINDS}")
    return set(ks)


def print_entries(book, items, intro):
    print(intro)
    shown = None
    for e in items:
        if e["day"] != shown:
            print(f"\n## {e['day']}")
            shown = e["day"]
        print(f"\n[ID {e['id']}]")
        print(book.text()[e["start"]:e["end"]].strip("\n"))


# ---------- commands ----------

def cmd_add(args):
    book = open_book(args, create=True)
    append_entry(book, args.kind, args.mood, args.title, read_text(args.text, args.text_file))


def cmd_amend(args):
    book = open_book(args, create=False)
    if args.mood is None and args.append_text is None and args.append_file is None:
        raise JotError("nothing to change: give --mood, --append-text or --append-file")
    check_mood(args.mood)
    text = book.text()
    items = parse(text)
    if not items:
        raise JotError(f"{book.title} has no entry to change", 6)
    last = items[-1]
    if args.expect and args.expect != last["id"]:
        raise JotError(f"the last entry in {book.title} is {last['id']}, not {args.expect}. Nothing was changed.", 6)
    head_end = text.index("\n", last["start"]) if "\n" in text[last["start"]:] else len(text)
    mood = args.mood if args.mood is not None else last["mood"]
    new_head = heading(book.L, last["time"], last["kind"], mood, last["title"]) if last["label"] in LABEL_TO_KIND else text[last["start"]:head_end]
    body = text[head_end:last["end"]].rstrip("\n")
    if args.append_text is not None or args.append_file is not None:
        extra = read_text(args.append_text, args.append_file)
        body += f"\n\n*{book.L['added']} {now().strftime('%H:%M')}*\n\n{quote(extra)}"
    rest = text[last["end"]:]
    book.write(text[:last["start"]] + new_head + body + "\n" + (("\n" + rest.lstrip("\n")) if rest.strip() else ""))
    e = parse(book.text())[-1]
    print(f"Changed {e['id']} in {book.title} ({book.file})")
    print(book.text()[e["start"]:e["end"]].strip("\n"))


def cmd_show(args):
    book = open_book(args, create=False)
    if not book.file.exists():
        print(f"No entries yet in {book.title} ({book.file}).")
        return
    items = parse(book.text())
    if args.id:
        items = [e for e in items if e["id"] == args.id]
        if not items:
            raise JotError(f"no entry {args.id} in {book.title}", 6)
    ks = kinds_arg(args.kind)
    if ks:
        items = [e for e in items if e["kind"] in ks]
    items = items[-args.last:]
    print_entries(book, items, f"{book.title}: {len(items)} entries from {book.file}")


def date_arg(s):
    if not s:
        return None
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        raise JotError("dates look like 2026-03-02")
    return s


def cmd_search(args):
    book = open_book(args, create=False)
    items = parse(book.text())
    terms = [fold(w) for w in args.query.split() if w.strip()]
    if not terms:
        raise JotError("empty query")
    ks, after, before = kinds_arg(args.kind), date_arg(args.after), date_arg(args.before)
    hits = []
    for e in items:
        hay = fold(e["title"] + " " + e["body"])
        if all(t in hay for t in terms) and (not ks or e["kind"] in ks) \
                and (not after or e["day"] >= after) and (not before or e["day"] <= before):
            hits.append(e)
    hits = hits[-args.last:]
    print_entries(book, hits, f"{book.title}: {len(hits)} matches for '{args.query}'")


def cmd_link(args):
    book = open_book(args, create=False)
    text = book.text()
    items = {e["id"]: e for e in parse(text)}
    for i in (args.from_id, args.to_id):
        if i not in items:
            raise JotError(f"no entry {i} in {book.title}. Links stay inside one book.", 6)
    if args.from_id == args.to_id:
        raise JotError("an entry cannot follow itself")
    order = list(items)
    a, b = sorted((args.from_id, args.to_id), key=order.index)
    notes = {a: f"*→ {book.L['continued']}: {b}*", b: f"*← {book.L['follows']}: {a}*"}
    if notes[a] in items[a]["body"]:
        print(f"Already linked: {a} → {b}")
        return
    for eid in sorted(notes, key=lambda i: items[i]["start"], reverse=True):
        e = items[eid]
        end = e["start"] + len(text[e["start"]:e["end"]].rstrip("\n"))
        text = text[:end] + "\n\n" + notes[eid] + text[end:]
    book.write(text)
    print(f"Linked in {book.title}: {a} → {b}")


def cmd_onthisday(args):
    book = open_book(args, create=False)
    items = parse(book.text())
    years = sorted({int(y) for y in (args.years or "1").split(",") if y.strip()})
    if not years or any(y < 1 for y in years):
        raise JotError("years are whole numbers from 1 up, for example 1 or 1,2")
    excl = [fold(w) for w in [*book.cfg["exclude"], *(args.exclude or "").split(",")] if w.strip()]
    today = now().date()
    shown, skipped = [], 0
    for y in years:
        try:
            day = today.replace(year=today.year - y).isoformat()
        except ValueError:
            day = today.replace(year=today.year - y, day=28).isoformat()
        for e in items:
            if e["day"] == day:
                if any(w in fold(e["title"] + " " + e["body"]) for w in excl):
                    skipped += 1
                else:
                    shown.append(e)
    print_entries(book, shown, f"{book.title}: {len(shown)} entries from {', '.join(f'{y} year(s) ago' for y in years)}"
                  + (f", {skipped} left out by your exclusions" if skipped else ""))


def mood_color(m):
    stops = [(1, (111, 134, 201)), (5.5, (226, 221, 210)), (10, (215, 154, 43))]
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if m <= b:
            t = (m - a) / (b - a)
            return "#%02x%02x%02x" % tuple(round(x + (y - x) * t) for x, y in zip(ca, cb))
    return "#d79a2b"


def slot(time):
    h = int(time[:2])
    return "morning" if 5 <= h < 11 else "midday" if 11 <= h < 17 else "evening"


VIEW_CSS = """
:root { color-scheme: light dark; --bg: #faf8f4; --fg: #26231f; --muted: #8a847b; --line: #e6e1d8; --empty: transparent; }
@media (prefers-color-scheme: dark) { :root { --bg: #1b1a18; --fg: #ece8e1; --muted: #8f897f; --line: #34312c; } }
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--fg); font: 17px/1.6 Georgia, "Iowan Old Style", serif; }
main { max-width: 44rem; margin: 0 auto; padding: 3rem 1.25rem 5rem; }
h1 { font: 600 1rem/1.2 system-ui, sans-serif; letter-spacing: .14em; text-transform: uppercase; color: var(--muted); margin: 0 0 2.5rem; }
.months { display: grid; gap: 1.6rem; margin-bottom: 3.5rem; }
.month h2 { font: 600 .8rem/1 system-ui, sans-serif; letter-spacing: .1em; text-transform: uppercase; color: var(--muted); margin: 0 0 .6rem; }
.grid { display: flex; flex-wrap: wrap; gap: 3px; }
.day { display: grid; grid-template-rows: repeat(3, 9px) auto; gap: 2px; width: 13px; }
.cell { border: 1px solid var(--line); border-radius: 2px; background: var(--empty); }
.num { font: .55rem/1 system-ui, sans-serif; color: var(--muted); text-align: center; }
.legend { display: flex; align-items: center; gap: .5rem; flex-wrap: wrap; font: .75rem/1.3 system-ui, sans-serif; color: var(--muted); }
.ramp { width: 9rem; height: .55rem; border-radius: 2px; background: linear-gradient(90deg, #6f86c9, #e2ddd2, #d79a2b); }
.legend .cell { display: inline-block; width: 13px; height: 9px; }
section.date { margin-top: 3rem; }
section.date > h2 { font: 400 2.1rem/1.15 Georgia, serif; margin: 0 0 .2rem; }
.weekday { font: .8rem/1 system-ui, sans-serif; letter-spacing: .08em; text-transform: uppercase; color: var(--muted); margin-bottom: 1.2rem; }
article { display: grid; grid-template-columns: 3.6rem 1fr; gap: .8rem; padding: .9rem 0; border-top: 1px solid var(--line); }
time { font: .8rem/2 system-ui, sans-serif; color: var(--muted); }
.meta { font: .75rem/1.5 system-ui, sans-serif; color: var(--muted); letter-spacing: .03em; }
.dot { display: inline-block; width: .6rem; height: .6rem; border-radius: 50%; margin-right: .35rem; vertical-align: .02em; }
.title { font-weight: 600; margin: .1rem 0 .2rem; }
.words p { margin: .25rem 0; white-space: pre-wrap; }
.note { font: italic .85rem/1.5 Georgia, serif; color: var(--muted); margin: .35rem 0 0; }
"""


def render_view(book):
    L = book.L
    items = parse(book.text())
    esc = html.escape
    months = {}
    for e in items:
        if e["mood"] is not None:
            months.setdefault(e["day"][:7], {}).setdefault((e["day"], slot(e["time"])), []).append(e["mood"])
    for e in items:
        months.setdefault(e["day"][:7], {})
    out = [f"<!doctype html><html lang=\"{book.lang}\"><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width, initial-scale=1\">",
           f"<title>{esc(book.title)}</title><style>{VIEW_CSS}</style><main><h1>{esc(book.title)} · {len(items)} {L['entries']}</h1>"]
    if months:
        out.append('<div class="months">')
        for ym in sorted(months, reverse=True):
            y, m = int(ym[:4]), int(ym[5:])
            n = ((dt.date(y + m // 12, m % 12 + 1, 1)) - dt.date(y, m, 1)).days
            cells = []
            for d in range(1, n + 1):
                key = f"{ym}-{d:02d}"
                col = []
                for s in ("morning", "midday", "evening"):
                    v = months[ym].get((key, s))
                    if v:
                        avg = sum(v) / len(v)
                        col.append(f'<span class="cell" style="background:{mood_color(avg)};border-color:transparent" title="{key} · {L[s]} · {L["mood"]} {avg:.0f}/10"></span>')
                    else:
                        col.append(f'<span class="cell" title="{key} · {L[s]}"></span>')
                cells.append(f'<span class="day">{"".join(col)}<span class="num">{d}</span></span>')
            out.append(f'<div class="month"><h2>{L["months"][m - 1]} {y}</h2><div class="grid">{"".join(cells)}</div></div>')
        out.append(f'<div class="legend"><span>{L["morning"]} / {L["midday"]} / {L["evening"]}</span><span>{L["mood"]} 1</span>'
                   f'<span class="ramp"></span><span>10</span><span class="cell"></span><span>{L["no_mood"]}</span></div></div>')
    days = {}
    for e in items:
        days.setdefault(e["day"], []).append(e)
    for day in sorted(days, reverse=True):
        d = dt.date.fromisoformat(day)
        out.append(f'<section class="date"><h2>{d.day}. {L["months"][d.month - 1]} {d.year}</h2>'
                   f'<div class="weekday">{L["days"][d.weekday()]}</div>')
        for e in days[day]:
            dot = f'<span class="dot" style="background:{mood_color(e["mood"])}"></span>' if e["mood"] is not None else ""
            meta = esc(e["label"]) + (f' · {L["mood"]} {e["mood"]}/10' if e["mood"] is not None else "")
            paras, notes, buf = [], [], []
            for line in e["body"].splitlines():
                if line.startswith(">"):
                    buf.append(line[2:] if line.startswith("> ") else "")
                else:
                    if buf:
                        paras.append("\n".join(buf).strip("\n"))
                        buf = []
                    if line.strip():
                        notes.append(len(paras))
                        paras.append(("note", line.strip().strip("*")))
            if buf:
                paras.append("\n".join(buf).strip("\n"))
            body = "".join(f'<p class="note">{esc(p[1])}</p>' if isinstance(p, tuple) else
                           "".join(f"<p>{esc(x)}</p>" for x in re.split(r"\n\s*\n", p) if x.strip()) for p in paras)
            title = f'<div class="title">{esc(e["title"])}</div>' if e["title"] else ""
            out.append(f'<article id="e-{esc(e["id"].replace(" ", "-").replace("#", ""))}"><time>{e["time"]}</time><div>'
                       f'<div class="meta">{dot}{meta}</div>{title}<div class="words">{body}</div></div></article>')
        out.append("</section>")
    out.append("</main></html>\n")
    return "".join(out)


def cmd_view(args):
    book = open_book(args, create=False)
    if not book.file.exists():
        raise JotError(f"{book.title} has no entries yet", 6)
    out = Path(args.out) if args.out else book.cfg["root"] / "views" / (("diary" if book.kind == "diary" else "project-" + slug(book.title)) + ".html")
    if inside_git(out.resolve().parent):
        raise JotError(f"refusing: {out} is inside a git working tree", 3)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render_view(book), encoding="utf-8", newline="\n")
    print(f"View of {book.title}: {out.resolve()}")


def draft_file(cfg):
    return cfg["root"] / "drafts" / "current.json"


def cmd_draft(args):
    cfg = load_config()
    check_root(cfg["root"], create=False)
    f = draft_file(cfg)
    d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else None
    if args.action == "start":
        if d:
            raise JotError(f"a dictation for {d['title']} is already open since {d['started']} with {len(d['parts'])} part(s). Save or discard it first.", 7)
        if not args.diary and not args.project:
            raise JotError("start needs --diary or --project NAME")
        book = Book(cfg, args.diary, args.project, args.new)
        check_root(cfg["root"], create=True)
        f.parent.mkdir(parents=True, exist_ok=True)
        d = {"diary": bool(args.diary), "project": None if args.diary else book.title, "new": bool(args.new),
             "title": book.title, "started": now().strftime("%Y-%m-%d %H:%M"), "parts": []}
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Dictation open for {book.title}. Nothing is saved until you save it.")
        return
    if not d:
        raise JotError("no dictation is open", 7)
    if args.action == "add":
        d["parts"].append(read_text(args.text, args.text_file))
        f.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"Dictation for {d['title']}: {len(d['parts'])} part(s), not saved yet.")
    elif args.action == "status":
        print(f"Dictation for {d['title']} since {d['started']}: {len(d['parts'])} part(s), not saved yet.")
    elif args.action == "discard":
        f.unlink()
        print(f"Dictation for {d['title']} discarded. Nothing was saved.")
    elif args.action == "save":
        if not d["parts"]:
            raise JotError("the dictation is empty. Add text or discard it.", 7)
        book = Book(cfg, d["diary"], d["project"], d["new"])
        f.unlink()
        append_entry(book, args.kind, args.mood, args.title, "\n\n".join(d["parts"]))


def cmd_list(args):
    cfg = load_config()
    check_root(cfg["root"], create=False)
    print(f"Diary: {'exists' if (cfg['root'] / 'diary.md').exists() else 'not started'}")
    names = list(projects(cfg["root"]))
    print("Projects: " + (", ".join(names) if names else "none yet"))
    f = draft_file(cfg)
    if f.exists():
        d = json.loads(f.read_text(encoding="utf-8"))
        print(f"Open dictation: {d['title']}, {len(d['parts'])} part(s)")


def cmd_where(args):
    cfg = load_config()
    print(f"Config: {cfg['path']} ({'found' if cfg['path'].is_file() else 'not found, defaults in use'})")
    print(f"Data folder: {cfg['root']}")
    print(f"Labels: {cfg['lang']}")
    repo = inside_git(cfg["root"])
    print("Git check: " + (f"FAIL, inside {repo}" if repo else "ok, outside any git working tree"))


def main(argv=None):
    for s in (sys.stdout, sys.stderr):
        try:
            s.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    p = argparse.ArgumentParser(prog="jot", description="Separate Markdown diary and project logs.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def target(sp, required=True):
        g = sp.add_mutually_exclusive_group(required=required)
        g.add_argument("--diary", action="store_true", help="the private diary")
        g.add_argument("--project", help="one project log, by name or alias")

    def text_args(sp, required=True, prefix=""):
        t = sp.add_mutually_exclusive_group(required=required)
        t.add_argument(f"--{prefix}text")
        t.add_argument(f"--{prefix}file" if prefix else "--text-file")

    a = sub.add_parser("add")
    target(a)
    a.add_argument("--kind", choices=KINDS, default="entry")
    a.add_argument("--mood", type=int)
    a.add_argument("--title")
    text_args(a)
    a.add_argument("--new", action="store_true")
    a.set_defaults(fn=cmd_add)

    m = sub.add_parser("amend")
    target(m)
    m.add_argument("--mood", type=int)
    t = m.add_mutually_exclusive_group()
    t.add_argument("--append-text")
    t.add_argument("--append-file")
    m.add_argument("--expect")
    m.set_defaults(fn=cmd_amend)

    s = sub.add_parser("show")
    target(s)
    s.add_argument("--last", type=int, default=5)
    s.add_argument("--kind")
    s.add_argument("--id")
    s.set_defaults(fn=cmd_show)

    q = sub.add_parser("search")
    target(q)
    q.add_argument("--query", required=True)
    q.add_argument("--kind")
    q.add_argument("--after")
    q.add_argument("--before")
    q.add_argument("--last", type=int, default=20)
    q.set_defaults(fn=cmd_search)

    k = sub.add_parser("link")
    target(k)
    k.add_argument("--from", dest="from_id", required=True)
    k.add_argument("--to", dest="to_id", required=True)
    k.set_defaults(fn=cmd_link)

    o = sub.add_parser("onthisday")
    target(o)
    o.add_argument("--years")
    o.add_argument("--exclude")
    o.set_defaults(fn=cmd_onthisday)

    v = sub.add_parser("view")
    target(v)
    v.add_argument("--out")
    v.set_defaults(fn=cmd_view)

    d = sub.add_parser("draft")
    d.add_argument("action", choices=["start", "add", "status", "save", "discard"])
    target(d, required=False)
    d.add_argument("--new", action="store_true")
    text_args(d, required=False)
    d.add_argument("--kind", choices=KINDS, default="entry")
    d.add_argument("--mood", type=int)
    d.add_argument("--title")
    d.set_defaults(fn=cmd_draft)

    sub.add_parser("list").set_defaults(fn=cmd_list)
    sub.add_parser("where").set_defaults(fn=cmd_where)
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
