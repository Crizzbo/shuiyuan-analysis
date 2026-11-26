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
AUTOMATIC_TASKS = {*START_COLLECTION_TASKS, "QUOTE_COLLECT", "FULL_UNIVERSE_COLLECT", "STOCK_SCREENING", "INDICATOR_UPDATE", "INCREMENTAL_COLLECT"}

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
BENCHMARKS = {
    "US": ("SPY", "QQQ", "IWM", "^VIX"),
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


def catchup_daily_slots(now):
    """跨时段自动补偿归档：服务在任意时间运行，只要最新闭市交易日未补齐核心日线即自动入队。"""
    for market, (zone, _start, _end) in MARKET_SESSIONS.items():
        session = now.astimezone(zone)
        target_day = ExchangeCalendarEngine.resolve_target_trading_day(market, session).isoformat()
        yield f"{market}_DAILY", f"sync:{target_day}"
    yield "QUOTE_COLLECT", f"sync:{now.astimezone(TOKYO).strftime('%Y-%m-%dT%H')}"


class TerminalScheduler:
    def __init__(self, state_dir, audit, scheduled=True, handlers=None, on_status_change=None):
        self.path = Path(state_dir) / "queue.sqlite3"
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.scheduled = scheduled
        self.audit = audit
        self.on_status_change = on_status_change
        self.handlers = handlers or {task: self._execute for task in TASKS}
        self.stopping = threading.Event()
        self.wake = threading.Event()
        self.thread = None
        self.leader = None
        self._archive_version = 0
        self._archives_cache: Optional[Tuple[Tuple[int, int, float], List[Dict[str, Any]]]] = None
        self._recon_cache: Dict[Tuple[str, str], Tuple[Tuple[int, int, float], Dict[str, Any]]] = {}
        self._snapshot_cache: Optional[Tuple[int, float, Dict[str, Any]]] = None
        with self._connect() as conn:
            try:
                conn.execute("PRAGMA journal_mode=WAL")
                conn.execute("PRAGMA synchronous=NORMAL")
            except sqlite3.OperationalError:
                pass
            conn.executescript("""
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY, task TEXT NOT NULL, slot TEXT,
                    trigger TEXT NOT NULL, status TEXT NOT NULL, created_at TEXT NOT NULL,
                    started_at TEXT, finished_at TEXT, result TEXT, UNIQUE(task, slot)
                );
                CREATE TABLE IF NOT EXISTS settings (task TEXT PRIMARY KEY, enabled INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS task_log (
                    id INTEGER PRIMARY KEY, timestamp TEXT NOT NULL, run_id TEXT,
                    task TEXT NOT NULL, status TEXT NOT NULL, level TEXT NOT NULL,
                    message TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS checkpoints (
                    run_id TEXT NOT NULL, job_id TEXT NOT NULL, result TEXT NOT NULL,
                    PRIMARY KEY(run_id, job_id)
                );
                CREATE TABLE IF NOT EXISTS market_cursor (
                    market TEXT PRIMARY KEY, last_symbol TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS market_archive (
                    market TEXT NOT NULL, symbol TEXT NOT NULL, result TEXT NOT NULL,
                    PRIMARY KEY(market, symbol)
                );
            """)
            conn.executemany("INSERT OR IGNORE INTO settings VALUES (?, 1)", [(task,) for task in TASKS])
            conn.execute("INSERT OR IGNORE INTO settings VALUES ('__automatic__', 1)")
        self._backfill_archive_vol_ratio()
        self._prune_oversized_run_results()

    def _log(self, conn, task, status, message, run_id=None):
        level = {"FAILED": "ERROR", "BLOCKED": "WARN", "PARTIAL_SUCCESS": "WARN"}.get(status, "INFO")
        conn.execute("INSERT INTO task_log(timestamp,run_id,task,status,level,message) VALUES (?,?,?,?,?,?)",
                     (utc_now(), run_id, task, status, level, message))

    @staticmethod
    def _task_to_module(task: Optional[str]) -> str:
        t = (task or "").upper()
        if "NEWS" in t:
            return "event_radar"
        if "DAILY" in t or "QUOTE" in t:
            return "market_quotes"
        if "SCREENING" in t:
            return "screening_engine"
        if "INDICATOR" in t:
            return "indicators_engine"
        if "FINANCE" in t:
            return "finance_engine"
        if "AUDIT" in t:
            return "audit_ledger"
        return "terminal_scheduler"

    def logs(self, level, query, limit):
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM task_log WHERE (?='ALL' OR level=?) "
                "AND instr(lower(message || ' ' || task || ' ' || coalesce(run_id,'')), ?) > 0 "
                "ORDER BY id DESC LIMIT ?", (level, level, query, limit),
            ).fetchall()
        return [{"log_id": f"task-{row['id']}", "timestamp": row["timestamp"],
                 "module": self._task_to_module(row["task"]),
                 "level": row["level"], "run_id": row["run_id"], "message": row["message"],
                 "task": row["task"], "status": row["status"]} for row in rows]

    def _notify(self, run_id, task, status, result):
        if self.on_status_change:
            try:
                self.on_status_change(run_id, task, status, result)
            except Exception:
                logging.getLogger(__name__).exception("任务状态推送失败：%s", run_id)

    @contextmanager
    def _connect(self):
        with closing(sqlite3.connect(self.path, timeout=30.0)) as conn, conn:
            conn.row_factory = sqlite3.Row
            try:
                conn.execute("PRAGMA busy_timeout=30000")
            except sqlite3.OperationalError:
                pass
            yield conn

    def start(self):
        # 单执行器跨进程互斥。锁库与队列分开，HTTP 仍可读写运行记录。
        if self.thread is not None:
            return
        lock = sqlite3.connect(self.path.with_name("executor.sqlite3"), timeout=0)
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError:
            lock.close()
            raise RuntimeError("已有终端调度器正在运行") from None
        self.leader = lock
        with self._connect() as conn:
            for row in conn.execute("SELECT run_id, task FROM runs WHERE status='RUNNING'"):
                self._log(conn, row["task"], "QUEUED", "服务重启，任务已重新排队", row["run_id"])
            conn.execute("UPDATE runs SET status='QUEUED', started_at=NULL WHERE status='RUNNING'")
            for row in conn.execute(
                "SELECT run_id, task FROM runs WHERE status='FAILED' AND slot LIKE 'sync:%' "
                "AND instr(coalesce(result,''), 'database is locked') > 0"
            ):
                self._log(conn, row["task"], "QUEUED", "锁冲突补偿恢复，任务已重新排队", row["run_id"])
            conn.execute(
                "UPDATE runs SET status='QUEUED', started_at=NULL, finished_at=NULL, result=NULL "
                "WHERE status='FAILED' AND slot LIKE 'sync:%' "
                "AND instr(coalesce(result,''), 'database is locked') > 0"
            )
        self.thread = threading.Thread(target=self._dispatch, name="terminal-dispatch")
        self.thread.start()

    def close(self):
        self.stopping.set()
        self.wake.set()
        if self.thread:
            self.thread.join()
            self.leader.close()

    def set_enabled(self, task, enabled):
        if task == "__automatic__" and enabled:
            self.scheduled = True
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute("UPDATE settings SET enabled=? WHERE task=?", (enabled, task))
            name = TASKS[task][0] if task in TASKS else "自动调度总开关"
            self._log(conn, task, "CONFIGURED", f"{name}已{'开启' if enabled else '关闭'}")
            if not enabled:
                pending = conn.execute(
                    "SELECT run_id,task FROM runs WHERE (?='__automatic__' OR task=?) "
                    "AND trigger='scheduled' AND status='QUEUED'", (task, task),
                ).fetchall()
                for row in pending:
                    conn.execute("UPDATE runs SET status='CANCELLED',finished_at=?,result=? WHERE run_id=?",
                                 (utc_now(), json.dumps({"message": "定时任务已停用"}, ensure_ascii=False), row["run_id"]))
                    self._log(conn, row["task"], "CANCELLED", f"{TASKS[row['task']][0]}：定时任务已停用", row["run_id"])
        self.wake.set()

    def submit(self, task, slot=None):
        return self.submit_with_status(task, slot)[0]

    def submit_with_status(self, task, slot=None):
        if task not in TASKS:
            raise ValueError("未知任务")
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            run_id, status = self._enqueue(conn, task, slot)
        self.wake.set()
        return run_id, status

    def _enqueue(self, conn, task, slot=None, batch_id=None):
        if slot:
            enabled = conn.execute("SELECT min(enabled) FROM settings WHERE task IN (?, '__automatic__')", (task,)).fetchone()[0]
            existing = conn.execute("SELECT 1 FROM runs WHERE task=? AND slot=?", (task, slot)).fetchone()
            if existing or not enabled:
                return None, None
        else:
            active = conn.execute("SELECT run_id,status FROM runs WHERE task=? AND status IN ('QUEUED','RUNNING') "
                                  "ORDER BY rowid LIMIT 1", (task,)).fetchone()
            if active:
                return active["run_id"], active["status"]
        run_id = uuid.uuid4().hex
        conn.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,NULL,NULL,NULL)", (
            run_id, task, slot, "scheduled" if slot else "manual", "QUEUED", utc_now(),
        ))
        suffix = f" · 总启动 {batch_id}" if batch_id else ""
        self._log(conn, task, "QUEUED", f"{TASKS[task][0]}：{'定时' if slot else '手动'}排队{suffix}", run_id)
        return run_id, "QUEUED"

    def start_batch(self):
        batch_id = uuid.uuid4().hex
        runs = []
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            for task in ("LOCAL_AUDIT", *START_COLLECTION_TASKS):
                run_id, status = self._enqueue(conn, task, batch_id=batch_id)
                runs.append({"run_id": run_id, "task": task, "status": status})
            self._log(conn, "MASTER", "SUBMITTED", "总启动：本地核对同步和数据采集 · "
                      + "、".join(row["run_id"] for row in runs), batch_id)
        self.wake.set()
        return {"run_id": batch_id, "runs": runs}

    def _db_state_sig(self) -> Tuple[int, int]:
        try:
            db_ns = self.path.stat().st_mtime_ns
        except OSError:
            db_ns = 0
        try:
            wal_ns = self.path.with_name(self.path.name + "-wal").stat().st_mtime_ns
        except OSError:
            wal_ns = 0
        return (db_ns ^ wal_ns, self._archive_version)

    def _invalidate_caches(self, *, archive_changed: bool = False) -> None:
        if archive_changed:
            self._archive_version += 1
            self._archives_cache = None
            self._recon_cache.clear()
        self._snapshot_cache = None

    def _prune_oversized_run_results(self) -> None:
        """一次性瘦身历史 runs 表中冗余嵌入全量数组的超大 JSON，压缩 /api/terminal/tasks 载荷."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT run_id, task, result FROM runs "
                    "WHERE task != 'FINANCE_CALC' AND length(coalesce(result, '')) > 32768"
                ).fetchall()
        except sqlite3.Error:
            return
        if not rows:
            return
        updates = []
        for r in rows:
            try:
                res = json.loads(r["result"])
                if not isinstance(res, dict):
                    continue
                if isinstance(res.get("items"), list) and len(res["items"]) > 30:
                    res["items_total_count"] = len(res["items"])
                    res["items"] = res["items"][:30]
                if isinstance(res.get("unmapped_symbols"), list) and len(res["unmapped_symbols"]) > 30:
                    res["unmapped_count"] = len(res["unmapped_symbols"])
                    res["unmapped_symbols"] = res["unmapped_symbols"][:30]
                if isinstance(res.get("trend_inputs"), dict) and len(res["trend_inputs"]) > 20:
                    ti = res["trend_inputs"]
                    res["trend_inputs_count"] = len(ti)
                    res["trend_inputs"] = {k: ti[k] for k in list(ti.keys())[:20]}
                updates.append((json.dumps(res, ensure_ascii=False), r["run_id"]))
            except Exception:
                continue
        if updates:
            try:
                with self._connect() as conn:
                    conn.executemany("UPDATE runs SET result=? WHERE run_id=?", updates)
            except sqlite3.Error:
                pass

    def snapshot(self):
        sig = self._db_state_sig()
        now_m = time.monotonic()
        if self._snapshot_cache and self._snapshot_cache[0] == sig[0] and (now_m - self._snapshot_cache[1]) < 2.0:
            return self._snapshot_cache[2]
        with self._connect() as conn:
            settings = {row["task"]: bool(row["enabled"]) for row in conn.execute("SELECT * FROM settings")}
            rows = conn.execute(
                "SELECT * FROM runs ORDER BY (status IN ('QUEUED','RUNNING')) DESC, "
                "created_at DESC, rowid DESC LIMIT 40"
            ).fetchall()
        runs = [dict(row, result=json.loads(row["result"]) if row["result"] else None) for row in rows]
        snap = {
            "scheduled": self.scheduled and bool(settings["__automatic__"]) and self.thread is not None and self.thread.is_alive(),
            "automatic_enabled": self.scheduled and bool(settings["__automatic__"]),
            "automatic_available": self.scheduled,
            "tasks": [{
                "id": task,
                "name": name,
                "schedule": schedule,
                "enabled": settings.get(task, True),
                "automatic": task in AUTOMATIC_TASKS,
                "track": "collection" if task in COLLECTION_TASKS else "local",
                "dimension": TASK_METADATA.get(task, {}).get("dimension", "LOCAL"),
                "dimension_name": TASK_METADATA.get(task, {}).get("dimension_name", "本地任务"),
                "description": TASK_METADATA.get(task, {}).get("description", name),
                "serves_stock_analysis": TASK_METADATA.get(task, {}).get("serves_stock_analysis", "为个股分析提供基础支撑"),
            } for task, (name, schedule) in TASKS.items()],
            "runs": runs,
        }
        self._snapshot_cache = (sig[0], now_m, snap)
        return snap

    def news(self):
        """展示已归档标题与时间，结合事件雷达提炼结果提供商业影响与实体标注。"""
        items = []
        radar_db = project_path("data/ledger/event_radar.sqlite3")
        radar_map = RadarDatabaseManager(str(radar_db)).get_events_map_by_title()

        for item, records in self._archived_records("OFFICIAL_NEWS"):
            source = next(iter(item.get("artifacts", [])), {}).get("origin_url", "")
            for record in records:
                t = record.get("title")
                if t:
                    clean_t = re.sub(r"\s+", " ", t).strip()
                    distilled = radar_map.get(clean_t) or radar_map.get(clean_t.lower()) or radar_map.get(t) or {}
                    ent = distilled.get("involved_entities")
                    parsed_ent = []
                    if ent:
                        try:
                            parsed_ent = json.loads(ent) if isinstance(ent, str) else ent
                        except Exception:
                            parsed_ent = [x.strip() for x in str(ent).split(",") if x.strip()]
                    items.append({
                        "title": clean_t,
                        "published_at": record.get("pubDate") or record.get("published") or record.get("updated"),
                        "source": source,
                        "verification_status": distilled.get("verification_status") or "Pending_Verification",
                        "severity": distilled.get("severity_level") or "P3",
                        "category": distilled.get("category"),
                        "involved_entities": parsed_ent,
                        "micro_physical_impact": distilled.get("micro_physical_impact"),
                        "is_distilled": bool(distilled),
                    })
        return items

    @staticmethod
    def _build_archive_summary(records: List[Dict[str, Any]], *, has_volume: Optional[bool] = None) -> Dict[str, Any]:
        """构造紧凑的日线摘要信息，避免全市场统计与看板刷新时重复打开并反序列化数千份全量 JSON."""
        valid = [
            (str(r.get("Date", ""))[:10], float(r["Close"]), r.get("Volume"))
            for r in records
            if r.get("Date") and isinstance(r.get("Close"), (int, float)) and math.isfinite(r["Close"]) and r["Close"] > 0
        ]
        if not valid:
            return {}
        valid.sort(key=lambda x: x[0])
        closes = [c for _, c, _ in valid]
        dates = [d for d, _, _ in valid]
        last_c = closes[-1]
        last_v = valid[-1][2]
        eff_has_vol = has_volume if has_volume is not None else bool(isinstance(last_v, (int, float)) and math.isfinite(last_v) and last_v > 0)
        vol_ratio: Optional[float] = None
        if eff_has_vol:
            vols = [float(v) for _, _, v in valid if isinstance(v, (int, float)) and math.isfinite(v) and v > 0]
            if len(vols) >= 21 and vols[-1] > 0:
                avg_prior = fmean(vols[-51:-1])
                if avg_prior > 0:
                    vol_ratio = round(vols[-1] / avg_prior, 2)
        is_close_series = any(r.get("price_basis") == "close_series" for r in records[-3:])
        ma_flags = {
            str(w): (last_c > fmean(closes[-w:]))
            for w in (20, 50, 150, 200)
            if len(closes) >= w
        }
        w250 = closes[-250:]
        is_hi52 = len(closes) >= 200 and last_c >= max(w250) * 0.99
        is_lo52 = len(closes) >= 200 and last_c <= min(w250) * 1.01
        return {
            "last_date": dates[-1],
            "last_close": round(last_c, 6),
            "prev_close": round(closes[-2], 6) if len(closes) >= 2 else None,
            "count": len(closes),
            "tail_closes": [round(c, 4) for c in closes[-30:]],
            "tail_dates": dates[-30:],
            "ma_flags": ma_flags,
            "is_hi52": is_hi52,
            "is_lo52": is_lo52,
            "has_volume": eff_has_vol,
            "vol_ratio": vol_ratio,
            "price_basis": "close_series" if is_close_series else "ohlcv",
        }

    def _backfill_archive_vol_ratio(self) -> None:
        """为早期已入账的全 OHLCV 日线摘要一次性补全真实量能倍率 (vol_ratio)."""
        try:
            with self._connect() as conn:
                rows = conn.execute(
                    "SELECT market, symbol, result FROM market_archive "
                    "WHERE json_extract(result, '$.summary.has_volume') = 1 "
                    "AND json_type(result, '$.summary.vol_ratio') IS NULL"
                ).fetchall()
        except sqlite3.Error:
            return
        if not rows:
            return
        updates = []
        for row in rows:
            try:
                item = json.loads(row["result"])
                rp = item.get("result_path")
                if not rp:
                    continue
                fp = project_path(rp)
                if not fp.is_file():
                    continue
                recs = json.loads(fp.read_bytes()).get("records", [])
                new_summary = self._build_archive_summary(recs, has_volume=True)
                if new_summary:
                    item["summary"] = new_summary
                    updates.append((json.dumps(item, ensure_ascii=False), row["market"], row["symbol"]))
            except Exception:
                continue
        if updates:
            try:
                with self._connect() as conn:
                    conn.executemany(
                        "UPDATE market_archive SET result=? WHERE market=? AND symbol=?", updates
                    )
            except sqlite3.Error:
                pass

    def market_archives(self):
        """只提供日线归档覆盖与日期；优先直读 SQLite 紧凑摘要并按 DB 版本号短时缓存."""
        sig = self._db_state_sig()
        now_m = time.monotonic()
        if (
            self._archives_cache
            and self._archives_cache[0][:2] == sig
            and (now_m - self._archives_cache[0][2]) < 30.0
        ):
            return self._archives_cache[1]
        with self._connect() as conn:
            rows = conn.execute("SELECT market, symbol, result FROM market_archive ORDER BY market, symbol").fetchall()
        if not rows:
            items = []
            for task in ("US_DAILY", "JP_DAILY"):
                for item, records in self._archived_records(task):
                    if not records:
                        continue
                    s = item.get("summary") or self._build_archive_summary(records)
                    if s:
                        items.append({
                            "symbol": item["id"], "market": task[:2], "count": s["count"],
                            "last_date": s["last_date"], "close": s["last_close"],
                            "archived_at": item.get("completed_at", ""),
                        })
            return items

        items = []
        for r in rows:
            item = json.loads(r["result"])
            if item.get("status") != "collected":
                continue
            s = item.get("summary")
            if s and s.get("last_date"):
                items.append({
                    "symbol": item.get("id") or r["symbol"],
                    "market": r["market"],
                    "count": s.get("count", item.get("record_count", 0)),
                    "last_date": s["last_date"],
                    "close": s.get("last_close"),
                    "archived_at": item.get("completed_at", ""),
                })
                continue
            rp = item.get("result_path")
            if not rp:
                continue
            try:
                records = json.loads(project_path(rp).read_bytes()).get("records", [])
                s = self._build_archive_summary(records)
                if s:
                    items.append({
                        "symbol": item.get("id") or r["symbol"],
                        "market": r["market"],
                        "count": s["count"],
                        "last_date": s["last_date"],
                        "close": s["last_close"],
                        "archived_at": item.get("completed_at", ""),
                    })
            except (OSError, ValueError):
                continue
        self._archives_cache = ((sig[0], sig[1], now_m), items)
        return items

    def _core_symbol_set(self, market: str, universe_set: set[str]) -> set[str]:
        """汇集核心旗舰、观察篮子与活跃补数池标的，作为前台核心日线覆盖率基准与最高优先抓数集合。"""
        candidates: set[str] = {
            "NVDA", "AAPL", "MSFT", "AMZN", "GOOGL", "META", "TSLA",
            "AVGO", "AMD", "TSM", "SPY", "QQQ", "DIA", "IWM", "SMH",
            "1306", "7203", "8035", "6857", "9984", "6501", "7974",
        }
        try:
            from finance_tools.governance_and_pipeline.universe_definitions import (
                BASKET_DEFINITIONS,
                REPLENISHMENT_UNIVERSE,
            )
            candidates.update(REPLENISHMENT_UNIVERSE.keys())
            for basket in BASKET_DEFINITIONS.values():
                for item in basket.get("tickers", []) or []:
                    tk = item.get("ticker") if isinstance(item, dict) else str(item)
                    if tk:
                        candidates.add(str(tk).strip().upper())
        except Exception:
            pass
        return candidates & universe_set

    def _sec_secondary_set(self, universe_set: set[str]) -> set[str]:
        """提取 SEC 已采集档案标的代码，作为核心观察池之后的第二优先级队列。"""
        sec_codes: set[str] = set()
        try:
            sec_prog = project_path("data/pipeline_state/sec_collection_progress.json")
            if sec_prog.is_file():
                recs = json.loads(sec_prog.read_text(encoding="utf-8")).get("records", {})
                if isinstance(recs, dict):
                    sec_codes.update(str(k).strip().upper() for k in recs.keys())
        except Exception:
            pass
        return sec_codes & universe_set

    def _dead_symbols_path(self) -> Path:
        return self.path.parent / "daily_dead_symbols.json"

    def _load_recent_dead_symbols(self, today_day: str) -> set[str]:
        path = self._dead_symbols_path()
        if not path.is_file():
            return set()
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            cur = datetime.fromisoformat(today_day).date()
            active = set()
            for sym, recorded_at in (raw if isinstance(raw, dict) else {}).items():
                try:
                    if (cur - datetime.fromisoformat(str(recorded_at)[:10]).date()).days <= 7:
                        active.add(str(sym).upper())
                except ValueError:
                    continue
            return active
        except Exception:
            return set()

    def _record_dead_symbols(self, symbols: List[str], today_day: str) -> None:
        if not symbols:
            return
        path = self._dead_symbols_path()
        try:
            existing = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
            if not isinstance(existing, dict):
                existing = {}
            for s in symbols:
                existing[s.upper()] = today_day[:10]
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(existing, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            pass

    def sync_symbol_ohlcv(self, ticker: str, refresh: bool = True) -> Dict[str, Any]:
        """单只标的按需自动拉取近一年 OHLCV 并直接归档至 market_archive。"""
        clean = ticker.strip().upper().removeprefix("TYO:")
        market = "JP" if (re.fullmatch(r"[0-9A-Z]{4}", clean) or clean.endswith(".T") or clean in ("^N225", "1306")) else "US"
        base_code = clean[:-2] if clean.endswith(".T") else clean
        yahoo_sym = provider_symbol(market, base_code) or clean
        zone = MARKET_SESSIONS[market][0]
        target_day = ExchangeCalendarEngine.resolve_target_trading_day(market, datetime.now(zone))
        start = (target_day - timedelta(days=380)).isoformat()
        end = (target_day + timedelta(days=1)).isoformat()
        sources = read("data/ingestion-sources.json")["sources"]
        run_id = f"ondemand-{base_code}-{target_day.isoformat()}"
        with closing(Archive()) as archive:
            job = {"id": base_code, "provider": "yfinance", "dataset": "daily",
                   "params": {"symbol": yahoo_sym, "start": start, "end": end}}
            res_list = run_plan({"schema_version": "1.0.0", "jobs": [job]}, archive, sources, refresh=refresh)
        item = res_list[0] if res_list else {"status": "failed"}
        if item.get("status") == "collected" and item.get("record_count", 0) > 0:
            rp = item.get("result_path")
            if rp and not item.get("summary"):
                try:
                    recs = json.loads(project_path(rp).read_bytes()).get("records", [])
                    item = {**item, "summary": self._build_archive_summary(recs)}
                except (OSError, ValueError):
                    pass
            with self._connect() as conn:
                conn.execute("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)",
                             (market, base_code, json.dumps(item, ensure_ascii=False)))
        return item

    def reconciliation_summary(self, market: str, target_date=None):
        """执行目标交易日全市场全息对账核算与平账自检（优先使用 SQLite 紧凑摘要与版本缓存）."""
        market_upper = market.upper()
        codes = market_symbols(market_upper)
        task = f"{market_upper}_DAILY"
        zone = MARKET_SESSIONS[market_upper][0]
        now_local = datetime.now(zone)
        eff_date = target_date[:10] if target_date else ExchangeCalendarEngine.resolve_target_trading_day(market_upper, now_local).isoformat()
        sig = self._db_state_sig()
        now_m = time.monotonic()
        recon_key = (market_upper, eff_date)
        cached_rc = self._recon_cache.get(recon_key)
        if cached_rc and cached_rc[0][:2] == sig and (now_m - cached_rc[0][2]) < 30.0:
            return cached_rc[1]
        archived_map: Dict[str, List[Dict[str, Any]]] = {}
        with self._connect() as conn:
            saved_rows = conn.execute("SELECT symbol, result FROM market_archive WHERE market=?", (market_upper,)).fetchall()
        missing_summary_syms: set[str] = set()
        for r in saved_rows:
            item = json.loads(r["result"])
            if item.get("status") != "collected":
                continue
            sym_id = item.get("id") or r["symbol"]
            if sym_id in {"DGS10", "EFFR"}:
                continue
            s = item.get("summary")
            if s and s.get("last_date"):
                row_stub: Dict[str, Any] = {
                    "Date": s["last_date"],
                    "Close": s.get("last_close"),
                }
                if s.get("price_basis") == "close_series" and not s.get("has_volume"):
                    row_stub["price_basis"] = "close_series"
                else:
                    row_stub["Volume"] = 1 if s.get("has_volume") else 0
                archived_map[sym_id] = [row_stub]
            else:
                missing_summary_syms.add(sym_id)
        if not saved_rows or missing_summary_syms:
            for item, records in self._archived_records(task, ids_filter=missing_summary_syms if saved_rows else None):
                if records:
                    archived_map[item["id"]] = records
        core_set = self._core_symbol_set(market_upper, set(codes))
        res_dict = MarketReconciliationEngine.reconcile_target_day(
            market=market_upper,
            target_date=eff_date,
            universe_symbols=codes,
            archived_records=archived_map,
            core_symbols=core_set,
        ).to_dict()
        self._recon_cache[recon_key] = ((sig[0], sig[1], now_m), res_dict)
        return res_dict

    def _archived_records(self, task, ids_filter: Optional[set[str]] = None):
        daily = task in ("US_DAILY", "JP_DAILY")
        with self._connect() as conn:
            market_items = conn.execute("SELECT result FROM market_archive WHERE market=? ORDER BY symbol",
                                        (task[:2],)).fetchall() if daily else []
            row = conn.execute(
                "SELECT rowid, result FROM runs WHERE task=? AND (status IN ('SUCCESS','PARTIAL_SUCCESS') "
                "OR (? AND status='BLOCKED')) AND result IS NOT NULL "
                "ORDER BY finished_at DESC, rowid DESC LIMIT 1", (task, daily),
            ).fetchone()
        run_rowid = row["rowid"] if row else None
        cache_key = (task, len(market_items), run_rowid)
        cache_store = getattr(self, "_archived_records_mem_cache", None)
        if cache_store is None:
            cache_store = {}
            self._archived_records_mem_cache = cache_store

        cached_list = None
        if ids_filter is None and cache_key in cache_store:
            cached_list = cache_store[cache_key]

        if cached_list is not None:
            for item, records in cached_list:
                yield item, records
            return

        items = {item["id"]: item for item in json.loads(row["result"]).get("items", [])} if row else {}
        for saved in market_items:
            item = json.loads(saved["result"])
            items[item["id"]] = item

        collected_pairs = []
        for item_id, item in items.items():
            if ids_filter is not None and item_id not in ids_filter:
                continue
            try:
                if item.get("status") != "collected" or not item.get("result_path"):
                    continue
                content = project_path(item["result_path"]).read_bytes()
                if sha256(content).hexdigest() == item.get("result_sha256"):
                    records = json.loads(content).get("records", [])
                    if ids_filter is None:
                        collected_pairs.append((item, records))
                    else:
                        yield item, records
            except (OSError, ValueError):
                continue

        if ids_filter is None:
            cache_store.clear()
            cache_store[cache_key] = collected_pairs
            for item, records in collected_pairs:
                yield item, records

    def _dispatch(self):
        active = {}
        with ThreadPoolExecutor(max_workers=3, thread_name_prefix="terminal-job") as pool:
            while not self.stopping.is_set():
                self.wake.clear()
                try:
                    active = {task: future for task, future in active.items() if not future.done()}
                    if self.scheduled:
                        now_utc = datetime.now(timezone.utc)
                        for task, slot in due_slots(now_utc):
                            if task in self.handlers:
                                self.submit(task, slot)
                        for task, slot in catchup_daily_slots(now_utc):
                            if task in self.handlers:
                                self.submit(task, slot)
                    launched = []
                    with self._connect() as conn:
                        queued = conn.execute("SELECT * FROM runs WHERE status='QUEUED' ORDER BY rowid").fetchall()
                        for run in queued:
                            if len(active) >= 3 or self.stopping.is_set():
                                break
                            if run["task"] in active:
                                continue
                            claimed = conn.execute(
                                "UPDATE runs SET status='RUNNING', started_at=? WHERE run_id=? AND status='QUEUED'",
                                (utc_now(), run["run_id"]),
                            )
                            if not claimed.rowcount:
                                continue
                            self._log(conn, run["task"], "RUNNING", f"{TASKS[run['task']][0]}：开始执行", run["run_id"])
                            launched.append(dict(run))
                            active[run["task"]] = None
                    for run in launched:
                        self._notify(run["run_id"], run["task"], "RUNNING", {})
                        active[run["task"]] = pool.submit(self._run, run)
                except Exception:
                    logging.getLogger(__name__).exception("调度器轮询捕获异常，保留调度线程并等待下一周期")
                self.wake.wait(5)

    def _run(self, run):
        try:
            status, result = self.handlers[run["task"]](run)
        except Exception as exc:
            status, result = "FAILED", {"message": str(exc)}
        with self._connect() as conn:
            if run["task"] in ("US_DAILY", "JP_DAILY") and "session_date" in result:
                market = run["task"][:2]
                if result["next_market_cursor"]:
                    conn.execute("INSERT OR REPLACE INTO market_cursor VALUES (?,?)",
                                 (market, result["next_market_cursor"]))
                existing_sums = {
                    r["symbol"]: r["result"]
                    for r in conn.execute("SELECT symbol, result FROM market_archive WHERE market=?", (market,)).fetchall()
                }
                to_write = []
                for item in result["items"]:
                    if item["status"] != "collected" or not item.get("record_count", 0):
                        continue
                    prev_raw = existing_sums.get(item["id"])
                    if not item.get("summary") and prev_raw:
                        try:
                            prev_obj = json.loads(prev_raw)
                            if prev_obj.get("summary") and prev_obj.get("result_sha256") == item.get("result_sha256"):
                                continue  # _execute_market_daily 已持久化带 summary 的完整记录，避免覆盖清除摘要
                        except ValueError:
                            pass
                    to_write.append((market, item["id"], json.dumps(item, ensure_ascii=False)))
                if to_write:
                    conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", to_write)
                    self._invalidate_caches(archive_changed=True)
            stored_result = result
            if isinstance(result, dict) and run["task"] != "FINANCE_CALC":
                stored_result = dict(result)
                if isinstance(stored_result.get("items"), list) and len(stored_result["items"]) > 30:
                    stored_result["items_total_count"] = len(stored_result["items"])
                    stored_result["items"] = stored_result["items"][:30]
                if isinstance(stored_result.get("unmapped_symbols"), list) and len(stored_result["unmapped_symbols"]) > 30:
                    stored_result["unmapped_count"] = len(stored_result["unmapped_symbols"])
                    stored_result["unmapped_symbols"] = stored_result["unmapped_symbols"][:30]
            conn.execute("UPDATE runs SET status=?, finished_at=?, result=? WHERE run_id=?",
                         (status, utc_now(), json.dumps(stored_result, ensure_ascii=False), run["run_id"]))
            self._log(conn, run["task"], status, f"{TASKS[run['task']][0]}：{result.get('message', status)}", run["run_id"])
            self._invalidate_caches()
        self._notify(run["run_id"], run["task"], status, stored_result)
        self.wake.set()

    def _collect_jobs(self, run_id, jobs, sources, *, stop_on_limit=False):
        with self._connect() as conn:
            saved = {row["job_id"]: json.loads(row["result"]) for row in conn.execute(
                "SELECT job_id, result FROM checkpoints WHERE run_id=?", (run_id,),
            )}
        results = []
        with closing(Archive()) as archive:
            for job in jobs:
                result = saved.get(job["id"])
                if result:
                    # 重启后先核对已归档结果与原始响应摘要。
                    references = [(result["result_path"], result["result_sha256"])]
                    references.extend((item["source_path"], item["sha256"]) for item in result["artifacts"])
                    try:
                        reusable = all(sha256(project_path(path).read_bytes()).hexdigest() == digest
                                       for path, digest in references)
                    except (OSError, ValueError):
                        reusable = False
                    if not reusable:
                        raise ValueError(f"{job['id']} 的断点归档摘要不匹配")
                else:
                    result, = run_plan(
                        {"schema_version": "1.0.0", "jobs": [job]}, archive, sources, refresh=True,
                    )
                    if result["status"] == "collected" and result.get("record_count", 0):
                        with self._connect() as conn:
                            conn.execute("INSERT INTO checkpoints VALUES (?,?,?)",
                                         (run_id, job["id"], json.dumps(result, ensure_ascii=False)))
                results.append(result)
                with self._connect() as conn:
                    task_row = conn.execute("SELECT task FROM runs WHERE run_id=?", (run_id,)).fetchone()
                    if task_row:
                        outcome = ("恢复归档" if saved.get(job["id"]) else {
                            "collected": "已归档", "quota_exhausted": "额度用尽",
                            "rate_limited": "受上游限流", "browser_required": "来源不可自动调用",
                        }.get(result["status"], "来源未完成"))
                        message = (f"{job['id']} · {outcome}"
                                   f" · {result.get('record_count', 0)} 条 · "
                                   f"{result.get('message') or result.get('result_path') or ''}")
                        self._log(conn, task_row["task"], "SUCCESS" if result["status"] == "collected" else "BLOCKED",
                                  message, run_id)
                if stop_on_limit and result["status"] in {"quota_exhausted", "rate_limited", "browser_required"}:
                    break
        return results

    def _execute(self, run):
        task = run["task"]
        if task == "QUOTE_COLLECT":
            return self._execute_quote_collect(run)
        if task == "FULL_UNIVERSE_COLLECT":
            return self._execute_full_universe_collect(run)
        if task == "LOCAL_AUDIT":
            status, result = self.audit()
            archives = self.market_archives()
            for market, name in (("US", "美股"), ("JP", "日股")):
                count = sum(row["market"] == market for row in archives)
                self._record_item(run, "SUCCESS", f"{name}日线归档目录核对：{count} 个标的")
            result = {**result, "daily_archive_coverage": archives,
                      "message": f"{result['message']}；日线归档目录纳入 {len(archives)} 个标的"}
            return status, result
        if task == "STOCK_SCREENING":
            return self._execute_stock_screening(run)
        if task == "OFFICIAL_NEWS":
            return self._execute_official_news(run)
        if task == "INDICATOR_UPDATE":
            return self._execute_indicator_update(run)
        if task == "FINANCE_CALC":
            return self._execute_finance_calc(run)
        if task == "STOCK_DOSSIER_COLLECT":
            return self._execute_stock_dossier_collect(run)
        if task == "INCREMENTAL_COLLECT":
            return self._execute_incremental_collect(run)
        return self._execute_market_daily(run)

    def _run_spark_batch_sweep(
        self,
        market: str,
        ordered_candidates: List[str],
        target_date_str: str,
        archived_map: Dict[str, List[Dict[str, Any]]],
        sources: Dict[str, Any],
        *,
        core_set: set[str],
        dead_set: set[str],
        max_symbols: int = 800,
        run_id: str = "spark-sweep",
    ) -> Dict[str, Any]:
        """以 20 只/请求的高通量 Yahoo spark_batch 模式批量补齐活跃普通股/ETF 近一年收盘序列与现价基准."""
        tier_common: List[str] = []
        tier_special: List[str] = []
        tier_tail: List[str] = []

        sec_titles: Dict[str, str] = {}
        if market == "US":
            try:
                sec_raw = read("data/universe/sec_company_tickers.json")
                for row in (sec_raw.values() if isinstance(sec_raw, dict) else sec_raw):
                    if isinstance(row, dict) and row.get("ticker"):
                        sec_titles[str(row["ticker"]).strip().upper()] = str(row.get("title") or "")
            except Exception:
                pass

        for code in ordered_candidates:
            if code in dead_set:
                continue
            if any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(code, [])):
                continue
            if market == "JP":
                cat = classify_jp_ticker(code)
                if cat == "common_or_etf":
                    tier_common.append(code)
                elif cat == "preferred_special":
                    tier_special.append(code)
            else:
                cat = classify_us_ticker(code, sec_titles.get(code, ""))
                if cat == "common_or_etf":
                    tier_common.append(code)
                elif cat != "unmapped":
                    tier_tail.append(code)

        prioritized = tier_common + tier_special + tier_tail
        sweep_pairs: List[tuple[str, str]] = []
        sym_to_code: Dict[str, str] = {}
        for code in prioritized:
            ysym = to_yahoo_symbol(market, code)
            if not ysym or ysym in sym_to_code:
                continue
            sym_to_code[ysym] = code
            sweep_pairs.append((code, ysym))
            if len(sweep_pairs) >= max_symbols:
                break

        if not sweep_pairs:
            return {"collected_items": [], "collected_codes": [], "failed_codes": [], "cursor": None, "stop": None}

        jobs = []
        chunk_codes_list: List[List[str]] = []
        for idx, start_i in enumerate(range(0, len(sweep_pairs), 20), start=1):
            chunk = sweep_pairs[start_i : start_i + 20]
            chunk_codes_list.append([c for c, _ in chunk])
            jobs.append({
                "id": f"spark-{market}-{idx:03d}",
                "provider": "yfinance",
                "dataset": "spark_batch",
                "params": {"symbols": [y for _, y in chunk], "range": "1y"},
            })

        collected_items: List[Dict[str, Any]] = []
        collected_codes: List[str] = []
        failed_codes: List[str] = []
        last_processed_code: Optional[str] = None
        stop_reason: Optional[str] = None
        new_archive_rows: List[tuple[str, str, str]] = []

        with closing(Archive()) as archive:
            results_dir = archive.base / "results"
            results_dir.mkdir(parents=True, exist_ok=True)
            for wave_i in range(0, len(jobs), 10):
                wave_jobs = jobs[wave_i : wave_i + 10]
                wave_codes_slice = chunk_codes_list[wave_i : wave_i + 10]
                wave_res = run_plan({"schema_version": "1.0.0", "jobs": wave_jobs}, archive, sources, refresh=True)
                for res, req_codes in zip(wave_res, wave_codes_slice):
                    st = res.get("status")
                    if st in {"quota_exhausted", "rate_limited", "browser_required"}:
                        stop_reason = st
                        break
                    last_processed_code = req_codes[-1] if req_codes else last_processed_code
                    if st != "collected" or not res.get("result_path"):
                        failed_codes.extend(c for c in req_codes if c not in core_set)
                        continue
                    try:
                        batch_payload = json.loads(project_path(res["result_path"]).read_bytes())
                        entries = batch_payload.get("records", [])
                    except (OSError, ValueError):
                        failed_codes.extend(c for c in req_codes if c not in core_set)
                        continue

                    seen_in_batch: set[str] = set()
                    for entry in entries:
                        ysym = entry.get("symbol")
                        code = sym_to_code.get(str(ysym or ""))
                        if not code:
                            continue
                        seen_in_batch.add(code)
                        raw_bars = entry.get("bars") or []
                        bars = [
                            {"Date": b["Date"], "Close": b["Close"], "price_basis": "close_series"}
                            for b in raw_bars
                            if b.get("Date") and isinstance(b.get("Close"), (int, float)) and math.isfinite(b["Close"]) and b["Close"] > 0
                        ]
                        if not bars:
                            continue
                        file_bytes = encode({"symbol": code, "price_basis": "close_series", "records": bars})
                        digest = sha256(file_bytes).hexdigest()
                        safe_code = re.sub(r"[^A-Za-z0-9._-]", "_", code)
                        per_sym_path = results_dir / f"spark_{safe_code}_{digest[:16]}.json"
                        if not per_sym_path.exists():
                            per_sym_path.write_bytes(file_bytes)
                        rel_path = per_sym_path.relative_to(PROJECT_ROOT).as_posix()
                        item_desc = {
                            "id": code,
                            "provider": "yfinance",
                            "dataset": "spark_batch",
                            "status": "collected",
                            "record_count": len(bars),
                            "result_path": rel_path,
                            "result_sha256": digest,
                            "artifacts": res.get("artifacts", []),
                            "completed_at": res.get("completed_at") or utc_now(),
                            "summary": self._build_archive_summary(bars, has_volume=False),
                        }
                        collected_items.append(item_desc)
                        collected_codes.append(code)
                        archived_map[code] = bars
                        new_archive_rows.append((market, code, json.dumps(item_desc, ensure_ascii=False)))

                    for c in req_codes:
                        if c not in seen_in_batch and c not in core_set:
                            failed_codes.append(c)

                if stop_reason:
                    break

        if new_archive_rows:
            try:
                with self._connect() as conn:
                    conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", new_archive_rows)
                self._invalidate_caches(archive_changed=True)
            except Exception:
                pass
        if failed_codes:
            self._record_dead_symbols(failed_codes, target_date_str)

        return {
            "collected_items": collected_items,
            "collected_codes": collected_codes,
            "failed_codes": failed_codes,
            "cursor": last_processed_code,
            "stop": stop_reason,
        }

    def _execute_market_daily(self, run):
        from bisect import bisect_right

        task = run["task"]
        market = task[:2]
        zone = MARKET_SESSIONS[market][0]
        submitted = datetime.fromisoformat(run["created_at"]).astimezone(zone) if run.get("created_at") else datetime.now(zone)
        target_trading_day = ExchangeCalendarEngine.resolve_target_trading_day(market, submitted)
        target_date_str = target_trading_day.isoformat()

        slot_val = run.get("slot")
        if slot_val and isinstance(slot_val, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", slot_val):
            end_day = datetime.fromisoformat(slot_val).date()
        else:
            # 手动或补偿同步时，end_day 须向后延伸 1 天（因 Yahoo chart 端点对 end 不含边界），确保闭市当日被包含
            end_day = target_trading_day + timedelta(days=1)

        start, end = (end_day - timedelta(days=380)).isoformat(), end_day.isoformat()
        codes = market_symbols(market)
        mapped = {code: symbol for code in codes if (symbol := provider_symbol(market, code))}
        if not mapped:
            return "BLOCKED", {"message": "标的库没有可映射的行情代码", "universe_count": len(codes)}

        archived_map: Dict[str, List[Dict[str, Any]]] = {}
        for item, records in self._archived_records(task):
            if records:
                archived_map[item["id"]] = records

        sources = read("data/ingestion-sources.json")["sources"]
        limit = sources["yfinance"].get("daily_limit")
        is_compact_pool = len(codes) <= 200
        use_spark_sweep = len(codes) > 500
        if is_compact_pool:
            budget = min(45, limit * 45 // 100) if limit is not None else 45
            benchmarks = BENCHMARKS[market][:max(0, budget - 1)]
        else:
            budget = min(220, (limit * 45 // 100) if limit is not None else 220)
            benchmarks = [
                sym for sym in BENCHMARKS[market]
                if not any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(sym, []))
            ][:max(0, budget - 1)]

        with self._connect() as conn:
            cursor = conn.execute("SELECT last_symbol FROM market_cursor WHERE market=?", (market,)).fetchone()
        ordered = list(mapped)
        offset = bisect_right(ordered, cursor["last_symbol"]) if cursor else 0
        rotated = ordered[offset:] + ordered[:offset]

        core_set = self._core_symbol_set(market, set(codes)) if not is_compact_pool else set()
        dead_set: set[str] = set()
        if is_compact_pool:
            priority_batch: List[str] = []
            cursor_batch = rotated[:max(0, budget - len(benchmarks))]
        else:
            dead_set = self._load_recent_dead_symbols(target_date_str)
            sec_set = self._sec_secondary_set(set(codes)) if market == "US" else set()
            core_candidates = [
                code for code in sorted(core_set)
                if code in mapped
                and code not in dead_set
                and not any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(code, []))
            ]
            sec_candidates = [
                code for code in sorted(sec_set - core_set)
                if code in mapped
                and code not in dead_set
                and not any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(code, []))
            ]
            priority_candidates = core_candidates + sec_candidates
            max_stock_budget = max(0, (min(80, budget) if use_spark_sweep else budget) - len(benchmarks))
            priority_batch = priority_candidates[:max_stock_budget]
            priority_used = set(priority_batch) | set(benchmarks)
            cursor_cap = 0 if use_spark_sweep else max(0, max_stock_budget - len(priority_batch))
            cursor_batch = []
            for code in rotated:
                if len(cursor_batch) >= cursor_cap:
                    break
                if code in priority_used or code in dead_set:
                    continue
                if any(str(r.get("Date", ""))[:10] == target_date_str for r in archived_map.get(code, [])):
                    continue
                cursor_batch.append(code)

        batch = priority_batch + cursor_batch
        stock_jobs = [
            {"id": code, "provider": "yfinance", "dataset": "daily",
             "params": {"symbol": mapped[code], "start": start, "end": end}}
            for code in batch
        ]
        benchmark_jobs = [
            {"id": symbol, "provider": "yfinance", "dataset": "daily",
             "params": {"symbol": symbol, "start": start, "end": end}}
            for symbol in benchmarks if symbol not in batch
        ]
        results = self._collect_jobs(run["run_id"], stock_jobs + benchmark_jobs, sources, stop_on_limit=True)
        stock_results = results[:len(stock_jobs)]
        cursor_results = stock_results[len(priority_batch):]
        complete = [row for row in stock_results if row["status"] == "collected" and row.get("record_count", 0) > 0]
        consumed_cursor = [row for row in cursor_results
                           if row["status"] not in {"quota_exhausted", "rate_limited", "browser_required"}]
        if consumed_cursor:
            next_cursor = consumed_cursor[-1]["id"]
        else:
            next_cursor = None
        stop = next((row["status"] for row in results
                     if row["status"] in {"quota_exhausted", "rate_limited", "browser_required"}), None)

        if not is_compact_pool:
            failed_dead = [
                row["id"] for row in stock_results
                if row.get("status") in {"no_data", "upstream_error"} and row["id"] not in core_set
            ]
            self._record_dead_symbols(failed_dead, target_date_str)

        # 在对账之前先行持久化并将本次成功抓取的新记录合并进 archived_map，消除"先对账后入库"的统计错位
        new_archive_rows = []
        for item in results:
            if item.get("status") == "collected" and item.get("record_count", 0) > 0:
                recs: List[Dict[str, Any]] = []
                rp = item.get("result_path")
                if rp:
                    try:
                        recs = json.loads(project_path(rp).read_bytes()).get("records", [])
                        if recs:
                            archived_map[item["id"]] = recs
                    except (OSError, ValueError):
                        pass
                if item.get("id") not in {"DGS10", "EFFR"}:
                    saved_item = item
                    if recs and not saved_item.get("summary"):
                        saved_item = {**saved_item, "summary": self._build_archive_summary(recs)}
                    new_archive_rows.append((market, item["id"], json.dumps(saved_item, ensure_ascii=False)))
        if new_archive_rows:
            try:
                with self._connect() as conn:
                    conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", new_archive_rows)
                self._invalidate_caches(archive_changed=True)
            except Exception:
                pass

        # Stage 2 (真实全市场 >500 标的): 以 20 只/请求的 spark_batch 极速横扫 800 只活跃普通股/ETF
        sweep_summary: Dict[str, Any] = {}
        if use_spark_sweep and stop is None:
            sweep_summary = self._run_spark_batch_sweep(
                market=market,
                ordered_candidates=rotated,
                target_date_str=target_date_str,
                archived_map=archived_map,
                sources=sources,
                core_set=core_set,
                dead_set=dead_set,
                max_symbols=800,
                run_id=run["run_id"],
            )
            results.extend(sweep_summary["collected_items"])
            complete.extend(sweep_summary["collected_items"])
            if sweep_summary.get("cursor"):
                next_cursor = sweep_summary["cursor"]
            if sweep_summary.get("stop"):
                stop = sweep_summary["stop"]

        if market == "US":
            macro_jobs = [
                {"id": series, "provider": "fred_csv", "dataset": "series", "params": {"series_id": series}}
                for series in ("DGS10", "EFFR")
            ]
            results.extend(self._collect_jobs(run["run_id"], macro_jobs, sources))

        error_symbols = {row["id"] for row in stock_results if row.get("status") in {"failed", "rate_limited", "quota_exhausted", "upstream_error"}}
        error_symbols.update(sweep_summary.get("failed_codes", []))
        reconciliation = MarketReconciliationEngine.reconcile_target_day(
            market=market,
            target_date=target_date_str,
            universe_symbols=codes,
            archived_records=archived_map,
            error_symbols=error_symbols,
            core_symbols=core_set,
        )

        reason = {"quota_exhausted": "来源额度用尽", "rate_limited": "上游限流",
                  "browser_required": "行情来源不可自动调用"}.get(stop, "按核心全OHLCV + 20x批量轮询")
        requested_total = len(batch) + (800 if use_spark_sweep and sweep_summary else 0)
        status = ("SUCCESS" if len(complete) == len(codes) else
                  "PARTIAL_SUCCESS" if complete else "BLOCKED")
        unmapped_all = sorted(set(codes) - mapped.keys())
        return status, {
            "message": f"{end} 盘后/补偿日线（目标交易日 {target_date_str}）：核心命中 {reconciliation.core_matched_count}/{reconciliation.core_universe_count}，"
                       f"本轮新归档 {len(complete)} 个，全市场目标日匹配 {reconciliation.matched_count}/{reconciliation.universe_count} 个。{reason}",
            "items": results[:30],
            "items_total_count": len(results),
            "universe_count": len(codes), "requested_symbols": requested_total, "archived_symbols": len(complete),
            "target_trading_day": target_date_str,
            "reconciliation": reconciliation.to_dict(),
            "unmapped_count": len(unmapped_all),
            "unmapped_symbols": unmapped_all[:30], "next_market_cursor": next_cursor,
            "source_stop": stop, "session_date": end,
        }

    def _rss_cooldown_path(self) -> Path:
        return self.path.with_name("rss_cooldown.json")

    def _load_rss_cooldowns(self) -> Dict[str, Dict[str, Any]]:
        fp = self._rss_cooldown_path()
        if not fp.is_file():
            return {}
        try:
            data = json.loads(fp.read_text(encoding="utf-8"))
            now_ts = time.time()
            return {
                u: meta for u, meta in (data.items() if isinstance(data, dict) else [])
                if isinstance(meta, dict) and float(meta.get("until", 0.0)) > now_ts
            }
        except Exception:
            return {}

    def _save_rss_cooldowns(self, cooldowns: Dict[str, Dict[str, Any]]) -> None:
        try:
            self._rss_cooldown_path().write_text(
                json.dumps(cooldowns, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except OSError:
            pass

    def _execute_official_news(self, run):
        sources = read("data/ingestion-sources.json")["sources"]
        cooldowns = self._load_rss_cooldowns()
        all_feeds = [
            (index, feed)
            for index, feed in enumerate(sources.get("rss", {}).get("feeds", []))
            if feed.get("authority") in ("official", "issuer", "media") and feed.get("url")
        ]
        jobs = [
            {"id": f"rss-{index}", "provider": "rss", "dataset": "feed", "params": {"url": feed["url"]}}
            for index, feed in all_feeds
            if feed["url"] not in cooldowns
        ]
        cooled_count = len(all_feeds) - len(jobs)
        if not jobs and all_feeds:
            # 全部处于退避期时仍保留首条探针尝试恢复，避免永久静默
            idx0, feed0 = all_feeds[0]
            jobs = [{"id": f"rss-{idx0}", "provider": "rss", "dataset": "feed", "params": {"url": feed0["url"]}}]
        results = self._collect_jobs(run["run_id"], jobs, sources) if jobs else []
        collected = sum(row["status"] == "collected" and row.get("record_count", 0) > 0 for row in results)

        now_ts = time.time()
        cd_changed = False
        for res in results:
            origin = next(iter(res.get("artifacts", [])), {}).get("origin_url") or ""
            job_url = origin or next((j["params"]["url"] for j in jobs if j["id"] == res.get("id")), "")
            if not job_url:
                continue
            st = res.get("status")
            if st == "collected" and job_url in cooldowns:
                cooldowns.pop(job_url, None)
                cd_changed = True
            elif st not in ("collected", "quota_exhausted"):
                cooldowns[job_url] = {"until": now_ts + 6 * 3600.0, "reason": str(st)}
                cd_changed = True
        if cd_changed:
            self._save_rss_cooldowns(cooldowns)

        # 实时抽取抓取的资讯记录并无缝联动突发事件雷达
        raw_items = []
        for res in results:
            if res.get("status") == "collected":
                recs = res.get("records")
                if recs is None and res.get("result_path"):
                    try:
                        rp = project_path(res["result_path"])
                        if rp.is_file():
                            recs = json.loads(rp.read_bytes()).get("records") or []
                    except (OSError, ValueError, json.JSONDecodeError):
                        recs = []
                recs = recs or []
                origin = next(iter(res.get("artifacts", [])), {}).get("origin_url", "")
                for r in recs:
                    t = r.get("title")
                    if t:
                        clean_t = re.sub(r"\s+", " ", t).strip()
                        raw_items.append({
                            "id": r.get("id") or r.get("guid") or r.get("link") or clean_t,
                            "title": clean_t,
                            "content": r.get("description") or r.get("summary") or clean_t,
                            "source": origin or "Official_RSS",
                            "published_at": r.get("pubDate") or r.get("published") or r.get("updated") or "",
                            "url": r.get("link") or origin or "",
                        })

        distill_count = 0
        major_count = 0
        if raw_items:
            try:
                collector = EventRadarCollector()
                cycle_res = collector.run_collection_cycle(raw_feed_items=raw_items)
                distill_count = cycle_res.get("summarized_count", 0)
                major_count = cycle_res.get("p0_p1_triggered_count", 0)
            except Exception as exc:
                logging.getLogger(__name__).warning("事件雷达提炼失败: %s", exc)

        status = "SUCCESS" if collected and collected == len(jobs) and cooled_count == 0 else ("PARTIAL_SUCCESS" if collected else "BLOCKED")
        cool_note = f"（冷却降噪 {cooled_count} 源）" if cooled_count else ""
        message = (
            f"归档 {collected}/{len(jobs)} 个信源{cool_note} · 扫描 {len(raw_items)} 篇资讯 · "
            f"提炼入雷达 {distill_count} 条 · 重大事件 {major_count} 条"
            if raw_items
            else f"归档 {collected}/{len(jobs)} 个资讯来源{cool_note}，正文事实核验见事件雷达"
        )
        return status, {
            "message": message,
            "items": results,
            "cooled_feeds_count": cooled_count,
            "distilled_count": distill_count,
            "major_count": major_count,
        }

    def _execute_stock_screening(self, run):
        """两段式全市场 SEPA/VCP 初筛：Stage-A 0-Token 均线趋势过滤 + Stage-B 并发全 OHLCV 与真实 VCP 判定."""
        from financial_core.engines.sepa_buy_signal_engine import (
            BuySignalTier,
            SepaBuySignalEngine,
            SepaInputFacts,
            VcpContractionStatus,
            extract_vcp_contractions,
        )

        bench_skip = {"SPY", "QQQ", "DIA", "IWM", "^VIX", "^N225", "1306", "1306.T"}
        stage_a_pool: List[Dict[str, Any]] = []
        diagnostics: Dict[str, Dict[str, Any]] = {}
        all_1y_returns: List[float] = []

        for market in ("US", "JP"):
            for item, records in self._archived_records(f"{market}_DAILY"):
                symbol = str(item.get("id") or "").strip().upper()
                if item.get("provider") != "yfinance" or not symbol or symbol in bench_skip or symbol.startswith("^"):
                    continue

                clean_rows: Dict[str, Dict[str, Any]] = {}
                for row in records:
                    day = str(row.get("Date", ""))[:10]
                    cl = row.get("Close")
                    if not day or not isinstance(cl, (int, float)) or not math.isfinite(cl) or cl <= 0:
                        continue
                    op = row.get("Open")
                    hi = row.get("High")
                    lo = row.get("Low")
                    vo = row.get("Volume")
                    has_bar_ohlcv = all(
                        isinstance(v, (int, float)) and math.isfinite(v) and v > 0
                        for v in (op, hi, lo, vo)
                    )
                    clean_rows[day] = {
                        "date": day,
                        "open": float(op) if has_bar_ohlcv else float(cl),
                        "high": float(hi) if has_bar_ohlcv else float(cl),
                        "low": float(lo) if has_bar_ohlcv else float(cl),
                        "close": float(cl),
                        "volume": float(vo) if has_bar_ohlcv else 0.0,
                        "has_ohlcv": has_bar_ohlcv,
                    }

                if len(clean_rows) < 200:
                    continue
                days = sorted(clean_rows)[-250:]
                bars_list = [clean_rows[d] for d in days]
                closes = [b["close"] for b in bars_list]
                has_full_ohlcv = len(bars_list) >= 250 and all(b["has_ohlcv"] for b in bars_list[-60:])

                last_c = closes[-1]
                ma50 = fmean(closes[-50:])
                ma150 = fmean(closes[-150:])
                ma200 = fmean(closes[-200:])
                ma200_20d_ago = fmean(closes[-220:-20]) if len(closes) >= 220 else ma200
                low_52w = min(b["low"] for b in bars_list)
                high_52w = max(b["high"] for b in bars_list)
                ret_1y = (last_c / closes[0] - 1.0) if closes[0] > 0 else 0.0
                all_1y_returns.append(ret_1y)

                if has_full_ohlcv:
                    prior_vols = [b["volume"] for b in bars_list[-51:-1] if b["volume"] > 0]
                    avg_v50 = fmean(prior_vols) if prior_vols else 1.0
                    diagnostics[symbol] = {
                        "as_of": days[-1], "close": last_c,
                        "ma_50": ma50, "ma_150": ma150,
                        "ma_200": ma200, "ma_200_20d_ago": ma200_20d_ago,
                        "low_52w": low_52w, "high_52w": high_52w,
                        "volume_vs_prior_50d": bars_list[-1]["volume"] / avg_v50 if avg_v50 > 0 else 1.0,
                    }

                is_stage2_trend = (
                    last_c > ma50 > ma150 > ma200
                    and ma200 >= ma200_20d_ago * 0.998
                    and last_c >= low_52w * 1.25
                    and last_c >= high_52w * 0.75
                )
                if is_stage2_trend:
                    pullback_pct = max(0.0, ((high_52w - last_c) / high_52w) * 100.0) if high_52w > 0 else 0.0
                    gain_pct = max(0.0, ((last_c - low_52w) / low_52w) * 100.0) if low_52w > 0 else 0.0
                    stage_a_pool.append({
                        "ticker": symbol,
                        "market": market,
                        "bars": bars_list,
                        "has_ohlcv": has_full_ohlcv,
                        "last_c": last_c,
                        "ma50": ma50,
                        "ma150": ma150,
                        "ma200": ma200,
                        "ma200_20d_ago": ma200_20d_ago,
                        "low_52w": low_52w,
                        "high_52w": high_52w,
                        "ret_1y": ret_1y,
                        "pullback_pct": pullback_pct,
                        "gain_pct": gain_pct,
                    })

        if not diagnostics and not stage_a_pool:
            return "BLOCKED", {
                "message": "暂无足够 200~250 日线的本地标的，等待日线补齐后自动执行两段式初筛",
                "history_ready": 0, "trend_inputs": {},
            }

        # Stage B: 对已进入 Stage-A 但仅为 close_series 的优选标的批量补齐真实全 OHLCV（每次上限 20 只，单批复用 Archive）
        is_prod_db = self.path.resolve().parent == (PROJECT_ROOT / ".cache" / "terminal").resolve()
        close_only_cands = sorted(
            [c for c in stage_a_pool if not c["has_ohlcv"]],
            key=lambda x: (x["pullback_pct"], -x["ret_1y"]),
        )[:20]
        stage_b_upgraded = 0
        if is_prod_db and close_only_cands and len(all_1y_returns) >= 10:
            try:
                sources = read("data/ingestion-sources.json")["sources"]
                stage_b_jobs = []
                cand_by_sym: Dict[str, Dict[str, Any]] = {}
                for cand in close_only_cands:
                    sym = cand["ticker"]
                    mkt = cand["market"]
                    ysym = provider_symbol(mkt, sym)
                    if not ysym:
                        continue
                    t_day = ExchangeCalendarEngine.resolve_target_trading_day(
                        mkt, datetime.now(MARKET_SESSIONS[mkt][0])
                    )
                    stage_b_jobs.append({
                        "id": sym, "provider": "yfinance", "dataset": "daily",
                        "params": {
                            "symbol": ysym,
                            "start": (t_day - timedelta(days=380)).isoformat(),
                            "end": (t_day + timedelta(days=1)).isoformat(),
                        },
                    })
                    cand_by_sym[sym] = cand
                if stage_b_jobs:
                    with closing(Archive()) as archive:
                        res_list = run_plan({"schema_version": "1.0.0", "jobs": stage_b_jobs}, archive, sources, refresh=True)
                    archive_updates = []
                    for res in res_list:
                        if res.get("status") != "collected" or not res.get("result_path"):
                            continue
                        cand = cand_by_sym.get(res.get("id", ""))
                        if not cand:
                            continue
                        try:
                            rp = res["result_path"]
                            recs = json.loads(project_path(rp).read_bytes()).get("records", [])
                            new_bars = []
                            for r in recs:
                                dt = str(r.get("Date", ""))[:10]
                                vals = [r.get(f) for f in ("Open", "High", "Low", "Close", "Volume")]
                                if dt and all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0 for v in vals):
                                    new_bars.append({
                                        "date": dt, "open": float(vals[0]), "high": float(vals[1]),
                                        "low": float(vals[2]), "close": float(vals[3]), "volume": float(vals[4]),
                                        "has_ohlcv": True,
                                    })
                            new_bars.sort(key=lambda b: b["date"])
                            if len(new_bars) >= 220:
                                cand["bars"] = new_bars[-250:]
                                cand["has_ohlcv"] = True
                                stage_b_upgraded += 1
                                item_save = {**res, "summary": self._build_archive_summary(recs, has_volume=True)}
                                archive_updates.append((cand["market"], cand["ticker"], json.dumps(item_save, ensure_ascii=False)))
                        except Exception:
                            continue
                    if archive_updates:
                        with self._connect() as conn:
                            conn.executemany("INSERT OR REPLACE INTO market_archive VALUES (?,?,?)", archive_updates)
                        self._invalidate_caches(archive_changed=True)
            except Exception:
                pass

        sorted_rets = sorted(all_1y_returns) or [0.0]
        sepa_engine = SepaBuySignalEngine()
        pivot_ready_out: List[Dict[str, Any]] = []
        watchlist_out: List[Dict[str, Any]] = []

        for cand in stage_a_pool:
            from bisect import bisect_right

            rs_rank = round(100.0 * bisect_right(sorted_rets, cand["ret_1y"]) / max(1, len(sorted_rets)), 1)
            rs_rank = max(70.0 if cand["ret_1y"] > 0.1 else 50.0, min(99.0, rs_rank))
            bars_l = cand["bars"]
            tk = cand["ticker"]
            mkt = cand["market"]

            if cand["has_ohlcv"]:
                vols = [b["volume"] for b in bars_l if b["volume"] > 0]
                avg_v50 = fmean(vols[-51:-1]) if len(vols) >= 2 else (vols[-1] if vols else 1.0)
                cur_vol = vols[-1] if vols else avg_v50
                dry_min = min(vols[-15:]) if vols else avg_v50
                swings = extract_vcp_contractions(bars_l, lookback=60)
                contr_pcts = [s["drop_pct"] for s in swings] or [max(1.5, round(cand["pullback_pct"], 1))]
                pivot_px = round(max(b["high"] for b in bars_l[-25:]), 2)
                base_dur = sum(s["duration_days"] for s in swings) or 30
                facts = SepaInputFacts(
                    ticker=tk, val_current_price=cand["last_c"],
                    val_ma_50=cand["ma50"], val_ma_150=cand["ma150"], val_ma_200=cand["ma200"],
                    val_ma_200_20d_ago=cand["ma200_20d_ago"],
                    val_low_52w=cand["low_52w"], val_high_52w=cand["high_52w"],
                    num_rs_rank=max(70.0, rs_rank), val_pivot_price=pivot_px,
                    pct_recent_contractions=contr_pcts, days_base_duration=base_dur,
                    num_current_volume=cur_vol, num_avg_volume_50d=avg_v50,
                    num_dryup_volume_min=dry_min, market=mkt,
                )
                sig_res = sepa_engine.evaluate_buy_signal(facts)
                dry_ratio = round(dry_min / max(1.0, avg_v50), 3)
                last_c_pct = round(contr_pcts[-1], 1)
                min_vol_floor = 50_000.0 if mkt == "US" else 15_000.0
                is_otc_noise = (mkt == "US" and len(tk) == 5 and tk.endswith(("F", "Y")))
                is_liquid = (avg_v50 >= min_vol_floor) and not is_otc_noise
                is_pivot = bool(
                    is_liquid and dry_ratio >= 0.05 and (
                        sig_res.status_buy_signal in (BuySignalTier.PIVOT_TRIGGERED.value, BuySignalTier.SQUAT_REVERSAL_WATCH.value)
                        or sig_res.status_vcp_contraction == VcpContractionStatus.TIGHT_PIVOT_READY.value
                        or (len(contr_pcts) >= 2 and last_c_pct <= 9.0 and dry_ratio <= 0.75 and cand["pullback_pct"] <= 15.0)
                    )
                )
                item_dict = {
                    "ticker": tk, "market": mkt, "company_name": tk, "cik_or_code": tk,
                    "decision_action": "Stage_2_Pivot_Ready" if is_pivot else "Watchlist_Forming",
                    "latest_price": round(cand["last_c"], 2), "pivot_price": pivot_px,
                    "dryup_ratio": dry_ratio, "last_contraction_pct": last_c_pct,
                    "contractions_count": len(contr_pcts),
                    "vcp_code": sig_res.technical_footprint_code,
                    "gain_from_52w_low_pct": round(cand["gain_pct"], 1),
                    "pullback_from_52w_high_pct": round(cand["pullback_pct"], 1),
                    "business_rationale_zh": sig_res.narrative_zh[:160],
                    "asset_category": "Growth_Equity",
                    "price_basis": "ohlcv",
                }
                if is_pivot:
                    pivot_ready_out.append(item_dict)
                else:
                    watchlist_out.append(item_dict)
                diagnostics.setdefault(tk, {
                    "as_of": bars_l[-1]["date"], "close": cand["last_c"],
                    "ma_50": cand["ma50"], "ma_150": cand["ma150"],
                    "ma_200": cand["ma200"], "ma_200_20d_ago": cand["ma200_20d_ago"],
                    "low_52w": cand["low_52w"], "high_52w": cand["high_52w"],
                    "volume_vs_prior_50d": round(cur_vol / max(1.0, avg_v50), 2),
                })
            else:
                watchlist_out.append({
                    "ticker": tk, "market": mkt, "company_name": tk, "cik_or_code": tk,
                    "decision_action": "Watchlist_Forming",
                    "latest_price": round(cand["last_c"], 2),
                    "pivot_price": round(cand["high_52w"], 2),
                    "dryup_ratio": 1.0, "last_contraction_pct": round(cand["pullback_pct"], 1),
                    "contractions_count": 0,
                    "vcp_code": "仅收盘趋稳(待OHLCV)",
                    "gain_from_52w_low_pct": round(cand["gain_pct"], 1),
                    "pullback_from_52w_high_pct": round(cand["pullback_pct"], 1),
                    "business_rationale_zh": "Stage-A 收盘多头排列确立，待 Stage-B 同步日内振幅与地量数据。",
                    "asset_category": "Growth_Equity",
                    "price_basis": "close_series",
                })

        pivot_ready_out.sort(key=lambda x: (x["dryup_ratio"], x["last_contraction_pct"], x["pullback_from_52w_high_pct"]))
        watchlist_out.sort(key=lambda x: (x["price_basis"] != "ohlcv", x["dryup_ratio"], x["pullback_from_52w_high_pct"]))

        if is_prod_db and (pivot_ready_out or watchlist_out):
            out_path = project_path("data/screening/qualified_candidates.json")
            out_path.parent.mkdir(parents=True, exist_ok=True)
            payload = {
                "title": "全盘两段式 SEPA/VCP 初筛准入总账 (Qualified Screening Candidates)",
                "updated_at": utc_now(),
                "source_result_chunks_count": len(all_1y_returns),
                "market_chunks_breakdown": {
                    "US": sum(1 for c in (pivot_ready_out + watchlist_out) if c["market"] == "US"),
                    "JP": sum(1 for c in (pivot_ready_out + watchlist_out) if c["market"] == "JP"),
                },
                "total_qualified_count": len(pivot_ready_out) + len(watchlist_out),
                "tier0_pivot_ready_count": len(pivot_ready_out),
                "tier1_watchlist_count": len(watchlist_out),
                "asset_category_breakdown": {"Growth_Equity": len(pivot_ready_out) + len(watchlist_out)},
                "pivot_ready_candidates": pivot_ready_out,
                "watchlist_candidates": watchlist_out,
                "categorized_candidates": {"growth_equity": pivot_ready_out},
            }
            out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

        status = "SUCCESS" if pivot_ready_out else ("PARTIAL_SUCCESS" if diagnostics or stage_a_pool else "BLOCKED")
        return status, {
            "message": (
                f"两段式全市场初筛完成：扫描 {len(all_1y_returns)} 只≥200日归档标的，Stage-A 多头趋势 {len(stage_a_pool)} 只，"
                f"Stage-B 新补 OHLCV {stage_b_upgraded} 只，枢轴就绪 {len(pivot_ready_out)} 只 · 观察池 {len(watchlist_out)} 只"
            ),
            "history_ready": len(diagnostics),
            "stage_a_count": len(stage_a_pool),
            "stage_b_upgraded": stage_b_upgraded,
            "pivot_ready_count": len(pivot_ready_out),
            "watchlist_count": len(watchlist_out),
            "trend_inputs": dict(list(diagnostics.items())[:25]),
            "trend_inputs_count": len(diagnostics),
        }

    def _execute_indicator_update(self, run):
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        snapshot = WatersourceTerminalService().get_latest_indicators()["data"]
        indicators = [item for item in snapshot["indicators"]
                      if item["value"] is not None and item["id"] != "SEPA_BREADTH"]
        indicators.extend(self.macro_indicators())
        indicators.extend(self._market_width())
        for item in indicators:
            self._record_item(run, "SUCCESS", f"{item['name_zh']} · 数据时点 {item['as_of']} · {item['source']}")
        status = "PARTIAL_SUCCESS" if indicators else "BLOCKED"
        return status, {
            "message": f"核对或计算 {len(indicators)} 项有归档依据的指标，覆盖范围见各项底稿",
            "indicators": indicators, "updated_count": len(indicators),
        }

    def _market_width(self):
        """按同一交易日统计具备足够日线的普通股样本。"""
        indicators = []
        for market in ("US", "JP"):
            samples = {}
            for item, records in self._archived_records(f"{market}_DAILY"):
                if item["provider"] != "yfinance" or item["id"] in {"SPY", "QQQ", "IWM", "^VIX", "1306.T"}:
                    continue
                closes = {str(row["Date"])[:10]: row["Close"] for row in records
                          if row.get("Date") and isinstance(row.get("Close"), (int, float))
                          and math.isfinite(row["Close"]) and row["Close"] > 0}
                if closes:
                    samples[item["id"]] = closes
            if not samples:
                continue
            day = max(max(closes) for closes in samples.values())
            for window in (50, 200):
                eligible = [sorted(closes.items())[-window:] for closes in samples.values()
                            if day in closes and len(closes) >= window]
                if not eligible:
                    continue
                above = sum(series[-1][1] > fmean(close for _, close in series) for series in eligible)
                percent = round(100 * above / len(eligible), 2)
                indicators.append({
                    "id": f"{market}_BREADTH_{window}", "name_zh": f"{'美股' if market == 'US' else '日股'}样本 {window} 日均线宽度",
                    "value": percent, "display_value": f"{percent}%", "unit": "%", "as_of": day,
                    "data_status": "ARCHIVED_BASELINE", "signal_zh": f"{above}/{len(eligible)} 个合格样本位于均线上方",
                    "source": f"{market}_DAILY 日线归档", "signal": "SAMPLE_BREADTH",
                })
        return indicators

    def latest_sample_width(self):
        with self._connect() as conn:
            row = conn.execute("SELECT result FROM runs WHERE task='INDICATOR_UPDATE' "
                               "AND status='PARTIAL_SUCCESS' ORDER BY rowid DESC LIMIT 1").fetchone()
        return [item for item in json.loads(row["result"]).get("indicators", [])
                if item.get("signal") == "SAMPLE_BREADTH"] if row else []

    def macro_indicators(self):
        """把已校验摘要的 FRED 序列投影到首页的宏观指标契约."""
        labels = {"DGS10": "美国 10 年期国债收益率", "EFFR": "美国有效联邦基金利率"}
        for item, records in self._archived_records("US_DAILY", ids_filter=set(labels)):
            series = item["id"]
            if item["provider"] != "fred_csv" or series not in labels or not records:
                continue
            for row in reversed(records):
                date = row.get("observation_date") or row.get("DATE")
                try:
                    value = float(row.get(series))
                except (TypeError, ValueError):
                    continue
                if not date or not math.isfinite(value):
                    continue
                yield {"id": series, "name_zh": labels[series], "value": value, "display_value": f"{value:.2f}%",
                       "unit": "%", "as_of": date, "data_status": "ARCHIVED_BASELINE", "source": "FRED 时序归档"}
                break

    def latest_company_financial_metric(self, ticker):
        with self._connect() as conn:
            row = conn.execute("SELECT result FROM runs WHERE task='FINANCE_CALC' "
                               "AND status='PARTIAL_SUCCESS' ORDER BY rowid DESC LIMIT 1").fetchone()
        return json.loads(row["result"]).get("calculations", {}).get(ticker) if row else None

    def _record_item(self, run, status, message):
        with self._connect() as conn:
            self._log(conn, run["task"], status, message, run["run_id"])

    def _execute_finance_calc(self, run):
        from finance_tools.governance_and_pipeline.service import calculate
        from financial_core.engines.sec_edgar_collector import OfficialSecEdgarCollector
        from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

        audit_status, audit_result = self.audit()
        if audit_status != "SUCCESS":
            return audit_status, audit_result
        records = read("data/pipeline_state/sec_collection_progress.json").get("records", {})
        results = {}
        gaps = 0
        for ticker, record in records.items():
            if not isinstance(record, dict) or not record.get("source_filing"):
                gaps += 1
                self._record_item(run, "BLOCKED", f"{ticker} · 进度表缺少官方原档引用")
                continue
            try:
                cik = str(record.get("cik", ""))
                if not cik.isdigit():
                    raise ValueError("缺少有效 CIK")
                path = f"data/official_filings/sec/CIK{cik.zfill(10)}.json"
                raw = read(path)
                filing = OfficialSecEdgarCollector.extract_aligned_financial_facts(raw, ticker)
                facts = UnifiedDataCollectionGateway.ingest_company_financials(ticker, "US", asdict(filing))
                if facts["net_income"] is None:
                    raise ValueError("缺少同一财报期净利润")
                result = calculate("financial_ratio", {
                    "operation": "roa", "numerator": facts["net_income"], "denominator": facts["total_assets"],
                })
            except (ValueError, TypeError, KeyError, FileNotFoundError) as exc:
                gaps += 1
                self._record_item(run, "BLOCKED", f"{ticker} · {exc}")
                continue
            results[ticker] = {"roa": result["result"]["value"], "source_filing": facts["source_filing"],
                               "period": filing.fiscal_year_end, "source_path": path, "input_sha256": result["input_sha256"]}
            self._record_item(run, "SUCCESS", f"{ticker} · 三表平账及期末资产收益率计算完成")
        status = "PARTIAL_SUCCESS" if results else "BLOCKED"
        return status, {"message": f"已算出 {len(results)} 家期末资产收益率，{gaps} 家本地财报输入不足；情景估值等待经核对的专用输入",
                        "calculations": results, "missing_count": gaps}

    def _execute_incremental_collect(self, run):
        path = project_path("data/browser-search/replenishment_tasks.json")
        if not path.is_file():
            return "BLOCKED", {"message": "缺少官方原文补数清单"}
        manifest = json.loads(path.read_text(encoding="utf-8"))
        tasks = manifest if isinstance(manifest, list) else manifest.get("tasks", [])
        count = len(tasks)
        return ("PARTIAL_SUCCESS" if count else "SUCCESS"), {
            "message": f"本地补数清单已核对，{count} 项等待官方原文",
            "queue_pending_count": count,
        }

    def _execute_quote_collect(self, run):
        from scripts.concurrent_sheets_quote_collector import ConcurrentSheetsQuoteCollector
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService

        try:
            collector = ConcurrentSheetsQuoteCollector(data_root=PROJECT_ROOT / "data")
            shards = collector.create_shards()
            # 将指数、FX 基准及本地仍处于超期状态的活跃股票全部纳入本轮 20x 批量报价刷新，消除超期阻断陈账
            existing = {item["ticker"].upper() for s in shards for item in s.tickers}
            extra = [t.removesuffix(".T") for mk in BENCHMARKS.values() for t in mk if t.removesuffix(".T").upper() not in existing]
            try:
                raw_quotes, _ = WatersourceTerminalService(project_root=PROJECT_ROOT, auto_seed_board=False)._read_latest_raw_quotes()
                stale_raw = [
                    tk for tk, q in raw_quotes.items()
                    if not q.get("is_valid") and tk.upper() not in existing and tk != "^N225VI"
                ]
                extra.extend(t for t in stale_raw if t not in extra)
            except Exception:
                pass
            if extra:
                shards.extend(collector.create_shards(tickers_filter=extra, chunk_size=40))
            res = collector.collect_all(shards=shards, max_workers=4, dry_run=False)
            msg = f"已通过公开批量接口同步 {res.successful_tickers}/{res.total_tickers} 只重点标的与宏观指数最新报价"
            status = "SUCCESS" if res.successful_tickers > 0 and res.failed_tickers == 0 else ("PARTIAL_SUCCESS" if res.successful_tickers > 0 else "BLOCKED")
            return status, {
                "message": msg,
                "total_tickers": res.total_tickers,
                "successful_tickers": res.successful_tickers,
                "failed_tickers": res.failed_tickers,
                "elapsed_seconds": round(res.elapsed_seconds, 2),
                "receipt_file": res.receipt_file,
            }
        except Exception as e:
            data = WatersourceTerminalService().get_market_quotes()["data"]
            valid = sum(bool(quote.get("is_valid")) for quote in data["all_quotes"])
            return ("PARTIAL_SUCCESS" if valid else "BLOCKED"), {
                "message": f"行情批量拉取异常，本地归档中 {valid} 项通过时效门禁: {e}",
                "verified_count": valid, "blocked_count": len(data["stale_blocked_tickers"]),
            }

    def _execute_full_universe_collect(self, run):
        """动态全盘活跃普通股分批轮询补数器 (US+JP 每轮各推进至多 1,000 只，支持断点续传)."""
        from bisect import bisect_right

        sources = read("data/ingestion-sources.json")["sources"]
        total_collected = 0
        market_stats: Dict[str, Any] = {}

        for market in ("US", "JP"):
            zone = MARKET_SESSIONS[market][0]
            now_local = datetime.now(zone)
            target_date_str = ExchangeCalendarEngine.resolve_target_trading_day(market, now_local).isoformat()
            codes = market_symbols(market)
            archived_map: Dict[str, List[Dict[str, Any]]] = {}
            for item, records in self._archived_records(f"{market}_DAILY"):
                if records:
                    archived_map[item["id"]] = records

            with self._connect() as conn:
                cursor_row = conn.execute("SELECT last_symbol FROM market_cursor WHERE market=?", (market,)).fetchone()
            offset = bisect_right(codes, cursor_row["last_symbol"]) if cursor_row else 0
            rotated = codes[offset:] + codes[:offset]

            sweep = self._run_spark_batch_sweep(
                market=market,
                ordered_candidates=rotated,
                target_date_str=target_date_str,
                archived_map=archived_map,
                sources=sources,
                core_set=self._core_symbol_set(market, set(codes)),
                dead_set=self._load_recent_dead_symbols(target_date_str),
                max_symbols=1000,
                run_id=run["run_id"],
            )
            if sweep.get("cursor"):
                with self._connect() as conn:
                    conn.execute("INSERT OR REPLACE INTO market_cursor VALUES (?,?)", (market, sweep["cursor"]))
            cnt = len(sweep["collected_codes"])
            total_collected += cnt
            recon = MarketReconciliationEngine.reconcile_target_day(
                market=market,
                target_date=target_date_str,
                universe_symbols=codes,
                archived_records=archived_map,
                error_symbols=set(sweep.get("failed_codes", [])),
                core_symbols=self._core_symbol_set(market, set(codes)),
            )
            market_stats[market] = {
                "newly_collected": cnt,
                "matched_count": recon.matched_count,
                "universe_count": recon.universe_count,
                "coverage_rate_pct": recon.coverage_rate_pct,
                "next_cursor": sweep.get("cursor"),
            }

        us_s = market_stats.get("US", {})
        jp_s = market_stats.get("JP", {})
        msg = (
            f"动态全盘轮询补数完成：本轮新归档 {total_collected} 只活跃标的日线"
            f"（美股目标日 {us_s.get('matched_count', 0)}/{us_s.get('universe_count', 0)}，"
            f"日股目标日 {jp_s.get('matched_count', 0)}/{jp_s.get('universe_count', 0)}）"
        )
        return ("SUCCESS" if total_collected > 0 or (us_s.get("matched_count", 0) > 0 and jp_s.get("matched_count", 0) > 0) else "PARTIAL_SUCCESS"), {
            "message": msg,
            "total_tickers": total_collected,
            "markets": market_stats,
        }

    def _execute_stock_dossier_collect(self, run):
        """精准执行单票全维度数据收集与自动估值（行情、OHLCV日线、三表平账、DCF走廊、事件穿透）."""
        clean_ticker = (run.get("slot") or "NVDA").strip().upper()
        try:
            self.sync_symbol_ohlcv(clean_ticker, refresh=True)
        except Exception:
            pass
        from financial_reporting.watersource_terminal_service import WatersourceTerminalService
        from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

        svc = WatersourceTerminalService()
        dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean_ticker)
        code, val_res = svc.auto_calculate_company_valuation(clean_ticker)

        if code == 200 and val_res.get("data"):
            v = val_res["data"]
            c = v.get("valuation_corridor") or {}
            cur_p = c.get("current_price")
            fair = c.get("base_fair_value", {}).get("value_per_share")
            msg = f"{clean_ticker} · 个股分析全维度数据拉取就绪 · 现价 ${cur_p} · 公允价值 ${fair} · 平账自检通过"
            self._record_item(run, "SUCCESS", msg)
            return "SUCCESS", {
                "message": msg,
                "ticker": clean_ticker,
                "price": cur_p,
                "fair_value": fair,
                "verdict": c.get("valuation_verdict"),
            }
        elif dossier:
            raw = dossier.get("raw_financials_table") or {}
            msg = f"{clean_ticker} · 官方三表与商业档案已核验归档 · 待实时交易时段或无风险利率对齐"
            self._record_item(run, "PARTIAL_SUCCESS", msg)
            return "PARTIAL_SUCCESS", {
                "message": msg,
                "ticker": clean_ticker,
                "filing": raw.get("source"),
            }
        else:
            msg = f"{clean_ticker} · 已加入官方原文增量补数队列，等待公开监管或交易所归档"
            self._record_item(run, "BLOCKED", msg)
            return "BLOCKED", {
                "message": msg,
                "ticker": clean_ticker,
            }
