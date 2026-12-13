"""每日分析快照：收盘采集后为每只股票生成一次估值结果并落盘，页面只读快照。

为什么需要：过去页面每次打开都现场重算估值，结果随打开时间、行情刷新和代码改动而变，
无法回看“某天系统给出过什么结论”。快照把一次估值连同它所依据的行情出处、参数版本固定下来。

存放：data/snapshots/analysis/<交易日>/<代码>__<生成时间>.json，只追加、不覆盖；
同一交易日内容未变化时不重复写入。
有效性：快照所依据的交易日与当前最新行情的交易日一致时，页面直接展示快照；否则提示快照已过期。
"""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Dict, Optional
from zoneinfo import ZoneInfo

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from finance_tools.governance_and_pipeline.append_only_store import content_hash as _content_hash
from finance_tools.governance_and_pipeline.append_only_store import write_append_only
from financial_core.engines.valuation_params import is_official_filing, valuation_params_version

SCHEMA = "analysis_snapshot.v1"
MARKET_TZ = {"US": ZoneInfo("America/New_York"), "JP": ZoneInfo("Asia/Tokyo")}


def snapshot_root(data_dir: Path) -> Path:
    return Path(data_dir) / "snapshots" / "analysis"


def quote_trading_date(quote: Dict[str, Any], market: str) -> Optional[str]:
    """报价所属交易日（按交易所当地日期）。"""
    ts = str(quote.get("timestamp_iso") or "")
    if not ts:
        return None
    try:
        instant = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    if instant.tzinfo is None:
        instant = instant.replace(tzinfo=timezone.utc)
    return instant.astimezone(MARKET_TZ.get(market, timezone.utc)).date().isoformat()


EMPTY_PAGE_FACTS = {"industry_benchmark": None, "dossier_basis": None}
BENCHMARK_FIELDS = ("gross_margin_status", "actual_gross_margin_pct", "industry_gross_margin_range_pct",
                    "cost_of_revenue_basis", "dio_status", "actual_dio_days", "industry_dio_warning_days")


def company_page_summary(svc: Any, ticker: str) -> Dict[str, Any]:
    """读一次公司页（get_company_analysis），摘出日报要用的两类事实，页面与日报不会出现两套数字：
    - risk_probes：财务造假筛查（Beneish）与违约距离（KMV）结果，供红旗拦截；
    - industry_benchmark：与行业常态的毛利率、库存周转对比（含状态字段），供行业偏离提示；
    - dossier_basis：公司深度档案文字引用的最近财年早于最新已审计年报时，记两者财年（档案未过时为 None）。
    取不到时如实记 UNAVAILABLE / None，不阻断估值快照。
    """
    try:
        envelope = svc.get_company_analysis(ticker)
    except Exception as exc:  # 公司页失败不阻断估值快照
        return {"risk_probes": {"status": "UNAVAILABLE", "note": str(exc)[:200]}, **EMPTY_PAGE_FACTS}
    if not isinstance(envelope, dict):  # 快照落盘前在边界核对一次返回格式
        return {"risk_probes": {"status": "UNAVAILABLE", "note": "公司页返回格式异常"}, **EMPTY_PAGE_FACTS}
    data = envelope.get("data") or {}
    profile = data.get("industry_profile") or {}
    cmp = profile.get("company_vs_industry") or None
    benchmark = None if cmp is None else {
        "industry_id": profile.get("industry_id"),
        "industry_name_zh": profile.get("industry_name_zh"),
        **{k: cmp.get(k) for k in BENCHMARK_FIELDS},
    }
    notice = (data.get("ai_qualitative_analysis") or {}).get("basis_notice") or None
    dossier_basis = None if notice is None else {
        k: notice.get(k) for k in ("cited_fiscal_year", "latest_fiscal_year", "latest_period_end")}
    return {"risk_probes": _risk_probes(data.get("quantitative_probes") or {}), "industry_benchmark": benchmark,
            "dossier_basis": dossier_basis}


