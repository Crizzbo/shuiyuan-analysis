"""估值模型分流：同一知识库行业里，按细分业务选用不同的估值处理（单一来源：valuation_params.model_routing）。

知识库行业决定公司页的行业、同行和行业常态；估值还要看细分业务：
炼油厂和管道公司同属“能源运输与加工”，但炼油利润随裂解价差大起大落，应按周期行业估值；
保险经纪没有承保资产负债表，按自由现金流估值，托管银行和券商的现金流混着客户资金，按账面净资产与回报估值；
工业气体和涂料靠长期合同和品牌定价，不按商品价格周期压低。

匹配依据依次为：排除名单、代码名单、标普 500 的 GICS 细分行业。model_routing.enabled 为 false 时
一律按行业默认处理（与 2026-12-14.17 之前相同）。
"""

from functools import lru_cache
import json
from pathlib import Path
from typing import Any, Dict, Optional

from .valuation_params import load_valuation_params

# 行业默认按账面净资产与回报（剩余收益）估值的行业
RESIDUAL_INCOME_INDUSTRIES = ("banks", "insurance")


@lru_cache(maxsize=1)
def _gics_sub_industries() -> Dict[str, str]:
    path = Path(__file__).resolve().parents[2] / "data" / "universe" / "sp500_universe.json"
    try:
        rows = json.loads(path.read_text(encoding="utf-8")).get("constituents", [])
    except (OSError, ValueError):
        return {}
    return {str(r.get("symbol") or "").strip().upper(): str(r.get("industry") or "").strip() for r in rows}


def gics_sub_industry(ticker: str) -> str:
    return _gics_sub_industries().get(ticker.strip().upper(), "")


def _matches(profile: Dict[str, Any], ticker: str, industry_id: str) -> bool:
    match = profile.get("match") or {}
    if ticker in (match.get("exclude_tickers") or []):
        return False
    if match.get("industries") and industry_id not in match["industries"]:
        return False
    if ticker in (match.get("tickers") or []):
        return True
    subs = match.get("gics_sub_industries")
    if subs:
        return gics_sub_industry(ticker) in subs
    # 只写了行业、没写代码和细分行业的规则：整个行业都适用
    return not match.get("tickers")


def resolve_valuation_profile(ticker: str, industry_id: str) -> Dict[str, Any]:
    """返回本公司的估值处理：是否按周期行业、是否按剩余收益，以及命中的细分规则（没命中为 None）."""
    params = load_valuation_params()
    clean = ticker.strip().upper()
    out: Dict[str, Any] = {
        "profile_id": None,
        "profile_name_zh": None,
        "cyclical": industry_id in params["cyclical"]["industries"],
        "residual_income": industry_id in RESIDUAL_INCOME_INDUSTRIES,
        # 按金融机构资产负债表处理（不要求披露负债明细、跳过非金融的自由现金流回退等）
        "financial_balance_sheet": industry_id in RESIDUAL_INCOME_INDUSTRIES,
        "residual_income_params": dict(params["residual_income"]),
        # 细分业务的永续增速上限、周期行业中性情景里当前现金流的权重；None 为按默认
        "terminal_growth": None,
        "current_weight_in_base": None,
    }
    routing = params.get("model_routing") or {}
    if not routing.get("enabled"):
        return out
    for profile in routing.get("profiles") or []:
        if not _matches(profile, clean, industry_id):
            continue
        out["profile_id"] = profile["id"]
        out["profile_name_zh"] = profile.get("name_zh")
        if "cyclical" in profile:
            out["cyclical"] = bool(profile["cyclical"])
        if "residual_income" in profile:
            out["residual_income"] = bool(profile["residual_income"])
        if "financial_balance_sheet" in profile:
            out["financial_balance_sheet"] = bool(profile["financial_balance_sheet"])
        out["residual_income_params"].update(profile.get("residual_income_params") or {})
        if profile.get("terminal_growth") is not None:
            out["terminal_growth"] = float(profile["terminal_growth"])
        if profile.get("current_weight_in_base") is not None:
            out["current_weight_in_base"] = float(profile["current_weight_in_base"])
        break
    return out


def is_cyclical_for_valuation(ticker: Optional[str], industry_id: str) -> bool:
    if ticker:
        return resolve_valuation_profile(ticker, industry_id)["cyclical"]
    return industry_id in load_valuation_params()["cyclical"]["industries"]
