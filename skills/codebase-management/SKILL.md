---
name: codebase-management
description: Clone, sync, branch, preflight, and clean up git repositories under codebases/ using read-only main checkouts and temporary worktrees. Use when reading, searching, or modifying external repositories.
---

# Codebase Management

Manage external git repositories under `<project-root>/codebases/`.

The main checkout (`codebases/<repo>/`) is a read-only copy of the default branch. Never edit, commit, or switch branches in it. Every change happens in a temporary git worktree, which is removed once the work is pushed.

Why: Branching or committing in the main checkout leaves it on an old feature branch, causing later tasks to read stale code without noticing.

## Directory Structure

```
codebases/
├── my-service/                                    # Main checkout: default branch, read-only
├── other-repo/                                    # Main checkout: default branch, read-only
└── worktrees/
    └── my-service--fix-login--20261218-143000/    # Temporary worktree for one branch
```

Base directory: `<project-root>/codebases/` (always relative to the current project root).

## Helper Script

Use [`scripts/repo.sh`](./scripts/repo.sh) for repository lifecycle operations instead of raw git commands. Run `scripts/repo.sh --help` or `scripts/repo.sh <command> --help` for usage, arguments, and exit codes.

**Stop:** If `repo.sh` exits with code `2` (refused), do not force, reset, or override git state. Report the affected path and refusal reason to the user.

## Workflows

### Reading a Repository

1. If `codebases/<repo>/` does not exist, clone it with `scripts/repo.sh clone <url>`.
2. Run `scripts/repo.sh sync codebases/<repo>` before reading files. A bare `git fetch` does not update files on disk.
3. Read and search inside `codebases/<repo>/`.

### Making Changes

1. If `codebases/<repo>/` does not exist, clone it with `scripts/repo.sh clone <url>`.
2. Create a worktree (works for both new branches and existing remote branches, such as addressing review feedback):

   ```bash
   WT="$(scripts/repo.sh worktree codebases/<repo> <branch>)"
   ```

3. Edit, test, and commit inside `"$WT"`.
4. Push with an explicit upstream:

   ```bash
   git -C "$WT" push -u origin HEAD
   ```

5. Check freshness before opening a pull/merge request or reporting ready:

   ```bash
   scripts/repo.sh preflight "$WT" [target-branch]
   ```

   If behind, rebase or merge the target branch in `"$WT"`, re-test, push, and re-run `preflight`.
6. Open or update the pull/merge request.
7. Clean up from outside `"$WT"`:

   ```bash
   scripts/repo.sh cleanup "$WT"
   ```

   If the work will continue in a later session, keep the worktree and tell the user its path and branch.

### Auditing Repositories

Run `scripts/repo.sh status codebases` to inspect checkouts and find forgotten worktrees or dirty main checkouts.

## Rules

- Never edit, branch, or commit in a main checkout (`codebases/<repo>/`).
- Never bypass a `repo.sh` refusal (exit `2`) with `--force`, `reset --hard`, or `branch -D`.
- Always run `sync` before reading a repository; never assume files on disk match the remote after a bare `git fetch`.
- Always push new branches with `git push -u origin HEAD`, never a bare `git push`.
- Never push directly to the default branch or commit onto someone else's feature branch without confirmation.
- Never store notes, plans, or investigation files inside `codebases/`; use `workspace-management` instead.
- Clean up worktrees in the same session, or explicitly report the kept worktree path and branch to the user.
