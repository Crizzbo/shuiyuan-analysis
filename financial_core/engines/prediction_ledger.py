"""机构级不可篡改预测与复盘账本 (Immutable Prediction & Retrospective Ledger).

遵循 Google Python 编程风格指南与《SPEC-12 系统质量工程密码学账本与全息测试验收标准》:
1. 预测记录前置锁死: 研究员/模型发布的每一次买点、目标价与安全边际，即刻写入账本并计算密码学 Hash;
2. 只追加的事件账: 预测、对账结果、复盘每写一次，就在 ledger_events 追加一条事件，记下该行全部字段
   （行号与结案状态除外）的规范化文本，并与上一条事件的签名串成一条链。三张表只是方便读取的当前状态，
   验签时逐行与事件账核对。对账结果要改写时必须写明原因，原结果留在事件账里；复盘只追加、不改写;
3. 盘面真实结果强制对账: 将后续 T+N 日真实市价、催化剂与基准指数收益率精准挂载到预测快照;
4. 篡改自检: verify_integrity() 能查出改动、删除、绕过账本直接插入的记录，以及与复盘不符的结案状态;
5. 本地 SQLite 持久化: 每次写入在同一个跨进程写锁事务里读链尾并追加，两个进程同时写也不会分叉.

启用事件账之前写入的旧记录不改动：第一次写入时把它们逐行算摘要，作为事件账的第一条（封存）记下。
以后给三张表加列时，旧行的签名文本会随之变化，必须同时调整签名口径或追加一次封存。
"""

# 1. Python 标准库
import contextlib
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import sqlite3
import threading
from typing import Any, Dict, Generator, List, Optional, Tuple

# 2. 第三方数学与科学计算库
# (纯标准库依赖，保持密码学账本零外部二进制污染)

# 3. 内部核心库 (纯相对导入，符合 Google Python 规范与单向依赖铁律)
from .prediction_contract import RATING_CODES, SETTLEMENT_RULE_FIELD, ReviewRow, verify_baseline_evidence
from .retrospective_review_engine import (
    ActualMarketOutcome,
    HistoricalPredictionSnapshot,
)

GENESIS_HASH: str = "0" * 64

# 事件账：启用后账本文件头的 user_version 记为 1，之后事件账表若整张消失即判为被删
EVENT_LOG_VERSION: int = 1
EVENT_LOG_SQL = """
    CREATE TABLE ledger_events (
        seq INTEGER PRIMARY KEY AUTOINCREMENT,
        kind TEXT NOT NULL,
        record_key TEXT NOT NULL,
        payload TEXT NOT NULL,
        note TEXT NOT NULL,
        prev_hash TEXT NOT NULL,
        hash TEXT NOT NULL,
        created_at TEXT NOT NULL
    )
"""
SEAL_KIND = "seal"
# 事件种类 → (存当前状态的表, 记录编号列, 页面与报错用的名称)
EVENT_TABLES: Dict[str, Tuple[str, str, str]] = {
    "prediction": ("predictions", "prediction_id", "预测"),
    "outcome": ("outcomes", "prediction_id", "对账结果"),
    "review": ("retrospective_reviews", "review_id", "复盘"),
}
# 自增行号与结案状态不进签名；结案状态由“有没有复盘”决定，验签时另行核对
UNSIGNED_COLUMNS = frozenset({"id", "status"})


def _canonical(data: Any) -> str:
    """规范化文本：键排序、中文不转义、紧凑分隔，同样的内容永远得到同样的文本."""
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _row_payload(row: sqlite3.Row) -> str:
    """一行记录的签名文本：除行号与结案状态外的全部字段."""
    return _canonical({k: row[k] for k in row.keys() if k not in UNSIGNED_COLUMNS})


def _event_hash(prev_hash: str, kind: str, record_key: str, payload: str, note: str, created_at: str) -> str:
    return _sha256(_canonical([prev_hash, kind, record_key, payload, note, created_at]))


class IntegrityResult(tuple):
    """兼具元组解构 (is_valid, error) 与字典/属性防伪访问 ['tampered'] 的对账结果对象."""

    def __new__(
        cls, is_valid: bool, error: Optional[str] = None
    ) -> "IntegrityResult":
        """创建不可变验签结果对象.

        Args:
            is_valid: 哈希链条是否完整无篡改.
            error: 发现篡改或哈希断裂时的详细法证错误信息 (若无错误则为 None).

        Returns:
            IntegrityResult 实例.
        """
        return super().__new__(cls, (is_valid, error))

    @property
    def is_valid(self) -> bool:
        """验签是否合法通过."""
        return self[0]

    @property
    def error(self) -> Optional[str]:
        """篡改或断链详细说明."""
        return self[1]

    @property
    def tampered(self) -> bool:
        """是否存在被恶意篡改迹象."""
        return not self[0]

    def __getitem__(self, item: Any) -> Any:
        """支持字典风格的属性防伪访问."""
        if isinstance(item, str):
            if item == "tampered":
                return not self[0]
            if item in ("is_valid", "valid"):
                return self[0]
            if item in ("error", "error_message"):
                return self[1]
            raise KeyError(f"Invalid key for IntegrityResult: {item}")
        return super().__getitem__(item)


