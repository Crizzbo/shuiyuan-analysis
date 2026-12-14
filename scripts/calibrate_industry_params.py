# -*- coding: utf-8 -*-
"""按行业检验估值参数：用 SEC 官方 XBRL 历史年报，逐个行业算出“该用什么参数”和依据。

用法：python scripts/calibrate_industry_params.py [--write]
- 不加参数只打印每个行业的检验结果；加 --write 写出 config/industry_param_evidence.json（估值参数页展示的依据），
  并把通过检验的行业增速修正值写进 config/valuation_params.json 的 growth.industry_bias_correction.by_industry。
- 只读 data/official_filings/sec/ 下已归档的官方底账，不联网。

检验两件事：
1. 营收增速修正：全市场历史规律表（按近 3 年营收增速分组的之后 5 年增速中位）用到本行业时，是否系统性偏高或偏低。
   - 留出检验：基准年 ≤ HOLDOUT_SPLIT_YEAR 的样本统计规律表和本行业偏差，预测之后基准年，比较修正前后的绝对误差；
   - 采用条件：本行业至少 MIN_COMPANIES 家公司；训练期偏差与检验期偏差方向相同（不是一段时期的偶然）；
     修正后检验期绝对误差至少下降 MIN_IMPROVEMENT；
   - 采用的修正值：全部基准年的本行业偏差（每家公司先取中位，再取各公司中位），按公司数向 0 收缩
     （× 公司数 ÷ (公司数 + SHRINK_COMPANIES)），且不超过 ± CAP；
   - 已按自身增速出发的行业（growth.own_trailing_growth）不再叠加修正。
2. 周期性：每家公司营收逐年变化的波动、营业利润率的波动、营收单年下滑超过 10% 的年份占比，取行业中位数；
   两项都超过门槛（见 CYCLICAL_*）的行业列为“数据显示为周期行业”，供参数页对照，是否按周期行业估值仍以
   valuation_params.cyclical.industries 为准。

3. 资本开支与折旧之比：公司用自定义科目报资本开支（SEC 汇总数据里没有）时，估值按“折旧 × 本行业资本开支/折旧比”
   估资本开支（financial_basis.capex_from_depreciation_proxy）。每家公司取最近 PROXY_YEARS 个财年资本开支合计 ÷ 折旧合计，
   取行业中位；留一检验：每家公司用同行业其他公司的中位数（或全市场中位数）乘自己的折旧去估资本开支，比较误差。
   行业至少 MIN_COMPANIES 家且留一误差不高于全市场比值时用行业比值，否则用全市场比值。

局限：样本只含至今仍在申报的公司（幸存者偏差）；每个行业公司数有限，结果写明样本量。
"""

from __future__ import annotations

import argparse
from datetime import date
import json
from pathlib import Path
import statistics as st
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))
SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import calibrate_growth_base_rates as cg  # noqa: E402
from financial_core.engines.base_rate_paths import load_base_rates  # noqa: E402
from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge  # noqa: E402
from financial_core.engines.sec_edgar_collector import DEFAULT_CACHE_DIR, OfficialSecEdgarCollector  # noqa: E402
from financial_core.engines.sec_history_extractor import extract_multi_year_history  # noqa: E402

EVIDENCE_PATH = PROJECT_ROOT / "config" / "industry_param_evidence.json"
PARAMS_PATH = PROJECT_ROOT / "config" / "valuation_params.json"
TICKERS_PATH = PROJECT_ROOT / "data" / "universe" / "sec_company_tickers.json"
EVIDENCE_VERSION = "2026-12-14.1"

HOLDOUT_SPLIT_YEAR = 2016
MIN_COMPANIES = 5
MIN_IMPROVEMENT = 0.0025  # 检验期绝对误差至少下降 0.25 个百分点/年
SHRINK_COMPANIES = 10
CAP = 0.02
CYCLICAL_DROP_SHARE = 0.15  # 营收单年下滑超过 10% 的年份占比（行业中位）
CYCLICAL_MARGIN_VOL_PP = 8.0  # 营业利润率波动（标准差，百分点，行业中位）
MIN_YEARS_FOR_VOLATILITY = 8
PROXY_YEARS = 5

