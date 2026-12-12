# -*- coding: utf-8 -*-
"""突发事件因果解析与买方研判提炼引擎 (Event Distillation & Interpretation Engine).

职责：
1. 从非结构化官方公告与快讯（SEC 8-K/10-K/10-Q、日本央行/美联储/欧洲央行公报、科技巨头官方发布）中提炼微观物理事实与买方研判；
2. 剥离无用 HTML 标签，解析 SEC 8-K 具体披露 Item 编号并映射为中文商业影响；
3. 动态穿透关联企业 CIK -> 真实上市 Ticker，赋予即时下钻与 DCF 估值穿透能力；
4. 摘要只陈述原文能读到的事实（发布机构、原标题、正文摘录、8-K 披露事项），不追加推测性解读；
   分类按信源地址判定官方公报，其余按标题关键词整词匹配，识别不了的归为综合财经事件。
"""

from __future__ import annotations

import html
import json
import logging
from pathlib import Path
import re
from typing import Any, Collection, Dict, List, Optional, Tuple

from financial_core.engines.event_radar_engine import EventCategory
from financial_core.engines.tiered_universe_manager import TieredUniverseManager

logger = logging.getLogger(__name__)

# SEC Form 8-K 披露事项标准买方中文映射字典 (SEC Regulation S-K Item Mappings)
SEC_8K_ITEM_MAP: Dict[str, Tuple[str, str, str]] = {
    # Item: (中文名称, 严重等级, 业务分部)
    "1.01": ("签署重大实质性协议", "P1", "重大商业协议与合同"),
    "1.02": ("重大实质性协议终止", "P1", "商业合同与合作变更"),
    "1.03": ("公司破产重组或司法接管", "P0", "破产清算与重组"),
    "1.04": ("矿山安全合规停产通报", "P2", "安全生产与矿山合规"),
    "1.05": ("重大网络安全侵害事件", "P0", "网络与数据安全"),
    "2.01": ("完成重大资产收购或处置剥离", "P1", "并购重组与资产交易"),
    "2.02": ("季度经营业绩与财务状况披露 (财报发布)", "P1", "公司财报与经营业绩"),
    "2.03": ("产生重大直接债务或表外融资承诺", "P1", "债务融资与负债结构"),
    "2.04": ("触发重大债务加速清偿违约条款", "P0", "信用违约与债务清偿"),
    "2.05": ("关停退出或资产处置重大会计重组费用", "P1", "重组退出与裁员减值"),
    "2.06": ("计提重大资产/商誉减值准备", "P1", "资产质量与减值计提"),
    "3.01": ("收到退市警告或不满足持续上市标准通告", "P0", "交易所上市合规"),
    "3.02": ("未登记股权证券私募发行与增发", "P1", "股权融资与股份稀释"),
    "3.03": ("证券持有人权利重大变更", "P1", "公司治理与股东权益"),
    "4.01": ("独立审计师/会计师事务所聘任变更", "P1", "财务审计与内控"),
    "4.02": ("前期财务报表重述不可信警示 (重大会计差错)", "P0", "会计合规与重述风险"),
    "5.01": ("公司实际控制权变更", "P1", "控制权与实控人变更"),
    "5.02": ("核心董监高人员离任/新任命及薪酬变动", "P1", "核心管理团队与治理"),
    "5.03": ("公司章程/治理细则修订或财年变更", "P2", "公司治理与章程修订"),
    "5.04": ("员工福利计划临时停牌与交易限制", "P2", "员工持股与福利计划"),
    "5.05": ("职业道德规范修订或豁免", "P2", "企业伦理与道德规范"),
    "5.06": ("空壳公司状态变更", "P2", "壳公司与资产注入"),
    "5.07": ("股东大会提案投票表决结果", "P2", "股东大会决议"),
    "5.08": ("股东提名董事事项公告", "P2", "董事会提名与治理"),
    "7.01": ("公平披露规则 (Reg FD) 口径业务沟通交流", "P2", "投资者关系与Reg FD"),
    "8.01": ("董事会认定的其他重大临时事项", "P2", "其他重大临时公告"),
    "9.01": ("财务报表及相关展件补充披露", "P2", "财务报表展件"),
}


