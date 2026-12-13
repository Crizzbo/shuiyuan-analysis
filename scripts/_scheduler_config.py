"""终端任务队列。SQLite 保留每次运行，工作线程与浏览器连接独立。"""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import logging
import math
from pathlib import Path
import re
import sqlite3
from statistics import fmean
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
import uuid
from zoneinfo import ZoneInfo

from data_ingestion.core import Archive, encode, project_path
from finance_tools.events_and_verification.event_radar_collector import EventRadarCollector, RadarDatabaseManager
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.market_reconciliation_engine import MarketReconciliationEngine
from financial_core.engines.universe_filter_engine import (
    classify_jp_ticker,
    classify_us_ticker,
    to_yahoo_symbol,
)
from scripts.ingest_data import read, run_plan

PROJECT_ROOT = Path(__file__).resolve().parent.parent

TOKYO = timezone(timedelta(hours=9))
NEW_YORK = ZoneInfo("America/New_York")
MARKET_SESSIONS = {"US": (NEW_YORK, 800, 930), "JP": (TOKYO, 730, 900)}
TASKS = {
    "QUOTE_COLLECT": ("实时行情与公开报价批量同步", "每小时自动与日线联动"),
    "FULL_UNIVERSE_COLLECT": ("美日万家标的分批轮询全覆盖", "每小时活跃股 20x 批量轮询（断点续传）"),
    "US_DAILY": ("美股全市场盘前日线与宏观", "工作日 08:00（纽约）"),
    "JP_DAILY": ("日股全市场盘前日线", "工作日 07:30（东京）"),
    "US_BRIEFING": ("美股收盘日报", "随收盘后流水线自动生成；此处手动补跑"),
    "JP_BRIEFING": ("日股收盘日报", "随收盘后流水线自动生成；此处手动补跑"),
    "US_CLOSE": ("美股全盘收盘价、估值校准与每日研报", "收盘 30 分钟后起每个整点，直到当日完成"),
    "JP_CLOSE": ("日股全盘收盘价、估值校准与每日研报", "收盘 30 分钟后起每个整点，直到当日完成"),
    "OFFICIAL_NEWS": ("官方财经资讯", "每小时"),
    "STOCK_SCREENING": ("股票收集与形态初筛", "周二至周六 08:00 JST"),
    "INDICATOR_UPDATE": ("金融指标与市场宽度计算", "每小时"),
    "FINANCE_CALC": ("个股三表核对与财务指标", "手动"),
    "LOCAL_AUDIT": ("本地数据与账本核验", "手动"),
    "INCREMENTAL_COLLECT": ("官方监管补数与档案增量归档", "每小时扫描补数队列"),
    "STOCK_DOSSIER_COLLECT": ("指定个股全维度数据拉取与平账核对", "支持单票精准补采"),
}
START_COLLECTION_TASKS = ("US_DAILY", "JP_DAILY", "OFFICIAL_NEWS")
COLLECTION_TASKS = (*START_COLLECTION_TASKS, "QUOTE_COLLECT", "FULL_UNIVERSE_COLLECT", "INCREMENTAL_COLLECT", "STOCK_DOSSIER_COLLECT")
AUTOMATIC_TASKS = {*START_COLLECTION_TASKS, "QUOTE_COLLECT", "FULL_UNIVERSE_COLLECT", "STOCK_SCREENING", "INDICATOR_UPDATE", "INCREMENTAL_COLLECT", "US_CLOSE", "JP_CLOSE"}

