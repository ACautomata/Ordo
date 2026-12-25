# Ordo task runner. Every task runs through `make`; each target only invokes code in `ordo/`.
# Hooks, CI workflows and docs call these targets instead of Python files by path.

PYTHON ?= python3
ORDO = $(PYTHON) -m ordo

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
	$(ORDO).lint_git check

lint-python:
	$(ORDO).lint_python

lint-python-staged:
	$(ORDO).lint_python --staged

test:
	$(PYTHON) -m unittest discover -s tests

check: lint test

hook-pre-commit:
	$(ORDO).lint_git branch
	$(ORDO).lint_python --staged

hook-commit-msg:
	$(ORDO).lint_git message "$(MSG)"

hook-pre-push:
	$(ORDO).lint_git pre-push

# Inputs come from the environment so multi-line PR descriptions are not spliced into the shell.
lint-pull-request:
	$(ORDO).lint_git pull-request "$$HEAD_BRANCH" "$$BASE_BRANCH" --body "$$PR_BODY"

bootstrap:
	$(ORDO).bootstrap_repo

bootstrap-dry-run:
	$(ORDO).bootstrap_repo --dry-run

bootstrap-auto:
	$(ORDO).bootstrap_repo --auto

lifecycle-pr:
	$(ORDO).branch_lifecycle --pr "$(PR)"

lifecycle-issue:
	$(ORDO).branch_lifecycle --issue "$(ISSUE)"

lifecycle-deleted-ref:
	$(ORDO).branch_lifecycle --deleted-ref "$(REF)"

lifecycle-sweep:
	$(ORDO).branch_lifecycle --sweep

review-prepare:
	$(ORDO).ai_review prepare

review-gate:
	$(ORDO).ai_review gate

review-publish:
	$(ORDO).ai_review publish
