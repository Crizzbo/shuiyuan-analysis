# -*- coding: utf-8 -*-
"""从 SEC 官方 XBRL 历史年报统计“同类公司后来怎样”，生成估值用的历史规律表。

用法：python scripts/calibrate_growth_base_rates.py [--write | --write-margin-only]
- 不加参数只打印统计结果与留出检验；加 --write 重写整张 config/valuation_base_rates.json；
  --write-margin-only 只更新“按营业利润率分档”一节（revenue_growth_by_margin），其余各节保持原样。
- 只读 data/official_filings/sec/ 下已归档的官方底账，不联网。

统计两张表：
1. 营收增速：按“近 3 年营收复合增速”分组，统计之后 5 年实际营收复合增速的 25%/50%/75% 分位；
1b. 营收增速按营业利润率分档（2026-12-14 起，用户定）：近 3 年平均营业利润率分 3 档，每档内再按近 3 年营收增速分组；
   样本不足 MIN_TIER_CELL 的格子用不分档的同组结果；
2. 现金转化率（自由现金流 ÷ 税后营业利润）：按当年转化率分段，统计之后第 1–3、4–6、7–9 年的期间转化率分位。
另做留出检验：用较早基准年统计的营收增速表预测较晚基准年，和旧规则比较误差，结果一并写入表中。

局限（写入表中）：样本只含至今仍在 SEC 申报的公司，退市失败的公司不在其中（幸存者偏差），
“下滑后恢复”的统计因此偏乐观；保守情景使用 25% 分位以部分抵消。
"""

from __future__ import annotations

import argparse
import bisect
import json
from pathlib import Path
import statistics as st
import sys
from typing import Any, Dict, List, Optional, Sequence, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.base_rate_paths import BASE_RATES_PATH  # noqa: E402
from financial_core.engines.sec_edgar_collector import DEFAULT_CACHE_DIR, OfficialSecEdgarCollector  # noqa: E402
from financial_core.engines.sec_history_extractor import extract_multi_year_history  # noqa: E402

TABLE_VERSION = "2026-12-14.1"  # 整表重写时的版本；2026-12-04.1 的其余各节保持原样，只加了按利润率分档一节
MIN_YEARS = 8  # 至少连续 8 个财年才纳入（3 年回看 + 5 年验证）
REVENUE_EDGES = [-0.05, 0.0, 0.05, 0.10, 0.20, 0.40]  # 近 3 年营收复合增速分组边界（共 7 组）
CONVERSION_EDGES = [0.15, 0.30, 0.45, 0.60, 0.75, 0.90, 1.05, 1.20, 1.35]  # 当年现金转化率分段边界（共 10 段）
CONVERSION_CLIP = (0.0, 1.5)  # 超出此范围的转化率多为一次性扰动，不纳入统计
CONVERSION_BLOCKS = ((1, 4), (4, 7), (7, 10))  # 之后第 1–3、4–6、7–9 年
NOPAT_TAX_RATE = 0.21  # 税后营业利润按美国法定税率换算（统计与估值同口径）
MIN_OPERATING_MARGIN = 0.05  # 营业利润率过低时转化率无意义
# 套用转化率回归的最低当年转化率：低于此值的分段样本少，25% 分位路径为负（保守情景会算出负现金流），
# 且自由现金流基数本身不可靠，这类公司保持现金流随营收增长
MIN_START_CONVERSION = 0.30
HOLDOUT_SPLIT_YEAR = 2016  # 留出检验：基准年 ≤ 此年用于统计，之后用于检验
MARGIN_TABLE_VERSION = TABLE_VERSION
MARGIN_EDGES = [0.10, 0.20]  # 近 3 年平均营业利润率分档边界（共 3 档，约各占三分之一样本）
MIN_TIER_CELL = 30  # 分档后单格样本少于此数时，用不分档的同组结果


