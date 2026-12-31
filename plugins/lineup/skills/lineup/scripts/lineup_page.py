#!/usr/bin/env python3
"""Check a set of variants and build one numbered comparison page.

Usage: python lineup_page.py <variants.json> [-o compare.html]

The manifest is a JSON file next to the variant files:

{
  "title": "Bike or train?",
  "brief": "A phone screen that helps decide how to get to work today.",
  "fixed": ["14 degrees", "Rain from 15:00"],
  "compare": ["layout"],
  "viewport": {"width": 390, "height": 720},
  "variants": [
    {"name": "Verdict first",
     "difference": "Answers in one word and keeps the data behind it.",
     "file": "v1.html"},
    {"name": "Day timeline", "difference": "...", "file": "v2.html"}
  ],
  "accepted_similar": [{"pair": [1, 3], "reason": "why this pair may look alike"}]
}

A variant has either "file" (.html, an image, or any text file) or "text".
Variants are numbered in the order they are listed.

"fixed"   text that every variant must contain. It is left out of the wording
          comparison, because it is supposed to be the same everywhere.
"compare" what has to differ: "layout" (HTML), "text" (wording) or both.
          Default: layout for HTML, text for text, pixels for images.

Exit code 0: page written. 1: problems found, no page written. 2: bad input.

The similarity check measures the surface only (shared wording, the skeleton
of an HTML page, a small hash of an image). It catches recolored or reworded
copies. It cannot tell whether two different looking variants carry the same
idea.
"""

import argparse
import base64
import difflib
import html
import json
import re
import sys
from html.parser import HTMLParser
from pathlib import Path

GENERATOR = "lineup_page"
IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg",
               ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}
HTML_TYPES = {".html", ".htm"}

# A pair is a near copy when it reaches these values. Chosen on small examples,
# see the printed table to judge a borderline pair.
SHORT_WORDS = 40          # below this many words, compare letters and word sets
SHORT_LETTERS = 0.72      # difflib ratio of the letters
SHORT_WORDSET = 0.60      # shared words / all words
LONG_PHRASES = 0.40       # shared three word phrases / phrases of the shorter one
SAME_SENTENCE = 0.90       # difflib ratio of the words of two difference sentences
SKELETON = 0.85           # HTML tag sequence
LAYOUT_CSS = 0.60         # layout declarations in CSS
SAME_CSS = 0.95           # with layout CSS this alike (3+ declarations) ...
SKELETON_SAME_CSS = 0.70  # ... a less alike tag sequence already counts
IMAGE_BITS = 8            # differing bits out of 64

LAYOUT_PROPS = {"display", "flex", "flex-direction", "flex-wrap", "flex-flow", "grid",
                "grid-template", "grid-template-columns", "grid-template-rows",
                "grid-template-areas", "grid-auto-flow", "grid-column", "grid-row",
                "position", "float", "columns", "column-count", "writing-mode",
                "text-align", "justify-content", "align-items", "order"}


class BadInput(Exception):
    pass


