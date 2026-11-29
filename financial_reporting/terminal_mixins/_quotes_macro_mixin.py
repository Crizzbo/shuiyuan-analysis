# -*- coding: utf-8 -*-
"""市场行情时序读取、多源校验与批量采集领域 Mixin."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from financial_core.pipeline.information_pipeline_board_engine import MACRO_INDICATORS_TEMPLATE_SPECS
from finance_tools.governance_and_pipeline.data_readiness_tracker import is_excluded_quote
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from ._common import (
    JP_CORE_EQUITIES,
    JP_INDEX_TICKERS,
    TICKER_ZH_FALLBACK,
    US_INDEX_TICKERS,
    _safe_read_json,
    _utc_now_iso,
)



class _QuotesMacroMixin:
    """宏观利率基准与经济指标读取 Mixin."""

    def _read_macro_archive_observations(self) -> Dict[str, Any]:
        """解析并融合官方日度/月度宏观档案 (data/macro/*.json 优先) 与历史基准归档."""
        path = self.data_dir / "browser-search" / "macro-reviewed-20261012.json"
        raw = _safe_read_json(path, {})
        items: Dict[str, Dict[str, Any]] = {}
        for src in raw.get("sources", []) if isinstance(raw, dict) else []:
            url = src.get("source_url", "")
            locator = src.get("locator", "")
            pub_date = src.get("published_date", "")
            for obs in src.get("observations", []):
                ind_id = obs.get("indicator_id")
                if not ind_id:
                    continue
                items[ind_id] = {
                    "indicator_id": ind_id,
                    "name_zh": obs.get("name_zh", ind_id),
                    "raw_value": obs.get("raw_value"),
                    "raw_unit": obs.get("raw_unit"),
                    "period_end": obs.get("period_end"),
                    "published_date": pub_date,
                    "observed_at": raw.get("observed_at"),
                    "source_url": url,
                    "locator": locator,
                    "data_status": "ARCHIVED_BASELINE",
                }

        macro_dir = self.data_dir / "macro"
        latest_obs_at = str(raw.get("observed_at", "") or "")

        ust = _safe_read_json(macro_dir / "us_treasury_yields_latest.json", {})
        ust_latest = ust.get("latest") if isinstance(ust, dict) else None
        if isinstance(ust_latest, dict) and ust_latest.get("t10y2y") is not None:
            dt_s = str(ust_latest.get("date") or "")[:10]
            obs_at = str(ust.get("observed_at") or dt_s)
            if obs_at > latest_obs_at:
                latest_obs_at = obs_at
            if ust_latest.get("dgs10") is not None:
                items["us_treasury_10y_yield"] = {
                    "indicator_id": "us_treasury_10y_yield",
                    "name_zh": "10年期美债收益率 (US Treasury)",
                    "raw_value": float(ust_latest["dgs10"]),
                    "raw_unit": "%",
                    "period_end": dt_s,
                    "published_date": dt_s,
                    "observed_at": obs_at,
                    "source_url": ust.get("source_url", ""),
                    "locator": "daily-treasury-rates.csv",
                    "data_status": "OFFICIAL_TREASURY_DAILY",
                }
            if ust_latest.get("dgs2") is not None:
                items["us_treasury_2y_yield"] = {
                    "indicator_id": "us_treasury_2y_yield",
                    "name_zh": "2年期美债收益率 (US Treasury)",
                    "raw_value": float(ust_latest["dgs2"]),
                    "raw_unit": "%",
                    "period_end": dt_s,
                    "published_date": dt_s,
                    "observed_at": obs_at,
                    "source_url": ust.get("source_url", ""),
                    "locator": "daily-treasury-rates.csv",
                    "data_status": "OFFICIAL_TREASURY_DAILY",
                }
            items["yield_curve_spread_10y_2y"] = {
                "indicator_id": "yield_curve_spread_10y_2y",
                "name_zh": "10Y-2Y 美债期限利差 (US Treasury)",
                "raw_value": float(ust_latest["t10y2y"]),
                "raw_unit": "%",
                "period_end": dt_s,
                "published_date": dt_s,
                "observed_at": obs_at,
                "source_url": ust.get("source_url", ""),
                "locator": "daily-treasury-rates.csv",
                "source_label": "美国财政部 (US Treasury)",
                "data_status": "OFFICIAL_TREASURY_DAILY",
            }

        bls = _safe_read_json(macro_dir / "bls_unrate_latest.json", {})
        bls_latest = bls.get("latest") if isinstance(bls, dict) else None
        if isinstance(bls_latest, dict) and bls_latest.get("value") is not None:
            dt_s = str(bls_latest.get("period") or "")
            items["us_unemployment_rate_u3"] = {
                "indicator_id": "us_unemployment_rate_u3",
                "name_zh": "美国官方失业率 (BLS U-3)",
                "raw_value": float(bls_latest["value"]),
                "raw_unit": "%",
                "period_end": dt_s,
                "published_date": dt_s,
                "observed_at": bls.get("observed_at"),
                "source_url": bls.get("source_url", ""),
                "locator": "LNS14000000",
                "data_status": "OFFICIAL_BLS_MONTHLY",
            }

        fx_cny = _safe_read_json(macro_dir / "fx_usdcny_latest.json", {})
        if isinstance(fx_cny, dict) and fx_cny.get("usdcny") is not None:
            items["usd_cny_exchange_rate"] = {
                "indicator_id": "usd_cny_exchange_rate",
                "name_zh": "美元兑人民币汇率 (USD/CNY)",
                "raw_value": round(float(fx_cny["usdcny"]), 4),
                "raw_unit": "CNY",
                "period_end": str(fx_cny.get("date") or "")[:10],
                "published_date": str(fx_cny.get("date") or "")[:10],
                "observed_at": fx_cny.get("observed_at"),
                "source_url": fx_cny.get("source_url", ""),
                "locator": "CNY=X",
                "data_status": "ARCHIVED_BASELINE",
            }

        mof = _safe_read_json(macro_dir / "mof_jgb_latest.json", {})
        mof_latest = mof.get("latest") if isinstance(mof, dict) else None
        if isinstance(mof_latest, dict) and mof_latest.get("JGB10Y") is not None:
            dt_s = str(mof_latest.get("observation_date") or "")[:10]
            items["jp_jgb_10y_yield"] = {
                "indicator_id": "jp_jgb_10y_yield",
                "name_zh": "日本 10Y 国债收益率 (MOF)",
                "raw_value": float(mof_latest["JGB10Y"]),
                "raw_unit": "%",
                "period_end": dt_s,
                "published_date": dt_s,
                "observed_at": mof.get("observed_at"),
                "source_url": mof.get("source_url", ""),
                "locator": "jgbcme.csv",
                "data_status": "OFFICIAL_MOF_DAILY",
            }

        cboe = _safe_read_json(macro_dir / "cboe_pcr_latest.json", {})
        if isinstance(cboe, dict) and cboe.get("total_put_call_ratio") is not None:
            items["cboe_put_call_ratio"] = {
                "indicator_id": "cboe_put_call_ratio",
                "name_zh": "Cboe 全市场期权看跌/看涨比 (PCR)",
                "raw_value": float(cboe["total_put_call_ratio"]),
                "equity_pcr": float(cboe["equity_put_call_ratio"]) if cboe.get("equity_put_call_ratio") is not None else None,
                "index_pcr": float(cboe["index_put_call_ratio"]) if cboe.get("index_put_call_ratio") is not None else None,
                "raw_unit": "ratio",
                "period_end": str(cboe.get("trade_date") or "")[:10],
                "published_date": str(cboe.get("trade_date") or "")[:10],
                "observed_at": cboe.get("observed_at"),
                "source_url": cboe.get("source_url", ""),
                "locator": "cboe/market_statistics/daily",
                "data_status": "CBOE_OFFICIAL_DAILY",
            }

        return {
            "observed_at": latest_obs_at,
            "items": items,
        }

    def _read_archived_macro_series_latest(
        self, series_id: str, market: Optional[str] = None
    ) -> Optional[Tuple[float, str]]:
        """从本地 market_archive 按 SHA-256 校验读取官方 FRED/MOF 宏观时序最新实测值."""
        import hashlib
        db_path = self.root / ".cache/terminal/queue.sqlite3"
        if not db_path.exists():
            return None
        try:
            db_sig = (db_path.stat().st_mtime_ns, series_id, market)
        except OSError:
            db_sig = (0, series_id, market)
        macro_cache = getattr(self, "_macro_series_cache", None)
        if macro_cache is not None and db_sig in macro_cache:
            return macro_cache[db_sig]
        try:
            with sqlite3.connect(str(db_path), timeout=5.0) as conn:
                if market:
                    row = conn.execute(
                        "SELECT result FROM market_archive WHERE market=? AND symbol=?",
                        (market, series_id),
                    ).fetchone()
                else:
                    row = conn.execute(
                        "SELECT result FROM market_archive WHERE symbol=?",
                        (series_id,),
                    ).fetchone()
            if not row or not row[0]:
                return None
            item = json.loads(row[0])
            rp = item.get("result_path")
            if not rp:
                return None
            res_file = (self.root / rp).resolve()
            if not str(res_file).startswith(str(self.root.resolve())) or not res_file.exists():
                return None
            raw_bytes = res_file.read_bytes()
            expected_sha = item.get("result_sha256")
            if expected_sha and hashlib.sha256(raw_bytes).hexdigest() != expected_sha:
                return None
            records = json.loads(raw_bytes).get("records", [])
            for rec in reversed(records):
                obs_date = str(rec.get("observation_date") or rec.get("DATE") or "").strip()
                try:
                    val = float(rec.get(series_id))
                except (TypeError, ValueError):
                    continue
                if obs_date and math.isfinite(val):
                    out = (val, obs_date)
                    if macro_cache is None:
                        self._macro_series_cache = {}
                        macro_cache = self._macro_series_cache
                    macro_cache[db_sig] = out
                    return out
        except Exception:
            return None
        return None

    def _resolve_risk_free_baseline(
        self,
        market: str,
        quotes_map: Optional[Dict[str, Any]] = None,
        as_of_iso: Optional[str] = None,
    ) -> Tuple[Optional[float], str, str]:
        """按标的币种单一事实源解析官方无风险利率基准 (返回 decimal_rate, as_of, source_label)."""
        if quotes_map is None:
            quotes_map, q_asof = self._read_latest_raw_quotes()
            as_of_iso = as_of_iso or q_asof
        else:
            as_of_iso = as_of_iso or _utc_now_iso()

        mkt = (market or "US").strip().upper()
        scheduler = getattr(self, "scheduler", None)
        sched_inds = list(scheduler.macro_indicators()) if scheduler is not None else []
        macro_items = self._read_macro_archive_observations().get("items", {})

        if mkt == "JP":
            series = next(
                (row for row in sched_inds if row.get("id") in ("JGB10Y", "JP10Y", "IRLTLT01JPM156N")),
                {},
            )
            jgb_quote = quotes_map.get("^JGB10Y") or quotes_map.get("JGB10Y") or {}
            jgb_raw = jgb_quote.get("price") or jgb_quote.get("raw_price")
            jp_baseline = macro_items.get("jp_jgb_10y_yield", {})
            arch_jgb = self._read_archived_macro_series_latest("JGB10Y", market="JP")

            if arch_jgb is not None:
                rf = round(float(arch_jgb[0]) / 100.0, 5)
                dt_s = str(arch_jgb[1])[:10]
                return rf, dt_s, f"{rf:.2%}（JGB 10Y 官方 MOF · {dt_s}）"
            if series.get("value") is not None:
                rf = round(float(series["value"]) / 100.0, 5)
                dt_s = str(series.get("as_of") or "")[:10]
                return rf, dt_s, f"{rf:.2%}（JGB 10Y · {dt_s}）"
            if jgb_raw is not None and float(jgb_raw) > 0:
                rf = round(float(jgb_raw) / 100.0, 5)
                dt_s = str(jgb_quote.get("timestamp_iso") or as_of_iso)[:10]
                return rf, dt_s, f"{rf:.2%}（JGB 10Y · {dt_s}）"
            if jp_baseline.get("raw_value") is not None:
                rf = round(float(jp_baseline["raw_value"]) / 100.0, 5)
                dt_s = str(jp_baseline.get("period_end") or "")[:10]
                return rf, dt_s, f"{rf:.2%}（JGB 10Y 归档 · {dt_s}）"
            return None, "", ""

        series = next((row for row in sched_inds if row.get("id") == "DGS10"), {})
        if series.get("value") is None:
            arch_dgs10 = self._read_archived_macro_series_latest("DGS10", market="US")
            if arch_dgs10 is not None:
                series = {"value": arch_dgs10[0], "as_of": arch_dgs10[1]}
        tnx_quote = quotes_map.get("^TNX") or {}
        tnx_raw = tnx_quote.get("price") or tnx_quote.get("raw_price")
        tnx_date = str(tnx_quote.get("timestamp_iso") or "")[:10]
        series_date = str(series.get("as_of") or "")[:10]
        baseline = macro_items.get("us_treasury_10y_yield", {})

        if tnx_raw is not None and float(tnx_raw) > 0 and (series.get("value") is None or tnx_date >= series_date):
            rf = round(float(tnx_raw) / 100.0, 5)
            dt_s = str(tnx_quote.get("timestamp_iso") or as_of_iso)[:10]
            return rf, dt_s, f"{rf:.2%}（实时 ^TNX · {dt_s}）"
        if series.get("value") is not None:
            rf = round(float(series["value"]) / 100.0, 5)
            return rf, series_date, f"{rf:.2%}（FRED DGS10 · {series_date}）"
        if baseline.get("raw_value") is not None:
            rf = round(float(baseline["raw_value"]) / 100.0, 5)
            dt_s = str(baseline.get("period_end") or "")[:10]
            return rf, dt_s, f"{rf:.2%}（FRED DGS10 归档 · {dt_s}）"
        return None, "", ""

    def get_latest_indicators(self) -> Dict[str, Any]:
        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        macro_archive = self._read_macro_archive_observations()

        vix_q = quotes_map.get("^VIX", {})
        tnx_q = quotes_map.get("^TNX", {})
        dxy_q = quotes_map.get("DXY", {})
        n225vi_q = quotes_map.get("^N225VI", {})
        usdjpy_q = quotes_map.get("USDJPY", {})

        arch = macro_archive.get("items", {})
        t10y2y = arch.get("yield_curve_spread_10y_2y", {})
        dgs2 = arch.get("us_treasury_2y_yield", {})
        u3 = arch.get("us_unemployment_rate_u3", {})
        dexchus = arch.get("usd_cny_exchange_rate", {})
        cboe_pcr = arch.get("cboe_put_call_ratio", {})

        vix_val = float(vix_q.get("price") or 0.0)
        n225vi_val = n225vi_q.get("price")
        n225vi_status = n225vi_q.get("data_status") or "NO_QUOTE"
        n225vi_asof = n225vi_q.get("timestamp_iso") or as_of_iso
        n225vi_source = "Google Finance 授权行情"
        n225vi_sig_zh = "东京市场风险溢价监测"
        if n225vi_val is None:
            from ._common import compute_realized_volatility_pct

            n225_ent = self._load_ohlcv_archive_index().get("^N225")
            if n225_ent and n225_ent[1]:
                rv = compute_realized_volatility_pct([b["close"] for b in n225_ent[1]])
                if rv is not None:
                    n225vi_val = rv
                    n225vi_status = "ARCHIVED_BASELINE"
                    n225vi_asof = str(n225_ent[1][-1].get("date") or as_of_iso)
                    n225vi_source = "日经225日线 (^N225) 21日年化已实现波动率"
                    n225vi_sig_zh = "Yahoo 无隐含 VI 报价，按 ^N225 实际波动替代监测"
        n225vi_disp = f"{float(n225vi_val):.2f}" if isinstance(n225vi_val, (int, float)) else "N/A"
        qualified_meta = _safe_read_json(self.data_dir / "screening" / "qualified_candidates.json", {})
        sepa_total = int(qualified_meta.get("total_qualified_count") or 0)
        sepa_pivots = int(qualified_meta.get("tier0_pivot_ready_count") or 0)
        sepa_watch = int(qualified_meta.get("tier1_watchlist_count") or 0)
        sepa_scanned = int(qualified_meta.get("scanned_universe_count") or qualified_meta.get("source_result_chunks_count") or 0)
        sepa_m_break = qualified_meta.get("market_chunks_breakdown") or {}
        sepa_updated = str(qualified_meta.get("updated_at") or "")
        sepa_ready = sepa_total > 0 and qualified_meta.get("screening_mode") == "real_2stage_ohlcv_sepa"

        sepa_indicator = {
            "id": "SEPA_BREADTH",
            "name_zh": "SEPA 全市场第二阶段宽度",
            "value": sepa_pivots if sepa_ready else None,
            "display_value": f"枢轴 {sepa_pivots} / 观察 {sepa_watch}" if sepa_ready else "待正式初筛",
            "unit": "家",
            "signal": "LIVE_SEPA_FUNNEL" if sepa_ready else "PENDING_OHLCV",
            "signal_zh": f"已扫描 {sepa_scanned:,} 只归档日线，入围 {sepa_total} 只" if sepa_ready else "等待全市场日线、相对强度与形态输入",
            "data_status": "ARCHIVED_BASELINE" if sepa_ready else "EMPTY",
            "as_of": sepa_updated[:10] if sepa_ready and sepa_updated else "",
            "source": "两段式 0-Token SEPA/VCP 初筛引擎" if sepa_ready else "正式初筛运行记录",
        }
        indicators = [
            {
                "id": "^VIX",
                "name_zh": "标普500恐慌指数 (VIX)",
                "value": vix_q.get("price"),
                "display_value": f"{vix_val:.2f}" if vix_q.get("price") is not None else "N/A",
                "unit": "点",
                "signal": "HIGH_VOLATILITY_ALERT" if vix_val >= 25.0 else "NORMAL",
                "signal_zh": "波动率警戒 (>=25)" if vix_val >= 25.0 else "平稳区间",
                "data_status": vix_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": vix_q.get("timestamp_iso", as_of_iso),
                "source": "Google Finance 授权行情",
            },
            {
                "id": "^TNX",
                "name_zh": "10年期美债收益率",
                "value": tnx_q.get("price"),
                "display_value": f"{tnx_q.get('price'):.2f}%" if tnx_q.get("price") is not None else "N/A",
                "unit": "%",
                "signal": "ELEVATED_RATE",
                "signal_zh": "无风险利率锚 (高息压制估值)",
                "data_status": tnx_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": tnx_q.get("timestamp_iso", as_of_iso),
                "source": "Google Finance 授权行情",
            },
            {
                "id": "T10Y2Y",
                "name_zh": (
                    "10Y-2Y 美债期限利差 (US Treasury)"
                    if str(t10y2y.get("data_status", "")).startswith("OFFICIAL")
                    else "10Y-2Y 美债期限利差 (FRED)"
                ),
                "value": float(t10y2y["raw_value"]) if t10y2y.get("raw_value") is not None else None,
                "display_value": (
                    f"{'+' if float(t10y2y['raw_value']) >= 0 else ''}{float(t10y2y['raw_value']):.2f}% (2Y={dgs2.get('raw_value', '--')}%)"
                    if t10y2y.get("raw_value") is not None
                    else "N/A"
                ),
                "unit": "%",
                "signal": "POSITIVE_SLOPE" if (t10y2y.get("raw_value") is None or float(t10y2y["raw_value"]) >= 0) else "INVERTED",
                "signal_zh": (
                    f"美国财政部官方基准 ({t10y2y.get('period_end', '历史')})"
                    if str(t10y2y.get("data_status", "")).startswith("OFFICIAL")
                    else f"官方归档基准 ({t10y2y.get('period_end', '历史')})"
                ),
                "data_status": t10y2y.get("data_status", "ARCHIVED_BASELINE"),
                "as_of": t10y2y.get("period_end", "2026-11-27"),
                "source": t10y2y.get("source_label", "美国财政部官方经济数据归档"),
            },
            {
                "id": "DXY",
                "name_zh": "美元指数 (DXY)",
                "value": dxy_q.get("price"),
                "display_value": f"{dxy_q.get('price'):.2f}" if dxy_q.get("price") is not None else "N/A",
                "unit": "点",
                "signal": "FX_WATCH",
                "signal_zh": "全球美元流动性松紧锚",
                "data_status": dxy_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": dxy_q.get("timestamp_iso", as_of_iso),
                "source": "全球金融基准行情",
            },
            {
                "id": "USDJPY",
                "name_zh": "美元兑日元 (USD/JPY)",
                "value": usdjpy_q.get("price"),
                "display_value": (
                    f"{float(usdjpy_q['price']):.2f}"
                    if usdjpy_q.get("price") is not None
                    else (f"{float(usdjpy_q['raw_price']):.2f}" if usdjpy_q.get("raw_price") is not None else "N/A")
                ),
                "unit": "JPY",
                "signal": "STALE_BLOCKED" if usdjpy_q.get("data_status") == "STALE_BLOCKED" else "NORMAL",
                "signal_zh": "时效超期阻断 (周末闭市待补采)" if usdjpy_q.get("data_status") == "STALE_BLOCKED" else "全球美元流动性与汇率联动",
                "data_status": usdjpy_q.get("data_status", "PREVIOUS_CLOSE"),
                "as_of": usdjpy_q.get("timestamp_iso", as_of_iso),
                "source": "全球外汇基准行情",
            },
            sepa_indicator,
            {
                "id": "^N225VI",
                "name_zh": "日经波动风险监测 (^N225 21日已实现波动率)" if not n225vi_q.get("price") else "日经225波动率指数 (^N225VI)",
                "value": n225vi_val,
                "display_value": n225vi_disp,
                "unit": "点",
                "signal": "JP_VOL_WATCH" if n225vi_val is not None else "NO_QUOTE",
                "signal_zh": n225vi_sig_zh,
                "data_status": n225vi_status,
                "as_of": n225vi_asof,
                "source": n225vi_source,
            },
            {
                "id": "US_U3_ARCHIVED",
                "name_zh": "美国官方失业率 (BLS U-3) / 人民币汇率",
                "value": float(u3["raw_value"]) if u3.get("raw_value") is not None else None,
                "display_value": f"{u3.get('raw_value', '--')}% | CNY {dexchus.get('raw_value', '--')}",
                "unit": "%",
                "signal": "ARCHIVED_MACRO",
                "signal_zh": f"BLS {u3.get('period_end', '2026-10')} · FX {dexchus.get('period_end', '2026-11-28')}",
                "data_status": u3.get("data_status", "OFFICIAL_BLS_MONTHLY"),
                "as_of": u3.get("period_end", "2026-10"),
                "source": "BLS Public API v1 + Yahoo FX",
            },
        ]
        if cboe_pcr.get("raw_value") is not None:
            pcr_v = float(cboe_pcr["raw_value"])
            pcr_eq = cboe_pcr.get("equity_pcr")
            indicators.append({
                "id": "CBOE_PCR",
                "name_zh": "Cboe 期权看跌/看涨比 (PCR)",
                "value": pcr_v,
                "display_value": f"{pcr_v:.2f}" + (f" (Eq {float(pcr_eq):.2f})" if pcr_eq is not None else ""),
                "unit": "x",
                "signal": "HEDGING_ELEVATED" if pcr_v > 1.0 else ("BULLISH_FLOW" if pcr_v < 0.7 else "BALANCED"),
                "signal_zh": f"Cboe 官方日结 ({cboe_pcr.get('period_end', '')})",
                "data_status": "CBOE_OFFICIAL_DAILY",
                "as_of": cboe_pcr.get("period_end", ""),
                "source": "Cboe Daily Market Statistics",
            })

        scheduler = getattr(self, "scheduler", None)
        if scheduler is not None:
            existing_ids = {x["id"] for x in indicators}
            for macro_ind in scheduler.macro_indicators():
                # 若已有实时市场收益率 (^TNX)，避免输出冗余冲突的同一期限美债利率
                if macro_ind.get("id") == "DGS10" and "^TNX" in existing_ids:
                    continue
                if macro_ind.get("id") not in existing_ids:
                    ind_copy = dict(macro_ind)
                    if ind_copy.get("id") == "EFFR":
                        ind_copy["signal_zh"] = "美联储隔夜拆借基准利率"
                    indicators.append(ind_copy)
                    existing_ids.add(macro_ind.get("id"))
            for b_ind in scheduler.latest_sample_width():
                ind_copy = dict(b_ind)
                name = ind_copy.get("name_zh", "")
                if "样本" in name:
                    ind_copy["name_zh"] = name.replace("样本", "跟踪池")
                sig = ind_copy.get("signal_zh", "")
                if "个合格样本位于均线上方" in sig:
                    ind_copy["signal_zh"] = sig.replace("个合格样本位于均线上方", "个标的高于均线")
                indicators.append(ind_copy)
        existing_ids = {x["id"] for x in indicators}
        if "EFFR" not in existing_ids:
            effr_arch = self._read_archived_macro_series_latest("EFFR")
            if effr_arch is not None:
                effr_val, effr_date = effr_arch
                indicators.append({
                    "id": "EFFR",
                    "name_zh": "美国有效联邦基金利率",
                    "value": effr_val,
                    "display_value": f"{effr_val:.2f}%",
                    "unit": "%",
                    "signal": "RESTRICTIVE" if effr_val >= 3.5 else "ACCOMMODATIVE",
                    "signal_zh": "美联储隔夜拆借基准利率",
                    "data_status": "ARCHIVED_BASELINE",
                    "as_of": effr_date,
                    "source": "FRED 时序归档",
                })
            else:
                effr_rev = arch.get("fed_funds_effective_rate", {})
                if effr_rev.get("raw_value") is not None:
                    try:
                        effr_v = float(effr_rev["raw_value"])
                        indicators.append({
                            "id": "EFFR",
                            "name_zh": "美国有效联邦基金利率",
                            "value": effr_v,
                            "display_value": f"{effr_v:.2f}%",
                            "unit": "%",
                            "signal": "ARCHIVED_MACRO",
                            "signal_zh": f"FRED 官方归档 ({effr_rev.get('period_end', '历史')})",
                            "data_status": "ARCHIVED_BASELINE",
                            "as_of": str(effr_rev.get("period_end") or "2025-12-31"),
                            "source": "FRED 官方经济数据归档",
                        })
                    except (TypeError, ValueError):
                        pass
        if "JGB10Y" not in existing_ids:
            jgb_rf, jgb_dt, _ = self._resolve_risk_free_baseline("JP", quotes_map=quotes_map, as_of_iso=as_of_iso)
            if jgb_rf is not None:
                jgb_pct = round(jgb_rf * 100.0, 3)
                indicators.append({
                    "id": "JGB10Y",
                    "name_zh": "日本 10 年期国债收益率 (JGB 10Y)",
                    "value": jgb_pct,
                    "display_value": f"{jgb_pct:.2f}%",
                    "unit": "%",
                    "signal": "JPY_RF_ANCHOR",
                    "signal_zh": "日本财务省官方主权无风险锚",
                    "data_status": "ARCHIVED_BASELINE",
                    "as_of": jgb_dt,
                    "source": "日本财务省 (MOF) 官方归档",
                })
                existing_ids.add("JGB10Y")

        ind_lookup = {str(x.get("id") or ""): x for x in indicators}
        live_templates = []
        for raw_spec in MACRO_INDICATORS_TEMPLATE_SPECS:
            spec = dict(raw_spec)
            sym_key = str(spec.get("symbol") or "")
            matched = ind_lookup.get(sym_key)
            if sym_key == "^TNX" and (matched is None or matched.get("value") is None):
                matched = ind_lookup.get("DGS10")
            if matched and matched.get("value") is not None:
                spec["current_value"] = str(matched.get("display_value") or matched.get("value"))
                spec["status"] = str(matched.get("signal_zh") or spec.get("status") or "实测更新")
            elif sym_key in ("PCR", "OU_HalfLife", "Panic_Calming"):
                spec["current_value"] = "个股动态实算 (见分析页)"
                spec["status"] = "按单票日线与期权结构实算"
            live_templates.append(spec)

        disq_count = max(0, sepa_scanned - sepa_total) if sepa_scanned > sepa_total else 0
        sepa_breadth_payload = {
            "total_universe_scale": sepa_scanned if sepa_ready else 0,
            "stage_2_pivot_ready_count": sepa_pivots if sepa_ready else 0,
            "watchlist_forming_count": sepa_watch if sepa_ready else 0,
            "trend_disqualified_count": disq_count if sepa_ready else 0,
            "us_chunks": int(sepa_m_break.get("US") or 0) if sepa_ready else 0,
            "jp_chunks": int(sepa_m_break.get("JP") or 0) if sepa_ready else 0,
            "elapsed_seconds": 0,
            "updated_at": sepa_updated or None,
        }
        return self._envelope(
            {
                "indicators": indicators,
                "sepa_breadth": sepa_breadth_payload,
                "pipeline_macro_templates": live_templates,
            },
            as_of=as_of_iso,
            source="google-finance/raw + mof_jgb + macro-reviewed-20261012 + terminal_scheduler",
            status="FRESH" if sepa_ready else "PARTIAL",
        )
