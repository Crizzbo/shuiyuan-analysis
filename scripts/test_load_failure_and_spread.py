# -*- coding: utf-8 -*-
"""读取失败不显示成 0、利差带“基点”能读出、页面标签之间的工程字样（2026-12-14）：
- 利差卡改成“+52 基点”后，大盘综合判断仍能读出数字，不会当成缺数据；
- 门禁能查到写在页面标签之间的工程字样（以前只查引号里的字）；
- 前端请求失败统一带中文原因，页面在读取失败时提示“读取失败”，不再把失败显示成 0 或“没有记录”。
只读源码和规则，不读写 data/。
"""

from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_core.engines.holistic_market_synthesis_engine import _to_float  # noqa: E402
from scripts.verify_display_honesty import _matches  # noqa: E402

WEB = ROOT / "web" / "src"


def src(rel: str) -> str:
    return (WEB / rel).read_text(encoding="utf-8")


class SpreadUnitParsing(unittest.TestCase):
    def test_basis_point_units(self) -> None:
        self.assertEqual(_to_float("+52 基点"), 52.0)
        self.assertEqual(_to_float("-12 基点"), -12.0)
        self.assertEqual(_to_float("+27.0 bps"), 27.0)
        self.assertEqual(_to_float("+3 个基点"), 3.0)
        self.assertEqual(_to_float("1,234.5"), 1234.5)

    def test_missing_stays_missing(self) -> None:
        self.assertIsNone(_to_float("—"))
        self.assertIsNone(_to_float(None))
        self.assertIsNone(_to_float(True))


class TechnicalWordingGate(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        rules = json.loads((ROOT / "config" / "display_honesty_rules.json").read_text(encoding="utf-8"))
        cls.check = rules["checks"]["technical_wording"]

    def test_jsx_text_is_checked(self) -> None:
        self.assertEqual(_matches(self.check, "<p>Chunk-and-Stream 方案1 已就绪</p>"), 1)
        self.assertEqual(_matches(self.check, "<span>均R {x}R · MoS {y}</span>"), 1)

    def test_plain_business_words_pass(self) -> None:
        self.assertEqual(_matches(self.check, "<p>全市场报价分批更新</p>"), 0)
        self.assertEqual(_matches(self.check, "<span>安全边际 {y}</span>"), 0)


class LoadFailureIsNotZero(unittest.TestCase):
    def test_request_failures_carry_a_reason(self) -> None:
        api = src("services/api.ts")
        self.assertIn("连不上服务，请确认服务正在运行后重试", api)
        self.assertIn("export function ensureOk", api)
        self.assertIn("export function loadErrorOf", api)

    def test_notice_says_empty_is_not_no_data(self) -> None:
        notice = src("components/common/LoadErrorNotice.tsx")
        self.assertIn("这不代表没有数据", notice)
        self.assertIn('role="alert"', notice)

    def test_pages_show_the_notice(self) -> None:
        for rel in (
            "components/IntelligenceTab.tsx",
            "components/intelligence/EventRadarView.tsx",
            "components/LogsTab.tsx",
            "components/ComplianceAuditTab.tsx",
            "components/CollectionTab.tsx",
            "components/collection/KlineCalibrationPanel.tsx",
            "components/collection/FilingsReplenishmentPanel.tsx",
            "components/dashboard/SepaValueBreakoutBoard.tsx",
        ):
            text = src(rel)
            self.assertTrue(
                "LoadErrorNotice" in text or "loadError" in text,
                f"{rel} 没有读取失败提示",
            )

    def test_audit_totals_are_not_zero_when_missing(self) -> None:
        text = src("components/ComplianceAuditTab.tsx")
        self.assertNotIn("?? 0", text.split("const noAuditNote")[0][-1500:])
        self.assertIn("审计结果没有读到", text)


if __name__ == "__main__":
    unittest.main()