# 单家公司申报的重要性分两步定：先看披露事项（上表），再看公司是否在关注范围内。
# 关注范围 = 分级资产池的核心池、主线池与已建档公司；只有名录索引的公司不在范围内，
# 其申报最高只到“行业动态”，例行公告不占“极高影响”“重要关注”的位置。
# 使用者自己的自选与持仓不受此限，由 severity_for_audience 放开。
FOCUS_TIERS = frozenset({"TIER_0", "TIER_1", "TIER_2"})
OUT_OF_FOCUS_SEVERITY_CAP = "P2"


def severity_for_audience(view: Dict[str, Any], followed_tickers: Collection[str] = ()) -> str:
    """事件对当前使用者的重要性.

    单家公司的申报：公司在使用者的自选或持仓里时，按披露事项本身的等级；
    否则按资产池关注范围封顶后的等级。其余事件原样返回。
    """
    if view.get("subject_ticker") and view["subject_ticker"] in followed_tickers:
        return view["filing_severity"]
    return view["severity_level"]


class EventDistillationEngine:
    """突发事件多源事实因果解析引擎."""

    def __init__(self, project_root: Optional[Path] = None):
        self.root = project_root or Path(__file__).resolve().parents[2]
        self._cik_to_ticker_cache: Optional[Dict[str, str]] = None
        self._cik_to_name_cache: Optional[Dict[str, str]] = None
        self._universe: Optional[TieredUniverseManager] = None

    def is_in_focus(self, ticker: Optional[str]) -> bool:
        """公司是否在关注范围内（见 FOCUS_TIERS）；资产池按本引擎的项目根目录读取，只加载一次."""
        if not ticker:
            return False
        if self._universe is None:
            data = self.root / "data"
            self._universe = TieredUniverseManager(
                sec_path=data / "universe" / "sec_company_tickers.json",
                jpx_path=data / "universe" / "jpx_company_tickers.json",
                sp500_path=data / "universe" / "sp500_universe.json",
                sec_cache_dir=data / "official_filings" / "sec",
            )
        record = self._universe.lookup(ticker, "US")
        return record is not None and record.tier in FOCUS_TIERS

    def _load_sec_tickers(self) -> None:
        """从项目底账加载 SEC CIK -> Ticker 权威映射 (仅一次，缓存内存)."""
        if self._cik_to_ticker_cache is not None:
            return

        self._cik_to_ticker_cache = {}
        self._cik_to_name_cache = {}
        sec_tickers_path = self.root / "data" / "universe" / "sec_company_tickers.json"
        if not sec_tickers_path.exists():
            return

        try:
            with open(sec_tickers_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            for item in data.values():
                cik_padded = str(item.get("cik_str", "")).zfill(10)
                ticker = str(item.get("ticker", "")).strip().upper()
                name = str(item.get("title", "")).strip()
                if cik_padded and ticker:
                    self._cik_to_ticker_cache[cik_padded] = ticker
                    self._cik_to_name_cache[cik_padded] = name
        except Exception as e:
            logger.warning("加载 SEC 公司代码底账失败: %s", e)

    def resolve_ticker_by_cik(self, cik_str: str) -> Optional[str]:
        """根据 10 位或不足 10 位的 CIK 查验对应美股 Ticker."""
        self._load_sec_tickers()
        if not self._cik_to_ticker_cache:
            return None
        cik_norm = cik_str.strip().zfill(10)
        return self._cik_to_ticker_cache.get(cik_norm)

    @staticmethod
    def clean_html_text(raw_html: Optional[str] = None) -> str:
        """剥离 HTML 标签，解码实体字符，清理多余空白为可读纯文本."""
        if not raw_html:
            return ""
        text = str(raw_html)
        text = html.unescape(text)
        # 将换行/段落标签转为清晰符号
        text = re.sub(r"<(?:br|p|div)\s*/?>", " · ", text, flags=re.IGNORECASE)
        # 剥离所有 HTML 标签
        text = re.sub(r"<[^>]+>", " ", text)
        # 压缩多余空白
        text = re.sub(r"\s+", " ", text).strip()
        # 清除前导/尾随的点
        text = text.strip("· ").strip()
        return text

    def parse_sec_filing_event(
        self,
        title: str,
        content: str,
    ) -> Optional[Dict[str, Any]]:
        """深度解析 SEC 官方申报 (8-K, 10-K, 10-Q, 6-K, Form 4 等)."""
        # 匹配标题形式: 8-K - MOBIX LABS, INC (0001855467) (Filer)
        pattern = r"(8-K(?:/A)?|10-K(?:/A)?|10-Q(?:/A)?|6-K(?:/A)?|Form\s+4|SC\s+13[DG](?:/A)?)\s*-\s*([^(]+?)\s*\((\d+)\)"
        m = re.search(pattern, title, re.IGNORECASE)
        if not m:
            # 备选匹配: 包含 8-K 或 10-K 的宽松标题
            if not any(f in title.upper() for f in ["8-K", "10-K", "10-Q", "6-K"]):
                return None
            form_type = "8-K" if "8-K" in title.upper() else "SEC 报告"
            company_raw = title
            cik_raw = ""
        else:
            form_type = m.group(1).upper()
            company_raw = m.group(2).strip()
            cik_raw = m.group(3).strip()

        # 查找上市代码
        ticker = self.resolve_ticker_by_cik(cik_raw) if cik_raw else None

        # 构造实体
        entities: List[str] = []
        if ticker:
            entities.append(f"{company_raw} ({ticker})")
            entities.append(ticker)
        elif company_raw:
            entities.append(company_raw)
        entities.append("美国证监会 (SEC)")

        # 从正文中提取 8-K Items
        items_found = re.findall(r"Item\s+(\d+\.\d+)[:\s]+([^<\n\r·]+)", content, re.IGNORECASE)

        severity = "P2"
        segments = ["公司治理与证券合规"]
        item_zh_list = []

        if items_found:
            for item_num, item_desc in items_found:
                num_clean = item_num.strip()
                if num_clean in SEC_8K_ITEM_MAP:
                    zh_name, item_sev, item_seg = SEC_8K_ITEM_MAP[num_clean]
                    item_zh_list.append(f"Item {num_clean} ({zh_name})")
                    if item_sev == "P0":
                        severity = "P0"
                    elif item_sev == "P1" and severity != "P0":
                        severity = "P1"
                    if item_seg not in segments:
                        segments.append(item_seg)
                else:
                    item_zh_list.append(f"Item {num_clean} ({item_desc.strip()[:20]})")

        # 摘要只陈述申报里能读到的事实（公司、表格类型、披露事项编号），不追加推测
        company_display = f"{company_raw} ({ticker})" if ticker else company_raw
        cik_note = f" (CIK: {cik_raw})" if cik_raw else ""
        if form_type == "8-K":
            if item_zh_list:
                impact = f"{company_display} 提交 8-K 临时报告：披露 {'、'.join(item_zh_list[:3])}。"
            else:
                impact = f"{company_display} 提交 8-K 临时报告{cik_note}；摘要未列出披露事项编号。"
            duration = "中期 1~6 个月"
        elif form_type == "10-K":
            impact = f"{company_display} 提交 10-K 年度报告（经审计的全年财务报表）。"
            severity = "P1"
            segments = ["年度财务报表"]
            duration = "长期年度基准"
        elif form_type == "10-Q":
            impact = f"{company_display} 提交 10-Q 季度报告（季度财务报表）。"
            severity = "P1"
            segments = ["季度财务报表"]
            duration = "中期 1~3 个月"
        else:
            impact = f"{company_display} 提交 {form_type} 申报文件{cik_note}。"
            duration = "短期"

        return {
            "category": EventCategory.CORPORATE_FILING.value,
            "involved_entities": entities,
            "micro_physical_impact": impact,
            "estimated_duration": duration,
            "affected_business_segments": segments,
            # “P2”>“P1”>“P0”：取较大者即取较轻的等级
            "severity_level": severity if self.is_in_focus(ticker) else max(severity, OUT_OF_FOCUS_SEVERITY_CAP),
            "filing_severity": severity,
            "subject_ticker": ticker,
            "clean_content": self.clean_html_text(content),
        }

    def _official_release(
        self,
        title: str,
        content: str,
        *,
        publisher: str,
        category: EventCategory,
        entities: List[str],
        segments: List[str],
        severity: str = "P2",
        duration: str = "中期 1~3 个月",
        kind: str = "发布",
    ) -> Dict[str, Any]:
        """官方信源的统一摘要：发布机构 + 原标题 + 正文前 100 字，不加任何推测性解读。"""
        clean = self.clean_html_text(content or title)
        impact = f"{publisher}{kind}：{title}"
        if clean and clean != title and len(clean) > len(title):
            impact += f"；正文摘要：{clean[:100].rstrip('· ')}"
        return {
            "category": category.value,
            "involved_entities": entities,
            "micro_physical_impact": impact + "。",
            "estimated_duration": duration,
            "affected_business_segments": segments,
            "severity_level": severity,
            "clean_content": clean,
        }

    def parse_central_bank_event(
        self,
        title: str,
        content: str,
        source: str,
    ) -> Optional[Dict[str, Any]]:
        """按信源识别美联储、日本央行、欧洲央行公报；只按标题词区分公报类型。"""
        t_low, s_low = title.lower(), source.lower()
        cb = EventCategory.CENTRAL_BANK_LIQUIDITY
        if "boj.or.jp" in s_low or re.search(r"\bboj\b|bank of japan", s_low) or "日本银行" in title:
            if re.search(r"monetary policy|statement", t_low) or "货币政策" in title:
                kind, sev = "货币政策公告", "P1"
            elif re.search(r"\bspeech\b|\baddress\b", t_low) or "讲话" in title or "演讲" in title:
                kind, sev = "官员讲话", "P2"
            elif re.search(r"\baccounts\b|balance sheet", t_low):
                kind, sev = "账户与资产负债数据", "P2"
            else:
                kind, sev = "发布", "P2"
            return self._official_release(title, content, publisher="日本央行", category=cb,
                                          entities=["日本央行 (BoJ)"], segments=["日本宏观流动性", "日元汇率"],
                                          severity=sev, kind=kind)
        if "ecb.europa.eu" in s_low or "european central bank" in t_low:
            kind = "官员讲话" if ":" in title else "发布"
            return self._official_release(title, content, publisher="欧洲央行", category=cb,
                                          entities=["欧洲央行 (ECB)"], segments=["欧元区货币市场"],
                                          severity="P2", kind=kind)
        if "federalreserve.gov" in s_low or re.search(r"\bfomc\b|federal reserve", t_low):
            if re.search(r"\bfomc\b.*statement|monetary policy", t_low):
                kind, sev = "货币政策公告", "P1"
            elif "minutes" in t_low:
                kind, sev = "议息会议纪要", "P1"
            else:
                kind, sev = "发布", "P2"
            return self._official_release(title, content, publisher="美联储", category=cb,
                                          entities=["美联储 (Federal Reserve)"], segments=["美元流动性", "无风险利率"],
                                          severity=sev, kind=kind)
        return None

    def parse_corporate_tech_event(
        self,
        title: str,
        content: str,
        source: str,
    ) -> Optional[Dict[str, Any]]:
        """企业官方博客/新闻室（按信源地址识别，不按标题关键词）与监管机构公报。"""
        s_low = source.lower()
        for domain, publisher, entities in _OFFICIAL_COMPANY_FEEDS:
            if domain in s_low:
                return self._official_release(title, content, publisher=publisher,
                                              category=EventCategory.CORPORATE_RELEASE,
                                              entities=list(entities), segments=["公司官方动态"])
        if "sec.gov/news" in s_low:
            return self._official_release(title, content, publisher="美国证监会", category=EventCategory.STATE_POLICY,
                                          entities=["美国证监会 (SEC)"], segments=["证券监管"])
        if "federalregister.gov" in s_low and "industry-and-security" in s_low:
            return self._official_release(title, content, publisher="美国商务部工业与安全局",
                                          category=EventCategory.GEOPOLITICAL,
                                          entities=["美国商务部工业与安全局 (BIS)"], segments=["出口管制"],
                                          severity="P1", kind="联邦公报")
        return None

    def distill_single_event(
        self,
        title: str,
        content: str,
        source: str = "Official_Feed",
        fallback_category: str = "Other_Macro_Event",
    ) -> Dict[str, Any]:
        """对单一事件做结构化摘要：先按信源识别官方公报，其余按标题关键词（整词匹配）归类。

        只使用原文能读到的事实；识别不了的归为“综合财经事件”，摘要即原标题与正文摘录。
        fallback_category 仅在关键词也未命中时使用（读取已存记录时应传默认值，不沿用旧分类）。
        """
        res = (self.parse_sec_filing_event(title, content)
               or self.parse_central_bank_event(title, content, source)
               or self.parse_corporate_tech_event(title, content, source))
        if res:
            return res

        source_clean = re.sub(r"https?://(?:www\.)?([^/]+).*", r"\1", source)
        category = keyword_category(title) or fallback_category
        return self._official_release(
            title, content, publisher=source_clean,
            category=EventCategory(category) if category in _CATEGORY_VALUES else EventCategory.OTHER_MACRO,
            entities=mentioned_companies(title) or [source_clean], segments=["综合"])


# 企业官方信源：(信源地址片段, 发布机构中文名, 涉及主体)
_OFFICIAL_COMPANY_FEEDS: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("blogs.nvidia.com", "英伟达官方博客", ("英伟达 (NVDA)", "NVDA")),
    ("blog.google", "谷歌官方博客", ("谷歌 (GOOGL)", "GOOGL")),
    ("blogs.microsoft.com", "微软官方博客", ("微软 (MSFT)", "MSFT")),
    ("apple.com/newsroom", "苹果官方新闻室", ("苹果 (AAPL)", "AAPL")),
)

