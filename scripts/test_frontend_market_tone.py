"""前端涨跌配色回归守卫：全站统一「红涨蓝跌」，安全边际折价为蓝。

涨跌方向必须经 web/src/utils/marketTone.ts 着色；组件内不得再出现
「数值 >= 0 ? 绿 : 红」这类绿涨红跌三元表达式（曾导致下跌被涂成红色、被误读为上涨）。
"""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WEB_SRC = ROOT / "web" / "src"

# 方向型数值字段（价格变动、增速、动量、收益、安全边际）后紧跟比较，再以绿色作为“真”分支。
# 通过率、覆盖率等质量状态不属于涨跌方向，绿色表示“达标”是允许的。
_GREEN_UP = re.compile(
    r"(?:change|chg|yoy|momentum|mos|margin_of_safety|return)[\w.?\])]*"
    r"\s*(?:>=|>)\s*-?[\d.]*\s*\?\s*['\"`][^'\"`]*\b(?:text|bg)-(?:emerald|green)-",
    re.IGNORECASE,
)


class TestFrontendMarketTone(unittest.TestCase):
    def test_tone_helper_maps_rise_red_fall_blue(self):
        src = (WEB_SRC / "utils" / "marketTone.ts").read_text(encoding="utf-8")
        self.assertRegex(src, r"rise:\s*'text-rose-")
        self.assertRegex(src, r"fall:\s*'text-blue-")
        # 安全边际为正（折价）→ fall（蓝）；为负（溢价）→ rise（红）
        self.assertIn("return mosPct > 0 ? 'fall' : 'rise'", src)

    def test_no_green_up_ternaries_on_direction_values(self):
        offenders = []
        for path in WEB_SRC.rglob("*.tsx"):
            text = path.read_text(encoding="utf-8")
            for match in _GREEN_UP.finditer(text):
                line = text.count("\n", 0, match.start()) + 1
                offenders.append(f"{path.relative_to(ROOT)}:{line}")
        self.assertEqual(offenders, [], "发现绿涨红跌着色，请改用 utils/marketTone.ts")


if __name__ == "__main__":
    unittest.main()
