---
name: catch-up
description: Check whether an old session, task, branch, PR, or workspace is still needed, then either drop and clean it up or bring it up to date and summarize it. Use when the user says "catch up", "catch me up", or asks where an old task stands.
---

# Catch Up

Get the user back into flow on an old task with minimal cognitive load, or clear it out cleanly if the work is no longer needed.

A "catch up" request authorizes closing this task's own PRs/MRs and obsolete issues we opened, rebasing our branch and pushing with `--force-with-lease`, and cleaning up task-started resources and disposable worktrees.

## Check Whether the Work Is Still Needed

Sync the default branch (via `codebase-management`), check live PR/MR and issue state, and read any linked workspace notes (via `workspace-management`):

- Was our PR/MR already merged or closed?
- Does the problem still exist on the default branch, or was it fixed, removed, or obsoleted by newer architecture?
- Is a teammate already further along with a merged fix or a further-along open PR/MR?
- Is the work still significant enough to deserve the user's attention?

Choose DROP only when the evidence is clear. Choose CONTINUE when the work is still needed or dropping is a borderline call.

## Drop

Close, hand off, clean up, and leave a brief receipt:

- Close: close this task's open PR(s)/MR(s) and obsolete issues we opened with a one-line reason. If closing in favor of a teammate's open PR/MR, leave the shared bug or feature issue open for theirs to close.
- Teammate handoff: if closing in favor of a teammate's open PR/MR, draft a short comment linking ours and asking them to let the user know if theirs will not merge, then ask before posting.
- Clean up: stop task-started processes and temporary resources (dev servers, watchers, tunnels, temp databases or branches) strictly by recorded handle (task ID, PID after checking its command line, database or branch name), never by port, process name, or pattern. Clean up disposable worktrees via `codebase-management`. Leave shared data, unhandled items, and uncommitted user edits untouched and note them.
- Receipt: if a workspace exists, update its status via `workspace-management` without archiving it yet. Report what was closed, cleaned up, or left untouched; on any failure, report the blocker clearly.

## Continue

Bring the branch up to date if safe, then deliver a 15-second summary:

- Conceptual conflict check: inspect default-branch changes since divergence for changed APIs, broken invariants, or deleted and moved paths. A clean rebase does not prove the implementation still fits.
- Rewrite gate: if the goal still holds but the implementation no longer fits, stop before pushing and describe the smallest credible rewrite in the summary.
- Rebase and verify: rebase onto the freshly fetched base (use a disposable worktree via `codebase-management` if the active one has uncommitted user edits, leaving dirty edits untouched), verify intent with `git range-diff`, run focused checks for the touched area, and push with `--force-with-lease` pinned to the pre-rebase remote head SHA. With no PR/MR yet, rebase a clean local branch onto the latest base and leave dirty edits untouched.
- Summary: a 15-second scan, with no commit logs or diff play-by-play:
  - What this is: one sentence on the problem and why it still matters.
  - Where it's at: PR/MR, issue, or workspace link, what is built, rebase or rework status, and live CI or review state.
  - What's left: 1 to 3 bullets on actual blockers or remaining work.
  - Next step: one concrete action or decision, recommendation first.
