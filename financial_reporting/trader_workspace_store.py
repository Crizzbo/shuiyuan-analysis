# -*- coding: utf-8 -*-
"""交易员工作区服务端持久化存储 (TraderWorkspaceStore).

采用独立 SQLite + WAL 事务日志落地：
1. 自选盯盘清单 (`watchlist_items`): 跨浏览器持久化自选标的、价格上下限预警阈值与备注；
2. 实盘计划/模拟持仓账本 (`trade_positions`): 持久化美/日双市场计划持仓（股数、成本价、硬止损、目标靶心、风险预算），
   并支持基于实时行情与 22 日 Chandelier 止盈测算未实现盈亏、浮动 R 倍数及风险触发预警。
"""
from __future__ import annotations

from contextlib import contextmanager
from datetime import datetime, timezone
import math
from pathlib import Path
import sqlite3
import threading
import uuid
from typing import Any, Dict, Iterator, List, Optional

from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway


DEFAULT_WATCHLIST_SEED: List[str] = ["NVDA", "AAPL", "MSFT", "TSLA", "8035"]


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z")


def normalize_trader_ticker(raw: Any) -> str:
    tk = str(raw or "").strip().upper()
    if tk.startswith("TYO:"):
        tk = tk[4:]
    return tk


def _positive_or_none(val: Any) -> Optional[float]:
    if isinstance(val, bool) or val is None:
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(num) or num <= 0:
        return None
    return round(num, 4)


