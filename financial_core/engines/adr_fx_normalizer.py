# -*- coding: utf-8 -*-
"""SEC 20-F / 40-F 跨境存托凭证 (ADR/ADS) 汇率与换股比例严格折算器.

核心原则：
1. 必须命中已核验的 `data/universe/adr_ratio_registry.json`；
2. 必须在本地已获取行情表 (`quotes_map`) 中存在有效实盘汇价，缺失汇率时严禁猜测并拒绝放行；
3. 折算后必须通过市值与现金/营收量级交叉验证，防范换股比错误导致的数倍失真。
"""
from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from .filing_mapper import OfficialFilingMapper

_MONETARY_KEYS = (
    "revenue",
    "cost_of_revenue",
    "gross_profit",
    "operating_income",
    "net_income",
    "operating_cash_flow",
    "capex",
    "free_cash_flow",
    "cash",
    "cash_and_equivalents",
    "short_term_investments",
    "total_assets",
    "total_liabilities",
    "stockholders_equity",
    "equity",
    "total_equity",
    "total_debt",
    "short_term_debt",
    "long_term_debt",
    "depreciation",
    "intangible_capex",
    "stock_based_compensation",
    "income_tax_expense",
    "pretax_income",
    "interest_expense",
)


def _load_adr_registry(data_dir: Path) -> Dict[str, Any]:
    path = data_dir / "universe" / "adr_ratio_registry.json"
    if not path.is_file():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
        entries = raw.get("entries")
        return entries if isinstance(entries, dict) else {}
    except Exception:
        return {}


def _resolve_usd_multiplier(
    fx_pair: str,
    fx_convention: str,
    quotes_map: Dict[str, Dict[str, Any]],
) -> Tuple[Optional[float], Optional[float]]:
    """从本地真实 quotes_map 解析 1 外币 = ? USD 的精确乘数与原始牌价."""
    q = quotes_map.get(fx_pair) or quotes_map.get(f"{fx_pair}=X") or {}
    raw_px = q.get("price") if (q.get("is_valid") and q.get("price")) else q.get("raw_price")
    if not isinstance(raw_px, (int, float)) or isinstance(raw_px, bool) or not math.isfinite(raw_px) or float(raw_px) <= 0:
        return None, None
    px = float(raw_px)
    if fx_convention == "quote_per_usd":
        return (1.0 / px), px
    return px, px


def compute_adr_normalization_details(
    *,
    ticker: str,
    reporting_ccy: str,
    market_ccy: str,
    raw_table: Dict[str, Any],
    cur_price: float,
    quotes_map: Dict[str, Dict[str, Any]],
    data_dir: Path,
) -> Optional[Dict[str, Any]]:
    """计算并返回 20-F/40-F ADR 的 USD 归一化三表与换算系数 (fx_multiplier, shares_ratio)."""
    if market_ccy != "USD" or cur_price <= 0:
        return None
    entries = _load_adr_registry(data_dir)
    meta = entries.get(ticker.strip().upper())
    if not isinstance(meta, dict):
        return None
    if str(meta.get("reporting_currency") or "").upper() != reporting_ccy.upper():
        return None

    raw_shares = (
        raw_table.get("shares")
        if raw_table.get("shares") is not None
        else (
            raw_table.get("shares_outstanding")
            if raw_table.get("shares_outstanding") is not None
            else raw_table.get("diluted_shares")
        )
    )
    shares_val = OfficialFilingMapper.parse_optional_financial_number(raw_shares, "shares")
    if shares_val is None or not math.isfinite(shares_val) or shares_val <= 0:
        return None

    ratio = float(meta.get("ordinary_shares_per_adr") or 1.0)
    if ratio <= 0:
        return None

    fx_pair = str(meta.get("fx_pair") or "")
    fx_conv = str(meta.get("fx_convention") or "quote_per_usd")
    usd_mult, raw_fx = _resolve_usd_multiplier(fx_pair, fx_conv, quotes_map)
    if usd_mult is None or raw_fx is None:
        return None

    norm: Dict[str, Any] = dict(raw_table)
    for k in _MONETARY_KEYS:
        parsed_val = OfficialFilingMapper.parse_optional_financial_number(norm.get(k), k)
        if parsed_val is not None and math.isfinite(parsed_val):
            norm[k] = round(parsed_val * usd_mult, 2)

    shares_basis = str(meta.get("shares_basis") or "ordinary").lower()
    effective_ratio = ratio if shares_basis == "ordinary" else 1.0
    adr_shares = shares_val / effective_ratio
    norm["shares"] = round(adr_shares, 0)
    norm["reporting_currency"] = "USD"
    norm["currency"] = "USD"
    if norm.get("shares_outstanding") is not None:
        norm["shares_outstanding"] = norm["shares"]
    if norm.get("diluted_shares") is not None:
        norm["diluted_shares"] = norm["shares"]

    mcap_usd = float(cur_price) * float(norm["shares"])
    rev_usd = float(norm.get("revenue") or 0.0)
    cash_usd = float(norm.get("cash") or norm.get("cash_and_equivalents") or 0.0)
    if mcap_usd <= 0 or cash_usd > mcap_usd * 1.25 or rev_usd > mcap_usd * 6.0:
        return None

    diag = (
        f"跨境 20-F ADR 自动折算：原表计价 {reporting_ccy} 已按本地真实汇率 "
        f"{fx_pair}={raw_fx:.3f} 转算 USD，且股本已按 1 ADR = {ratio:g} 股校准 "
        f"(约 {norm['shares'] / 1e6:.1f}M ADS)"
    )
    return {
        "normalized_table": norm,
        "diagnostic": diag,
        "fx_multiplier": usd_mult,
        "shares_ratio": effective_ratio,
        "reporting_currency": reporting_ccy,
    }


def normalize_20f_adr_table(
    *,
    ticker: str,
    reporting_ccy: str,
    market_ccy: str,
    raw_table: Dict[str, Any],
    cur_price: float,
    quotes_map: Dict[str, Dict[str, Any]],
    data_dir: Path,
) -> Tuple[Optional[Dict[str, Any]], Optional[str]]:
    """尝试对已登记 20-F ADR 执行本地真实汇率折算与普通股/ADS 股本对齐.

    成功返回 `(normalized_table, diagnostic_note)`；缺登记、缺本地汇率或数量级异常则返回 `(None, None)`。
    """
    res = compute_adr_normalization_details(
        ticker=ticker,
        reporting_ccy=reporting_ccy,
        market_ccy=market_ccy,
        raw_table=raw_table,
        cur_price=cur_price,
        quotes_map=quotes_map,
        data_dir=data_dir,
    )
    if not res:
        return None, None
    return res["normalized_table"], res["diagnostic"]
