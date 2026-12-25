# Ordo task runner. Every task runs through `make`; each target only invokes code in
# `.github/` and `.githooks/lib/`. Hooks, CI workflows and docs call these targets.

PYTHON ?= python3
LINT_GIT = $(PYTHON) .githooks/lib/lint_git.py
LINT_PYTHON = $(PYTHON) .githooks/lib/lint_python.py
BOOTSTRAP = $(PYTHON) .github/bootstrap_repo.py
LIFECYCLE = $(PYTHON) .github/branch_lifecycle.py
REVIEW = $(PYTHON) .github/ai_review.py

.PHONY: help hooks lint lint-git lint-python lint-python-staged test check \
	hook-pre-commit hook-commit-msg hook-pre-push lint-pull-request \
	bootstrap bootstrap-dry-run bootstrap-auto \
	lifecycle-pr lifecycle-issue lifecycle-deleted-ref lifecycle-sweep \
	review-prepare review-gate review-publish

help:
	@echo "hooks                  - enable local git hooks (core.hooksPath = .githooks)"
	@echo "lint                   - run git-flow lint and Python rules lint"
	@echo "lint-git               - check current branch, base and commit messages"
	@echo "lint-python            - check all repo Python files for OOP/composition rules"
	@echo "lint-python-staged     - check staged Python files only"
	@echo "test                   - run the unit test suite"
	@echo "check                  - lint + test (the same checks CI runs)"
	@echo "bootstrap              - reconcile GitHub settings, labels, rulesets, secrets and local hooks"
	@echo "bootstrap-dry-run      - preview bootstrap actions"
	@echo "lifecycle-pr PR=n      - close issues and clean branches for merged PR n"
	@echo "lifecycle-issue ISSUE=n  - clean branches bound to closed issue n"
	@echo "lifecycle-deleted-ref REF=branch"
	@echo "                       - restore a manually deleted short-lived branch if needed"
	@echo "lifecycle-sweep        - recover branches, close leftover issues and clean up"
	@echo "review-prepare         - AI review: select scope and handle maintainer commands"
	@echo "review-gate            - AI review: validate the quick review verdict"
	@echo "review-publish         - AI review: publish the single review summary"

hooks:
	git config core.hooksPath .githooks

lint: lint-git lint-python

lint-git:
	$(LINT_GIT) check

lint-python:
	$(LINT_PYTHON)

lint-python-staged:
	$(LINT_PYTHON) --staged

test:
	$(PYTHON) -m unittest discover -s tests

check: lint test

hook-pre-commit:
	$(LINT_GIT) branch
	$(LINT_PYTHON) --staged

hook-commit-msg:
	$(LINT_GIT) message "$(MSG)"

hook-pre-push:
	$(LINT_GIT) pre-push

# Inputs come from the environment so multi-line PR descriptions are not spliced into the shell.
lint-pull-request:
	$(LINT_GIT) pull-request "$$HEAD_BRANCH" "$$BASE_BRANCH" --body "$$PR_BODY"

bootstrap:
	$(BOOTSTRAP)

bootstrap-dry-run:
	$(BOOTSTRAP) --dry-run

bootstrap-auto:
	$(BOOTSTRAP) --auto

lifecycle-pr:
	$(LIFECYCLE) --pr "$(PR)"

lifecycle-issue:
	$(LIFECYCLE) --issue "$(ISSUE)"

lifecycle-deleted-ref:
	$(LIFECYCLE) --deleted-ref "$(REF)"

lifecycle-sweep:
	$(LIFECYCLE) --sweep

review-prepare:
	$(REVIEW) prepare

review-gate:
	$(REVIEW) gate

review-publish:
	$(REVIEW) publish
