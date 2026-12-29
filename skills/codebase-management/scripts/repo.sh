#!/usr/bin/env bash
set -Eeuo pipefail

# Safe git worktree lifecycle helper for coding agents.
# Exit codes: 0 = ok, 1 = usage/environment error, 2 = refused for safety.

CURRENT_CMD=""
READ_HINT=""

on_err() {
  local code="$1" line="$2" cmd="$3"
  echo "error: unexpected failure (exit $code) at line $line: $cmd" >&2
  exit 1
}
trap 'on_err "$?" "$LINENO" "$BASH_COMMAND"' ERR

usage() {
  cat <<'EOF'
repo.sh - Safe git worktree lifecycle helper for coding agents

Usage:
  repo.sh <command> [args...]
  repo.sh help [command]
  repo.sh <command> --help

Commands:
  clone <url> [name-or-path]      Clone into codebases/<name> (prints repo path to stdout)
  sync <repo>                     Fetch and fast-forward a main checkout to the remote default branch
  worktree <repo> <branch>        Create a temporary worktree under codebases/worktrees/ (prints path to stdout)
  install-deps <worktree>         Install npm dependencies, reusing an earlier install if possible
  preflight <worktree> [target]   Check working tree cleanliness and ahead/behind status vs target branch
  cleanup <worktree>              Remove a worktree and its local branch once commits are safe on remote
  status [codebases-dir]          Read-only audit of main checkouts and active/prunable worktrees

Exit codes:
  0  Succeeded
  1  Usage or environment error
  2  Refused for safety (reason printed to stderr)
     On exit 2, NEVER force, reset, or bypass git state. Report the path and reason to the user.

Typical change workflow:
  repo.sh clone <url>
  WT="$(repo.sh worktree codebases/<repo> <branch>)"
  repo.sh install-deps "$WT"       # npm repositories only
  # edit, test, and commit inside "$WT"
  git -C "$WT" push -u origin HEAD
  repo.sh preflight "$WT" [target-branch]
  repo.sh cleanup "$WT"

Run 'repo.sh <command> --help' for command details, stdout format, and refusal conditions.
EOF
}

help_command() {
  case "${1:-}" in
    "")
      usage
      ;;
    clone)
      cat <<'EOF'
Usage: repo.sh clone <url> [name-or-path]

Clone a repository into codebases/<name> (or an explicit path if [name-or-path] contains '/').
Uses '--filter=blob:none --single-branch' and falls back to '--depth 1' if unsupported.

Stdout:
  Canonical path of the cloned repository (safe to capture in a variable).

Refuses (exit 2) when:
  - Target directory already exists.

Example:
  REPO="$(repo.sh clone git@github.com:org/my-service.git)"
EOF
      ;;
    sync)
      cat <<'EOF'
Usage: repo.sh sync <repo>

Fetch with '--prune', resolve the remote default branch (never assumes main/master),
and fast-forward the main checkout to it. If the main checkout was left on another
branch or detached HEAD whose commits are all confirmed on remote, switches back
to the default branch and deletes that local branch.

Refuses (exit 2) when:
  - <repo> is a linked worktree instead of a main checkout.
  - Working tree has uncommitted or untracked files.
  - Current branch or detached HEAD has commits not confirmed on remote.
  - Local default branch has unpushed commits or has diverged from origin.
  - Fetch fails or default branch cannot be determined.
sync fetches the default branch before checking for local changes or
unpushed commits. If either blocks the update, use the printed 'git show'
command to read a file from that branch without changing the checkout.

Example:
  repo.sh sync codebases/my-service
EOF
      ;;
    worktree)
      cat <<'EOF'
Usage: repo.sh worktree <repo> <branch>

Create a temporary worktree under <codebases>/worktrees/<repo>--<slug>--<timestamp>.
Tries 'sync' first; if sync refuses (e.g. dirty main checkout), still fetches fresh
remote refs directly. If <branch> exists on origin, checks it out tracking origin/<branch>.
Otherwise creates <branch> from the remote default branch with '--no-track' so a bare
'git push' cannot push to the default branch.

Stdout:
  Canonical path of the new worktree only (warnings/git logs go to stderr).

Refuses (exit 2) when:
  - <repo> is a linked worktree instead of a main checkout.
  - Local branch <branch> already exists (prints existing worktree path if checked out).
  - Origin cannot be contacted or fetched.

Example:
  WT="$(repo.sh worktree codebases/my-service feat/fix-login)"
EOF
      ;;
    install-deps)
      cat <<'EOF'
Usage: repo.sh install-deps <worktree>

Install npm dependencies. The first install runs 'npm ci' and keeps a copy in
<codebases>/.node-modules/. Later worktrees with the same dependencies, npm settings and
Node version clone that copy in seconds (macOS only).

Always runs 'npm ci' for repositories with workspaces or install scripts. Do not use it if a
dependency's install script reads project files.

Refuses (exit 2) when:
  - node_modules already exists.

Example:
  repo.sh install-deps "$WT"
EOF
      ;;
    preflight)
      cat <<'EOF'
Usage: repo.sh preflight <worktree> [target-branch]

