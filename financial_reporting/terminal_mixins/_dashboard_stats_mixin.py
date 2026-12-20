# -*- coding: utf-8 -*-
"""大盘统计、宏观仪表盘雷达与核心资产卡片领域 Mixin."""
from __future__ import annotations

from datetime import datetime, timezone
import json
import math
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.debt_strain import STRAIN_LABEL_ZH, STRAIN_VERDICT_GRADE
from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.prediction_ledger import PredictionLedger
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from finance_tools.governance_and_pipeline.company_names import display_name
from finance_tools.governance_and_pipeline.macro_snapshot import ARCHIVE_DB_REL, load_macro_snapshot
from financial_reporting.market_regime_rules import load_regime_rules, reading_band
from financial_reporting.market_breadth_reading import (
    high_low_reading,
    is_breadth_equity,
    is_current_bar,
    latest_session_dates,
    load_breadth_params,
    ma_tier_readings,
)

from ._common import (
    ROOT,
    _safe_read_json,
    _utc_now_iso,
    compute_realized_volatility_pct,
    universe_counts,
)




DISTRIBUTION_SHAPE_MIN_SAMPLES = 30   # 样本少于此数不判断分布形状
DISTRIBUTION_SYMMETRIC_BAND = 0.1     # 四分位偏度绝对值在此以内视为大致对称（取值范围 -1~1）


WATCH_GROUPS_PATH = ROOT / "config" / "dashboard_watch_groups.json"
_WATCH_GROUPS_CACHE: Dict[str, Any] = {}


def load_watch_groups() -> List[Dict[str, Any]]:
    """首页重点标的分组名单（config/dashboard_watch_groups.json），文件改动后自动重读。"""
    mtime = WATCH_GROUPS_PATH.stat().st_mtime_ns
    if _WATCH_GROUPS_CACHE.get("mtime") != mtime:
        groups = json.loads(WATCH_GROUPS_PATH.read_text(encoding="utf-8"))["groups"]
        ids = [g["id"] for g in groups]
        if len(set(ids)) != len(ids) or any(not g.get("name") or not g.get("members") for g in groups):
            raise ValueError("重点标的分组名单有重复标识，或有分组缺少名称、成员")
        _WATCH_GROUPS_CACHE.update(mtime=mtime, groups=groups)
    return _WATCH_GROUPS_CACHE["groups"]