def load_histories(sec_dir: Path = DEFAULT_CACHE_DIR) -> List[List[Dict[str, Any]]]:
    """每家公司连续财年的年报走势（按财年升序）；不足 MIN_YEARS 或年份不连续的剔除。"""
    out = []
    for path in sorted(sec_dir.glob("CIK*.json")):
        try:
            rows = extract_multi_year_history(OfficialSecEdgarCollector, json.loads(path.read_text(encoding="utf-8")), max_years=30)
        except (ValueError, KeyError, TypeError):
            continue
        rows = sorted(rows, key=lambda r: r["fiscal_year"])
        years = [r["fiscal_year"] for r in rows]
        if len(rows) >= MIN_YEARS and years == list(range(years[0], years[-1] + 1)):
            out.append(rows)
    return out


def _cagr(start: float, end: float, years: int) -> Optional[float]:
    return (end / start) ** (1.0 / years) - 1.0 if start and end and start > 0 and end > 0 else None


def revenue_pairs(histories: Sequence[List[Dict[str, Any]]]) -> List[Tuple[int, float, float, Optional[float]]]:
    """(基准年, 近 3 年营收复合增速, 之后 5 年实际营收复合增速, 近 3 年自由现金流复合增速)。"""
    pairs = []
    for rows in histories:
        for i in range(3, len(rows) - 5):
            trailing = _cagr(rows[i - 3]["revenue"], rows[i]["revenue"], 3)
            realized = _cagr(rows[i]["revenue"], rows[i + 5]["revenue"], 5)
            if trailing is not None and realized is not None:
                fcf_trailing = _cagr(rows[i - 3].get("free_cash_flow"), rows[i].get("free_cash_flow"), 3)
                pairs.append((rows[i]["fiscal_year"], trailing, realized, fcf_trailing))
    return pairs


def _avg_margin(rows: List[Dict[str, Any]], i: int) -> Optional[float]:
    """基准年及之前两年的平均营业利润率（小数）；任一年缺失时为 None。"""
    values = [rows[j].get("operating_margin_pct") for j in (i - 2, i - 1, i)]
    return None if any(v is None for v in values) else sum(values) / 300.0


def margin_pairs(histories: Sequence[List[Dict[str, Any]]]) -> List[Tuple[int, float, float, float]]:
    """(基准年, 近 3 年营收复合增速, 之后 5 年实际营收复合增速, 近 3 年平均营业利润率)。"""
    out = []
    for rows in histories:
        for i in range(3, len(rows) - 5):
            trailing = _cagr(rows[i - 3]["revenue"], rows[i]["revenue"], 3)
            realized = _cagr(rows[i]["revenue"], rows[i + 5]["revenue"], 5)
            margin = _avg_margin(rows, i)
            if trailing is not None and realized is not None and margin is not None:
                out.append((rows[i]["fiscal_year"], trailing, realized, margin))
    return out


def margin_table(pairs) -> Dict[str, Any]:
    """每档：档内利润率中位数（用于档间插值）与按近 3 年增速分组的之后 5 年增速分位；样本不足的格子用不分档结果。"""
    pooled = revenue_table([(y, t, r, None) for y, t, r, _ in pairs])
    tiers = []
    for k in range(len(MARGIN_EDGES) + 1):
        members = [p for p in pairs if _bucket(p[3], MARGIN_EDGES) == k]
        groups: Dict[int, List[Tuple[float, float]]] = {}
        for _, trailing, realized, _ in members:
            groups.setdefault(_bucket(trailing, REVENUE_EDGES), []).append((trailing, realized))
        rows = []
        for g in range(len(REVENUE_EDGES) + 1):
            cell = groups.get(g, [])
            if len(cell) >= MIN_TIER_CELL:
                rows.append({"trailing": round(st.median(t for t, _ in cell), 4), **_quantiles([r for _, r in cell]), "n": len(cell)})
            else:
                rows.append({**pooled[g], "n": len(cell), "pooled_fallback": True})
        tiers.append({"margin": round(st.median(p[3] for p in members), 4), "n": len(members), "next_5y_cagr": rows})
    return {"tiers": tiers, "pooled": pooled}


def predict_by_margin(table: Dict[str, Any], trailing: float, margin: float, quantile: str = "p50") -> float:
    """档内按近 3 年增速插值，档间按利润率在相邻两档的中位数之间插值（与估值端 base_rate_paths 同一算法）。"""
    tiers = table["tiers"]

    def at(tier: Dict[str, Any]) -> float:
        rows = tier["next_5y_cagr"]
        return _interp(trailing, [r["trailing"] for r in rows], [r[quantile] for r in rows])

    return _interp(margin, [t["margin"] for t in tiers], [at(t) for t in tiers])


