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


# ---- 第二十二轮后半：按用户确认的 4 处改版，以及截图时发现的面板定位问题 ----

def _rules_with_layer(css: str):
    """返回 [(选择器, 声明体, 是否在 @layer 里)]，只看普通样式规则."""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    out = []
    stack = []
    buf = ""
    for ch in css:
        if ch == "{":
            head = buf.strip()
            buf = ""
            if head.startswith("@layer"):
                stack.append(("layer", head))
            elif head.startswith("@"):
                stack.append(("at", head))
            else:
                stack.append(("rule", head))
        elif ch == "}":
            if stack:
                kind, head = stack.pop()
                if kind == "rule":
                    out.append((head, buf, any(k == "layer" for k, _ in stack)))
            buf = ""
        elif ch == ";" and stack and stack[-1][0] != "rule":
            buf = ""
        else:
            buf += ch
    return out


def _read(rel: str) -> str:
    return (WEB_SRC / rel).read_text(encoding="utf-8")


def _visible(text: str) -> str:
    """去掉注释行，只留会显示或执行的代码."""
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
    return "\n".join(l for l in text.splitlines() if not l.strip().startswith("//"))


class TestPanelPositionYieldsToUtilities(unittest.TestCase):
    """.ice-panel 的 position / overflow 不进层时，会压过 sticky、overflow-y-auto：
    事件详情面板与计算分析左栏本该吸顶，实际被 top 值整体往下推，详情面板也不能滚动."""

    def test_parser_sees_layers(self):
        rules = _rules_with_layer(".a{position:relative}@layer components{.b{overflow:hidden}}")
        self.assertEqual([(s, l) for s, _, l in rules], [(".a", False), (".b", True)])

    def test_ice_panel_and_block_position_is_layered(self):
        rules = _rules_with_layer(_read("index.css"))
        for cls in (".ice-panel", ".ice-block"):
            for sel, body, layered in rules:
                parts = [p.strip() for p in sel.split(",")]
                if cls in parts and not layered:
                    self.assertNotRegex(body, r"\bposition\s*:", f"{sel} 在层外写了 position")
                    self.assertNotRegex(body, r"\boverflow\s*:", f"{sel} 在层外写了 overflow")
            self.assertTrue(
                any(cls in [p.strip() for p in sel.split(",")] and layered and "position" in body
                    for sel, body, layered in rules),
                f"{cls} 的 position 应放在 @layer components 里",
            )


class TestEventListIsCompact(unittest.TestCase):
    def setUp(self):
        self.radar = _read("components/intelligence/EventRadarView.tsx")
        self.tab = _read("components/IntelligenceTab.tsx")

    def test_level_filter_only_on_stat_cards(self):
        self.assertNotIn("SEVERITY_FILTERS", self.radar)
        self.assertNotIn("情报分类", self.radar)
        self.assertIn("kpiCards", self.tab)

    def test_one_line_per_message(self):
        self.assertIn('data-testid="event-list-compact"', self.radar)
        # 摘要、原文摘录、涉及公司标签都在右侧详情里看，列表不再重复
        shown = _visible(self.radar)
        self.assertNotIn("MicroImpactBox", shown)
        self.assertNotIn("原文摘录", shown)
        self.assertNotIn("<EntityPills", shown)
        self.assertIn("onSelectEvent(ev.event_id)", self.radar)
        self.assertRegex(self.tab, r"const pageSize = 20\b")

    def test_utc_note_kept_in_view_bar(self):
        self.assertIn("按世界标准时间 UTC 归日", self.tab)


class TestStockBoardControlsGrouped(unittest.TestCase):
    def setUp(self):
        self.board = _read("components/dashboard/SepaValueBreakoutBoard.tsx")

    def test_three_labelled_groups(self):
        for label in ("市场", "预算", "筛选"):
            self.assertIn(f'<SegmentGroup label="{label}">', self.board)

    def test_one_active_colour(self):
        controls = self.board.split('data-testid="sepa-board-controls"', 1)[1].split("<LoadErrorNotice", 1)[0]
        for colour in ("bg-indigo-600", "bg-teal-600", "bg-amber-50", "bg-sky-50"):
            self.assertNotIn(colour, controls)
        self.assertIn("active ? 'bg-sky-600 text-white'", self.board)


class TestPageHeaderShared(unittest.TestCase):
    TABS = ("DashboardTab", "IntelligenceTab", "CollectionTab", "AnalyticsTab", "LogsTab", "ComplianceAuditTab")

    def test_every_tab_uses_page_header(self):
        for name in self.TABS:
            text = _read(f"components/{name}.tsx")
            self.assertIn("<PageHeader", text, name)
            self.assertNotIn("<h1", text, f"{name} 还有自己的大标题")

    def test_header_is_one_slim_line(self):
        text = _read("components/common/PageHeader.tsx")
        self.assertIn("text-lg", text)
        self.assertNotIn("ice-panel", text)
        # 右侧操作区允许收缩换行，窄屏不撑出横向滚动
        self.assertNotIn("gap-2 shrink-0\">{actions}", text)


class TestLeftoverJargonReplaced(unittest.TestCase):
    TERMS = ("标的资产池索引", "全态", "SEPA枢轴", "可DCF财报", "价值共振", "观察池", "单季加速",
             "快速注入核心资产池", "增量断点续传", "日线时序自动保鲜", "批量行情同步工作台",
             "待补充权威财报清单", "全市场投研核心数据资产盘点", "一键跑完全盘", "二阶形态观察",
             "标的深度投研与估值模型台", "仅看低估共振", "选股器展开",
             # 左栏资产分类名：用户确认也换成直白说法
             "成长动量", "核心ETF", "黄金大宗", "红利防御", "个股追踪")
    FILES = ("components/analytics/CandidateListSidebar.tsx", "components/AnalyticsTab.tsx",
             "components/CollectionTab.tsx", "components/collection/BatchQuotesWorkbench.tsx",
             "components/collection/DataInventoryOverview.tsx", "components/collection/KlineCalibrationPanel.tsx",
             "components/analytics/FinancialStatementsCard.tsx", "components/dashboard/SepaValueBreakoutBoard.tsx")

    def test_terms_gone(self):
        for rel in self.FILES:
            text = _visible(_read(rel))
            for term in self.TERMS:
                self.assertNotIn(term, text, f"{rel} 里还有 {term}")


if __name__ == "__main__":
    unittest.main()
