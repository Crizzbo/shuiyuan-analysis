# -*- coding: utf-8 -*-
"""初筛入选名单：把当日全市场初筛选出的公司接入估值。

为什么需要：初筛每天从上万只股票里选出买点就绪与观察池公司，但估值快照只做固定核心名单，
选出来的公司没有估值、不进日报——“选出来的不分析，分析的不是选出来的”。本模块按规则从初筛结果中
挑出值得估值的公司，交给收盘后流水线生成快照，日报在“初筛入选·估值体检”一节逐只说明趋势与估值是否一致。

规则（参数见 config/daily_briefing_params.json 的 screening_intake，新增门槛只改配置）：
1. 只取日线截至当日的初筛结果（日线没更新到当日的，趋势判断用的是旧数据）；
2. 基金不做公司估值；核心名单内的公司已在推荐卡与账本中，不重复；
3. 美股只取纽交所/纳斯达克挂牌的公司（场外与其他交易场所排除）；股价与 50 日平均成交额须达到门槛；
4. 买点就绪的优先；观察池只取相对强度达标的，按现价离突破价由近到远排（越近越接近可操作的买点），合计不超过上限；
5. 有官方财报的生成估值；没有的列入浏览器补数清单，不估值、不编造。
select_intake / split_by_filing / load_intake 只读；run_intake 供收盘后流水线调用，写估值快照与补数清单（均只追加）。不联网。
"""

from __future__ import annotations

from collections import Counter
import json
from pathlib import Path
import sys
from typing import Any, Callable, Dict, Iterable, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

PIVOT_READY = "Stage_2_Pivot_Ready"
STAGE_ZH = {PIVOT_READY: "买点就绪", "Watchlist_Forming": "观察池"}

SKIP_STALE = "日线未更新到当日"
SKIP_FUND = "基金不做公司估值"
SKIP_CORE = "已在核心名单"
SKIP_NOT_LISTED = "未在纽交所或纳斯达克挂牌"
SKIP_PRICE = "股价低于门槛"
SKIP_TURNOVER = "日均成交额不足"
SKIP_WEAK_RS = "相对强度不足"
SKIP_OVER_LIMIT = "超出当日名额"
ORIGIN = "SCREENING_INTAKE"  # 账本复盘记录里的来源标记：初筛入选


def _turnover(row: Dict[str, Any]) -> float:
    return float(row.get("latest_price") or 0.0) * float(row.get("avg_vol_50d") or 0.0)


def _distance_to_pivot(row: Dict[str, Any]) -> float:
    """现价离突破价的距离（比例，取绝对值）；缺突破价排到最后。"""
    price, pivot = float(row.get("latest_price") or 0.0), row.get("pivot_price")
    return abs(float(pivot) / price - 1.0) if pivot and price > 0 else float("inf")


def _skip_reason(row: Dict[str, Any], market: str, day: str, *, listing: Dict[str, Dict[str, Any]],
                 core: Iterable[str], params: Dict[str, Any]) -> Optional[str]:
    """不入选的原因；None 表示通过门槛。"""
    if row.get("input_last_date") != day:
        return SKIP_STALE
    if row.get("asset_category") in params["excluded_asset_categories"]:
        return SKIP_FUND
    if row["ticker"] in core:
        return SKIP_CORE
    if market == "US" and not set((listing.get(row["ticker"]) or {}).get("exchanges") or []) & set(params["us_listed_exchanges"]):
        return SKIP_NOT_LISTED
    if float(row.get("latest_price") or 0.0) < params["min_price"][market]:
        return SKIP_PRICE
    if _turnover(row) < params["min_avg_daily_turnover"][market]:
        return SKIP_TURNOVER
    return None


def select_intake(screening: Dict[str, Any], market: str, day: str, *, listing: Dict[str, Dict[str, Any]],
                  core: Iterable[str], params: Dict[str, Any]) -> Dict[str, Any]:
    """按规则从当日初筛结果中选出要估值的公司（纯函数）。"""
    core = set(core)
    rows = [r for r in (screening.get("pivot_ready_candidates") or []) + (screening.get("watchlist_candidates") or [])
            if r.get("market") == market]
    skipped: Counter = Counter()
    passed: List[Dict[str, Any]] = []
    for row in rows:
        reason = _skip_reason(row, market, day, listing=listing, core=core, params=params)
        if reason:
            skipped[reason] += 1
        else:
            passed.append(row)
    all_pivots = [r for r in passed if r.get("decision_action") == PIVOT_READY]
    strong = [r for r in passed if r.get("decision_action") != PIVOT_READY and float(r.get("rs_rank") or 0.0) >= params["min_rs_rank"]]
    weak = len(passed) - len(all_pivots) - len(strong)
    if weak:
        skipped[SKIP_WEAK_RS] += weak
    strong.sort(key=lambda r: (_distance_to_pivot(r), -float(r.get("rs_rank") or 0.0)))
    pivots = all_pivots[: params["max_names"]]
    watch = strong[: max(0, min(params["max_watchlist"], params["max_names"] - len(pivots)))]
    over = len(all_pivots) + len(strong) - len(pivots) - len(watch)
    if over:
        skipped[SKIP_OVER_LIMIT] += over
    by_company: Dict[str, List[str]] = {}
    for t, rec in listing.items():
        if rec.get("cik") is not None:
            by_company.setdefault(str(rec["cik"]), []).append(t)
    selected = [
        {
            "ticker": r["ticker"],
            "company_name": r.get("company_name") or r["ticker"],
            "stage": r.get("decision_action"),
            "stage_zh": STAGE_ZH.get(r.get("decision_action"), "观察池"),
            "latest_price": r.get("latest_price"),
            "pivot_price": r.get("pivot_price"),
            "rs_rank": r.get("rs_rank"),
            "input_last_date": r.get("input_last_date"),
            # 同一家公司的其他交易代码（不同股份类别或跟踪股）：估值按全公司股本，跟踪股的每股价值不可直接比
            "sibling_tickers": sorted(set(by_company.get(str((listing.get(r["ticker"]) or {}).get("cik")), [])) - {r["ticker"]}),
        }
        for r in pivots + watch
    ]
    return {"market": market, "trading_date": day, "selected": selected, "skipped": dict(skipped)}


