from __future__ import annotations

import importlib.util
import sys
import tempfile
import tomllib
import unittest
from pathlib import Path
from subprocess import CompletedProcess, run
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LINT_GIT_PATH = ROOT / ".githooks" / "lib" / "lint_git.py"
LIFECYCLE_PATH = ROOT / ".github" / "scripts" / "branch_lifecycle.py"
BOOTSTRAP_PATH = ROOT / ".github" / "scripts" / "bootstrap_repo.py"
PRE_PUSH_PATH = ROOT / ".githooks" / "pre-push"
ZERO_SHA = "0" * 40


class ModuleLoader:
    def load(self, name: str, path: Path) -> object:
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module


lint_git = ModuleLoader().load("lint_git", LINT_GIT_PATH)
branch_lifecycle = ModuleLoader().load("branch_lifecycle", LIFECYCLE_PATH)
bootstrap_repo = ModuleLoader().load("bootstrap_repo", BOOTSTRAP_PATH)


class InMemoryGitHubGateway:
    def __init__(self, issues: dict[int, str], prs: list[dict], branches: list[str]) -> None:
        self.issues = dict(issues)
        self.prs = [dict(p) for p in prs]
        self.branches = set(branches)
        self.deleted: list[str] = []
        self.restored: list[tuple[str, str]] = []
        self.comments: list[tuple[int, str]] = []

    def repo_name(self) -> str:
        return "owner/repo"

    def pr(self, number: int) -> dict | None:
        return next((dict(p) for p in self.prs if p["number"] == number), None)

    def closed_prs(self, limit: int = 1000) -> list[dict]:
        return [dict(p) for p in self.prs if p["state"] != "OPEN"][:limit]

    def open_prs(self) -> list[dict]:
        return [dict(p) for p in self.prs if p["state"] == "OPEN"]

    def open_pr_numbers_for_head(self, branch: str, open_prs: list[dict]) -> list[int]:
        return [int(p["number"]) for p in open_prs if p.get("headRefName") == branch]

    def issue_state(self, number: int) -> str | None:
        return self.issues.get(number)

    def close_issue(self, number: int, comment: str) -> bool:
        self.issues[number] = "CLOSED"
        return True

    def issue_has_marker(self, number: int, marker: str) -> bool:
        return any(n == number and marker in body for n, body in self.comments)

    def comment_issue(self, number: int, body: str) -> None:
        self.comments.append((number, body))

    def branch_exists(self, branch: str) -> bool:
        return branch in self.branches

    def list_remote_branches(self) -> list[str]:
        return sorted(self.branches)

    def restore_branch(self, branch: str, sha: str) -> bool:
        self.branches.add(branch)
        self.restored.append((branch, sha))
        return True

    def delete_branch(self, branch: str) -> CompletedProcess[str]:
        self.branches.discard(branch)
        self.deleted.append(branch)
        return CompletedProcess(["gh"], 0, "", "")