def margin_holdout(pairs) -> Dict[str, Any]:
    train = [p for p in pairs if p[0] <= HOLDOUT_SPLIT_YEAR]
    test = [p for p in pairs if p[0] > HOLDOUT_SPLIT_YEAR]
    table = margin_table(train)
    xs, ys = [r["trailing"] for r in table["pooled"]], [r["p50"] for r in table["pooled"]]

    def summary(predict) -> Dict[str, Any]:
        errors = [predict(p) - p[2] for p in test]
        by_tier: Dict[int, List[float]] = {}
        for p, e in zip(test, errors):
            by_tier.setdefault(_bucket(p[3], MARGIN_EDGES), []).append(e)
        return {
            "median_bias_pp": round(st.median(errors) * 100, 2),
            "median_abs_error_pp": round(st.median(abs(e) for e in errors) * 100, 2),
            "bias_by_margin_tier_pp": [round(st.median(by_tier.get(k, [0.0])) * 100, 2) for k in range(len(MARGIN_EDGES) + 1)],
        }

    return {
        "说明": f"用基准年 ≤ {HOLDOUT_SPLIT_YEAR} 的样本统计，预测之后基准年的 5 年实际营收增速；比较按利润率分档与不分档（同一批样本）。偏差为预测减实际（百分点/年）。",
        "train_pairs": len(train),
        "test_pairs": len(test),
        "by_margin": summary(lambda p: predict_by_margin(table, p[1], p[3])),
        "pooled": summary(lambda p: _interp(p[1], xs, ys)),
    }


def build_margin_section(histories) -> Dict[str, Any]:
    pairs = margin_pairs(histories)
    years = [p[0] for p in pairs]
    table = margin_table(pairs)
    return {
        "version": MARGIN_TABLE_VERSION,
        "说明": (
            "营收增速按近 3 年平均营业利润率分档（边界见 margin_edges，共 3 档），每档内再按近 3 年营收复合增速分组，"
            "统计之后 5 年实际营收复合增速的分位；档内按近 3 年增速插值，档间按利润率在相邻两档的中位数（margin）之间插值。"
            f"单格样本少于 {MIN_TIER_CELL} 时用不分档的同组结果（pooled_fallback）。"
            "估值按 valuation_params.growth.revenue_growth_by_margin 开关选用。"
        ),
        "source": f"SEC EDGAR companyfacts（data/official_filings/sec/），{len(histories)} 家连续年报不少于 {MIN_YEARS} 年的公司，基准财年 {min(years)}–{max(years)}，{len(pairs)} 组样本",
        "margin_edges": MARGIN_EDGES,
        "min_cell": MIN_TIER_CELL,
        "tiers": table["tiers"],
        "holdout_check": margin_holdout(pairs),
    }


def _conversion(row: Dict[str, Any]) -> Optional[float]:
    om, fm = row.get("operating_margin_pct"), row.get("fcf_margin_pct")
    if om is None or fm is None or om / 100.0 <= MIN_OPERATING_MARGIN:
        return None
    return fm / (om * (1.0 - NOPAT_TAX_RATE))


def _period_conversion(rows: List[Dict[str, Any]]) -> Optional[float]:
    """期间合计口径：期间自由现金流合计 ÷ 期间税后营业利润合计（避免单年扰动）。"""
    if any(r.get("fcf_margin_pct") is None or r.get("operating_margin_pct") is None for r in rows):
        return None
    nopat = sum(r["operating_margin_pct"] * (1.0 - NOPAT_TAX_RATE) * r["revenue"] for r in rows)
    return sum(r["fcf_margin_pct"] * r["revenue"] for r in rows) / nopat if nopat > 0 else None


def conversion_paths(histories: Sequence[List[Dict[str, Any]]]) -> List[Tuple[float, Tuple[float, float, float]]]:
    """(当年转化率, (第 1–3 年, 第 4–6 年, 第 7–9 年期间转化率))。"""
    out = []
    last_block_end = CONVERSION_BLOCKS[-1][1]
    for rows in histories:
        for i in range(len(rows) - last_block_end + 1):
            start = _conversion(rows[i])
            if start is None or not (CONVERSION_CLIP[0] <= start <= CONVERSION_CLIP[1]):
                continue
            later = tuple(_period_conversion(rows[i + a:i + b]) for a, b in CONVERSION_BLOCKS)
            if all(v is not None for v in later):
                out.append((start, later))
    return out


