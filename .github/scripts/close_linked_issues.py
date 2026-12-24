#!/usr/bin/env python3
"""Close issues referenced with closing keywords in a merged PR description.

GitHub only auto-closes issues when a PR merges into the repository's default
branch. This script implements the same closing-keyword behavior for PRs
merged into other branches (e.g. `develop` in Git Flow).

Patterns are loaded from `[pull_request].closing_patterns` in gitflow.toml;
each must define a named group `ref`. Only references to issues in the current
repository are closed. Issues that are already closed are skipped.

Usage:
    close_linked_issues.py --body TEXT [--repo OWNER/REPO] [--dry-run]
    close_linked_issues.py --body-file FILE [--repo OWNER/REPO] [--dry-run]
"""

from __future__ import annotations

import argparse
import re
import sys
import tomllib
from dataclasses import dataclass
from pathlib import Path
from subprocess import CompletedProcess, run
from typing import Pattern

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


class PatternLoader:
    def load(self, path: Path) -> list[Pattern[str]]:
        with path.open("rb") as fh:
            rules = tomllib.load(fh)
        raw = rules.get("pull_request", {}).get("closing_patterns", [])
        patterns: list[Pattern[str]] = []
        for pattern in raw:
            compiled = re.compile(pattern)
            if "ref" not in compiled.groupindex:
                raise SystemExit(f"closing pattern is missing a named group 'ref': {pattern}")
            patterns.append(compiled)
        return patterns


class RefFinder:
    def __init__(self, patterns: list[Pattern[str]]) -> None:
        self.patterns = patterns

    def find(self, body: str) -> list[IssueRef]:
        refs: list[IssueRef] = []
        for pattern in self.patterns:
            for match in pattern.finditer(body):
                ref = self.parse(match.group("ref"))
                if ref is not None and ref not in refs:
                    refs.append(ref)
        return refs

    def parse(self, ref: str) -> IssueRef | None:
        url = URL_REF.match(ref)
        if url:
            return IssueRef(url.group("repo"), int(url.group("number")))
        short = SHORT_REF.match(ref)
        if short:
            return IssueRef(short.group("repo") or "", int(short.group("number")))
        return None


class IssueGateway:
    def __init__(self, cwd: Path) -> None:
        self.cwd = cwd

    def gh(self, *args: str) -> CompletedProcess[str]:
        return run(["gh", *args], cwd=self.cwd, text=True, capture_output=True)

    def current_repo(self) -> str:
        result = self.gh("repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner")
        if result.returncode != 0:
            raise SystemExit(f"cannot determine repository: {result.stderr.strip()}")
        return result.stdout.strip()

    def state(self, repo: str, number: int) -> str | None:
        result = self.gh("issue", "view", str(number), "--repo", repo, "--json", "state", "--jq", ".state")
        if result.returncode != 0:
            return None
        return result.stdout.strip()

    def close(self, repo: str, number: int, comment: str) -> CompletedProcess[str]:
        return self.gh("issue", "close", str(number), "--repo", repo, "--comment", comment)


class IssueCloser:
    def __init__(self, gateway: IssueGateway, default_repo: str | None, pr_number: str | None, dry_run: bool) -> None:
        self.gateway = gateway
        self.default_repo = default_repo
        self.pr_number = pr_number
        self.dry_run = dry_run
        self.closed_count = 0

    def run(self, refs: list[IssueRef]) -> int:
        repo = self.default_repo
        if refs and not repo:
            repo = self.gateway.current_repo()
        for ref in refs:
            self.process(ref, repo)
        return self.closed_count

    def process(self, ref: IssueRef, repo: str | None) -> None:
        if ref.repo and repo and ref.repo.lower() != repo.lower():
            print(f"skip #{ref.number}: belongs to {ref.repo}, not {repo}")
            return
        target_repo = ref.repo or repo
        if not target_repo:
            print(f"skip #{ref.number}: no repository specified")
            return
        state = self.gateway.state(target_repo, ref.number)
        if state is None:
            print(f"skip #{ref.number}: not found in {target_repo}")
            return
        if state == "CLOSED":
            print(f"skip #{ref.number}: already closed")
            return
        if self.dry_run:
            print(f"would close #{ref.number} in {target_repo}")
            return
        result = self.gateway.close(target_repo, ref.number, self.comment())
        if result.returncode != 0:
            print(f"failed to close #{ref.number}: {result.stderr.strip()}", file=sys.stderr)
            return
        print(f"closed #{ref.number} in {target_repo}")
        self.closed_count += 1

    def comment(self) -> str:
        if self.pr_number:
            return f"Closed automatically: linked pull request #{self.pr_number} was merged."
        return "Closed automatically: linked pull request was merged."


class Cli:
    def parse(self, argv: list[str] | None) -> argparse.Namespace:
        parser = argparse.ArgumentParser(
            description="Close issues referenced by closing keywords in a PR description."
        )
        parser.add_argument("--config", default=str(DEFAULT_CONFIG))
        body = parser.add_mutually_exclusive_group(required=True)
        body.add_argument("--body", help="pull request description text")
        body.add_argument("--body-file", help="file containing the pull request description")
        parser.add_argument("--repo", help="OWNER/REPO (default: current repository)")
        parser.add_argument("--dry-run", action="store_true", help="print actions without closing")
        parser.add_argument("--pr", help="pull request number, for the closing comment")
        return parser.parse_args(argv)

    def execute(self, argv: list[str] | None) -> int:
        args = self.parse(argv)
        text = Path(args.body_file).read_text(encoding="utf-8") if args.body_file else args.body
        patterns = PatternLoader().load(Path(args.config))
        refs = RefFinder(patterns).find(text or "")
        closer = IssueCloser(IssueGateway(ROOT), args.repo, args.pr, args.dry_run)
        closer.run(refs)
        return 0


def main(argv: list[str] | None = None) -> int:
    return Cli().execute(argv)


if __name__ == "__main__":
    sys.exit(main())
