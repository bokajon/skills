---
name: safe-house
license: MIT
description: Back up all git work on this computer to separate private repositories every day - every branch, tag and stash plus the uncommitted changes of every worktree - after a check that strangers cannot read the target and no file matches a known secret pattern. A branch with a finding is saved as a copy without the affected files and the history since they appeared. Once a day it also test-restores one repository, and new projects can be taken in by themselves. Use when the user wants an automatic or off-site backup of their repositories, fears losing uncommitted or unpushed work to a broken disk, asks whether the backup still runs, or needs work restored from it. Not for pushing finished commits to the normal remote once (strays does that), not for files outside git, and not for opening pull requests.
compatibility: Needs Python 3.9+ and Git 2.36+. Tested on Windows only. Git LFS only for repositories that use it, GitHub CLI (gh) only to create GitHub backup repositories for new projects.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Safe House

Goal: after a broken disk, the user gets back every branch, tag, note and stash, and the files they had not committed yet. The script `scripts/backup.py` next to this file does the work. You set it up, read its results and restore from it.

Pick the case: work is lost, go to **Restore**, also on a new computer without a config. A run stopped, go to **When it stops**. "Does my backup still run?", go to **Check**. Otherwise, with no config yet, start at **Set up**.

The config is `.safe-house/config.json` in the user's home folder. State and logs lie next to it.

## Set up

1. **Find the repositories.** Ask which folders hold the user's projects, unless they said so. List every git repository up to 3 levels below them, with its worktrees and its number of uncommitted files. Done when the user has said which ones to back up.
2. **Get one private target per repository.** Each needs its own empty repository, used for nothing else, for example `my-app-backup`. The script refuses a repository's normal remote and any target that already holds something else, because all branches and half-finished work would land in front of other people. Creating repositories changes the user's account: name them and ask first, or let the user create them. On GitHub also turn off Actions in each one (Settings, Actions, General), otherwise pushed branches can start workflows. A bare repository on another drive also works as a target, given as an absolute path. Nobody checks who can read that folder, so ask the user.
3. **Write the config**:

   ```json
   {
     "repos": [
       {"name": "my-app", "path": "<absolute path>", "target": "https://github.com/<account>/my-app-backup.git", "allow": []}
     ],
     "roots": ["<folder that holds the projects>"],
     "max_file_mb": 95
   }
   ```

   `roots` makes the script look for repositories up to 3 levels below these folders (not inside a repository, `node_modules`, hidden folders or links) and name those missing from the config, unless they are taken in by themselves (step 4). A link to a folder (symlink or junction) in there is not followed: when git projects lie behind it that no entry names, the script names the link, and they need entries of their own. `"off": true` in an entry skips it on purpose. `"lfs": true` also backs up Git LFS files, which count against the account's LFS storage. Keep passwords and tokens out of the address: git's credential helper or an SSH key signs in.
4. **Settle new projects.** When all targets are folders with one common parent, every repository that later appears in `roots` gets its own bare repository there without another question. Tell the user that `"auto_add": false` turns that off. Otherwise ask once whether new projects should be backed up by themselves, and say that their branches and uncommitted work are then uploaded without another question. On a yes, add `"auto_add"` with a target pattern, `"https://github.com/<account>/{name}-backup.git"` or an absolute folder path containing `{name}` (the folder name, made distinct if taken). A missing folder target is created, and a folder that holds something else is left alone. On GitHub the script creates the private repository with `gh` (installed and signed in) and turns Actions off before the first push. On other hosts the repository has to exist. To skip such a project or `allow` a finding in it, give it an entry in `repos` with the same name and target.
5. **Dry run:** `python -I <skill folder>/scripts/backup.py --dry-run`. It checks everything, creates nothing and pushes nothing. Clear every stop first (see **When it stops**).
6. **Ask before the first push.** Show the user, per repository: the target, the number of refs, every file left out and why. Have the user confirm that the host labels the target "Private". The script only sees whether strangers can read it. An "Internal" repository, open to a whole company, and invited people look the same to it. Push only after a clear yes, by running the script without `--dry-run`.
7. **Prove one restore.** Follow **Restore** for one repository into a new temporary folder and compare one branch and one uncommitted file with the original. Done when both match. Mention that the run repeats a restore by itself, at most once a day: it downloads one whole backup, with its LFS files where `lfs` is on, the longest untested first, into a temporary folder and deletes it. A repository above `restore_test_max_mb` (default 500, counting all local git data, loose and packed, plus the local LFS store where `lfs` is on) is recorded as skipped with the reason and does not count as tested. Tell the user which ones that are. `"restore_test": false` turns the test off. Large repositories take minutes, even from a local disk (about 1.4 GB of git data: 6 minutes and 1.2 GB of temporary space).
8. **Offer the daily run** as one yes/no question that says what it adds to the system. On a yes, follow [references/schedule.md](references/schedule.md).