def _risk_probes(probes: Dict[str, Any]) -> Dict[str, Any]:
    forensics = probes.get("forensics_m_score_probe") or {}
    credit = probes.get("credit_kmv_probe") or {}
    return {
        "status": "RECORDED",
        "forensics": {k: forensics.get(k) for k in (
            "status", "m_score", "risk_rating", "is_manipulation_suspect", "flagged_dimensions")},
        "credit": {
            "status": credit.get("status"),
            "distance_to_default": credit.get("distance_to_default_DD"),
            "credit_health_status": credit.get("credit_health_status"),
            "is_black_swan_alert": credit.get("is_black_swan_alert"),
        },
    }


def build_snapshot(svc: Any, ticker: str) -> Dict[str, Any]:
    """用唯一估值实现（auto_calculate_company_valuation）为一只股票生成快照内容（不落盘）。"""
    clean = ticker.strip().upper()
    quotes_map, as_of_iso = svc._read_latest_raw_quotes()
    quote = quotes_map.get(clean) or {}
    market = quote.get("market") or QuoteFreshnessGateway.market_of_ticker(clean)
    code, envelope = svc.auto_calculate_company_valuation(clean, quotes_map=quotes_map, as_of_iso=as_of_iso)
    ok = code == 200 and envelope.get("ok")
    error = envelope.get("error") or {}
    page = company_page_summary(svc, clean) if ok else {"risk_probes": None, **EMPTY_PAGE_FACTS}
    snapshot = {
        "schema": SCHEMA,
        "ticker": clean,
        "market": market,
        "trading_date": quote_trading_date(quote, market),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "quote": {k: quote.get(k) for k in ("price", "timestamp_iso", "session_type", "data_status", "source_file")},
        "valuation_params_version": valuation_params_version(),
        "status": "VALUED" if ok else "BLOCKED",
        "valuation": envelope.get("data") if ok else None,
        "blocked_reason": None if ok else {"code": error.get("code"), "message": error.get("message")},
        "risk_probes": page["risk_probes"],
        "industry_benchmark": page["industry_benchmark"],
        "dossier_basis": page["dossier_basis"],
    }
    snapshot["content_sha256"] = _content_hash(snapshot)
    return snapshot


def write_snapshot(data_dir: Path, snapshot: Dict[str, Any]) -> Path:
    """只追加写入；同一交易日最新快照内容相同则不重复写，返回已有文件。"""
    if not snapshot.get("trading_date"):
        raise ValueError(f"{snapshot['ticker']} 缺少有效行情交易日，不生成快照")
    return write_append_only(snapshot_root(data_dir), snapshot["trading_date"], snapshot["ticker"], snapshot)


def read_latest_snapshot(data_dir: Path, ticker: str) -> Optional[Dict[str, Any]]:
    """读取该股票最近一个交易日的最新快照；没有则返回 None。"""
    root = snapshot_root(data_dir)
    if not root.is_dir():
        return None
    files = sorted(root.glob(f"*/{ticker.strip().upper()}__*.json"), key=lambda p: (p.parent.name, p.name))
    if not files:
        return None
    snapshot = json.loads(files[-1].read_text(encoding="utf-8"))
    snapshot["snapshot_file"] = files[-1].relative_to(Path(data_dir).parent).as_posix()
    return snapshot


def snapshot_for_display(data_dir: Path, ticker: str, current_quote: Dict[str, Any], market: str) -> Optional[Dict[str, Any]]:
    """页面用：最新快照，并标注它是否对应当前最新行情的交易日。"""
    snapshot = read_latest_snapshot(data_dir, ticker)
    if snapshot is None:
        return None
    current_day = quote_trading_date(current_quote, market)
    snapshot["is_current"] = bool(current_day) and snapshot.get("trading_date") == current_day
    facts = (snapshot.get("valuation") or {}).get("underlying_facts")
    if isinstance(facts, dict) and "filing_verified" not in facts:  # 加此字段之前生成的快照：按同一口径补算
        facts["filing_verified"] = is_official_filing(facts.get("filing_provenance"))
    return snapshot
