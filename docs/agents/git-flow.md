# Git Flow 开发流程

分支模型、提交规范与 PR 规则以 `gitflow.toml` 为准，由 `scripts/lint_git.py` 执行（`--help` 列出全部子命令）。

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
- `main`、`develop` 是受保护分支，只通过 PR 推进；保护规则见 `.github/rulesets/`，新仓库用 `python3 scripts/setup_repo.py` 应用到 GitHub。
- PR 合入 `develop` 后，`close-linked-issues` 工作流会关闭描述里用关闭关键字（如 `Closes #12`）引用的 issue；GitHub 只在合入默认分支时自动关闭。

## 本地启用

`.githooks/` 里的 hooks 默认不生效，每个 clone 启用一次：

```sh
git config core.hooksPath .githooks
```

## 初始化新仓库

```sh
git config core.hooksPath .githooks
python3 scripts/setup_repo.py
```

`setup_repo.py` 依次启用 hooks、创建 `triage-labels.md` 中的标签、应用 `.github/rulesets/*.json`。

## 修改规则

改 `gitflow.toml` 即可，linter、hooks 与 CI 都读取同一份文件。
