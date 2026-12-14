"""界面梳理（第二十二轮）的回归守卫：都是在无界面浏览器里截图看到的问题。

1. 全局样式里不进层的元素规则会压过 Tailwind 工具类（Tailwind v4 的工具类都在 @layer 里）：
   按钮写了 text-xs 实际显示 16 像素、页面标题写了 text-xl 实际是 2.35rem 的大标题、
   段落写的 mt-1 被清零。元素级默认样式必须放进 @layer base。
2. 三个分批更新报价的旧接口返回 {status:'success', data}，没有 ok 字段，
   读取函数把它当成读取失败，采集中心一打开就报“分批更新进度没有读到”。
3. 审计页把“调度线程在跑”说成“自动调度运行中”，和采集中心的“自动调度已关”互相矛盾。
4. 接近 52 周新高新低在历史不足时显示“+0 家 / -0 家”。
"""

from pathlib import Path
import re
import unittest

ROOT = Path(__file__).resolve().parents[1]
WEB_SRC = ROOT / "web" / "src"

# 组件里会用 Tailwind 工具类改样式的元素；它们的全局默认样式不能留在层外
_ELEMENTS = {"button", "input", "select", "textarea", "h1", "h2", "h3", "h4", "p",
             "dd", "dt", "details", "summary", "pre", "li", "code", "span", "div", "a"}
_ELEMENT_SELECTOR = re.compile(r"^[a-z][a-z0-9]*(?:\[[^\]]*\])?(?::[a-z-]+(?:\([^)]*\))?)*$")


def _unlayered_element_rules(css: str):
    """返回不在任何 @layer 里、且选择器只由元素组成（没有类名或 id）的规则选择器."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    found = []
    stack = []  # 每层花括号是 'layer' / 'at' / 'rule'
    buf = ""
    for ch in css:
        if ch == "{":
            head = buf.strip()
            buf = ""
            if head.startswith("@layer"):
                stack.append("layer")
            elif head.startswith("@"):
                stack.append("at")
            else:
                stack.append("rule")
                if "layer" not in stack[:-1] and "rule" not in stack[:-1]:
                    parts = [p.strip() for p in head.split(",") if p.strip()]
                    if parts and all(_ELEMENT_SELECTOR.match(p) for p in parts) and any(
                        re.match(r"[a-z0-9]+", p).group(0) in _ELEMENTS for p in parts
                    ):
                        found.append(head)
        elif ch == "}":
            if stack:
                stack.pop()
            buf = ""
        elif ch == ";" and (not stack or stack[-1] != "rule"):
            buf = ""  # @import / @custom-variant 这类单行规则
        else:
            buf += ch
    return found


class TestGlobalCssDoesNotOverrideUtilities(unittest.TestCase):
    def test_parser_flags_unlayered_and_skips_layered(self):
        css = "button { font: inherit; }\n.x button { color: red; }\n@layer base { h1 { font-size: 2rem; } }\n@media (max-width: 1px) { p { margin: 0; } }"
        self.assertEqual(_unlayered_element_rules(css), ["button", "p"])

    def test_element_defaults_are_inside_layer_base(self):
        offenders = []
        for name in ("index.css", "App.css"):
            for selector in _unlayered_element_rules((WEB_SRC / name).read_text(encoding="utf-8")):
                offenders.append(f"{name}: {selector}")
        self.assertEqual(offenders, [], "元素级默认样式要放进 @layer base，否则会压过组件里写的 Tailwind 字号与间距")


class TestLegacySuccessEnvelope(unittest.TestCase):
    def test_request_accepts_status_success_without_ok(self):
        src = (WEB_SRC / "services" / "api.ts").read_text(encoding="utf-8")
        self.assertIn("json.ok === undefined && (json as { status?: unknown }).status === 'success'", src)
        # 整包作为 data，页面照旧按 res.data.data 读
        self.assertIn("data: json as unknown as T", src)

    def test_stream_endpoints_still_use_legacy_envelope(self):
        """如果后端改成标准信封，前端三处 res.data.data 要一起改；这里提醒两边同步"""
        src = (ROOT / "financial_reporting" / "terminal_mixins" / "quotes_mixin.py").read_text(encoding="utf-8")
        for name in ("get_stream_chunk_status", "stream_collect_full_universe_quotes"):
            body = src.split(f"def {name}", 1)[1].split("\n    def ", 1)[0]
            self.assertIn('"status": "success"', body, name)
            self.assertNotIn('"ok":', body, name)


class TestSchedulerWordingMatches(unittest.TestCase):
    def test_audit_chip_uses_shared_wording(self):
        audit = (WEB_SRC / "components" / "ComplianceAuditTab.tsx").read_text(encoding="utf-8")
        self.assertNotIn("运行中' : '未运行'", audit)
        self.assertIn("schedulerChipText(healthData)", audit)
        shared = (WEB_SRC / "services" / "schedulerState.ts").read_text(encoding="utf-8")
        self.assertIn("scheduler_automatic_enabled === false) return '自动调度已关", shared)
        self.assertIn("自动调度${info.automatic_enabled ? '已开' : '已关'}", shared)


class TestHighLowPlaceholderZeros(unittest.TestCase):
    def test_no_data_high_low_shows_dash(self):
        src = (WEB_SRC / "components" / "dashboard" / "MarketBreadthAndSectorsCard.tsx").read_text(encoding="utf-8")
        self.assertIn("const hlAvailable = available && hl.status_code !== 'NO_DATA'", src)
        self.assertNotIn("{available ? `+${hl.new_52w_highs} 家`", src)
        self.assertNotIn("{available ? `-${hl.new_52w_lows} 家`", src)


if __name__ == "__main__":
    unittest.main()
