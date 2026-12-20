# -*- coding: utf-8 -*-
"""水源分析终端权威离线资产库与篮子定义 (Universe Definitions & Baskets).

层级归属: Layer 2 (finance_tools/governance_and_pipeline)
符合四层单向依赖架构规范，上层 reporting 与 scripts 均可合法引用。
"""

from typing import Any, Dict

# 权威离线资产库定义 (按行业与资产类别归类，涵盖买方精选核心池)
# 只登记代码、类别、市场与币种。名称统一查 config/company_names.json（company_names.display_name），
# 这里不登记；价格只来自实采行情，也不登记。
# 2026-12-06 删除原写死的参考价与前收价——补数脚本演练模式曾把它们当行情写进正式目录（2026-11-21/22 三批）。
REPLENISHMENT_UNIVERSE: Dict[str, Dict[str, Any]] = {
    # --- 1. 全球核心指数与主题 ETF (Core & Thematic ETFs) ---
    "SPY": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "QQQ": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "DIA": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "IWM": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "SMH": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "XLK": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "XLE": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "XBI": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "SCHD": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "VIG": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "TLT": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "IEF": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "HYG": {"category": "core_etfs", "market": "US", "currency": "USD"},
    "1306": {"category": "core_etfs", "market": "JP", "currency": "JPY"},

    # --- 2. 黄金与特级贵金属大宗商品 (Gold & Precious Metals) ---
    "GLD": {"category": "gold_metals", "market": "US", "currency": "USD"},
    "IAU": {"category": "gold_metals", "market": "US", "currency": "USD"},
    "SLV": {"category": "gold_metals", "market": "US", "currency": "USD"},
    "NEM": {"category": "gold_metals", "market": "US", "currency": "USD"},
    # 巴里克 2025 年起改用代码 B；代码 GOLD 现属贵金属贸易商 Gold.com，不再列入金矿核心名单
    "B": {"category": "gold_metals", "market": "US", "currency": "USD"},
    "AEM": {"category": "gold_metals", "market": "US", "currency": "USD"},
    "WPM": {"category": "gold_metals", "market": "US", "currency": "USD"},
    "GDX": {"category": "gold_metals", "market": "US", "currency": "USD"},

    # --- 3. 科技与 AI 产业链上下游核心标的 (Tech & AI Compute) ---
    "NVDA": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "AMD": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "TSM": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "AVGO": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "MSFT": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "GOOGL": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "META": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "AAPL": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "AMZN": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "TSLA": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "STX": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "PLTR": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "IREN": {"category": "tech_ai", "market": "US", "currency": "USD"},
    "8035": {"category": "tech_ai", "market": "JP", "currency": "JPY"},
    "6857": {"category": "tech_ai", "market": "JP", "currency": "JPY"},
    "9984": {"category": "tech_ai", "market": "JP", "currency": "JPY"},

    # --- 4. 高价值高成长潜力新星 (High-Value Growth Stars) ---
    "ARM": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "VRT": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "CRWD": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "NET": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "DDOG": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "MSTR": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "ASTS": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "JOBY": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "RKLB": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "MELI": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "IONQ": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "RDDT": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "CAVA": {"category": "growth_stars", "market": "US", "currency": "USD"},
    "DUOL": {"category": "growth_stars", "market": "US", "currency": "USD"},

    # --- 5. 买方防御与高质量现金流蓝筹 (Defensive Blue Chips) ---
    "LLY": {"category": "defensive_bluechips", "market": "US", "currency": "USD"},
    "RXRX": {"category": "defensive_bluechips", "market": "US", "currency": "USD"},
    "INTU": {"category": "defensive_bluechips", "market": "US", "currency": "USD"},
    "7203": {"category": "defensive_bluechips", "market": "JP", "currency": "JPY"},
    "6501": {"category": "defensive_bluechips", "market": "JP", "currency": "JPY"},
    "7974": {"category": "defensive_bluechips", "market": "JP", "currency": "JPY"},

    # --- 6. 宏观流动性与波动率指标 (Macro Sentiment) ---
    "^VIX": {"category": "macro_sentiment", "market": "US", "currency": "USD"},
    "^N225": {"category": "macro_sentiment", "market": "JP", "currency": "JPY"},
    "DXY": {"category": "macro_sentiment", "market": "US", "currency": "USD"},
    "USDJPY": {"category": "macro_sentiment", "market": "JP", "currency": "JPY"},
    # 境外公司财报换算用汇率（config/adr_ratio_registry.json 登记的币种）
    "USDCAD": {"category": "macro_sentiment", "market": "US", "currency": "CAD"},
    "EURUSD": {"category": "macro_sentiment", "market": "US", "currency": "USD"},
    "USDCHF": {"category": "macro_sentiment", "market": "US", "currency": "CHF"},
    "^TNX": {"category": "macro_sentiment", "market": "US", "currency": "USD"},
}

# 资产篮子定义与别名映射
BASKET_DEFINITIONS: Dict[str, Dict[str, Any]] = {
    "core_etfs": {
        "title": "核心指数与主题 ETF",
        "description": "宽基指数、半导体、能源、生物科技、红利与美债 ETF",
        "category_key": "core_etfs",
    },
    "gold_metals": {
        "title": "黄金与贵金属",
        "description": "黄金与白银信托、金矿公司与贵金属流转协议公司",
        "category_key": "gold_metals",
    },
    "tech_ai": {
        "title": "科技与 AI 产业链",
        "description": "英伟达、台积电、博通、微软、谷歌、东京电子、爱德万测试等",
        "category_key": "tech_ai",
    },
    "growth_stars": {
        "title": "成长股",
        "description": "ARM、维谛技术、CrowdStrike、Cloudflare、Palantir 及航天、AI 应用公司",
        "category_key": "growth_stars",
    },
    "defensive_bluechips": {
        "title": "防御型蓝筹",
        "description": "礼来、丰田汽车、日立制作所、任天堂等",
        "category_key": "defensive_bluechips",
    },
    "macro_sentiment": {
        "title": "宏观与波动率指标",
        "description": "VIX、日经波动率、美元指数、美元兑日元、10 年期美债收益率",
        "category_key": "macro_sentiment",
    },
    "all_priority": {
        "title": "全部重点标的",
        "description": "以上六个篮子的全部标的",
        "category_key": "all",
    },
}
