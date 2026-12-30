---
name: recipe-book
license: MIT
description: Writes down how a result the user approved was made (exact values, evidence sample, what failed before, where it does not apply) so an agent can repeat it, and compares new work side by side with that evidence. Use when the user approves or praises a concrete result they have seen or heard (an image, page design, chart, 3D material, animation, sound, text output), before new work on something that may already have a recipe, when the user says "do X the same way", before showing a result that has a recipe, and before replacing a method that has one. Not for praise of a plan or an idea, and not for logging decisions or project status.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Recipe Book

A **recipe** is the proven way to a result the user approved. It holds what was done, with exact values, and the **evidence**: a copy of the approved result itself.

## Where recipes live

Use the folder the user or the project instructions name. Otherwise use `recipes/` in the project root: one `<subject>-<part>.md` per recipe, evidence in `recipes/evidence/`. Paths inside a recipe are relative to the project root. Keep this folder out of anything that gets published or deployed. Commit only when the user asks, and tell them if a recipe or its evidence holds something that looks private.

The newest approved evidence is the reference. If the user takes back or corrects an approval, write their words with the date into the recipe, mark that evidence `withdrawn` and stop comparing against it.

## Which case is this?

### A. The user approves a result
An **approval** is about a result they have seen or heard ("the header is right now", "exactly like this"). "Great" about a plan, a proposal or a report is not one. If it is unclear which result or which part they mean, write the recipe for the most likely one, say so under "How sure is the match", and name your assumption when you tell the user the path. If the approval covers a whole series, separate under **Scope** what is the style from what belongs to this one item (motif, title, data).

Write the recipe now, before the next task, because the settings of that run are still at hand:
1. Search the recipe folder for the same subject. If a recipe exists, add to it and keep the old verdicts and evidence.
2. Read the values from the script, file, command or log of the approved run, not from memory. A value you cannot find there is written as "not recorded".
3. Save the evidence as a new file, `evidence/<recipe>_v1.<ext>` (next number if it exists, and supporting files are `<recipe>-<role>_v1.<ext>`), and open it yourself. It shows exactly the approved version: if files changed after the user saw it, recover that version or write how the evidence differs. If you cannot open it, write "not checked". If a result cannot be copied (a live page, a sound in a running app), take a screenshot, export or measurement and write down what it leaves out.
4. Save what is needed to make it again next to it: scripts, settings, prompts with tool, model and version, inputs, the order of the steps. Copy any file that later work will change. For private, licensed or very large inputs, record path and SHA-256 instead of a copy. Leave out passwords, keys and tokens.
5. Fill in the format below, then tell the user the path in one line.

**Done when** an agent that has never seen this chat could rebuild the result from the recipe and the files it names, check it against the evidence, and every path in it exists. What cannot be reproduced (a value not recorded, an unseeded generator) is named in the recipe with the reason.

### B. New work on a subject
Search the recipe folder by subject, part and technique (`keywords`, `applies_to`). Skip a recipe whose `not_for` covers this case. If several match, take the closest scope, then the newest verdict, and name the others. Start from the method and values of the match, and name it in your first message and in every task you hand to a helper agent. Read its **scope**: outside it the recipe is a starting point, not proof.

**Done when** you have named the recipe or established that there is none.

### C. Before you show a result that has a recipe
Put the new result and the evidence **side by side** under the same conditions: same view, size, data, frame or input, same lighting or volume. Go through "Check a new result" point by point, and also look for differences the list does not name. A point that is worse than the evidence is a **regression**. A difference the user asked for is not one. Fix a regression before showing the work as done. If two attempts did not fix it, show the work as unfinished and name the point. A good number does not outweigh a visible regression.

If the same conditions cannot be reproduced, compare what you can and say what was not compared. If the evidence is missing, say so and claim no match.

**Done when** the comparison exists as something the user can look at or listen to, and you show it with the result.

### D. "Do X the same way"
Take method and values over to X unchanged, then change only what the size, shape or content of X forces, and note each change with its reason. Compare with the evidence of the original, and tell the user every difference you can see in look or content (a darker area, a cropped subject), also one you did not choose. When the user approves X, add its verdict and evidence to the same recipe.

### E. Replacing a method
The old way stays in force until the new one has **beaten** the evidence: same test case, side by side, at least as good on every check point and better on one. Faster, cheaper or simpler counts only after that. Then write into the recipe: date, old and new way, comparison file, what got better. If it did not win, record what was tried and how it compared under "What already went wrong". A request to replace the method, made before the user saw this comparison, is not yet a yes to a worse result: leave the old way in place, show the comparison and ask. If the user still wants the new way after seeing it, do it and say which points are not yet matched.

## Format

```
---
name: <same as the file>
keywords: <words the user would say, comma separated>
applies_to: <the part it was made for first, then what it can carry over to>
not_for: <the limit in one sentence: size, pose, input, platform, machine>
updated: YYYY-MM-DD HH:MM
verdict: <the user's words, verbatim, with date and which version>
evidence: <files in evidence/>
files: <scripts, settings and finished files>
---
**Core point:** <how you recognize the good result, one or two sentences>
**Scope:** <what it is proven for and what it is not>

## What worked
## Method, with exact values
<steps in order; every value with its unit and what it applies to (which layer a blend share belongs to, which generator a seed feeds), every tool with its version>
## What already went wrong
<each failed attempt and how it showed; "nothing recorded" if none>
## Check a new result
<numbered points, each one decidable by looking, listening or measuring against the evidence>
## How sure is the match
<only if the approval was unclear>
```

## Making recipes get found

A recipe helps only if the next session looks for it. After the first recipe in a project, if no project instruction file (`CLAUDE.md`, `AGENTS.md` or similar) mentions the folder and `<folder>/.asked` does not exist, ask once: "Should I add one line to <file> saying that approved results are recorded in <folder> and to look there before new work? Without it a later session may not look." Write an empty `<folder>/.asked` when you ask, whatever the answer. Name the file that exists as <file>. If there is none, `CLAUDE.md` in Claude Code and `AGENTS.md` elsewhere. Edit or create it only on a clear yes. If you cannot reach the user (you are a helper agent), put the question in your report instead.