def _quantiles(values: Sequence[float]) -> Dict[str, float]:
    q = st.quantiles(values, n=4)
    return {"p25": round(q[0], 4), "p50": round(st.median(values), 4), "p75": round(q[2], 4)}


def _interp(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    if x <= xs[0]:
        return ys[0]
    if x >= xs[-1]:
        return ys[-1]
    i = bisect.bisect_right(xs, x)
    return ys[i - 1] + (ys[i] - ys[i - 1]) * (x - xs[i - 1]) / (xs[i] - xs[i - 1])


def _bucket(value: float, edges: Sequence[float]) -> int:
    return bisect.bisect_right(edges, value)


def revenue_table(pairs) -> List[Dict[str, Any]]:
    """每组：组内近 3 年增速中位数（trailing，用于组间插值）与之后 5 年实际增速分位。"""
    groups: Dict[int, List[Tuple[float, float]]] = {}
    for _, trailing, realized, _ in pairs:
        groups.setdefault(_bucket(trailing, REVENUE_EDGES), []).append((trailing, realized))
    return [
        {"trailing": round(st.median(t for t, _ in groups[k]), 4), **_quantiles([r for _, r in groups[k]]), "n": len(groups[k])}
        for k in range(len(REVENUE_EDGES) + 1)
    ]


def conversion_table(paths) -> List[Dict[str, Any]]:
    groups: Dict[int, List[Tuple[float, Tuple[float, float, float]]]] = {}
    for start, later in paths:
        groups.setdefault(_bucket(start, CONVERSION_EDGES), []).append((start, later))
    table = []
    for k in range(len(CONVERSION_EDGES) + 1):
        members = groups[k]
        blocks = [_quantiles([later[j] for _, later in members]) for j in range(len(CONVERSION_BLOCKS))]
        table.append({
            "start": round(st.median(s for s, _ in members), 4),
            "n": len(members),
            **{q: [b[q] for b in blocks] for q in ("p25", "p50", "p75")},
        })
    return table


def _old_rule_5y(trailing: float, fcf_trailing: Optional[float], terminal: float = 0.025) -> float:
    """旧规则（参数 2026-12-04.3 的营收/现金流混合增速）推出的前 5 年平均增速，用于留出检验对照。"""
    blended = trailing
    if fcf_trailing is not None:
        cap = max(0.12, max(0.0, trailing) * 2.0 + 0.06)
        blended = 0.65 * trailing + 0.35 * max(-0.15, min(cap, fcf_trailing))
    if blended < 0:
        g1, term, fade = max(-0.04, 0.6 * blended), min(terminal, 0.015), 0.22
        rates = [g1 * (1 - min(1, s * fade)) + term * min(1, s * fade) for s in range(5)]
    else:
        g1, fade = max(0.01, min(0.24, blended)), 0.10
        rates = [max(terminal + 0.005, g1 * (1 - min(1, s * fade)) + terminal * min(1, s * fade)) for s in range(5)]
    product = 1.0
    for g in rates:
        product *= 1.0 + g
    return product ** 0.2 - 1.0


def holdout_check(pairs) -> Dict[str, Any]:
    train = [p for p in pairs if p[0] <= HOLDOUT_SPLIT_YEAR]
    test = [p for p in pairs if p[0] > HOLDOUT_SPLIT_YEAR]
    train_table = revenue_table(train)
    xs, ys = [row["trailing"] for row in train_table], [row["p50"] for row in train_table]

    def summary(predict) -> Dict[str, Any]:
        errors = [predict(p) - p[2] for p in test]
        by_group: Dict[int, List[float]] = {}
        for p, e in zip(test, errors):
            by_group.setdefault(_bucket(p[1], REVENUE_EDGES), []).append(e)
        return {
            "median_bias_pp": round(st.median(errors) * 100, 2),
            "median_abs_error_pp": round(st.median(abs(e) for e in errors) * 100, 2),
            "bias_by_group_pp": [round(st.median(by_group.get(k, [0.0])) * 100, 2) for k in range(len(REVENUE_EDGES) + 1)],
        }

    return {
        "说明": f"用基准年 ≤ {HOLDOUT_SPLIT_YEAR} 的样本统计营收增速中位数，预测之后基准年的 5 年实际营收增速；偏差为预测减实际（百分点/年）。",
        "train_pairs": len(train),
        "test_pairs": len(test),
        "base_rates": summary(lambda p: _interp(p[1], xs, ys)),
        "old_rule": summary(lambda p: _old_rule_5y(p[1], p[3])),
    }


def build_table(histories) -> Dict[str, Any]:
    pairs = revenue_pairs(histories)
    paths = conversion_paths(histories)
    years = [p[0] for p in pairs]
    return {
        "version": TABLE_VERSION,
        "说明": "估值用历史规律表：同类公司（按近 3 年营收增速、当年现金转化率分组）之后的实际表现分位。由 scripts/calibrate_growth_base_rates.py 从 SEC 官方 XBRL 年报生成，勿手改。",
        "source": f"SEC EDGAR companyfacts（data/official_filings/sec/），{len(histories)} 家连续年报不少于 {MIN_YEARS} 年的公司，基准财年 {min(years)}–{max(years)}",
        "survivorship_note": "样本只含至今仍在申报的公司，退市失败的公司不在其中；“下滑后恢复”的统计偏乐观，保守情景用 25% 分位部分抵消。",
        "revenue_growth": {
            "说明": "按近 3 年营收复合增速分组（边界见 trailing_cagr_edges，共 7 组），之后 5 年实际营收复合增速的分位；按公司自身近 3 年增速在相邻两组的组内中位数（trailing）之间直线插值，避免分组边界处跳变。预测第 1–5 年按此增速，第 6–10 年直线过渡到永续增速。",
            "trailing_cagr_edges": REVENUE_EDGES,
            "next_5y_cagr": revenue_table(pairs),
        },
        "fcf_conversion": {
            "说明": "现金转化率 = 自由现金流 ÷ 税后营业利润。按当年转化率分段，统计之后各期间的期间转化率分位；预测按当年值向各期间值逐年过渡，第 9 年后保持。",
            "nopat_tax_rate": NOPAT_TAX_RATE,
            "min_operating_margin": MIN_OPERATING_MARGIN,
            "min_start_conversion": MIN_START_CONVERSION,
            "start_clip": list(CONVERSION_CLIP),
            "block_mid_years": [(a + b - 1) / 2.0 for a, b in CONVERSION_BLOCKS],
            "start_edges": CONVERSION_EDGES,
            "paths": conversion_table(paths),
        },
        "holdout_check": holdout_check(pairs),
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="从 SEC 官方历史年报生成估值用历史规律表")
    parser.add_argument("--write", action="store_true", help=f"写入 {BASE_RATES_PATH.relative_to(PROJECT_ROOT).as_posix()}")
    parser.add_argument("--write-margin-only", action="store_true", help="只更新按营业利润率分档一节，其余各节保持原样")
    args = parser.parse_args(argv)
    if args.write_margin_only:
        table = json.loads(BASE_RATES_PATH.read_text(encoding="utf-8"))
        section = build_margin_section(load_histories())
        table["revenue_growth_by_margin"] = section
        table["version"] = MARGIN_TABLE_VERSION
        text = json.dumps(table, ensure_ascii=False, indent=2)
        print(json.dumps(section, ensure_ascii=False, indent=2))
        BASE_RATES_PATH.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"已更新 {BASE_RATES_PATH.relative_to(PROJECT_ROOT).as_posix()} 的 revenue_growth_by_margin")
        return 0
    histories = load_histories()
    table = build_table(histories)
    table["revenue_growth_by_margin"] = build_margin_section(histories)
    text = json.dumps(table, ensure_ascii=False, indent=2)
    print(text)
    if args.write:
        BASE_RATES_PATH.write_text(text + "\n", encoding="utf-8", newline="\n")
        print(f"已写入 {BASE_RATES_PATH.relative_to(PROJECT_ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
