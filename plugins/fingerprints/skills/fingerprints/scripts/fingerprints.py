"""Check a folder before you share it: a skill folder or any other folder.

Usage: python -I scripts/fingerprints.py <folder> [<folder> ...]
           [--words FILE] [--no-dashes] [--english]

Exit code 0 = no problems, 1 = problems found, 2 = wrong usage.
"Hint" lines are for a human and never fail the check.

Without a SKILL.md the folder is scanned as a plain folder: only private words, paths,
emails, keys, links and dashes are checked. With one, the frontmatter rules below apply too.
Frontmatter rules follow the Agent Skills specification: name required, max 64
characters, lowercase letters, digits and single hyphens, equal to the folder
name; description required, max 1024 characters; optional fields license,
compatibility (max 500), metadata, allowed-tools. The frontmatter reader handles
simple "key: value" lines only. It is not a full YAML parser, but it does flag an
unquoted value that contains ": " or " #", because strict YAML parsers reject those.

Symlinks are not followed (reported as hints). The folders .git, node_modules and
__pycache__ are skipped (reported as hints). Found emails, keys and tokens
are printed masked (first and last 4 characters; below 20 characters only the
length), never in full. Links are printed without query string and credentials.
Private words are reported per line.

Options:
  --words FILE   One private word or file name per line (names, projects, internal
                 documents). A hit in a file's text or path is a problem. Lines
                 starting with # are ignored.
  --no-dashes    Report em and en dashes as problems.
  --english      Hint when a file looks partly German.
"""

import os
import re
import sys
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

SPEC_FIELDS = {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
SKIP_DIRS = {".git", "node_modules", "__pycache__"}

# Terms tied to one tool. Built from parts so this file does not flag itself.
TOOL_ONLY = [
    "AskUser" + "Question", "Task" + "Create", "Todo" + "Write", "mcp" + "__",
    "Skill" + " tool", "Send" + "Message", "disable-model-" + "invocation",
    "user-" + "invocable", "$ARG" + "UMENTS", "CLAUDE" + "_",
]
GERMAN_HINTS = [" " + w + " " for w in ("un" + "d", "de" + "r", "di" + "e", "da" + "s", "nich" + "t", "is" + "t", "mi" + "t", "fü" + "r")]
DASHES = "[" + chr(0x2013) + chr(0x2014) + "]"
HOME = r"(/Us" + r"ers/|/ho" + r"me/|~[\\/]\." + r"(claude|codex|agents|gemini))"

PATTERNS = {
    "absolute Windows path": re.compile(r"\b[A-Za-z]:[\\/]"),
    "home path": re.compile(HOME),
    "email address": re.compile(r"[\w.+-]+@[A-Za-z][\w-]*(\.[\w-]+)*\.[A-Za-z]{2,}"),
    "key or token": re.compile(
        r"((?<![A-Za-z0-9])sk-(?:proj-|ant-)?[A-Za-z0-9_-]{16,}"
        r"|gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}"
        r"|AKIA[0-9A-Z]{16}|xox[bapr]-[A-Za-z0-9-]{10,}"
        r"|AIza[0-9A-Za-z_-]{35}|-----BEGIN [A-Z ]*PRIVATE KEY-----)"
    ),
    "long secret-like string": re.compile(r"\b(?=[A-Za-z0-9+/_-]*[A-Z])(?=[A-Za-z0-9+/_-]*[a-z])(?=[A-Za-z0-9+/_-]*\d)[A-Za-z0-9+/_-]{40,}\b"),
}
MASKED = {"email address", "key or token", "long secret-like string"}
NAME_RE = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")


def mask(value):
    """Show only the first and last 4 characters of a found secret (length only below 20)."""
    if len(value) < 20:
        return f"[REDACTED] ({len(value)} characters)"
    return f"{value[:4]}...{value[-4:]} ({len(value)} characters)"


def word_pattern(word):
    return re.compile(r"(?<![^\W_])" + re.escape(word) + r"(?![^\W_])", re.IGNORECASE)


def show_link(raw):
    """Keep the origin only. Even short paths can carry access tokens."""
    url = raw.rstrip(".,;:!?*]")
    try:
        parts = urlsplit(url)
        _ = parts.port
    except ValueError:
        return "(invalid link omitted)"
    netloc, notes = parts.netloc, ""
    if "@" in netloc:
        netloc = netloc.rpartition("@")[2]
        notes += " (credentials omitted)"
    if not netloc or "\\" in netloc or "%" in netloc or any(PATTERNS[k].search(netloc) for k in MASKED):
        return "(host omitted)"
    if parts.path not in ("", "/"):
        notes += " (path omitted)"
    if parts.fragment:
        notes += " (fragment omitted)"
    if parts.query:
        notes += " (query omitted)"
    return urlunsplit((parts.scheme, netloc, "/" if parts.path == "/" else "", "", "")) + notes


def parse_frontmatter(text):
    lines = text.splitlines()
    if not lines or lines[0].rstrip() != "---":
        return None
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), None)
    if end is None:
        return None
    fields, current = {}, None
    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if m and not line.startswith(" "):
            current = m.group(1)
            fields[current] = m.group(2).strip().strip('"').strip("'")
        elif current:
            fields[current] += " " + line.strip()
    return fields


