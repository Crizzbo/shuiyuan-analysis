"""事件雷达高频收集与调度中枢 (Event Radar Collector & Scheduler).

本模块实现第一阶段的核心调度与采集功能:
1. 自发断网检测与平滑自治恢复 (NetworkHealthWatchdog);
2. 断点续传、SHA-256 指纹排重与进度管理 (RadarProgressManager);
3. 选项 2-B 统一微型模型摘要生成与 P0/P1 重大事件触发门禁;
4. 市场时段自适应调度 (盘前 5 分钟、盘中 15 分钟、休市 60 分钟).
"""

from contextlib import closing
from datetime import datetime, timezone, timedelta
import json
import logging
import os
from pathlib import Path
import re
import socket
import sqlite3
import time
from typing import Any, Callable, Dict, List, Optional, Tuple
import xml.etree.ElementTree as ET

from financial_core.engines.event_radar_engine import (
    EventRadarEngine,
    EventSeverity,
    EventCategory,
    RawNewsItem,
    StructuredEventSummary,
)
from .event_distillation_engine import EventDistillationEngine
from financial_core.engines.event_radar.event_dedupe import normalize_title, title_time_key

logger = logging.getLogger(__name__)


class NetworkHealthWatchdog:
    """自发断网检测与自治恢复看门狗."""

    DEFAULT_PROBES = [
        {"host": "8.8.8.8", "port": 53, "provider": "Google_Public_DNS"},
        {"host": "1.1.1.1", "port": 53, "provider": "Cloudflare_DNS"},
    ]

    def __init__(
        self,
        probe_endpoints: Optional[List[Dict[str, Any]]] = None,
        timeout_sec: float = 1.5,
        max_offline_retries: int = 5,
        backoff_intervals: Optional[List[int]] = None,
    ):
        self.probe_endpoints = probe_endpoints or self.DEFAULT_PROBES
        self.timeout_sec = timeout_sec
        self.max_offline_retries = max_offline_retries
        self.backoff_intervals = backoff_intervals or [5, 15, 30, 60, 120]

    def check_connectivity(self) -> Tuple[bool, str, float]:
        """向权威无状态节点发送极轻量 Socket 探测.

        返回: (is_online, connected_node, latency_ms)
        """
        for probe in self.probe_endpoints:
            host = probe.get("host", "8.8.8.8")
            port = int(probe.get("port", 53))
            start_t = time.perf_counter()
            try:
                with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
                    sock.settimeout(self.timeout_sec)
                    sock.connect((host, port))
                latency_ms = (time.perf_counter() - start_t) * 1000.0
                return True, f"{probe.get('provider', host)} ({host}:{port})", round(latency_ms, 2)
            except Exception:
                continue
        return False, "ALL_PROBES_UNREACHABLE", -1.0

    def wait_for_recovery(
        self,
        max_retries: Optional[int] = None,
        sleep_func: Callable[[float], None] = time.sleep,
        on_status_change: Optional[Callable[[str, str], None]] = None,
    ) -> bool:
        """断网时执行指数退避静默挂起，不抛异常崩溃，等待网络自愈."""
        retries = max_retries if max_retries is not None else self.max_offline_retries
        for attempt in range(1, retries + 1):
            interval_idx = min(attempt - 1, len(self.backoff_intervals) - 1)
            wait_time = self.backoff_intervals[interval_idx]

            msg = (
                f"[断网自治看门狗] 检测到外部网络连接中断。进入静默等待第 {attempt}/{retries} 次，"
                f"将在 {wait_time} 秒后自动重试..."
            )
            if on_status_change:
                on_status_change("OFFLINE_HOLD", msg)
            else:
                logger.warning(msg)

            sleep_func(wait_time)

            is_online, node, lat = self.check_connectivity()
            if is_online:
                recover_msg = f"[断网自治看门狗] 网络已自愈恢复！成功连接至 {node}，延迟 {lat}ms。"
                if on_status_change:
                    on_status_change("RECOVERED", recover_msg)
                else:
                    logger.info(recover_msg)
                return True

        fail_msg = f"[断网自治看门狗] 已达到最大重试次数 ({retries}次)，网络未能恢复。"
        if on_status_change:
            on_status_change("RETRY_EXHAUSTED", fail_msg)
        return False


