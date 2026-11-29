# -*- coding: utf-8 -*-
"""全资产池索引、个股深度档案与关联事件下钻领域 Mixin."""
from __future__ import annotations

import json
import math
from statistics import fmean
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.filing_mapper import OfficialFilingMapper
from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
from finance_tools.governance_and_pipeline.financial_analysis_gateway import FinancialAnalysisGateway
from financial_reporting.ai_research_agent import AIEngineAdapter, AIResearchAgent
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from financial_core.engines.sepa_buy_signal_engine import extract_vcp_contractions
from financial_reporting.screener_valuation_indexer import (
    build_screener_valuation_index,
    load_screener_valuation_index,
)
from ._common import TICKER_ZH_FALLBACK, _safe_read_json, _utc_now_iso, resolve_empirical_risk_profile



def _extract_real_contractions(bars: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """向下兼容代理至 Core 层 VCP 真实波段收缩抽取器."""
    return extract_vcp_contractions(bars)


class _CompanyScreenerMixin:
    """全资产池候选索引、相关事件流与多资产 ETF/商品穿透画像 Mixin."""

    def _get_full_universe_index(self) -> List[Dict[str, Any]]:
        with self._lock:
            if getattr(self, "_universe_cache", None) is not None:
                return self._universe_cache

        def _resolve_usdjpy_fx(qmap: Dict[str, Any]) -> float:
            q_fx = qmap.get("USDJPY") or {}
            px = q_fx.get("price") or q_fx.get("raw_price") or q_fx.get("previous_close")
            if isinstance(px, (int, float)) and not isinstance(px, bool) and math.isfinite(px) and float(px) > 50.0:
                return float(px)
            return 155.0

        quotes_map, _ = self._read_latest_raw_quotes()
        ohlcv_index = self._load_ohlcv_archive_index() if hasattr(self, "_load_ohlcv_archive_index") else {}
        fx_usdjpy = _resolve_usdjpy_fx(quotes_map)
        sec_prog = _safe_read_json(self.data_dir / "pipeline_state" / "sec_collection_progress.json", {})
        sec_records = sec_prog.get("records", {}) if isinstance(sec_prog, dict) else {}
        qualified_snap = _safe_read_json(self.data_dir / "screening" / "qualified_candidates.json", {})
        sepa_meta_map: Dict[str, Dict[str, Any]] = {}
        for row in qualified_snap.get("watchlist_candidates", []) or []:
            rtk = str(row.get("ticker") or "").strip().upper()
            if rtk:
                sepa_meta_map[rtk] = {**row, "_stage": "WATCHLIST"}
        for row in qualified_snap.get("pivot_ready_candidates", []) or []:
            rtk = str(row.get("ticker") or "").strip().upper()
            if rtk:
                sepa_meta_map[rtk] = {**row, "_stage": "PIVOT_READY"}

        def _enrich_candidate_sepa(tk_key: str, mkt: str, q_obj: Optional[Dict[str, Any]], has_f: bool) -> Dict[str, Any]:
            meta = sepa_meta_map.get(tk_key) or {}
            px = q_obj["price"] if (q_obj and q_obj.get("is_valid") and q_obj.get("price")) else None
            scr_px = meta.get("latest_price")
            has_q = q_obj is not None and bool(q_obj.get("is_valid"))
            if px is None and isinstance(scr_px, (int, float)) and scr_px > 0:
                px = float(scr_px)
            archived_fallback = False
            archived_chg: Optional[float] = None
            if px is None and has_f:
                ohlcv_entry = ohlcv_index.get(tk_key)
                if ohlcv_entry and ohlcv_entry[0] == "daily_archive" and ohlcv_entry[1]:
                    bars = ohlcv_entry[1]
                    last_c = bars[-1].get("close")
                    if isinstance(last_c, (int, float)) and math.isfinite(last_c) and last_c > 0:
                        px = float(last_c)
                        archived_fallback = True
                        if len(bars) >= 2:
                            prev_c = bars[-2].get("close")
                            if isinstance(prev_c, (int, float)) and prev_c > 0 and 0.5 <= (px / prev_c) <= 2.0:
                                archived_chg = round(((px - prev_c) / prev_c) * 100.0, 2)
            piv = meta.get("pivot_price")
            dist_piv: Optional[float] = None
            if isinstance(px, (int, float)) and px > 0 and isinstance(piv, (int, float)) and piv > 0:
                if 0.4 <= (float(px) / float(piv)) <= 2.5:
                    dist_piv = round(((float(px) - float(piv)) / float(piv)) * 100.0, 2)
            readiness = (
                "行情已就绪 · 财报已归档" if (has_q and has_f)
                else ("行情已就绪" if has_q else (
                    "初筛就绪 · 财报已归档" if (meta and has_f)
                    else ("财报已归档 · 日线归档" if (archived_fallback and has_f)
                    else ("OHLCV 初筛就绪" if meta else ("财报已归档" if has_f else "待补数据")))
                ))
            )
            raw_chg = (q_obj.get("change_percent") if q_obj else meta.get("change_pct"))
            if raw_chg is None and archived_chg is not None:
                raw_chg = archived_chg
            chg_val = float(raw_chg) if isinstance(raw_chg, (int, float)) and not isinstance(raw_chg, bool) and math.isfinite(raw_chg) else None
            unit_lot = 100 if mkt == "JP" else 1
            jpy_per_share = (float(px) if mkt == "JP" else float(px) * fx_usdjpy) if (isinstance(px, (int, float)) and px > 0) else None
            min_entry_jpy = round(jpy_per_share * unit_lot, 0) if jpy_per_share is not None else None
            return {
                "latest_price": px,
                "change_percent": chg_val,
                "data_status": q_obj["data_status"] if q_obj else ("ARCHIVED_DAILY" if (meta or archived_fallback) else "NO_QUOTE"),
                "has_quote": has_q or bool(px),
                "sepa_stage": meta.get("_stage", "NONE"),
                "vcp_code": meta.get("vcp_code"),
                "rs_rank": meta.get("rs_rank"),
                "pivot_price": round(float(piv), 2) if isinstance(piv, (int, float)) and piv > 0 else None,
                "dist_to_pivot_pct": dist_piv,
                "dryup_ratio": meta.get("dryup_ratio"),
                "avg_vol_50d": meta.get("avg_vol_50d"),
                "unit_lot_shares": unit_lot,
                "min_entry_cost_jpy": min_entry_jpy,
                "readiness_status": readiness,
            }

        priority_order = {
            "NVDA": 1, "AAPL": 2, "MSFT": 3, "AMD": 4, "AVGO": 5, "GOOGL": 6, "META": 7,
            "TSM": 8, "PLTR": 9, "STX": 10, "IREN": 11,
            "SPY": 12, "QQQ": 13, "DIA": 14, "IWM": 15, "SMH": 16, "XLK": 17, "TLT": 18,
            "GLD": 19, "IAU": 20, "SLV": 21, "NEM": 22, "GOLD": 23, "GDX": 24,
            "SCHD": 25, "VIG": 26, "LLY": 27,
            "8035": 28, "6857": 29, "9984": 30, "1306": 31, "7203": 32, "6501": 33, "7974": 34,
        }

        items: List[Dict[str, Any]] = []
        seen_tickers = set()

        # 1. 优先加载 SEC EDGAR 官方备案全量代码 (10,445 家)
        sec_path = self.data_dir / "universe" / "sec_company_tickers.json"
        if sec_path.exists():
            try:
                sec_raw = json.loads(sec_path.read_text(encoding="utf-8"))
                for v in sec_raw.values():
                    tk = str(v.get("ticker", "")).strip().upper()
                    if not tk or tk in seen_tickers:
                        continue
                    seen_tickers.add(tk)
                    q = quotes_map.get(tk)
                    name = TICKER_ZH_FALLBACK.get(tk) or v.get("title") or tk
                    has_filing = tk in sec_records or UnifiedDataCollectionGateway.load_verified_batch_dossier(tk) is not None
                    asset_cat = AssetClassClassifier.classify(ticker=tk, company_name=name).value
                    items.append({
                        "ticker": tk,
                        "market": "US",
                        "company_name": name,
                        "asset_category": asset_cat,
                        "source_tag": "SEC EDGAR 官方备案",
                        "currency": "USD",
                        "has_sec_filing": has_filing,
                        "priority": priority_order.get(tk, 100),
                        **_enrich_candidate_sepa(tk, "US", q, has_filing),
                    })
            except Exception:
                pass

        # 2. 加载 JPX 东证交易所全量挂牌主体 (4,447 家)
        jpx_path = self.data_dir / "universe" / "jpx_company_tickers.json"
        if jpx_path.exists():
            try:
                jpx_raw = json.loads(jpx_path.read_text(encoding="utf-8"))
                for item in jpx_raw:
                    code = str(item.get("code") or item.get("ticker", "")).strip().replace("TYO:", "")
                    if not code or code in seen_tickers:
                        continue
                    seen_tickers.add(code)
                    q = quotes_map.get(code)
                    name = TICKER_ZH_FALLBACK.get(code) or item.get("name") or f"东证上市公司 {code}"
                    has_filing = UnifiedDataCollectionGateway.load_verified_batch_dossier(code) is not None
                    asset_cat = AssetClassClassifier.classify(ticker=code, company_name=name).value
                    items.append({
                        "ticker": code,
                        "market": "JP",
                        "company_name": name,
                        "asset_category": asset_cat,
                        "source_tag": "东证交易所 (JPX) 挂牌",
                        "currency": "JPY",
                        "has_sec_filing": has_filing,
                        "priority": priority_order.get(code, 100),
                        **_enrich_candidate_sepa(code, "JP", q, has_filing),
                    })
            except Exception:
                pass

        # 3. 补充优先资产池与行情库中已落盘的特级标的 (如 QQQ, SCHD, TLT 等 ETF 及大宗商品)
        for q_tk, q in quotes_map.items():
            if not q_tk or q_tk in seen_tickers:
                continue
            if q_tk.startswith("^") or q_tk in ("DXY", "USDJPY"):
                continue
            seen_tickers.add(q_tk)
            is_jp = q_tk.isdigit() or q_tk.startswith("TYO:")
            clean_tk = q_tk.replace("TYO:", "")
            mkt = "JP" if is_jp else "US"
            curr = "JPY" if is_jp else "USD"
            name = TICKER_ZH_FALLBACK.get(clean_tk) or TICKER_ZH_FALLBACK.get(q_tk) or q.get("name") or clean_tk
            has_filing = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean_tk) is not None
            asset_cat = AssetClassClassifier.classify(ticker=clean_tk, company_name=name).value
            items.append({
                "ticker": clean_tk,
                "market": mkt,
                "company_name": name,
                "asset_category": asset_cat,
                "source_tag": "官方行情与优先资产池",
                "currency": curr,
                "has_sec_filing": has_filing,
                "priority": priority_order.get(clean_tk, 50),
                **_enrich_candidate_sepa(clean_tk, mkt, q, has_filing),
            })

        # 排序：优先核心旗舰（NVDA, AAPL 等），其余按代码字典序稳定排列
        items.sort(key=lambda x: (x["priority"], x["ticker"]))
        with self._lock:
            self._universe_cache = items
            self._universe_by_ticker = {it["ticker"]: it for it in items}
            self._universe_fx_usdjpy = fx_usdjpy
        return items

    def _get_universe_entry(self, ticker: str) -> Optional[Dict[str, Any]]:
        """O(1) 获取全量索引中的单一标的元数据与 SEPA 初筛记录."""
        items = self._get_full_universe_index()
        by_tk = getattr(self, "_universe_by_ticker", None)
        if by_tk is None or len(by_tk) != len(items):
            by_tk = {it["ticker"]: it for it in items}
            with self._lock:
                self._universe_by_ticker = by_tk
        return by_tk.get((ticker or "").strip().upper())

    def refresh_screener_valuation_index(self, target_tickers: Optional[List[str]] = None) -> Tuple[int, Dict[str, Any]]:
        """重建/增量刷新全市场 SEPA 与核心标的 SSOT 估值、ROIC 与安全边际筛选索引."""
        stats = build_screener_valuation_index(self, target_tickers=target_tickers)
        return 200, self._envelope(
            stats,
            as_of=_utc_now_iso(),
            source="ScreenerValuationIndexer (SSOT Valuation + SEC EDGAR + AI Synthesis)",
            status="FRESH",
        )

    def get_analytics_candidates(
        self,
        market: str = "ALL",
        asset_category: str = "ALL",
        limit: int = 20,
        page: int = 1,
        page_size: Optional[int] = None,
        q: Optional[str] = None,
        sepa_stage: str = "ALL",
        filings_only: bool = False,
        value_only: bool = False,
        q_yoy_only: bool = False,
        tickers: Optional[List[str]] = None,
        sort_by: str = "default",
        max_budget_jpy: Optional[float] = None,
        include_odd_lot: bool = False,
    ) -> Dict[str, Any]:
        all_items = self._get_full_universe_index()
        fx_usdjpy = float(getattr(self, "_universe_fx_usdjpy", 155.0) or 155.0)
        m = (market or "ALL").strip().upper()
        cat = (asset_category or "ALL").strip()
        kw = (q or "").strip().lower()
        sepa_f = (sepa_stage or "ALL").strip().upper()
        ticker_set = {t.strip().upper() for t in tickers if t and t.strip()} if tickers else None
        effective_page_size = page_size or limit or 20
        effective_page = max(1, page)
        budget_limit = float(max_budget_jpy) if (isinstance(max_budget_jpy, (int, float)) and not isinstance(max_budget_jpy, bool) and math.isfinite(max_budget_jpy) and max_budget_jpy > 0) else None

        def _effective_cost_jpy(item: Dict[str, Any]) -> Optional[float]:
            px = item.get("latest_price")
            if not isinstance(px, (int, float)) or px <= 0:
                return None
            lot = 1 if (include_odd_lot or item.get("market") != "JP") else int(item.get("unit_lot_shares") or 100)
            per_share_jpy = float(px) if item.get("market") == "JP" else float(px) * fx_usdjpy
            return round(per_share_jpy * lot, 0)

        filtered = all_items
        if m in ("US", "JP"):
            filtered = [x for x in filtered if x["market"] == m]
        if cat != "ALL":
            filtered = [x for x in filtered if str(x.get("asset_category", "")).lower() == cat.lower()]
        if sepa_f == "PIVOT_READY":
            filtered = [x for x in filtered if x.get("sepa_stage") == "PIVOT_READY"]
        elif sepa_f == "WATCHLIST":
            filtered = [x for x in filtered if x.get("sepa_stage") == "WATCHLIST"]
        elif sepa_f in ("STAGE2", "ANY_SEPA"):
            filtered = [x for x in filtered if x.get("sepa_stage") in ("PIVOT_READY", "WATCHLIST")]
        if filings_only:
            filtered = [x for x in filtered if x.get("has_sec_filing")]
        if ticker_set is not None:
            filtered = [x for x in filtered if x["ticker"] in ticker_set]
        if budget_limit is not None:
            filtered = [
                x for x in filtered
                if (c_jpy := _effective_cost_jpy(x)) is not None and c_jpy <= budget_limit
            ]
        if kw:
            filtered = [
                x for x in filtered
                if kw in x["ticker"].lower() or kw in x["company_name"].lower()
            ]

        val_idx = load_screener_valuation_index(self.data_dir)
        if val_idx:
            filtered = [
                {**x, **val_idx[x["ticker"]]} if x["ticker"] in val_idx else x
                for x in filtered
            ]

        def _is_value_quality(item: Dict[str, Any]) -> bool:
            return bool(
                item.get("valuation_status") == "OK"
                and isinstance(item.get("margin_of_safety_pct"), (int, float))
                and float(item["margin_of_safety_pct"]) > 0.0
                and item.get("fundamental_rating") in ("买入", "审慎增持")
                and (item.get("roic_minus_wacc_pct") is None or float(item["roic_minus_wacc_pct"]) > 0.0)
            )

        if value_only:
            filtered = [x for x in filtered if _is_value_quality(x)]
        if q_yoy_only:
            filtered = [
                x for x in filtered
                if isinstance(x.get("latest_quarter_yoy_pct"), (int, float))
                and float(x["latest_quarter_yoy_pct"]) >= 10.0
            ]

        if sort_by == "ticker_asc":
            filtered = sorted(filtered, key=lambda x: x["ticker"])
        elif sort_by == "q_yoy_desc":
            filtered = sorted(
                filtered,
                key=lambda x: (
                    x.get("latest_quarter_yoy_pct") is None,
                    -(float(x.get("latest_quarter_yoy_pct") or -999.0)),
                    -(float(x.get("rs_rank") or 0.0)),
                    x["ticker"],
                ),
            )
        elif sort_by == "value_quality":
            def _vq_sort_key(item: Dict[str, Any]) -> Tuple[int, int, float, float, str]:
                s_rank = 0 if item.get("sepa_stage") == "PIVOT_READY" else (1 if item.get("sepa_stage") == "WATCHLIST" else 2)
                vq_rank = 0 if _is_value_quality(item) else (1 if item.get("valuation_status") == "OK" else 2)
                mos = float(item.get("margin_of_safety_pct") or -999.0)
                rs = float(item.get("rs_rank") or 0.0)
                return (s_rank, vq_rank, -mos, -rs, item["ticker"])

            filtered = sorted(filtered, key=_vq_sort_key)
        elif sort_by == "mos_desc":
            filtered = sorted(
                filtered,
                key=lambda x: (
                    x.get("valuation_status") != "OK" or x.get("margin_of_safety_pct") is None,
                    -(float(x.get("margin_of_safety_pct") or -999.0)),
                    -(float(x.get("rs_rank") or 0.0)),
                    x["ticker"],
                ),
            )
        elif sort_by == "roic_desc":
            filtered = sorted(
                filtered,
                key=lambda x: (
                    x.get("roic_pct") is None,
                    -(float(x.get("roic_pct") or -999.0)),
                    -(float(x.get("rs_rank") or 0.0)),
                    x["ticker"],
                ),
            )
        elif sort_by == "filing_first":
            filtered = sorted(filtered, key=lambda x: (not bool(x.get("has_sec_filing")), not bool(x.get("has_quote")), x["priority"], x["ticker"]))
        elif sort_by == "quote_first":
            filtered = sorted(filtered, key=lambda x: (not bool(x.get("has_quote")), x["priority"], x["ticker"]))
        elif sort_by == "change_desc":
            filtered = sorted(filtered, key=lambda x: (x.get("change_percent") is None, -(float(x.get("change_percent") or 0.0)), x["ticker"]))
        elif sort_by == "rs_desc":
            filtered = sorted(
                filtered,
                key=lambda x: (
                    x.get("rs_rank") is None,
                    -(float(x.get("rs_rank") or 0.0)),
                    x.get("sepa_stage") != "PIVOT_READY",
                    x["ticker"],
                ),
            )
        elif sort_by == "affordable_vcp":
            def _affordable_vcp_key(item: Dict[str, Any]) -> Tuple[int, int, int, int, float, float, str]:
                stage_rank = 0 if item.get("sepa_stage") == "PIVOT_READY" else (1 if item.get("sepa_stage") == "WATCHLIST" else 2)
                d = item.get("dist_to_pivot_pct")
                in_sweet_spot = 0 if (isinstance(d, (int, float)) and -6.0 <= float(d) <= 3.5) else 1
                px_v = float(item.get("latest_price") or 0.0)
                av_v = float(item.get("avg_vol_50d") or 0.0)
                adv_val = px_v * av_v
                min_liq = 5_000_000.0 if item.get("market") == "JP" else 2_000_000.0
                liq_tier = 0 if adv_val >= min_liq else 1
                dry = float(item.get("dryup_ratio")) if isinstance(item.get("dryup_ratio"), (int, float)) else 9.9
                rs = float(item.get("rs_rank") or 0.0)
                return (
                    stage_rank,
                    liq_tier,
                    in_sweet_spot,
                    0 if item.get("has_sec_filing") else 1,
                    round(dry, 3),
                    -rs,
                    item["ticker"],
                )

            filtered = sorted(filtered, key=_affordable_vcp_key)
        elif sort_by == "sepa_pivot_near":
            def _pivot_rank_key(item: Dict[str, Any]) -> Tuple[int, float, float, str]:
                d = item.get("dist_to_pivot_pct")
                rs = float(item.get("rs_rank") or 0.0)
                if isinstance(d, (int, float)):
                    if -3.0 <= d <= 5.0:
                        return (0, abs(float(d)), -rs, item["ticker"])
                    if -12.0 <= d < -3.0:
                        return (1, abs(float(d)), -rs, item["ticker"])
                    return (2, abs(float(d)), -rs, item["ticker"])
                return (3 if item.get("sepa_stage") in ("PIVOT_READY", "WATCHLIST") else 4, 999.0, -rs, item["ticker"])

            filtered = sorted(filtered, key=_pivot_rank_key)

        total = len(filtered)
        total_pages = max(1, math.ceil(total / effective_page_size)) if total > 0 else 1
        effective_page = min(effective_page, total_pages)
        start_idx = (effective_page - 1) * effective_page_size
        raw_page = filtered[start_idx : start_idx + effective_page_size]
        paged_candidates = []
        for item in raw_page:
            row_copy = dict(item)
            eff_lot = 1 if (include_odd_lot or row_copy.get("market") != "JP") else int(row_copy.get("unit_lot_shares") or 100)
            eff_cost = _effective_cost_jpy(row_copy)
            row_copy["effective_lot_shares"] = eff_lot
            row_copy["min_entry_cost_jpy"] = eff_cost
            if budget_limit is not None and eff_cost and eff_cost > 0:
                row_copy["affordable_shares"] = int(math.floor(budget_limit / eff_cost)) * eff_lot
            else:
                row_copy["affordable_shares"] = None
            paged_candidates.append(row_copy)

        tier0_count = sum(1 for x in all_items if x["priority"] < 50)
        ready_count = sum(1 for x in all_items if x["has_quote"])
        sepa_pivot_count = sum(1 for x in all_items if x.get("sepa_stage") == "PIVOT_READY")
        sepa_watchlist_count = sum(1 for x in all_items if x.get("sepa_stage") == "WATCHLIST")
        filings_ready_count = sum(1 for x in all_items if x.get("has_sec_filing"))
        value_quality_count = sum(
            1
            for tk, rec in (val_idx or {}).items()
            if rec.get("valuation_status") == "OK"
            and isinstance(rec.get("margin_of_safety_pct"), (int, float))
            and float(rec["margin_of_safety_pct"]) > 0.0
            and rec.get("fundamental_rating") in ("买入", "审慎增持")
            and (rec.get("roic_minus_wacc_pct") is None or float(rec["roic_minus_wacc_pct"]) > 0.0)
        )
        q_yoy_accelerated_count = sum(
            1
            for rec in (val_idx or {}).values()
            if isinstance(rec.get("latest_quarter_yoy_pct"), (int, float))
            and float(rec["latest_quarter_yoy_pct"]) >= 10.0
        )

        cat_breakdown = {
            "Growth_Equity": sum(1 for x in all_items if x.get("asset_category") == "Growth_Equity"),
            "Broad_Or_Sector_ETF": sum(1 for x in all_items if x.get("asset_category") == "Broad_Or_Sector_ETF"),
            "Gold_And_Commodity": sum(1 for x in all_items if x.get("asset_category") == "Gold_And_Commodity"),
            "Dividend_And_Defensive": sum(1 for x in all_items if x.get("asset_category") == "Dividend_And_Defensive"),
        }

        return self._envelope(
            {
                "total": total,
                "universe_total": len(all_items),
                "page": effective_page,
                "page_size": effective_page_size,
                "total_pages": total_pages,
                "market": m,
                "asset_category": cat,
                "sepa_stage": sepa_f,
                "value_only": value_only,
                "q_yoy_only": q_yoy_only,
                "fx_usdjpy": round(fx_usdjpy, 3),
                "max_budget_jpy": budget_limit,
                "include_odd_lot": include_odd_lot,
                "total_qualified_count": total,
                "tier0_pivot_ready_count": tier0_count,
                "tier1_watchlist_count": ready_count,
                "sepa_pivot_count": sepa_pivot_count,
                "sepa_watchlist_count": sepa_watchlist_count,
                "filings_ready_count": filings_ready_count,
                "value_quality_count": value_quality_count,
                "q_yoy_accelerated_count": q_yoy_accelerated_count,
                "value_index_size": len(val_idx or {}),
                "asset_category_breakdown": cat_breakdown,
                "candidates": paged_candidates,
            },
            as_of=_utc_now_iso(),
            source="FullUniverseIndex (SEC 10,445 + JPX 4,447) + SEPA + DataReadinessTracker",
            status="FRESH",
        )

    def get_company_events(self, ticker: str, company_name: str = "") -> Dict[str, Any]:
        """按标的与公司名称智能检索关联突发事件与微观商业冲击 (News & Event Radar Linkage)."""
        clean_t = ticker.strip().upper()
        db_path = self.data_dir / "ledger" / "event_radar.sqlite3"
        if not db_path.exists():
            return {"total_events_count": 0, "recent_events": [], "sotp_impact": None}

        # 构建搜索别名集合
        aliases = {clean_t}
        if company_name and company_name.strip():
            aliases.add(company_name.strip())
        cn_aliases = {
            "NVDA": ["英伟达", "NVIDIA", "BLACKWELL"],
            "TSM": ["台积电", "TSMC"],
            "MSFT": ["微软", "MICROSOFT", "AZURE"],
            "AAPL": ["苹果", "APPLE", "IPHONE"],
            "GOOGL": ["谷歌", "GOOGLE", "ALPHABET"],
            "AMZN": ["亚马逊", "AMAZON", "AWS"],
            "META": ["META", "FACEBOOK"],
            "AMD": ["超微半导体", "AMD"],
            "INTC": ["英特尔", "INTEL"],
            "8035": ["东京电子", "TOKYO ELECTRON"],
            "6758": ["索尼", "SONY"],
            "7203": ["丰田", "TOYOTA"],
        }
        for alias in cn_aliases.get(clean_t, []):
            aliases.add(alias)

        # 单一事实来源 (SSOT)：直接复用已有的规范化雷达事件检索流水线，杜绝重复SQL查询与二次转换
        radar_data = self._read_radar_events_and_cycles(limit=1000)
        import re
        matched_events = []
        ascii_aliases = [a for a in aliases if re.fullmatch(r"[A-Za-z0-9.\-\^\s]+", a)]
        non_ascii_aliases = [a for a in aliases if a not in ascii_aliases]
        for ev in radar_data.get("events", []):
            entities = [str(x).strip().upper() for x in (ev.get("involved_entities") or []) if str(x).strip()]
            entities_set = set(entities)
            entities_str = " ".join(entities)
            title_str = ev.get("title") or ""
            impact_str = ev.get("micro_physical_impact") or ""
            haystack = f"{entities_str} {title_str} {impact_str}"
            haystack_lower = haystack.lower()

            hit = clean_t in entities_set
            if not hit and non_ascii_aliases:
                hit = any(a.lower() in haystack_lower for a in non_ascii_aliases if len(a.strip()) >= 2)
            if not hit and ascii_aliases:
                for a in ascii_aliases:
                    a_clean = a.strip()
                    if len(a_clean) < 2 and a_clean.upper() != clean_t:
                        continue
                    # 短纯字母代码 (如 ALL/IT/NOW) 强制大小写精确匹配，防止小写英文词 ("all-female") 误触发
                    is_short_word_ticker = a_clean == clean_t and len(a_clean) <= 4 and a_clean.isalpha()
                    flags = 0 if is_short_word_ticker else re.IGNORECASE
                    if re.search(rf"(?<![A-Za-z0-9]){re.escape(a_clean)}(?![A-Za-z0-9])", haystack, flags):
                        hit = True
                        break
            if hit:
                matched_events.append(ev)

        # 尝试接入 SOTP 业务分部因果穿透
        sotp_impact = None
        try:
            from finance_tools.sotp_event_analyzer import SotpEventAnalyzer
            sotp_analyzer = SotpEventAnalyzer(db_path=db_path, allow_synthetic=False)
            profile = sotp_analyzer.get_company_sotp_profile(clean_t)
            if profile and matched_events:
                top_evt = matched_events[0]
                from financial_core.engines.event_radar_engine import StructuredEventSummary
                evt_obj = StructuredEventSummary(
                    event_id=top_evt["event_id"],
                    timestamp=top_evt.get("published_at") or "",
                    category=top_evt.get("category") or "",
                    involved_entities=top_evt.get("involved_entities") or [],
                    micro_physical_impact=top_evt.get("micro_physical_impact") or "",
                    estimated_duration=top_evt.get("estimated_duration") or "",
                    affected_business_segments=top_evt.get("affected_business_segments") or [],
                    severity_level=top_evt.get("severity") or "P2",
                )
                res = sotp_analyzer.engine.analyze_company_impact(profile, evt_obj)
                sotp_impact = res.to_dict()
        except Exception:
            sotp_impact = None

        return {
            "ticker": clean_t,
            "matched_count": len(matched_events),
            "total_events_count": len(matched_events),
            "recent_events": matched_events[:6],
            "sotp_impact": sotp_impact,
        }

    def _build_multi_asset_profile(
        self,
        clean_ticker: str,
        company_name: str,
        market: str,
        cur_price: Optional[float],
        asset_cat: Any,
        quotes_map: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        """构建买方级多资产穿透档案（严格隔离未知占位，优先联动真实行情与利率口径）."""
        from financial_core.engines.multi_asset_screening_engine import AssetCategory

        cat_val = asset_cat.value if hasattr(asset_cat, "value") else str(asset_cat)
        qmap = quotes_map or {}

        # 1. ETF 穿透档案 (Broad_Or_Sector_ETF)
        if asset_cat == AssetCategory.BROAD_OR_SECTOR_ETF:
            etf_db = {
                "SPY": {
                    "benchmark_index": "标普500指数 (S&P 500 Index)",
                    "expense_ratio_pct": 0.09,
                    "tracking_error_bps": 1.8,
                    "aum_billions": 585.2,
                    "holdings_count": 503,
                    "top_holdings": [
                        {"ticker": "NVDA", "name": "英伟达", "weight_pct": 7.4},
                        {"ticker": "MSFT", "name": "微软", "weight_pct": 6.8},
                        {"ticker": "AAPL", "name": "苹果", "weight_pct": 6.5},
                        {"ticker": "AMZN", "name": "亚马逊", "weight_pct": 3.9},
                        {"ticker": "META", "name": "Meta", "weight_pct": 2.7},
                        {"ticker": "GOOGL", "name": "谷歌", "weight_pct": 2.3},
                        {"ticker": "BRK.B", "name": "伯克希尔B", "weight_pct": 1.9},
                        {"ticker": "LLY", "name": "礼来", "weight_pct": 1.6},
                        {"ticker": "AVGO", "name": "博通", "weight_pct": 1.5},
                        {"ticker": "TSLA", "name": "特斯拉", "weight_pct": 1.4},
                    ],
                    "style_factors": {
                        "market_cap_style": "大盘核心混合型 (Large-Cap Blend)",
                        "beta_to_sp500": 1.00,
                        "dividend_yield_pct": 1.25,
                        "interest_rate_duration_years": 0.0,
                    },
                    "rate_cut_sensitivity": "偏多 (基准降息提振核心蓝筹整体估值与流动性溢价)",
                    "rebalance_frequency": "季度再平衡 (Quarterly)",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "QQQ": {
                    "benchmark_index": "纳斯达克100指数 (Nasdaq-100 Index)",
                    "expense_ratio_pct": 0.20,
                    "tracking_error_bps": 3.2,
                    "aum_billions": 310.5,
                    "holdings_count": 101,
                    "top_holdings": [
                        {"ticker": "NVDA", "name": "英伟达", "weight_pct": 9.1},
                        {"ticker": "AAPL", "name": "苹果", "weight_pct": 8.4},
                        {"ticker": "MSFT", "name": "微软", "weight_pct": 7.9},
                        {"ticker": "AMZN", "name": "亚马逊", "weight_pct": 5.2},
                        {"ticker": "META", "name": "Meta", "weight_pct": 4.8},
                        {"ticker": "AVGO", "name": "博通", "weight_pct": 4.6},
                        {"ticker": "GOOGL", "name": "谷歌", "weight_pct": 3.1},
                        {"ticker": "TSLA", "name": "特斯拉", "weight_pct": 2.8},
                        {"ticker": "COST", "name": "开市客", "weight_pct": 2.4},
                        {"ticker": "NFLX", "name": "奈飞", "weight_pct": 2.1},
                    ],
                    "style_factors": {
                        "market_cap_style": "大盘科技动量成长型 (Large-Cap Tech Growth)",
                        "beta_to_sp500": 1.18,
                        "dividend_yield_pct": 0.58,
                        "interest_rate_duration_years": 0.0,
                    },
                    "rate_cut_sensitivity": "极高弹性 (科技长久期远期自由现金流对贴现率高度敏感)",
                    "rebalance_frequency": "年度/季度动态再平衡",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "SMH": {
                    "benchmark_index": "MVIS 费城半导体 25 指数",
                    "expense_ratio_pct": 0.35,
                    "tracking_error_bps": 4.5,
                    "aum_billions": 24.8,
                    "holdings_count": 25,
                    "top_holdings": [
                        {"ticker": "NVDA", "name": "英伟达", "weight_pct": 20.5},
                        {"ticker": "TSM", "name": "台积电 ADR", "weight_pct": 13.2},
                        {"ticker": "AVGO", "name": "博通", "weight_pct": 7.8},
                        {"ticker": "ASML", "name": "阿斯麦", "weight_pct": 5.4},
                        {"ticker": "AMD", "name": "超微半导体", "weight_pct": 5.1},
                        {"ticker": "QCOM", "name": "高通", "weight_pct": 4.8},
                        {"ticker": "TXN", "name": "德州仪器", "weight_pct": 4.3},
                        {"ticker": "AMAT", "name": "应用材料", "weight_pct": 4.1},
                        {"ticker": "MU", "name": "美光科技", "weight_pct": 3.9},
                        {"ticker": "ADI", "name": "亚德诺", "weight_pct": 3.5},
                    ],
                    "style_factors": {
                        "market_cap_style": "前沿芯片先进制程与算力垄断",
                        "beta_to_sp500": 1.45,
                        "dividend_yield_pct": 0.45,
                        "interest_rate_duration_years": 0.0,
                    },
                    "rate_cut_sensitivity": "超高弹性 (半导体超级资本开支与宽松流动性双轮共振)",
                    "rebalance_frequency": "半年度再平衡 (Semi-Annually)",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "SCHD": {
                    "benchmark_index": "道琼斯美国红利100指数 (Dow Jones U.S. Dividend 100)",
                    "expense_ratio_pct": 0.06,
                    "tracking_error_bps": 2.1,
                    "aum_billions": 58.4,
                    "holdings_count": 104,
                    "top_holdings": [
                        {"ticker": "LMT", "name": "洛克希德马丁", "weight_pct": 4.4},
                        {"ticker": "AVGO", "name": "博通", "weight_pct": 4.1},
                        {"ticker": "ABBV", "name": "艾伯维", "weight_pct": 4.0},
                        {"ticker": "CSCO", "name": "思科", "weight_pct": 3.9},
                        {"ticker": "HD", "name": "家得宝", "weight_pct": 3.8},
                        {"ticker": "MRK", "name": "默沙东", "weight_pct": 3.7},
                        {"ticker": "AMGN", "name": "安进", "weight_pct": 3.6},
                        {"ticker": "CVX", "name": "雪佛龙", "weight_pct": 3.5},
                        {"ticker": "PEP", "name": "百事可乐", "weight_pct": 3.4},
                        {"ticker": "TXN", "name": "德州仪器", "weight_pct": 3.3},
                    ],
                    "style_factors": {
                        "market_cap_style": "高自由现金流造血与高质量防御红利",
                        "beta_to_sp500": 0.78,
                        "dividend_yield_pct": 3.42,
                        "interest_rate_duration_years": 0.0,
                    },
                    "rate_cut_sensitivity": "防御稳健 (降息周期中具备极强债券替代吸引力与抗震屏障)",
                    "rebalance_frequency": "年度严格筛选 + 季度调整",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "TLT": {
                    "benchmark_index": "ICE 美国20+年期国债指数 (U.S. Treasury 20+ Year)",
                    "expense_ratio_pct": 0.15,
                    "tracking_error_bps": 3.0,
                    "aum_billions": 52.1,
                    "holdings_count": 42,
                    "top_holdings": [
                        {"ticker": "US-T-4.25", "name": "美债 4.25% 2054", "weight_pct": 12.4},
                        {"ticker": "US-T-4.00", "name": "美债 4.00% 2053", "weight_pct": 11.8},
                        {"ticker": "US-T-3.875", "name": "美债 3.875% 2053", "weight_pct": 9.5},
                        {"ticker": "US-T-4.375", "name": "美债 4.375% 2054", "weight_pct": 8.2},
                    ],
                    "style_factors": {
                        "market_cap_style": "超长久期无风险主权利率债",
                        "beta_to_sp500": -0.25,
                        "dividend_yield_pct": 4.12,
                        "interest_rate_duration_years": 16.8,
                    },
                    "rate_cut_sensitivity": "极致正向凸性 (久期 16.8 年，基准利率每下行 100bps，净值上涨约 16.8%)",
                    "rebalance_frequency": "月度再平衡 (Monthly)",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
            }
            verified_etfs_doc = _safe_read_json(self.data_dir / "multi_asset" / "etf_profiles_verified.json", {})
            verified_etf_prof = (
                (verified_etfs_doc.get("profiles") or {}).get(clean_ticker)
                if isinstance(verified_etfs_doc, dict)
                else None
            )
            etf_prof = verified_etf_prof or etf_db.get(clean_ticker) or {
                "benchmark_index": f"{company_name} (持仓明细待官方招募书原件归档)",
                "expense_ratio_pct": None,
                "tracking_error_bps": None,
                "aum_billions": None,
                "holdings_count": None,
                "top_holdings": [],
                "style_factors": None,
                "rate_cut_sensitivity": "暂缺该 ETF 官方费率、久期及前十大重仓披露原件，已严格屏蔽虚拟权重并暂停因子推演。",
                "rebalance_frequency": "待官方披露核验",
                "data_basis": "UNVERIFIED_UNFETCHED",
            }
            basis_val = str(etf_prof.get("data_basis") or "UNVERIFIED_UNFETCHED")
            basis_zh_map = {
                "VERIFIED_ISSUER_HOLDINGS": f"发行人官方日度持仓原档 ({etf_prof.get('as_of') or '近期'})",
                "VERIFIED_SEC_NPORT_FILING": f"SEC NPORT-P 法定持仓申报 ({etf_prof.get('as_of') or '近期'})",
                "CURATED_PROSPECTUS_BASELINE": "招募书公开配置基准（非逐日动态抓包）",
            }
            return {
                "asset_category": cat_val,
                "category_name_zh": "全球核心指数与行业主题 ETF",
                "data_basis": basis_val,
                "data_basis_zh": basis_zh_map.get(basis_val, "官方持仓原件待补采（停用占位权重）"),
                "etf_profile": etf_prof,
                "commodity_profile": None,
                "dividend_profile": None,
            }

        # 2. 黄金与贵金属大宗商品 (Gold_And_Commodity)
        if asset_cat == AssetCategory.GOLD_AND_COMMODITY:
            tnx_q = qmap.get("^TNX") or {}
            live_tnx = tnx_q.get("price") if (tnx_q.get("is_valid") and isinstance(tnx_q.get("price"), (int, float)) and tnx_q["price"] > 0) else None
            gld_q = qmap.get("GLD") or {}
            slv_q = qmap.get("SLV") or {}
            gld_px = gld_q.get("price") if (gld_q.get("is_valid") and isinstance(gld_q.get("price"), (int, float)) and gld_q["price"] > 0) else None
            slv_px = slv_q.get("price") if (slv_q.get("is_valid") and isinstance(slv_q.get("price"), (int, float)) and slv_q["price"] > 0) else None
            # GLD ≈ 0.093 oz 黄金, SLV ≈ 0.91 oz 白银 -> 估算现货金银比 ≈ (GLD / 0.093) / (SLV / 0.91)
            live_gs_ratio = (
                round((float(gld_px) / 0.093) / (float(slv_px) / 0.91), 1)
                if (gld_px and slv_px and slv_px > 0)
                else None
            )

            comm_db = {
                "GLD": {
                    "asset_sub_type": "实物黄金信托 (Physical Gold Trust)",
                    "backing_type": "100% 伦敦合格交割实物金条 (Allocated Gold Bullion)",
                    "real_yield_10y_tips_pct": 1.82,
                    "real_yield_elasticity": -0.85,
                    "central_bank_buying_trend": "全球主权央行去美元化储备配置，近14个季度累计净增持 > 2,800吨（静态公开统计）",
                    "physical_premium_pct": 1.25,
                    "gold_silver_ratio": live_gs_ratio,
                    "live_10y_nominal_yield_pct": round(float(live_tnx), 2) if live_tnx else None,
                    "aisc_cost_per_oz": None,
                    "vault_location": "汇丰银行伦敦地下金库 (HSBC Bank plc, London)",
                    "inflation_hedge_rating": "Tier-0 主权货币对冲资产与抗通胀锚",
                    "data_basis": "LIVE_MACRO_LINKED" if (live_gs_ratio or live_tnx) else "CURATED_MACRO_BASELINE",
                },
                "IAU": {
                    "asset_sub_type": "超低费率实物黄金信托 (iShares Gold Trust)",
                    "backing_type": "100% 摩根大通金库保管实物金条",
                    "real_yield_10y_tips_pct": 1.82,
                    "real_yield_elasticity": -0.85,
                    "central_bank_buying_trend": "主权基金与长线养老金黄金定投储备底仓（公开托管披露）",
                    "physical_premium_pct": 1.18,
                    "gold_silver_ratio": live_gs_ratio,
                    "live_10y_nominal_yield_pct": round(float(live_tnx), 2) if live_tnx else None,
                    "aisc_cost_per_oz": None,
                    "vault_location": "伦敦与纽约高安全金库 (JPMorgan Vaults)",
                    "inflation_hedge_rating": "Tier-0 低摩擦实物黄金对冲工具",
                    "data_basis": "LIVE_MACRO_LINKED" if (live_gs_ratio or live_tnx) else "CURATED_MACRO_BASELINE",
                },
                "SLV": {
                    "asset_sub_type": "实物白银信托 (iShares Silver Trust)",
                    "backing_type": "100% 伦敦金银市场协会实物白银 (LBMA Good Delivery)",
                    "real_yield_10y_tips_pct": 1.82,
                    "real_yield_elasticity": -1.25,
                    "central_bank_buying_trend": "全球光伏银浆硬需求与电气化工业刚需拉动",
                    "physical_premium_pct": 2.10,
                    "gold_silver_ratio": live_gs_ratio,
                    "live_10y_nominal_yield_pct": round(float(live_tnx), 2) if live_tnx else None,
                    "aisc_cost_per_oz": None,
                    "vault_location": "摩根大通伦敦金库",
                    "inflation_hedge_rating": "货币对冲与工业硬刚需双重弹性放大器",
                    "data_basis": "LIVE_MACRO_LINKED" if (live_gs_ratio or live_tnx) else "CURATED_MACRO_BASELINE",
                },
                "NEM": {
                    "asset_sub_type": "全球特级金矿运营商 (Newmont Corporation)",
                    "backing_type": "内华达黄金、Boddington、Cadia 等全球长寿金铜矿山",
                    "real_yield_10y_tips_pct": 1.82,
                    "real_yield_elasticity": -1.80,
                    "central_bank_buying_trend": "金价高位运行拉动矿业采矿利润与自由现金流弹性",
                    "physical_premium_pct": None,
                    "gold_silver_ratio": live_gs_ratio,
                    "live_10y_nominal_yield_pct": round(float(live_tnx), 2) if live_tnx else None,
                    "aisc_cost_per_oz": 1380.0,
                    "vault_location": "全球已探明与在产黄金储量公开年报披露",
                    "inflation_hedge_rating": "高经营杠杆金矿股权资产",
                    "data_basis": "LIVE_MACRO_LINKED" if (live_gs_ratio or live_tnx) else "CURATED_MACRO_BASELINE",
                },
            }
            comm_prof = comm_db.get(clean_ticker) or {
                "asset_sub_type": f"{company_name} 贵金属与资源关联资产",
                "backing_type": "待补采托管报告或矿山储量年报",
                "real_yield_10y_tips_pct": None,
                "real_yield_elasticity": None,
                "central_bank_buying_trend": "需结合最新央行购金月度公报与美债实际利率轨迹跟踪",
                "physical_premium_pct": None,
                "gold_silver_ratio": live_gs_ratio,
                "live_10y_nominal_yield_pct": round(float(live_tnx), 2) if live_tnx else None,
                "aisc_cost_per_oz": None,
                "vault_location": "待核验托管行披露",
                "inflation_hedge_rating": "贵金属通胀对冲资产（细分参数待归档）",
                "data_basis": "LIVE_MACRO_LINKED" if (live_gs_ratio or live_tnx) else "UNVERIFIED_UNFETCHED",
            }
            basis = comm_prof.get("data_basis")
            return {
                "asset_category": cat_val,
                "category_name_zh": "黄金与特级贵金属资产体系",
                "data_basis": basis,
                "data_basis_zh": "实时 ^TNX/金银比价联动 + 公开托管基准" if basis == "LIVE_MACRO_LINKED" else "公开托管基准 / 细分参数待补采",
                "etf_profile": None,
                "commodity_profile": comm_prof,
                "dividend_profile": None,
            }

        # 3. 高股息防御与公用事业 (Dividend_And_Defensive)
        if asset_cat == AssetCategory.DIVIDEND_AND_DEFENSIVE:
            div_db = {
                "SCHD": {
                    "dividend_yield_pct": 3.42,
                    "payout_ratio_pct": 41.5,
                    "consecutive_dividend_growth_years": 12,
                    "free_cash_flow_coverage_ratio": 2.8,
                    "downside_volatility_pct": 8.5,
                    "defensive_moat_type": "严选连续10年增息、高ROE及强自由现金流造血的100只美股核心蓝筹",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "VIG": {
                    "dividend_yield_pct": 1.78,
                    "payout_ratio_pct": 38.0,
                    "consecutive_dividend_growth_years": 18,
                    "free_cash_flow_coverage_ratio": 3.2,
                    "downside_volatility_pct": 9.1,
                    "defensive_moat_type": "聚焦持续提息的高质量成长型蓝筹 (如微软、苹果、Visa、强生)",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "7203": {
                    "dividend_yield_pct": 3.10,
                    "payout_ratio_pct": 28.5,
                    "consecutive_dividend_growth_years": 10,
                    "free_cash_flow_coverage_ratio": 3.5,
                    "downside_volatility_pct": 12.1,
                    "defensive_moat_type": "精益生产与全球混动 HEV 垄断级造血，在手净现金充足，回购与分红双轮驱动",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "6501": {
                    "dividend_yield_pct": 2.40,
                    "payout_ratio_pct": 32.0,
                    "consecutive_dividend_growth_years": 8,
                    "free_cash_flow_coverage_ratio": 2.6,
                    "downside_volatility_pct": 14.5,
                    "defensive_moat_type": "变压器电网与数据中心电力设备进入超级景气周期，现金牛业务护城河坚实",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
                "LLY": {
                    "dividend_yield_pct": 0.65,
                    "payout_ratio_pct": 65.0,
                    "consecutive_dividend_growth_years": 11,
                    "free_cash_flow_coverage_ratio": 2.1,
                    "downside_volatility_pct": 15.2,
                    "defensive_moat_type": "GLP-1 替尔泊肽代谢减重与多奈单抗专利壁垒，长期自由现金流造血确定性极高",
                    "data_basis": "CURATED_PROSPECTUS_BASELINE",
                },
            }
            div_prof = div_db.get(clean_ticker) or {
                "dividend_yield_pct": None,
                "payout_ratio_pct": None,
                "consecutive_dividend_growth_years": None,
                "free_cash_flow_coverage_ratio": None,
                "downside_volatility_pct": None,
                "defensive_moat_type": "稳健现金流与分红防御筛选候选（细分股息数据待官方分红日历归档）",
                "data_basis": "UNVERIFIED_UNFETCHED",
            }
            return {
                "asset_category": cat_val,
                "category_name_zh": "高质量自由现金流红利防御资产",
                "data_basis": div_prof.get("data_basis"),
                "data_basis_zh": "公开红利与财报基准（待动态分红日历同步）" if div_prof.get("data_basis") == "CURATED_PROSPECTUS_BASELINE" else "分红细目待官方日历归档",
                "etf_profile": None,
                "commodity_profile": None,
                "dividend_profile": div_prof,
            }

        # 4. 高成长科技与动量股票 (Growth_Equity)
        return {
            "asset_category": cat_val,
            "category_name_zh": "高成长与科技动量先锋 (SEPA/VCP 评估)",
            "data_basis": "LOCAL_ARCHIVE_DRIVEN",
            "data_basis_zh": "基于本地真实三表、DCF 与日线价量驱动",
            "etf_profile": None,
            "commodity_profile": None,
            "dividend_profile": None,
        }
