---
name: codebase-management
description: Use when cloning a Git repository into codebases/ or reading, searching, or changing code there. Sync the main checkout before reading and make changes in a temporary worktree.
---

# Codebase Management

Keep `<project-root>/codebases/<repo>/` on the default branch for reading. Make all edits in a temporary worktree.

## Core Invariant

```
codebases/
├── <repo>/                                    # Main checkout: default branch, read-only
└── worktrees/
    └── <repo>--<branch>--YYYYMMDD-HHMMSS/     # Temporary worktree for one branch
```

Never edit, branch, or commit inside a main checkout (`codebases/<repo>/`). Doing so leaves it on a stale feature branch for later tasks. All changes happen in a temporary worktree under `codebases/worktrees/`.

Never use `git stash`. All worktrees in the same repository share the stash, so `git stash pop` can apply another task's changes.

## Helper Script

Use [`scripts/repo.sh`](./scripts/repo.sh) for repository lifecycle operations (`clone`, `sync`, `worktree`, `install-deps`, `preflight`, `cleanup`, `status`) instead of raw git commands. Run `scripts/repo.sh --help` or `scripts/repo.sh <command> --help` for usage and exit codes.

**Stop:** If `repo.sh` exits with code `2` (refused), never override or force git state (`--force`, `reset --hard`, `branch -D`). Report the affected path and refusal reason to the user.

## Workflows

- Reading a repository: clone if missing (`scripts/repo.sh clone <url>`), run `scripts/repo.sh sync codebases/<repo>` before reading (a bare `git fetch` does not update working files), then inspect inside `codebases/<repo>/`.
- Making changes: clone if missing, create a worktree with `WT="$(scripts/repo.sh worktree codebases/<repo> <branch>)"` (works for new or existing remote branches), make and test changes inside `"$WT"`, and push with an explicit upstream (`git -C "$WT" push -u origin HEAD`). Never push directly to the default branch or commit onto someone else's feature branch without confirmation.
- Installing npm dependencies: run `scripts/repo.sh install-deps "$WT"` instead of `npm ci` or reusing another worktree's `node_modules`.
- Checking freshness: before opening a PR or saying it's ready, run `scripts/repo.sh preflight "$WT" [target-branch]`. If your branch is behind the target, run the command it prints. Rerun the affected tests, push, then run `preflight` again.
- Cleaning up: from outside `"$WT"`, run `scripts/repo.sh cleanup "$WT"`. If work will continue in a later session, keep the worktree and report its path and branch to the user.
- Auditing checkouts: run `scripts/repo.sh status codebases` to spot dirty main checkouts or forgotten worktrees.

Keep notes, plans, and investigation files out of `codebases/`; use `workspace-management` instead.
