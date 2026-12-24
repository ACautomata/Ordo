#!/usr/bin/env python3
"""Issue-driven lifecycle for short-lived branches.

Two responsibilities, run by .github/workflows/issue-branch-lifecycle.yml:
1. Close issues referenced with closing keywords (e.g. `Closes #12`) when their PR
   merges (GitHub only auto-closes issues for PRs merged into the default branch).
2. Delete short-lived branches (feature/*, release/*, hotfix/* per gitflow.toml) once
   every issue linked to the branch is closed. Branches are never deleted manually:
   the protect-short-lived-branches ruleset only lets GitHub Actions bypass deletion,
   and the local pre-push hook blocks manual pushes that delete them.

Branch-to-issue links come from closing keywords in the PR description and from
`issue-<number>` in the branch name. A branch is kept while any linked issue is still
open, while it has an open pull request, or when it has no linked issue at all. Issues
themselves are closed, never deleted. `--dry-run` previews all actions.

Usage:
    branch_lifecycle.py --pr NUMBER [--repo OWNER/REPO] [--dry-run]
    branch_lifecycle.py --issue NUMBER [--repo OWNER/REPO] [--dry-run]
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from subprocess import CompletedProcess, run
from typing import Pattern
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_CONFIG = ROOT / "gitflow.toml"
URL_REF = re.compile(
    r"^https?://github\.com/(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)/issues/(?P<number>\d+)$"
)
SHORT_REF = re.compile(
    r"^(?:(?P<repo>[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+))?#(?P<number>\d+)$"
)


@dataclass(frozen=True)
class IssueRef:
    repo: str
    number: int


@dataclass
class LifecycleReport:
    closed_issues: list[int] = field(default_factory=list)
    deleted_branches: list[str] = field(default_factory=list)


class LifecycleRules:
    def __init__(
        self,
        closing_patterns: list[Pattern[str]],
        branch_issue_patterns: list[Pattern[str]],
        short_lived_patterns: list[Pattern[str]],
        protected: list[str],
    ) -> None:
        self.closing_patterns = closing_patterns
        self.branch_issue_patterns = branch_issue_patterns
        self.short_lived_patterns = short_lived_patterns
        self.protected = protected

    @classmethod
    def from_file(cls, path: Path) -> LifecycleRules:
        with path.open("rb") as fh:
            rules = tomllib.load(fh)
        closing: list[Pattern[str]] = []
        for pattern in rules.get("pull_request", {}).get("closing_patterns", []):
            compiled = re.compile(pattern)
            if "ref" not in compiled.groupindex:
                raise SystemExit(f"closing pattern is missing a named group 'ref': {pattern}")
            closing.append(compiled)
        branch_issue: list[Pattern[str]] = []
        for pattern in rules.get("lifecycle", {}).get("branch_issue_patterns", []):
            compiled = re.compile(pattern)
            if "ref" not in compiled.groupindex:
                raise SystemExit(f"branch issue pattern is missing a named group 'ref': {pattern}")
            branch_issue.append(compiled)
        branches = rules.get("branches", {})
        short_lived = [
            re.compile(t["pattern"])
            for t in branches.get("types", [])
            if t.get("short_lived") and t.get("pattern")
        ]
        return cls(closing, branch_issue, short_lived, list(branches.get("protected", [])))

    def is_short_lived(self, branch: str) -> bool:
        if branch in self.protected:
            return False
        return any(p.fullmatch(branch) for p in self.short_lived_patterns)


class RefFinder:
    def __init__(self, rules: LifecycleRules) -> None:
        self.rules = rules

    def from_body(self, body: str) -> list[IssueRef]:
        refs: list[IssueRef] = []
        for pattern in self.rules.closing_patterns:
            for match in pattern.finditer(body or ""):
                ref = self.parse(match.group("ref"))
                if ref is not None and ref not in refs:
                    refs.append(ref)
        return refs

    def from_branch(self, branch: str) -> list[int]:
        numbers: list[int] = []
        for pattern in self.rules.branch_issue_patterns:
            for match in pattern.finditer(branch):
                number = int(match.group("ref"))
                if number not in numbers:
                    numbers.append(number)
        return numbers

    def parse(self, ref: str) -> IssueRef | None:
        url = URL_REF.match(ref)
        if url:
            return IssueRef(url.group("repo"), int(url.group("number")))
        short = SHORT_REF.match(ref)
        if short:
            return IssueRef(short.group("repo") or "", int(short.group("number")))
        return None


class GitHubGateway:
    def __init__(self, cwd: Path, repo: str | None) -> None:
        self.cwd = cwd
        self.repo = repo

    def gh(self, *args: str) -> CompletedProcess[str]:
        return run(["gh", *args], cwd=self.cwd, text=True, capture_output=True)

    def repo_name(self) -> str:
        if self.repo:
            return self.repo
        result = self.gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
        if result.returncode != 0:
            raise SystemExit(f"cannot determine repository: {result.stderr.strip()}")
        self.repo = result.stdout.strip()
        return self.repo

    def pr(self, number: int) -> dict | None:
        result = self.gh(
            "pr", "view", str(number), "--repo", self.repo_name(),
            "--json", "number,state,mergedAt,headRefName,baseRefName,body",
        )
        if result.returncode != 0:
            print(f"warning: cannot read PR #{number}: {result.stderr.strip()}", file=sys.stderr)
            return None
        try:
            return json.loads(result.stdout)
        except json.JSONDecodeError:
            return None

    def closed_prs(self, limit: int = 1000) -> list[dict]:
        result = self.gh(
            "pr", "list", "--repo", self.repo_name(), "--state", "closed", "--limit", str(limit),
            "--json", "number,state,mergedAt,headRefName,baseRefName,body",
        )
        if result.returncode != 0:
            print(f"warning: cannot list closed PRs: {result.stderr.strip()}", file=sys.stderr)
            return []
        try:
            data = json.loads(result.stdout)
        except json.JSONDecodeError:
            return []
        return data if isinstance(data, list) else []

    def open_prs_for_head(self, branch: str) -> list[int]:
        result = self.gh(
            "pr", "list", "--repo", self.repo_name(), "--state", "open",
            "--head", branch, "--json", "number",
        )
        if result.returncode != 0:
            return []
        try:
            return [item["number"] for item in json.loads(result.stdout) if "number" in item]
        except (json.JSONDecodeError, TypeError):
            return []

    def issue_state(self, number: int) -> str | None:
        result = self.gh("issue", "view", str(number), "--repo", self.repo_name(), "--json", "state", "--jq", ".state")
        if result.returncode != 0:
            return None
        return result.stdout.strip()

    def close_issue(self, number: int, comment: str) -> bool:
        result = self.gh("issue", "close", str(number), "--repo", self.repo_name(), "--comment", comment)
        if result.returncode != 0:
            print(f"warning: failed to close #{number}: {result.stderr.strip()}", file=sys.stderr)
            return False
        return True

    def issue_has_marker(self, number: int, marker: str) -> bool:
        result = self.gh(
            "api", f"repos/{self.repo_name()}/issues/{number}/comments", "--jq", ".[].body"
        )
        if result.returncode != 0:
            return False
        return marker in result.stdout

    def comment_issue(self, number: int, body: str) -> None:
        self.gh("issue", "comment", str(number), "--repo", self.repo_name(), "--body", body)

    def branch_exists(self, branch: str) -> bool:
        encoded = quote(branch, safe="")
        result = self.gh("api", f"repos/{self.repo_name()}/branches/{encoded}", "--jq", ".name")
        return result.returncode == 0

    def delete_branch(self, branch: str) -> CompletedProcess[str]:
        encoded = quote(branch, safe="")
        return self.gh("api", "-X", "DELETE", f"repos/{self.repo_name()}/git/refs/heads/{encoded}")


class BranchLifecycle:
    def __init__(self, gateway: GitHubGateway, rules: LifecycleRules, dry_run: bool = False) -> None:
        self.gateway = gateway
        self.rules = rules
        self.finder = RefFinder(rules)
        self.dry_run = dry_run
        self.report = LifecycleReport()

    def local_issue_numbers(self, refs: list[IssueRef]) -> set[int]:
        repo = self.gateway.repo_name().lower()
        numbers: set[int] = set()
        for ref in refs:
            if ref.repo and ref.repo.lower() != repo:
                print(f"skip #{ref.number}: belongs to {ref.repo}, not {self.gateway.repo_name()}")
                continue
            numbers.add(ref.number)
        return numbers

    def close_linked_issues(self, pr: dict) -> set[int]:
        numbers = self.local_issue_numbers(self.finder.from_body(pr.get("body") or ""))
        if not pr.get("mergedAt"):
            print(f"PR #{pr['number']} was closed without merging; linked issues are left open")
            return set()
        for number in sorted(numbers):
            state = self.gateway.issue_state(number)
            if state is None:
                print(f"skip #{number}: not found")
                continue
            if state == "CLOSED":
                print(f"issue #{number}: already closed")
                continue
            comment = f"Closed automatically: linked pull request #{pr['number']} was merged."
            if self.dry_run:
                print(f"[dry-run] would close issue #{number}")
                continue
            if self.gateway.close_issue(number, comment):
                self.report.closed_issues.append(number)
                print(f"closed issue #{number}")
        return numbers

    def issues_for_branch(self, branch: str, prs: list[dict]) -> set[int]:
        numbers = set(self.finder.from_branch(branch))
        for pr in prs:
            if pr.get("headRefName") != branch:
                continue
            numbers |= self.local_issue_numbers(self.finder.from_body(pr.get("body") or ""))
        return numbers

    def cleanup_branch(self, branch: str, prs: list[dict]) -> None:
        if not self.rules.is_short_lived(branch):
            print(f"skip branch {branch}: not a short-lived branch")
            return
        if not self.gateway.branch_exists(branch):
            print(f"skip branch {branch}: already deleted")
            return
        open_prs = self.gateway.open_prs_for_head(branch)
        if open_prs:
            print(f"keep branch {branch}: still used by open PR(s) {open_prs}")
            return
        linked = self.issues_for_branch(branch, prs)
        if not linked:
            print(f"keep branch {branch}: no linked issue found")
            return
        open_issues = [n for n in sorted(linked) if self.gateway.issue_state(n) != "CLOSED"]
        if open_issues:
            print(f"keep branch {branch}: linked issue(s) still open: {open_issues}")
            return
        if self.dry_run:
            print(f"[dry-run] would delete branch {branch} (issues {sorted(linked)} closed)")
            return
        result = self.gateway.delete_branch(branch)
        if result.returncode != 0:
            print(f"warning: failed to delete branch {branch}: {result.stderr.strip()}", file=sys.stderr)
            return
        self.report.deleted_branches.append(branch)
        print(f"deleted branch {branch}")
        for number in sorted(linked):
            marker = f"<!-- branch-lifecycle:deleted:{branch} -->"
            if not self.gateway.issue_has_marker(number, marker):
                self.gateway.comment_issue(
                    number,
                    f"{marker}\nShort-lived branch `{branch}` was deleted automatically because its linked issue(s) are closed.",
                )

    def candidate_branches(self, prs: list[dict], seed_branches: set[str], focus_issues: set[int]) -> list[str]:
        candidates = set(seed_branches)
        for pr in prs:
            branch = pr.get("headRefName") or ""
            if not self.rules.is_short_lived(branch):
                continue
            if self.issues_for_branch(branch, prs) & focus_issues:
                candidates.add(branch)
        return sorted(candidates)

    def run_for_pr(self, pr_number: int) -> LifecycleReport:
        pr = self.gateway.pr(pr_number)
        if pr is None:
            return self.report
        if pr.get("state") != "CLOSED":
            print(f"PR #{pr_number} is {pr.get('state')}; lifecycle cleanup runs on closed PRs")
            return self.report
        focus_issues = self.close_linked_issues(pr)
        prs = [p for p in self.gateway.closed_prs() if p.get("number") != pr_number] + [pr]
        head = pr.get("headRefName") or ""
        seeds = {head} if self.rules.is_short_lived(head) else set()
        for branch in self.candidate_branches(prs, seeds, focus_issues):
            self.cleanup_branch(branch, prs)
        return self.report

    def run_for_issue(self, issue_number: int) -> LifecycleReport:
        state = self.gateway.issue_state(issue_number)
        if state != "CLOSED":
            print(f"issue #{issue_number} is {state}; nothing to clean")
            return self.report
        prs = self.gateway.closed_prs()
        seeds: set[str] = set()
        for pr in prs:
            branch = pr.get("headRefName") or ""
            linked = self.local_issue_numbers(self.finder.from_body(pr.get("body") or ""))
            if issue_number in linked or issue_number in self.finder.from_branch(branch):
                if self.rules.is_short_lived(branch):
                    seeds.add(branch)
        for branch in self.candidate_branches(prs, seeds, {issue_number}):
            self.cleanup_branch(branch, prs)
        return self.report


class Cli:
    def parse(self, argv: list[str] | None) -> argparse.Namespace:
        parser = argparse.ArgumentParser(description="Close linked issues and clean up their short-lived branches.")
        parser.add_argument("--config", default=str(DEFAULT_CONFIG))
        source = parser.add_mutually_exclusive_group(required=True)
        source.add_argument("--pr", type=int, help="closed pull request number")
        source.add_argument("--issue", type=int, help="closed issue number")
        parser.add_argument("--repo", help="OWNER/REPO (default: current repository)")
        parser.add_argument("--dry-run", action="store_true", help="print actions without changing anything")
        return parser.parse_args(argv)

    def execute(self, argv: list[str] | None) -> int:
        args = self.parse(argv)
        rules = LifecycleRules.from_file(Path(args.config))
        lifecycle = BranchLifecycle(GitHubGateway(ROOT, args.repo), rules, args.dry_run)
        if args.pr is not None:
            lifecycle.run_for_pr(args.pr)
        else:
            lifecycle.run_for_issue(args.issue)
        return 0


def main(argv: list[str] | None = None) -> int:
    return Cli().execute(argv)


if __name__ == "__main__":
    sys.exit(main())