Verify <worktree> is clean and up to date with [target-branch] (remote default branch if omitted).
Verifies the target branch exists on origin, fetches it, unshallows shallow clones if needed,
and prints source/target commits, push status, and ahead/behind counts without modifying files.

Refuses (exit 2) when:
  - Worktree has uncommitted or untracked changes.
  - Source branch is behind the target. Preflight prints a merge command
    if the source branch is on origin and a rebase command if it exists only locally.
  - Target branch name is invalid, deleted on origin, or fetch fails (freshness unknown).

Example:
  repo.sh preflight "$WT"
  repo.sh preflight "$WT" release/v2
EOF
      ;;
    cleanup)
      cat <<'EOF'
Usage: repo.sh cleanup <worktree>

Remove a temporary worktree, delete its local branch, and prune stale worktree metadata.
Run from outside <worktree>. Deletes only when commits are confirmed on remote (reachable
from remote default branch, exact match on same-named remote branch, or included in a merged
PR/MR via gh/glab when available). Fails closed on any git or CLI error.

Refuses (exit 2) when:
  - <worktree> is a main checkout.
  - Worktree has uncommitted or untracked files.
  - Commits in <worktree> are not confirmed on remote, or remote cannot be verified.

Example:
  repo.sh cleanup "$WT"
EOF
      ;;
    status)
      cat <<'EOF'
Usage: repo.sh status [codebases-dir]

Read-only audit of <codebases-dir> (defaults to 'codebases'). Lists main checkouts
that are off-default, detached, dirty, or behind origin/<default>, plus all active,
dirty, prunable, or unregistered worktrees. Never refuses (exits 0).

Example:
  repo.sh status codebases
EOF
      ;;
    *)
      die_usage "Unknown command: $1"
      ;;
  esac
}

die_usage() {
  echo "error: $*" >&2
  if [[ -n "$CURRENT_CMD" ]]; then
    echo "Run 'repo.sh $CURRENT_CMD --help' for usage." >&2
  else
    echo "Run 'repo.sh --help' for available commands." >&2
  fi
  exit 1
}

refuse() {
  echo "refused: $*" >&2
  [[ -z "$READ_HINT" ]] || echo "$READ_HINT" >&2
  echo "Do not force or bypass git state; report the affected path and reason to the user." >&2
  exit 2
}

canon_dir() {
  (cd "$1" 2>/dev/null && pwd -P)
}

require_checkout() {
  local path="$1"
  [[ -d "$path" ]] || die_usage "Directory does not exist: $path"
  local top
  top="$(git -C "$path" rev-parse --show-toplevel 2>/dev/null)" \
    || die_usage "Not a git working tree: $path"
  canon_dir "$top"
}

is_main_checkout() {
  local top="$1"
  [[ -d "$top/.git" ]]
}

# Fail closed: if git status itself fails, treat as dirty.
require_clean() {
  local top="$1"
  local label="$2"
  local status_out
  if ! status_out="$(git -C "$top" status --porcelain 2>/dev/null)"; then
    refuse "Could not check working tree status for $label: $top"
  fi
  if [[ -n "$status_out" ]]; then
    refuse "$label has uncommitted or untracked changes: $top"
  fi
}

# Lists the default branch and the given branches in one call, because connecting is slow.
list_remote() {
  local repo="$1"
  shift
  git -C "$repo" ls-remote --symref origin HEAD "$@"
}

# The listed_* helpers read list_remote output on stdin, and print nothing if there is no match.
listed_sha() {
  awk -v ref="refs/heads/$1" '$1 != "ref:" && $2 == ref { print $1; exit }'
}

listed_head_sha() {
  awk '$2 == "HEAD" { print $1; exit }'
}

# Skips the fetch if the tracking ref is already on the commit that origin listed.
fetch_branch_if_moved() {
  local repo="$1" branch="$2" remote_sha="$3"
  local tracked_sha
  tracked_sha="$(git -C "$repo" rev-parse --verify --quiet "refs/remotes/origin/$branch" || true)"
  [[ -n "$remote_sha" && "$tracked_sha" == "$remote_sha" ]] && return 0
  git -C "$repo" fetch origin "+refs/heads/${branch}:refs/remotes/origin/${branch}" >&2
}

query_remote_default_branch() {
  local repo="$1"
  local symref
  symref="$(list_remote "$repo" 2>/dev/null)" || return 1
  listed_default_branch <<<"$symref"
}

listed_default_branch() {
  awk '
    $1 == "ref:" && $3 == "HEAD" && index($2, "refs/heads/") == 1 {
      print substr($2, 12)
      exit
    }
  '
}

