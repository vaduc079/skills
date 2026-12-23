---
name: codebase-management
description: Clone, sync, branch, preflight, and clean up external git repositories under codebases/ using read-only main checkouts and temporary worktrees. Use when reading, searching, or modifying external repositories.
---

# Codebase Management

Manage external git repositories under `<project-root>/codebases/` so reading always reflects the latest default branch and edits stay isolated.

## Core Invariant

```
codebases/
├── <repo>/                                    # Main checkout: default branch, read-only
└── worktrees/
    └── <repo>--<branch>--YYYYMMDD-HHMMSS/     # Temporary worktree for one branch
```

Never edit, branch, or commit inside a main checkout (`codebases/<repo>/`). Doing so leaves it on a stale feature branch for later tasks. All changes happen in a temporary worktree under `codebases/worktrees/`.

## Helper Script

Use [`scripts/repo.sh`](./scripts/repo.sh) for repository lifecycle operations (`clone`, `sync`, `worktree`, `preflight`, `cleanup`, `status`) instead of raw git commands. Run `scripts/repo.sh --help` or `scripts/repo.sh <command> --help` for usage and exit codes.

**Stop:** If `repo.sh` exits with code `2` (refused), never override or force git state (`--force`, `reset --hard`, `branch -D`). Report the affected path and refusal reason to the user.

## Workflows

- **Reading a repository:** Clone if missing (`scripts/repo.sh clone <url>`), run `scripts/repo.sh sync codebases/<repo>` before reading (a bare `git fetch` does not update working files), then inspect inside `codebases/<repo>/`.
- **Making changes:** Clone if missing, create a worktree with `WT="$(scripts/repo.sh worktree codebases/<repo> <branch>)"` (works for new or existing remote branches), make and test changes inside `"$WT"`, and push with an explicit upstream (`git -C "$WT" push -u origin HEAD`). Never push directly to the default branch or commit onto someone else's feature branch without confirmation.
- **Checking freshness:** Before opening a PR or reporting ready, run `scripts/repo.sh preflight "$WT" [target-branch]`. If behind, rebase or merge the target branch in `"$WT"`, re-test, push, and re-run `preflight`.
- **Cleaning up:** From outside `"$WT"`, run `scripts/repo.sh cleanup "$WT"`. If work will continue in a later session, keep the worktree and report its path and branch to the user.
- **Auditing checkouts:** Run `scripts/repo.sh status codebases` to spot dirty main checkouts or forgotten worktrees.

Keep notes, plans, and investigation files out of `codebases/`; use `workspace-management` instead.
