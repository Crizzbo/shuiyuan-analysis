# -*- coding: utf-8 -*-
"""收盘后流水线：全名录收盘价采集 → 市场校准 → 核心名单估值快照 → 并入日线归档 → 当日初筛与入选公司估值 → 每日研报与预测入账 → 到期对账。

由定时任务 US_CLOSE / JP_CLOSE 调用：收盘 30 分钟后起每个整点尝试一次，直到当日完成。
- 完成 = 市场校准已生成、日报要求的产物已交付且到期对账已运行（运行状态 SUCCESS）；
- 收盘价尚未公布或被限流：本次不校准，下个整点重试；
- 收盘汇总已完整、只差校准与快照：跳过采集，直接校准；
- 个别股票未生成快照（缺有效行情等数据问题，重试无益）：仍算完成，在结果中列出；
- 日线归档并入（scripts/daily_archive_merge.py）不影响运行状态：被限流时剩余量价刷新留到下次收盘后；
- 日线并入后先跑当日全市场初筛（由调度器注入），再按 scripts/screening_intake.py 为入选公司生成估值快照、
  缺官方财报的登记补数清单；两步失败都不影响运行状态，日报照常生成，只是少一节“初筛入选·估值体检”；
- 每日研报（scripts/daily_briefing_input.py）与到期对账（scripts/settle_predictions.py）在校准完成后进行，
  日报交付待完成或对账失败时记为部分完成；日报输入、已核验 PDF 和成功上传回执可重用；
- 最后按当日校准重算该市场列表页估值索引（financial_reporting/screener_valuation_indexer.py），
  失败不影响运行状态，旧规则记录在列表页不出数，留到下次收盘后重算。
所有结果只追加写入 data/，不覆盖历史文件。
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from finance_tools.governance_and_pipeline.concurrent_sheets_quote_collector import (  # noqa: E402
    REPLENISHMENT_UNIVERSE,
    ConcurrentSheetsQuoteCollector,
)
from finance_tools.governance_and_pipeline.append_only_store import read_json_or_none  # noqa: E402
from finance_tools.governance_and_pipeline.market_close_store import close_root  # noqa: E402
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine  # noqa: E402

RETRY_HOURS = 18  # 收盘后多少小时内仍按整点重试（覆盖到下一个开盘前）
# 快照名单：核心名单中的个股；宽基与行业基金、指数与汇率不做公司估值
SNAPSHOT_EXCLUDED_CATEGORIES = frozenset({"core_etfs", "macro_sentiment"})


def snapshot_tickers(market: str) -> List[str]:
    return sorted(
        code for code, meta in REPLENISHMENT_UNIVERSE.items()
        if meta.get("market") == market and meta.get("category") not in SNAPSHOT_EXCLUDED_CATEGORIES
    )


def close_slot(market: str, now: datetime) -> Optional[Tuple[str, str]]:
    """此刻是否该尝试收盘后流水线：返回 (目标交易日, 槽位)；盘中、收盘未满 30 分钟或已超重试窗口返回 None。

    槽位按“交易日 + 当地整点”区分，同一小时只排一次，失败后下个整点自然重试。
    """
    status = ExchangeCalendarEngine.get_session_status(market, now)
    if status.is_today_trading_day and status.session_phase in ("REGULAR_TRADING", "LUNCH_BREAK"):
        return None
    day = status.target_trading_day
    close_utc = ConcurrentSheetsQuoteCollector.session_close_utc(market, day)
    if not (close_utc + timedelta(minutes=ConcurrentSheetsQuoteCollector.CLOSE_SETTLE_MINUTES) <= now < close_utc + timedelta(hours=RETRY_HOURS)):
        return None
    local_hour = now.astimezone(ExchangeCalendarEngine.get_market_tz(market)).strftime("%Y-%m-%dT%H")
    return day, f"{day}@{local_hour}"


def complete_close_file(data_dir: Path, market: str, day: str) -> Optional[Path]:
    """该交易日最新一份收盘汇总；采集被中止（限流、额度耗尽）的不算完整。"""
    day_dir = close_root(data_dir) / day
    files = sorted(day_dir.glob(f"{market}__*.json")) if day_dir.is_dir() else []
    if not files:
        return None
    latest = read_json_or_none(files[-1])  # 读不出的文件（旧版写了一半）不算完整，重新采集
    if latest is None or latest.get("stop_reason"):
        return None
    return files[-1]


def run_close_pipeline(
    market: str,
    *,
    data_dir: Path,
    now: Optional[datetime] = None,
    collect: Optional[Callable[..., Tuple[Dict[str, Any], Path]]] = None,
    rebuild: Optional[Callable[..., Dict[str, Any]]] = None,
    service_factory: Optional[Callable[[], Any]] = None,
    merge_archive: Optional[Callable[..., Dict[str, Any]]] = None,
    publish_briefing: Optional[Callable[..., Dict[str, Any]]] = None,
    settle: Optional[Callable[[str], Dict[str, Any]]] = None,
    refresh_index: Optional[Callable[..., Dict[str, Any]]] = None,
    screen: Optional[Callable[[], Tuple[str, Dict[str, Any]]]] = None,
    intake_runner: Optional[Callable[..., Dict[str, Any]]] = None,
    progress: Callable[[str], None] = lambda _msg: None,
) -> Tuple[str, Dict[str, Any]]:
    """返回 (运行状态, 结果)；运行状态为 SUCCESS / PARTIAL_SUCCESS / BLOCKED。"""
    from scripts.collect_market_close import SessionOpenError, collect_market_close

    now = now or datetime.now(timezone.utc)
    collect = collect or collect_market_close
    if rebuild is None:
        from scripts.build_analysis_snapshots import rebuild_market as rebuild
    if service_factory is None:
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService as service_factory
    if merge_archive is None:
        from scripts.daily_archive_merge import merge_close_into_archive as merge_archive
    if publish_briefing is None:
        from scripts.daily_briefing_input import publish_daily_briefing as publish_briefing
    if settle is None:
        settle = _settle_with_project_ledger
    if refresh_index is None:
        from financial_reporting.screener_valuation_indexer import build_screener_valuation_index as refresh_index

    day = ExchangeCalendarEngine.get_session_status(market, now).target_trading_day
    result: Dict[str, Any] = {"market": market, "trading_date": day}
    close_path = complete_close_file(data_dir, market, day)
    if close_path is None:
        try:
            payload, close_path = collect(market, data_dir=data_dir, now=now, progress=progress)
        except SessionOpenError as exc:
            return "BLOCKED", {**result, "message": f"{exc}；下个整点重试"}
        result.update(collected=payload["collected"], requested=payload["requested"], failed=len(payload["failed"]),
                      close_file=close_path.name)
        if payload["stop_reason"]:
            return "PARTIAL_SUCCESS", {
                **result,
                "message": f"{market} {day} 收盘价采集中止（{payload['stop_reason']}），已取得 {payload['collected']} 只；暂不校准，下个整点重试",
            }
        collected_msg = f"收盘价 {payload['collected']}/{payload['requested']} 只"
    else:
        collected_msg = "收盘汇总已存在，跳过采集"
        payload = json.loads(close_path.read_text(encoding="utf-8"))
    result["close_file"] = close_path.name

    svc = service_factory()
    summary = rebuild(svc, market, snapshot_tickers(market), progress=progress)
    cal = summary["calibration"]
    result.update(calibration=cal, snapshots=len(summary["snapshots"]), snapshot_failed=summary["failed"])

    from scripts.daily_archive_merge import archive_message

    archive = merge_archive(market, payload, progress=progress)
    result["daily_archive"] = archive
    if cal is None:
        return "PARTIAL_SUCCESS", {**result, "message": f"{market} {day} {collected_msg}；市场校准未生成，下个整点重试；{archive_message(archive)}"}
    message = (
        f"{market} {day} {collected_msg}；市场校准 {cal['status']}（官方财报成分股 {cal['constituents']} 家）；"
        f"估值快照 {len(summary['snapshots'])} 只" + (f"，未生成 {len(summary['failed'])} 只" if summary["failed"] else "")
        + f"；{archive_message(archive)}"
    )

    from scripts.settle_predictions import settlement_message

    intake = _screen_and_intake(market, day, svc=svc, data_dir=data_dir, screen=screen, intake_runner=intake_runner,
                                progress=progress, result=result)
    if intake is not None:
        message += f"；{intake['message']}"
    try:
        progress(f"{market} {day} 生成每日研报并记入预测账本")
        extra = {"intake": intake} if intake and intake.get("selected") else {}
        briefing = publish_briefing(market, day, svc=svc, data_dir=data_dir, now=now, **extra)
        result["briefing"] = briefing
        progress(f"{market} 预测账本到期对账")
        settlement = settle(market)
    except Exception as exc:  # 定时任务边界：如实记录失败原因，下个整点重试
        return "PARTIAL_SUCCESS", {**result, "message": f"{message}；日报或对账失败（{type(exc).__name__}: {exc}），下个整点重试"}
    result["settlement"] = settlement
    progress(f"{market} 重算列表页估值索引")
    try:
        index = refresh_index(svc, market=market)
        index_msg = f"列表页估值索引重算 {index['updated']} 只"
    except Exception as exc:  # 不影响完成状态：旧规则记录在列表页不出数，下次收盘后再算
        index = {"error": f"{type(exc).__name__}: {exc}"}
        index_msg = f"列表页估值索引重算失败（{index['error']}），下次收盘后再算"
    result["valuation_index"] = index
    delivery_complete = briefing["status"] == "SUCCESS"
    return ("SUCCESS" if delivery_complete else "PARTIAL_SUCCESS"), {
        **result,
        "message": (
            f"{message}；日报推荐 {len(briefing['cards'])} 只、入账 {briefing['ledger_entries']} 条；{settlement_message(settlement)}；{index_msg}"
            + ("" if delivery_complete else "；日报交付待完成，下个整点重试")
        ),
    }


def _screen_and_intake(market: str, day: str, *, svc: Any, data_dir: Path,
                       screen: Optional[Callable[[], Tuple[str, Dict[str, Any]]]],
                       intake_runner: Optional[Callable[..., Dict[str, Any]]],
                       progress: Callable[[str], None], result: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """当日初筛 → 入选公司估值；任一步失败只记录原因，返回 None 时日报不出“初筛入选”一节。"""
    from scripts.daily_briefing_input import load_params
    from scripts.screening_intake import intake_message, run_intake

    if screen is not None:
        progress(f"{market} {day} 全市场初筛")
        try:
            status, res = screen()
            result["screening"] = {"status": status, "message": res.get("message")}
        except Exception as exc:  # 定时任务边界：初筛失败不拦日报
            result["screening"] = {"status": "FAILED", "message": f"{type(exc).__name__}: {exc}"}
    try:
        intake = (intake_runner or run_intake)(svc, market, day, data_dir=data_dir, params=load_params(), progress=progress)
    except Exception as exc:  # 定时任务边界：入选估值失败不拦日报
        result["intake"] = {"error": f"{type(exc).__name__}: {exc}"}
        return None
    intake["message"] = intake_message(intake)
    result["intake"] = {k: intake.get(k) for k in ("selected", "has_filing", "needs_filing", "snapshots_written",
                                                    "snapshots_failed", "skipped", "message")}
    return intake


def _settle_with_project_ledger(market: str) -> Dict[str, Any]:
    from financial_core.engines.prediction_ledger import PredictionLedger
    from scripts.daily_briefing_input import load_params
    from scripts.settle_predictions import (
        archive_series_loader, screening_origin_loader, settle_market, unverified_filing_loader,
    )

    return settle_market(PredictionLedger(), market, series=archive_series_loader(), params=load_params(),
                         unverified=unverified_filing_loader(), origins=screening_origin_loader())
