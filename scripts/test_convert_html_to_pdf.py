# -*- coding: utf-8 -*-
"""网页转 PDF：以文件写完整为准，不以浏览器进程退出为准。

2026-12-17 实测：浏览器启动进程 0.2 秒就返回成功，PDF 要再过两三秒才写好；
日报在进程返回后立刻检查文件，因此判定失败，收盘任务一直停在“部分完成”并每小时重试。
全部离线：用假的启动命令代替浏览器，文件写入项目 .cache 临时目录。
"""

from pathlib import Path
from subprocess import CompletedProcess
import sys
import threading
import time
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import cloud_daily_pipeline, convert_html_to_pdf as converter  # noqa: E402
from scripts.test_support.fixtures import project_temp  # noqa: E402

FULL_PDF = b"%PDF-1.4\n" + b"page\n" * 400 + b"%%EOF\n"


class TestConvertHtmlToPdf(unittest.TestCase):
    def setUp(self):
        self.tmp = project_temp(self, "pdf-print-")
        self.html, self.pdf = self.tmp / "report.html", self.tmp / "report.pdf"
        self.html.write_text("<p>日报</p>", encoding="utf-8")

    def _convert(self, launcher, timeout=10):
        with patch("scripts.convert_html_to_pdf.subprocess.run", side_effect=launcher), \
             patch.object(converter, "RENDER_TIMEOUT_SECONDS", timeout):
            return cloud_daily_pipeline.compile_html_to_pdf(self.html, self.pdf, "fake-browser")

    @staticmethod
    def _target(command):
        return Path(next(arg.split("=", 1)[1] for arg in command if arg.startswith("--print-to-pdf=")))

    def test_waits_until_file_is_complete_after_launcher_returns(self):
        workers = []

        def launcher(command, **_):
            def write():
                target = self._target(command)
                time.sleep(0.3)
                target.write_bytes(FULL_PDF[:1500])  # 写了一半：够大，但没有结尾标记
                time.sleep(0.5)
                target.write_bytes(FULL_PDF)

            workers.append(threading.Thread(target=write))
            workers[0].start()
            return CompletedProcess(command, 0)  # 启动进程立刻返回成功

        self.assertTrue(self._convert(launcher))
        workers[0].join()
        self.assertEqual(self.pdf.read_bytes(), FULL_PDF)

    def test_missing_output_fails_and_keeps_previous_file(self):
        self.pdf.write_bytes(FULL_PDF)
        self.assertFalse(self._convert(lambda command, **_: CompletedProcess(command, 0), timeout=0.5))
        self.assertEqual(self.pdf.read_bytes(), FULL_PDF)  # 上一份成品保留，但不算本次成功

    def test_browser_error_fails_without_waiting(self):
        started = time.monotonic()
        self.assertFalse(self._convert(lambda command, **_: CompletedProcess(command, 1)))
        self.assertLess(time.monotonic() - started, 2)

    def test_daily_report_uses_the_shared_converter(self):
        self.assertIs(cloud_daily_pipeline.compile_html_to_pdf, converter.convert_html_to_pdf)


if __name__ == "__main__":
    unittest.main()
