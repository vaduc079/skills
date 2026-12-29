#!/usr/bin/env python3
"""Unit tests for skills/codebase-management/scripts/repo.sh."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
REPO_SH = REPO_ROOT / "skills" / "codebase-management" / "scripts" / "repo.sh"


def base_git_env(extra: dict | None = None) -> dict:
    """Return an isolated git environment with hooks and commit signing disabled."""
    env = os.environ.copy()
    env.update(
        {
            "GIT_AUTHOR_NAME": "Test Author",
            "GIT_AUTHOR_EMAIL": "test@example.com",
            "GIT_COMMITTER_NAME": "Test Author",
            "GIT_COMMITTER_EMAIL": "test@example.com",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_CONFIG_COUNT": "3",
            "GIT_CONFIG_KEY_0": "core.hooksPath",
            "GIT_CONFIG_VALUE_0": "/dev/null",
            "GIT_CONFIG_KEY_1": "commit.gpgsign",
            "GIT_CONFIG_VALUE_1": "false",
            "GIT_CONFIG_KEY_2": "protocol.file.allow",
            "GIT_CONFIG_VALUE_2": "always",
        }
    )
    if extra:
        env.update(extra)
    return env


def run(cmd, cwd=None, env=None, check=True):
    return subprocess.run(
        cmd,
        cwd=cwd,
        env=env or base_git_env(),
        text=True,
        capture_output=True,
        check=check,
    )


def git(cwd, *args, env=None, check=True):
    return run(["git", *args], cwd=cwd, env=env, check=check)


def repo_sh(*args, cwd=None, env=None):
    return run([str(REPO_SH), *args], cwd=cwd, env=env, check=False)


class RepoShTestCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="repo-sh-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)

        self.remote = self.tmp / "origin.git"
        self.seed = self.tmp / "seed"
        self.codebases = self.tmp / "codebases"
        self.codebases.mkdir()

        git(self.tmp, "init", "--bare", "--initial-branch=main", str(self.remote))
        git(self.remote, "config", "uploadpack.allowFilter", "true")

        git(self.tmp, "clone", str(self.remote), str(self.seed))
        self._commit_file(self.seed, "README.md", "v1\n", "initial commit")
        git(self.seed, "push", "-u", "origin", "main")

    def _commit_file(self, repo: Path, name: str, content: str, msg: str) -> str:
        path = repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        git(repo, "add", name)
        git(repo, "commit", "-m", msg)
        return git(repo, "rev-parse", "HEAD").stdout.strip()

    def _assert_in_tmp(self, raw_path: str) -> Path:
        self.assertTrue(raw_path, "expected non-empty path from repo.sh")
        resolved = Path(raw_path).resolve()
        self.assertTrue(
            resolved.is_relative_to(self.tmp),
            f"refusing to operate on path outside temp dir: {resolved}",
        )
        return resolved

    def _clone_main(self, name: str = "app") -> Path:
        res = repo_sh("clone", str(self.remote), str(self.codebases / name), cwd=self.tmp)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return self._assert_in_tmp(res.stdout.strip())

    def _worktree(self, repo: Path, branch: str) -> Path:
        res = repo_sh("worktree", str(repo), branch)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return self._assert_in_tmp(res.stdout.strip())

    def _write_fake_bin(self, name: str, script_body: str) -> Path:
        bin_dir = self.tmp / "fake-bin"
        bin_dir.mkdir(exist_ok=True)
        bin_path = bin_dir / name
        bin_path.write_text("#!/usr/bin/env bash\n" + script_body)
        bin_path.chmod(bin_path.stat().st_mode | stat.S_IXUSR)
        return bin_dir

    # --- clone ---

    def test_clone_blobless_and_refuses_existing(self):
        repo = self._clone_main("my-app")
        self.assertEqual(repo, (self.codebases / "my-app").resolve())
        self.assertEqual(
            git(repo, "config", "--get", "remote.origin.promisor").stdout.strip(),
            "true",
        )
        self.assertEqual(
            git(repo, "rev-parse", "--is-shallow-repository").stdout.strip(),
            "false",
        )

        # Refuses if target already exists
        dup = repo_sh("clone", str(self.remote), str(repo), cwd=self.tmp)
        self.assertEqual(dup.returncode, 2)

    def test_clone_derives_name_under_codebases(self):
        res = repo_sh("clone", str(self.remote), cwd=self.tmp)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual(Path(res.stdout.strip()), (self.codebases / "origin").resolve())

    # --- sync ---

    def test_sync_fast_forwards_default_branch(self):
        repo = self._clone_main()
        self._commit_file(self.seed, "README.md", "v2\n", "second commit")
        git(self.seed, "push", "origin", "main")

        res = repo_sh("sync", str(repo))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual((repo / "README.md").read_text(), "v2\n")

    def test_sync_refuses_dirty_and_untracked(self):
        repo = self._clone_main()
        (repo / "README.md").write_text("dirty\n")
        res = repo_sh("sync", str(repo))
        self.assertEqual(res.returncode, 2)

        git(repo, "checkout", "--", "README.md")
        (repo / "untracked.txt").write_text("temp\n")
        res2 = repo_sh("sync", str(repo))
        self.assertEqual(res2.returncode, 2)

    def test_sync_refusal_still_fetches_and_shows_how_to_read_latest(self):
        repo = self._clone_main()
        (repo / "README.md").write_text("dirty\n")
        self._commit_file(self.seed, "README.md", "v2\n", "second commit")
        git(self.seed, "push", "origin", "main")

        res = repo_sh("sync", str(repo))
        self.assertEqual(res.returncode, 2)
        self.assertIn(f"git -C {repo} show origin/main:<path>", res.stderr)
        self.assertEqual(git(repo, "show", "origin/main:README.md").stdout, "v2\n")
        self.assertEqual((repo / "README.md").read_text(), "dirty\n")

    def test_sync_recovers_pushed_branch_and_refuses_unpushed(self):
        repo = self._clone_main()
        git(repo, "checkout", "-b", "feat/pushed")
        self._commit_file(repo, "a.txt", "a\n", "pushed commit")
        git(repo, "push", "-u", "origin", "HEAD")

        res = repo_sh("sync", str(repo))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual(git(repo, "symbolic-ref", "--short", "HEAD").stdout.strip(), "main")
        branch_check = git(repo, "show-ref", "--verify", "refs/heads/feat/pushed", check=False)
        self.assertNotEqual(branch_check.returncode, 0)

        # Now leave an unpushed commit on a branch -> must refuse
        git(repo, "checkout", "-b", "feat/local")
        self._commit_file(repo, "b.txt", "b\n", "local commit")
        res2 = repo_sh("sync", str(repo))
        self.assertEqual(res2.returncode, 2)
        self.assertEqual(git(repo, "symbolic-ref", "--short", "HEAD").stdout.strip(), "feat/local")

    def test_sync_detached_head(self):
        repo = self._clone_main()
        head_sha = git(repo, "rev-parse", "HEAD").stdout.strip()
        git(repo, "checkout", "--detach", head_sha)

        res = repo_sh("sync", str(repo))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual(git(repo, "symbolic-ref", "--short", "HEAD").stdout.strip(), "main")

        # Detached HEAD with unpushed commit must refuse
        git(repo, "checkout", "--detach", head_sha)
        self._commit_file(repo, "orphan.txt", "x\n", "detached local commit")
        res2 = repo_sh("sync", str(repo))
        self.assertEqual(res2.returncode, 2)

    def test_sync_refuses_diverged_default_branch(self):
        repo = self._clone_main()
        self._commit_file(repo, "local.txt", "local\n", "unpushed main commit")
        res = repo_sh("sync", str(repo))
        self.assertEqual(res.returncode, 2)

    def test_sync_handles_renamed_default_branch(self):
        repo = self._clone_main()
        # Rename default branch main -> trunk on remote and delete main
        git(self.seed, "checkout", "-b", "trunk")
        self._commit_file(self.seed, "README.md", "trunk v1\n", "trunk commit")
        git(self.seed, "push", "-u", "origin", "trunk")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/trunk")
        git(self.remote, "branch", "-D", "main")

        res = repo_sh("sync", str(repo))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual(git(repo, "symbolic-ref", "--short", "HEAD").stdout.strip(), "trunk")
        self.assertEqual((repo / "README.md").read_text(), "trunk v1\n")
        old_main = git(repo, "show-ref", "--verify", "refs/heads/main", check=False)
        self.assertNotEqual(old_main.returncode, 0)

    def test_sync_follows_renamed_default_branch_when_listing_fails(self):
        clone = self.codebases / "full"
        git(self.tmp, "clone", str(self.remote), str(clone))
        git(self.seed, "checkout", "-b", "trunk")
        self._commit_file(self.seed, "README.md", "v2\n", "trunk commit")
        git(self.seed, "push", "origin", "trunk")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/trunk")
        fake_bin_dir = self._write_fake_bin(
            "git", f'[[ "$*" != *ls-remote* ]] || exit 1\nexec "{shutil.which("git")}" "$@"\n'
        )

        res = repo_sh("sync", str(clone), env=base_git_env({"PATH": f"{fake_bin_dir}:{os.environ['PATH']}"}))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual((clone / "README.md").read_text(), "v2\n")

    def test_preflight_on_pushed_default_branch_says_pushed(self):
        main = self._clone_main()
        res = repo_sh("preflight", str(main))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("Source: main", res.stdout)
        self.assertIn("[pushed]", res.stdout)

    def test_sync_refuses_on_worktree(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/a")
        res = repo_sh("sync", str(wt))
        self.assertEqual(res.returncode, 2)

    # --- worktree ---

    def test_worktree_new_branch_no_track_and_layout(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/login-fix")
        self.assertTrue(wt.is_dir())
        self.assertEqual(wt.parent, self.codebases / "worktrees")
        self.assertIn("app--feat-login-fix--", wt.name)

        # Must not track origin/main
        upstream = git(wt, "config", "--get", "branch.feat/login-fix.remote", check=False)
        self.assertNotEqual(upstream.returncode, 0)

        # Second call for same local branch must refuse and report existing path
        dup = repo_sh("worktree", str(repo), "feat/login-fix")
        self.assertEqual(dup.returncode, 2)
        self.assertIn(str(wt), dup.stderr)

    def test_worktree_existing_remote_branch_tracks_origin(self):
        repo = self._clone_main()
        git(self.seed, "checkout", "-b", "review/pr-42")
        remote_sha = self._commit_file(self.seed, "pr.txt", "review\n", "pr commit")
        git(self.seed, "push", "-u", "origin", "review/pr-42")

        wt = self._worktree(repo, "review/pr-42")
        self.assertEqual(git(wt, "rev-parse", "HEAD").stdout.strip(), remote_sha)
        self.assertEqual(
            git(wt, "config", "--get", "branch.review/pr-42.merge").stdout.strip(),
            "refs/heads/review/pr-42",
        )

    def test_worktree_existing_remote_branch_after_force_push(self):
        repo = self._clone_main()
        git(self.seed, "checkout", "-b", "feat/rewritten")
        self._commit_file(self.seed, "r.txt", "old\n", "old")
        git(self.seed, "push", "-u", "origin", "feat/rewritten")
        git(repo, "fetch", "origin", "feat/rewritten:refs/remotes/origin/feat/rewritten")
        git(self.seed, "commit", "--amend", "-m", "rewritten")
        git(self.seed, "push", "--force", "origin", "feat/rewritten")

        wt = self._worktree(repo, "feat/rewritten")
        self.assertEqual(git(wt, "rev-parse", "HEAD").stdout, git(self.seed, "rev-parse", "HEAD").stdout)

    def test_worktree_continues_from_latest_remote_when_main_dirty(self):
        repo = self._clone_main()
        (repo / "README.md").write_text("dirty main\n")

        latest_sha = self._commit_file(self.seed, "fresh.txt", "fresh\n", "new remote commit")
        git(self.seed, "push", "origin", "main")

        wt = self._worktree(repo, "feat/fresh")
        self.assertEqual(git(wt, "rev-parse", "HEAD").stdout.strip(), latest_sha)
        self.assertEqual((repo / "README.md").read_text(), "dirty main\n")

    # --- preflight ---

    def _npm_worktrees(self, package_json: str, count: int = 2) -> tuple[list[Path], dict]:
        """Worktrees of an npm repo, and an env whose fake npm logs each call."""
        self._commit_file(self.seed, "package.json", package_json, "add package.json")
        self._commit_file(self.seed, "package-lock.json", "{}\n", "add lockfile")
        self._commit_file(self.seed, ".gitignore", "node_modules\n", "ignore node_modules")
        git(self.seed, "push", "origin", "main")
        main = self._clone_main()
        worktrees = [self._worktree(main, f"feat/{i}") for i in range(count)]
        fake_bin_dir = self._write_fake_bin(
            "npm",
            '[[ "$1" != config ]] || { echo "omit=${FAKE_OMIT:-}"; exit 0; }\n'
            f'echo "$*" >>"{self.tmp}/npm.log"\n'
            '[[ "$1" == ci ]] || exit 0\n'
            '[[ -z "${NPM_FAILS:-}" ]] || { mkdir node_modules; exit 1; }\n'
            "mkdir -p node_modules/.bin node_modules/tool\n"
            "echo original >node_modules/tool/index.js\n"
            "ln -s ../tool/index.js node_modules/.bin/tool\n",
        )
        env = base_git_env({"PATH": f"{fake_bin_dir}:{os.environ['PATH']}"})
        return worktrees, env

    def _npm_calls(self) -> list[str]:
        return (self.tmp / "npm.log").read_text().splitlines()

    @unittest.skipUnless(sys.platform == "darwin", "clones need APFS")
    def test_install_deps_clones_kept_install_and_isolates_edits(self):
        (first, second, third), env = self._npm_worktrees("{}\n", count=3)
        for worktree in (first, second, third):
            (worktree / "ctypes.py").write_text("raise SystemExit(1)\n")
        for worktree in (first, second):
            res = repo_sh("install-deps", str(worktree), env=env)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual(self._npm_calls(), ["ci --no-audit", "run --silent --if-present prepare"])
        self.assertEqual(os.readlink(second / "node_modules/.bin/tool"), "../tool/index.js")

        (first / "node_modules/tool/index.js").write_text("edited\n")
        (second / "node_modules/tool/index.js").write_text("edited\n")
        self.assertEqual(repo_sh("install-deps", str(third), env=env).returncode, 0)
        self.assertEqual((third / "node_modules/tool/index.js").read_text(), "original\n")

        kept = list((self.codebases / ".node-modules").iterdir())
        self.assertEqual(len(kept), 1)

    def test_install_deps_reinstalls_when_package_files_change(self):
        (first, second, third), env = self._npm_worktrees("{}\n", count=3)
        (second / "package-lock.json").write_text('{"changed": true}\n')
        (third / "package.json").write_text('{"changed": true}\n')
        for worktree in (first, second, third):
            self.assertEqual(repo_sh("install-deps", str(worktree), env=env).returncode, 0)
        self.assertEqual(self._npm_calls(), ["ci --no-audit"] * 3)

    def test_install_deps_reinstalls_when_node_or_npm_settings_change(self):
        (first, second, third), env = self._npm_worktrees("{}\n", count=3)
        self._write_fake_bin(
            "node",
            '[[ "$*" == *process.version* && -n "${FAKE_NODE:-}" ]] && { echo "$FAKE_NODE"; exit 0; }\n'
            f'exec "{shutil.which("node")}" "$@"\n',
        )
        for worktree, changed in ((first, {}), (second, {"FAKE_NODE": "v0"}), (third, {"FAKE_OMIT": "dev"})):
            res = repo_sh("install-deps", str(worktree), env={**env, **changed})
            self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertEqual(self._npm_calls(), ["ci --no-audit"] * 3)

    @unittest.skipUnless(sys.platform == "darwin", "clones need APFS")
    def test_install_deps_keeps_a_copy_that_is_still_used(self):
        (first, second), env = self._npm_worktrees("{}\n")
        self.assertEqual(repo_sh("install-deps", str(first), env=env).returncode, 0)
        (kept,) = (self.codebases / ".node-modules").iterdir()
        os.utime(kept, (0, 0))
        self.assertEqual(repo_sh("install-deps", str(second), env=env).returncode, 0)
        self.assertGreater(kept.stat().st_mtime, time.time() - 600)

    def test_install_deps_never_clones_when_one_folder_is_not_the_whole_install(self):
        for package_json in ('{"workspaces": ["a"]}\n', '{"scripts": {"postinstall": "patch-package"}}\n'):
            with self.subTest(package_json):
                self.setUp()
                worktrees, env = self._npm_worktrees(package_json)
                for worktree in worktrees:
                    self.assertEqual(repo_sh("install-deps", str(worktree), env=env).returncode, 0)
                self.assertEqual(self._npm_calls(), ["ci --no-audit"] * 2)
                self.assertFalse((self.codebases / ".node-modules").exists())

    def test_install_deps_failed_install_keeps_nothing(self):
        (worktree, _), env = self._npm_worktrees("{}\n")
        res = repo_sh("install-deps", str(worktree), env={**env, "NPM_FAILS": "1"})
        self.assertEqual(res.returncode, 1)
        self.assertFalse((self.codebases / ".node-modules").exists())

    def test_install_deps_refuses_existing_node_modules_and_rejects_other_repos(self):
        (worktree, _), env = self._npm_worktrees("{}\n")
        (worktree / "node_modules").symlink_to(self.tmp / "missing")
        self.assertEqual(repo_sh("install-deps", str(worktree), env=env).returncode, 2)
        (self.seed / "package-lock.json").unlink()
        res = repo_sh("install-deps", str(self.seed), env=env)
        self.assertEqual(res.returncode, 1)
        self.assertIn("npm only", res.stderr)

    def test_install_deps_removes_copies_unused_for_14_days(self):
        (worktree, _), env = self._npm_worktrees("{}\n")
        store = self.codebases / ".node-modules"
        for name, days in (("stale", 16), ("recent", 2)):
            (store / name).mkdir(parents=True)
            then = time.time() - days * 86400
            os.utime(store / name, (then, then))
        self.assertEqual(repo_sh("install-deps", str(worktree), env=env).returncode, 0)
        names = {path.name for path in store.iterdir()}
        self.assertIn("recent", names)
        self.assertFalse({"stale", "stale.old"} & names)

    def test_preflight_up_to_date_leaves_commits_and_files_untouched(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/ok")
        commit_sha = self._commit_file(wt, "ok.txt", "ok\n", "feature commit")

        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("1 ahead, 0 behind", res.stdout)
        self.assertEqual(git(wt, "rev-parse", "HEAD").stdout.strip(), commit_sha)
        self.assertEqual((wt / "ok.txt").read_text(), "ok\n")

    def test_preflight_behind_fails_then_passes_after_merge(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/behind")
        self._commit_file(wt, "feat.txt", "feat\n", "feat commit")

        self._commit_file(self.seed, "main.txt", "main\n", "main advances")
        git(self.seed, "push", "origin", "main")

        fail = repo_sh("preflight", str(wt))
        self.assertEqual(fail.returncode, 2)
        self.assertIn("1 ahead, 1 behind", fail.stdout)
        self.assertIn(f"git -C {wt} rebase origin/main", fail.stderr)

        # Once the branch is on origin, a rebase would need a force-push.
        git(wt, "push", "-u", "origin", "HEAD")
        published = repo_sh("preflight", str(wt))
        self.assertEqual(published.returncode, 2)
        self.assertIn(f"git -C {wt} merge origin/main", published.stderr)
        self.assertNotIn("rebase", published.stderr)

        git(wt, "fetch", "origin", "main")
        git(wt, "merge", "--no-edit", "origin/main")
        ok = repo_sh("preflight", str(wt))
        self.assertEqual(ok.returncode, 0, msg=ok.stderr)
        self.assertIn("0 behind", ok.stdout)

    def test_preflight_stacked_non_default_target(self):
        repo = self._clone_main()
        git(self.seed, "checkout", "-b", "base-feature")
        self._commit_file(self.seed, "base.txt", "base1\n", "base 1")
        git(self.seed, "push", "-u", "origin", "base-feature")

        wt = self._worktree(repo, "base-feature")
        git(wt, "checkout", "-b", "stacked-feature")
        self._commit_file(wt, "stack.txt", "stack\n", "stack 1")

        ok = repo_sh("preflight", str(wt), "base-feature")
        self.assertEqual(ok.returncode, 0, msg=ok.stderr)
        self.assertIn("Target: origin/base-feature", ok.stdout)

        # Advance base-feature on remote -> stacked branch is behind
        self._commit_file(self.seed, "base.txt", "base2\n", "base 2")
        git(self.seed, "push", "origin", "base-feature")
        behind = repo_sh("preflight", str(wt), "base-feature")
        self.assertEqual(behind.returncode, 2)
        self.assertIn("1 behind", behind.stdout)

    def test_preflight_force_pushed_target(self):
        repo = self._clone_main()
        git(self.seed, "checkout", "-b", "parent")
        self._commit_file(self.seed, "p.txt", "p\n", "parent")
        git(self.seed, "push", "-u", "origin", "parent")
        git(repo, "fetch", "origin", "parent:refs/remotes/origin/parent")
        git(self.seed, "commit", "--amend", "-m", "parent rewritten")
        git(self.seed, "push", "--force", "origin", "parent")

        wt = self._worktree(repo, "feat/child")
        git(wt, "fetch", "origin", "parent")
        git(wt, "reset", "--hard", "FETCH_HEAD")
        self._commit_file(wt, "c.txt", "c\n", "child")

        res = repo_sh("preflight", str(wt), "parent")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("1 ahead, 0 behind", res.stdout)

    def test_preflight_escapes_branch_name_in_printed_command(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/child")
        git(self.seed, "checkout", "-b", "x$(id)")
        self._commit_file(self.seed, "x.txt", "x\n", "target advances")
        git(self.seed, "push", "origin", "x$(id)")

        res = repo_sh("preflight", str(wt), "x$(id)")
        self.assertEqual(res.returncode, 2)
        self.assertIn(r"rebase origin/x\$\(id\)", res.stderr)

    def test_preflight_shallow_clone_reports_accurate_behind_count(self):
        # Create an explicitly shallow clone (--depth 1)
        shallow_repo = self.codebases / "shallow"
        git(self.tmp, "clone", "--depth", "1", str(self.remote), str(shallow_repo))
        wt = self._worktree(shallow_repo, "feat/shallow")
        self._commit_file(wt, "s.txt", "s\n", "shallow feat")

        # Advance remote main by 3 commits
        for i in range(1, 4):
            self._commit_file(self.seed, f"m{i}.txt", f"{i}\n", f"main commit {i}")
        git(self.seed, "push", "origin", "main")

        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 2)
        self.assertIn("1 ahead, 3 behind", res.stdout)

    def test_preflight_refuses_dirty_worktree(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/dirty")
        (wt / "uncommitted.txt").write_text("wip\n")

        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 2)

    def test_preflight_refuses_on_fetch_failure(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/offline")
        git(wt, "remote", "set-url", "origin", str(self.tmp / "does-not-exist.git"))

        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 2)
        self.assertIn("freshness unknown", res.stderr)

    def test_preflight_refuses_deleted_target_branch(self):
        repo = self._clone_main()
        git(self.seed, "checkout", "-b", "temp-target")
        self._commit_file(self.seed, "t.txt", "t\n", "temp target")
        git(self.seed, "push", "-u", "origin", "temp-target")

        wt = self._worktree(repo, "feat/vs-temp")
        # Populate local origin/temp-target ref
        ok = repo_sh("preflight", str(wt), "temp-target")
        self.assertEqual(ok.returncode, 2)  # behind by 1 commit, ref is now cached locally

        # Delete temp-target on remote; stale local ref must NOT let preflight pass
        git(self.seed, "push", "origin", "--delete", "temp-target")
        deleted = repo_sh("preflight", str(wt), "temp-target")
        self.assertEqual(deleted.returncode, 2)
        self.assertIn("does not exist on origin", deleted.stderr)

    def test_preflight_refuses_invalid_target_name(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/bad-target")
        res = repo_sh("preflight", str(wt), "bad..branch")
        self.assertEqual(res.returncode, 2)

    # --- cleanup ---

    def test_cleanup_removes_pushed_worktree_and_branch(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/done")
        self._commit_file(wt, "done.txt", "done\n", "done commit")
        git(wt, "push", "-u", "origin", "HEAD")

        res = repo_sh("cleanup", str(wt))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertFalse(wt.exists())
        branch_check = git(repo, "show-ref", "--verify", "refs/heads/feat/done", check=False)
        self.assertNotEqual(branch_check.returncode, 0)

    def test_cleanup_refuses_main_dirty_and_unpushed(self):
        repo = self._clone_main()
        self.assertEqual(repo_sh("cleanup", str(repo)).returncode, 2)

        wt = self._worktree(repo, "feat/wip")
        (wt / "dirty.txt").write_text("wip\n")
        self.assertEqual(repo_sh("cleanup", str(wt)).returncode, 2)

        (wt / "dirty.txt").unlink()
        self._commit_file(wt, "local.txt", "unpushed\n", "unpushed commit")
        self.assertEqual(repo_sh("cleanup", str(wt)).returncode, 2)
        self.assertTrue(wt.exists())

    def test_cleanup_refuses_unpushed_work_after_default_branch_rename(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/unpushed")
        self._commit_file(wt, "work.txt", "important\n", "unpushed work")

        # Remote renames main -> trunk and deletes main
        git(self.seed, "checkout", "-b", "trunk")
        self._commit_file(self.seed, "trunk.txt", "trunk\n", "trunk commit")
        git(self.seed, "push", "-u", "origin", "trunk")
        git(self.remote, "symbolic-ref", "HEAD", "refs/heads/trunk")
        git(self.remote, "branch", "-D", "main")

        res = repo_sh("cleanup", str(wt))
        self.assertEqual(res.returncode, 2)
        self.assertTrue(wt.exists())

    def test_cleanup_detached_head_worktree(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/det")
        base_sha = git(wt, "rev-parse", "HEAD").stdout.strip()
        git(wt, "checkout", "--detach", base_sha)

        # Clean detached HEAD on a remote commit can be cleaned up
        res = repo_sh("cleanup", str(wt))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertFalse(wt.exists())

        # Detached HEAD with unpushed commit must refuse
        wt2 = self._worktree(repo, "feat/det2")
        git(wt2, "checkout", "--detach", base_sha)
        self._commit_file(wt2, "x.txt", "x\n", "unpushed detached")
        self.assertEqual(repo_sh("cleanup", str(wt2)).returncode, 2)

    def test_cleanup_squash_merged_github_pr_via_gh(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/squashed")
        sha = self._commit_file(wt, "sq.txt", "squashed\n", "squash commit")

        # Point origin URL at a GitHub URL while keeping local pushurl/fetch working via insteadOf
        gh_url = "https://github.com/octo/demo.git"
        git(repo, "remote", "set-url", "origin", gh_url)
        env_base = base_git_env(
            {
                "GIT_CONFIG_COUNT": "4",
                "GIT_CONFIG_KEY_3": f"url.{self.remote}.insteadOf",
                "GIT_CONFIG_VALUE_3": gh_url,
            }
        )

        # Failing gh -> must fail closed (exit 2)
        fail_bin = self._write_fake_bin("gh", "exit 1\n")
        fail_env = dict(env_base, PATH=f"{fail_bin}:{env_base['PATH']}")
        self.assertEqual(repo_sh("cleanup", str(wt), env=fail_env).returncode, 2)

        # Non-matching SHA -> must refuse (exit 2)
        wrong_bin = self._write_fake_bin("gh", "echo 0000000000000000000000000000000000000000\n")
        wrong_env = dict(env_base, PATH=f"{wrong_bin}:{env_base['PATH']}")
        self.assertEqual(repo_sh("cleanup", str(wt), env=wrong_env).returncode, 2)

        # Matching merged PR headRefOid -> allows cleanup
        ok_bin = self._write_fake_bin("gh", f"echo {sha}\n")
        ok_env = dict(env_base, PATH=f"{ok_bin}:{env_base['PATH']}")
        res = repo_sh("cleanup", str(wt), env=ok_env)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertFalse(wt.exists())

    def test_cleanup_squash_merged_gitlab_mr_via_glab(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/gl-squashed")
        sha = self._commit_file(wt, "gl.txt", "gl\n", "gl squash commit")

        gl_url = "git@gitlab.com:group/demo.git"
        git(repo, "remote", "set-url", "origin", gl_url)
        env_base = base_git_env(
            {
                "GIT_CONFIG_COUNT": "4",
                "GIT_CONFIG_KEY_3": f"url.{self.remote}.insteadOf",
                "GIT_CONFIG_VALUE_3": gl_url,
            }
        )

        fail_bin = self._write_fake_bin("glab", "echo 'tls: failed to verify certificate' >&2; exit 1\n")
        fail_env = dict(env_base, PATH=f"{fail_bin}:{env_base['PATH']}")
        fail = repo_sh("cleanup", str(wt), env=fail_env)
        self.assertEqual(fail.returncode, 2)
        self.assertIn("tls: failed to verify certificate", fail.stderr)

        error_bin = self._write_fake_bin("glab", "echo '{\"message\":\"403 Forbidden\"}'\n")
        error_env = dict(env_base, PATH=f"{error_bin}:{env_base['PATH']}")
        error = repo_sh("cleanup", str(wt), env=error_env)
        self.assertEqual(error.returncode, 2)
        self.assertNotIn("unexpected failure", error.stderr)

        # A suggestion applied on GitLab puts the merged head one commit ahead of the worktree.
        # Commit it in the seed clone so that only the remote has it, and turn off lazy fetching,
        # which would otherwise download it even if the script did not.
        mr_ref = "refs/merge-requests/1/head"
        git(wt, "push", str(self.remote), f"HEAD:{mr_ref}")
        git(self.seed, "fetch", "origin", mr_ref)
        git(self.seed, "checkout", "--detach", "FETCH_HEAD")
        merged_sha = self._commit_file(self.seed, "gl.txt", "suggested\n", "apply suggestion")
        git(self.seed, "push", "origin", f"HEAD:{mr_ref}")
        ok_bin = self._write_fake_bin("glab", f'printf \'[{{"sha":"{merged_sha}"}}]\'\n')
        ok_env = dict(env_base, PATH=f"{ok_bin}:{env_base['PATH']}", GIT_NO_LAZY_FETCH="1")

        # Unpushed commit that the merged MR does not contain -> must refuse
        self._commit_file(wt, "local.txt", "unpushed\n", "unpushed commit")
        self.assertEqual(repo_sh("cleanup", str(wt), env=ok_env).returncode, 2)
        self.assertTrue(wt.exists())

        git(wt, "reset", "--hard", sha)
        res = repo_sh("cleanup", str(wt), env=ok_env)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertFalse(wt.exists())

    # --- status ---

    def test_status_audits_checkouts_and_worktrees(self):
        repo = self._clone_main("svc-a")
        wt = self._worktree(repo, "feat/active")
        (wt / "wip.txt").write_text("wip\n")

        # Put main checkout off default and dirty
        git(repo, "checkout", "-b", "stray-branch")
        (repo / "dirty.txt").write_text("oops\n")

        res = repo_sh("status", str(self.codebases))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("Main checkouts checked: 1", res.stdout)
        self.assertIn("svc-a:", res.stdout)
        self.assertIn("off-default(on stray-branch, expected main)", res.stdout)
        self.assertIn("dirty", res.stdout)
        self.assertIn("Active worktrees: 1", res.stdout)
        self.assertIn(str(wt), res.stdout)
        self.assertIn("[dirty]", res.stdout)

    # --- help and usage ---

    def test_help_and_per_command_help(self):
        top = repo_sh("--help")
        self.assertEqual(top.returncode, 0, msg=top.stderr)
        self.assertIn("Exit codes:", top.stdout)
        self.assertIn("Typical change workflow:", top.stdout)
        for cmd in ("clone", "sync", "worktree", "install-deps", "preflight", "cleanup", "status"):
            self.assertIn(cmd, top.stdout)

            sub_flag = repo_sh(cmd, "--help")
            self.assertEqual(sub_flag.returncode, 0, msg=sub_flag.stderr)
            self.assertIn(f"Usage: repo.sh {cmd}", sub_flag.stdout)
            self.assertIn("Example:", sub_flag.stdout)

            sub_cmd = repo_sh("help", cmd)
            self.assertEqual(sub_cmd.returncode, 0, msg=sub_cmd.stderr)
            self.assertEqual(sub_cmd.stdout, sub_flag.stdout)

    def test_usage_errors_return_exit_1_with_help_hint(self):
        bad = repo_sh("worktree", "only-one-arg")
        self.assertEqual(bad.returncode, 1)
        self.assertIn("repo.sh worktree --help", bad.stderr)

        unknown = repo_sh("not-a-command")
        self.assertEqual(unknown.returncode, 1)
        self.assertIn("repo.sh --help", unknown.stderr)

        bad_flag = repo_sh("clone", "--depth", "1", str(self.remote))
        self.assertEqual(bad_flag.returncode, 1)
        self.assertIn("Unknown option: --depth", bad_flag.stderr)
        self.assertIn("repo.sh clone --help", bad_flag.stderr)

        missing_dir = repo_sh("sync", str(self.tmp / "no-such-dir"))
        self.assertEqual(missing_dir.returncode, 1)
        self.assertIn("repo.sh sync --help", missing_dir.stderr)

    def test_error_diagnostics_and_refusal_guidance(self):
        repo = self._clone_main()
        wt = self._worktree(repo, "feat/err")

        # Refusal prints do-not-force guidance and preserves underlying git error on fetch failure
        git(wt, "remote", "set-url", "origin", str(self.tmp / "does-not-exist.git"))
        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 2)
        self.assertIn("fatal:", res.stderr)
        self.assertIn("Do not force or bypass", res.stderr)

        # Unexpected git failure (locked worktree during cleanup) triggers ERR trap -> exit 1
        git(wt, "remote", "set-url", "origin", str(self.remote))
        git(repo, "worktree", "lock", str(wt))
        locked = repo_sh("cleanup", str(wt))
        self.assertEqual(locked.returncode, 1)
        self.assertIn("unexpected failure", locked.stderr)
        git(repo, "worktree", "unlock", str(wt))


if __name__ == "__main__":
    unittest.main()
