# Git Flow 开发流程

分支模型、提交规范与 PR 规则以 `gitflow.toml` 为准，由 `.githooks/lib/lint_git.py` 执行（`--help` 列出全部子命令）。

## 合并流程

| 分支 | 从哪来 | 合并到 | 合并方式 | 生命周期 |
| --- | --- | --- | --- | --- |
| `main` | — | — | — | 长期受保护分支，只接收 `release/*`、`hotfix/*` 的合并以及同步回 `develop` |
| `develop` | `main`（初始化） | — | — | 长期受保护分支，只接收 `feature/*` 和 `main` 的合并 |
| `feature/*` | `develop` | `develop` | squash | 短期分支，合并后跟随 issue 关闭自动删除 |
| `release/*` | `develop` | `main`（在 `main` 上打 tag） | squash | 短期分支，合并后跟随发布 issue 关闭自动删除 |
| `hotfix/*` | `main` | `main`（在 `main` 上打 tag） | squash | 短期分支，合并后跟随修复 issue 关闭自动删除 |
| `support/*` | `main` | 不合并 | — | 旧大版本维护分支，不属于短期分支，不自动删除 |

## 短期分支只能跟随 issue 删除（禁止手动删除）

`feature/*`、`release/*`、`hotfix/*` 是短期分支，**不允许人工手动删除**：

- 合并 PR 时**不要**加 `--delete-branch`，也不要执行 `git push origin --delete <branch>` 或在 GitHub 网页点击删除分支按钮。
- 远端 ruleset `protect-short-lived-branches`（`.github/rulesets/protect-short-lived-branches.json`）禁止删除这三类分支，只有 `bypass_actors` 中的 GitHub Actions Integration 可以绕过。
- 本地 `pre-push` 钩子也会拒绝删除这三类分支（以及受保护的 `main`/`develop`）。
- 仓库的 `delete_branch_on_merge` 由自举脚本保持为 `false`，确保分支不会在 PR 合并时被直接删掉。

### 自动删除流程（`issue-branch-lifecycle.yml`）

Issue 本身只做**关闭**（保留可追溯记录，不做物理删除）；关闭 issue 会驱动对应短期分支的删除。

工作流 `.github/workflows/issue-branch-lifecycle.yml` 串行处理两类事件（调用 `.github/scripts/branch_lifecycle.py`）：

1. PR 关闭且已合并（目标分支为 `main` 或 `develop`）：
   - 若 PR 描述含关闭关键字（如 `Closes #12`，规则见 `gitflow.toml` 的 `closing_patterns`），自动关闭对应的当前仓库 issue（合入非默认分支时 GitHub 不会自动关，由此补齐）。
2. issue 被关闭（无论是 PR 合并自动关闭，还是人工在 GitHub 网页关闭）：
   - 找出所有**关联到已关闭 issue** 的短期分支。关联来源有两种：
     - 已关闭 PR 的描述中对 issue 使用了关闭关键字（`Closes #N` 等）；
     - 分支名包含 `issue-<N>`（如 `feature/issue-42-login`）。
   - 满足以下**全部条件**时才删除该分支：
     - 分支是 `feature/*`、`release/*`、`hotfix/*`（在 `gitflow.toml` 中标记 `short_lived = true`）；
     - 至少关联到一个 issue；
     - 所有关联 issue 均为 `CLOSED` 状态（一个分支关联多个 issue 时，等全部关闭才删）；
     - 该分支当前没有任何处于 `OPEN` 状态的 PR（有 open PR 引用则保留，等 PR 关闭后再清理）。
   - 删除分支后，脚本会在关联 issue 下留言记录已删除的分支名，便于追溯。

这保证了：长期分支 `main`、`develop`（及维护分支 `support/*`）永远不会被误删；短期分支在网页或 API 上手动删除会被 ruleset 拒绝； squash 合并后分支也不会残留，而是等对应 issue 完成时由 Actions 统一回收。

## 典型工作流

### Feature

1. 建 issue（如 `#42`）。
2. 从 `develop` 拉分支：`git switch -c feature/login origin/develop`（或 `feature/issue-42-login`）。
3. 开 PR：`feature/login` → `develop`，描述含 `Closes #42`。
4. CI 与 AI 审查通过后 **Squash and merge**（不加 `--delete-branch`）。
5. 工作流自动关闭 `#42` 并删除远端 `feature/login` 分支；本地分支可自行 `git branch -D` 清理。

### Release（`develop` → `main`）

模板按 Git Flow 要求 `main` 只接收 `release/*` 与 `hotfix/*` 的 PR（不允许 `develop` 直接作为 PR head 合入 `main`）：

1. 建发布 issue（如 `#3`），从 `develop` 拉 `release/<x.y.z>` 并推送。
2. 开 PR：`release/<x.y.z>` → `main`，描述含 `Closes #3`（关联发布 issue）。
3. CI 与 AI 审查通过、所有评审线程 resolved 后 **Squash and merge**。
   - 合入默认分支 `main` 时 GitHub 会自动关闭 `#3`，`issue-branch-lifecycle` 随即自动删除远端 `release/<x.y.z>` 分支。
4. 在 `main` 的合并提交上打 tag（不要依赖短期分支仍存在）：
   `git fetch origin main && git tag v<x.y.z> origin/main && git push origin v<x.y.z>`。
5. 回同步 `main` → `develop`：因为 `release/*` 用的是 squash 合并，`main` 会多出一个不在 `develop` 历史里的提交。直接开 `main` → `develop` 的同步 PR：
   - `gitflow.toml` 的 `pull_request.sync_prs` 已放行 `main` → `develop`（跳过 head 分支命名与 commit range 检查，仍要求描述含 issue 链接）；
   - 描述用 `Refs https://github.com/<owner>/<repo>/issues/<N>`（纯 URL 满足 issue 链接要求，但不会触发关闭 issue 或分支清理）；
   - **必须用 Create a merge commit（merge commit）合并**，使 `main` 成为 `develop` 的祖先，避免两边长期分叉。

### Hotfix（`main` → `main`）

与 Release 相同：`hotfix/<x.y.z>` 从 `main` 拉出 → PR 到 `main`（`Closes #N`）→ squash merge → 在 `main` 打 tag → 开 `main` → `develop` 同步 PR（merge commit 合并）。`hotfix/<x.y.z>` 在 `#N` 关闭后自动删除。

## AI 检查

行为见 `.github/workflows/ai-review.yml`；仓库需配置 Actions secret `ANTHROPIC_API_KEY`（BigModel / 智谱 API key）。

## 初始化新仓库

仓库已内置 `.claude/settings.json` 的 `SessionStart` hook（`.claude/hooks/bootstrap.sh`）。在新目录第一次启动 Claude Code 并接受工作区信任后，会自动调用 `.github/scripts/bootstrap_repo.py --auto`（幂等；rulesets 按内容哈希比对，规则文件变化时会自动重新同步）：

- 启用本地 hooks（`core.hooksPath = .githooks`）；
- 创建并推送 `develop` 分支（若远端不存在）；
- 关闭仓库的 `delete_branch_on_merge`（分支删除统一交给 issue 生命周期）；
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

`pre-commit` 除分支名外，还会运行 `python3 .githooks/lib/lint_python.py --staged` 检查暂存区 `.py` 文件的 Python OOP/组合规则（参数与覆盖范围说明见 `python-rules.toml` 头部注释，规则码见 `lint_python.py` docstring）。CI 的 `git-flow` 检查同时跑全量 `lint_python.py` 与 `python3 -m unittest discover -s tests`。
