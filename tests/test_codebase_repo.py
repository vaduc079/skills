#!/usr/bin/env python3
"""Unit tests for skills/codebase-management/scripts/repo.sh."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import tempfile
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

    def _clone_main(self, name: str = "app") -> Path:
        res = repo_sh("clone", str(self.remote), str(self.codebases / name), cwd=self.tmp)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        return Path(res.stdout.strip())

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

    def test_sync_refuses_on_worktree(self):
        repo = self._clone_main()
        wt = Path(repo_sh("worktree", str(repo), "feat/a").stdout.strip())
        res = repo_sh("sync", str(wt))
        self.assertEqual(res.returncode, 2)

    # --- worktree ---

    def test_worktree_new_branch_no_track_and_layout(self):
        repo = self._clone_main()
        res = repo_sh("worktree", str(repo), "feat/login-fix")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        wt = Path(res.stdout.strip())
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

        res = repo_sh("worktree", str(repo), "review/pr-42")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        wt = Path(res.stdout.strip())
        self.assertEqual(git(wt, "rev-parse", "HEAD").stdout.strip(), remote_sha)
        self.assertEqual(
            git(wt, "config", "--get", "branch.review/pr-42.merge").stdout.strip(),
            "refs/heads/review/pr-42",
        )

    def test_worktree_continues_from_latest_remote_when_main_dirty(self):
        repo = self._clone_main()
        (repo / "README.md").write_text("dirty main\n")

        latest_sha = self._commit_file(self.seed, "fresh.txt", "fresh\n", "new remote commit")
        git(self.seed, "push", "origin", "main")

        res = repo_sh("worktree", str(repo), "feat/fresh")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        wt = Path(res.stdout.strip())
        self.assertEqual(git(wt, "rev-parse", "HEAD").stdout.strip(), latest_sha)
        self.assertEqual((repo / "README.md").read_text(), "dirty main\n")

    # --- preflight ---

    def test_preflight_up_to_date_leaves_commits_and_files_untouched(self):
        repo = self._clone_main()
        wt = Path(repo_sh("worktree", str(repo), "feat/ok").stdout.strip())
        commit_sha = self._commit_file(wt, "ok.txt", "ok\n", "feature commit")

        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("1 ahead, 0 behind", res.stdout)
        self.assertEqual(git(wt, "rev-parse", "HEAD").stdout.strip(), commit_sha)
        self.assertEqual((wt / "ok.txt").read_text(), "ok\n")

    def test_preflight_behind_fails_then_passes_after_merge(self):
        repo = self._clone_main()
        wt = Path(repo_sh("worktree", str(repo), "feat/behind").stdout.strip())
        self._commit_file(wt, "feat.txt", "feat\n", "feat commit")

        self._commit_file(self.seed, "main.txt", "main\n", "main advances")
        git(self.seed, "push", "origin", "main")

        fail = repo_sh("preflight", str(wt))
        self.assertEqual(fail.returncode, 2)
        self.assertIn("1 ahead, 1 behind", fail.stdout)
        self.assertIn("Rebase:", fail.stderr)
        self.assertIn("Merge:", fail.stderr)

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

        wt_res = repo_sh("worktree", str(repo), "base-feature")
        self.assertEqual(wt_res.returncode, 0, msg=wt_res.stderr)
        wt = Path(wt_res.stdout.strip())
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

    def test_preflight_shallow_clone_reports_accurate_behind_count(self):
        # Create an explicitly shallow clone (--depth 1)
        shallow_repo = self.codebases / "shallow"
        git(self.tmp, "clone", "--depth", "1", str(self.remote), str(shallow_repo))
        wt = Path(repo_sh("worktree", str(shallow_repo), "feat/shallow").stdout.strip())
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
        wt = Path(repo_sh("worktree", str(repo), "feat/dirty").stdout.strip())
        (wt / "uncommitted.txt").write_text("wip\n")

        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 2)

    def test_preflight_refuses_on_fetch_failure(self):
        repo = self._clone_main()
        wt = Path(repo_sh("worktree", str(repo), "feat/offline").stdout.strip())
        git(wt, "remote", "set-url", "origin", str(self.tmp / "does-not-exist.git"))

        res = repo_sh("preflight", str(wt))
        self.assertEqual(res.returncode, 2)
        self.assertIn("freshness unknown", res.stderr)

    def test_preflight_refuses_deleted_target_branch(self):
        repo = self._clone_main()
        git(self.seed, "checkout", "-b", "temp-target")
        self._commit_file(self.seed, "t.txt", "t\n", "temp target")
        git(self.seed, "push", "-u", "origin", "temp-target")

        wt = Path(repo_sh("worktree", str(repo), "feat/vs-temp").stdout.strip())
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
        wt = Path(repo_sh("worktree", str(repo), "feat/bad-target").stdout.strip())
        res = repo_sh("preflight", str(wt), "bad..branch")
        self.assertEqual(res.returncode, 2)

    # --- cleanup ---

    def test_cleanup_removes_pushed_worktree_and_branch(self):
        repo = self._clone_main()
        wt = Path(repo_sh("worktree", str(repo), "feat/done").stdout.strip())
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

        wt = Path(repo_sh("worktree", str(repo), "feat/wip").stdout.strip())
        (wt / "dirty.txt").write_text("wip\n")
        self.assertEqual(repo_sh("cleanup", str(wt)).returncode, 2)

        (wt / "dirty.txt").unlink()
        self._commit_file(wt, "local.txt", "unpushed\n", "unpushed commit")
        self.assertEqual(repo_sh("cleanup", str(wt)).returncode, 2)
        self.assertTrue(wt.exists())

    def test_cleanup_refuses_unpushed_work_after_default_branch_rename(self):
        repo = self._clone_main()
        wt = Path(repo_sh("worktree", str(repo), "feat/unpushed").stdout.strip())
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
        wt = Path(repo_sh("worktree", str(repo), "feat/det").stdout.strip())
        base_sha = git(wt, "rev-parse", "HEAD").stdout.strip()
        git(wt, "checkout", "--detach", base_sha)

        # Clean detached HEAD on a remote commit can be cleaned up
        res = repo_sh("cleanup", str(wt))
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertFalse(wt.exists())

        # Detached HEAD with unpushed commit must refuse
        wt2 = Path(repo_sh("worktree", str(repo), "feat/det2").stdout.strip())
        git(wt2, "checkout", "--detach", base_sha)
        self._commit_file(wt2, "x.txt", "x\n", "unpushed detached")
        self.assertEqual(repo_sh("cleanup", str(wt2)).returncode, 2)

    def test_cleanup_squash_merged_github_pr_via_gh(self):
        repo = self._clone_main()
        wt = Path(repo_sh("worktree", str(repo), "feat/squashed").stdout.strip())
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
        wt = Path(repo_sh("worktree", str(repo), "feat/gl-squashed").stdout.strip())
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

        ok_bin = self._write_fake_bin("glab", f'printf \'[{{"sha":"{sha}"}}]\'\n')
        ok_env = dict(env_base, PATH=f"{ok_bin}:{env_base['PATH']}")
        res = repo_sh("cleanup", str(wt), env=ok_env)
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertFalse(wt.exists())

    # --- status ---

    def test_status_audits_checkouts_and_worktrees(self):
        repo = self._clone_main("svc-a")
        wt = Path(repo_sh("worktree", str(repo), "feat/active").stdout.strip())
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
        for cmd in ("clone", "sync", "worktree", "preflight", "cleanup", "status"):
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
        wt = Path(repo_sh("worktree", str(repo), "feat/err").stdout.strip())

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