def split_by_filing(selected: List[Dict[str, Any]], market: str, *, listing: Dict[str, Dict[str, Any]],
                    filings_dir: Path) -> Dict[str, List[str]]:
    """有官方财报的去估值；没有的列入补数清单。日股目前没有官方财报归档，全部待补。"""
    out: Dict[str, List[str]] = {"has_filing": [], "needs_filing": []}
    for pick in selected:
        cik = (listing.get(pick["ticker"]) or {}).get("cik")
        ok = market == "US" and cik is not None and (filings_dir / f"CIK{int(cik):010d}.json").is_file()
        out["has_filing" if ok else "needs_filing"].append(pick["ticker"])
    return out


def load_intake(data_dir: Path, market: str, day: str, params: Dict[str, Any]) -> Dict[str, Any]:
    """读当日初筛结果、SEC 登记底账与核心名单，给出入选名单及财报覆盖情况（只读）。"""
    from financial_reporting.terminal_mixins._common import sec_listing_registry
    from scripts.market_close_pipeline import snapshot_tickers

    path = Path(data_dir) / "screening" / "qualified_candidates.json"
    screening = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
    listing = sec_listing_registry(Path(data_dir))
    intake = select_intake(screening, market, day, listing=listing, core=snapshot_tickers(market),
                           params=params["screening_intake"])
    intake.update(split_by_filing(intake["selected"], market, listing=listing,
                                  filings_dir=Path(data_dir) / "official_filings" / "sec"))
    intake["screening_run_id"] = screening.get("screening_run_id")
    return intake


def run_intake(svc: Any, market: str, day: str, *, data_dir: Path, params: Dict[str, Any],
               progress: Callable[[str], None] = lambda _msg: None,
               gap_manifest_path: Optional[Path] = None) -> Dict[str, Any]:
    """收盘后流水线调用：选出入选公司，为有官方财报的写当日估值快照，缺财报的登记浏览器补数清单。"""
    from financial_reporting.analysis_snapshot import build_snapshot, write_snapshot
    from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
    from financial_reporting.terminal_mixins._common import sec_listing_registry

    data_dir = Path(data_dir)
    intake = load_intake(data_dir, market, day, params)
    written: List[str] = []
    failed: Dict[str, str] = {}
    for ticker in intake["has_filing"]:
        snap = build_snapshot(svc, ticker)
        if snap.get("trading_date") != day:
            failed[ticker] = f"行情交易日 {snap.get('trading_date')} 不是 {day}"
            continue
        try:
            write_snapshot(data_dir, snap)
        except ValueError as exc:
            failed[ticker] = str(exc)
            continue
        written.append(ticker)
    if intake["needs_filing"]:
        listing = sec_listing_registry(data_dir)
        names = {p["ticker"]: p["company_name"] for p in intake["selected"]}
        UnifiedDataCollectionGateway.generate_replenishment_gap_manifest(
            [{"ticker": t, "market": market, "company_name": names.get(t, t), "cik": (listing.get(t) or {}).get("cik") or "",
              "jpx_code": t if market == "JP" else ""} for t in intake["needs_filing"]],
            output_path=gap_manifest_path or data_dir / "browser-search" / "replenishment_tasks.json",
        )
    intake.update(snapshots_written=written, snapshots_failed=failed)
    progress(intake_message(intake))
    return intake


def intake_message(intake: Dict[str, Any]) -> str:
    text = f"初筛入选 {len(intake['selected'])} 只，估值快照 {len(intake.get('snapshots_written') or [])} 只"
    if intake.get("snapshots_failed"):
        text += f"、未生成 {len(intake['snapshots_failed'])} 只"
    if intake.get("needs_filing"):
        text += f"，缺官方财报 {len(intake['needs_filing'])} 只已登记补数清单"
    return text
