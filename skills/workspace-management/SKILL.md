---
name: workspace-management
description: Create, check, resume, update, or archive persistent workspaces under workspace/ before starting or continuing a topic.
---

# Workspace Management

Keep persistent notes, scripts, analysis, and artifacts for a topic organized under `<project-root>/workspace/` so future sessions can resume cleanly.

## Layout

```
workspace/
├── YYYY-MM-DD-<kebab-case-topic>/   # One live workspace per topic
│   ├── context.md                   # Living index: goal, status, decisions, open items, links
│   ├── <focused-note>.md            # Deep dives, plans, scripts, logs
│   └── <sub-topic>/                 # Optional nested folder with its own context.md
└── archives/                        # Read-only archived workspaces
```

## Starting and Maintaining a Workspace

- Reuse an existing workspace for the same topic instead of creating duplicates. Never place workspace notes in the project root or inside `codebases/`.
- Use `context.md` as a living index, not a wall of details. Keep substantial findings, scripts, and plans in separate focused files, and update `context.md` whenever status, decisions, or open items change (including after verifying or committing work).
- Link sibling files with clickable relative markdown links (`[gap-analysis.md](./gap-analysis.md)`), not bare filenames.
- When a sub-topic grows its own cluster of files, group them in a subfolder with its own `context.md` and link the parent `context.md` to that child index.

## Resuming a Topic

- Search live folders under `workspace/` first; check `workspace/archives/` only if nothing matches (`workspace/` is typically gitignored, so list directories directly rather than relying on gitignore-filtered search).
- Read the root `context.md` first, drill down only into the relevant folders and notes, and briefly recap prior findings for the user.
- Archives are read-only — never write to `workspace/archives/`. If an archived topic becomes active again, create a new live workspace and link back to the archive for context.

## Archiving

- Confirm the archiving criteria with the user before moving anything (e.g., inactivity window, date prefix, or completed status).
- Exclude git-tracked workspaces (`git ls-files workspace/`), and move matching untracked folders into `workspace/archives/`.