_CATEGORY_VALUES = {c.value for c in EventCategory}

# 关键词归类规则（按顺序取第一条命中）：英文整词匹配（不区分大小写），中文按字面匹配
_KEYWORD_RULES: Tuple[Tuple[EventCategory, str], ...] = (
    (EventCategory.ANTITRUST_LITIGATION, r"\bantitrust\b|\bftc\b|\bdoj\b|反垄断"),
    (EventCategory.LABOR_STRIKES, r"\b(?:workers?|port|dock|rail|union)\s+strikes?\b|\bon strike\b|\bwalkouts?\b|罢工"),
    (EventCategory.GEOPOLITICAL, r"\bsanctions?\b|\bexport controls?\b|\btariffs?\b|制裁|出口管制|关税"),
    (EventCategory.CENTRAL_BANK_LIQUIDITY, r"\bfederal reserve\b|\bfomc\b|\brate (?:cut|hike)s?\b|\bpowell\b|\bbank of japan\b|\becb\b|\binflation\b|\bcpi\b|央行|加息|降息"),
    (EventCategory.SOVEREIGN_DEBT, r"\bdebt ceiling\b|\btreasury auction\b|债务上限"),
    (EventCategory.PHYSICAL_DISRUPTION, r"\bexplosion\b|\bplant fire\b|\bfactory fire\b|爆炸|火灾|停产"),
    (EventCategory.COMMODITY_SQUEEZE, r"\bopec\b|\bstrategic petroleum reserve\b|\bbackwardation\b|战略石油储备"),
)

