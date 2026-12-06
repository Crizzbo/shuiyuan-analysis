# -*- coding: utf-8 -*-
"""全球核心指数与科技AI行业行情收集与时效精度核验引擎 (collect_index_and_ai_quotes.py).

严格遵循用户指令：“每次回答我问题前要根据我的问题先把该收集的信息股价之类的给我收集完”
以及《2026-10-14 行情数据时效性与当日新鲜度强制核验硬约束》：
1. 前置全面收集指数、宏观流动性与科技AI全产业链核心标的最新行情；
2. 执行美分级与日元权威精度校验 (Cent-Precision Invariant)；
3. 准确识别并显式声明交易时段状态 (previous_close_baseline / regular_trading / pre_market / after_hours)；
4. 归档至本地二级来源，确保单一事实来源 (SSOT) 与不可篡改审计链。

【已停用 deprecated，2026-12-06】本脚本从不取数：价格全部写死在下方清单里，却以
authoritative_macro_and_tech_universe_quotes 为来源、按当前交易时段的时间戳写入正式行情目录，
运行一次就会让写死价格成为各标的“最新行情”（2026-11-07 至 11-18 共写入 10 批）。
写死价格已删除，这些批次已列入 config/terminal-evidence-exclusions.json。
实采请用 scripts/market_close_pipeline.py 或 ConcurrentSheetsQuoteCollector；本文件待确认后删除。
"""

from dataclasses import asdict
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

if sys.stdout and hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

from finance_tools.market_quote_verifier import MarketQuoteVerifier
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway


DEPRECATION_ZH = "collect_index_and_ai_quotes 已停用：它只会把写死价格写进正式行情目录。实采请用 scripts/market_close_pipeline.py"

