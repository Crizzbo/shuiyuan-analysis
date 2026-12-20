#!/usr/bin/env python
"""用同行官方年报重算知识库里的行业毛利率参考区间与存货健康线、警戒线。

规则集中在 config/industry_peer_exclusions.json 的 knowledge_benchmarks 节：
每个行业取规模最大、有官方年报的前 max_members 家（规模按 SEC 名单市值名次），各取最近一个完整财年，
毛利率与存货周转天数的算法与公司页相同（OfficialSecEdgarCollector.extract_aligned_financial_facts）。
样本不足 min_samples 家的项保留原数，在 benchmark_source 里标明未经财报核对。

用法：python scripts/refresh_industry_benchmarks.py            # 写回 data/industry_knowledge/*.json
      python scripts/refresh_industry_benchmarks.py --dry-run  # 只打印改前改后
"""
from __future__ import annotations

import argparse
import json
import math
import sys
from datetime import date
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

UNVERIFIED_ZH = "未经财报核对（样本不足）"
# 这几项 SEC 年报汇总数据里没有可比的数，只能按经验设定
NOT_COMPARED_ZH = "本行业不比毛利率"
HAND_SET_ZH = "加价率、研发资本化上限、大客户集中度红线、债务契约缓冲为经验值，未经财报核对"


