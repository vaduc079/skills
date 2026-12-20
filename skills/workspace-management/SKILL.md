---
name: workspace-management
description: "Create, check, or resume a workspace in `workspace/` before starting or continuing a topic, and keep workspace updated."
---

# Workspace Management Skill

Workspaces are persistent folders for notes, scripts, analysis, and artifacts produced during a task or investigation.

## Directory Structure

```
workspace/
├── YYYY-MM-DD-task-name/        # Live workspace
│   ├── context.md               # Root index: goal, current status, folders, key docs, open items
│   ├── <page>.md                # Workspace-wide pages (scripts, logs, notes, etc.)
│   ├── <folder>/                # One sub-topic, component, or workstream
│   │   ├── context.md           # Folder index: scope, status, pages, open items for this folder
│   │   ├── <page>.md
│   │   └── <folder>/            # Nest further when a sub-topic grows its own set of pages
│   │       ├── context.md
│   │       └── <page>.md
│   └── ...
└── archives/
    └── YYYY-MM-DD-task-name/    # Archived (read-only) workspaces
        └── context.md
```

**Base directory:** `<project-root>/workspace/` (always relative to the current project root)

```bash
# Run from project root
WORKSPACE_DIR="$(pwd)/workspace"
mkdir -p "$WORKSPACE_DIR"
```

### Archives subfolder

`workspace/archives/` holds workspaces that are too old or no longer actively used. Archives are **read-only** — never update or write to them. If an archived workspace becomes relevant again, create a new live workspace and reference the archived one for context.

---

## Creating a Workspace

When starting a new task or investigation:

1. Pick a short, descriptive name: `YYYY-MM-DD-<kebab-case-topic>` (use current date)
2. Create the folder and `context.md`
3. Write an initial `context.md` entry capturing:
   - the goal
   - current status
   - key documents in the workspace
   - open questions / next steps

---

## Using a Workspace

`context.md` is a workspace index. Update it **throughout the task** as findings emerge. Use it to:

- Summarize discoveries at a high level
- Link to detailed notes and artifacts using **relative markdown links** so they are clickable in editors
- Note decisions made and why
- Track current status, open questions, and next steps

**Always use relative markdown links when referencing other workspace files** - never bare filenames:

```markdown
<!-- Good: clickable links -->
- [gap-analysis.md](./gap-analysis.md)
- [system-flow.md](./system-flow.md)
- [queries.sql](./queries.sql)

<!-- Bad: not clickable -->
- gap-analysis.md
- See system-flow.md for details
```

Do not keep all detailed findings in `context.md`. Put substantial investigation details into separate focused files, for example:

- [`current-state.md`](./current-state.md)
- [`system-flow.md`](./system-flow.md)
- [`gap-analysis.md`](./gap-analysis.md)
- [`operational-notes.md`](./operational-notes.md)
- [`technical-plan.md`](./technical-plan.md)
- [`queries.sql`](./queries.sql)
- [`logs.txt`](./logs.txt)

Other files (scripts, logs, analysis output, detailed notes, anything you need when working on the task) live alongside the `context.md` of the folder they belong to.

### Folders and nested `context.md`

Group pages by sub-topic into folders. Every folder, including the root, has its own `context.md` indexing only that folder.

- Create a folder when a sub-topic has 3+ pages; otherwise keep pages in the parent
- A parent links to each child folder's `context.md` with a one-line summary, never to the child's pages
- Update the nearest `context.md`; touch the parent only when the folder's summary or status changes

```markdown
<!-- context.md -->
- [payments/](./payments/context.md) — payment-method migration; implementing

<!-- payments/context.md -->
Parent: [../context.md](../context.md)
- [technical-plan.md](./technical-plan.md) — migration plan
```

---

## Resuming a Workspace (New Session)

When the user resumes work on a topic or task:

1. **Check live workspaces first** — always search `workspace/` before `workspace/archives/`:

   ```bash
   # List all live workspace folders (preferred)
   fd --type d --max-depth 1 --no-ignore-parent . workspace/

   # Filter by date prefix or topic keyword
   fd --type d --max-depth 1 --no-ignore-parent '2026-04' workspace/

   # Fallback if fd is unavailable
   ls workspace/ | grep '2026-04'
   ```

   > **Note:** Do NOT use `Glob: workspace/**` — Glob matches files only (not directories) and truncates results at ~100 entries.

2. **If not found in live workspaces**, check archives:

   ```bash
   fd --type d --max-depth 1 --no-ignore-parent . workspace/archives/
   ```

3. **If found** — read the root `context.md` first before doing anything else
4. **Navigate down only where relevant** — read the `context.md` of folders that matter, then only the relevant pages
5. **Brief the user** on prior findings: "I found a previous session on this — here's what we covered: ..."
6. If resuming from an **archived** workspace, create a new live workspace and carry forward relevant context — do not write back to the archive

---

## Archiving Workspaces

When the user asks to clean up or archive workspaces:

1. **Confirm the condition** with the user before moving anything — e.g. "not modified in the last 2 weeks", "not accessed in the last month". Never archive without an agreed condition.
2. **Identify candidates** by inspecting the live workspaces against the agreed condition. The method depends on the condition:

   - **Time-based** (e.g. not modified/accessed in last N days): use `stat` to get mtime/atime per folder

     ```bash
     cd workspace
     for d in */; do
       d="${d%/}"
       [[ "$d" == "archives" ]] && continue
       mtime=$(stat -f "%Sm" -t "%Y-%m-%d" "$d")
       atime=$(stat -f "%Sa" -t "%Y-%m-%d" "$d")
       echo "$mtime|$atime|$d"
     done | sort
     ```

   - **Name/date-based** (e.g. workspaces from a specific month): filter by folder name prefix
   - **Content-based** (e.g. status marked as done in `context.md`): read each `context.md` and check the status field
   - **Other conditions**: adapt the inspection approach to match what the user described

3. **Exclude git-tracked workspaces** — check with `git ls-files workspace/` and skip any that appear
4. **Move** matching workspaces to `workspace/archives/`; leave git-tracked ones in place

---

## Rules

- Never create workspace files in the root directory or in `codebases/`
- One workspace per topic — don't create duplicates; reuse and append
- Keep `context.md` as the workspace index and navigation file
- Update `context.md` whenever status, decisions, or open items change—including after verifying or committing work
- Keep detailed findings in separate focused documents, not in `context.md`
- Every folder has its own `context.md`; a parent links to the child `context.md`, not its pages
- Archives are read-only — never write to `workspace/archives/`; create a new live workspace instead
- Always search live workspaces before archives when resuming
- Never archive without confirming the condition with the user first
