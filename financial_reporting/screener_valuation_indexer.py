# -*- coding: utf-8 -*-
"""高胜率全市场选股器 SSOT 估值与基本面缓存索引引擎.

每条记录带估值规则版本（假设参数版本 + 历史规律表版本）、估值时间与财报是否官方来源：
- 读取时规则版本与当前不一致的记录不出数（fair_value / margin_of_safety_pct 置空，状态 STALE_RULES），
  避免列表页沿用旧规则算出的估值；
- 研判档位另带档位规则版本（AIEngineAdapter.VERDICT_RULES_VERSION），版本不一致时只隐去档位与口径，估值照常；
- 收盘后流水线按市场重算该市场全部已收录记录（build_screener_valuation_index(..., market=...)）。
"""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
from pathlib import Path
import threading
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.base_rate_paths import base_rates_version
from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
from financial_core.engines.valuation_params import is_official_filing, load_valuation_params
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_reporting.ai_research_agent import AIEngineAdapter
from financial_reporting.data_collection_gateway import load_sec_history_and_quarter

def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

INDEX_REL_PATH = Path("pipeline_state") / "screener_valuation_index.json"
_INDEX_CACHE_LOCK = threading.Lock()
_MEM_CACHE: Dict[str, Any] = {"mtime": -1.0, "path": "", "records": {}}


STALE_RULES_STATUS = "STALE_RULES"  # 按旧估值规则算出、等待重算的记录


def _index_path(data_dir: Path) -> Path:
    return data_dir / INDEX_REL_PATH


def current_rule_stamp() -> Dict[str, str]:
    """当前估值规则版本：假设参数版本与历史规律表版本。"""
    return {"valuation_params_version": load_valuation_params()["version"], "base_rates_version": base_rates_version()}


def is_current_rule(rec: Dict[str, Any], stamp: Optional[Dict[str, str]] = None) -> bool:
    """记录是否按当前估值规则算出；没用历史规律表的估值（base_rates_version 为空）只比对假设参数版本。"""
    stamp = stamp or current_rule_stamp()
    return (rec.get("valuation_params_version") == stamp["valuation_params_version"]
            and rec.get("base_rates_version") in (None, stamp["base_rates_version"]))


def _hide_stale(rec: Dict[str, Any], stamp: Dict[str, str]) -> Dict[str, Any]:
    if rec.get("verdict_rules_version") != AIEngineAdapter.VERDICT_RULES_VERSION:
        # 旧档位规则算出的档位（如人工档案回放写死的“买入”）不展示，等重算
        rec = {**rec, "fundamental_rating": None, "fundamental_stance": None}
    if is_current_rule(rec, stamp):
        return rec
    return {**rec, "fair_value": None, "margin_of_safety_pct": None, "valuation_status": STALE_RULES_STATUS}