TASK_METADATA = {
    "QUOTE_COLLECT": {
        "dimension": "PRICE",
        "dimension_name": "最新行情与时效核验",
        "description": "拉取最新行情报价与时效门禁核验",
        "serves_stock_analysis": "为个股 DCF 估值走廊提供现价锚与安全边际基准",
    },
    "FULL_UNIVERSE_COLLECT": {
        "dimension": "PRICE_FULL",
        "dimension_name": "全盘万家企业流式行情",
        "description": "流式分批并发采集全量 14,897 家美日上市主体最新行情并断点续传",
        "serves_stock_analysis": "为全市场万家上市公司提供权威行情报价与时效门禁基准",
    },
    "US_CLOSE": {
        "dimension": "PRICE_CLOSE",
        "dimension_name": "美股全盘收盘价",
        "description": "收盘价公布后采集美股全名录常规时段收盘价，写成当日汇总文件，再生成市场校准与核心个股估值快照",
        "serves_stock_analysis": "为全市场估值提供当日收盘价，并反推市场整体要求的回报率",
    },
    "JP_CLOSE": {
        "dimension": "PRICE_CLOSE",
        "dimension_name": "日股全盘收盘价",
        "description": "东证收盘价公布后采集全名录收盘价，写成当日汇总文件，再生成市场校准与核心个股估值快照",
        "serves_stock_analysis": "为全市场估值提供当日收盘价，并反推市场整体要求的回报率",
    },
    "FINANCE_CALC": {
        "dimension": "FINANCIALS",
        "dimension_name": "官方三表底稿与平账",
        "description": "从 SEC 10-K / 决算短信提取三表事实并执行刚性平账自检",
        "serves_stock_analysis": "提供自由现金流 (FCF)、净负债、资产负债表刚性平衡底账",
    },
    "US_DAILY": {
        "dimension": "OHLCV",
        "dimension_name": "美股日线价量时序",
        "description": "拉取美股标的过去 250 天历史日线与成交量",
        "serves_stock_analysis": "计算 50/150/200 日均线、52 周高低点与成交量萎缩度",
    },
    "JP_DAILY": {
        "dimension": "OHLCV",
        "dimension_name": "日股日线价量时序",
        "description": "拉取东证标的过去 250 天历史日线与成交额",
        "serves_stock_analysis": "计算日股标的移动均线与主升浪趋势广度",
    },
    "STOCK_SCREENING": {
        "dimension": "SEPA",
        "dimension_name": "SEPA与VCP初筛",
        "description": "纯本地 0-Token 物理扫描波幅收缩比例与买点枢轴",
        "serves_stock_analysis": "识别处于第二阶段主升浪且 VCP 波动收缩至临界点的标的",
    },
    "INDICATOR_UPDATE": {
        "dimension": "MACRO_RATE",
        "dimension_name": "宏观无风险利率与WACC",
        "description": "更新 10Y 美债收益率、JGB 利率、利差与汇率中枢",
        "serves_stock_analysis": "测算标的专属 WACC 资本成本与多阶段折现率基准",
    },
    "OFFICIAL_NEWS": {
        "dimension": "NEWS_EVENTS",
        "dimension_name": "突发事件与因果推演",
        "description": "分时抓取官方监管与突发事件并提炼入事件雷达",
        "serves_stock_analysis": "测算监管与地缘突发事件对个股营运利润 ΔEBIT 与 ΔEPS 的因果冲击",
    },
    "INCREMENTAL_COLLECT": {
        "dimension": "DOSSIER",
        "dimension_name": "微观商业与供应链档案",
        "description": "官方监管补数与供应链集中度、护城河深度档案归档",
        "serves_stock_analysis": "补充标的上下游供应商集中度、库存周期 DIO 与商业模式",
    },
    "LOCAL_AUDIT": {
        "dimension": "AUDIT",
        "dimension_name": "底账审计与账本验签",
        "description": "全盘数据平账断言与 SHA-256 密码学不可篡改预测账本验签",
        "serves_stock_analysis": "确保所有研判底账具备买方机构级证据置信度",
    },
    "STOCK_DOSSIER_COLLECT": {
        "dimension": "TARGET_COLLECT",
        "dimension_name": "指定单票全维度采集",
        "description": "输入股票代码，一键启动该标的专属的行情、三表、DCF、事件全量拉取",
        "serves_stock_analysis": "为指定个股一站式补齐所有分析所需数据并完成自动估值",
    },
}
REFRESH_DOMAINS_PATH = PROJECT_ROOT / "config" / "terminal_refresh_domains.json"


def refresh_domains(task: str) -> Optional[List[str]]:
    """任务完成后哪类数据变了（推送给前端，各页按需刷新）；查不到返回 None，前端按全部数据处理。"""
    cfg = json.loads(REFRESH_DOMAINS_PATH.read_text(encoding="utf-8"))
    dimension = TASK_METADATA.get(task, {}).get("dimension")
    return cfg["dimension_domains"].get(dimension) or cfg["task_domains"].get(task)


BENCHMARKS = {
    "US": ("SPY", "QQQ", "DIA", "IWM", "SMH", "^VIX"),
    "JP": ("1306.T", "^N225"),
}

