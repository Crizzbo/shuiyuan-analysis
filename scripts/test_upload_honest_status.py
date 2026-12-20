"""云盘上传只采信实际回执（审查发现：多份上传脚本没看返回码、拿不到编号也打印“同步成功”并写进收据）.

全部用替身，不启动云盘程序、不联网。
"""

from __future__ import annotations

from pathlib import Path
import re
import subprocess
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import env_discovery  # noqa: E402
from scripts.env_discovery import PLACEHOLDER_CLOUD_TARGET, resolve_cloud_id, upload_to_drive  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402


class TestUploadToDrive(unittest.TestCase):
    def setUp(self) -> None:
        tmp = project_temp(self, "upload-honest-")
        self.exe = tmp / "gdrive.exe"
        self.exe.write_bytes(b"")
        self.pdf = tmp / "report.pdf"
        self.pdf.write_bytes(b"%PDF")

    def run_with(self, completed=None, error=None, **kwargs):
        with patch.object(env_discovery, "run_cmd", return_value=completed, side_effect=error) as run:
            return upload_to_drive(str(self.exe), kwargs.pop("parent", "folder-1"), self.pdf, **kwargs), run

    def test_success_needs_a_file_id_in_the_receipt(self) -> None:
        (cid, note), run = self.run_with(subprocess.CompletedProcess([], 0, stdout="Uploaded (ID: abc_123)", stderr=""),
                                         mime_type="application/pdf")
        self.assertEqual((cid, note), ("abc_123", "已上传，云盘文件编号 abc_123"))
        args = run.call_args.args[0]
        self.assertEqual(args[1:7], ["mutate", "upload", "--parent", "folder-1", "--mime-type", "application/pdf"])
        self.assertEqual(args[-2:], ["--json", str(self.pdf.resolve())])

    def test_exit_zero_without_file_id_is_not_success(self) -> None:
        (cid, note), _ = self.run_with(subprocess.CompletedProcess([], 0, stdout="done", stderr=""))
        self.assertEqual((cid, note), (None, "未上传：上传命令没有返回云盘文件编号，不能算上传成功"))

    def test_failed_command_reports_the_real_reason(self) -> None:
        (cid, note), _ = self.run_with(subprocess.CompletedProcess([], 2, stdout="", stderr="403 无权限"))
        self.assertEqual((cid, note), (None, "未上传：上传命令失败（退出码 2：403 无权限）"))

    def test_timeout_is_not_success(self) -> None:
        (cid, note), _ = self.run_with(error=subprocess.TimeoutExpired("gdrive", 120))
        self.assertIsNone(cid)
        self.assertIn("120 秒未结束", note)

    def test_placeholder_or_missing_target_never_runs_the_command(self) -> None:
        for parent in (PLACEHOLDER_CLOUD_TARGET, "", None):
            (cid, note), run = self.run_with(parent=parent)
            self.assertEqual((cid, note), (None, "未上传：云盘目标目录未配置"))
            run.assert_not_called()

    def test_missing_program_never_runs_the_command(self) -> None:
        with patch.object(env_discovery, "run_cmd") as run:
            self.assertEqual(upload_to_drive(None, "folder-1", self.pdf), (None, "未上传：本机没有找到云盘上传程序"))
        run.assert_not_called()

    def test_resolve_cloud_id_never_invents_an_id(self) -> None:
        self.assertEqual(resolve_cloud_id('{"id": "x-1"}'), "x-1")
        self.assertIsNone(resolve_cloud_id('{"id": "带空格 的"}'))
        self.assertIsNone(resolve_cloud_id(""))


class TestNoFakeUploadReceipts(unittest.TestCase):
    def test_scripts_do_not_claim_uploads_without_a_file_id(self) -> None:
        # 占位编号与占位查看链接不得写进上传结果或收据（其余停用脚本里打印的占位链接随死代码清理一并删除）
        fake = re.compile(r'return "UNKNOWN(?:_NEW)?_ID"|"view_link": f?"https://example\.invalid')
        offenders = [p.name for p in sorted((ROOT / "scripts").glob("*.py"))
                     if p.name != Path(__file__).name and fake.search(p.read_text(encoding="utf-8"))]
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
