## Agent skills

### Issue tracker

GitHub Issues on this repository. See `docs/agents/issue-tracker.md`.

### Triage labels

See `docs/agents/triage-labels.md`.

### Domain docs

Single-context layout (`GLOSSARY.md` at root, ADRs in `docs/adr/`). See `docs/agents/domain.md`.

## Development workflow

Git Flow + Conventional Commits: rules live in `gitflow.toml`, process in `docs/agents/git-flow.md`.

Run the same checks locally: `git config core.hooksPath .githooks` (once per clone), then `python3 scripts/lint_git.py check`.