def unquoted_yaml_risks(text):
    """Top-level frontmatter values that start unquoted and contain ': ' or ' #'.
    Strict YAML parsers (the reference validator skills-ref, drskill) reject
    these. Block scalars (| and >) and quoted values are fine."""
    lines = text.splitlines()
    if not lines or lines[0].rstrip() != "---":
        return []
    end = next((i for i in range(1, len(lines)) if lines[i].rstrip() == "---"), None)
    if end is None:
        return []
    found = []
    for line in lines[1:end]:
        m = re.match(r"^([A-Za-z0-9_-]+):[ \t]+(\S.*)$", line)
        if not m or line.startswith(" "):
            continue
        value = m.group(2).strip()
        if value[0] in "\"'|>[{&*!":
            continue
        for marker in (": ", " #"):
            if marker in value:
                found.append((m.group(1), marker))
                break
    return found


def list_files(folder, hints):
    """All regular files below folder; symlinks and SKIP_DIRS are reported, not followed."""
    files = []
    for root, dirs, names in os.walk(folder, followlinks=False):
        root = Path(root)
        kept = []
        for d in sorted(dirs):
            rel = (root / d).relative_to(folder)
            if d in SKIP_DIRS:
                hints.append(f"{rel}: folder skipped, do not package it")
            elif (root / d).is_symlink():
                hints.append(f"{rel}: symlink not followed, check its target by hand")
            else:
                kept.append(d)
        dirs[:] = kept
        for n in sorted(names):
            p = root / n
            if p.is_symlink():
                hints.append(f"{p.relative_to(folder)}: symlink not followed, check its target by hand")
            elif p.is_file():
                files.append(p)
    return files


