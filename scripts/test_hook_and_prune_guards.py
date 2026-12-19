"""提交前钩子只有一个生成者；冷热分层不能删除官方原件（pstack 审查阶段 1）.

审查发现：run_ci 与防数据泄露守卫都会无条件覆盖 .git/hooks/pre-commit，谁后装谁生效；run_ci 的 --fast 从不读取；
冷热分层的 --prune-original 会删掉 data/official_filings/sec 下的原件，而估值与平账只读原件。
全部在项目内临时目录运行，不改动真实钩子。
"""

from __future__ import annotations

import inspect
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.data_lifecycle_engine import DataLifecycleEngine  # noqa: E402
from scripts import compact_cold_data, run_ci, verify_no_data_leak_guard  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402


class TestSingleHookInstaller(unittest.TestCase):
    def test_run_ci_writes_the_only_hook(self) -> None:
        hooks = project_temp(self, "hooks-")
        self.assertEqual(run_ci.install_git_pre_commit_hook(hooks), 0)
        script = (hooks / "pre-commit").read_text(encoding="utf-8")
        self.assertIn("python scripts/run_ci.py\n", script)
        self.assertNotIn("--fast", script)

    def test_leak_guard_no_longer_installs_hooks(self) -> None:
        self.assertFalse(hasattr(verify_no_data_leak_guard, "install_pre_commit_hook"))
        with patch.object(sys, "argv", ["verify_no_data_leak_guard.py", "--install-hook"]), \
             patch("sys.stderr"), self.assertRaises(SystemExit) as stop:
            verify_no_data_leak_guard.main()
        self.assertEqual(stop.exception.code, 2)

    def test_old_hooks_passing_fast_still_work(self) -> None:
        with patch.object(sys, "argv", ["run_ci.py", "--fast", "--install-pre-commit"]), \
             patch.object(run_ci, "install_git_pre_commit_hook", return_value=0) as install:
            self.assertEqual(run_ci.main(), 0)
        install.assert_called_once_with()

    def test_hooks_dir_is_found_from_a_worktree(self) -> None:
        self.assertTrue(run_ci.git_hooks_dir().is_dir())


class TestOriginalsAreNeverDeleted(unittest.TestCase):
    def test_engine_has_no_delete_switch(self) -> None:
        self.assertNotIn("prune_original", inspect.signature(DataLifecycleEngine.compact_sec_filing_file).parameters)

    def test_command_line_rejects_the_old_switch(self) -> None:
        with patch.object(sys, "argv", ["compact_cold_data.py", "--batch-sec", "--prune-original"]), \
             patch("sys.stderr"), self.assertRaises(SystemExit) as stop:
            compact_cold_data.main()
        self.assertEqual(stop.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
