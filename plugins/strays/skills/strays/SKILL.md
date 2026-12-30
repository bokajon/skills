---
name: strays
license: MIT
description: Find stray local git work (branches and commits not on the remote yet) and push it with safe pushes only - no force, each branch by its exact commit, the default branch only fast-forwarded. Shows an overview first and pushes nothing before the user agrees. Use when the user asks to push their already committed work, to find unpushed commits or branches, or to check what is only local. Not for staging or committing changes, opening pull requests, merging or resolving diverged branches.
metadata:
  author: "Jakob Christensen"
  source: "https://jakobchristensen.com"
---

# Strays

Goal: find local commits that are not on the remote and push the ones the user releases. A push publishes work, so nothing is sent before the release.

## 1. Analyze

Keep the output to one line per branch or worktree, with no logs and no file lists. With no remote configured, say so and stop. If the request names a remote, use it. With several remotes, ask which one to use. With a single remote not named `origin`, use it. Read every `origin` in this skill as the chosen remote. Run `git fetch --no-prune --no-tags --recurse-submodules=no origin` first, so a `fetch.prune` setting deletes nothing. It updates only remote-tracking refs. If it fails, stop and report the first error line.

Read `git remote get-url --push --all origin` and compare it with the fetch URL. If different or multiple, identify every destination safely and require explicit approval for that exact set and the selected branches, even for "push everything". Never print credentials, secret paths, query strings or unsanitized errors. Use a distinct label for each endpoint. Stop on unknown URLs, unsafe rewrites, mirror mode or unapproved changes.

Use the fetch remote for local inventory only. For each actual push URL independently, use `git ls-remote --symref <destination> HEAD` and `git ls-remote --heads <destination>`. Apply the following comparisons and counts separately using that destination's live tips, including for ON REMOTE. Never substitute tracking refs from another server. If tips are unavailable locally, a default cannot be established or any lookup fails, stop and report. Never pass credential-bearing URLs on a command line. Use a clean configured endpoint with a credential helper.

- Find the default branch: `git ls-remote --symref <destination> HEAD` returns a `ref: refs/heads/<default>` line. If absent, ask the user.
- "Remote default" is the destination's live default tip, "local default" is the local branch of that name. If no local default branch exists, skip LOCAL IN DEFAULT and step 4. Take reachability from that destination's live SHAs and the list of remote branches from `git ls-remote --heads <destination>`. A failed `ls-remote` is no answer: never read it as "branch absent", stop all pushes and report the error. A branch's topic is its name plus its last commit subject.
- Membership is reachability only (`git merge-base --is-ancestor`, `git rev-list`).
- Leave the default branch out of the branch categories. Step 4 handles it.
- Give each other local branch the first matching category:
  - **SPECIAL**: `backup/*`, or a remote branch of the same name is not an ancestor of the local tip.
  - **MERGED**: in the remote default. Count only.
  - **LOCAL IN DEFAULT**: in the local default, not in the remote default. Goes with the default-branch push.
  - **ON REMOTE**: `git ls-remote --heads <destination>` lists the same branch name at the same SHA, yet the branch is in neither default.
  - **LOCAL ONLY**: everything else. These are the push candidates. Their commit count is `git rev-list --count <sha> --not <tip SHAs from git ls-remote --heads <destination>>`, because a remote-tracking ref can outlive a branch deleted on the remote. It is 0 for a new branch name on commits that are already on the remote.
- Default branch states: "ahead, fast-forward" (remote tip is an ancestor of the local tip) and "diverged" (neither tip is an ancestor of the other, keeps its local-only commit count). Test with `git merge-base --is-ancestor`.
- For each worktree from `git worktree list`, run `git -C <path>` to count the uncommitted files. Note a detached HEAD only if `git -C <path> rev-list --count HEAD --not --branches --remotes` is above 0.

Done when every local branch has exactly one category.

## 2. Overview and release