def _return_distribution_shape(returns: List[float]) -> Optional[Dict[str, Any]]:
    """当日全市场个股涨跌幅的分布形状，样本不足时返回 None。

    用四分位偏度（上四分位、下四分位相对中位数的距离差），不用三阶矩偏度：
    全市场上万只股票里只要有一两只异常涨跌（如低价股翻倍），三阶矩偏度就会被拉到上百，失去意义。
    """
    n = len(returns)
    if n < DISTRIBUTION_SHAPE_MIN_SAMPLES:
        return None
    s = sorted(returns)
    q1, q2, q3 = s[n // 4], s[n // 2], s[(3 * n) // 4]
    spread = q3 - q1
    skew = ((q3 - q2) - (q2 - q1)) / spread if spread > 0 else 0.0
    if skew > DISTRIBUTION_SYMMETRIC_BAND:
        label = "右偏：上涨一侧拉得更开"
    elif skew < -DISTRIBUTION_SYMMETRIC_BAND:
        label = "左偏：下跌一侧拉得更开"
    else:
        label = "大致对称"
    return {"label": label, "quartile_skew": round(skew, 2), "sample_count": n}

class _DashboardStatsMixin:
    """核心资产估值决策卡、全盘宽度与 SEPA 漏斗情绪统计 Mixin."""

    def get_core_equities_valuation_cards(
        self,
        quotes_map: Optional[Dict[str, Any]] = None,
        as_of_iso: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """获取核心权重标的（美股科技核心/芯片龙头与日股代表企业）的量化估值决策卡片."""
        now = time.time()
        if quotes_map is None:
            quotes_map, as_of_iso = self._read_latest_raw_quotes()
        else:
            as_of_iso = as_of_iso or _utc_now_iso()

        with self._lock:
            if (
                hasattr(self, "_cached_core_cards")
                and self._cached_core_cards
                and getattr(self, "_cached_core_cards_asof", None) == as_of_iso
                and (now - getattr(self, "_cached_core_cards_time", 0) < 120)
            ):
                return self._cached_core_cards

        target_tickers = [
            ("NVDA", "US"), ("AAPL", "US"), ("MSFT", "US"),
            ("GOOGL", "US"), ("META", "US"), ("AMD", "US"), ("AVGO", "US"),
            ("8035", "JP"), ("6857", "JP"), ("9984", "JP")
        ]
        ledger_valid = True
        try:
            ledger_valid, _ = PredictionLedger(
                db_path=self.data_dir / "ledger" / "predictions_ledger.sqlite3"
            ).verify_integrity()
        except Exception:
            ledger_valid = False

        cards = []
        for ticker, market in target_tickers:
            q_info = quotes_map.get(ticker) or {}
            raw_p = q_info.get("price") if q_info.get("is_valid") and q_info.get("price") else q_info.get("raw_price")
            cur_p = float(raw_p) if raw_p else None
            curr = "JPY" if market == "JP" else "USD"
            sym = "¥" if market == "JP" else "$"
            fmt_p = f"{sym}{cur_p:,.2f}" if cur_p is not None and market == "US" else (f"{sym}{int(cur_p):,}" if cur_p is not None else "—")
            c_name = display_name(ticker, market)

            card: Dict[str, Any] = {
                "ticker": ticker,
                "company_name": c_name,
                "market": market,
                "currency": curr,
                "current_price": cur_p,
                "formatted_price": fmt_p,
                "data_status": q_info.get("data_status") or "PREVIOUS_CLOSE",
                "timestamp_formatted": q_info.get("timestamp_formatted") or "前收盘基准",
                "has_valuation": False,
                "corridor": None,
                "fundamentals": None,
            }

            try:
                if not ledger_valid:
                    raise ValueError("预测账本验签失败")
                code, val_res = self.auto_calculate_company_valuation(
                    ticker, quotes_map=quotes_map, as_of_iso=as_of_iso, skip_ledger_verify=True,
                )
                if code == 200 and val_res.get("data"):
                    v_data = val_res["data"]
                    c_data = v_data.get("valuation_corridor") or {}
                    facts = v_data.get("underlying_facts") or {}
                    fl = c_data.get("conservative_floor", {}).get("value_per_share")
                    fa = c_data.get("base_fair_value", {}).get("value_per_share")
                    tg = c_data.get("optimistic_target", {}).get("value_per_share")
                    mos = c_data.get("margin_of_safety_pct")
                    gr = c_data.get("verdict_grade")
                    card["has_valuation"] = True
                    card["corridor"] = {
                        "conservative_floor": fl,
                        "base_fair_value": fa,
                        "optimistic_target": tg,
                        "margin_of_safety_pct": mos,
                        "verdict_grade": gr,
                        "verdict_zh": (
                            "估值透支"
                            if gr == "OVERVALUED"
                            else STRAIN_LABEL_ZH
                            if gr == STRAIN_VERDICT_GRADE
                            else ("具备安全边际" if gr in ("DEEPLY_UNDERVALUED", "FAIR_TO_UNDERVALUED", "UNDERVALUED") else "估值合理")
                        ),
                        "valuation_verdict": c_data.get("valuation_verdict"),
                    }
                    wacc_pct_val = v_data.get("capital_cost_wacc", {}).get("wacc_pct")
                    gm_pct_val = v_data.get("profitability_ratios", {}).get("gross_margin_pct")
                    card["fundamentals"] = {
                        "free_cash_flow_formatted": facts.get("free_cash_flow_formatted"),
                        "net_cash_status": facts.get("net_cash_status"),
                        "wacc_pct": f"{wacc_pct_val:.2f}%" if wacc_pct_val is not None else "—",
                        "gross_margin": f"{gm_pct_val:.1f}%" if gm_pct_val is not None else "—",
                    }
                # 估值没算出来时不展示基本面（此前回退到档案原始数，并写“已审计底账”“已核验”）
            except Exception:
                pass

            cards.append(card)

        with self._lock:
            self._cached_core_cards = cards
            self._cached_core_cards_asof = as_of_iso
            self._cached_core_cards_time = now
        return cards

    def get_market_statistics(self) -> Dict[str, Any]:
        """全市场每日股票量化统计全景数据 (基于本地真实报价与日线收盘归档动态聚合，杜绝静态虚假字典)."""
        quotes_map, _ = self._read_latest_raw_quotes()
        ohlcv_index = self._load_ohlcv_archive_index()

        us_returns: List[float] = []
        jp_returns: List[float] = []
        all_returns: List[float] = []
        seen_tickers: set[str] = set()

        # 只统计股票与基金；用日线归档里多数股票停在的那一天当“今天”，更早停更的不算
        mkt_of = QuoteFreshnessGateway.market_of_ticker
        last_bar_dates = {
            tk: (bars[-1].get("date") or "")[:10]
            for tk, (tier, bars) in ohlcv_index.items()
            if tier == "daily_archive" and bars and is_breadth_equity(tk)
        }
        session_ref = latest_session_dates(last_bar_dates, mkt_of)

        def _current(tk: str) -> bool:
            clean = tk.removesuffix(".T")
            day = last_bar_dates.get(tk) or last_bar_dates.get(clean)
            return is_current_bar(clean, day, session_ref, mkt_of)

        for tk, q in quotes_map.items():
            if not q.get("is_valid") or not is_breadth_equity(tk):
                continue
            p = q.get("price")
            prev_c = q.get("previous_close")
            chg_pct = q.get("change_percent")
            if isinstance(chg_pct, (int, float)) and math.isfinite(chg_pct):
                ret = round(float(chg_pct), 2)
            elif p and prev_c and prev_c > 0:
                ret = round(((p - prev_c) / prev_c) * 100.0, 2)
            else:
                entry = ohlcv_index.get(tk) or ohlcv_index.get(tk.removesuffix(".T"))
                if entry and len(entry[1]) >= 2 and entry[1][-2]["close"] > 0 and _current(tk):
                    ret = round(((entry[1][-1]["close"] - entry[1][-2]["close"]) / entry[1][-2]["close"]) * 100.0, 2)
                else:
                    continue

            seen_tickers.add(tk)
            m = q.get("market") or QuoteFreshnessGateway.market_of_ticker(tk)
            if m == "US":
                us_returns.append(ret)
            else:
                jp_returns.append(ret)
            all_returns.append(ret)

        # 对日线已归档但暂无当日逐笔快照的活跃个股，直接使用最新日线近两日涨跌幅纳入大盘真实广度
        for tk, (tier, bars) in ohlcv_index.items():
            if tk in seen_tickers or tier != "daily_archive" or len(bars) < 2:
                continue
            if tk.endswith(".T") or not is_breadth_equity(tk) or not _current(tk):
                continue
            c_prev, c_last = bars[-2]["close"], bars[-1]["close"]
            if c_prev <= 0 or not (0.4 <= (c_last / c_prev) <= 2.5):
                continue
            ret = round(((c_last - c_prev) / c_prev) * 100.0, 2)
            is_jp = QuoteFreshnessGateway.market_of_ticker(tk) == "JP"
            if is_jp:
                jp_returns.append(ret)
            else:
                us_returns.append(ret)
            all_returns.append(ret)

        def _calc_breadth(rets: List[float], base_total: int = 10450) -> Dict[str, Any]:
            if not rets:
                return {
                    # 没有样本：统计家数为 0，全市场家数另放 universe_total，不把它写成“统计了 N 家”
                    "advancers": 0, "decliners": 0, "unchanged": 0, "total": 0, "universe_total": base_total,
                    # 没有样本就如实标“暂无样本”，不再默认成“涨跌各半、多空均衡”
                    "ad_ratio": None, "advancers_pct": 0.0, "decliners_pct": 0.0,
                    "regime": "暂无样本 · 等待行情", "median_return_pct": "暂无",
                }
            adv = sum(1 for r in rets if r > 0.01)
            dec = sum(1 for r in rets if r < -0.01)
            unc = len(rets) - adv - dec
            tot = len(rets)
            ad_r = round(adv / max(1, dec), 2)
            adv_p = round((adv / tot) * 100.0, 1)
            dec_p = round((dec / tot) * 100.0, 1)
            med = sorted(rets)[len(rets) // 2]
            med_str = f"+{med:.2f}%" if med >= 0 else f"{med:.2f}%"
            # 涨跌家数比的分档与大盘综合研判同一组分界（config/market_regime_rules.json 的 us_ad）
            regime = str(reading_band(load_regime_rules(), "us_ad", ad_r)["label"])
            return {
                "advancers": adv,
                "decliners": dec,
                "unchanged": unc,
                "total": tot,
                "ad_ratio": ad_r,
                "advancers_pct": adv_p,
                "decliners_pct": dec_p,
                "regime": regime,
                "median_return_pct": med_str,
            }

        uc = universe_counts(self.data_dir)
        us_breadth = _calc_breadth(us_returns, uc["us_tickers"])
        jp_breadth = _calc_breadth(jp_returns, uc["jp_companies"])

        # 动态收益直方图 (Histogram)
        tot_rets = len(all_returns) or 1
        histogram = [
            {"range": "> +5%", "count": sum(1 for r in all_returns if r > 5.0), "pct": round(sum(1 for r in all_returns if r > 5.0) / tot_rets * 100.0, 1), "tone": "up"},
            {"range": "+3% ~ +5%", "count": sum(1 for r in all_returns if 3.0 < r <= 5.0), "pct": round(sum(1 for r in all_returns if 3.0 < r <= 5.0) / tot_rets * 100.0, 1), "tone": "up"},
            {"range": "+1% ~ +3%", "count": sum(1 for r in all_returns if 1.0 < r <= 3.0), "pct": round(sum(1 for r in all_returns if 1.0 < r <= 3.0) / tot_rets * 100.0, 1), "tone": "up"},
            {"range": "0% ~ +1%", "count": sum(1 for r in all_returns if 0.0 <= r <= 1.0), "pct": round(sum(1 for r in all_returns if 0.0 <= r <= 1.0) / tot_rets * 100.0, 1), "tone": "up"},
            {"range": "-1% ~ 0%", "count": sum(1 for r in all_returns if -1.0 <= r < 0.0), "pct": round(sum(1 for r in all_returns if -1.0 <= r < 0.0) / tot_rets * 100.0, 1), "tone": "down"},
            {"range": "-3% ~ -1%", "count": sum(1 for r in all_returns if -3.0 <= r < -1.0), "pct": round(sum(1 for r in all_returns if -3.0 <= r < -1.0) / tot_rets * 100.0, 1), "tone": "down"},
            {"range": "< -3%", "count": sum(1 for r in all_returns if r < -3.0), "pct": round(sum(1 for r in all_returns if r < -3.0) / tot_rets * 100.0, 1), "tone": "down"},
        ]

        distribution_shape = _return_distribution_shape(all_returns)

        # 基于真实日线闭合柱线 (daily_archive) 计算客观均线渗透率与 52 周新高/新低家数（优先读 SQLite 预计算均线标志）
        summary_flags = getattr(self, "_ohlcv_summary_flags", None) or {}
        ma_eligible = {20: 0, 50: 0, 150: 0, 200: 0}
        ma_above = {20: 0, 50: 0, 150: 0, 200: 0}
        new_highs_52w = 0
        new_lows_52w = 0
        for tk, (tier, bars) in ohlcv_index.items():
            if tier != "daily_archive" or tk.endswith(".T") or not is_breadth_equity(tk) or not _current(tk):
                continue
            s_flag = summary_flags.get(tk)
            if s_flag and isinstance(s_flag.get("ma_flags"), dict):
                flags = s_flag["ma_flags"]
                for win in (20, 50, 150, 200):
                    w_str = str(win)
                    if w_str in flags:
                        ma_eligible[win] += 1
                        if flags[w_str]:
                            ma_above[win] += 1
                if s_flag.get("is_hi52"):
                    new_highs_52w += 1
                elif s_flag.get("is_lo52"):
                    new_lows_52w += 1
                continue

            closes = [b["close"] for b in bars if b.get("close") and b["close"] > 0]
            if len(closes) < 20:
                continue
            last_c = closes[-1]
            for win in (20, 50, 150, 200):
                if len(closes) >= win:
                    ma_eligible[win] += 1
                    if last_c > (sum(closes[-win:]) / win):
                        ma_above[win] += 1
            if len(closes) >= 200:
                w250 = closes[-250:]
                hi52, lo52 = max(w250), min(w250)
                if last_c >= hi52 * 0.99:
                    new_highs_52w += 1
                elif last_c <= lo52 * 1.01:
                    new_lows_52w += 1

        # 均线站上率与解读按 config/market_breadth_params.json 落档；样本不足时不给读数（不再拿当日上涨家数占比顶替）
        breadth_params = load_breadth_params()
        ma_tiers = ma_tier_readings(ma_above, ma_eligible, breadth_params)
        ma20_pct, ma50_pct, ma150_pct, ma200_pct = (t["pct"] for t in ma_tiers)

        new_highs = new_highs_52w
        new_lows = new_lows_52w
        net_exp = new_highs - new_lows

        # 重点标的分组：成员名单在 config/dashboard_watch_groups.json，这里只算各组当日表现
        sectors_list = []
        for group in load_watch_groups():
            s_id, s_name, constituents = group["id"], group["name"], group["members"]
            moves: List[Tuple[str, float]] = []  # 有行情的成员与当日涨跌幅
            s_vols: List[float] = []
            for t in constituents:
                clean_t = t.removesuffix(".T")
                s_flag = summary_flags.get(t) or summary_flags.get(clean_t) or {}
                vr = s_flag.get("vol_ratio")
                if isinstance(vr, (int, float)) and math.isfinite(vr) and vr > 0:
                    s_vols.append(float(vr))

                q = quotes_map.get(t)
                r_val: Optional[float] = None
                if q and q.get("is_valid") and q.get("price"):
                    if isinstance(q.get("change_percent"), (int, float)) and math.isfinite(q["change_percent"]):
                        r_val = round(float(q["change_percent"]), 2)
                    elif q.get("previous_close") and q["previous_close"] > 0:
                        r_val = round(((q["price"] - q["previous_close"]) / q["previous_close"]) * 100.0, 2)
                if r_val is None:
                    ent = ohlcv_index.get(t) or ohlcv_index.get(clean_t)
                    if ent and len(ent[1]) >= 2 and ent[1][-2]["close"] > 0:
                        r_val = round(((ent[1][-1]["close"] - ent[1][-2]["close"]) / ent[1][-2]["close"]) * 100.0, 2)
                if r_val is not None:
                    moves.append((t, r_val))

            # 组内没有任何成员有行情时不给读数（不再写成涨跌 0%、上涨占一半）
            moves.sort(key=lambda m: m[1], reverse=True)
            s_rets = [r for _, r in moves]
            leaders = [t for t, _ in moves[:3]]
            mean_ret: Optional[float] = None
            adv_p: Optional[float] = None
            if s_rets:
                mean_ret = round(sum(s_rets) / len(s_rets), 2)
                if abs(mean_ret) < 1e-9:
                    mean_ret = 0.0
                adv_p = round(sum(1 for r in s_rets if r > 0) / len(s_rets) * 100.0, 1)

            sec_vol_ratio = round(sum(s_vols) / len(s_vols), 2) if s_vols else None
            sectors_list.append({
                "id": s_id,
                "name_zh": s_name,
                "return_pct": mean_ret,
                "return_formatted": (
                    "暂无行情" if mean_ret is None else (f"+{mean_ret:.2f}%" if mean_ret >= 0 else f"{mean_ret:.2f}%")
                ),
                "volume_ratio": sec_vol_ratio,
                "advancers_pct": adv_p,
                "top_driver": ", ".join(leaders),
                "top_driver_tickers": leaders,
                "is_up": None if mean_ret is None else mean_ret >= 0,
                "sample_count": len(s_rets),
                "member_count": len(constituents),
            })

        # 有行情的组按当日平均涨跌幅从高到低排，没有行情的组排在最后
        sectors_list.sort(key=lambda x: (x["return_pct"] is None, -(x["return_pct"] or 0.0)))
        for idx, sec in enumerate(sectors_list):
            sec["strength_rank"] = idx + 1

        # 动态 SEPA 选股漏斗 (优先由真实初筛结果与全市场日线归档驱动，零硬编码假数字)
        qualified_meta = _safe_read_json(self.data_dir / "screening" / "qualified_candidates.json", {})
        pivots = qualified_meta.get("pivot_ready_candidates") or []
        watchlists = qualified_meta.get("watchlist_candidates") or []
        archived_equity_total = len({
            tk[:-2] if tk.endswith(".T") else tk
            for tk, (tier, _) in ohlcv_index.items()
            if tier == "daily_archive" and not tk.startswith("^") and tk not in ("DGS10", "EFFR", "USDJPY")
        })
        all_items = getattr(self, "_universe_cache", None) or []
        scanned_meta = int(qualified_meta.get("scanned_universe_count") or 0)
        # 漏斗各层只取同一次筛选的结果（筛选结果里的 funnel），不再拿全市场均线统计、名单长度拼凑
        funnel_meta = qualified_meta.get("funnel") if isinstance(qualified_meta.get("funnel"), dict) else None
        from financial_core.engines.market_adaptive_params import SepaAdaptiveParams
        rs_threshold = float((funnel_meta or {}).get("rs_threshold") or SepaAdaptiveParams().num_min_rs_rank)
        qualified_rows = watchlists + pivots
        if funnel_meta:
            tot_screened = int(funnel_meta.get("scanned") or 0)
            stage1_count: Optional[int] = int(funnel_meta.get("above_ma200") or 0)
            stage2_count = int(funnel_meta.get("trend_template") or 0)
            stage3_count = int(funnel_meta.get("rs_pass") or 0)
            stage4_count = int(funnel_meta.get("pivot_ready") or 0)
        else:
            # 旧版筛选结果没有分层计数：能从名单算的照算，站上 200 日线这一层没有同批数据就不给数
            tot_screened = scanned_meta or (len(all_items) if all_items else archived_equity_total)
            stage1_count = None
            stage2_count = len(qualified_rows)
            stage3_count = sum(1 for row in qualified_rows if (row.get("rs_rank") or 0) >= rs_threshold)
            stage4_count = sum(1 for row in pivots if (row.get("rs_rank") or 0) >= rs_threshold)

        top_candidates = []
        ordered_pivots = [c for c in pivots if c.get("asset_category", "Growth_Equity") == "Growth_Equity"] + [
            c for c in pivots if c.get("asset_category", "Growth_Equity") != "Growth_Equity"
        ]
        for cand in ordered_pivots:
            if len(top_candidates) >= 4:
                break
            tk = str(cand.get("ticker") or "").strip().upper()
            if not tk:
                continue
            mkt = str(cand.get("market") or QuoteFreshnessGateway.market_of_ticker(tk)).upper()
            q = quotes_map.get(tk)
            lp = cand.get("latest_price")
            ent = ohlcv_index.get(tk) or ohlcv_index.get(tk.removesuffix(".T"))
            # 防止旧版离线筛选价与真实日线 OHLCV 出现量纲/拆股偏差导致首页展示错价
            if ent and ent[1] and isinstance(lp, (int, float)) and lp > 0 and ent[1][-1]["close"] > 0:
                arch_c = float(ent[1][-1]["close"])
                if not (0.55 <= (float(lp) / arch_c) <= 1.85):
                    continue
            p_val = q.get("price") if (q and q.get("is_valid") and q.get("price")) else lp
            p_num = float(p_val) if isinstance(p_val, (int, float)) and math.isfinite(p_val) and p_val > 0 else None
            p_str = (q.get("formatted_price") if (q and q.get("is_valid") and q.get("formatted_price")) else None) or (
                f"¥{int(round(p_num)):,}" if (p_num is not None and mkt == "JP") else (f"${p_num:,.2f}" if p_num is not None else "—")
            )
            c_ret: Optional[float] = None
            if q and isinstance(q.get("change_percent"), (int, float)) and math.isfinite(q["change_percent"]):
                c_ret = round(float(q["change_percent"]), 2)
            elif p_num is not None and q and q.get("previous_close") and q["previous_close"] > 0:
                c_ret = round(((p_num - q["previous_close"]) / q["previous_close"]) * 100.0, 2)
            elif ent and len(ent[1]) >= 2 and ent[1][-2]["close"] > 0:
                c_ret = round(((ent[1][-1]["close"] - ent[1][-2]["close"]) / ent[1][-2]["close"]) * 100.0, 2)

            piv_num = cand.get("pivot_price")
            piv_str = (
                f"¥{int(round(float(piv_num))):,}" if (isinstance(piv_num, (int, float)) and piv_num > 0 and mkt == "JP")
                else f"${float(piv_num):,.2f}" if (isinstance(piv_num, (int, float)) and piv_num > 0)
                else "—"
            )
            vcp_raw = str(cand.get("vcp_code") or "")
            m_t = re.search(r"(\d+)\s*T\b", vcp_raw)
            vcp_stages = int(cand.get("contractions_count") or 0) or (int(m_t.group(1)) if m_t else 0)
            dry_pct = round(float(cand.get("dryup_ratio") or 0.0) * 100.0, 1)
            pull_pct = round(float(cand.get("pullback_from_52w_high_pct") or 0.0), 1)
            top_candidates.append({
                "ticker": tk,
                "name_zh": display_name(tk),
                "price": p_str,
                "chg_pct": ("—" if c_ret is None else (f"+{c_ret:.2f}%" if c_ret >= 0 else f"{c_ret:.2f}%")),
                "vcp_contraction_stages": vcp_stages,
                "pivot_price": piv_str,
                "catalyst_driver": f"{f'波动收窄 {vcp_stages} 次' if vcp_stages else '波动收窄'} · 距一年高点 -{pull_pct:.1f}% · 成交量缩至均量的 {dry_pct:.0f}%",
            })

        # 动态情绪四联卡 (仅使用真实可观测数据：真实 OHLCV 量能倍率；未接入源如实披露)
        vix_raw = (quotes_map.get("^VIX") or {}).get("price")
        if vix_raw is None:
            vix_ent = ohlcv_index.get("^VIX")
            vix_raw = vix_ent[1][-1]["close"] if (vix_ent and vix_ent[1]) else None
        vix_val = float(vix_raw) if isinstance(vix_raw, (int, float)) and math.isfinite(vix_raw) and vix_raw > 0 else None
        # 恐慌贪婪指数没有免费、免配置的可靠来源；不用恐慌指数 (VIX) 换算冒充（与日报同一口径：暂无可靠来源）
        fg_score = None
        fg_gauge = "暂无可靠来源"
        fg_status = "PENDING_SOURCE"
        fg_color = "text-slate-500"

        # 真实全 OHLCV 日线成交量倍率均值（相对前 50 日均量）
        seen_vol_syms: set[str] = set()
        real_vol_ratios: List[float] = []
        for sym_k, sf in summary_flags.items():
            clean_s = sym_k[:-2] if sym_k.endswith(".T") else sym_k
            if clean_s in seen_vol_syms or not is_breadth_equity(clean_s) or not _current(clean_s):
                continue
            vr = sf.get("vol_ratio")
            if isinstance(vr, (int, float)) and math.isfinite(vr) and vr > 0:
                seen_vol_syms.add(clean_s)
                real_vol_ratios.append(float(vr))

        vol_exp_ratio = round(sum(real_vol_ratios) / len(real_vol_ratios), 2) if len(real_vol_ratios) >= 5 else None
        if vol_exp_ratio is None:
            vol_verdict = "待补齐日线成交量"
            vol_status = "PENDING_VOLUME"
        elif vol_exp_ratio >= 1.15:
            vol_verdict = "温和放量（按已归档日线计算）"
            vol_status = "EXPANSION_HEALTHY"
        elif vol_exp_ratio <= 0.85:
            vol_verdict = "缩量整理（按已归档日线计算）"
            vol_status = "CONTRACTION_BASE"
        else:
            vol_verdict = "量能平稳（按已归档日线计算）"
            vol_status = "BALANCED_VOLUME"

        macro = load_macro_snapshot(self.root / ARCHIVE_DB_REL)
        raw_pcr = macro["pcr_total"].value if "pcr_total" in macro else None
        pcr_val = raw_pcr if raw_pcr is not None and 0.1 <= raw_pcr <= 5.0 else None
        if pcr_val is not None:
            pcr_eq = macro["pcr_equity"].value if "pcr_equity" in macro else None
            pcr_idx = macro["pcr_index"].value if "pcr_index" in macro else None
            pcr_dt = macro["pcr_total"].observation_date
            pcr_status = "CBOE_OFFICIAL_DAILY"
            pcr_signal = (
                "看跌对冲需求升温 (偏谨慎)"
                if pcr_val >= 1.0
                else ("看涨期权主导交易 (偏积极)" if pcr_val < 0.70 else "多空对冲均衡运行")
            )
            pcr_status_zh = "交易所每日公布"
            eq_txt = f"个股 {float(pcr_eq):.2f}" if isinstance(pcr_eq, (int, float)) else ""
            idx_txt = f"指数 {float(pcr_idx):.2f}" if isinstance(pcr_idx, (int, float)) else ""
            sep_txt = " / ".join(x for x in (eq_txt, idx_txt) if x)
            pcr_sub = f"{sep_txt} ({pcr_dt})" if sep_txt else f"交易日 {pcr_dt}"
            pcr_color = "text-amber-500" if pcr_val >= 1.0 else ("text-emerald-500" if pcr_val < 0.70 else "text-[#3987e5]")
            pcr_detail = (
                f"取自芝加哥期权交易所每日公布的期权成交统计（交易日 {pcr_dt}，全市场 {pcr_val:.2f}"
                + (f"，{sep_txt}" if sep_txt else "")
                + "），不用恐慌指数推算的近似值。"
            )
        else:
            pcr_status = "PENDING_SOURCE"
            pcr_signal = "未接入期权数据"
            pcr_status_zh = "待接入源"
            pcr_sub = "未接入期权数据"
            pcr_color = "text-slate-500"
            pcr_detail = "需要交易所的期权看跌/看涨成交汇总数据，系统未接入，不用近似值代替。"
        inflow_str = "—"

        return {
            "advance_decline": {"us": us_breadth, "jp": jp_breadth, "histogram": histogram,
                                "distribution_shape": distribution_shape},
            "ma_penetration": {
                "above_20d_pct": ma20_pct,
                "above_50d_pct": ma50_pct,
                "above_150d_pct": ma150_pct,
                "above_200d_pct": ma200_pct,
                "tiers": ma_tiers,
                "high_low": high_low_reading(new_highs, new_lows, ma_eligible[200], breadth_params),
            },
            "sectors": sectors_list,
            "sepa_funnel": {
                # 没有筛选结果文件时各阶段的 0 不代表“筛过、没有”，页面据此显示“还没有筛选结果”
                "screened": bool(qualified_meta),
                "screened_at": qualified_meta.get("updated_at"),
                "total_screened": tot_screened,
                "stage_1_base_building": stage1_count,
                "stage_2_trend_aligned": stage2_count,
                "stage_3_near_high": stage3_count,
                "stage_4_vcp_candidates": stage4_count,
                "rs_threshold": rs_threshold,
                "top_candidates": top_candidates,
            },
            "capital_and_sentiment": {
                "vix": vix_val,
                "fear_greed_score": fg_score,
                "fear_greed_gauge": fg_gauge,
                "fear_greed_status": fg_status,
                "put_call_ratio": pcr_val,
                "put_call_signal": pcr_signal,
                "put_call_status": pcr_status,
                "institutional_net_inflow_str": inflow_str,
                "institutional_status": "PENDING_SOURCE",
                "volume_expansion_ratio": vol_exp_ratio,
                "volume_verdict": vol_verdict,
                "volume_status": vol_status,
                "volume_sample_count": len(real_vol_ratios),
                "cards": [
                    {
                        "id": "fg",
                        "title": "恐慌贪婪指数",
                        "value": "—",
                        "status": fg_status,
                        "status_zh": fg_gauge,
                        "sub": fg_gauge,
                        "val_color": fg_color,
                        "detail": (
                            "恐慌贪婪指数没有免费、免配置的官方来源，系统未接入，不用恐慌指数换算替代。"
                            + (f"标普恐慌指数现值 {vix_val:.2f}。" if vix_val is not None else "")
                        ),
                    },
                    {
                        "id": "pcr",
                        "title": "期权看跌/看涨比",
                        "value": f"{pcr_val:.2f}" if pcr_val is not None else "—",
                        "status": pcr_status,
                        "status_zh": pcr_status_zh,
                        "sub": pcr_sub,
                        "val_color": pcr_color,
                        "detail": pcr_detail,
                    },
                    {
                        "id": "inflow",
                        "title": "主力机构资金净流入",
                        "value": "—",
                        "status": "PENDING_SOURCE",
                        "status_zh": "待接入源",
                        "sub": "未接入席位资金数据",
                        "val_color": "text-slate-500",
                        "detail": "机构大单与场外资金的净流向需要逐笔成交的席位数据，系统未接入，不用近似值代替。",
                    },
                    {
                        "id": "volume",
                        "title": "全盘真实量能倍率",
                        "value": f"{vol_exp_ratio:.2f}x" if vol_exp_ratio is not None else "—",
                        "status": vol_status,
                        "status_zh": "已归档日线" if vol_exp_ratio is not None else "待归档",
                        "sub": vol_verdict,
                        "val_color": "text-[var(--text-primary)]" if vol_exp_ratio is not None else "text-slate-500",
                        "detail": (
                            f"用已归档日线的 {len(real_vol_ratios)} 只股票计算：最新成交量与前 50 个交易日平均成交量之比的平均值。"
                            if vol_exp_ratio is not None else "本地完整日线成交量归档样本不足 5 只，暂不推算全盘量能倍率。"
                        ),
                    },
                ],
            },
        }
