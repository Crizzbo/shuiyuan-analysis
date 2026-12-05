"""宏观与情绪基准的统一读数入口。

采什么（MACRO_SOURCES）和怎么读（load_macro_snapshot）都在这里定义：
每小时指标任务按 macro_collection_jobs() 采集官方原文并归档；日报、估值无风险利率、首页宏观卡片
都只通过 load_macro_snapshot() 取数，每项读数带观察日与来源，不在别处另读另算。

来源全部为原始发布方、无需任何账号配置：
- 美国财政部每日国债收益率曲线（2 年、10 年等期限）
- 纽约联储有效联邦基金利率（含联储目标区间）
- Cboe 官网每日期权统计（看跌看涨比、成交张数）
- 日本财务省国债收益率（2 年、10 年）
- 日本央行无担保隔夜拆借利率（官方统计接口）
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from hashlib import sha256
import json
import math
from pathlib import Path
import sqlite3
from typing import Any, Dict, Iterable, List, Optional, Tuple

from data_ingestion.core import project_path

ARCHIVE_DB_REL = Path(".cache") / "terminal" / "queue.sqlite3"  # 调度库：market_archive 记每个归档编号的最新采集结果
MACRO_ARCHIVE_MARKET = "MACRO"  # 宏观归档单列一类，不混入美股/日股个股日线

# 归档编号 → 采集作业与读数口径。新增来源只追加一项，并在 READINGS 里声明要读的字段。
MACRO_SOURCES: Dict[str, Dict[str, Any]] = {
    "UST_CURVE": {"provider": "us_treasury", "dataset": "par_yield_curve", "source_zh": "美国财政部"},
    "NYFED_EFFR": {"provider": "nyfed", "dataset": "effr", "params": {"last": "10"}, "source_zh": "纽约联储"},
    "CBOE_DAILY": {"provider": "cboe", "dataset": "daily_market_statistics", "source_zh": "Cboe 官网"},
    "JGB_CURVE": {"provider": "mof_jgb", "dataset": "yields", "source_zh": "日本财务省"},
    "BOJ_CALL_RATE": {"provider": "boj", "dataset": "series",
                      "params": {"db": "FM01", "code": "STRDCLUCON"}, "source_zh": "日本央行"},
}

# 读数编号 → (归档编号, 记录字段, 中文名)
READINGS: Dict[str, Tuple[str, str, str]] = {
    "us_2y": ("UST_CURVE", "UST2Y", "美国 2 年期国债收益率"),
    "us_10y": ("UST_CURVE", "UST10Y", "美国 10 年期国债收益率"),
    "effr": ("NYFED_EFFR", "EFFR", "美国有效联邦基金利率"),
    "pcr_total": ("CBOE_DAILY", "TOTAL_PCR", "全市场看跌看涨比"),
    "pcr_equity": ("CBOE_DAILY", "EQUITY_PCR", "个股期权看跌看涨比"),
    "pcr_index": ("CBOE_DAILY", "INDEX_PCR", "指数期权看跌看涨比"),
    "option_call_volume": ("CBOE_DAILY", "TOTAL_CALL_VOLUME", "看涨期权成交张数"),
    "option_put_volume": ("CBOE_DAILY", "TOTAL_PUT_VOLUME", "看跌期权成交张数"),
    "jgb_2y": ("JGB_CURVE", "JGB2Y", "日本 2 年期国债收益率"),
    "jgb_10y": ("JGB_CURVE", "JGB10Y", "日本 10 年期国债收益率"),
    "boj_call_rate": ("BOJ_CALL_RATE", "CALL_RATE", "日本无担保隔夜拆借利率"),
}


@dataclass(frozen=True)
class MacroReading:
    value: float
    observation_date: str  # YYYY-MM-DD
    source_zh: str
    extra: Dict[str, Any] = field(default_factory=dict)  # 同一条记录里的附带字段（如联储目标区间）
    source_url: str = ""  # 原文地址（归档里的 origin_url）


def macro_collection_jobs(today: date) -> List[Dict[str, Any]]:
    """每小时指标任务要跑的采集作业；按年/按月取数的来源在这里填好当期参数。"""
    jobs = []
    for archive_id, spec in MACRO_SOURCES.items():
        params = dict(spec.get("params") or {})
        if spec["provider"] == "us_treasury":
            params["year"] = str(today.year)
        if spec["provider"] == "boj":
            prev = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
            params["startDate"] = prev.strftime("%Y%m")  # 上月起，跨月初也有前值
        jobs.append({"id": archive_id, "provider": spec["provider"], "dataset": spec["dataset"], "params": params})
    return jobs


def archive_rows(results: Iterable[Dict[str, Any]]) -> List[Tuple[str, str, str]]:
    """采集成功且有记录的结果 → market_archive 行（宏观分类、归档编号、结果 JSON）。"""
    return [(MACRO_ARCHIVE_MARKET, r["id"], json.dumps(r, ensure_ascii=False))
            for r in results if r.get("status") == "collected" and r.get("record_count", 0) > 0]


def _boj_records(raw_records: Iterable[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """日本央行接口原样归档的是整包结果，这里展开成按日记录；空值（休市日）跳过。"""
    rows = []
    for payload in raw_records:
        for series in payload.get("RESULTSET") or []:
            values = series.get("VALUES") or {}
            for day, value in zip(values.get("SURVEY_DATES") or [], values.get("VALUES") or []):
                if isinstance(value, (int, float)) and len(str(day)) == 8:
                    d = str(day)
                    rows.append({"observation_date": f"{d[:4]}-{d[4:6]}-{d[6:]}", "CALL_RATE": float(value)})
    return sorted(rows, key=lambda r: r["observation_date"])


def _archived_records(conn: sqlite3.Connection, archive_id: str) -> Tuple[List[Dict[str, Any]], str]:
    row = conn.execute("SELECT result FROM market_archive WHERE market=? AND symbol=?",
                       (MACRO_ARCHIVE_MARKET, archive_id)).fetchone()
    if not row:
        return [], ""
    item = json.loads(row[0])
    content = project_path(item["result_path"]).read_bytes()
    if item.get("result_sha256") and sha256(content).hexdigest() != item["result_sha256"]:
        return [], ""  # 归档被改动过：不读
    origin = next((a.get("origin_url", "") for a in item.get("artifacts") or []), "")
    records = json.loads(content).get("records") or []
    return (_boj_records(records) if MACRO_SOURCES[archive_id]["provider"] == "boj" else records), origin


_CACHE: Dict[Tuple[str, int, Optional[str]], Dict[str, MacroReading]] = {}


def load_macro_snapshot(archive_db: Path, as_of_day: Optional[str] = None) -> Dict[str, MacroReading]:
    """各读数在 as_of_day（含）之前的最近一次官方观测；缺来源或缺值的读数不出现在结果里。

    同一调度库版本（文件修改时间）内复用结果，首页高频读取不重复解析归档。
    """
    path = Path(archive_db)
    if not path.is_file():
        return {}
    key = (str(path.resolve()), path.stat().st_mtime_ns, as_of_day)
    if key not in _CACHE:
        for stale in [k for k in _CACHE if k[:2] != key[:2]]:
            del _CACHE[stale]  # 只保留当前调度库版本
        _CACHE[key] = _read_snapshot(path, as_of_day)
    return _CACHE[key]


def _read_snapshot(archive_db: Path, as_of_day: Optional[str]) -> Dict[str, MacroReading]:
    out: Dict[str, MacroReading] = {}
    with sqlite3.connect(archive_db) as conn:
        for archive_id, spec in MACRO_SOURCES.items():
            try:
                records, origin = _archived_records(conn, archive_id)
            except (OSError, ValueError, KeyError):
                continue
            records = [r for r in records if as_of_day is None or str(r.get("observation_date", "")) <= as_of_day]
            for key, (src_id, fld, _label) in READINGS.items():
                if src_id != archive_id:
                    continue
                for rec in reversed(records):
                    value = rec.get(fld)
                    if isinstance(value, (int, float)) and math.isfinite(value):
                        extra = {k: v for k, v in rec.items() if k not in (fld, "observation_date")}
                        out[key] = MacroReading(float(value), str(rec["observation_date"]), spec["source_zh"], extra, origin)
                        break
    return out