Pair = Tuple[int, float, float]  # (基准年, 近 3 年营收复合增速, 之后 5 年实际营收复合增速)


def load_company_histories(sec_dir: Path = DEFAULT_CACHE_DIR) -> List[Dict[str, Any]]:
    """每家公司：代码、行业、连续年报走势（按财年升序）。"""
    tickers: Dict[int, str] = {}
    if TICKERS_PATH.is_file():
        for item in json.loads(TICKERS_PATH.read_text(encoding="utf-8")).values():
            tickers.setdefault(int(item["cik_str"]), str(item["ticker"]).upper())
    bridge = IndustryTaxonomyBridge()
    out = []
    for path in sorted(sec_dir.glob("CIK*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            rows = extract_multi_year_history(OfficialSecEdgarCollector, raw, max_years=30)
        except (ValueError, KeyError, TypeError):
            continue
        ticker = tickers.get(int(raw.get("cik") or 0))
        if not ticker or not rows:
            continue
        industry = bridge.resolve_industry_from_ticker_or_sector(ticker, "").industry_id
        out.append({"ticker": ticker, "industry": industry, "rows": sorted(rows, key=lambda r: r["fiscal_year"])})
    return out


def company_pairs(rows: Sequence[Dict[str, Any]]) -> List[Pair]:
    """连续 9 个财年窗口内的（基准年, 近 3 年增速, 之后 5 年增速）。"""
    pairs = []
    for i in range(3, len(rows) - 5):
        years = [r["fiscal_year"] for r in rows[i - 3:i + 6]]
        if years != list(range(years[0], years[0] + 9)):
            continue
        trailing = cg._cagr(rows[i - 3]["revenue"], rows[i]["revenue"], 3)
        realized = cg._cagr(rows[i]["revenue"], rows[i + 5]["revenue"], 5)
        if trailing is not None and realized is not None:
            pairs.append((rows[i]["fiscal_year"], trailing, realized))
    return pairs


def _median_company_bias(companies: Sequence[List[Pair]], predict) -> Optional[float]:
    per_company = [st.median(predict(t) - r for _, t, r in pairs) for pairs in companies if pairs]
    return st.median(per_company) if per_company else None


def _shrink(bias: float, n: int) -> float:
    return max(-CAP, min(CAP, bias * n / (n + SHRINK_COMPANIES)))


def growth_evidence(companies: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    all_pairs = {c["ticker"]: company_pairs(c["rows"]) for c in companies}
    train = [p for pairs in all_pairs.values() for p in pairs if p[0] <= HOLDOUT_SPLIT_YEAR]
    train_table = cg.revenue_table([(y, t, r, None) for y, t, r in train])
    xs, ys = [row["trailing"] for row in train_table], [row["p50"] for row in train_table]
    # 采用值相对估值实际用的规律表（config/valuation_base_rates.json，不分利润率档）计算
    full_table = load_base_rates()["revenue_growth"]["next_5y_cagr"]
    fxs, fys = [row["trailing"] for row in full_table], [row["p50"] for row in full_table]

    def holdout_predict(t: float) -> float:
        return cg._interp(t, xs, ys)

    def full_predict(t: float) -> float:
        return cg._interp(t, fxs, fys)

    by_industry: Dict[str, List[Dict[str, Any]]] = {}
    for c in companies:
        by_industry.setdefault(c["industry"], []).append(c)
    out: Dict[str, Dict[str, Any]] = {}
    for industry, members in by_industry.items():
        pairs_by_co = [all_pairs[c["ticker"]] for c in members]
        with_pairs = [p for p in pairs_by_co if p]
        train_by_co = [[p for p in pairs if p[0] <= HOLDOUT_SPLIT_YEAR] for pairs in with_pairs]
        test = [p for pairs in with_pairs for p in pairs if p[0] > HOLDOUT_SPLIT_YEAR]
        n_train_co = sum(1 for p in train_by_co if p)
        entry: Dict[str, Any] = {
            "companies": len(with_pairs),
            "sample_pairs": sum(len(p) for p in with_pairs),
            "test_pairs": len(test),
        }
        train_bias = _median_company_bias(train_by_co, holdout_predict)
        full_bias = _median_company_bias(with_pairs, full_predict)
        if train_bias is None or not test or full_bias is None:
            entry["verdict"] = "样本不足"
            out[industry] = entry
            continue
        correction_tested = _shrink(train_bias, n_train_co)
        base_err = [holdout_predict(t) - r for _, t, r in test]
        corrected_err = [holdout_predict(t) - correction_tested - r for _, t, r in test]
        mae_base = st.median(abs(e) for e in base_err)
        mae_corrected = st.median(abs(e) for e in corrected_err)
        stable = train_bias * st.median(base_err) > 0
        improved = mae_base - mae_corrected >= MIN_IMPROVEMENT
        enough = len(with_pairs) >= MIN_COMPANIES
        entry.update({
            "train_bias_pp": round(train_bias * 100, 2),
            "test_bias_pp": round(st.median(base_err) * 100, 2),
            "test_mae_pp": round(mae_base * 100, 2),
            "test_mae_corrected_pp": round(mae_corrected * 100, 2),
            "full_sample_bias_pp": round(full_bias * 100, 2),
            "same_direction": stable,
        })
        applied = round(_shrink(full_bias, len(with_pairs)), 4)
        if enough and stable and improved and abs(applied) >= 0.0005:
            entry["applied_correction"] = applied
            entry["verdict"] = "采用修正"
        else:
            entry["applied_correction"] = 0.0
            reasons = []
            if not enough:
                reasons.append(f"公司少于 {MIN_COMPANIES} 家")
            if not stable:
                reasons.append("训练期与检验期偏差方向相反")
            if not improved:
                reasons.append("修正后检验误差没有明显下降")
            if enough and stable and improved and abs(applied) < 0.0005:
                reasons.append("全部年份合计偏差接近 0")
            entry["verdict"] = "不修正：" + "、".join(reasons)
        out[industry] = entry
    return out


def volatility_evidence(companies: Sequence[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    by_industry: Dict[str, List[Tuple[float, float, float]]] = {}
    for c in companies:
        rows = c["rows"]
        if len(rows) < MIN_YEARS_FOR_VOLATILITY:
            continue
        changes = [rows[i]["revenue"] / rows[i - 1]["revenue"] - 1.0 for i in range(1, len(rows))
                   if rows[i]["fiscal_year"] == rows[i - 1]["fiscal_year"] + 1
                   and (rows[i - 1]["revenue"] or 0) > 0 and (rows[i]["revenue"] or 0) > 0]
        margins = [r["operating_margin_pct"] for r in rows if r.get("operating_margin_pct") is not None]
        if len(changes) < MIN_YEARS_FOR_VOLATILITY - 2 or len(margins) < MIN_YEARS_FOR_VOLATILITY - 2:
            continue
        by_industry.setdefault(c["industry"], []).append(
            (st.pstdev(changes) * 100, st.pstdev(margins), sum(1 for g in changes if g < -0.10) / len(changes)))
    out = {}
    for industry, stats in by_industry.items():
        drop = st.median(s[2] for s in stats)
        margin_vol = st.median(s[1] for s in stats)
        out[industry] = {
            "companies": len(stats),
            "revenue_change_volatility_pp": round(st.median(s[0] for s in stats), 1),
            "operating_margin_volatility_pp": round(margin_vol, 1),
            "revenue_drop_over_10pct_share": round(drop, 2),
            "data_says_cyclical": len(stats) >= 3 and drop >= CYCLICAL_DROP_SHARE and margin_vol >= CYCLICAL_MARGIN_VOL_PP,
        }
    return out


def load_capex_depreciation_ratios(sec_dir: Path = DEFAULT_CACHE_DIR) -> List[Dict[str, Any]]:
    """每家公司：代码、行业、最近 PROXY_YEARS 个财年资本开支合计与折旧合计（两者同一年都有数的年份）。
    资本开支只用主科目（不用补充科目和估算），折旧按估值同一科目顺序。"""
    from financial_core.engines import sec_xbrl_tags as tags
    from financial_core.engines.valuation_params import load_base_valuation_params

    fin_basis = load_base_valuation_params()["financial_basis"]
    tickers: Dict[int, str] = {}
    if TICKERS_PATH.is_file():
        for item in json.loads(TICKERS_PATH.read_text(encoding="utf-8")).values():
            tickers.setdefault(int(item["cik_str"]), str(item["ticker"]).upper())
    bridge = IndustryTaxonomyBridge()
    col = OfficialSecEdgarCollector
    out = []
    for path in sorted(sec_dir.glob("CIK*.json")):
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
        except ValueError:
            continue
        ticker = tickers.get(int(raw.get("cik") or 0))
        if not ticker:
            continue
        facts = raw.get("facts") or {}
        namespaces = [facts.get("us-gaap") or {}, facts.get("ifrs-full") or {}]
        cap_s = col._collect_annual_series(col.CAPEX_TAGS, namespaces)
        dep_tags = tags.order_depreciation_tags_for_company(
            tags.depreciation_tags(fin_basis), namespaces, float(fin_basis["depreciation_min_share_of_largest"]))
        dep_s = col._collect_annual_series(dep_tags, namespaces)
        years: Dict[int, Tuple[float, float]] = {}
        for end_dt, (cap, meta) in cap_s.items():
            if not meta.get("_is_full_year", True):
                continue
            dep = col._match_series_val(dep_s, end_dt, strict=True)
            if dep and dep > 0 and cap is not None:
                years[int(str(end_dt)[:4])] = (abs(float(cap)), float(dep))
        recent = [years[y] for y in sorted(years)[-PROXY_YEARS:]]
        if len(recent) < 3:
            continue
        cap_sum, dep_sum = sum(c for c, _ in recent), sum(d for _, d in recent)
        if dep_sum <= 0 or cap_sum <= 0:
            continue
        industry = bridge.resolve_industry_from_ticker_or_sector(ticker, "").industry_id
        out.append({"ticker": ticker, "industry": industry, "ratio": cap_sum / dep_sum})
    return out


def capex_proxy_evidence(rows: Sequence[Dict[str, Any]]) -> Tuple[float, Dict[str, Dict[str, Any]]]:
    """返回（全市场比值, 各行业依据）。误差为 |ln(估计/实际)| 的中位，换算成百分比。"""
    import math

    market = st.median(r["ratio"] for r in rows)
    by_industry: Dict[str, List[float]] = {}
    for r in rows:
        by_industry.setdefault(r["industry"], []).append(r["ratio"])
    out: Dict[str, Dict[str, Any]] = {}
    for industry, ratios in by_industry.items():
        if not industry:
            continue
        entry: Dict[str, Any] = {"companies": len(ratios)}
        ratios_sorted = sorted(ratios)
        med = st.median(ratios_sorted)
        entry.update({
            "median_ratio": round(med, 2),
            "p25_ratio": round(ratios_sorted[len(ratios_sorted) // 4], 2),
            "p75_ratio": round(ratios_sorted[(3 * len(ratios_sorted)) // 4], 2),
        })
        if len(ratios) >= 3:
            loo = [abs(math.log(st.median(ratios[:i] + ratios[i + 1:]) / x)) for i, x in enumerate(ratios)]
            mkt = [abs(math.log(market / x)) for x in ratios]
            entry["loo_error_industry_pct"] = round((math.exp(st.median(loo)) - 1) * 100, 1)
            entry["loo_error_market_pct"] = round((math.exp(st.median(mkt)) - 1) * 100, 1)
        use_industry = (len(ratios) >= MIN_COMPANIES and "loo_error_industry_pct" in entry
                        and entry["loo_error_industry_pct"] <= entry["loo_error_market_pct"])
        entry["applied_ratio"] = round(med, 2) if use_industry else round(market, 2)
        entry["verdict"] = ("用本行业比值" if use_industry else
                            ("用全市场比值：公司少于 %d 家" % MIN_COMPANIES if len(ratios) < MIN_COMPANIES
                             else "用全市场比值：本行业比值的留一误差更大"))
        out[industry] = entry
    return market, out


def build_evidence(companies: Sequence[Dict[str, Any]], own_trailing: Sequence[str],
                   capex_rows: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, Any]:
    growth = growth_evidence(companies)
    volatility = volatility_evidence(companies)
    capex_market, capex_proxy = capex_proxy_evidence(capex_rows) if capex_rows else (None, {})
    industries: Dict[str, Any] = {}
    for industry in sorted(set(growth) | set(volatility), key=str):
        if not industry:
            continue
        members = sorted(c["ticker"] for c in companies if c["industry"] == industry)
        g = dict(growth.get(industry) or {})
        if industry in own_trailing and g.get("applied_correction"):
            g["applied_correction"] = 0.0
            g["verdict"] = "不修正：本行业已按公司自身近 3 年增速出发（growth.own_trailing_growth）"
        industries[industry] = {
            "sec_companies": len(members),
            "sample_tickers": members[:12],
            "growth": g,
            "volatility": volatility.get(industry) or {},
        }
        if industry in capex_proxy:
            industries[industry]["capex_proxy"] = capex_proxy[industry]
    return {
        "version": EVIDENCE_VERSION,
        "generated_on": date.today().isoformat(),
        "说明": "按行业检验估值参数的依据，由 scripts/calibrate_industry_params.py 从 SEC 官方 XBRL 年报生成，勿手改。",
        "source": f"SEC EDGAR companyfacts（data/official_filings/sec/），{len(companies)} 家公司；行业按系统行业归类",
        "method": {
            "growth": (f"全市场历史规律表用到本行业时的偏差（预测减实际，百分点/年）。留出检验：基准年 ≤ {HOLDOUT_SPLIT_YEAR} 统计、之后检验；"
                       f"至少 {MIN_COMPANIES} 家公司、两段时期偏差同向、检验误差下降至少 {MIN_IMPROVEMENT * 100:.2f} 个百分点才采用；"
                       f"采用值 = 全部基准年偏差 × 公司数 ÷ (公司数 + {SHRINK_COMPANIES})，不超过 ±{CAP * 100:.0f} 个百分点"),
            "volatility": (f"每家公司营收逐年变化与营业利润率的波动（标准差）、营收单年下滑超过 10% 的年份占比，取行业中位；"
                           f"下滑年份占比不低于 {CYCLICAL_DROP_SHARE:.0%} 且利润率波动不低于 {CYCLICAL_MARGIN_VOL_PP:.0f} 个百分点视为数据上的周期行业"),
            "capex_proxy": (f"每家公司最近 {PROXY_YEARS} 个财年（至少 3 年）现金流量表资本开支合计 ÷ 同期折旧摊销合计，取行业中位；"
                            f"留一检验用同行业其他公司的中位数乘本公司折旧估资本开支，误差为估计与实际之比偏离 1 的中位；"
                            f"至少 {MIN_COMPANIES} 家且误差不高于全市场比值才用行业比值"),
        },
        "capex_proxy_market_ratio": round(capex_market, 2) if capex_market is not None else None,
        "capex_proxy_companies": len(capex_rows or ()),
        "survivorship_note": "样本只含至今仍在申报的公司，退市失败的公司不在其中；高增长行业的幸存者偏差更大，修正值因此设上限。",
        "industries": industries,
    }


def write_corrections(evidence: Dict[str, Any]) -> Dict[str, float]:
    """把采用的修正值写进 valuation_params.json：只替换 growth.industry_bias_correction 里单独一行的 by_industry，
    文件其余内容与排版原样（版本号由改参数的人另行更新）。"""
    table = {ind: e["growth"]["applied_correction"] for ind, e in evidence["industries"].items()
             if e["growth"].get("applied_correction")}
    text = PARAMS_PATH.read_text(encoding="utf-8")
    start = text.index('"industry_bias_correction"')
    key = text.index('"by_industry":', start)
    end = text.index("\n", key)
    line = '"by_industry": ' + json.dumps(dict(sorted(table.items())), ensure_ascii=False) + ("," if text[end - 1] == "," else "")
    PARAMS_PATH.write_text(text[:key] + line + text[end:], encoding="utf-8")
    if json.loads(PARAMS_PATH.read_text(encoding="utf-8"))["growth"]["industry_bias_correction"]["by_industry"] != dict(sorted(table.items())):
        raise RuntimeError("写入 by_industry 后读回不一致")
    return table


def _replace_line_value(section_key: str, field: str, value: Any) -> None:
    """把 section_key 之后第一个 field 所在的一行替换为新值（文件其余内容与排版原样）。"""
    text = PARAMS_PATH.read_text(encoding="utf-8")
    start = text.index(f'"{section_key}"')
    key = text.index(f'"{field}":', start)
    end = text.index("\n", key)
    line = f'"{field}": ' + json.dumps(value, ensure_ascii=False) + ("," if text[end - 1] == "," else "")
    PARAMS_PATH.write_text(text[:key] + line + text[end:], encoding="utf-8")


def write_capex_proxy(evidence: Dict[str, Any]) -> Dict[str, float]:
    """把资本开支/折旧比写进 financial_basis.capex_from_depreciation_proxy 的 default_ratio 与 by_industry（单独一行）。"""
    market = evidence.get("capex_proxy_market_ratio")
    table = {ind: e["capex_proxy"]["applied_ratio"] for ind, e in evidence["industries"].items()
             if (e.get("capex_proxy") or {}).get("verdict") == "用本行业比值"}
    table = dict(sorted(table.items()))
    _replace_line_value("capex_from_depreciation_proxy", "default_ratio", market)
    _replace_line_value("capex_from_depreciation_proxy", "by_industry", table)
    got = json.loads(PARAMS_PATH.read_text(encoding="utf-8"))["financial_basis"]["capex_from_depreciation_proxy"]
    if got["by_industry"] != table or got["default_ratio"] != market:
        raise RuntimeError("写入资本开支/折旧比后读回不一致")
    return table


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--write", action="store_true", help="写出依据文件并更新 valuation_params 的行业增速修正")
    args = parser.parse_args(argv)
    params = json.loads(PARAMS_PATH.read_text(encoding="utf-8"))
    own = (params["growth"].get("own_trailing_growth") or {}).get("industries") or []
    evidence = build_evidence(load_company_histories(), own, load_capex_depreciation_ratios())
    for industry, e in evidence["industries"].items():
        g, v = e["growth"], e["volatility"]
        print(f"{industry:24s} 公司 {e['sec_companies']:3d}  增速：{g.get('verdict', '-')}"
              f"（误差 {g.get('test_mae_pp', '-')}→{g.get('test_mae_corrected_pp', '-')}，采用 {g.get('applied_correction', 0) * 100:+.2f}pp）"
              f"  周期：{'是' if v.get('data_says_cyclical') else '否'}"
              f"  资本开支/折旧：{(e.get('capex_proxy') or {}).get('applied_ratio', '-')}")
    if args.write:
        EVIDENCE_PATH.write_text(json.dumps(evidence, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        table = write_corrections(evidence)
        ratios = write_capex_proxy(evidence)
        print(f"已写出 {EVIDENCE_PATH.name}；行业增速修正 {len(table)} 个行业；资本开支/折旧比 {len(ratios)} 个行业")
    return 0


if __name__ == "__main__":
    sys.exit(main())
