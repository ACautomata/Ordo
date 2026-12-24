# Git Flow 开发流程

分支模型、提交规范与 PR 规则以 `gitflow.toml` 为准，由 `.githooks/lib/lint_git.py` 执行（`--help` 列出全部子命令）。

## 合并流程

| 分支 | 从哪来 | 合并到 | 用途 |
| --- | --- | --- | --- |
| `main` | — | — | 生产分支，只接收 `release/*`、`hotfix/*` 的合并并打 tag |
| `develop` | `main`（初始化） | — | 集成分支，只接收 `feature/*`、`release/*`、`hotfix/*` 的合并 |
| `feature/*` | `develop` | `develop` | 新功能 |
| `release/*` | `develop` | `main`（打 tag）然后回合并到 `develop` | 发布准备 |
| `hotfix/*` | `main` | `main`（打 tag）然后回合并到 `develop` | 生产紧急修复 |
| `support/*` | `main` | 不合并 | 旧大版本维护 |

- 合并一律使用 `--no-ff`。
- `main`、`develop` 是受保护分支，只通过 PR 推进；保护规则定义在 `.github/rulesets/` 并由 `.github/scripts/bootstrap_repo.py` 应用到 GitHub。
- PR 合入 `develop` 后，`close-linked-issues` 工作流关闭描述里用关闭关键字（如 `Closes #12`）引用的 issue。

## AI 检查

行为见 `.github/workflows/ai-review.yml`；仓库需配置 Actions secret `ANTHROPIC_API_KEY`（BigModel / 智谱 API key）。

## 初始化新仓库

仓库已内置 `.claude/settings.json` 的 `SessionStart` hook（`.claude/hooks/bootstrap.sh`）。在新目录第一次启动 Claude Code 并接受工作区信任后，会自动调用 `.github/scripts/bootstrap_repo.py --auto`（幂等，只补齐缺失项）：

- 启用本地 hooks（`core.hooksPath = .githooks`）；
- 创建并推送 `develop` 分支（若远端不存在）；
- 创建缺失的 triage 标签与 `pr-agent:clean` 标签；
- 应用 `.github/rulesets/*.json`；
- 写入缺失的 Actions secret `ANTHROPIC_API_KEY`（读取环境变量或根目录 gitignored `.env`）；
- 安装缺失的 Claude 插件（`mattpocock-skills`、`pstack`）。

也可以手动执行：

```sh
python3 .github/scripts/bootstrap_repo.py            # 立即执行
python3 .github/scripts/bootstrap_repo.py --dry-run  # 预览
```

凭证与套餐要求：

- 本地需要已登录且有目标仓库 admin 权限的 `gh` CLI（`gh auth status` 可检查）。
- 若 `gh auth token` 权限不足（如 fine-grained PAT），在 `.env` 中设置 `GH_ADMIN_TOKEN`（需 Administration、Secrets、Issues 读写权限，供 rulesets、标签和 Actions secrets 使用）。
- **私有仓库 + 个人 Free 套餐**：GitHub 只在公开仓库（Free）或 Pro/Team 及以上套餐下启用 rulesets。私有 Free 仓库需先升级 GitHub Pro 或改为公开仓库，rulesets 才会生效。
- GitHub 模板不会复制 secrets，而 `ANTHROPIC_API_KEY` 的值在 GitHub 上不可读回，因此新仓库需要在本机环境变量或 `.env` 中提供一次。`GITHUB_TOKEN` 本身没有管理 rulesets 和仓库 Actions secrets 的权限，所以不使用工作流里的 `GITHUB_TOKEN` 做这一步。

## 修改规则

改 `gitflow.toml` 即可，linter、hooks 与 CI 都读取同一份文件。ruleset 改动编辑 `.github/rulesets/*.json` 后重跑 `bootstrap_repo.py`。

## Python 提交前检查

`pre-commit` 除分支名外，还会运行 `python3 .githooks/lib/lint_python.py --staged` 检查暂存区 `.py` 文件的 Python OOP/组合规则（参数与覆盖范围说明见 `python-rules.toml` 头部注释，规则码见 `lint_python.py` docstring）。CI 的 `git-flow` 检查同时跑全量 `lint_python.py` 与 `tests/test_lint_python.py`。