def check(folder, words, no_dashes, english):
    problems, hints = [], []
    if Path(folder).is_symlink():
        hints.append(f"{folder}: the folder itself is a symlink, check its target by hand")
    folder = Path(folder).resolve()
    skill = folder / "SKILL.md"
    is_skill = skill.is_symlink() or skill.exists()
    text, desc = "", ""
    if not is_skill:
        hints.append("no SKILL.md: scanned as a plain folder, skill header and tool-specific terms not checked")
    else:
        if skill.is_symlink() or not skill.is_file():
            return [f"no regular SKILL.md in {folder} (missing or a symlink)"], hints
        try:
            text = skill.read_text(encoding="utf-8-sig")
        except (UnicodeDecodeError, OSError) as e:
            return [f"SKILL.md cannot be read as UTF-8 text ({type(e).__name__})"], hints
        fields = parse_frontmatter(text)
        if fields is None:
            problems.append("SKILL.md has no frontmatter between --- lines")
            fields = {}
        name, desc = fields.get("name", ""), fields.get("description", "")
        if not name:
            problems.append("frontmatter: name missing")
        else:
            if len(name) > 64:
                problems.append(f"frontmatter: name longer than 64 characters ({len(name)})")
            if not NAME_RE.match(name):
                problems.append(f"frontmatter: name '{name}' is not lowercase letters, digits and single hyphens")
            if name != folder.name:
                problems.append(f"frontmatter: name '{name}' differs from folder name '{folder.name}'")
        if not desc:
            problems.append("frontmatter: description missing or empty")
        elif len(desc) > 1024:
            problems.append(f"frontmatter: description longer than 1024 characters ({len(desc)})")
        for key, raw in unquoted_yaml_risks(text):
            problems.append(f"frontmatter: '{key}' is an unquoted value containing '{raw}', which strict YAML parsers reject (put the value in double quotes)")
        if len(fields.get("compatibility", "")) > 500:
            problems.append("frontmatter: compatibility longer than 500 characters")
        for key in fields:
            if key not in SPEC_FIELDS:
                problems.append(f"frontmatter: field '{key}' is not in the Agent Skills spec (tool-specific or a typo)")

    word_patterns = [(w, word_pattern(w)) for w in words]
    files = list_files(folder, hints)
    for path in files:
        rel = path.relative_to(folder)
        for word, pat in word_patterns:
            if pat.search(rel.as_posix()):
                problems.append(f"{rel}: private word '{word}' in the file path")
        try:
            content = path.read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            hints.append(f"{rel}: not UTF-8 text ({path.stat().st_size} bytes), check by hand")
            continue
        except OSError as e:
            problems.append(f"{rel}: cannot be read ({type(e).__name__}), not checked")
            continue
        lower = content.lower()
        for word, pat in word_patterns:
            for m in pat.finditer(content):
                line = content.count("\n", 0, m.start()) + 1
                problems.append(f"{rel}:{line}: private word '{word}'")
        for label, pattern in PATTERNS.items():
            for m in pattern.finditer(content):
                line = content.count("\n", 0, m.start()) + 1
                shown = mask(m.group(0)) if label in MASKED else m.group(0)
                problems.append(f"{rel}:{line}: {label}: '{shown}'")
        if no_dashes:
            for m in re.finditer(DASHES, content):
                line = content.count("\n", 0, m.start()) + 1
                problems.append(f"{rel}:{line}: em or en dash")
        for word in (TOOL_ONLY if is_skill else []):
            if word in content:
                problems.append(f"{rel}: '{word}' is a tool-specific term, check that it works in every tool the skill targets")
        if english:
            german = [w.strip() for w in GERMAN_HINTS if w in lower]
            if len(german) >= 2:
                hints.append(f"{rel}: looks partly German ({', '.join(german)})")
        for m in re.finditer(r"https?://[^\s)>\"'`]+", content):
            try:
                hints.append(f"{rel}: link to check by hand: {show_link(m.group(0))}")
            except ValueError:
                line = content.count("\n", 0, m.start()) + 1
                hints.append(f"{rel}:{line}: link to check by hand: (unreadable link, check line by hand)")
    if is_skill:
        hints.append(f"{len(files)} file(s), SKILL.md {len(text)} characters, description {len(desc)} characters")
    else:
        hints.append(f"{len(files)} file(s)")
    return problems, hints


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    folders, words, no_dashes, english = [], [], False, False
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--words" and i + 1 < len(argv):
            try:
                lines = Path(argv[i + 1]).read_text(encoding="utf-8-sig").splitlines()
            except (OSError, UnicodeDecodeError) as e:
                print(f"cannot read the --words file '{argv[i + 1]}' ({type(e).__name__})")
                return 2
            words += [w.strip() for w in lines if w.strip() and not w.startswith("#")]
            i += 1
        elif arg == "--no-dashes":
            no_dashes = True
        elif arg == "--english":
            english = True
        elif arg.startswith("--"):
            print(__doc__)
            return 2
        else:
            folders.append(arg)
        i += 1
    if not folders:
        print(__doc__)
        return 2
    failed = False
    for folder in folders:
        problems, hints = check(folder, words, no_dashes, english)
        print(f"== {folder}")
        for p in problems:
            print(f"PROBLEM {p}")
        for h in hints:
            print(f"hint    {h}")
        print("OK" if not problems else f"FAILED ({len(problems)} problem(s))")
        failed = failed or bool(problems)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
