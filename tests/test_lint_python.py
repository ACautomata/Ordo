from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from subprocess import run
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]
LINTER_PATH = ROOT / ".githooks" / "lib" / "lint_python.py"


class LinterLoader:
    def load(self) -> ModuleType:
        spec = importlib.util.spec_from_file_location("lint_python", LINTER_PATH)
        assert spec is not None and spec.loader is not None
        module = importlib.util.module_from_spec(spec)
        sys.modules["lint_python"] = module
        spec.loader.exec_module(module)
        return module


lint_python = LinterLoader().load()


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


if __name__ == "__main__":
    unittest.main()
