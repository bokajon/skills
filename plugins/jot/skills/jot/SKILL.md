---
name: jot
license: MIT
description: Keep a private diary and one log per project as separate Markdown files, with local date and time, the user's own words and an optional mood from 1 to 10. Use when the user wants something noted or asks about their notes, in English or German, for example "jot this down", "diary entry", "note for the Move project", "no, seven", "also ...", "Jot, start dictation", "where were we?", "what went well?", "how did it go on?", "what should we check first this time?", "one year ago today", "show my diary", "notier das", "Eintrag ins Tagebuch", "Logbuch", "Jot, Diktat starten", "wo waren wir?". A good night message is always a diary entry, with or without a mood number, for example "good night", "good night six", "gute Nacht sechs", "ich gehe ins Bett". Not for examples or text to rewrite.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Jot

Jot keeps one private diary and one log per project, each its own Markdown file in a data folder outside any git repository. The helper script adds date, time and headings and does all reading and writing. Answer in the user's language. Every phrase below works in English and German.

## Save a short note at once

Save without questions when the user clearly asks for an entry ("jot this down", "note for the Move project: ...", "notier das", "Eintrag ins Tagebuch: ..."). They do not need to name the skill. Ask only when you cannot tell whether they meant an entry or which book it belongs to.

Never save a question about notes, an example, a test sentence, quoted or pasted text for review, text to rewrite, or your own summary.

- **Book:** the diary for personal notes, feelings, the day and good nights. A project log when the user names a project. Spoken numbers count as digits ("Move two" is "Move 2"). If the script reports an unknown project, ask whether to start a new log and repeat with `--new`. Never put a project entry into the diary or the other way round.
- **Kind:** `entry` by default, `mistake` (their own), `chat-error` (an AI's), `decision`, `insight`, `good` (went well), `solved` (a problem solved), `goodnight`.
- **Mood:** only when given, a whole number from 1 to 10. "Good night six" and "gute Nacht sechs" mean `--kind goodnight --mood 6`.
- **Words:** pass them as said, in their language. Remove only the request itself and a spoken mood number. Do not summarize, translate or polish.
- **Title:** for "remember the sentence about the rain" ("merk dir den Satz mit dem Regen"), find that exact sentence in what the user said, pass it unchanged as `--title`, and keep their full original message as the text.

## Correct the last entry

"No, seven" ("nein, sieben") changes the mood, and "also ..." ("noch dazu ...") adds text, of the entry you saved last in this chat. Pass its ID with `--expect`. If the last saves went to different books, or the correction might belong to another book, ask which entry they mean. Never change an older entry.

## Dictation for long texts

Start only on an explicit "Jot, start dictation" or "Jot, Diktat starten" (with a project name for a project log). Then add each message the user sends as one part with `draft add`, and confirm briefly that it is collected. A pause or a new message is not the end. Only a message that is nothing but "Done", "Fertig", "Jot, save" or "Jot, speichern" saves, exactly once with `draft save`. A failed validation or write keeps the draft. Check the book before retrying an interrupted save. After success, report the book in one sentence. "Discard entry" or "Eintrag verwerfen" runs `draft discard`. Words inside a sentence, such as "I was done for the day", are dictated text. Jot works on the text messages it receives and does not control a microphone.

## Answer questions about the notes

Read only the book the question is about, quote the user's original words with their entry ID, and keep your own wording short.

- **"How did it go on?" ("Wie ging's weiter?")**: find the entry with `search`, then search later entries for the same topic. Offer the likely continuations with their IDs and ask whether to link them. Run `link` only after a yes.
- **"Where were we?" ("Wo waren wir?") in a project**: read the last entries and give the current state and the open points in a few lines, with IDs.
- **"What should we check first this time?" ("Was sollten wir diesmal vorher prüfen?")**: read earlier mistakes and chat errors of that project with `show --kind mistake,chat-error`. Suggest checks with the original entries as sources. Call a check proven only when a later entry shows it worked, and cite that entry. If the user wants to keep the list, save it as a `decision` or `insight`.
- **"What went well?" ("Was lief gut?")**: show `good` and `solved` entries in the user's own words.
- **"One year ago today" ("heute vor einem Jahr")**: only when the user asks, run `onthisday`. If they name topics to leave out, pass them with `--exclude`. Never offer a look back on your own.
- **"Show my diary" ("zeig mir mein Tagebuch")**: run `view` and open the HTML file in a local browser. The page works offline.

## Run the helper

Replace TOOL with the absolute path to `scripts/jot.py` next to this file. Run it with `python`. If that is not found, try `python3`, then `py -3` on Windows.

```text
python -I TOOL add --diary --text "Long walk today." --mood 7
python -I TOOL add --project "Move" --kind decision --text "The movers come on Saturday."
python -I TOOL amend --diary --mood 7 --expect "2026-03-04 21:14"
python -I TOOL amend --diary --append-text "Also, the neighbor waved."
python -I TOOL show --project "Move" --last 10 --kind mistake,chat-error
python -I TOOL search --project "Move" --query "kettle" --after 2026-03-01
python -I TOOL link --project "Move" --from "2026-03-04 09:00" --to "2026-03-05 18:00"
python -I TOOL onthisday --diary --exclude "work,dentist"
python -I TOOL view --diary
python -I TOOL draft start --diary
python -I TOOL draft add --text-file part.txt
python -I TOOL draft save --mood 6
python -I TOOL draft discard
python -I TOOL list
python -I TOOL where
```

If the words contain quotes or several lines, write them to a temporary UTF-8 file, pass it with `--text-file` (or `--append-file`), and delete it after success. The script uses the computer's local clock, so never invent a date or time. After saving, report the book and the line the script printed, in one sentence. If the script fails, show its message and do not retry with another book. If a sandbox refuses the write, ask the user to allow this one command and keep the configured folder.

## Keep the books apart

- Every command works on one book. Never read the diary while working on a project, and never quote one book in another.
- Keep entries and views on this computer. Do not paste them into a web search, an issue, a commit, a helper agent or another service unless the user asks for that one transfer.

## First run

If `where` reports no config, the data goes to `~/Jot`. To choose another folder, German headings, project aliases or topics that a look back always leaves out, offer to create `~/.jot/config.json` (or the file named in `JOT_CONFIG`):

```json
{
  "root": "~/Documents/Jot",
  "lang": "de",
  "projects": { "Move": ["Umzug", "moving house"] },
  "onthisday_exclude": ["dentist"]
}
```

Ask before creating it. The data folder must be outside any git working tree, and the script refuses one inside a repository.

On the first run, also offer once to add this line to the user's rules file (`AGENTS.md` or `CLAUDE.md`): "Diary or project notes and every good night message automatically use jot." Say why: without it, a bare "good night six" is often answered as small talk and not saved. Add the line only after a clear yes.
