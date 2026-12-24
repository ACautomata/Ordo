from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import CompletedProcess, run
from types import ModuleType
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
LINTER_PATH = ROOT / ".githooks" / "lib" / "lint_python.py"
BOOTSTRAP_PATH = ROOT / ".github" / "scripts" / "bootstrap_repo.py"
PRE_PUSH_PATH = ROOT / ".githooks" / "pre-push"


class LinterLoader:
    def load(self, name: str, path: Path) -> ModuleType:
        spec = importlib.util.spec_from_file_location(name, path)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules[name] = module
        spec.loader.exec_module(module)
        return module


lint_python = LinterLoader().load("lint_python", LINTER_PATH)
bootstrap_repo = LinterLoader().load("bootstrap_repo", BOOTSTRAP_PATH)


class LintPythonTest(unittest.TestCase):
    def codes(self, source: str, path: str = "pkg/mod.py", config: object | None = None) -> set[str]:
        cfg = config or lint_python.PythonRulesConfig()
        engine = lint_python.PythonRulesEngine(cfg)
        return {v.code for v in engine.lint_sources({path: source}, [path])}

    def test_rule1_free_function_rejected(self) -> None:
        codes = self.codes("def do_work(x):\n    return x + 1\n")
        self.assertIn("PY101", codes)

    def test_rule1_main_and_methods_allowed(self) -> None:
        src = (
            "def main() -> int:\n"
            "    return 0\n"
            "class Worker:\n"
            "    def run(self, items):\n"
            "        def inner():\n"
            "            return 1\n"
            "        return inner()\n"
            'if __name__ == "__main__":\n'
            "    raise SystemExit(main())\n"
        )
        self.assertNotIn("PY101", self.codes(src))

    def test_rule1_module_lambda_rejected(self) -> None:
        self.assertIn("PY101", self.codes("handler = lambda x: x\n"))

    def test_rule2_concrete_inheritance_rejected(self) -> None:
        self.assertIn("PY201", self.codes("class Base:\n    pass\nclass Child(Base):\n    pass\n"))

    def test_rule2_protocol_abc_and_exceptions_allowed(self) -> None:
        src = (
            "from typing import Protocol\n"
            "from abc import ABC, abstractmethod\n"
            "class Repo(Protocol):\n"
            "    def get(self, key: str) -> str: ...\n"
            "class Service(ABC):\n"
            "    @abstractmethod\n"
            "    def run(self) -> None: ...\n"
            "class DomainError(Exception):\n"
            "    pass\n"
            "class ChildService(Service):\n"
            "    def run(self) -> None:\n"
            "        pass\n"
        )
        self.assertNotIn("PY201", self.codes(src))

    def test_rule2_third_party_framework_base_configurable(self) -> None:
        src = "import torch.nn\nclass Net(torch.nn.Module):\n    pass\n"
        self.assertNotIn("PY201", self.codes(src))

    def test_rule3_monolith_and_exemption(self) -> None:
        attrs = "\n".join(f"        self.a{i} = {i}" for i in range(11))
        big = f"class Big:\n    def __init__(self):\n{attrs}\n"
        self.assertIn("PY301", self.codes(big))
        dc = "@dataclass\n" + big
        self.assertNotIn("PY301", self.codes("from dataclasses import dataclass\n" + dc))

    def test_rule3_dict_bag_rejected(self) -> None:
        self.assertIn("PY302", self.codes("class C:\n    def __init__(self):\n        self.context = {}\n"))

    def test_rule4_helper_private_and_nested(self) -> None:
        self.assertIn("PY401", self.codes("class StringHelper:\n    def foo(self):\n        pass\n"))
        self.assertIn("PY401", self.codes("class _Parser:\n    pass\n"))
        self.assertIn("PY402", self.codes("class Outer:\n    class Inner:\n        pass\n"))
        self.assertIn("PY402", self.codes("def f():\n    class Local:\n        pass\n    return Local\n"))
        self.assertIn("PY403", self.codes("class Math:\n    @staticmethod\n    def add(a, b):\n        return a + b\n"))

    def test_rule5_package_underscore(self) -> None:
        engine = lint_python.PythonRulesEngine(lint_python.PythonRulesConfig())
        v = engine.check_package_dirs(["src/foo_bar/__init__.py"])
        self.assertEqual(["PY501"], [x.code for x in v])

    def test_rule6_imports(self) -> None:
        self.assertIn("PY601", self.codes("from . import sibling\n"))
        self.assertIn("PY602", self.codes("try:\n    import foo\nexcept ImportError:\n    foo = None\n"))
        self.assertIn("PY603", self.codes("class A:\n    def f(self):\n        import os\n"))
        self.assertIn("PY603", self.codes("class A:\n    import os\n"))

    def test_staged_blob_read_from_index(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            (root / "clean.py").write_text("class Clean:\n    pass\n", encoding="utf-8")
            run(["git", "add", "clean.py"], cwd=root, check=True)
            (root / "clean.py").write_text("def dirty():\n    pass\n", encoding="utf-8")
            rc = lint_python.PythonRulesEngine(lint_python.PythonRulesConfig(), root=root).run_cli([], True)
            self.assertEqual(0, rc)

    def test_staged_py501_only_checks_staged_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            legacy = root / "legacy_pkg"
            legacy.mkdir()
            (legacy / "old.py").write_text("class Old:\n    pass\n", encoding="utf-8")
            (root / "clean.py").write_text("class Clean:\n    pass\n", encoding="utf-8")
            run(["git", "add", "."], cwd=root, check=True)
            run(["git", "-c", "commit.gpgsign=false", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"], cwd=root, check=True)

            (root / "clean.py").write_text("class CleanTwo:\n    pass\n", encoding="utf-8")
            run(["git", "add", "clean.py"], cwd=root, check=True)
            engine = lint_python.PythonRulesEngine(lint_python.PythonRulesConfig(), root=root)
            self.assertEqual(0, engine.run_cli([], True))

            (legacy / "staged.py").write_text("class Staged:\n    pass\n", encoding="utf-8")
            run(["git", "add", "legacy_pkg/staged.py"], cwd=root, check=True)
            self.assertEqual(1, engine.run_cli([], True))

    def test_staged_context_uses_index_blobs_for_cross_file_interfaces(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            (root / "ports.py").write_text(
                "from typing import Protocol\nclass Repo(Protocol):\n    def get(self) -> int: ...\n",
                encoding="utf-8",
            )
            run(["git", "add", "ports.py"], cwd=root, check=True)
            run(["git", "-c", "commit.gpgsign=false", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "ports"], cwd=root, check=True)
            (root / "ports.py").write_text("from typing import Protocol\n", encoding="utf-8")
            (root / "adapters.py").write_text(
                "from ports import Repo\nclass SqlRepo(Repo):\n    def get(self) -> int:\n        return 1\n",
                encoding="utf-8",
            )
            run(["git", "add", "adapters.py"], cwd=root, check=True)
            rc = lint_python.PythonRulesEngine(lint_python.PythonRulesConfig(), root=root).run_cli([], True)
            self.assertEqual(0, rc)

    def test_pre_push_skips_remote_branch_deletion(self) -> None:
        zeros = "0" * 40
        sha = "1" * 40
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            run(["git", "init", "-q", "-b", "main"], cwd=root, check=True)
            lib_dir = root / ".githooks" / "lib"
            lib_dir.mkdir(parents=True)
            linter_src = (ROOT / ".githooks" / "lib" / "lint_git.py").read_text(encoding="utf-8")
            (lib_dir / "lint_git.py").write_text(linter_src, encoding="utf-8")
            (root / "gitflow.toml").write_text((ROOT / "gitflow.toml").read_text(encoding="utf-8"), encoding="utf-8")
            hook_src = (ROOT / ".githooks" / "pre-push").read_text(encoding="utf-8")
            hook = root / ".githooks" / "pre-push"
            hook.write_text(hook_src, encoding="utf-8")

            deletion = f"delete {zeros} refs/heads/legacy_old_branch {sha}\n"
            rc = run(["sh", str(hook)], cwd=root, input=deletion, text=True, capture_output=True)
            self.assertEqual(0, rc.returncode, rc.stderr)

            sha256_zeros = "0" * 64
            deletion256 = f"delete {sha256_zeros} refs/heads/legacy_old_branch {sha}\n"
            rc = run(["sh", str(hook)], cwd=root, input=deletion256, text=True, capture_output=True)
            self.assertEqual(0, rc.returncode, rc.stderr)

            push = f"push {sha} refs/heads/legacy_old_branch {zeros}\n"
            rc = run(["sh", str(hook)], cwd=root, input=push, text=True, capture_output=True)
            self.assertEqual(1, rc.returncode, rc.stderr)
            self.assertIn("not a Git Flow branch name", rc.stderr)


class BootstrapTokenTest(unittest.TestCase):
    def test_admin_token_passed_to_labels_and_secrets_calls(self) -> None:
        token_env = {"GH_TOKEN": "tok123", "GITHUB_TOKEN": "tok123"}
        calls: list[tuple[tuple[str, ...], dict[str, str] | None]] = []

        def fake_gh(*args: str, env: dict[str, str] | None = None, input_text: str | None = None) -> CompletedProcess[str]:
            calls.append((args, env))
            if args[:2] == ("secret", "list"):
                return CompletedProcess(args, 0, "[]", "")
            if args[:2] == ("secret", "set"):
                return CompletedProcess(args, 0, "", "")
            return CompletedProcess(args, 0, "[]", "")

        with (
            mock.patch.dict(os.environ, {"GH_ADMIN_TOKEN": "tok123", "ANTHROPIC_API_KEY": "sk-test"}, clear=False),
            mock.patch.object(bootstrap_repo, "ENV_FILE", Path("/nonexistent/.env")),
            mock.patch.object(bootstrap_repo.Bootstrapper, "load_state", return_value={}),
        ):
            b = bootstrap_repo.Bootstrapper(auto=True, dry_run=False)
            b.gh = fake_gh  # type: ignore[method-assign]
            b.step_labels()
            b.step_secrets()

        self.assertTrue(calls)
        for args, env in calls:
            self.assertEqual(token_env, env, f"call {args} did not use admin_env")


if __name__ == "__main__":
    unittest.main()