# 标题中提到的公司（整词匹配）
_COMPANY_MENTIONS: Tuple[Tuple[str, str], ...] = (
    (r"\bnvidia\b|\bnvda\b|英伟达", "英伟达 (NVDA)"),
    (r"\bapple\b|\baapl\b|苹果公司", "苹果 (AAPL)"),
    (r"\bmicrosoft\b|\bmsft\b|微软", "微软 (MSFT)"),
    (r"\balphabet\b|\bgoogle\b|\bgoogl\b|谷歌", "谷歌 (GOOGL)"),
    (r"\bamazon\b|\bamzn\b|亚马逊", "亚马逊 (AMZN)"),
    (r"\btsmc\b|台积电", "台积电 (TSM)"),
    (r"\bintel\b|\bintc\b|英特尔", "英特尔 (INTC)"),
    (r"\bamd\b|超微半导体", "超微半导体 (AMD)"),
    (r"\btesla\b|\btsla\b|特斯拉", "特斯拉 (TSLA)"),
    (r"\bmeta platforms\b|\bmeta\b", "Meta (META)"),
)


def keyword_category(text: str) -> Optional[str]:
    """按关键词规则归类；未命中返回 None。"""
    for category, pattern in _KEYWORD_RULES:
        if re.search(pattern, text, re.IGNORECASE):
            return category.value
    return None


def mentioned_companies(text: str) -> List[str]:
    """标题中明确提到的公司（中文名 + 代码）。"""
    return [name for pattern, name in _COMPANY_MENTIONS if re.search(pattern, text, re.IGNORECASE)]