def percentile(values: List[float], pct: float) -> float:
    """线性插值百分位（与 numpy 默认算法一致）。"""
    v = sorted(values)
    k = (len(v) - 1) * pct / 100.0
    lo = math.floor(k)
    hi = min(lo + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


def collect_samples(data_dir: Path, industry_id: str, max_members: int,
                   exclusion: Optional[Dict[str, Any]] = None) -> List[Dict[str, Any]]:
    """该行业规模最大的前 max_members 家（有官方年报的）最近一个完整财年的毛利率与存货周转天数。

    exclusion 为 config/industry_peer_exclusions.json 里该行业的排除项（与公司页同行名单同一份）：
    列明的代码、以及年报登记名含所列关键词的公司不进样本。
    """
    from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
    from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector
    from financial_reporting.terminal_mixins._common import sec_size_rank, sec_ticker_cik

    rank = sec_size_rank(data_dir)
    ciks = sec_ticker_cik(data_dir)
    excl_tickers = {str(t).upper() for t in (exclusion or {}).get("tickers") or []}
    excl_words = [str(w).lower() for w in (exclusion or {}).get("name_keywords") or []]
    members = [t for t in IndustryTaxonomyBridge().get_representative_tickers(industry_id, limit=None)
               if t in rank and t.upper() not in excl_tickers]
    members.sort(key=lambda t: rank[t])
    rows: List[Dict[str, Any]] = []
    seen = set()
    for tk in members:
        if len(rows) >= max_members:
            break
        cik = ciks.get(tk)
        if cik is None or cik in seen:
            continue
        path = data_dir / "official_filings" / "sec" / f"CIK{int(cik):010d}.json"
        if not path.exists():
            continue
        seen.add(cik)
        try:
            filing = json.loads(path.read_text(encoding="utf-8"))
            if any(w in str(filing.get("entityName") or "").lower() for w in excl_words):
                continue
            facts = OfficialSecEdgarCollector.extract_aligned_financial_facts(filing, ticker=tk)
        except Exception:
            continue
        rev, cogs, inv = facts.revenue, facts.cost_of_revenue, facts.inventory
        if not rev or rev <= 0:
            continue
        has_cogs = bool(cogs and cogs > 0)
        rows.append({
            "ticker": tk,
            "fiscal_year": getattr(facts, "fiscal_year", None),
            "gross_margin_pct": (1.0 - cogs / rev) * 100.0 if has_cogs else None,
            "dio_days": inv / cogs * 365.0 if has_cogs and inv and inv > 0 else None,
        })
    return rows


def compute_update(profile: Dict[str, Any], rows: List[Dict[str, Any]], rules: Dict[str, Any], today: str,
                   gross_margin_not_applicable: Optional[str] = None) -> Dict[str, Any]:
    """返回新的知识库内容（不改入参）；benchmark_source 记录每项的来源或未核对。

    gross_margin_not_applicable 为该行业不比毛利率的原因（config/industry_peer_exclusions.json 的
    gross_margin_not_applicable 节）：毛利率区间不按样本重算，来源写明本行业不比毛利率。
    """
    out = json.loads(json.dumps(profile))
    lo_ok, hi_ok = rules["gross_margin_valid_range_pct"]
    min_n = int(rules["min_samples"])
    gm_rows = [r for r in rows if r["gross_margin_pct"] is not None and lo_ok < r["gross_margin_pct"] < hi_ok]
    dio_rows = [r for r in rows if r["dio_days"] is not None]
    years = sorted({r["fiscal_year"] for r in rows if r.get("fiscal_year")})
    year_zh = (f"{years[0]}" if len(years) == 1 else f"{years[0]}~{years[-1]}") if years else "最近"
    source: Dict[str, Any] = {
        "method_zh": "规模最大的同行最近一个完整财年官方年报（SEC 10-K/20-F），按 config/industry_peer_exclusions.json 的 knowledge_benchmarks 节计算",
        "generated_on": today,
        "fiscal_years": years,
    }

    if gross_margin_not_applicable:
        source["gross_margin"] = {"verified": False, "not_applicable": True, "sample_n": len(gm_rows),
                                  "basis_zh": f"{NOT_COMPARED_ZH}：{gross_margin_not_applicable}"}
    elif len(gm_rows) >= min_n:
        gms = [r["gross_margin_pct"] for r in gm_rows]
        low = round(percentile(gms, rules["gross_margin_low_pct"]))
        high = round(percentile(gms, rules["gross_margin_high_pct"]))
        basis_zh = f"同行 {len(gm_rows)} 家 {year_zh} 财年年报，毛利率中间一半"
        # 中间一半太窄时（同行分成两群，区间卡在中间），两端各放宽一半，补足到最小宽度；只用于用户点名的行业
        min_width = float(rules.get("gross_margin_min_width_pct") or 0)
        width_industries = set(rules.get("gross_margin_min_width_industries") or [])
        industry_id = str((profile.get("meta") or {}).get("industry_id") or "")
        widened = False
        if min_width > 0 and industry_id in width_industries and high - low < min_width:
            pad = (min_width - (high - low)) / 2.0
            low = max(lo_ok, math.floor(low - pad))
            high = min(hi_ok, low + round(min_width))
            widened = True
            basis_zh += f"只有 {round(percentile(gms, rules['gross_margin_high_pct'])) - round(percentile(gms, rules['gross_margin_low_pct']))} 个百分点，两端各放宽，补足到 {min_width:g} 个百分点"
        out["economic_structure"]["typical_gross_margin_range"] = [round(low / 100.0, 2), round(high / 100.0, 2)]
        source["gross_margin"] = {
            "verified": True, "sample_n": len(gm_rows), "tickers": [r["ticker"] for r in gm_rows],
            "median_pct": round(percentile(gms, 50), 1),
            "basis_zh": basis_zh,
        }
        if widened:
            source["gross_margin"]["widened_to_min_width"] = True
    else:
        source["gross_margin"] = {"verified": False, "sample_n": len(gm_rows), "basis_zh": UNVERIFIED_ZH}

    rails = out["financial_guardrails"]
    has_dio_rule = float(rails.get("dio_warning_days") or 0) > 0
    if not has_dio_rule:
        source["inventory"] = {"verified": False, "sample_n": len(dio_rows), "basis_zh": "本行业不设存货周转基准"}
    elif len(dio_rows) >= min_n:
        dios = [r["dio_days"] for r in dio_rows]
        rails["dio_healthy_days"] = float(round(percentile(dios, rules["dio_healthy_pct"])))
        rails["dio_warning_days"] = float(round(percentile(dios, rules["dio_warning_pct"])))
        source["inventory"] = {
            "verified": True, "sample_n": len(dio_rows), "tickers": [r["ticker"] for r in dio_rows],
            "basis_zh": f"同行 {len(dio_rows)} 家 {year_zh} 财年年报，健康线取中位数，警戒线取最慢的十分之一",
        }
    else:
        source["inventory"] = {"verified": False, "sample_n": len(dio_rows), "basis_zh": UNVERIFIED_ZH}
    source["cogs_ratio"] = _update_cogs_ratio(out["economic_structure"], source["gross_margin"], rules, year_zh)
    source["hand_set_zh"] = HAND_SET_ZH
    out["benchmark_source"] = source
    return out


def _update_cogs_ratio(econ: Dict[str, Any], gm_source: Dict[str, Any], rules: Dict[str, Any], year_zh: str) -> Dict[str, Any]:
    """典型营业成本率跟毛利率走（规则见 knowledge_benchmarks.cogs_ratio_说明），就地改 econ，返回来源说明。"""
    if gm_source.get("verified"):
        econ["typical_cogs_ratio"] = round(1.0 - gm_source["median_pct"] / 100.0, 2)
        return {"verified": True, "basis_zh": f"同行 {gm_source['sample_n']} 家 {year_zh} 财年年报毛利率中位数换算"}
    lo, hi = econ["typical_gross_margin_range"]
    tol = float(rules["cogs_ratio_band_tolerance"])
    cogs = float(econ["typical_cogs_ratio"])
    if not (1.0 - hi - tol <= cogs <= 1.0 - lo + tol):
        econ["typical_cogs_ratio"] = round(1.0 - (lo + hi) / 2.0, 2)
    return {"verified": False, "basis_zh": "未经财报核对，与毛利率参考区间保持一致"}


def render(original_text: str, new: Dict[str, Any]) -> str:
    """只改动三处数值并追加或替换 benchmark_source，保留文件原有的手写排版。"""
    import re

    lo, hi = new["economic_structure"]["typical_gross_margin_range"]
    rails = new["financial_guardrails"]
    text = re.sub(r'("typical_gross_margin_range":\s*)\[[^\]]*\]', lambda m: f"{m.group(1)}[{lo:.2f}, {hi:.2f}]", original_text, count=1)
    cogs = new["economic_structure"].get("typical_cogs_ratio")
    if cogs is not None:
        text = re.sub(r'("typical_cogs_ratio":\s*)[-0-9.]+', lambda m: f"{m.group(1)}{cogs:.2f}", text, count=1)
    for key in ("dio_healthy_days", "dio_warning_days"):
        text = re.sub(rf'("{key}":\s*)[-0-9.]+', lambda m, k=key: f"{m.group(1)}{float(rails[k]):.1f}", text, count=1)
    block = json.dumps(new["benchmark_source"], ensure_ascii=False, indent=2).replace("\n", "\n  ")
    # 代码与年份这类短列表排在一行，和知识库原有写法一致
    block = re.sub(r'\[\s*([^\[\]{}]*?)\s*\]', lambda m: "[" + re.sub(r",\s+", ", ", m.group(1)) + "]", block)
    # 已有来源节（它总在文件末尾）先去掉，再在最外层右括号前追加
    text = re.sub(r',\s*"benchmark_source":\s*\{.*\}\s*\}\s*$', "\n}\n", text, flags=re.S)
    body = text.rstrip()
    if not body.endswith("}"):
        raise ValueError("知识库文件末尾不是右括号")
    text = body[:-1].rstrip() + ',\n  "benchmark_source": ' + block + '\n}\n'
    if json.loads(text) != new:
        raise ValueError("改写后的知识库内容与计算结果不一致")
    return text


def render_catalog(catalog_text: str, cogs_by_industry: Dict[str, float]) -> str:
    """行业目录（industry_catalog_data.py）里各行业的营业成本率与知识库同步，只改这一个数。"""
    import re

    for industry_id, cogs in cogs_by_industry.items():
        pattern = re.compile(rf'("{re.escape(industry_id)}":\s*IndustryMappingRecord\((?:(?!IndustryMappingRecord\().)*?typical_cogs_ratio=)[-0-9.]+', re.S)
        catalog_text, n = pattern.subn(lambda m, c=cogs: f"{m.group(1)}{c:.2f}", catalog_text, count=1)
        if n != 1:
            raise ValueError(f"行业目录里找不到 {industry_id} 的营业成本率")
    return catalog_text


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    exclusions = json.loads((ROOT / "config" / "industry_peer_exclusions.json").read_text(encoding="utf-8"))
    rules = exclusions["knowledge_benchmarks"]
    gm_na = (exclusions.get("gross_margin_not_applicable") or {}).get("industries") or {}
    data_dir = ROOT / "data"
    today = date.today().isoformat()
    cogs_by_industry: Dict[str, float] = {}
    for path in sorted((data_dir / "industry_knowledge").glob("*.json")):
        profile = json.loads(path.read_text(encoding="utf-8"))
        rows = collect_samples(data_dir, path.stem, int(rules["max_members"]),
                               (exclusions.get("industries") or {}).get(path.stem))
        new = compute_update(profile, rows, rules, today, gm_na.get(path.stem))
        old_gm = profile["economic_structure"]["typical_gross_margin_range"]
        new_gm = new["economic_structure"]["typical_gross_margin_range"]
        old_r, new_r = profile["financial_guardrails"], new["financial_guardrails"]
        cogs_by_industry[path.stem] = new["economic_structure"]["typical_cogs_ratio"]
        print(f"{path.stem:22} 成本率 {profile['economic_structure']['typical_cogs_ratio']} -> {cogs_by_industry[path.stem]}; 毛利率 {old_gm} -> {new_gm} ({new['benchmark_source']['gross_margin']['basis_zh']}); "
              f"存货 {old_r.get('dio_healthy_days')}/{old_r.get('dio_warning_days')} -> "
              f"{new_r.get('dio_healthy_days')}/{new_r.get('dio_warning_days')} ({new['benchmark_source']['inventory']['basis_zh']})")
        if not args.dry_run:
            raw = path.read_bytes()
            crlf = b"\r\n" in raw
            text = render(raw.decode("utf-8").replace("\r\n", "\n"), new)
            path.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    if not args.dry_run:
        catalog = ROOT / "financial_core" / "engines" / "industry_catalog_data.py"
        raw = catalog.read_bytes()
        crlf = b"\r\n" in raw
        text = render_catalog(raw.decode("utf-8").replace("\r\n", "\n"), cogs_by_industry)
        catalog.write_bytes((text.replace("\n", "\r\n") if crlf else text).encode("utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