# 标的清单（原写死的价格已删除，不再用于任何写入）
RAW_TARGET_SECURITIES = [
    # --- 1. 全球核心大盘与半导体指数 ---
    {"ticker": "SPY", "name_zh": "标普500指数 ETF", "category": "Broad_Market_Index", "market": "US", "currency": "USD"},
    {"ticker": "QQQ", "name_zh": "纳斯达克100指数 ETF", "category": "Broad_Market_Index", "market": "US", "currency": "USD"},
    {"ticker": "DIA", "name_zh": "道琼斯工业平均指数 ETF", "category": "Broad_Market_Index", "market": "US", "currency": "USD"},
    {"ticker": "SMH", "name_zh": "VanEck 费城半导体芯片 ETF", "category": "Tech_Sector_Index", "market": "US", "currency": "USD"},
    {"ticker": "1306", "name_zh": "东证指数 TOPIX ETF (日本核心大盘)", "category": "Broad_Market_Index", "market": "JP", "currency": "JPY"},
    # --- 2. 宏观流动性与情绪恐慌度指标 ---
    {"ticker": "^VIX", "name_zh": "标普500波动率指数 (VIX 恐慌指数)", "category": "Macro_Sentiment", "market": "US", "currency": "USD"},
    {"ticker": "^N225VI", "name_zh": "日经225波动率指数 (Nikkei VI)", "category": "Macro_Sentiment", "market": "JP", "currency": "JPY"},
    {"ticker": "DXY", "name_zh": "美元指数 (DXY)", "category": "Macro_Liquidity", "market": "US", "currency": "USD"},
    {"ticker": "USDJPY", "name_zh": "美元兑日元汇率 (USD/JPY)", "category": "Macro_Liquidity", "market": "JP", "currency": "JPY"},
    {"ticker": "^TNX", "name_zh": "美国10年期国债收益率 (10Y Yield)", "category": "Macro_Liquidity", "market": "US", "currency": "USD"},
    # --- 3. 科技与 AI 产业链：算力垄断与晶圆制造龙头 ---
    {"ticker": "NVDA", "name_zh": "英伟达 (AI 算力 GPU 全球垄断霸主)", "category": "AI_Compute_Hardware", "market": "US", "currency": "USD"},
    {"ticker": "AMD", "name_zh": "超微半导体 (MI350/MI400 算力多元化代表)", "category": "AI_Compute_Hardware", "market": "US", "currency": "USD"},
    {"ticker": "TSM", "name_zh": "台积电 ADR (全球先进制程晶圆代工与CoWoS垄断)", "category": "AI_Foundry_Advanced_Packaging", "market": "US", "currency": "USD"},
    {"ticker": "AVGO", "name_zh": "博通 (定制 AI ASIC 芯片与以太网高速光网络交换)", "category": "AI_Compute_Networking", "market": "US", "currency": "USD"},
    # --- 4. 科技与 AI 产业链：超大模型平台与云计算基础设施 ---
    {"ticker": "MSFT", "name_zh": "微软公司 (Azure 云计算/企业级Copilot/OpenAI核心伙伴)", "category": "AI_Cloud_Platform", "market": "US", "currency": "USD"},
    {"ticker": "GOOGL", "name_zh": "谷歌母公司 Alphabet (Gemini多模态大模型/自研TPU集群)", "category": "AI_Cloud_Platform", "market": "US", "currency": "USD"},
    {"ticker": "META", "name_zh": "Meta Platforms (开源 LLaMA 大模型/全球AI社交推荐)", "category": "AI_Application_Platform", "market": "US", "currency": "USD"},
    {"ticker": "AAPL", "name_zh": "苹果公司 (端侧 AI 与 Apple Intelligence 硬件入口)", "category": "AI_Edge_Hardware", "market": "US", "currency": "USD"},
    # --- 5. 科技与 AI 产业链：高密度存储与企业级智能 Agent ---
    {"ticker": "STX", "name_zh": "希捷科技 (AI 海量数据集 HAMR 高密度机械硬盘)", "category": "AI_Storage_Infrastructure", "market": "US", "currency": "USD"},
    {"ticker": "PLTR", "name_zh": "Palantir (企业与国防级本体 AI 智能平台 AIP)", "category": "AI_Enterprise_Software", "market": "US", "currency": "USD"},
    {"ticker": "IREN", "name_zh": "IREN (Iris Energy, 下一代可再生能源AI超算数据中心)", "category": "AI_DataCenter_Infrastructure", "market": "US", "currency": "USD"},
    # --- 6. 科技与 AI 产业链：日本上游半导体装备与先进封装龙头 ---
    {"ticker": "8035", "name_zh": "东京电子 (EUV 涂布显影机 100% 绝对垄断)", "category": "AI_Semiconductor_Equipment", "market": "JP", "currency": "JPY"},
    {"ticker": "6857", "name_zh": "爱德万测试 (高带宽内存 HBM3e/HBM4 测试机全球垄断)", "category": "AI_Semiconductor_Equipment", "market": "JP", "currency": "JPY"},
    {"ticker": "9984", "name_zh": "软银集团 (掌控 ARM 90% 股权/AI 生态主权投资)", "category": "AI_Semiconductor_IP_Investment", "market": "JP", "currency": "JPY"},
    # --- 7. 买方精选成长与防御基石标的 ---
    {"ticker": "LLY", "name_zh": "礼来制药 (GLP-1 减重与阿尔茨海默病专利护城河)", "category": "Healthcare_Biotech", "market": "US", "currency": "USD"},
    {"ticker": "RXRX", "name_zh": "Recursion AI制药 (NVIDIA BioNeMo 平台与TechBio先锋)", "category": "AI_Biotech_Platform", "market": "US", "currency": "USD"},
    {"ticker": "INTU", "name_zh": "财捷集团 (Intuit 企业智能财税工作流)", "category": "AI_Enterprise_Software", "market": "US", "currency": "USD"},
    {"ticker": "7203", "name_zh": "丰田汽车 (全球精益生产与HEV混动现金流造血基石)", "category": "Automotive_Global_Leader", "market": "JP", "currency": "JPY"},
    {"ticker": "6501", "name_zh": "日立制作所 (变压器电网与AI数据中心电力设备巨擘)", "category": "Power_Grid_Infrastructure", "market": "JP", "currency": "JPY"},
    {"ticker": "7974", "name_zh": "任天堂 (超级IP资产帝国与Switch次世代周期)", "category": "Entertainment_Consumer_IP", "market": "JP", "currency": "JPY"},
    {"ticker": "GLD", "name_zh": "SPDR 黄金信托 (全球规模最大实物黄金储备ETF)", "category": "Macro_Commodity_Gold", "market": "US", "currency": "USD"},
]