class TraderWorkspaceStore:
    """线程安全的服务端交易员工作区持久化仓库 (.cache/terminal/trader_workspace.sqlite3)."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=10.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=5000")
            conn.execute("PRAGMA journal_mode=WAL")
            conn.execute("PRAGMA synchronous=NORMAL")
            yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._lock, self._connect() as conn:
            # executescript 会隐式提交挂起事务，因此 DDL 与后续种子事务分离执行
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS workspace_meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS watchlist_items (
                    ticker TEXT PRIMARY KEY,
                    sort_order INTEGER NOT NULL DEFAULT 0,
                    alert_above REAL,
                    alert_below REAL,
                    note TEXT NOT NULL DEFAULT '',
                    added_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS trade_positions (
                    position_id TEXT PRIMARY KEY,
                    ticker TEXT NOT NULL,
                    market TEXT NOT NULL,
                    shares INTEGER NOT NULL,
                    entry_price REAL NOT NULL,
                    stop_price REAL NOT NULL,
                    target_price REAL,
                    profile TEXT NOT NULL DEFAULT 'Standard_Institutional',
                    risk_budget_pct REAL NOT NULL DEFAULT 1.0,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    opened_at TEXT NOT NULL,
                    closed_at TEXT,
                    exit_price REAL,
                    note TEXT NOT NULL DEFAULT ''
                );
                CREATE INDEX IF NOT EXISTS idx_positions_status ON trade_positions(status, opened_at DESC);
                """
            )
            conn.execute("BEGIN IMMEDIATE")
            try:
                seeded = conn.execute("SELECT value FROM workspace_meta WHERE key = 'watchlist_seeded'").fetchone()
                if seeded is None:
                    now = _utc_now_iso()
                    for idx, tk in enumerate(DEFAULT_WATCHLIST_SEED):
                        conn.execute(
                            "INSERT OR IGNORE INTO watchlist_items(ticker, sort_order, added_at) VALUES (?, ?, ?)",
                            (tk, idx, now),
                        )
                    conn.execute(
                        "INSERT OR REPLACE INTO workspace_meta(key, value) VALUES ('watchlist_seeded', '1')"
                    )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

    def health_check(self) -> Dict[str, Any]:
        with self._lock, self._connect() as conn:
            wl_cnt = int(conn.execute("SELECT COUNT(*) FROM watchlist_items").fetchone()[0])
            open_cnt = int(conn.execute("SELECT COUNT(*) FROM trade_positions WHERE status = 'OPEN'").fetchone()[0])
            total_cnt = int(conn.execute("SELECT COUNT(*) FROM trade_positions").fetchone()[0])
            return {
                "ok": True,
                "db_path": str(self.db_path.name),
                "watchlist_count": wl_cnt,
                "open_positions": open_cnt,
                "total_positions": total_cnt,
            }

    # ------------------------------------------------------------------
    # 自选清单管理
    # ------------------------------------------------------------------

    def list_watchlist(self) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT ticker, sort_order, alert_above, alert_below, note, added_at "
                "FROM watchlist_items ORDER BY sort_order ASC, added_at DESC"
            ).fetchall()
            return [dict(r) for r in rows]

    def get_watchlist_tickers(self) -> List[str]:
        return [r["ticker"] for r in self.list_watchlist()]

    def mutate_watchlist(
        self,
        *,
        action: str,
        ticker: Optional[str] = None,
        tickers: Optional[List[str]] = None,
        alert_above: Optional[float] = None,
        alert_below: Optional[float] = None,
        note: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        act = (action or "").strip().lower()
        tk = normalize_trader_ticker(ticker)
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN")
            try:
                if act in ("add", "toggle"):
                    if not tk:
                        raise ValueError("股票代码不能为空")
                    existing = conn.execute("SELECT ticker FROM watchlist_items WHERE ticker = ?", (tk,)).fetchone()
                    if existing and act == "toggle":
                        conn.execute("DELETE FROM watchlist_items WHERE ticker = ?", (tk,))
                    elif existing:
                        conn.execute(
                            "UPDATE watchlist_items SET alert_above = COALESCE(?, alert_above), "
                            "alert_below = COALESCE(?, alert_below), note = COALESCE(?, note) WHERE ticker = ?",
                            (_positive_or_none(alert_above), _positive_or_none(alert_below), note, tk),
                        )
                    else:
                        conn.execute("UPDATE watchlist_items SET sort_order = sort_order + 1")
                        conn.execute(
                            "INSERT INTO watchlist_items(ticker, sort_order, alert_above, alert_below, note, added_at) "
                            "VALUES (?, 0, ?, ?, ?, ?)",
                            (tk, _positive_or_none(alert_above), _positive_or_none(alert_below), note or "", _utc_now_iso()),
                        )
                elif act == "remove":
                    if not tk:
                        raise ValueError("股票代码不能为空")
                    conn.execute("DELETE FROM watchlist_items WHERE ticker = ?", (tk,))
                elif act == "alerts":
                    if not tk:
                        raise ValueError("股票代码不能为空")
                    conn.execute(
                        "UPDATE watchlist_items SET alert_above = ?, alert_below = ?, note = COALESCE(?, note) WHERE ticker = ?",
                        (_positive_or_none(alert_above), _positive_or_none(alert_below), note, tk),
                    )
                elif act == "sync":
                    clean_list: List[str] = []
                    seen = set()
                    for raw in tickers or []:
                        nt = normalize_trader_ticker(raw)
                        if nt and nt not in seen:
                            seen.add(nt)
                            clean_list.append(nt)
                    conn.execute("DELETE FROM watchlist_items")
                    now = _utc_now_iso()
                    for idx, item_tk in enumerate(clean_list[:30]):
                        conn.execute(
                            "INSERT INTO watchlist_items(ticker, sort_order, added_at) VALUES (?, ?, ?)",
                            (item_tk, idx, now),
                        )
                else:
                    raise ValueError(f"不支持的自选操作: {action}")
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return self.list_watchlist()

    # ------------------------------------------------------------------
    # 模拟/实盘持仓账本管理
    # ------------------------------------------------------------------

    def list_positions(self, *, status: Optional[str] = None) -> List[Dict[str, Any]]:
        with self._lock, self._connect() as conn:
            if status:
                rows = conn.execute(
                    "SELECT * FROM trade_positions WHERE status = ? ORDER BY opened_at DESC",
                    (status.strip().upper(),),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM trade_positions ORDER BY CASE status WHEN 'OPEN' THEN 0 ELSE 1 END, opened_at DESC"
                ).fetchall()
            return [dict(r) for r in rows]

    def open_position(
        self,
        *,
        ticker: str,
        market: str,
        shares: int,
        entry_price: float,
        stop_price: float,
        target_price: Optional[float] = None,
        profile: str = "Standard_Institutional",
        risk_budget_pct: float = 1.0,
        note: str = "",
    ) -> Dict[str, Any]:
        tk = normalize_trader_ticker(ticker)
        if not tk:
            raise ValueError("持仓股票代码不能为空")
        mkt = (market or QuoteFreshnessGateway.market_of_ticker(tk)).strip().upper()
        if mkt not in ("US", "JP"):
            raise ValueError(f"不支持的市场类型: {mkt}")
        lot_size = 100 if mkt == "JP" else 1
        if not isinstance(shares, int) or isinstance(shares, bool) or shares <= 0:
            raise ValueError("持仓股数必须为正整数")
        if mkt == "JP" and shares % lot_size != 0:
            raise ValueError("日股东证标的必须按 100 股整数手 (単元株) 登记")
        entry = _positive_or_none(entry_price)
        stop = _positive_or_none(stop_price)
        if entry is None or stop is None:
            raise ValueError("入场价与止损价必须为正数")
        if stop >= entry:
            raise ValueError("止损价必须严格低于入场价")
        target = _positive_or_none(target_price)
        if target is not None and target <= entry:
            raise ValueError("目标价必须严格高于入场价")

        pos_id = f"POS-{uuid.uuid4().hex[:8].upper()}"
        record = {
            "position_id": pos_id,
            "ticker": tk,
            "market": mkt,
            "shares": shares,
            "entry_price": round(entry, 4),
            "stop_price": round(stop, 4),
            "target_price": round(target, 4) if target is not None else None,
            "profile": str(profile or "Standard_Institutional"),
            "risk_budget_pct": float(risk_budget_pct or 1.0),
            "status": "OPEN",
            "opened_at": _utc_now_iso(),
            "closed_at": None,
            "exit_price": None,
            "note": str(note or "")[:200],
        }
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN")
            conn.execute(
                """
                INSERT INTO trade_positions(
                    position_id, ticker, market, shares, entry_price, stop_price, target_price,
                    profile, risk_budget_pct, status, opened_at, closed_at, exit_price, note
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'OPEN', ?, NULL, NULL, ?)
                """,
                (
                    record["position_id"],
                    record["ticker"],
                    record["market"],
                    record["shares"],
                    record["entry_price"],
                    record["stop_price"],
                    record["target_price"],
                    record["profile"],
                    record["risk_budget_pct"],
                    record["opened_at"],
                    record["note"],
                ),
            )
            conn.execute("COMMIT")
        return record

    def close_position(self, position_id: str, exit_price: float) -> Dict[str, Any]:
        pid = str(position_id or "").strip()
        px = _positive_or_none(exit_price)
        if not pid or px is None:
            raise ValueError("持仓编号与平仓价格必填且为正数")
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN")
            row = conn.execute("SELECT * FROM trade_positions WHERE position_id = ?", (pid,)).fetchone()
            if row is None:
                conn.execute("ROLLBACK")
                raise KeyError(f"未找到持仓记录: {pid}")
            closed_at = _utc_now_iso()
            conn.execute(
                "UPDATE trade_positions SET status = 'CLOSED', exit_price = ?, closed_at = ? WHERE position_id = ?",
                (round(px, 4), closed_at, pid),
            )
            conn.execute("COMMIT")
            updated = dict(row)
            updated.update({"status": "CLOSED", "exit_price": round(px, 4), "closed_at": closed_at})
            return updated

    def delete_position(self, position_id: str) -> bool:
        pid = str(position_id or "").strip()
        if not pid:
            return False
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN")
            cur = conn.execute("DELETE FROM trade_positions WHERE position_id = ?", (pid,))
            conn.execute("COMMIT")
            return cur.rowcount > 0
