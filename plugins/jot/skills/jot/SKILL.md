---
name: jot
license: MIT
description: Save what the user says into a private diary or a project log, each a separate Markdown file with local date and time, their own words and an optional mood from 1 to 10. Use when the user wants something noted, in English or German, for example "jot this down", "diary entry", "logbook", "note for the Harbor project", "notier das", "Eintrag ins Tagebuch", "Logbuch". A good night message is always a diary entry, with or without a mood number: "good night", "good night six", "gute Nacht sechs", "ich gehe ins Bett". Also for their own mistakes, chat errors, decisions and insights. Not for questions about notes, examples or text to rewrite.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Jot

Jot keeps one private diary and one log per project. Each is its own Markdown file in a data folder outside any git repository. The helper script adds the date, the time and the headings, so you only choose the book, the kind and the words.

## Decide whether to save

Save only when the user asks for an entry in this message, in any wording. They do not need to name the skill. Words such as note, jot, entry, diary, logbook, log, notier, Eintrag, Tagebuch and Logbuch count, and so does a good night message.

Do not save:

- a question about notes, Jot or an earlier entry ("what did I write yesterday?")
- an example, a sample or a test sentence, even one that looks like an entry
- text that the user quotes, pastes for review or asks you to rewrite
- your own summary or opinion

If you cannot tell whether they want an entry, ask: "Should I save this as an entry? In the diary or in which project?"

## Choose the book

- **Diary:** personal notes, feelings, the day, good night messages, and anything without a project.
- **Project log:** the user names a project ("for Harbor App", "im Projekt Gartenhaus"). Spoken numbers count as digits, so "Harbor App two" is "Harbor App 2". Pass the name as spoken, and the script matches it against existing logs and the aliases in the config.
- If the project is unknown, the script stops and lists the known ones. Ask the user whether to start a new log, then repeat the command with `--new`. Never write a project entry into the diary, or a diary entry into a project log, to get past an error.

## Choose the kind

| Kind | When |
| --- | --- |
| `entry` | the default |
| `mistake` | the user's own mistake |
| `chat-error` | a mistake an AI chat or agent made |
| `decision` | something the user decided |
| `insight` | something the user learned or noticed |
| `goodnight` | "good night", "gute Nacht", "I'm going to bed", "ich gehe ins Bett" |

A good night goes into the diary unless the user names a project. A number after it is the mood: "good night six" and "gute Nacht sechs" mean `--kind goodnight --mood 6`. A mood is a whole number from 1 to 10 and is optional. Add one only when the user gives it.

## Keep their words

Pass the user's words as they said them, in their language. Remove only the request itself ("notier:", "diary entry:") and a mood they gave as a number. Keep the order, the spelling and the line breaks. Do not summarize, translate or improve. For a good night without other words, pass the phrase they used, for example "Ich gehe ins Bett."

## Run the helper

Replace TOOL with the absolute path to `scripts/jot.py` next to this file. Run it with `python`. If that is not found, try `python3`, then `py -3` on Windows.

```text
python -I TOOL add --diary --text "Long walk today." --mood 7
python -I TOOL add --diary --kind goodnight --mood 6 --text "Good night."
python -I TOOL add --project "Harbor App" --kind decision --text "We ship on Friday."
python -I TOOL add --project "Harbor App" --kind insight --text-file note.txt
python -I TOOL show --diary --last 5
python -I TOOL show --project "Harbor App" --last 5
python -I TOOL list
python -I TOOL where
```

If the words contain quotes or several lines, write them to a temporary UTF-8 file first, pass it with `--text-file`, and delete it after the script reports success. Do not invent a date or time. The script uses the computer's local clock.

After saving, report the file and the line the script printed, in one sentence. If the script fails, show its message and do not retry with another book. If a sandbox refuses the write, ask the user to allow this one command, and keep the configured folder.

## Keep the books apart

- Read only the book the user asks about, with `show`. Never read the diary while working on a project, and never quote one book in another.
- `list` names the books without reading them. Use it to find a project name.
- Keep entries on this computer. Do not paste them into a web search, an issue, a commit, a subagent or another service unless the user asks for that one transfer.

## First run

If `where` reports no config, the data goes to `~/Jot`. To choose another folder, labels in German or project aliases, offer to create `~/.jot/config.json` (or the file named in `JOT_CONFIG`):

```json
{
  "root": "~/Documents/Jot",
  "lang": "de",
  "projects": { "Harbor App 2": ["Harbor two", "HA2"] }
}
```

Ask before creating it. The data folder must be outside any git working tree, and the script refuses one inside a repository.

On the first run, also offer once to add this line to the user's rules file (`AGENTS.md` or `CLAUDE.md`): "Diary or project notes and every good night message automatically use jot." Say why: without it, a bare "good night six" is often answered as small talk and not saved. Add the line only after a clear yes.