class PredictionLedger:
    """真实可信不可篡改的预测与复盘审计底账系统 (Google Python Style Guide 设计)."""

    _global_lock = threading.RLock()

    def __init__(self, db_path: Optional[Path] = None, evidence_root: Optional[Path] = None) -> None:
        """初始化不可篡改密码学预测账本.

        Args:
            db_path: 账本 SQLite 数据库文件物理路径 (留空则默认落地在 data/ledger/ 底账).
            evidence_root: 解析买入价行情出处的项目根目录 (留空为本项目根目录).
        """
        self._lock = self._global_lock
        root = Path(__file__).resolve().parents[2]
        self.evidence_root = Path(evidence_root) if evidence_root is not None else root
        if db_path is None:
            ledger_dir = root / "data" / "ledger"
            ledger_dir.mkdir(parents=True, exist_ok=True)
            self.db_path = ledger_dir / "predictions_ledger.sqlite3"
        else:
            self.db_path = Path(db_path)
            self.db_path.parent.mkdir(parents=True, exist_ok=True)

        self._init_tables()

    @contextlib.contextmanager
    def _connection(self) -> Generator[sqlite3.Connection, None, None]:
        """安全创建与回收 SQLite 事务连接的上下文管理器 (私有方法)."""
        conn = sqlite3.connect(str(self.db_path), timeout=30.0)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
        finally:
            conn.close()

    @contextlib.contextmanager
    def _writing(self) -> Generator[sqlite3.Connection, None, None]:
        """写账本的唯一入口 (私有方法).

        进程内锁加跨进程写锁（BEGIN IMMEDIATE）：读链尾与追加在同一个事务里，两个进程同时写也不会
        读到同一个链尾；出错整体回滚。确实要写入时，先调用 _upgrade_legacy_schema 补齐旧结构并封存已有记录；
        重复登记相同内容这类不写入的调用不触发它，账本文件保持原样。
        """
        with self._lock, self._connection() as conn:
            conn.isolation_level = None
            conn.execute("BEGIN IMMEDIATE")
            try:
                yield conn
            except BaseException:
                conn.execute("ROLLBACK")
                raise
            conn.execute("COMMIT")

    def _init_tables(self) -> None:
        """新账本一次建好完整结构；已有的账本原样打开，不改动文件 (私有方法).

        下面的建表、建索引语句对已存在的表和索引不产生任何写入。旧账本缺少后来新增的列时，
        读取按“没有行情出处”处理（见 _baseline_source_sql），第一次记账前才补齐
        （见 _upgrade_legacy_schema）。因此验签、统计、页面展示、跑测试这类只读打开，
        不会让账本文件发生变化。
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS predictions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    prediction_id TEXT UNIQUE NOT NULL,
                    prev_hash TEXT NOT NULL,
                    hash TEXT NOT NULL,
                    prediction_date TEXT NOT NULL,
                    market TEXT NOT NULL,
                    ticker TEXT NOT NULL,
                    company_name TEXT NOT NULL,
                    baseline_price REAL NOT NULL,
                    rating TEXT NOT NULL,
                    safe_entry_trigger REAL NOT NULL,
                    pessimistic_floor REAL NOT NULL,
                    pessimistic_event TEXT NOT NULL,
                    neutral_fair_value REAL NOT NULL,
                    optimistic_target REAL NOT NULL,
                    optimistic_event TEXT NOT NULL,
                    tactical_action TEXT NOT NULL,
                    kelly_fraction REAL NOT NULL,
                    options_warning TEXT NOT NULL,
                    falsification_signals_json TEXT NOT NULL,
                    liquidity_profile TEXT NOT NULL,
                    counterparty_type TEXT NOT NULL,
                    second_order_thesis TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'ACTIVE',
                    created_at TEXT NOT NULL,
                    baseline_source TEXT NOT NULL DEFAULT ''
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS outcomes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    prediction_id TEXT UNIQUE NOT NULL,
                    outcome_date TEXT NOT NULL,
                    current_price REAL NOT NULL,
                    quote_timestamp TEXT NOT NULL,
                    benchmark_return_pct REAL NOT NULL,
                    realized_catalysts_json TEXT NOT NULL,
                    hash TEXT,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(prediction_id) REFERENCES predictions(prediction_id)
                )
                """
            )
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS retrospective_reviews (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    review_id TEXT UNIQUE NOT NULL,
                    prediction_id TEXT NOT NULL,
                    review_date TEXT NOT NULL,
                    realized_return_pct REAL NOT NULL,
                    excess_alpha_pct REAL NOT NULL,
                    corridor_hit INTEGER NOT NULL,
                    cognitive_bias_audit TEXT NOT NULL,
                    bayesian_prior_shift REAL NOT NULL,
                    raw_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY(prediction_id) REFERENCES predictions(prediction_id)
                )
                """
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_pred_id ON"
                " predictions(prediction_id)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_pred_ticker ON"
                " predictions(ticker)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_pred_date ON"
                " predictions(prediction_date)"
            )
            cursor.execute(
                "CREATE INDEX IF NOT EXISTS idx_outcomes_pred ON"
                " outcomes(prediction_id)"
            )
            conn.commit()

    @staticmethod
    def _columns(conn: sqlite3.Connection, table: str) -> set:
        """某张表当前实际拥有的列名 (私有方法)."""
        return {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}

    @classmethod
    def _baseline_source_sql(cls, conn: sqlite3.Connection, prefix: str = "") -> str:
        """查询语句里代表“买入价行情出处”的写法：旧账本没有这一列时按空出处处理 (私有方法)."""
        return f"{prefix}baseline_source" if "baseline_source" in cls._columns(conn, "predictions") else "''"

    @classmethod
    def _upgrade_legacy_schema(cls, conn: sqlite3.Connection) -> None:
        """记账前补齐旧账本缺少的列与事件账；只在真正写入时发生一次，只读打开不触发 (私有方法).

        买入价行情出处自 2026-12 起必填；旧记录补为空串，不影响其原有签名。
        事件账启用时，已有记录逐行算摘要，作为事件账的第一条（封存）；旧记录本身一字不改。
        """
        if "hash" not in cls._columns(conn, "outcomes"):
            conn.execute("ALTER TABLE outcomes ADD COLUMN hash TEXT")
        if "baseline_source" not in cls._columns(conn, "predictions"):
            conn.execute("ALTER TABLE predictions ADD COLUMN baseline_source TEXT NOT NULL DEFAULT ''")
        if not cls._has_event_log(conn):
            conn.execute(EVENT_LOG_SQL)
            sealed = {
                table: {r[key]: _sha256(_row_payload(r)) for r in conn.execute(f"SELECT * FROM {table}")}
                for table, key, _ in EVENT_TABLES.values()
            }
            cls._append_event(conn, SEAL_KIND, "", _canonical(sealed), "启用事件账前已有的记录，逐行摘要封存")
            conn.execute(f"PRAGMA user_version = {EVENT_LOG_VERSION}")

    @staticmethod
    def _has_event_log(conn: sqlite3.Connection) -> bool:
        return conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'ledger_events'").fetchone() is not None

    @staticmethod
    def _append_event(conn: sqlite3.Connection, kind: str, record_key: str, payload: str, note: str = "") -> str:
        """在事件账末尾追加一条事件，签名接上一条；返回新签名 (私有方法，须在 _writing 事务内调用)."""
        last = conn.execute("SELECT hash FROM ledger_events ORDER BY seq DESC LIMIT 1").fetchone()
        prev_hash = last[0] if last else GENESIS_HASH
        created_at = datetime.now(timezone.utc).isoformat()
        record_hash = _event_hash(prev_hash, kind, record_key, payload, note, created_at)
        conn.execute(
            "INSERT INTO ledger_events (kind, record_key, payload, note, prev_hash, hash, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (kind, record_key, payload, note, prev_hash, record_hash, created_at),
        )
        return record_hash

    @classmethod
    def _append_row_event(cls, conn: sqlite3.Connection, kind: str, record_key: str, note: str = "") -> str:
        """把某张表里一行的当前内容记成一条事件 (私有方法)."""
        table, key, _ = EVENT_TABLES[kind]
        row = conn.execute(f"SELECT * FROM {table} WHERE {key} = ?", (record_key,)).fetchone()
        return cls._append_event(conn, kind, record_key, _row_payload(row), note)

    @staticmethod
    def _compute_outcome_hash(prediction_id: str, outcome: ActualMarketOutcome) -> str:
        """计算对账实际结果记录的密码学签名 (私有辅助方法)."""
        s = (
            f"{prediction_id}|{outcome.outcome_date}|"
            f"{float(outcome.current_price):.6f}|{outcome.quote_timestamp}|"
            f"{float(outcome.benchmark_return_pct):.6f}"
        )
        return hashlib.sha256(s.encode("utf-8")).hexdigest()

    @staticmethod
    def _compute_hash(
        prev_hash: str, snapshot: HistoricalPredictionSnapshot
    ) -> str:
        """根据前序哈希与当前快照的核心财务参数计算 SHA-256 签名 (私有辅助方法).

        Args:
            prev_hash: 前一区块哈希值 (创世区块为 64 个 '0').
            snapshot: 历史研判预测快照对象.

        Returns:
            SHA-256 16 进制字符串摘要.
        """
        canonical_str = (
            f"{prev_hash}|{snapshot.prediction_id}|{snapshot.prediction_date}|"
            f"{snapshot.market}|{snapshot.ticker}|{snapshot.company_name}|"
            f"{snapshot.baseline_price:.6f}|{snapshot.rating}|"
            f"{snapshot.safe_entry_trigger:.6f}|{snapshot.pessimistic_floor:.6f}|"
            f"{snapshot.pessimistic_event}|"
            f"{snapshot.neutral_fair_value:.6f}|"
            f"{snapshot.optimistic_target:.6f}|"
            f"{snapshot.optimistic_event}|"
            f"{snapshot.tactical_action}|"
            f"{snapshot.kelly_fraction:.6f}|{snapshot.options_warning}"
        )
        if snapshot.baseline_source:  # 出处纳入签名；旧记录无出处，签名保持原样
            canonical_str += f"|{snapshot.baseline_source}"
        return hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()

    @staticmethod
    def _compute_legacy_hash(
        prev_hash: str, snapshot: HistoricalPredictionSnapshot
    ) -> str:
        """根据历史早期格式计算兼容哈希签名 (私有辅助方法).

        Args:
            prev_hash: 前一区块哈希值.
            snapshot: 历史研判预测快照对象.

        Returns:
            早期版本 SHA-256 16 进制字符串摘要.
        """
        canonical_str = (
            f"{prev_hash}|{snapshot.prediction_id}|{snapshot.prediction_date}|"
            f"{snapshot.market}|{snapshot.ticker}|{snapshot.company_name}|"
            f"{snapshot.baseline_price:.6f}|{snapshot.rating}|"
            f"{snapshot.safe_entry_trigger:.6f}|{snapshot.pessimistic_floor:.6f}|"
            f"{snapshot.neutral_fair_value:.6f}|{snapshot.optimistic_target:.6f}|"
            f"{snapshot.kelly_fraction:.6f}|{snapshot.options_warning}"
        )
        return hashlib.sha256(canonical_str.encode("utf-8")).hexdigest()

    def record_prediction(self, snapshot: HistoricalPredictionSnapshot) -> str:
        """登记一条历史研判预测至不可篡改链条.

        若记录已存在且签名一致，直接幂等返回其已有 hash；若载荷冲突则抛出异常；否则前向链接上一区块并写入，
        同时在事件账追加一条记下该行全部字段的事件。

        Args:
            snapshot: 历史预测快照数据对象.

        Returns:
            当前区块计算出的唯一 SHA-256 哈希值.

        Raises:
            ValueError: 评级不在五档内、买入价无法对上所引用的归档行情，
                或相同 prediction_id 传入了冲突的不同载荷时抛出.
        """
        if snapshot.rating not in RATING_CODES:
            raise ValueError(f"【入账拦截】评级必须是五档代码之一 {sorted(RATING_CODES)}，收到 {snapshot.rating!r}")
        verify_baseline_evidence(self.evidence_root, snapshot.baseline_source, snapshot.ticker, snapshot.baseline_price)
        with self._writing() as conn:
            row = conn.execute("SELECT * FROM predictions WHERE prediction_id = ?", (snapshot.prediction_id,)).fetchone()
            if row:
                existing_pred = self._row_to_prediction(row)
                if (
                    abs(existing_pred.baseline_price - snapshot.baseline_price) > 1e-4
                    or existing_pred.rating != snapshot.rating
                    or existing_pred.tactical_action != snapshot.tactical_action
                    or existing_pred.pessimistic_event != snapshot.pessimistic_event
                    or existing_pred.optimistic_event != snapshot.optimistic_event
                    or abs(existing_pred.safe_entry_trigger - snapshot.safe_entry_trigger) > 1e-4
                    or abs(existing_pred.pessimistic_floor - snapshot.pessimistic_floor) > 1e-4
                    or abs(existing_pred.neutral_fair_value - snapshot.neutral_fair_value) > 1e-4
                    or abs(existing_pred.optimistic_target - snapshot.optimistic_target) > 1e-4
                ):
                    raise ValueError(
                        f"【幂等冲突】预测ID '{snapshot.prediction_id}' 已存在但载荷不一致！"
                    )
                return row["hash"]

            self._upgrade_legacy_schema(conn)
            last_row = conn.execute("SELECT hash FROM predictions ORDER BY id DESC LIMIT 1").fetchone()
            prev_hash = last_row["hash"] if last_row else GENESIS_HASH
            record_hash = self._compute_hash(prev_hash, snapshot)
            conn.execute(
                """
                INSERT INTO predictions (
                    prediction_id, prev_hash, hash, prediction_date, market,
                    ticker, company_name, baseline_price, rating, safe_entry_trigger,
                    pessimistic_floor, pessimistic_event, neutral_fair_value,
                    optimistic_target, optimistic_event, tactical_action, kelly_fraction,
                    options_warning, falsification_signals_json, liquidity_profile,
                    counterparty_type, second_order_thesis, status, created_at, baseline_source
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.prediction_id,
                    prev_hash,
                    record_hash,
                    snapshot.prediction_date,
                    snapshot.market,
                    snapshot.ticker,
                    snapshot.company_name,
                    float(snapshot.baseline_price),
                    snapshot.rating,
                    float(snapshot.safe_entry_trigger),
                    float(snapshot.pessimistic_floor),
                    snapshot.pessimistic_event,
                    float(snapshot.neutral_fair_value),
                    float(snapshot.optimistic_target),
                    snapshot.optimistic_event,
                    snapshot.tactical_action,
                    float(snapshot.kelly_fraction),
                    snapshot.options_warning,
                    json.dumps(snapshot.falsification_signals, ensure_ascii=False),
                    snapshot.liquidity_profile,
                    snapshot.counterparty_type,
                    snapshot.second_order_thesis,
                    "ACTIVE",
                    datetime.now(timezone.utc).isoformat(),
                    snapshot.baseline_source,
                ),
            )
            self._append_row_event(conn, "prediction", snapshot.prediction_id)
            return record_hash

    def record_outcome(
        self, prediction_id: str, outcome: ActualMarketOutcome, supersede_reason: Optional[str] = None
    ) -> None:
        """登记对应预测的真实盘面对账结果.

        同样的结果重复登记不产生新记录。已有不同的结果时，只有写明改写原因才允许改写
        （例如到期对账取代此前的一日对账）：改写前的原结果与改写原因都追加在事件账里。

        Args:
            prediction_id: 前置历史预测的唯一业务编号.
            outcome: 真实盘面回报与催化剂实现对象.
            supersede_reason: 改写已有结果的原因；首次登记不需要.

        Raises:
            ValueError: 预测编号不存在、结果日期早于预测时点，或已有不同结果却没写明改写原因时抛出.
        """
        values = {
            "outcome_date": outcome.outcome_date,
            "current_price": float(outcome.current_price),
            "quote_timestamp": outcome.quote_timestamp,
            "benchmark_return_pct": float(outcome.benchmark_return_pct),
            "realized_catalysts_json": json.dumps(outcome.realized_catalysts, ensure_ascii=False),
            "hash": self._compute_outcome_hash(prediction_id, outcome),
        }
        with self._writing() as conn:
            row = conn.execute(
                "SELECT prediction_date FROM predictions WHERE prediction_id = ?", (prediction_id,)
            ).fetchone()
            if not row:
                raise ValueError(f"【对账拦截】无法登记实际结果：预测编号 '{prediction_id}' 在底账中不存在！")
            if outcome.outcome_date < row["prediction_date"]:
                raise ValueError(
                    f"【因果律拦截】无法登记实际结果：结果日期 '{outcome.outcome_date}' "
                    f"早于预测时点 '{row['prediction_date']}'！"
                )

            existing = conn.execute("SELECT * FROM outcomes WHERE prediction_id = ?", (prediction_id,)).fetchone()
            if existing is not None and all(k in existing.keys() and existing[k] == v for k, v in values.items()):
                return  # 同样的结果重复登记
            self._upgrade_legacy_schema(conn)
            now_iso = datetime.now(timezone.utc).isoformat()
            if existing is None:
                columns = ["prediction_id", *values, "created_at"]
                conn.execute(
                    f"INSERT INTO outcomes ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                    (prediction_id, *values.values(), now_iso),
                )
                self._append_row_event(conn, "outcome", prediction_id)
                return
            if not supersede_reason:
                raise ValueError(
                    f"【只追加】预测 '{prediction_id}' 已有对账结果（{existing['outcome_date']} 收盘 "
                    f"{existing['current_price']:g}）；改写必须写明原因，原结果会保留在事件账里"
                )
            if conn.execute(
                "SELECT 1 FROM ledger_events WHERE kind = 'outcome' AND record_key = ?", (prediction_id,)
            ).fetchone() is None:  # 启用事件账前的旧结果只有摘要，改写前先把原文记进事件账
                self._append_row_event(conn, "outcome", prediction_id, "改写前的原结果")
            conn.execute(
                f"UPDATE outcomes SET {', '.join(f'{k} = ?' for k in values)}, created_at = ? WHERE prediction_id = ?",
                (*values.values(), now_iso, prediction_id),
            )
            self._append_row_event(conn, "outcome", prediction_id, supersede_reason)

    def record_review(self, review_data: Dict[str, Any]) -> None:
        """登记复盘反思结果并将对应预测标记为 RESOLVED 已结案.

        复盘只追加：同一复盘编号重复登记相同内容不产生新记录，内容不同则拒绝。

        Args:
            review_data: 包含 prediction_id、超额收益、认知偏差审计与贝叶斯先验漂移的字典.

        Raises:
            ValueError: 预测编号不存在，或同一复盘编号已登记了不同内容时抛出.
        """
        prediction_id = review_data["prediction_id"]
        now_iso = datetime.now(timezone.utc).isoformat()
        review_id = review_data.get(
            "review_id",
            f"REV-{datetime.now(timezone.utc).strftime('%Y%m%d%H%M%S')}-{prediction_id}",
        )
        values = {
            "review_id": review_id,
            "prediction_id": prediction_id,
            "review_date": review_data.get("review_date", now_iso[:10]),
            "realized_return_pct": float(review_data.get("realized_return_pct", 0.0)),
            "excess_alpha_pct": float(review_data.get("excess_alpha_pct", 0.0)),
            "corridor_hit": 1 if review_data.get("corridor_hit", False) else 0,
            "cognitive_bias_audit": review_data.get("cognitive_bias_audit", ""),
            "bayesian_prior_shift": float(review_data.get("bayesian_prior_shift", 0.0)),
            "raw_json": json.dumps(review_data, ensure_ascii=False),
        }
        with self._writing() as conn:
            if conn.execute("SELECT 1 FROM predictions WHERE prediction_id = ?", (prediction_id,)).fetchone() is None:
                raise ValueError(f"【对账拦截】无法登记复盘：预测编号 '{prediction_id}' 在底账中不存在！")
            existing = conn.execute(
                "SELECT * FROM retrospective_reviews WHERE review_id = ?", (review_id,)
            ).fetchone()
            if existing is not None:
                if all(existing[k] == v for k, v in values.items()):
                    return
                raise ValueError(f"【只追加】复盘 '{review_id}' 已登记且内容不同；复盘只追加，不改写")
            self._upgrade_legacy_schema(conn)
            columns = [*values, "created_at"]
            conn.execute(
                f"INSERT INTO retrospective_reviews ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                (*values.values(), now_iso),
            )
            self._append_row_event(conn, "review", review_id)
            conn.execute("UPDATE predictions SET status = 'RESOLVED' WHERE prediction_id = ?", (prediction_id,))

    def get_prediction(
        self, prediction_id: str
    ) -> Optional[HistoricalPredictionSnapshot]:
        """按 ID 查询预测快照对象.

        Args:
            prediction_id: 预测唯一编号.

        Returns:
            HistoricalPredictionSnapshot 或 None (若不存在).
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM predictions WHERE prediction_id = ?",
                (prediction_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return self._row_to_prediction(row)

    def get_outcome(self, prediction_id: str) -> Optional[ActualMarketOutcome]:
        """按 prediction_id 获取对应实际盘面结果.

        Args:
            prediction_id: 预测唯一编号.

        Returns:
            ActualMarketOutcome 或 None (若不存在).
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT * FROM outcomes WHERE prediction_id = ?",
                (prediction_id,),
            )
            row = cursor.fetchone()
            if not row:
                return None
            return self._row_to_outcome(row)

    def get_all_paired_cases(
        self, market: Optional[str] = None
    ) -> List[Tuple[HistoricalPredictionSnapshot, ActualMarketOutcome]]:
        """获取所有已录入盘面结果的 (预测快照, 盘面结果) 成对案例.

        Args:
            market: 市场过滤代码 ('US', 'JP'，留空则全选).

        Returns:
            成对元组列表.
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            sql = """
                SELECT p.*, o.outcome_date, o.current_price as out_price,
                       o.quote_timestamp, o.benchmark_return_pct, o.realized_catalysts_json
                FROM predictions p
                INNER JOIN outcomes o ON p.prediction_id = o.prediction_id
            """
            params: List[Any] = []
            if market:
                sql += " WHERE p.market = ?"
                params.append(market)
            sql += " ORDER BY p.id ASC"

            cursor.execute(sql, params)
            rows = cursor.fetchall()
            paired: List[
                Tuple[HistoricalPredictionSnapshot, ActualMarketOutcome]
            ] = []
            for r in rows:
                pred = self._row_to_prediction(r)
                out = ActualMarketOutcome(
                    outcome_date=r["outcome_date"],
                    current_price=float(r["out_price"]),
                    quote_timestamp=r["quote_timestamp"],
                    benchmark_return_pct=float(r["benchmark_return_pct"]),
                    realized_catalysts=json.loads(r["realized_catalysts_json"]),
                )
                paired.append((pred, out))
            return paired

    def verify_integrity(self) -> IntegrityResult:
        """校验账本是否被改动.

        启用事件账以后（第一次写入时自动启用），事件逐条验链；三张表的每一行都必须与它最新的一条事件
        （或启用时的封存摘要）一致，所以改动、删除、绕过账本直接插入都会失败；结案状态必须与有没有复盘一致。
        尚未启用事件账的旧账本只能按旧规则核对预测链与对账结果签名。

        Returns:
            IntegrityResult(True, None) 表示全部校验通过；
            IntegrityResult(False, error_message) 表示发现哈希断裂或篡改行为。
        """
        with self._connection() as conn:
            legacy = self._verify_legacy_signatures(conn)
            if not legacy.is_valid:
                return legacy
            if self._has_event_log(conn):
                return self._verify_event_log(conn)
            if conn.execute("PRAGMA user_version").fetchone()[0] >= EVENT_LOG_VERSION:
                return IntegrityResult(False, "账本已启用事件账，但事件账整张表不见了")
            return legacy

    @staticmethod
    def _verify_event_log(conn: sqlite3.Connection) -> IntegrityResult:
        """事件账验链，并逐行核对三张表与事件账一致 (私有方法)."""
        events = conn.execute("SELECT * FROM ledger_events ORDER BY seq ASC").fetchall()
        if not events or events[0]["kind"] != SEAL_KIND:
            return IntegrityResult(False, "事件账缺少开头的封存记录")
        prev_hash, sealed = GENESIS_HASH, {}
        latest: Dict[Tuple[str, str], str] = {}  # (表, 记录编号) → 最新一条事件内容的摘要
        for e in events:
            recomputed = _event_hash(prev_hash, e["kind"], e["record_key"], e["payload"], e["note"], e["created_at"])
            if e["prev_hash"] != prev_hash or e["hash"] != recomputed:
                return IntegrityResult(False, f"事件账第 {e['seq']} 条断链或被改动")
            if e["kind"] == SEAL_KIND:
                if e["seq"] != events[0]["seq"]:
                    return IntegrityResult(False, f"事件账第 {e['seq']} 条是多出来的封存记录")
                sealed = json.loads(e["payload"])
            elif e["kind"] in EVENT_TABLES:
                latest[(EVENT_TABLES[e["kind"]][0], e["record_key"])] = _sha256(e["payload"])
            else:
                return IntegrityResult(False, f"事件账第 {e['seq']} 条的种类 {e['kind']!r} 无法识别")
            prev_hash = e["hash"]

        for table, key, label in EVENT_TABLES.values():
            expected = {**sealed.get(table, {}), **{k: d for (t, k), d in latest.items() if t == table}}
            seen = set()
            for row in conn.execute(f"SELECT * FROM {table}"):
                record_key = row[key]
                if record_key not in expected:
                    return IntegrityResult(False, f"{label} {record_key} 不在事件账里（绕过账本直接写入）")
                if _sha256(_row_payload(row)) != expected[record_key]:
                    return IntegrityResult(False, f"{label} {record_key} 的内容与事件账不符（被改动）")
                seen.add(record_key)
            missing = sorted(set(expected) - seen)
            if missing:
                return IntegrityResult(False, f"{label} {missing[0]} 等 {len(missing)} 条记录被删除")

        wrong = conn.execute(
            """
            SELECT prediction_id FROM predictions p
            WHERE (status = 'RESOLVED') <> EXISTS (
                SELECT 1 FROM retrospective_reviews r WHERE r.prediction_id = p.prediction_id)
            LIMIT 1
            """
        ).fetchone()
        if wrong:
            return IntegrityResult(False, f"预测 {wrong[0]} 的结案状态与复盘记录不符")
        return IntegrityResult(True, None)

    def _verify_legacy_signatures(self, conn: sqlite3.Connection) -> IntegrityResult:
        """旧规则：预测表自带的签名链与对账结果签名 (私有方法)."""
        cursor = conn.cursor()
        cursor.execute("SELECT * FROM predictions ORDER BY id ASC")
        rows = cursor.fetchall()

        expected_prev_hash = GENESIS_HASH
        for r in rows:
            pred = self._row_to_prediction(r)
            actual_prev_hash = r["prev_hash"]
            actual_hash = r["hash"]

            if actual_prev_hash != expected_prev_hash:
                return IntegrityResult(
                    False,
                    f"Chain broken at record #{r['id']} ({pred.prediction_id}): "
                    f"prev_hash mismatch. Expected {expected_prev_hash}, got {actual_prev_hash}",
                )

            recomputed_hash = self._compute_hash(actual_prev_hash, pred)
            if recomputed_hash != actual_hash:
                legacy_hash = self._compute_legacy_hash(actual_prev_hash, pred)
                if legacy_hash != actual_hash:
                    return IntegrityResult(
                        False,
                        f"Data tampering detected at record #{r['id']} ({pred.prediction_id}): "
                        f"Hash signature mismatch. Stored: {actual_hash}, Recomputed: {recomputed_hash}",
                    )

            expected_prev_hash = actual_hash

        cursor.execute("SELECT * FROM outcomes ORDER BY id ASC")
        for row in cursor.fetchall():
            stored_hash = row["hash"] if "hash" in row.keys() else None
            if stored_hash:  # 没有签名的旧结果由事件账的封存摘要保护
                recomputed_outcome_hash = self._compute_outcome_hash(row["prediction_id"], self._row_to_outcome(row))
                if recomputed_outcome_hash != stored_hash:
                    return IntegrityResult(
                        False,
                        f"Data tampering detected at outcome for prediction #{row['prediction_id']}: "
                        f"Hash mismatch. Stored: {stored_hash}, Recomputed: {recomputed_outcome_hash}",
                    )

        return IntegrityResult(True, None)

    def seed_initial_cases_if_empty(
        self,
        cases: List[Tuple[HistoricalPredictionSnapshot, ActualMarketOutcome]],
    ) -> int:
        """如果账本为空，将历史种子案例有序录入并构建初始防篡改区块链.

        Args:
            cases: 待录入的种子案例列表.

        Returns:
            实际写入记录条数.
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as cnt FROM predictions")
            cnt = cursor.fetchone()["cnt"]
            if cnt > 0:
                return 0

        inserted = 0
        for pred, outcome in cases:
            self.record_prediction(pred)
            self.record_outcome(pred.prediction_id, outcome)
            inserted += 1
        return inserted

    def get_unsettled_predictions(self, market: str) -> List[HistoricalPredictionSnapshot]:
        """某市场尚未经到期对账结案的预测，按预测日期与编号排序，供到期对账使用.

        包括全部 ACTIVE 预测，以及能追溯买入价出处、却只被旧的一日对账结过案（复盘记录里
        没有到期规则字段）的预测：后者到期时照常对账，结果覆盖提前写入的盘面结果。
        """
        with self._connection() as conn:
            source = self._baseline_source_sql(conn)
            rows = conn.execute(
                f"""
                SELECT * FROM predictions p
                WHERE market = ?
                  AND (status = 'ACTIVE'
                       OR ({source} <> '' AND NOT EXISTS (
                           SELECT 1 FROM retrospective_reviews r
                           WHERE r.prediction_id = p.prediction_id
                             AND json_extract(r.raw_json, '$.{SETTLEMENT_RULE_FIELD}') IS NOT NULL)))
                ORDER BY prediction_date, prediction_id
                """,
                (market,),
            ).fetchall()
        return [self._row_to_prediction(r) for r in rows]

    def get_unsourced_active_predictions(self) -> List[HistoricalPredictionSnapshot]:
        """没有买入价出处的旧 ACTIVE 预测（不含做市与测试编号），按入账先后排序，供旧记录对账使用."""
        with self._connection() as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM predictions
                WHERE status = 'ACTIVE'
                  AND prediction_id NOT LIKE 'MM-%'
                  AND prediction_id NOT LIKE 'PRED-TEST-%'
                  AND {self._baseline_source_sql(conn)} = ''
                ORDER BY id ASC
                """
            ).fetchall()
        return [self._row_to_prediction(r) for r in rows]

    def get_review_rows(self) -> List[ReviewRow]:
        """读取全部已复盘预测，供复盘口径 (prediction_contract.build_review_scorecard) 统计."""
        with self._connection() as conn:
            source = self._baseline_source_sql(conn, "p.")
            rows = conn.execute(
                f"""
                SELECT p.prediction_id, p.ticker, p.market, p.prediction_date, p.baseline_price,
                       {source} AS baseline_source, p.rating, r.realized_return_pct, r.excess_alpha_pct,
                       r.corridor_hit, r.raw_json
                FROM retrospective_reviews r
                JOIN predictions p ON p.prediction_id = r.prediction_id
                ORDER BY r.id ASC
                """
            ).fetchall()
        reviews = []
        for r in rows:
            raw = json.loads(r["raw_json"] or "{}")
            reviews.append(ReviewRow(
                prediction_id=r["prediction_id"], ticker=r["ticker"], market=r["market"],
                prediction_date=r["prediction_date"], baseline_price=float(r["baseline_price"]),
                rating=r["rating"], realized_return_pct=float(r["realized_return_pct"]),
                excess_alpha_pct=float(r["excess_alpha_pct"]), corridor_hit=bool(r["corridor_hit"]),
                data_quality=raw.get("data_quality"), baseline_source=r["baseline_source"] or "",
                settlement_rule=raw.get(SETTLEMENT_RULE_FIELD),
            ))
        return reviews

    def get_stats(self) -> Dict[str, Any]:
        """获取账本统计底账.

        Returns:
            包含预测总量、可核实预测数、结果总量、复盘总量与状态分布的统计字典.
        """
        with self._connection() as conn:
            cursor = conn.cursor()
            cursor.execute("SELECT COUNT(*) as cnt FROM predictions")
            total_predictions = cursor.fetchone()["cnt"]

            cursor.execute("SELECT COUNT(*) as cnt FROM outcomes")
            total_outcomes = cursor.fetchone()["cnt"]

            cursor.execute("SELECT COUNT(*) as cnt FROM retrospective_reviews")
            total_reviews = cursor.fetchone()["cnt"]

            # 可核实：记账时附有行情出处（写入时已核对出处里的基准价）；早期记录没有出处，只保留不删除
            cursor.execute(f"SELECT COUNT(*) as cnt FROM predictions WHERE {self._baseline_source_sql(conn)} <> ''")
            verifiable_predictions = cursor.fetchone()["cnt"]

            cursor.execute(
                "SELECT COUNT(DISTINCT ticker) as cnt FROM predictions"
            )
            unique_tickers = cursor.fetchone()["cnt"]

            cursor.execute(
                "SELECT status, COUNT(*) as cnt FROM predictions GROUP BY"
                " status"
            )
            status_dist = {r["status"]: r["cnt"] for r in cursor.fetchall()}

            return {
                "total_predictions": total_predictions,
                "verifiable_predictions": verifiable_predictions,
                "total_outcomes": total_outcomes,
                "total_reviews": total_reviews,
                "unique_tickers": unique_tickers,
                "status_distribution": status_dist,
            }

    @staticmethod
    def _row_to_prediction(r: sqlite3.Row) -> HistoricalPredictionSnapshot:
        """将数据库 Row 转换为不可变 HistoricalPredictionSnapshot (私有辅助方法)."""
        keys = r.keys()
        return HistoricalPredictionSnapshot(
            prediction_id=r["prediction_id"],
            prediction_date=r["prediction_date"],
            market=r["market"],
            ticker=r["ticker"],
            company_name=r["company_name"],
            baseline_price=float(r["baseline_price"]),
            rating=r["rating"],
            safe_entry_trigger=float(r["safe_entry_trigger"]),
            pessimistic_floor=float(r["pessimistic_floor"]),
            pessimistic_event=r["pessimistic_event"],
            neutral_fair_value=float(r["neutral_fair_value"]),
            optimistic_target=float(r["optimistic_target"]),
            optimistic_event=r["optimistic_event"],
            tactical_action=r["tactical_action"],
            kelly_fraction=float(r["kelly_fraction"]),
            options_warning=r["options_warning"],
            falsification_signals=(
                json.loads(r["falsification_signals_json"])
                if "falsification_signals_json" in keys
                else []
            ),
            liquidity_profile=(
                r["liquidity_profile"] if "liquidity_profile" in keys else ""
            ),
            counterparty_type=(
                r["counterparty_type"] if "counterparty_type" in keys else ""
            ),
            second_order_thesis=(
                r["second_order_thesis"]
                if "second_order_thesis" in keys
                else ""
            ),
            baseline_source=(r["baseline_source"] or "") if "baseline_source" in keys else "",
        )

    @staticmethod
    def _row_to_outcome(r: sqlite3.Row) -> ActualMarketOutcome:
        """将数据库 Row 转换为不可变 ActualMarketOutcome (私有辅助方法)."""
        return ActualMarketOutcome(
            outcome_date=r["outcome_date"],
            current_price=float(r["current_price"]),
            quote_timestamp=r["quote_timestamp"],
            benchmark_return_pct=float(r["benchmark_return_pct"]),
            realized_catalysts=json.loads(r["realized_catalysts_json"]),
        )
