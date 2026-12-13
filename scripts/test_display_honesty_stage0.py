# -*- coding: utf-8 -*-
"""页面不自带结论回归（阶段 0 铺开，2026-12-06）：
- 后端没给数据时，页面写明“未覆盖 / 未披露 / 暂不可用”，不再补上写死的读数或好听的结论
  （宏观罗盘曾固定写“2026-11-14”“VIX 28.18”“涨跌比 1.8 偏多顺风”，护城河卡曾补“供应商深度绑定、健康可控”）；
- 自选盯盘的移出、平仓、删除记录都要再点一次确认，确认时显示平仓参考价。
只读前端源码，不读写 data/。
"""

from __future__ import annotations

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
COMPONENTS = ROOT / "web" / "src" / "components"


def src(rel: str) -> str:
    return (COMPONENTS / rel).read_text(encoding="utf-8")


# 组件 -> 不得再出现的写死读数或代写结论
FORBIDDEN = {
    "dashboard/MacroCompassCard.tsx": ["2026-11-14", "VIX 28.18", "1.8 偏多顺风", "高息中枢定价约束", "3-4 成精选布局"],
    "analytics/MoatAndSupplyChainCard.tsx": ["健康可控区间", "行业良性区间", "内生现金流创造力"],
    "analytics/MultiAssetPenetrationCard.tsx": ["伦敦地下高安全金库"],
    "analytics/QuantMetricsSuiteCard.tsx": ["反映企业正常稳态营运", "确保分析数据时效性", "本地实时计算"],
    "common/SotpImpactBox.tsx": ["直接核心业务冲击"],
}


class TestNoFabricatedFallbacks(unittest.TestCase):
    def test_forbidden_phrases_gone(self):
        for rel, phrases in FORBIDDEN.items():
            text = src(rel)
            for phrase in phrases:
                with self.subTest(component=rel, phrase=phrase):
                    self.assertNotIn(phrase, text)

    def test_macro_regime_only_from_backend(self):
        # 2026-12-13：结论部分拆到 MarketVerdictPanel.tsx，两处都不得自带结论与读数
        panel = src("dashboard/MarketVerdictPanel.tsx")
        for text in (src("dashboard/MacroCompassCard.tsx"), panel):
            self.assertNotIn("marketRegime?.regime_title ||", text)
            self.assertNotIn("usAD", text)  # 涨跌比只显示后端研判给出的文字
        self.assertIn("大盘研判暂不可用", panel)

    def test_missing_dossier_items_marked(self):
        text = src("analytics/MoatAndSupplyChainCard.tsx")
        self.assertEqual(text.count("|| <span className=\"text-[var(--text-muted)]\">{NOT_COVERED_ZH}</span>"), 3)


class TestWatchlistConfirm(unittest.TestCase):
    def test_irreversible_actions_need_confirm(self):
        text = src("dashboard/WatchlistMonitorCard.tsx")
        for call in ("onToggleWatchlist(row.ticker)", "handleClosePosition(pos)", "handleDeletePosition(pos.position_id)"):
            with self.subTest(call=call):
                lines = [ln for ln in text.splitlines() if call in ln and "const handle" not in ln]
                self.assertTrue(lines)
                self.assertTrue(all("onConfirm=" in ln for ln in lines), lines)
        self.assertEqual(text.count("<ConfirmButton"), 3)
        self.assertIn("confirmLabel={`按 ${formatMoney(closePrice(pos), pos.market)} 平仓？`}", text)

    def test_confirm_button_does_not_block_page(self):
        text = src("common/ConfirmButton.tsx")
        self.assertIsNone(re.search(r"window\.confirm|confirm\(", text))
        self.assertIn("ARM_TIMEOUT_MS", text)


if __name__ == "__main__":
    unittest.main()
