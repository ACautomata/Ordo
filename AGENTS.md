# Repository Guidelines

## Agent skills

### Issue tracker

GitHub Issues on this repository. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role label vocabulary (`needs-triage`, `needs-info`, `ready-for-agent`, `ready-for-human`, `wontfix`). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` at root, ADRs in `docs/adr/`). See `docs/agents/domain.md`.

## Development workflow

Git Flow + Conventional Commits: rules live in `gitflow.toml`, process in `docs/agents/git-flow.md`.

Short-lived branches (`feature/*`, `release/*`, `hotfix/*`) are deleted **only** by GitHub Actions when their linked issues close. Never merge PRs with `--delete-branch`, and never delete them via `git push --delete` or the API. Merge feature/release/hotfix PRs with squash; merge `main` → `develop` sync PRs with a merge commit.

Run the same checks locally: `make hooks` (once per clone), then `make check` (or `make lint-git` / `make lint-python`).

After the session creates a PR, review autofix hooks listen to that PR's AI review and return results to the session (persisted across Claude Code restarts). Each hook message restates the rules: fix real defects and push; reject invalid findings with `FINDING=F001 REASON='...' make review-dismiss`; reply and resolve review threads with `THREAD=<id> REPLY='...' make review-resolve`; restart paused reviews with `make review-restart`. A Stop hook reminds once if delivered items are still unhandled.

## Task runner

Every task runs through the root `Makefile` (`make help` lists targets); task code lives under `.github/` and `.githooks/lib/`. Never add a `scripts/` directory or call task code by file path from hooks, CI, or docs.

## Python code style

Python rules (OOP first, composition over inheritance) are enforced deterministically by `.githooks/lib/lint_python.py` (config and coverage notes in `python-rules.toml`) on staged files in `pre-commit` and on all files in CI (`make lint-python`).