_UNIVERSE_CODES_CACHE: Dict[str, Tuple[int, List[str]]] = {}


def market_symbols(market):
    """按交易代码去重。保留原代码作为日志和归档索引（带 mtime 缓存）."""
    rel = "data/universe/sec_company_tickers.json" if market == "US" else "data/universe/jpx_company_tickers.json"
    fp = project_path(rel)
    try:
        mtime = fp.stat().st_mtime_ns
    except OSError:
        mtime = 0
    cached = _UNIVERSE_CODES_CACHE.get(market)
    if cached and cached[0] == mtime:
        return cached[1]
    if market == "US":
        rows = read(rel).values()
        codes = (str(row.get("ticker") or "").strip().upper() for row in rows)
    else:
        rows = read(rel)
        codes = (str(row.get("code") or row.get("ticker") or "").strip().upper().removeprefix("TYO:")
                 for row in rows)
    res = sorted(set(codes) - {""})
    _UNIVERSE_CODES_CACHE[market] = (mtime, res)
    return res


def provider_symbol(market, code):
    if market == "JP":
        return f"{code}.T" if re.fullmatch(r"[0-9A-Z]{4}", code) else None
    return code.replace(".", "-") if re.fullmatch(r"[A-Z0-9]+(?:[.-][A-Z0-9]+)*", code) else None


def utc_now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def due_slots(now):
    """在各市场当地盘前窗口补跑，交易日期按各市场当地日期去重。"""
    local = now.astimezone(TOKYO)
    # 每日研报已并入收盘后流水线（US_CLOSE / JP_CLOSE），US_BRIEFING / JP_BRIEFING 只供手动补跑
    yield "OFFICIAL_NEWS", local.strftime("%Y-%m-%dT%H")
    for market, (zone, start, end) in MARKET_SESSIONS.items():
        session = now.astimezone(zone)
        clock = session.hour * 100 + session.minute
        if session.weekday() < 5 and start <= clock < end and ExchangeCalendarEngine.is_trading_day(market, session.date()):
            yield f"{market}_DAILY", session.date().isoformat()
    if 1 <= local.weekday() <= 5 and local.hour >= 8:
        yield "STOCK_SCREENING", local.date().isoformat()
    yield "INDICATOR_UPDATE", local.strftime("%Y-%m-%dT%H")
    yield "INCREMENTAL_COLLECT", local.strftime("%Y-%m-%dT%H")
    yield "QUOTE_COLLECT", local.strftime("%Y-%m-%dT%H")
    yield "FULL_UNIVERSE_COLLECT", local.strftime("%Y-%m-%dT%H")
    yield from close_slots(now)


def close_slots(now):
    """收盘后流水线：收盘 30 分钟后起每个当地整点一个槽，失败自然在下个整点重试（当日是否已完成由排队方核对）。"""
    from scripts.market_close_pipeline import close_slot

    for market in ("US", "JP"):
        hit = close_slot(market, now)
        if hit:
            yield f"{market}_CLOSE", hit[1]


def briefing_slots(now):
    """deprecated：日报已由收盘后流水线生成，本函数不再参与自动排队；保留供手动补跑时推算目标交易日。

    东京定时槽映射至对应市场的交易日期，收盘后重启可补跑同一槽。"""
    local = now.astimezone(TOKYO)
    for market, hour, day in (("US", 7, local.date() - timedelta(days=1)), ("JP", 16, local.date())):
        if local.hour >= hour and ExchangeCalendarEngine.is_trading_day(market, day):
            yield f"{market}_BRIEFING", day.isoformat()


def catchup_daily_slots(now):
    """跨时段自动补偿归档：服务在任意时间运行，只要最新闭市交易日未补齐核心日线即自动入队。"""
    target_days = {}
    for market, (zone, _start, _end) in MARKET_SESSIONS.items():
        session = now.astimezone(zone)
        target_day = ExchangeCalendarEngine.resolve_target_trading_day(market, session).isoformat()
        target_days[market] = target_day
        yield f"{market}_DAILY", f"sync:{target_day}"
    # 每小时行情由 due_slots 的整点槽负责（服务运行时每小时无条件入队），此处不再重复生成 sync 槽，避免每小时双触发、消耗双倍额度
    yield "STOCK_SCREENING", f"sync:{target_days.get('US', '')}_{target_days.get('JP', '')}"