class Page(HTMLParser):
    """Collects visible text, the tag sequence and the layout CSS of a page."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.tags, self.text, self.css = [], [], []
        self._skip = 0
        self._style = False

    def handle_starttag(self, tag, attrs):
        if tag == "style":
            self._style = True
            return
        if tag in ("script", "template"):
            self._skip += 1
            return
        if tag in ("html", "head", "meta", "title", "link", "base", "body", "br"):
            return
        self.tags.append(tag)
        for key, value in attrs:
            if key == "style" and value:
                self.css.append("x{" + value + "}")
            if key in ("alt", "placeholder", "value") and value:
                self.text.append(value)

    def handle_endtag(self, tag):
        if tag == "style":
            self._style = False
        elif tag in ("script", "template") and self._skip:
            self._skip -= 1

    def handle_data(self, data):
        if self._style:
            self.css.append(data)
        elif not self._skip:
            self.text.append(data)

    def layout(self):
        found = set()
        source = re.sub(r"/\*.*?\*/", "", " ".join(self.css), flags=re.S)
        for block in re.findall(r"\{([^{}]*)\}", source):
            for declaration in block.split(";"):
                prop, _, value = declaration.partition(":")
                prop = prop.strip().lower()
                if prop in LAYOUT_PROPS and value.strip():
                    found.add(prop + ":" + re.sub(r"\s+", " ", value.strip().lower()))
        return found


def squash(text):
    return re.sub(r"\s+", " ", text).strip().lower()


def words_of(text, fixed):
    text = squash(text)
    for item in sorted(fixed, key=len, reverse=True):
        text = text.replace(squash(item), " ")
    return re.findall(r"\w+", text)


def text_likeness(a, b):
    """Return (near_copy, label) for two word lists."""
    if not a or not b:
        return False, "no own words"
    if min(len(a), len(b)) < SHORT_WORDS:
        letters = difflib.SequenceMatcher(None, " ".join(a), " ".join(b), autojunk=False).ratio()
        sa, sb = set(a), set(b)
        shared = len(sa & sb) / len(sa | sb)
        near = letters >= SHORT_LETTERS or shared >= SHORT_WORDSET
        return near, f"letters {letters:.0%}, words {shared:.0%}"
    pa = {tuple(a[i:i + 3]) for i in range(len(a) - 2)}
    pb = {tuple(b[i:i + 3]) for i in range(len(b) - 2)}
    shared = len(pa & pb) / min(len(pa), len(pb))
    return shared >= LONG_PHRASES, f"phrases {shared:.0%}"


def layout_likeness(a, b):
    skeleton = difflib.SequenceMatcher(None, a.tags, b.tags, autojunk=False).ratio()
    ca, cb = a.layout(), b.layout()
    css = len(ca & cb) / len(ca | cb) if (ca or cb) else 1.0
    near = skeleton >= SKELETON and css >= LAYOUT_CSS
    # Reordered or rewrapped copies of a small page: same layout rules, a few tags moved.
    near = near or (skeleton >= SKELETON_SAME_CSS and css >= SAME_CSS and len(ca | cb) >= 3)
    return near, f"skeleton {skeleton:.0%}, layout css {css:.0%}"


def image_hash(path):
    """64 bit difference hash, or None when it cannot be computed here."""
    try:
        from PIL import Image
        with Image.open(path) as image:
            small = image.convert("L").resize((9, 8))
            data = small.tobytes()
    except Exception:
        return None
    bits = 0
    for row in range(8):
        for col in range(8):
            bits = (bits << 1) | (data[row * 9 + col] > data[row * 9 + col + 1])
    return bits


def load(manifest_path):
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:
        raise BadInput(f"cannot read the manifest: {error}")
    if not isinstance(manifest, dict) or not isinstance(manifest.get("variants"), list):
        raise BadInput('the manifest needs a "variants" list')
    if len(manifest["variants"]) < 2:
        raise BadInput("a comparison needs at least 2 variants")
    base = manifest_path.parent
    variants = []
    for number, raw in enumerate(manifest["variants"], 1):
        if not isinstance(raw, dict):
            raise BadInput(f"variant {number} is not an object")
        item = {"n": number,
                "name": str(raw.get("name", "")).strip(),
                "difference": str(raw.get("difference", "")).strip()}
        if raw.get("file"):
            path = base / str(raw["file"])
            if not path.is_file():
                raise BadInput(f"variant {number}: file not found: {raw['file']}")
            item["path"] = path
            suffix = path.suffix.lower()
            if suffix in IMAGE_TYPES:
                item["kind"] = "image"
            else:
                item["kind"] = "html" if suffix in HTML_TYPES else "text"
                try:
                    item["source"] = path.read_text(encoding="utf-8-sig")
                except UnicodeDecodeError:
                    raise BadInput(f"variant {number}: {raw['file']} is neither UTF-8 text nor a known image")
        else:
            item["kind"] = "text"
            item["source"] = str(raw.get("text", ""))
        if item["kind"] != "image" and not item["source"].strip():
            raise BadInput(f"variant {number} is empty")
        if item["kind"] == "html":
            page = Page()
            page.feed(item["source"])
            page.close()
            item["page"] = page
            item["visible"] = " ".join(page.text)
        elif item["kind"] == "text":
            item["visible"] = item["source"]
        variants.append(item)
    return manifest, variants


def wanted(manifest, kind):
    chosen = manifest.get("compare")
    if isinstance(chosen, str):
        chosen = [chosen]
    if chosen:
        unknown = set(chosen) - {"layout", "text"}
        if unknown:
            raise BadInput(f'"compare" knows "layout" and "text", not {", ".join(sorted(unknown))}')
        return set(chosen) if kind == "html" else {"text"}
    return {"layout"} if kind == "html" else {"text"}


def check(manifest, variants):
    problems, notes, table = [], [], []
    fixed = [str(item) for item in manifest.get("fixed", []) if str(item).strip()]

    seen_names = {}
    for v in variants:
        if not v["name"]:
            problems.append(f"variant {v['n']}: no name")
        elif v["name"].lower() in seen_names:
            problems.append(f"variants {seen_names[v['name'].lower()]} and {v['n']}: same name")
        else:
            seen_names[v["name"].lower()] = v["n"]
        if not v["difference"]:
            problems.append(f"variant {v['n']}: no sentence that says what is different")
        elif len(v["difference"]) > 220:
            problems.append(f"variant {v['n']}: the difference is longer than one short sentence "
                            f"({len(v['difference'])} characters, at most 220)")
        if v["kind"] != "image":
            visible = squash(v["visible"])
            for item in fixed:
                if squash(item) not in visible:
                    problems.append(f'variant {v["n"]}: the fixed text "{item}" is missing')
    if fixed and any(v["kind"] == "image" for v in variants):
        notes.append("Fixed text was not checked inside images.")

    accepted = {}
    for entry in manifest.get("accepted_similar", []):
        try:
            pair = tuple(sorted(int(n) for n in entry["pair"]))
            reason = str(entry["reason"]).strip()
        except (KeyError, TypeError, ValueError):
            raise BadInput('"accepted_similar" entries need "pair": [a, b] and "reason"')
        if len(pair) != 2 or not reason:
            raise BadInput('"accepted_similar" entries need two numbers and a reason')
        accepted[pair] = reason

    hashes = {v["n"]: image_hash(v["path"]) for v in variants if v["kind"] == "image"}
    if any(value is None for value in hashes.values()):
        notes.append("Some images were not compared (needs Pillow and a raster image).")

    for i, a in enumerate(variants):
        for b in variants[i + 1:]:
            pair = (a["n"], b["n"])
            near, labels = False, []
            # Difference sentences share a frame ("Leads with the ..."), so only a near-identical one counts.
            first, second = words_of(a["difference"], []), words_of(b["difference"], [])
            if first and difflib.SequenceMatcher(None, first, second, autojunk=False).ratio() >= SAME_SENTENCE:
                problems.append(f"variants {a['n']} and {b['n']}: the two difference sentences say nearly the same")
            if a["kind"] != b["kind"]:
                labels.append("different kinds")
            elif a["kind"] == "image":
                ha, hb = hashes[a["n"]], hashes[b["n"]]
                if ha is None or hb is None:
                    labels.append("not compared")
                else:
                    bits = bin(ha ^ hb).count("1")
                    near = bits <= IMAGE_BITS
                    labels.append(f"image hash {bits} of 64 bits differ")
            else:
                what = wanted(manifest, a["kind"])
                if "layout" in what:
                    flag, label = layout_likeness(a["page"], b["page"])
                    near, labels = near or flag, labels + [label]
                if "text" in what:
                    flag, label = text_likeness(words_of(a["visible"], fixed), words_of(b["visible"], fixed))
                    near, labels = near or flag, labels + [label]
            label = ", ".join(labels)
            table.append((pair, near, label))
            if near:
                if pair in accepted:
                    notes.append(f"{pair[0]} and {pair[1]} look alike ({label}). Kept because: {accepted[pair]}")
                else:
                    problems.append(f"variants {pair[0]} and {pair[1]} are near copies ({label})")
    return problems, notes, table


def preview(v, viewport):
    esc = html.escape
    if v["kind"] == "html":
        width, height = viewport
        return (f'<div class="frame" data-w="{width}" data-h="{height}">'
                f'<iframe sandbox="allow-scripts" title="Variant {v["n"]}" '
                f'style="width:{width}px;height:{height}px" srcdoc="{esc(v["source"])}"></iframe></div>')
    if v["kind"] == "image":
        mime = IMAGE_TYPES[v["path"].suffix.lower()]
        data = base64.b64encode(v["path"].read_bytes()).decode("ascii")
        return f'<img alt="Variant {v["n"]}" src="data:{mime};base64,{data}">'
    return f'<pre>{esc(v["source"].strip())}</pre>'


STYLE = """
:root{color-scheme:light dark;--bg:#f4f3ef;--card:#fff;--ink:#1d1d1b;--soft:#5d5c57;--line:#d9d7cf;--mark:#1d5fd1}
@media (prefers-color-scheme:dark){:root{--bg:#161615;--card:#222220;--ink:#eceae4;--soft:#a9a79f;--line:#3a3935;--mark:#8fb4ff}}
*{box-sizing:border-box}
body{margin:0;padding:24px;background:var(--bg);color:var(--ink);font:16px/1.5 system-ui,sans-serif}
h1{margin:0 0 4px;font-size:24px}
header p{margin:0 0 4px;color:var(--soft)}
.notes{border:1px solid var(--line);border-radius:8px;padding:8px 16px;margin:12px 0;color:var(--soft)}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(min(360px,100%),1fr));gap:16px;margin-top:20px;align-items:start}
article{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:14px;min-width:0}
article.wide{grid-column:1/-1}
h2{display:flex;gap:10px;align-items:center;margin:0 0 6px;font-size:18px}
.num{flex:none;display:grid;place-items:center;width:34px;height:34px;border-radius:50%;background:var(--mark);color:var(--card);font-weight:700}
h2 button{margin-left:auto;font:inherit;font-size:13px;color:var(--mark);background:none;border:1px solid var(--line);border-radius:6px;padding:4px 10px;cursor:pointer}
.diff{margin:0 0 12px}
.frame{overflow:hidden;border:1px solid var(--line);border-radius:8px;background:#fff}
iframe{display:block;border:0;transform-origin:0 0;background:#fff}
pre{margin:0;white-space:pre-wrap;overflow-wrap:anywhere;font:inherit;border-top:1px solid var(--line);padding-top:10px}
img{display:block;max-width:100%;margin:0 auto;border-radius:8px}
footer{margin-top:20px;color:var(--soft);font-size:13px}
"""

SCRIPT = """
function fit(){for(const f of document.querySelectorAll('.frame')){const w=+f.dataset.w,h=+f.dataset.h,
s=Math.min(1,f.parentElement.clientWidth?(f.parentElement.clientWidth-30)/w:1);
f.firstElementChild.style.transform='scale('+s+')';f.style.width=Math.round(w*s)+2+'px';f.style.height=Math.round(h*s)+2+'px';
f.style.margin='0 auto';}}
for(const b of document.querySelectorAll('h2 button'))b.onclick=()=>{const a=b.closest('article');
const on=a.classList.toggle('wide');b.textContent=on?'Smaller':'Larger';b.setAttribute('aria-expanded',on);fit();
if(on)a.scrollIntoView({block:'start'});};
addEventListener('resize',fit);fit();
"""


def build(manifest, variants, notes):
    esc = html.escape
    view = manifest.get("viewport") or {}
    try:
        viewport = (int(view.get("width", 1024)), int(view.get("height", 720)))
    except (TypeError, ValueError, AttributeError):
        raise BadInput('"viewport" needs whole numbers for "width" and "height"')
    title = str(manifest.get("title") or "Lineup")
    cards = "".join(
        f'<article id="v{v["n"]}"><h2><span class="num">{v["n"]}</span>{esc(v["name"])}'
        f'<button type="button" aria-expanded="false">Larger</button></h2>'
        f'<p class="diff">{esc(v["difference"])}</p>{preview(v, viewport)}</article>'
        for v in variants)
    brief = f'<p>{esc(str(manifest["brief"]))}</p>' if manifest.get("brief") else ""
    fixed = [str(item) for item in manifest.get("fixed", []) if str(item).strip()]
    same = f'<p>Same in all of them: {esc("; ".join(fixed))}</p>' if fixed else ""
    note_box = ('<div class="notes">' + "".join(f"<p>{esc(n)}</p>" for n in notes) + "</div>") if notes else ""
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="generator" content="{GENERATOR}">'
            f'<meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>{esc(title)}</title><style>{STYLE}</style></head><body>'
            f'<header><h1>{esc(title)}</h1>{brief}{same}'
            f'<p><strong>Reply with a number</strong>, or mix them, for example "the layout of 2 with the wording of 4".</p>'
            f'</header>{note_box}<main class="grid">{cards}</main>'
            f'<footer>Near copies were checked by surface measures (wording, page skeleton, image hash). '
            f'Whether two ideas really differ is yours to judge.</footer>'
            f'<script>{SCRIPT}</script></body></html>')


def main(argv=None):
    parser = argparse.ArgumentParser(description="Check variants and build a numbered comparison page.")
    parser.add_argument("manifest", type=Path)
    parser.add_argument("-o", "--output", type=Path, help="default: compare.html next to the manifest")
    args = parser.parse_args(argv)
    try:
        manifest, variants = load(args.manifest)
        problems, notes, table = check(manifest, variants)
        output = args.output or args.manifest.parent / "compare.html"
        for pair, near, label in table:
            print(f"{pair[0]} vs {pair[1]}: {label}{'  <- near copy' if near else ''}")
        if problems:
            print("\nNo page written:")
            for problem in problems:
                print(f"- {problem}")
            return 1
        if output.exists():
            sources = {v["path"].resolve() for v in variants if "path" in v}
            sources.add(args.manifest.resolve())
            ours = f'content="{GENERATOR}"' in output.read_text(encoding="utf-8", errors="replace")[:500]
            if output.resolve() in sources or not ours:
                raise BadInput(f"{output.name} exists and was not made by this script, choose another -o")
        output.write_text(build(manifest, variants, notes), encoding="utf-8")
    except BadInput as error:
        print(f"error: {error}")
        return 2
    except OSError as error:
        print(f"error: {error}")
        return 2
    for note in notes:
        print(f"note: {note}")
    print(f"page: {output.resolve()} ({len(variants)} variants)")
    return 0


if __name__ == "__main__":
    sys.stdout.reconfigure(errors="replace")
    sys.exit(main())
