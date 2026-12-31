---
name: lineup
license: MIT
description: Makes several clearly different versions of one thing and puts them side by side on one numbered comparison page, each with its own approach and one sentence on what sets it apart, after checking that no two are near copies. Use when the user asks for variants, variations, options, alternatives, mockups or "a few directions" to choose from, such as layouts, headlines, names, texts, icons or images. Not for one fresh second attempt at an answer, not for changing a detail of an existing image, and not for a working prototype that tests how logic behaves.
compatibility: Needs Python 3.8 or newer for the comparison page. Image similarity also needs Pillow, without it the page says that images were not compared.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Lineup

Goal: the user picks between real choices. Versions that differ only in color, wording or order waste that choice, and that is what comes out when each one is written with the previous one still in mind. So the differences are decided first and the versions are built afterward.

## 1. Fix the brief

- Take the number from the user. Without a number, make 4.
- Write down what stays the same in every version: what the user stated (content, limits, format, tools, style rules). Everything else is free to change.
- Ask only when you cannot tell what is to be varied.

## 2. Plan the spread before building

Write one row per version: number, short name, and one sentence on what it does that no other row does.

Make the rows differ in a basic decision, for example:

- what the reader gets first (the answer, the data, a question, a picture)
- the form (list, table, timeline, map, conversation, single number, story)
- who it is for, or the moment it is used in
- an assumption the request did not fix, which this version drops

Test each pair: if one row can be turned into the other by changing colors, words or order, they are one version. Replace one of them. At least one row should be an approach the user probably did not have in mind.

If building costs money or a long wait (paid generation, long renders), show the rows and the cost and wait for a yes. The yes covers that number of builds. A rebuild beyond it needs a new one.

## 3. Build each version from its own row

Start every version from an empty file, with its row and the fixed list in front of you. Never copy the previous version and edit it, and never edit the original: when the versions redo something that exists, take its content and leave the file as it is. Give all of them the same level of finish, so the choice is about the approach and not the effort.

When each version is a large piece of work and helper agents are available, you can give one to each helper with a fresh context: its row and the fixed list, never the other versions.

Put the versions in a new folder for this round, such as `lineup-<topic>-1/` in the working folder. Keep it out of commits unless the user wants it there. HTML versions are self-contained files (inline CSS and script, no external files).

## 4. Check and build the page

Write `variants.json` in that folder:

```json
{
  "title": "Bike or train?",
  "brief": "A phone screen that helps decide how to get to work today.",
  "fixed": ["14 degrees", "Rain from 15:00"],
  "viewport": {"width": 390, "height": 720},
  "variants": [
    {"name": "Verdict first", "difference": "Answers in one word and keeps the data behind it.", "file": "v1.html"},
    {"name": "Day timeline", "difference": "Shows the two rides against the weather over the day.", "file": "v2.html"}
  ]
}
```

- A version has a `file` (HTML, image or text) or a short `text`, such as a name or a headline.
- `fixed` lists the literal wording from the request that every version must show. Enter each such fact, for example a price, a time or opening hours, not only one of them. Check limits, tools and style rules yourself.
- `compare` says what has to differ: `["layout"]` (default for HTML), `["text"]` (default for text, also for HTML when the wording is what gets varied) or both.
- `viewport` is the size HTML versions are drawn at.

Run the script from this skill's folder (the folder that holds this file, shown here as `<skill>`), with `python`, `python3` or `py`, whichever exists:

```
python <skill>/scripts/lineup_page.py <folder>/variants.json
```

It writes `compare.html` only when nothing is wrong. Hand over a page only if the last run succeeded, because an older page may still lie in the folder. On a near copy, give one of the two a different approach and run again. Rewording a copy until it passes does not count as a new version. If the check still fails after two rounds of fixes, stop and tell the user why. Only when the user asked for versions that close, such as two shades of one idea, add `"accepted_similar": [{"pair": [1, 3], "reason": "..."}]`. The reason appears on the page. Never add it to get past the check.

## 5. Look before handing over

The script measures the surface. Compare the finished versions yourself with the test from step 2, because two pages can look nothing alike and still be the same idea. If you can open a browser, open the page and see that every card shows its version.

## 6. Hand over

Give the user the path or link to `compare.html`, one line per number with its difference, and say which one you would pick and why in one sentence. Name any check that did not run, such as the look in a browser or the image comparison. Then ask for a number or a mix.

For another round ("more like 2"), keep the old folder, start a new one, and vary inside the chosen direction.

Without Python or without the script, hand over the versions numbered in the chat, each with its sentence, and say that no page was built and no similarity check ran.

## Credits

The core idea, making several clearly different designs first and comparing them afterward, builds on Matt Pocock's design-an-interface skill ([mattpocock/skills](https://github.com/mattpocock/skills), MIT license), which applies it to code interfaces.