def _read_records(path: Path) -> Dict[str, Dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    recs = payload.get("records") if isinstance(payload, dict) else None
    return recs if isinstance(recs, dict) else {}


def load_screener_valuation_index(data_dir: Path) -> Dict[str, Dict[str, Any]]:
    """毫秒级加载已缓存的估值与 ROIC/行业索引（按文件 mtime 自动感知热更新）；旧规则记录不出数."""
    path = _index_path(data_dir)
    if not path.is_file():
        return {}
    try:
        st_mtime = path.stat().st_mtime
    except OSError:
        return {}
    path_str = str(path)
    with _INDEX_CACHE_LOCK:
        if _MEM_CACHE["path"] == path_str and _MEM_CACHE["mtime"] == st_mtime:
            return _MEM_CACHE["records"]
    try:
        stamp = current_rule_stamp()
        recs = {tk: _hide_stale(rec, stamp) for tk, rec in _read_records(path).items()}
    except (OSError, ValueError):
        return {}
    with _INDEX_CACHE_LOCK:
        _MEM_CACHE.update({"path": path_str, "mtime": st_mtime, "records": recs})
    return recs


def _extract_index_record(
    svc: Any,
    item: Dict[str, Any],
    *,
    quotes_map: Optional[Dict[str, Any]] = None,
    as_of_iso: Optional[str] = None,
) -> Tuple[str, Dict[str, Any]]:
    """复用意图与真实估值 Mixin（SSOT）生成单只标的轻量索引记录，杜绝口径分叉."""
    tk = str(item.get("ticker") or "").strip().upper()
    mkt = str(item.get("market") or "US").upper()
    cname = str(item.get("company_name") or tk)
    sic_info = IndustryTaxonomyBridge.get_sec_sic_info(tk) or {}
    ind_rec = IndustryTaxonomyBridge().resolve_industry_from_ticker_or_sector(tk, "")

    q_pulse: Optional[Dict[str, Any]] = None
    if mkt == "US":
        _, q_pulse = load_sec_history_and_quarter(svc.data_dir, tk, max_years=2)
    q_frame = (q_pulse or {}).get("frame")
    q_yoy = (q_pulse or {}).get("revenue_yoy_pct")
    q_op_m = (q_pulse or {}).get("operating_margin_pct")

    status_code, val_resp = svc.auto_calculate_company_valuation(
        tk,
        quotes_map=quotes_map,
        as_of_iso=as_of_iso,
    )
    if status_code == 200 and val_resp.get("ok"):
        vd = val_resp["data"]
        cor = vd.get("valuation_corridor") or {}
        mults = vd.get("valuation_multiples") or {}
        uf = vd.get("underlying_facts") or {}
        ratios = vd.get("profitability_ratios") or {}
        ai_facts = {
            "revenue": uf.get("revenue"),
            "operating_income": uf.get("operating_income"),
            "net_income": uf.get("net_income"),
            "free_cash_flow": uf.get("free_cash_flow"),
            "cash": uf.get("cash"),
            "total_debt": uf.get("total_debt"),
            "gross_margin_pct": ratios.get("gross_margin_pct"),
            "roe_pct": ratios.get("roe_pct"),
            "fcf_conversion_pct": ratios.get("fcf_conversion_pct"),
            "revenue_cagr_3y": uf.get("revenue_cagr_3y"),
            "source_filing": uf.get("source_filing"),
            "filing_verified": is_official_filing(uf.get("filing_provenance")),
            "period": uf.get("period_end"),
            "currency": vd.get("currency"),
            "debt_strain": uf.get("debt_strain"),
        }
        ai = AIEngineAdapter.get_analysis(
            ticker=tk,
            market=mkt,
            company_name=cname,
            industry_name=vd.get("industry_name_zh") or ind_rec.industry_name_zh,
            audited_facts=ai_facts,
            live_mode=False,
            industry_id=vd.get("industry_id") or ind_rec.industry_id,
        )
        fair_val = (cor.get("base_fair_value") or {}).get("value_per_share")
        mos = cor.get("margin_of_safety_pct")
        v_mode = vd.get("valuation_mode") or (
            "RESIDUAL_INCOME" if "RESIDUAL" in str(vd.get("valuation_model") or "").upper() else "DCF"
        )
        return tk, {
            "valuation_status": "OK",
            "valuation_params_version": vd.get("valuation_params_version"),
            "base_rates_version": (vd.get("capital_cost_wacc") or {}).get("base_rates_version"),
            "valued_at": _utc_now_iso(),
            "quote_as_of": as_of_iso,
            "filing_verified": is_official_filing(uf.get("filing_provenance")),
            "period_end": uf.get("period_end"),
            "valuation_mode": v_mode,
            "industry_id": vd.get("industry_id") or ind_rec.industry_id,
            "industry_name_zh": vd.get("industry_name_zh") or ind_rec.industry_name_zh,
            "sec_sic": sic_info.get("sic"),
            "fair_value": round(float(fair_val), 2) if isinstance(fair_val, (int, float)) and math.isfinite(fair_val) else None,
            "margin_of_safety_pct": round(float(mos), 1) if isinstance(mos, (int, float)) and math.isfinite(mos) else None,
            "valuation_model": vd.get("valuation_model"),
            "debt_strain": uf.get("debt_strain"),
            "ev_to_ebit": mults.get("ev_to_ebit"),
            "ev_to_sales": mults.get("ev_to_sales"),
            "ev_to_fcf": mults.get("ev_to_fcf"),
            "p_to_e": mults.get("p_to_e"),
            "p_to_b": mults.get("p_to_b"),
            "p_to_sales": mults.get("p_to_sales"),
            "p_to_fcf": mults.get("p_to_fcf"),
            "fcf_yield_pct": mults.get("fcf_yield_pct"),
            "roic_pct": mults.get("roic_pct"),
            "roic_minus_wacc_pct": mults.get("roic_minus_wacc_pct"),
            "nopat_to_assets_pct": mults.get("nopat_to_assets_pct"),
            "roic_distorted_by_buyback": bool(mults.get("roic_distorted_by_buyback")),
            "sbc_adjusted": bool(mults.get("sbc_adjusted")),
            "gross_margin_pct": ratios.get("gross_margin_pct"),
            "operating_margin_pct": ratios.get("operating_margin_pct"),
            "latest_quarter_frame": q_frame,
            "latest_quarter_yoy_pct": q_yoy,
            "latest_quarter_op_margin_pct": q_op_m,
            "fundamental_rating": ai.get("rating"),
            "fundamental_stance": ai.get("stance"),
            "verdict_rules_version": AIEngineAdapter.VERDICT_RULES_VERSION,
        }

    err_code = (val_resp.get("error") or {}).get("code") or "UNAVAILABLE"
    is_non_corp_err = err_code == "VALUATION_NOT_APPLICABLE_NON_CORPORATE"
    return tk, {
        "valuation_status": err_code,
        **current_rule_stamp(),
        "base_rates_version": None,
        "valued_at": _utc_now_iso(),
        "valuation_mode": None,
        "industry_id": ind_rec.industry_id,
        "industry_name_zh": ind_rec.industry_name_zh,
        "sec_sic": sic_info.get("sic"),
        "fair_value": None,
        "margin_of_safety_pct": None,
        "valuation_model": None,
        "debt_strain": None,
        "ev_to_ebit": None,
        "ev_to_sales": None,
        "ev_to_fcf": None,
        "p_to_e": None,
        "p_to_b": None,
        "p_to_sales": None,
        "p_to_fcf": None,
        "fcf_yield_pct": None,
        "roic_pct": None,
        "roic_minus_wacc_pct": None,
        "nopat_to_assets_pct": None,
        "roic_distorted_by_buyback": False,
        "sbc_adjusted": False,
        "gross_margin_pct": None,
        "operating_margin_pct": None,
        "latest_quarter_frame": None if is_non_corp_err else q_frame,
        "latest_quarter_yoy_pct": None if is_non_corp_err else q_yoy,
        "latest_quarter_op_margin_pct": None if is_non_corp_err else q_op_m,
        "fundamental_rating": None,
        "fundamental_stance": (val_resp.get("error") or {}).get("message"),
        "verdict_rules_version": AIEngineAdapter.VERDICT_RULES_VERSION,
    }


def build_screener_valuation_index(
    svc: Any,
    target_tickers: Optional[List[str]] = None,
    market: Optional[str] = None,
) -> Dict[str, Any]:
    """为全市场 SEPA 第二阶段与核心资产构建 SSOT 基本面估值与 ROIC 共振缓存索引.

    target_tickers：只重算指定代码；market：重算该市场全部已收录记录与当日新进买点的公司（收盘后流水线用）；
    都不给：只补当日新进买点的公司。
    """
    all_items = svc._get_full_universe_index() or []
    t_set = {t.strip().upper() for t in target_tickers if t and t.strip()} if target_tickers else None

    path = _index_path(svc.data_dir)
    existing = _read_records(path) if path.is_file() else {}
    targets: List[Dict[str, Any]] = []
    as_of = datetime.now(timezone.utc)
    session_days = {m: ExchangeCalendarEngine.resolve_target_trading_day(m, as_of).isoformat() for m in ("US", "JP")}
    for it in all_items:
        tk = str(it.get("ticker") or "").upper()
        mkt = it.get("market")
        if not tk:
            continue
        if t_set is not None:
            if tk in t_set and (it.get("has_sec_filing") or it.get("has_manual_dossier") or it.get("has_quote")):
                targets.append(it)
            continue
        is_pivot_fresh = (
            it.get("sepa_stage") == "PIVOT_READY"
            and (it.get("has_sec_filing") or it.get("has_manual_dossier")) and it.get("sepa_screening_run_id")
            and mkt in session_days and it.get("sepa_input_last_date") == session_days[mkt]
        )
        if is_pivot_fresh or (market is not None and mkt == market and tk in existing):
            if market is None or mkt == market:
                targets.append(it)

    quotes_map, as_of_iso = svc._read_latest_raw_quotes()
    updated = 0
    total_targets = len(targets)
    for it in targets:
        tk, rec = _extract_index_record(svc, it, quotes_map=quotes_map, as_of_iso=as_of_iso)
        existing[tk] = rec
        updated += 1
        if updated % 100 == 0 or updated == total_targets:
            print(f"[screener-index] processed {updated}/{total_targets}")

    out_path = _index_path(svc.data_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "version": "1.0.0",
        "updated_at": _utc_now_iso(),
        "count": len(existing),
        "updated_this_run": updated,
        "records": existing,
    }
    tmp = out_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    tmp.replace(out_path)
    load_screener_valuation_index(svc.data_dir)
    return {"status": "COMPLETED", "updated": updated, "total_indexed": len(existing), "updated_at": payload["updated_at"]}