class BranchRulesTest(unittest.TestCase):
    def setUp(self) -> None:
        with (ROOT / "gitflow.toml").open("rb") as fh:
            self.rules = tomllib.load(fh)

    def test_manual_deletion_blocked_for_short_lived_and_protected(self) -> None:
        rules = lint_git.BranchRules(self.rules)
        for branch in ("main", "develop", "feature/login", "release/0.1.0", "hotfix/0.1.1"):
            self.assertNotEqual([], rules.check_deletion(branch), branch)
        self.assertEqual([], rules.check_deletion("support/1.x"))

    def test_pre_push_rejects_deleting_release_branch(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            lib_dir = root / ".githooks" / "lib"
            lib_dir.mkdir(parents=True)
            (lib_dir / "lint_git.py").write_text(LINT_GIT_PATH.read_text(encoding="utf-8"), encoding="utf-8")
            (root / "gitflow.toml").write_text((ROOT / "gitflow.toml").read_text(encoding="utf-8"), encoding="utf-8")
            hook = root / ".githooks" / "pre-push"
            hook.write_text(PRE_PUSH_PATH.read_text(encoding="utf-8"), encoding="utf-8")

            for branch in ("release/0.1.0", "feature/old-name", "main"):
                stdin = f"delete {ZERO_SHA} refs/heads/{branch} {'1' * 40}\n"
                rc = run(["sh", str(hook)], cwd=root, input=stdin, text=True, capture_output=True)
                self.assertNotEqual(0, rc.returncode, f"deletion of {branch} should be rejected: {rc.stdout}")

            stdin = f"delete {ZERO_SHA} refs/heads/support/1.x {'1' * 40}\n"
            rc = run(["sh", str(hook)], cwd=root, input=stdin, text=True, capture_output=True)
            self.assertEqual(0, rc.returncode, rc.stderr)

    def test_linter_cli_deletion_and_sync_pr(self) -> None:
        rc = run(
            [sys.executable, str(LINT_GIT_PATH), "--config", str(ROOT / "gitflow.toml"), "deletion", "release/0.1.0"],
            capture_output=True, text=True,
        )
        self.assertEqual(1, rc.returncode)

        sync_ok = run(
            [sys.executable, str(LINT_GIT_PATH), "pull-request", "main", "develop", "--body", "Sync main back into develop. Ref https://github.com/o/r/issues/3"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(0, sync_ok.returncode, sync_ok.stderr)

        sync_no_link = run(
            [sys.executable, str(LINT_GIT_PATH), "pull-request", "main", "develop", "--body", "Sync without issue link"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(1, sync_no_link.returncode)

        bad_target = run(
            [sys.executable, str(LINT_GIT_PATH), "pull-request", "release/0.1.0", "develop", "--body", "Closes #3"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(1, bad_target.returncode)


class BranchLifecycleTest(unittest.TestCase):
    def setUp(self) -> None:
        self.lifecycle_rules = branch_lifecycle.LifecycleRules.from_file(ROOT / "gitflow.toml")

    def make_pr(self, number: int, head: str, body: str, state: str | None = None, merged: bool = True) -> dict:
        effective_state = state if state is not None else ("MERGED" if merged else "CLOSED")
        return {
            "number": number,
            "headRefName": head,
            "headRefOid": f"sha-{number}",
            "baseRefName": "develop",
            "body": body,
            "state": effective_state,
            "mergedAt": "2026-01-01T00:00:00Z" if merged else None,
        }

    def engine(self, gateway: InMemoryGitHubGateway) -> object:
        return branch_lifecycle.BranchLifecycle(gateway, self.lifecycle_rules, dry_run=False)

    def test_release_branch_deleted_only_after_its_issue_closes(self) -> None:
        prs = [
            self.make_pr(10, "feature/one", "Closes #1"),
            self.make_pr(4, "release/0.1.0", "Closes #3", state="CLOSED", merged=True),
        ]
        gateway = InMemoryGitHubGateway(
            {1: "CLOSED", 3: "OPEN"},
            prs,
            ["feature/one", "release/0.1.0"],
        )
        engine = self.engine(gateway)
        engine.run_for_pr(10)
        self.assertEqual(["feature/one"], gateway.deleted)
        self.assertIn("release/0.1.0", gateway.branches)

        gateway.issues[3] = "CLOSED"
        engine.run_for_issue(3)
        self.assertEqual(["feature/one", "release/0.1.0"], gateway.deleted)
        self.assertEqual(set(), gateway.branches)

    def test_unmerged_release_pr_close_does_not_close_issue_so_branch_stays(self) -> None:
        prs = [self.make_pr(4, "release/0.1.0", "Closes #3", state="CLOSED", merged=False)]
        gateway = InMemoryGitHubGateway({3: "OPEN"}, prs, ["release/0.1.0"])
        engine = self.engine(gateway)
        engine.run_for_pr(4)
        self.assertEqual("OPEN", gateway.issues[3])
        self.assertIn("release/0.1.0", gateway.branches)

    def test_multi_issue_branch_waits_for_all_linked_issues(self) -> None:
        prs = [self.make_pr(20, "feature/multi", "Closes #7\nCloses #8")]
        gateway = InMemoryGitHubGateway({7: "CLOSED", 8: "OPEN"}, prs, ["feature/multi"])
        engine = self.engine(gateway)
        engine.run_for_issue(7)
        self.assertIn("feature/multi", gateway.branches)

        gateway.issues[8] = "CLOSED"
        engine.run_for_issue(8)
        self.assertIn("feature/multi", gateway.deleted)

    def test_branch_kept_while_open_pr_or_unlinked(self) -> None:
        prs = [
            self.make_pr(30, "feature/open-pr", "Closes #30"),
            self.make_pr(31, "feature/no-issue", "some description", state="CLOSED", merged=False),
        ]
        gateway = InMemoryGitHubGateway(
            {30: "CLOSED", 31: "CLOSED"},
            prs + [self.make_pr(32, "feature/open-pr", "Closes #30", state="OPEN", merged=False)],
            ["feature/open-pr", "feature/no-issue", "support/1.x"],
        )
        engine = self.engine(gateway)
        engine.run_for_issue(30)
        engine.run_for_issue(31)
        self.assertEqual([], gateway.deleted)

    def test_branch_issue_number_pattern_and_dedup_comment(self) -> None:
        prs = [self.make_pr(40, "feature/issue-55-login", "Ref #55", state="CLOSED", merged=False)]
        gateway = InMemoryGitHubGateway({55: "CLOSED"}, prs, ["feature/issue-55-login"])
        engine = self.engine(gateway)
        engine.run_for_issue(55)
        engine.run_for_issue(55)
        self.assertEqual(1, gateway.deleted.count("feature/issue-55-login"))
        self.assertEqual(1, len(gateway.comments))

    def test_release_branch_bound_via_pr_body_deleted_once_issue_closed_and_pr_merged(self) -> None:
        open_pr = self.make_pr(4, "release/0.1.0", "Closes #3", state="OPEN", merged=False)
        gateway = InMemoryGitHubGateway({3: "OPEN"}, [open_pr], ["release/0.1.0"])

        self.engine(gateway).run_for_issue(3)
        self.assertIn("release/0.1.0", gateway.branches)
        self.assertEqual("OPEN", gateway.issues[3])

        gateway.issues[3] = "CLOSED"
        self.engine(gateway).run_for_issue(3)
        self.assertIn("release/0.1.0", gateway.branches)

        gateway.prs[0]["state"] = "MERGED"
        gateway.prs[0]["mergedAt"] = "2026-12-24T00:00:00Z"
        gateway.prs[0]["baseRefName"] = "main"
        self.engine(gateway).run_for_pr(4)
        self.assertEqual(["release/0.1.0"], gateway.deleted)

    def test_sweep_cleans_leftover_branches_with_closed_issues_only(self) -> None:
        prs = [
            self.make_pr(50, "release/0.1.0", "Closes #3"),
            self.make_pr(51, "feature/done", "Closes #50"),
        ]
        gateway = InMemoryGitHubGateway(
            {3: "CLOSED", 50: "CLOSED", 51: "OPEN"},
            prs + [self.make_pr(52, "feature/done", "Closes #51", state="OPEN", merged=False)],
            ["release/0.1.0", "feature/done", "main", "develop"],
        )
        self.engine(gateway).run_sweep()
        self.assertEqual(["release/0.1.0"], gateway.deleted)
        self.assertIn("feature/done", gateway.branches)
        self.assertIn("main", gateway.branches)

    def test_manual_deletion_on_github_restored_when_issue_open(self) -> None:
        prs = [
            self.make_pr(60, "feature/live", "Closes #60", state="OPEN", merged=False),
            self.make_pr(61, "feature/finished", "Closes #61"),
        ]
        gateway = InMemoryGitHubGateway(
            {60: "OPEN", 61: "CLOSED"},
            prs,
            [],  # branches were deleted on GitHub already
        )
        engine = self.engine(gateway)
        engine.run_for_deleted_ref("feature/live")
        self.assertIn("feature/live", gateway.branches)
        self.assertEqual([("feature/live", "sha-60")], gateway.restored)
        self.assertEqual(1, len(gateway.comments))

        engine.run_for_deleted_ref("feature/finished")
        self.assertNotIn("feature/finished", gateway.branches)

    def test_merged_pr_state_is_merged_not_closed(self) -> None:
        pr = self.make_pr(70, "feature/real-gh-state", "Closes #70")
        self.assertEqual("MERGED", pr["state"])
        gateway = InMemoryGitHubGateway({70: "OPEN"}, [pr], ["feature/real-gh-state"])
        engine = self.engine(gateway)
        engine.run_for_pr(70)
        self.assertEqual("CLOSED", gateway.issues[70])
        self.assertIn("feature/real-gh-state", gateway.deleted)

    def test_lint_pr_missing_issue_reports_link_violation_once(self) -> None:
        rc = run(
            [sys.executable, str(LINT_GIT_PATH), "pull-request", "feature/thing", "develop", "--body", "no link here", "--range", "HEAD..HEAD"],
            cwd=ROOT, capture_output=True, text=True,
        )
        self.assertEqual(1, rc.returncode)
        self.assertEqual(1, rc.stderr.count("pull request description must link an issue"), rc.stderr)

    def test_deleted_ref_restores_from_closed_pr_when_only_unrelated_open_prs_exist(self) -> None:
        prs = [
            self.make_pr(80, "feature/old", "Closes #80"),
            self.make_pr(81, "feature/unrelated", "Closes #81", state="OPEN", merged=False),
        ]
        gateway = InMemoryGitHubGateway({80: "OPEN", 81: "OPEN"}, prs, [])
        self.engine(gateway).run_for_deleted_ref("feature/old")
        self.assertIn("feature/old", gateway.branches)
        self.assertEqual([("feature/old", "sha-80")], gateway.restored)

    def test_failed_open_pr_lookup_aborts_without_deleting_branch(self) -> None:
        prs = [self.make_pr(90, "feature/done", "Closes #90")]
        gateway = InMemoryGitHubGateway({90: "CLOSED"}, prs, ["feature/done"])

        def raise_outage() -> list[dict]:
            raise SystemExit("cannot list open PRs, aborting before any branch deletion: simulated outage")

        gateway.open_prs = raise_outage  # type: ignore[method-assign]
        engine = self.engine(gateway)
        with self.assertRaises(SystemExit):
            engine.run_for_issue(90)
        with self.assertRaises(SystemExit):
            engine.run_sweep()
        self.assertIn("feature/done", gateway.branches)
        self.assertEqual([], gateway.deleted)

    def test_real_gateway_pr_list_failure_raises_system_exit(self) -> None:
        gateway = branch_lifecycle.GitHubGateway(ROOT, "owner/repo")

        def failing_gh(*args: str) -> CompletedProcess[str]:
            return CompletedProcess(args, 1, "", "HTTP 502")

        gateway.gh = failing_gh
        with self.assertRaises(SystemExit):
            gateway.open_prs()
        with self.assertRaises(SystemExit):
            gateway.closed_prs()


class BootstrapSettingsTest(unittest.TestCase):
    def test_ruleset_fingerprint_changes_and_repo_settings_disables_auto_delete(self) -> None:
        with mock.patch.object(bootstrap_repo.Bootstrapper, "load_state", return_value={}):
            b = bootstrap_repo.Bootstrapper(auto=True, dry_run=False)
        fp1 = b.ruleset_fingerprint()
        self.assertEqual(64, len(fp1))

        calls: list[tuple[str, ...]] = []

        def fake_gh(*args: str, env: object = None, input_text: str | None = None) -> CompletedProcess[str]:
            calls.append(args)
            if "--jq" in args:
                return CompletedProcess(args, 0, "true\n", "")
            return CompletedProcess(args, 0, "", "")

        b.gh = fake_gh  # type: ignore[method-assign]
        b.step_repo_settings()
        self.assertTrue(b.done.get("repo_settings"))
        self.assertTrue(any("-X" in c and "PATCH" in c for c in calls))


if __name__ == "__main__":
    unittest.main()