class RadarProgressManager:
    """断点续传、SHA-256 唯一指纹排重与进度账本管理器."""

    def __init__(
        self,
        checkpoint_path: str = "data/ledger/event_radar_checkpoint.json",
        max_hash_history_size: int = 10000,
    ):
        self.checkpoint_path = Path(checkpoint_path)
        self.max_hash_history_size = max_hash_history_size
        self._state: Dict[str, Any] = {
            "version": "1.0.0",
            "last_successful_timestamp": "1970-01-01T00:00:00Z",
            "processed_hashes": [],
            "cumulative_metrics": {
                "total_scanned": 0,
                "total_filtered_in": 0,
                "total_summarized": 0,
                "total_p0_p1_triggered": 0,
                "total_estimated_tokens": 0,
            },
            "recent_triggered_events": [],
        }
        self.load_checkpoint()

    def load_checkpoint(self) -> Dict[str, Any]:
        """读取本地不可篡改状态账本."""
        if self.checkpoint_path.is_file():
            try:
                with open(self.checkpoint_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        self._state.update(data)
            except Exception as e:
                logger.warning("读取断点账本异常，使用初始状态: %s", e)
        return self._state

    def is_hash_processed(self, raw_hash: str) -> bool:
        """检查文章哈希是否已在历史处理指纹库中 (秒级幂等排重)."""
        return raw_hash in self._state.get("processed_hashes", [])

    def record_processed_hash(self, raw_hash: str) -> None:
        """记录新处理的哈希指纹，超出容量上限时自动滑动丢弃最旧项."""
        hashes = self._state.setdefault("processed_hashes", [])
        if raw_hash not in hashes:
            hashes.append(raw_hash)
            if len(hashes) > self.max_hash_history_size:
                self._state["processed_hashes"] = hashes[-self.max_hash_history_size:]

    def save_checkpoint(
        self,
        current_timestamp: str,
        cycle_metrics: Dict[str, int],
        new_triggered_events: Optional[List[Dict[str, Any]]] = None,
    ) -> None:
        """原子安全落盘当前状态水位线与累计指标."""
        self._state["last_successful_timestamp"] = current_timestamp

        cum = self._state.setdefault("cumulative_metrics", {})
        cum["total_scanned"] = cum.get("total_scanned", 0) + cycle_metrics.get("scanned", 0)
        cum["total_filtered_in"] = cum.get("total_filtered_in", 0) + cycle_metrics.get("filtered_in", 0)
        cum["total_summarized"] = cum.get("total_summarized", 0) + cycle_metrics.get("summarized", 0)
        cum["total_p0_p1_triggered"] = cum.get("total_p0_p1_triggered", 0) + cycle_metrics.get("p0_p1_triggered", 0)
        cum["total_estimated_tokens"] = cum.get("total_estimated_tokens", 0) + cycle_metrics.get("estimated_tokens", 0)

        if new_triggered_events:
            history = self._state.setdefault("recent_triggered_events", [])
            history.extend(new_triggered_events)
            # 保留最近 50 条触发记录
            self._state["recent_triggered_events"] = history[-50:]

        # 确保父级目录存在
        self.checkpoint_path.parent.mkdir(parents=True, exist_ok=True)

        temp_path = self.checkpoint_path.with_suffix(".tmp")
        with open(temp_path, "w", encoding="utf-8") as f:
            json.dump(self._state, f, ensure_ascii=False, indent=2)
        temp_path.replace(self.checkpoint_path)

    @property
    def state(self) -> Dict[str, Any]:
        return self._state


class RadarDatabaseManager:
    """事件雷达 SQLite 数据库持久化管理器.

    维护两大核心表:
    1. radar_events: 记录全量收集与提纯的事实条目 (时间戳、信源、分类、物理影响、涉及实体、分部、烈度评级与深研门禁状态).
    2. collection_cycles: 记录每次定时巡检轮次的历史审计 (时间戳、交易时段、探针延迟、扫描统计与 Token 消耗).
    """

    def __init__(self, db_path: str = "data/ledger/event_radar.sqlite3"):
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _init_db(self) -> None:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS radar_events (
                    event_id TEXT PRIMARY KEY,
                    raw_hash TEXT UNIQUE,
                    collected_at TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    source_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    title TEXT NOT NULL,
                    micro_physical_impact TEXT NOT NULL,
                    involved_entities TEXT NOT NULL,
                    affected_business_segments TEXT NOT NULL,
                    estimated_duration TEXT NOT NULL,
                    severity_level TEXT NOT NULL,
                    requires_deep_analysis INTEGER NOT NULL,
                    url TEXT,
                    raw_content TEXT,
                    credibility_tier TEXT DEFAULT 'Tier3_Mainstream_Wire',
                    credibility_score REAL DEFAULT 0.8,
                    verification_status TEXT DEFAULT 'Corroborated_Report',
                    verification_note TEXT DEFAULT '主流财经通讯社通告'
                )
            """)
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS collection_cycles (
                    cycle_id TEXT PRIMARY KEY,
                    cycle_timestamp TEXT NOT NULL,
                    market_session TEXT NOT NULL,
                    status TEXT NOT NULL,
                    active_probe_node TEXT NOT NULL,
                    probe_latency_ms REAL NOT NULL,
                    scanned_count INTEGER NOT NULL,
                    filtered_in_count INTEGER NOT NULL,
                    summarized_count INTEGER NOT NULL,
                    p0_p1_triggered_count INTEGER NOT NULL,
                    estimated_tokens_consumed INTEGER NOT NULL
                )
            """)
            # 平滑增量表结构迁移：检查并自动补齐新字段 (必须在创建新列索引前执行)
            cursor.execute("PRAGMA table_info(radar_events)")
            existing_cols = {row[1] for row in cursor.fetchall()}
            new_columns = [
                ("credibility_tier", "TEXT DEFAULT 'Tier3_Mainstream_Wire'"),
                ("credibility_score", "REAL DEFAULT 0.8"),
                ("verification_status", "TEXT DEFAULT 'Corroborated_Report'"),
                ("verification_note", "TEXT DEFAULT '主流财经通讯社通告'"),
                ("evidence_path", "TEXT DEFAULT NULL"),
                ("evidence_sha256", "TEXT DEFAULT NULL"),
                ("verified_at", "TEXT DEFAULT NULL"),
            ]
            for col_name, col_def in new_columns:
                if col_name not in existing_cols:
                    cursor.execute(f"ALTER TABLE radar_events ADD COLUMN {col_name} {col_def}")

            cursor.execute("CREATE INDEX IF NOT EXISTS idx_radar_events_severity ON radar_events (severity_level)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_radar_events_published ON radar_events (published_at)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_radar_events_requires_deep ON radar_events (requires_deep_analysis)")
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_radar_events_verif_status ON radar_events (verification_status)")

            conn.commit()

    # 重复入库同一事件时更新的字段；已人工核验（有 verified_at 或已是 Confirmed_Fact）的事件，
    # 核验相关字段保留原值，凭据路径 / 摘要 / 核验时间不在插入列里，始终不动
    _UPSERT_PLAIN_COLUMNS = (
        "collected_at", "published_at", "source_name", "category", "title", "micro_physical_impact",
        "involved_entities", "affected_business_segments", "estimated_duration", "severity_level", "url", "raw_content",
    )
    _UPSERT_VERIFICATION_COLUMNS = (
        "requires_deep_analysis", "credibility_tier", "credibility_score", "verification_status", "verification_note",
    )

    @classmethod
    def _upsert_set_clause(cls) -> str:
        verified = "(radar_events.verified_at IS NOT NULL OR radar_events.verification_status = 'Confirmed_Fact')"
        parts = [f"{c} = excluded.{c}" for c in cls._UPSERT_PLAIN_COLUMNS]
        parts += [f"{c} = CASE WHEN {verified} THEN radar_events.{c} ELSE excluded.{c} END"
                  for c in cls._UPSERT_VERIFICATION_COLUMNS]
        return ", ".join(parts)

    def insert_event(self, summary: StructuredEventSummary, item: RawNewsItem, collected_at: str) -> None:
        set_clause = self._upsert_set_clause()
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            # 不用 INSERT OR REPLACE：它会先删旧行再插入，人工核验留下的凭据与核验时间会被清空
            cursor.execute(f"""
                INSERT INTO radar_events (
                    event_id, raw_hash, collected_at, published_at, source_name,
                    category, title, micro_physical_impact, involved_entities,
                    affected_business_segments, estimated_duration, severity_level,
                    requires_deep_analysis, url, raw_content,
                    credibility_tier, credibility_score, verification_status, verification_note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(raw_hash) DO UPDATE SET {set_clause}
                ON CONFLICT(event_id) DO UPDATE SET {set_clause}
            """, (
                summary.event_id,
                item.raw_hash,
                collected_at,
                item.published_at,
                summary.source_name,
                summary.category,
                re.sub(r"\s+", " ", summary.raw_title or "").strip(),
                summary.micro_physical_impact,
                json.dumps(summary.involved_entities, ensure_ascii=False),
                json.dumps(summary.affected_business_segments, ensure_ascii=False),
                summary.estimated_duration,
                summary.severity_level,
                1 if summary.requires_deep_analysis else 0,
                item.url,
                item.content[:2000],
                getattr(summary, "credibility_tier", "Tier3_Mainstream_Wire"),
                float(getattr(summary, "credibility_score", 0.8)),
                getattr(summary, "verification_status", "Corroborated_Report"),
                getattr(summary, "verification_note", "主流财经通讯社通告"),
            ))
            conn.commit()

    def find_title_time_duplicate(self, title: str, published_at: str, source_name: str) -> Optional[str]:
        """已入库的同一来源、同一发布时间、规范化标题相同的事件 ID；没有返回 None（规则见 event_dedupe）。"""
        key = title_time_key(title, published_at, source_name)
        if key is None:
            return None
        with closing(sqlite3.connect(self.db_path)) as conn:
            rows = conn.execute(
                "SELECT event_id, title FROM radar_events WHERE TRIM(published_at) = ? AND TRIM(source_name) = ?",
                (key[1], key[2]),
            ).fetchall()
        for event_id, stored_title in rows:
            if normalize_title(stored_title) == key[0]:
                return str(event_id)
        return None

    def insert_cycle(self, cycle_report: Dict[str, Any]) -> None:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cycle_id = f"CYCLE_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')[:19]}"
            cursor.execute("""
                INSERT OR REPLACE INTO collection_cycles (
                    cycle_id, cycle_timestamp, market_session, status,
                    active_probe_node, probe_latency_ms, scanned_count,
                    filtered_in_count, summarized_count, p0_p1_triggered_count,
                    estimated_tokens_consumed
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                cycle_id,
                cycle_report.get("timestamp", datetime.now(timezone.utc).isoformat()),
                cycle_report.get("market_session", "unknown"),
                cycle_report.get("status", "SUCCESS"),
                cycle_report.get("active_probe_node", "UNKNOWN"),
                float(cycle_report.get("probe_latency_ms", 0.0)),
                int(cycle_report.get("scanned_count", 0)),
                int(cycle_report.get("filtered_in_count", 0)),
                int(cycle_report.get("summarized_count", 0)),
                int(cycle_report.get("p0_p1_triggered_count", 0)),
                int(cycle_report.get("estimated_tokens_consumed", 0)),
            ))
            conn.commit()

    def query_events(
        self,
        severity_filter: Optional[List[str]] = None,
        category: Optional[str] = None,
        only_requires_deep: bool = False,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        query = "SELECT * FROM radar_events WHERE 1=1"
        params: List[Any] = []
        if severity_filter:
            placeholders = ",".join(["?"] * len(severity_filter))
            query += f" AND severity_level IN ({placeholders})"
            params.extend(severity_filter)
        if category:
            query += " AND category = ?"
            params.append(category)
        if only_requires_deep:
            query += " AND requires_deep_analysis = 1"
        query += " ORDER BY published_at DESC LIMIT ?"
        params.append(limit)

        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            results = []
            for row in rows:
                item = dict(row)
                try:
                    item["involved_entities"] = json.loads(item.get("involved_entities", "[]"))
                except Exception:
                    item["involved_entities"] = []
                try:
                    item["affected_business_segments"] = json.loads(item.get("affected_business_segments", "[]"))
                except Exception:
                    item["affected_business_segments"] = []
                item["requires_deep_analysis"] = bool(item.get("requires_deep_analysis", 0))
                results.append(item)
            return results

    def get_events_map_by_title(self) -> Dict[str, Dict[str, Any]]:
        """按标题索引已落盘事件的元数据映射表，供调度器与新闻流快速注记。

        分类、重要性、涉及主体与摘要按原标题、正文与信源现场重算（旧记录的入库摘要可能来自关键词模板，不采用）。
        """
        radar_map: Dict[str, Dict[str, Any]] = {}
        if not self.db_path.exists():
            return radar_map
        try:
            import re
            engine = EventDistillationEngine()
            with sqlite3.connect(f"file:{self.db_path.as_posix()}?mode=ro", uri=True) as conn:
                conn.row_factory = sqlite3.Row
                cursor = conn.cursor()
                cursor.execute(
                    "SELECT title, source_name, raw_content, verification_status FROM radar_events"
                )
                for row in cursor.fetchall():
                    raw_t = row["title"] or ""
                    view = engine.distill_single_event(raw_t, row["raw_content"] or "", row["source_name"] or "")
                    d = {
                        "title": raw_t,
                        "verification_status": row["verification_status"],
                        "category": view["category"],
                        "severity_level": view["severity_level"],
                        "involved_entities": view["involved_entities"],
                        "micro_physical_impact": view["micro_physical_impact"],
                    }
                    radar_map[raw_t] = d
                    norm_k = re.sub(r"\s+", " ", raw_t).strip().lower()
                    if norm_k:
                        radar_map[norm_k] = d
        except Exception:
            pass
        return radar_map

    def query_cycles(self, limit: int = 20) -> List[Dict[str, Any]]:
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM collection_cycles ORDER BY cycle_timestamp DESC LIMIT ?", (limit,))
            return [dict(row) for row in cursor.fetchall()]

    def query_summary_statistics(self) -> Dict[str, Any]:
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*), SUM(requires_deep_analysis) FROM radar_events")
            res_events = cursor.fetchone()
            total_events = res_events[0] if res_events else 0
            total_major = res_events[1] if res_events and res_events[1] else 0

            cursor.execute("SELECT COUNT(*), SUM(scanned_count), SUM(summarized_count), SUM(estimated_tokens_consumed) FROM collection_cycles")
            res_cycles = cursor.fetchone()
            total_cycles = res_cycles[0] if res_cycles else 0
            total_scanned = res_cycles[1] if res_cycles and res_cycles[1] else 0
            total_summarized = res_cycles[2] if res_cycles and res_cycles[2] else 0
            total_tokens = res_cycles[3] if res_cycles and res_cycles[3] else 0

            return {
                "total_events_stored": total_events or 0,
                "total_major_p0_p1": total_major or 0,
                "total_cycles_executed": total_cycles or 0,
                "total_scanned_news": total_scanned or 0,
                "total_summarized": total_summarized or 0,
                "total_tokens_burned": total_tokens or 0,
            }

    def confirm_event_verification(
        self,
        event_id: str,
        evidence_path: str,
        evidence_sha256: str,
        verified_at: str,
        note: Optional[str] = None,
    ) -> bool:
        """完成官方凭据核验并执行信源提级与传闻熔断解除 (买方闭环)."""
        actual_note = note or "经官方监管/交易所/当事方公报原文比对核实，解除传闻熔断"
        with sqlite3.connect(self.db_path) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                UPDATE radar_events
                SET verification_status = 'Confirmed_Fact',
                    credibility_tier = 'Tier1_Official_Regulatory',
                    credibility_score = 1.0,
                    requires_deep_analysis = 1,
                    evidence_path = ?,
                    evidence_sha256 = ?,
                    verified_at = ?,
                    verification_note = ?
                WHERE event_id = ?
            """, (evidence_path, evidence_sha256, verified_at, actual_note, event_id))
            conn.commit()
            return cursor.rowcount > 0

    def get_event_by_id(self, event_id: str) -> Optional[Dict[str, Any]]:
        """依据事件 ID 精确提取单条事实底账."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("SELECT * FROM radar_events WHERE event_id = ?", (event_id,))
            row = cursor.fetchone()
            if not row:
                return None
            item = dict(row)
            try:
                item["involved_entities"] = json.loads(item.get("involved_entities", "[]"))
            except Exception:
                item["involved_entities"] = []
            try:
                item["affected_business_segments"] = json.loads(item.get("affected_business_segments", "[]"))
            except Exception:
                item["affected_business_segments"] = []
            item["requires_deep_analysis"] = bool(item.get("requires_deep_analysis", 0))
            return item

    def list_critical_events(self, limit: int = 20) -> List[Dict[str, Any]]:
        """查询已确认的 P0/P1 重大事件 (用于买方实战监控)."""
        with sqlite3.connect(self.db_path) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute("""
                SELECT * FROM radar_events
                WHERE severity_level IN ('P0', 'P1')
                ORDER BY
                    CASE severity_level WHEN 'P0' THEN 1 WHEN 'P1' THEN 2 ELSE 3 END,
                    published_at DESC
                LIMIT ?
            """, (limit,))
            rows = cursor.fetchall()
            results = []
            for row in rows:
                item = dict(row)
                try:
                    item["involved_entities"] = json.loads(item.get("involved_entities", "[]"))
                except Exception:
                    item["involved_entities"] = []
                try:
                    item["affected_business_segments"] = json.loads(item.get("affected_business_segments", "[]"))
                except Exception:
                    item["affected_business_segments"] = []
                item["requires_deep_analysis"] = bool(item.get("requires_deep_analysis", 0))
                results.append(item)
            return results