## Check

Run the script with `--status`. Exit code 1 means a repository has no good run from the last 48 hours, its last run was not OK, its last restore test failed, or a repository found in `roots` is not backed up. Report each `LOOK` line with its reason, each restore test line (a skipped one was not tested) and the number of files left out. A failed test stays open until it passes, and that repository goes first on the next day.

The daily job runs with `--notify`. It shows a quiet notification on its first run, when a point needs the user, when one is sorted, once when a project was taken in by itself, and once a week while a point stays open. A click opens `report.html` next to the config, which every real run rewrites: what needs the user, what is safe, what was left out. A job that never starts shows nothing, and a run that fails within 48 hours of a good one appears only in the report, so silence is no proof. Run this check whenever the user asks about their backup.

## When it stops

A stop holds back only the repository it names, and a possible secret only affects the branches, tags, stashes and worktrees whose history contains it. Older backups stay as they are.

- **POSSIBLE SECRETS:** the script names the kind, the place and an ID, never the value. Look at the place without printing the value. `git log --all --oneline --find-object=<object>` shows the commit. If git does not know the object, the finding is in uncommitted changes, in the file named. Tell the user which file it is and let them decide:
  - A real secret in uncommitted changes: they move it into an ignored file.
  - A real secret in a commit: they replace it at the provider and remove it from the file. The history still holds it, so each affected ref is saved only as a copy under `refs/backup/partial/`: the files in question are missing, and so is the history since they appeared. The log lists the ref as `held back` with the missing files. For a branch saved as a copy, log and report also name the short ids of the commits that are not in the backup. Without a possible copy (an annotated tag, for example) nothing of it is saved. Rewriting history needs its own yes.
  - Harmless, such as a test value: add the ID to `allow` of that repository. It passes only this exact value. A `filename:` ID passes this path whatever the file holds later, though known key formats in it still stop the backup. Add an ID only after the user confirmed that finding.
- **target is not empty:** create a new repository for the backup.
- **TARGET IS PUBLIC** or **visibility unclear:** the user makes the repository private or fixes the address. An SSH alias has to be replaced by the real host name.
- **INCOMPLETE:** some refs or files are not on the target. The log names each with git's error. Typical: a file over the host's size limit in the history, a file locked by another program, a pre-push hook that refused.
- **FAILED:** mostly the network or the sign-in. Run it once more by hand.

## Restore

```
git clone <target> <new folder>
cd <new folder>
git fetch origin "refs/backup/*:refs/backup/*"
git for-each-ref refs/backup
```

The targets are in the config. If that is lost too, look for the backup repositories in the user's account.

- **What is missing:** `git cat-file -p <newest ref under refs/backup/manifest>` lists every saved ref with its commit on that date. Lines that start with `#` name each ref that is incomplete because of a finding: the files and commits it lacks, or that nothing of it is saved. Read them first.
- **All branches as they were:** that same list. A plain clone can show an older state of a branch, because the script never overwrites: the state after a rebase or reset lies under `refs/backup/rewritten/`. Where the list and `origin/<branch>` differ, use the commit from the list: `git branch <branch> <commit>`.
- **Uncommitted work:** `refs/backup/open/<date>_<time>/<branch>--<worktree folder>-<id>`. Open it with `git switch -c restored <ref>`. Its parent is the commit the work was based on, so `git reset HEAD~1` turns it back into uncommitted changes. In a repository that never had a commit it has no parent: leave out the reset.
- **A ref with a finding** exists only under `refs/backup/partial/<commit>/`, without the files in question and the history since them. Tell the user which files are missing (the newest list above names them) and that they have to come from somewhere else.
- **Stashes:** `git stash apply <ref under refs/backup/stash>`. **Commits on no branch:** `refs/backup/detached/`.
- **Git LFS files:** `git lfs fetch --all`, then `git lfs checkout`.

Restore into a new folder and leave the user's existing folders as they are.

## What it does not cover

Tell the user at setup:

- Files that `.gitignore` excludes. Uncommitted files with names such as `.env`, or above `max_file_mb`, are left out too and listed in every run. The run still counts as OK.
- The secret check knows common key formats, assignments and file names. It misses a short plain password, a password in a sentence and anything inside an archive.
- Uncommitted files are saved as they are on disk. A different version that was only staged is not.
- Submodules and nested repositories need an entry of their own. The script names the ones it sees, not those in ignored folders.
- Commits that only the reflog still knows, git hooks and local git settings.
- The restore test checks that every saved commit comes back, and with `lfs` on every Git LFS file the history names. Skipped repositories are not tested.
- Nothing on the target is ever deleted, so it grows with every changed snapshot.
