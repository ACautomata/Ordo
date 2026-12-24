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

Run the same checks locally: `git config core.hooksPath .githooks` (once per clone), then `python3 .githooks/lib/lint_git.py check` and `python3 .githooks/lib/lint_python.py`.

## Python code style

Python rules (OOP first, composition over inheritance) are enforced deterministically by `.githooks/lib/lint_python.py` (config and coverage notes in `python-rules.toml`) on staged files in `pre-commit` and on all files in CI.
