# -*- coding: utf-8 -*-
"""已归档入口的回归检查（2026-12-07 阶段 2 D3）。

绕过统一采集出口的直连脚本、把行情数字写死在代码里的研报生成器已移入 scripts/archive：
1. 原位置不再有这些文件；
2. 归档文件一运行或被导入就以“已停用”退出，并写明替代入口；
3. 在用代码不再引用它们。
"""
from __future__ import annotations

from pathlib import Path
import re
import runpy
import unittest

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE = ROOT / "scripts" / "archive"

# 归档文件名 → 停用说明里必须写明的替代入口
ARCHIVED = {
    "acquire_step1_public_data.py": "market_close_pipeline.py",
    "backfill_sepa_ohlcv.py": "market_close_pipeline.py",
    "collect_strategy_market_history.py": "market_close_pipeline.py",
    "daemon_full_universe_collector.py": "market_close_pipeline.py",
    "force_collect_universe_prices.py": "market_close_pipeline.py",
    "market_summary_generator.py": "daily_briefing_input.py",
    "generate_daily_market_briefings_scenario2.py": "daily_briefing_input.py",
    "generate_market_briefings_sample.py": "daily_briefing_input.py",
    "build_and_upload_today_briefings.py": "daily_briefing_input.py",
    "harden_dossier_entrypoints.py": "daily_briefing_input.py",
}
LIVE_DIRS = ("scripts", "finance_tools", "financial_reporting", "financial_core", "data_ingestion")


class TestArchivedEntrypoints(unittest.TestCase):
    def test_not_in_live_locations(self):
        for name in ARCHIVED:
            self.assertFalse((ROOT / "scripts" / name).exists(), name)
            self.assertFalse((ROOT / "financial_reporting" / name).exists(), name)
            self.assertTrue((ARCHIVE / name).exists(), name)

    def test_running_archived_file_stops_with_replacement(self):
        for name, replacement in ARCHIVED.items():
            with self.assertRaises(SystemExit, msg=name) as ctx:
                runpy.run_path(str(ARCHIVE / name), run_name="__main__")
            message = str(ctx.exception.code)
            self.assertIn("已停用", message, name)
            self.assertIn(replacement, message, name)

    def test_live_code_does_not_reference_archived_modules(self):
        stems = [Path(name).stem for name in ARCHIVED]
        pattern = re.compile(r"\b(" + "|".join(map(re.escape, stems)) + r")\b")
        offenders = []
        for top in LIVE_DIRS:
            for path in (ROOT / top).rglob("*.py"):
                rel = path.relative_to(ROOT)
                if rel.parts[:2] == ("scripts", "archive") or path.name == Path(__file__).name:
                    continue
                if pattern.search(path.read_text(encoding="utf-8", errors="ignore")):
                    offenders.append(str(rel))
        self.assertEqual(offenders, [])


if __name__ == "__main__":
    unittest.main()