# Resolve default branch without assuming main/master:
# 1. local origin/HEAD (only if the target ref exists)
# 2. git remote set-head origin --auto
# 3. git ls-remote --symref origin HEAD
resolve_default_branch() {
  local repo="$1"
  local ref branch

  ref="$(git -C "$repo" symbolic-ref -q refs/remotes/origin/HEAD 2>/dev/null || true)"
  if [[ "$ref" == refs/remotes/origin/* ]] \
    && git -C "$repo" rev-parse --verify --quiet "$ref" >/dev/null 2>&1; then
    printf '%s\n' "${ref#refs/remotes/origin/}"
    return 0
  fi

  git -C "$repo" remote set-head origin --auto >/dev/null 2>&1 || true
  ref="$(git -C "$repo" symbolic-ref -q refs/remotes/origin/HEAD 2>/dev/null || true)"
  if [[ "$ref" == refs/remotes/origin/* ]] \
    && git -C "$repo" rev-parse --verify --quiet "$ref" >/dev/null 2>&1; then
    printf '%s\n' "${ref#refs/remotes/origin/}"
    return 0
  fi

  branch="$(query_remote_default_branch "$repo" || true)"
  if [[ -n "$branch" ]]; then
    printf '%s\n' "$branch"
    return 0
  fi

  return 1
}

# Keep single-branch fetch refspecs aligned if the remote renames its default branch.
sync_single_branch_refspec() {
  local repo="$1"
  local default_branch="$2"
  local refspecs count
  refspecs="$(git -C "$repo" config --get-all remote.origin.fetch 2>/dev/null || true)"
  count="$(printf '%s\n' "$refspecs" | awk 'NF { n++ } END { print n + 0 }')"
  if [[ "$count" -eq 1 && "$refspecs" == +refs/heads/*:refs/remotes/origin/* && "$refspecs" != *"*"* ]]; then
    local desired="+refs/heads/${default_branch}:refs/remotes/origin/${default_branch}"
    if [[ "$refspecs" != "$desired" ]]; then
      git -C "$repo" config remote.origin.fetch "$desired"
    fi
  fi
}

# Prints "<host> <owner/repo>" for SSH/HTTPS remote URLs; returns 1 for local paths.
parse_remote_host_and_path() {
  local url="$1"
  local rest host path

  case "$url" in
    https://*|http://*|ssh://*)
      rest="${url#*://}"
      rest="${rest#*@}"
      host="${rest%%/*}"
      path="${rest#*/}"
      host="${host%%:*}"
      ;;
    *@*:*)
      rest="${url#*@}"
      host="${rest%%:*}"
      path="${rest#*:}"
      ;;
    *)
      return 1
      ;;
  esac

  path="${path%/}"
  path="${path%.git}"
  [[ -n "$host" && -n "$path" && "$path" == */* ]] || return 1
  printf '%s %s\n' "$host" "$path"
}

is_merged_on_host() {
  local repo="$1"
  local branch="$2"
  local sha="$3"

  local remote_url parsed host repo_path
  remote_url="$(git -C "$repo" remote get-url origin 2>/dev/null || true)"
  parsed="$(parse_remote_host_and_path "$remote_url" || true)"
  if [[ -z "$parsed" ]]; then
    remote_url="$(git -C "$repo" config --get remote.origin.url 2>/dev/null || true)"
    parsed="$(parse_remote_host_and_path "$remote_url" || true)"
  fi
  [[ -n "$parsed" ]] || return 1
  host="${parsed%% *}"
  repo_path="${parsed#* }"

  local merged_shas
  case "$host" in
    github.com|*.github.com|*github*)
      command -v gh >/dev/null 2>&1 || return 1
      if [[ -n "$branch" ]]; then
        merged_shas="$(gh pr list --repo "${host}/${repo_path}" --state merged --head "$branch" --json headRefOid --jq '.[].headRefOid')" || return 1
      else
        merged_shas="$(gh pr list --repo "${host}/${repo_path}" --state merged --search "$sha" --json headRefOid --jq '.[].headRefOid')" || return 1
      fi
      ;;
    gitlab.com|*.gitlab.com|*gitlab*)
      command -v glab >/dev/null 2>&1 || return 1
      local encoded_path endpoint json
      encoded_path="${repo_path//\//%2F}"
      if [[ -n "$branch" ]]; then
        endpoint="projects/${encoded_path}/merge_requests?state=merged&source_branch=${branch}"
      else
        endpoint="projects/${encoded_path}/merge_requests?state=merged"
      fi
      json="$(GITLAB_HOST="$host" glab api "$endpoint")" || return 1
      # `|| exit 1` keeps bash 3.2 from firing the ERR trap inside the substitution.
      if command -v jq >/dev/null 2>&1; then
        merged_shas="$(printf '%s' "$json" | jq -r '.[].sha // empty' 2>/dev/null || exit 1)" || return 1
      elif command -v python3 >/dev/null 2>&1; then
        merged_shas="$(printf '%s' "$json" | python3 -I -c '
import json, sys
for mr in json.load(sys.stdin):
    print(mr.get("sha") or "")
' 2>/dev/null || exit 1)" || return 1
      else
        return 1
      fi
      ;;
    *)
      return 1
      ;;
  esac

  if grep -Fxq "$sha" <<<"$merged_shas"; then
    return 0
  fi

  # Commits added on the host (such as an applied suggestion) leave the worktree behind the
  # merged head. That head can still be fetched by SHA after the branch is deleted.
  [[ -n "$branch" ]] || return 1
  local merged_sha
  for merged_sha in $merged_shas; do
    [[ "$merged_sha" =~ ^[0-9a-f]{40,64}$ ]] || continue
    if git -C "$repo" fetch -q origin "$merged_sha" 2>/dev/null \
      && git -C "$repo" merge-base --is-ancestor "$sha" "$merged_sha" 2>/dev/null; then
      return 0
    fi
  done
  return 1
}

# Returns 0 only when commits up to $sha are positively confirmed on the remote.
# Any git or CLI failure fails closed (returns 1).
is_commit_on_remote() {
  local repo="$1"
  local branch="$2"
  local sha="$3"
  local default_branch="$4"

  # 1. Reachable from remote default branch.
  if git -C "$repo" rev-parse --verify --quiet "refs/remotes/origin/$default_branch" >/dev/null 2>&1 \
    && git -C "$repo" merge-base --is-ancestor "$sha" "refs/remotes/origin/$default_branch" 2>/dev/null; then
    return 0
  fi

  # 2. Same-named remote branch points to the exact same commit.
  if [[ -n "$branch" ]]; then
    local remote_out remote_sha
    if remote_out="$(git -C "$repo" ls-remote --heads origin "refs/heads/$branch" 2>/dev/null)"; then
      remote_sha="$(printf '%s\n' "$remote_out" | awk -v ref="refs/heads/$branch" '$2 == ref { print $1; exit }')"
      if [[ -n "$remote_sha" && "$remote_sha" == "$sha" ]]; then
        return 0
      fi
    fi
  fi

  # 3. Merged PR/MR on remote host whose head is or contains this commit (squash merges).
  if is_merged_on_host "$repo" "$branch" "$sha"; then
    return 0
  fi

  return 1
}

find_branch_worktree() {
  local repo="$1"
  local branch="$2"
  git -C "$repo" worktree list --porcelain 2>/dev/null | awk -v target="refs/heads/$branch" '
    $1 == "worktree" { wt = substr($0, 10) }
    $1 == "branch" && $2 == target { print wt; exit }
  '
}

slugify_branch() {
  local slug
  slug="$(printf '%s' "$1" | tr -cs 'A-Za-z0-9._-' '-' | sed 's/^-*//; s/-*$//' | cut -c1-40)"
  printf '%s\n' "${slug:-branch}"
}

cmd_clone() {
  [[ $# -ge 1 && $# -le 2 ]] || die_usage "clone requires <url> [name-or-path]"
  local url="$1"
  local target

  if [[ $# -eq 2 ]]; then
    if [[ "$2" == */* ]]; then
      target="$2"
    else
      target="codebases/$2"
    fi
  else
    local derived="${url%/}"
    derived="${derived##*/}"
    derived="${derived%.git}"
    [[ -n "$derived" ]] || die_usage "Could not derive repo name from URL: $url"
    target="codebases/$derived"
  fi

  if [[ -e "$target" ]]; then
    refuse "Target directory already exists: $target"
  fi

  mkdir -p "$(dirname "$target")"

  # Prefer blobless partial clone (fast + full commit graph); fall back to shallow clone.
  if ! git clone --filter=blob:none --single-branch "$url" "$target" >&2; then
    rm -rf "$target"
    if ! git clone --depth 1 "$url" "$target" >&2; then
      rm -rf "$target"
      die_usage "Failed to clone repository: $url"
    fi
  fi

  git -C "$target" remote set-head origin --auto >/dev/null 2>&1 || true
  canon_dir "$target"
}

cmd_sync() {
  [[ $# -eq 1 ]] || die_usage "sync requires <repo>"
  local top
  top="$(require_checkout "$1")"
  is_main_checkout "$top" || refuse "sync must be run on a main checkout, not a worktree: $top"

  # List and fetch at the same time.
  local listing_file remote_listing fetched=true
  listing_file="$(mktemp "${TMPDIR:-/tmp}/repo-sh.XXXXXX")"
  list_remote "$top" >"$listing_file" 2>/dev/null &
  local listing_pid=$!
  git -C "$top" fetch --prune origin >&2 || fetched=false
  wait "$listing_pid" || true
  remote_listing="$(<"$listing_file")"
  rm -f "$listing_file"

  local remote_default default_branch
  remote_default="$(listed_default_branch <<<"$remote_listing")"
  if [[ -n "$remote_default" ]]; then
    sync_single_branch_refspec "$top" "$remote_default"
    default_branch="$remote_default"
  elif [[ "$fetched" == true ]]; then
    # The local origin/HEAD can be out of date.
    git -C "$top" remote set-head origin --auto >/dev/null 2>&1 || true
    default_branch="$(resolve_default_branch "$top")" \
      || refuse "Could not determine remote default branch for: $top"
  else
    refuse "Failed to fetch from origin: $top"
  fi

  # Needed when a single-branch clone's old default branch is gone from origin.
  if ! fetch_branch_if_moved "$top" "$default_branch" "$(listed_head_sha <<<"$remote_listing")"; then
    refuse "Failed to fetch origin/$default_branch for: $top"
  fi
  git -C "$top" remote set-head origin "$default_branch" >/dev/null 2>&1 || true

  # Fetch first so git show can read the latest commit even if the checkout is dirty.
  # Escape paths and branch names with %q because they can contain shell metacharacters.
  printf -v READ_HINT 'Read a file from the fetched default branch. Replace <path> with its path from the repository root.\n  git -C %q show %q:<path>' \
    "$top" "origin/$default_branch"
  require_clean "$top" "Main checkout"

  local current_branch head_sha
  current_branch="$(git -C "$top" symbolic-ref --short -q HEAD 2>/dev/null || true)"
  head_sha="$(git -C "$top" rev-parse HEAD)"

  if [[ "$current_branch" == "$default_branch" ]]; then
    # Verify HEAD has no unpushed commits before fast-forwarding; merge --ff-only alone
    # exits 0 ("Already up to date") when local HEAD is ahead of origin/$default_branch.
    if ! git -C "$top" merge-base --is-ancestor HEAD "refs/remotes/origin/$default_branch" 2>/dev/null; then
      refuse "Default branch '$default_branch' has diverged or has unpushed commits in: $top"
    fi
    if ! git -C "$top" merge --ff-only "refs/remotes/origin/$default_branch" >&2; then
      refuse "Default branch '$default_branch' could not fast-forward to origin/$default_branch in: $top"
    fi
  else
    if ! is_commit_on_remote "$top" "$current_branch" "$head_sha" "$default_branch"; then
      if [[ -n "$current_branch" ]]; then
        refuse "Branch '$current_branch' has commits not confirmed on remote in: $top"
      else
        refuse "Detached HEAD ($head_sha) has commits not confirmed on remote in: $top"
      fi
    fi

    if git -C "$top" show-ref --verify --quiet "refs/heads/$default_branch"; then
      if ! git -C "$top" merge-base --is-ancestor "refs/heads/$default_branch" "refs/remotes/origin/$default_branch" 2>/dev/null; then
        refuse "Local branch '$default_branch' has diverged from origin/$default_branch in: $top"
      fi
      git -C "$top" checkout "$default_branch" >&2
      git -C "$top" merge --ff-only "refs/remotes/origin/$default_branch" >&2
    else
      git -C "$top" checkout -b "$default_branch" --track "refs/remotes/origin/$default_branch" >&2
    fi

    if [[ -n "$current_branch" ]]; then
      git -C "$top" branch -D "$current_branch" >&2
    fi
  fi

  local short_sha
  short_sha="$(git -C "$top" rev-parse --short HEAD)"
  echo "Synced $(basename "$top") on $default_branch ($short_sha)"
}

cmd_worktree() {
  [[ $# -eq 2 ]] || die_usage "worktree requires <repo> <branch>"
  local top branch
  top="$(require_checkout "$1")"
  branch="$2"

  is_main_checkout "$top" || refuse "worktree must be run against a main checkout, not a worktree: $top"
  git check-ref-format --branch "$branch" >/dev/null 2>&1 || die_usage "Invalid branch name: $branch"

  # List while the sync runs.
  local listing_file remote_listing
  listing_file="$(mktemp "${TMPDIR:-/tmp}/repo-sh.XXXXXX")"
  list_remote "$top" "refs/heads/$branch" >"$listing_file" &
  local listing_pid=$!

  # Try syncing main checkout first; if it refuses, continue using remote refs directly.
  if ! ( cmd_sync "$top" ) >&2; then
    echo "warning: could not sync main checkout ($top); continuing from remote" >&2
  fi
  local listed=true
  wait "$listing_pid" || listed=false
  remote_listing="$(<"$listing_file")"
  rm -f "$listing_file"

  if git -C "$top" show-ref --verify --quiet "refs/heads/$branch"; then
    local existing_wt
    existing_wt="$(find_branch_worktree "$top" "$branch")"
    if [[ -n "$existing_wt" ]]; then
      refuse "Local branch '$branch' already exists (checked out at: $existing_wt)"
    fi
    refuse "Local branch '$branch' already exists in: $top"
  fi

  [[ "$listed" == true ]] || refuse "Failed to contact origin for: $top"
  local remote_branch_sha
  remote_branch_sha="$(listed_sha "$branch" <<<"$remote_listing")"

  local codebases_dir repo_name slug ts wt_dir wt_path suffix
  codebases_dir="$(dirname "$top")"
  repo_name="$(basename "$top")"
  slug="$(slugify_branch "$branch")"
  ts="$(date +%Y%m%d-%H%M%S)"
  wt_dir="$codebases_dir/worktrees"
  mkdir -p "$wt_dir"

  wt_path="$wt_dir/${repo_name}--${slug}--${ts}"
  suffix=1
  while [[ -e "$wt_path" ]]; do
    wt_path="$wt_dir/${repo_name}--${slug}--${ts}-${suffix}"
    suffix=$((suffix + 1))
  done

  if [[ -n "$remote_branch_sha" ]]; then
    if ! fetch_branch_if_moved "$top" "$branch" "$remote_branch_sha"; then
      refuse "Failed to fetch remote branch origin/$branch"
    fi
    git -C "$top" worktree add -b "$branch" --no-track "$wt_path" "refs/remotes/origin/$branch" >&2
    # Set upstream explicitly so tracking works even on --single-branch clones.
    git -C "$wt_path" config "branch.${branch}.remote" origin
    git -C "$wt_path" config "branch.${branch}.merge" "refs/heads/${branch}"
  else
    local default_branch
    default_branch="$(listed_default_branch <<<"$remote_listing")"
    [[ -n "$default_branch" ]] || default_branch="$(resolve_default_branch "$top" || true)"
    [[ -n "$default_branch" ]] || refuse "Could not determine remote default branch for: $top"
    if ! fetch_branch_if_moved "$top" "$default_branch" "$(listed_head_sha <<<"$remote_listing")"; then
      refuse "Failed to fetch origin/$default_branch"
    fi
    # --no-track prevents a bare `git push` from targeting the default branch.
    git -C "$top" worktree add -b "$branch" --no-track "$wt_path" "refs/remotes/origin/$default_branch" >&2
  fi

  canon_dir "$wt_path"
}

# Copy-on-write clone of a whole directory: all or nothing, and much faster than `cp -cR`,
# which works file by file. Fails if the target exists or the system is not macOS.
clone_dir() {
  # -I: do not import modules from the repository.
  python3 -I -c '
import ctypes, os, sys
source, target = map(os.fsencode, sys.argv[1:])
sys.exit(ctypes.CDLL(None).clonefile(source, target, 0) != 0)
' "$1" "$2" 2>/dev/null
}

cmd_install_deps() {
  [[ $# -eq 1 ]] || die_usage "install-deps requires <worktree>"
  local top
  top="$(require_checkout "$1")"
  [[ -f "$top/package-lock.json" ]] || die_usage "install-deps supports npm only, and there is no package-lock.json in: $top"
  if [[ -e "$top/node_modules" || -L "$top/node_modules" ]]; then
    refuse "node_modules already exists in: $top"
  fi
  cd "$top"

  # Workspaces and install scripts can write outside the root node_modules.
  local is_cloneable
  is_cloneable="$(node -p '
    const { workspaces, scripts = {} } = JSON.parse(fs.readFileSync("package.json", "utf8"));
    !workspaces && !scripts.preinstall && !scripts.install && !scripts.postinstall
  ')"
  if [[ "$is_cloneable" != true ]]; then
    npm ci --no-audit >&2
    echo "Installed with npm ci (workspaces or install scripts, so no copy is kept)"
    return 0
  fi

  # Not inside .git, where agent sandboxes can rename symlinks.
  local store inputs kept
  store="$(dirname "$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")")/.node-modules"
  # What decides the result of `npm ci`.
  inputs="$(
    {
      node -p 'process.version + process.arch'
      npm config get omit ignore-scripts
      git show HEAD:.npmrc 2>/dev/null || true # The working copy can hold credentials.
      cat package.json package-lock.json
    } | git hash-object --stdin
  )"
  kept="$store/$inputs"

  if clone_dir "$kept" "$top/node_modules"; then
    touch "$kept"
    npm run --silent --if-present prepare >&2 # `npm ci` runs this too.
    echo "Cloned node_modules from $kept"
    return 0
  fi

  npm ci --no-audit >&2
  mkdir -p "$store"
  # Remove copies unused for 14 days. Rename first, so a partial deletion is never reused.
  find "$store" -mindepth 1 -maxdepth 1 -mtime +14 -exec sh -c 'mv "$1" "$1.old" && rm -rf "$1.old"' _ {} \; >&2
  if clone_dir "$top/node_modules" "$kept"; then
    echo "Installed with npm ci and kept a copy for other worktrees"
  else
    echo "Installed with npm ci"
  fi
}

cmd_preflight() {
  [[ $# -ge 1 && $# -le 2 ]] || die_usage "preflight requires <worktree> [target-branch]"
  local top target
  top="$(require_checkout "$1")"
  require_clean "$top" "Worktree"

  if [[ $# -eq 2 ]]; then
    git check-ref-format --branch "$2" >/dev/null 2>&1 || refuse "Invalid target branch name: $2"
  fi

  local current_branch remote_listing
  current_branch="$(git -C "$top" symbolic-ref --short -q HEAD 2>/dev/null || echo "DETACHED")"
  if ! remote_listing="$(list_remote "$top" "refs/heads/$current_branch" "refs/heads/${2:-$current_branch}")"; then
    refuse "Failed to contact origin; freshness unknown"
  fi
  local default_branch
  default_branch="$(listed_default_branch <<<"$remote_listing")"
  target="${2:-$default_branch}"
  [[ -n "$target" ]] || refuse "Could not determine target default branch; freshness unknown"

  # Verify target exists on remote so a stale local ref cannot pass after deletion.
  local remote_target_sha
  if [[ "$target" == "$default_branch" ]]; then
    remote_target_sha="$(listed_head_sha <<<"$remote_listing")"
  else
    remote_target_sha="$(listed_sha "$target" <<<"$remote_listing")"
  fi
  [[ -n "$remote_target_sha" ]] || refuse "Target branch '$target' does not exist on origin"

  local target_ref="refs/remotes/origin/$target"
  if ! fetch_branch_if_moved "$top" "$target" "$remote_target_sha"; then
    refuse "Failed to fetch origin/$target; freshness unknown"
  fi

  # Shallow history can hide shared ancestry and undercount behind commits.
  local is_shallow
  is_shallow="$(git -C "$top" rev-parse --is-shallow-repository 2>/dev/null || echo false)"
  if [[ "$is_shallow" == "true" ]] \
    && ! git -C "$top" merge-base --is-ancestor "$target_ref" HEAD 2>/dev/null; then
    if ! git -C "$top" fetch --unshallow origin "+refs/heads/${target}:${target_ref}" >&2; then
      refuse "Failed to unshallow repository; freshness unknown"
    fi
  fi

  local counts behind ahead head_sha target_sha
  counts="$(git -C "$top" rev-list --left-right --count "${target_ref}...HEAD")" \
    || refuse "Failed to compute ahead/behind counts"
  behind="$(printf '%s' "$counts" | awk '{ print $1 }')"
  ahead="$(printf '%s' "$counts" | awk '{ print $2 }')"
  head_sha="$(git -C "$top" rev-parse --short HEAD)"
  target_sha="$(git -C "$top" rev-parse --short "$target_ref")"

  local push_status="unknown"
  # Default to merge because rewriting published commits can require a force-push.
  # Suggest rebase only when origin confirms the branch is absent.
  local integrate="merge"
  if [[ "$current_branch" != "DETACHED" ]]; then
    local full_head remote_head_sha
    full_head="$(git -C "$top" rev-parse HEAD)"
    remote_head_sha="$(listed_sha "$current_branch" <<<"$remote_listing")"
    if [[ "$remote_head_sha" == "$full_head" ]]; then
      push_status="pushed"
    else
      push_status="not pushed"
    fi
    [[ -n "$remote_head_sha" ]] || integrate="rebase"
  fi

  echo "Source: $current_branch ($head_sha) [$push_status]"
  echo "Target: origin/$target ($target_sha)"
  echo "Status: $ahead ahead, $behind behind"

  if [[ "$behind" -gt 0 ]]; then
    printf 'To update: git -C %q %s %q\n' "$top" "$integrate" "origin/$target" >&2
    refuse "Branch '$current_branch' is $behind commit(s) behind origin/$target"
  fi
}

cmd_cleanup() {
  [[ $# -eq 1 ]] || die_usage "cleanup requires <worktree>"
  local top
  top="$(require_checkout "$1")"
  if is_main_checkout "$top"; then
    refuse "Cannot clean up a main checkout: $top"
  fi
  require_clean "$top" "Worktree"

  local common_dir main_repo
  common_dir="$(git -C "$top" rev-parse --git-common-dir)"
  if [[ "$common_dir" != /* ]]; then
    common_dir="$top/$common_dir"
  fi
  main_repo="$(canon_dir "$common_dir/..")"

  # Always query remote so a renamed default branch never fools the safety check.
  local remote_listing default_branch
  remote_listing="$(list_remote "$main_repo" 2>/dev/null)" \
    || refuse "Failed to contact origin; cannot verify commits are on remote"
  default_branch="$(listed_default_branch <<<"$remote_listing")"
  [[ -n "$default_branch" ]] || refuse "Could not determine remote default branch; cannot verify commits"

  if ! fetch_branch_if_moved "$main_repo" "$default_branch" "$(listed_head_sha <<<"$remote_listing")"; then
    refuse "Failed to fetch origin/$default_branch; cannot verify commits are on remote"
  fi

  local current_branch head_sha
  current_branch="$(git -C "$top" symbolic-ref --short -q HEAD 2>/dev/null || true)"
  head_sha="$(git -C "$top" rev-parse HEAD)"

  if ! is_commit_on_remote "$main_repo" "$current_branch" "$head_sha" "$default_branch"; then
    refuse "Worktree commits ($head_sha) are not confirmed on remote: $top"
  fi

  git -C "$main_repo" worktree remove "$top" >&2
  if [[ -n "$current_branch" && "$current_branch" != "$default_branch" ]]; then
    git -C "$main_repo" branch -D "$current_branch" >&2
  fi
  git -C "$main_repo" worktree prune >&2

  echo "Cleaned up worktree: $top"
}

cmd_status() {
  [[ $# -le 1 ]] || die_usage "status takes at most one argument: [codebases-dir]"
  local base_dir="${1:-codebases}"

  if [[ ! -d "$base_dir" ]]; then
    if [[ $# -eq 0 ]]; then
      echo "No codebases directory found at: $base_dir"
      return 0
    fi
    die_usage "Directory does not exist: $base_dir"
  fi

  local base_canon
  base_canon="$(canon_dir "$base_dir")"

  local found_repos=0
  local found_worktrees=0
  local main_issues=""
  local worktree_lines=""
  local registered_wts=""

  local entry
  for entry in "$base_canon"/*; do
    [[ -d "$entry" ]] || continue
    local name
    name="$(basename "$entry")"
    [[ "$name" == "worktrees" ]] && continue
    [[ -d "$entry/.git" ]] || continue

    found_repos=$((found_repos + 1))

    local default_branch current_branch dirty_flag behind_flag issues=""
    default_branch="$(git -C "$entry" symbolic-ref -q refs/remotes/origin/HEAD 2>/dev/null || true)"
    default_branch="${default_branch#refs/remotes/origin/}"
    current_branch="$(git -C "$entry" symbolic-ref --short -q HEAD 2>/dev/null || echo "DETACHED")"

    if [[ -n "$default_branch" && "$current_branch" != "$default_branch" ]]; then
      issues="${issues} off-default(on ${current_branch}, expected ${default_branch})"
    elif [[ "$current_branch" == "DETACHED" ]]; then
      issues="${issues} detached-HEAD"
    fi

    if [[ -n "$(git -C "$entry" status --porcelain 2>/dev/null || echo "error")" ]]; then
      issues="${issues} dirty"
    fi

    if [[ -n "$default_branch" ]] \
      && git -C "$entry" rev-parse --verify --quiet "refs/remotes/origin/$default_branch" >/dev/null 2>&1; then
      local behind
      behind="$(git -C "$entry" rev-list --count "HEAD..refs/remotes/origin/$default_branch" 2>/dev/null || echo 0)"
      if [[ "$behind" -gt 0 ]]; then
        issues="${issues} behind(${behind})"
      fi
    fi

    if [[ -n "$issues" ]]; then
      main_issues="${main_issues}  ${name}:${issues}"$'\n'
    fi

    # Collect linked worktrees belonging to this repo.
    local wt_path="" wt_branch="" wt_prunable=""
    while IFS= read -r line || [[ -n "$line" ]]; do
      if [[ "$line" == worktree\ * ]]; then
        wt_path="${line#worktree }"
        wt_branch=""
        wt_prunable=""
      elif [[ "$line" == branch\ * ]]; then
        wt_branch="${line#branch refs/heads/}"
      elif [[ "$line" == "detached" ]]; then
        wt_branch="DETACHED"
      elif [[ "$line" == prunable* ]]; then
        wt_prunable=" [prunable]"
      elif [[ -z "$line" && -n "$wt_path" ]]; then
        local wt_canon="$wt_path"
        if [[ -d "$wt_path" ]]; then
          wt_canon="$(canon_dir "$wt_path")"
        fi
        if [[ "$wt_canon" != "$entry" ]]; then
          found_worktrees=$((found_worktrees + 1))
          registered_wts="${registered_wts}${wt_canon}"$'\n'
          local wt_dirty=""
          if [[ -d "$wt_canon" && -n "$(git -C "$wt_canon" status --porcelain 2>/dev/null || echo "error")" ]]; then
            wt_dirty=" [dirty]"
          fi
          worktree_lines="${worktree_lines}  ${wt_canon} (${name}: ${wt_branch:-unknown})${wt_dirty}${wt_prunable}"$'\n'
        fi
        wt_path=""
      fi
    done < <(git -C "$entry" worktree list --porcelain 2>/dev/null; echo)
  done

  echo "Main checkouts checked: $found_repos"
  if [[ -n "$main_issues" ]]; then
    echo "Main checkouts needing attention:"
    printf '%s' "$main_issues"
  else
    echo "Main checkouts needing attention: none"
  fi

  echo "Active worktrees: $found_worktrees"
  if [[ -n "$worktree_lines" ]]; then
    printf '%s' "$worktree_lines"
  fi

  # Report any unregistered directories left in codebases/worktrees/.
  if [[ -d "$base_canon/worktrees" ]]; then
    local stray_lines=""
    for entry in "$base_canon/worktrees"/*; do
      [[ -e "$entry" ]] || continue
      local entry_canon="$entry"
      if [[ -d "$entry" ]]; then
        entry_canon="$(canon_dir "$entry")"
      fi
      if ! printf '%s' "$registered_wts" | grep -Fxq "$entry_canon"; then
        stray_lines="${stray_lines}  ${entry_canon}"$'\n'
      fi
    done
    if [[ -n "$stray_lines" ]]; then
      echo "Unregistered entries in worktrees/:"
      printf '%s' "$stray_lines"
    fi
  fi
}

main() {
  [[ $# -ge 1 ]] || { usage >&2; exit 1; }
  local cmd="$1"
  shift

  case "$cmd" in
    help)      help_command "${1:-}"; exit 0 ;;
    -h|--help) usage; exit 0 ;;
    clone|sync|worktree|install-deps|preflight|cleanup|status)
      CURRENT_CMD="$cmd"
      local arg
      for arg in "$@"; do
        case "$arg" in
          -h|--help) help_command "$cmd"; exit 0 ;;
          -*) die_usage "Unknown option: $arg" ;;
        esac
      done
      "cmd_${cmd//-/_}" "$@"
      ;;
    *)
      die_usage "Unknown command: $cmd"
      ;;
  esac
}

main "$@"