Show a numbered table `No. | Branch | Topic | Commits (count, short tip) | Status` for LOCAL ONLY, LOCAL IN DEFAULT and ON REMOTE, plus a row for the default branch when its local tip differs from the remote default. Its status is "ahead, fast-forward" when the remote tip is an ancestor of the local tip, and "diverged" with its local-only count when neither tip is an ancestor of the other. Below it, one line each for SPECIAL branches, uncommitted worktrees and detached HEADs. If nothing is LOCAL ONLY and the default branch is neither ahead nor diverged, say "Nothing to push." and end here. If the request only asks what is local, show the overview and end here without the question.

Only LOCAL ONLY entries and a fast-forwardable default branch can be released. Rows for LOCAL IN DEFAULT, ON REMOTE and a diverged default are information: if the user selects one, explain why nothing is pushed for it.

Otherwise ask the user once, with up to three answers. Use the tool's choice buttons where it has them, otherwise ask in text. This step pushes nothing.

- "Push all (N branches, plus a fast-forward of the default)": name the real branch count, the commit count and the default fast-forward if there is one.
- "Push only this one": offer it only when there is more than one entry to push. The user names the entry by its number or its exact branch name from the table.
- "Stop".

Rules for the answers:

- An explicit "push everything" in the request is the first answer. Show the table, skip the question and go on to step 3, unless the push URLs call for the question.
- If the user wants to decide per branch, ask for each releasable entry in table order, the default branch included, with the commit count and tip, and offer "next", "all remaining" and "stop".
- "Stop" ends every write at once. Anything not released stays unpushed.
- If the host cannot collect an answer, show the overview, push nothing and name the answer you wait for.

## 3. Branch pushes

Push each released LOCAL ONLY entry with the exact inspected SHA: `git push --no-follow-tags --recurse-submodules=no origin <sha>:refs/heads/<branch>`. Before each push, recheck the full URL set and require approval for every destination. At each destination, read the current remote tip with `git ls-remote --heads <destination>`, check how many commits the push carries and read their subject lines. If the branch does not exist on the remote yet, the push creates it. If it exists and its tip is not an ancestor of the SHA, skip the branch and report it. Skip the entire branch if any destination fails preflight. After each push, even on failure, verify the exact ref and SHA separately at every destination. Report partial success per endpoint. Never retry automatically.

If a push fails, report the sanitized first error line and go on to the next entry. After a hook failure, leave the hook alone and never use `--no-verify`. After an auth or network error, stop all pushes.

Done when every released entry is pushed, rejected or skipped.

## 4. Default branch

Run this step only when the user released the default branch: with "Push all", an explicit "push everything", or "Push only this one" naming the default. Recheck the approved URL set. Apply the same preflight and partial failure rules as step 3. Compare the local and remote default tips again with a fresh `git ls-remote --heads <destination>`. Push only when the remote tip is an ancestor of the local default tip: `git push --no-follow-tags --recurse-submodules=no origin <sha>:refs/heads/<default>`. Before pushing, state the commit count and up to 10 subject lines. Then verify the actual remote tip with `git ls-remote --heads <destination>`. If the remote refuses the push because the default branch is protected, report it and suggest a pull request. If the branches diverge, explain it in two sentences and leave merge, rebase or cherry-pick to the user.

## 5. Report

Count a branch as pushed only when all approved destinations return the released SHA.

Run `git ls-remote --heads <destination>` for each destination, then write at most five lines: pushed, already on the remote before, on the remote but in no default branch (suggest a pull request or a merge into the default), still local only or uncommitted, skipped or rejected with the reason.

## Guardrails

Every push names an explicit SHA refspec and runs without force: no `--force`, no `--force-with-lease`, no `--all`, `--mirror` or `--tags`. Every push carries `--no-follow-tags --recurse-submodules=no`, so a `push.followTags` or `push.recurseSubmodules` setting sends no tags and no submodule commits. Uncommitted work, `backup/*` branches and detached HEADs are reported and left as they are. Apart from the fetch and the released pushes, the run makes no commit, merge, rebase, reset, cherry-pick, stash, deletion or file change. A push may run the repository's hooks. They stay on. An entry that is unclear (its remote state cannot be verified, or the user's selection matches no single row) is skipped and named.
