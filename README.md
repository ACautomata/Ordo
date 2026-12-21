# Agent GitFlow Template

给新仓库用的 agent 协作与 Git Flow 规范模板：`AGENTS.md`、`docs/agents/` 约定、分支与提交信息 lint、Git hooks、CI 工作流，以及 GitHub 分支 ruleset。

## 内容

| 路径 | 作用 |
| --- | --- |
| `AGENTS.md` | 给 agent 的仓库入口：issue tracker、triage 标签、领域文档、Git Flow 工作流 |
| `docs/agents/` | 按需加载的细则：`git-flow.md`、`issue-tracker.md`、`triage-labels.md`、`domain.md` |
| `GLOSSARY.md`、`docs/adr/` | 领域术语与架构决策记录的初始骨架 |
| `gitflow.toml` | 规则的唯一来源：分支模型、Conventional Commits、PR 规则、关闭关键字 |
| `scripts/lint_git.py` | 读取 `gitflow.toml` 的校验器（仅 Python 3.11+ 标准库） |
| `scripts/close_linked_issues.py` | PR 合入 `develop` 后关闭描述中 `Closes #N` 等引用的 issue |
| `.githooks/` | `pre-commit`、`commit-msg`、`pre-push` 本地钩子 |
| `.github/workflows/` | `git-flow lint`（PR 校验）、`close linked issues` 与 `AI review` |
| `.github/rulesets/` | GitHub 分支 ruleset 定义（保护 `main`/`develop`、限制分支创建名） |
| `scripts/setup_repo.py` | 一键启用 hooks、创建 triage 标签、应用 rulesets |

## 使用

1. 在 GitHub 上用 **Use this template** 创建新仓库（或把本仓库复制为新项目）。
2. clone 后初始化 Git Flow 分支并运行 setup：

   ```sh
   git switch -c develop
   git push -u origin develop
   python3 scripts/setup_repo.py
   ```

   `setup_repo.py` 需要已登录且有仓库 admin 权限的 `gh` CLI。可加 `--dry-run` 预览，或用 `--no-hooks` / `--no-labels` / `--no-rulesets` 跳过某一步。

3. 按项目实际情况修改：
   - `gitflow.toml`：分支命名、提交类型、PR 规则。
   - `docs/agents/triage-labels.md`：triage 标签映射。
   - `GLOSSARY.md`、`docs/adr/`：补充领域术语与架构决策。
   - `docs/agents/issue-tracker.md`：若外部 PR 也进入 triage，把 **PRs as a request surface** 改为 `yes`。

## AI 检查

`ai-review.yml` 在每个 PR 提交（`opened`、`reopened`、`ready_for_review`、`synchronize`）时触发两阶段审查：

1. **PR-Agent**（`the-pr-agent/pr-agent`）：用 `glm-5.4` 做快速审查并发评论。
2. **Claude Code Action**（`ACautomata/claude-code-action`）：仅当本次提交让 PR-Agent 从「有问题」转为「没有问题」（`key_issues_to_review` 为空且 `security_concerns` 为 `No`）时触发，用 `glm-5.4[1m]` 做深入审查。上一次结果记录在 PR 标签 `pr-agent:clean` 上；无问题的状态未发生变化时不重复触发，以节省 token。

两者都通过 `ANTHROPIC_BASE_URL=https://open.bigmodel.cn/api/anthropic` 走 BigModel 的 Anthropic 兼容端点，需要在仓库 Secrets 中添加 `ANTHROPIC_API_KEY`。

## 校验规则

- 分支：`main`、`develop`（受保护）、`feature/<kebab-case>`、`release/<x.y.z>`、`hotfix/<x.y.z>`、`support/<major>.x`。
- 提交：Conventional Commits `<type>(<scope>): <summary>`。
- PR：head → base 符合 Git Flow，描述必须链接至少一个 issue（如 `Closes #12`）。
- 关闭关键字：PR 合入 `develop` 后自动关闭被引用的 issue。