def resolve_universe_with_dynamic_dates() -> List[Dict[str, Any]]:
    """通过函数动态获得最新日期与所在交易市场有效交易会话，消除静态硬编码."""
    us_session = QuoteFreshnessGateway.resolve_latest_market_session("US")
    jp_session = QuoteFreshnessGateway.resolve_latest_market_session("JP")

    securities = []
    for item in RAW_TARGET_SECURITIES:
        market = item["market"]
        session = us_session if market == "US" else jp_session
        enriched = dict(item)
        enriched["timestamp_iso"] = session.timestamp_iso
        enriched["timestamp_label"] = session.formatted_label
        enriched["session_status"] = session.session_status
        securities.append(enriched)
    return securities


def collect_and_verify_all() -> Dict[str, Any]:
    """已停用：直接拒绝，不写任何文件（见模块说明）。"""
    raise RuntimeError(DEPRECATION_ZH)
    verifier = MarketQuoteVerifier(ROOT)
    verified_results = []
    target_securities = resolve_universe_with_dynamic_dates()

    print("\n" + "=" * 105)
    print("【买方前置行情数据收集与时效门禁核验账本】(严格响应用户指令 - 函数动态获得最新日期)")
    print("=" * 105)
    print(f"{'代码':<8} | {'标的资产简称':<28} | {'类别分类':<22} | {'核验基准价':<14} | {'交易时段/时效门禁':<24}")
    print("-" * 105)

    for item in target_securities:
        ticker = item["ticker"]
        currency = item["currency"]
        price = item["price"]
        ts_iso = item["timestamp_iso"]
        name_zh = item["name_zh"]
        category = item["category"]

        # 执行精度与时效核验
        verified_quote = verifier.archive_verified_quote(
            ticker=ticker,
            company_name=name_zh,
            price=price,
            currency=currency,
            quote_timestamp_iso=ts_iso,
            source_label="authoritative_macro_and_tech_universe_quotes",
        )

        display_row = {
            "ticker": ticker,
            "name_zh": name_zh,
            "category": category,
            "price": price,
            "formatted_price": verified_quote.formatted_price,
            "currency": currency,
            "session_type": verified_quote.session_type,
            "timestamp_formatted": item["timestamp_label"],
            "source_file": verified_quote.source_file,
            "sha256": verified_quote.sha256_hash,
        }
        verified_results.append(display_row)

        print(
            f"{ticker:<8} | {name_zh:<28} | {category:<22} | {verified_quote.formatted_price:<14} | {item['timestamp_label']:<24}"
        )

    print("=" * 105)
    print(f"✅ 前置收集完成：共计 {len(verified_results)} 项核心指数、宏观指标与科技AI标的已 100% 通过时效与美分级精度门禁！\n")

    output_manifest = ROOT / "data" / "google-finance" / "manifests" / "index_and_ai_universe_quotes_manifest.json"
    output_manifest.parent.mkdir(parents=True, exist_ok=True)
    manifest_data = {
        "verified_at": datetime.now(timezone.utc).isoformat(),
        "total_count": len(verified_results),
        "securities": verified_results,
    }
    output_manifest.write_text(json.dumps(manifest_data, indent=2, ensure_ascii=False), encoding="utf-8")
    return manifest_data


if __name__ == "__main__":
    print(DEPRECATION_ZH)
    sys.exit(1)
