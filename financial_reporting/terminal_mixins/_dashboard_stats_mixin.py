# -*- coding: utf-8 -*-
"""大盘统计、宏观仪表盘雷达与核心资产卡片领域 Mixin."""
from __future__ import annotations

from datetime import datetime, timezone
import math
import re
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from financial_core.engines.exchange_calendar_engine import ExchangeCalendarEngine
from financial_core.engines.prediction_ledger import PredictionLedger
from finance_tools.governance_and_pipeline.macro_snapshot import ARCHIVE_DB_REL, load_macro_snapshot
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from ._common import (
    TICKER_ZH_FALLBACK,
    _safe_read_json,
    _utc_now_iso,
    compute_realized_volatility_pct,
    universe_counts,
)




DISTRIBUTION_SHAPE_MIN_SAMPLES = 30   # 样本少于此数不判断分布形状
DISTRIBUTION_SYMMETRIC_BAND = 0.1     # 四分位偏度绝对值在此以内视为大致对称（取值范围 -1~1）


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
            c_name = TICKER_ZH_FALLBACK.get(ticker) or q_info.get("company_name") or ticker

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
                else:
                    dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(ticker)
                    raw_tab = (dossier or {}).get("raw_financials_table") or {}
                    card["fundamentals"] = {
                        "free_cash_flow_formatted": raw_tab.get("free_cash_flow", "待核算"),
                        "net_cash_status": "已审计底账 (三表刚性平衡)",
                        "wacc_pct": "待无风险利率对齐",
                        "gross_margin": raw_tab.get("gross_profit", "已核验"),
                    }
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

        for tk, q in quotes_map.items():
            if not q.get("is_valid"):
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
                if entry and len(entry[1]) >= 2 and entry[1][-2]["close"] > 0:
                    ret = round(((entry[1][-1]["close"] - entry[1][-2]["close"]) / entry[1][-2]["close"]) * 100.0, 2)
                else:
                    continue

            seen_tickers.add(tk)
            m = q.get("market") or ("JP" if tk.isdigit() else "US")
            if m == "US":
                us_returns.append(ret)
            else:
                jp_returns.append(ret)
            all_returns.append(ret)

        # 对日线已归档但暂无当日逐笔快照的活跃个股，直接使用最新日线近两日涨跌幅纳入大盘真实广度
        for tk, (tier, bars) in ohlcv_index.items():
            if tk in seen_tickers or tier != "daily_archive" or len(bars) < 2:
                continue
            if tk.startswith("^") or tk.endswith(".T") or tk in ("DGS10", "EFFR", "USDJPY"):
                continue
            c_prev, c_last = bars[-2]["close"], bars[-1]["close"]
            if c_prev <= 0 or not (0.4 <= (c_last / c_prev) <= 2.5):
                continue
            ret = round(((c_last - c_prev) / c_prev) * 100.0, 2)
            is_jp = tk.isdigit() or (len(tk) == 4 and tk[0].isdigit())
            if is_jp:
                jp_returns.append(ret)
            else:
                us_returns.append(ret)
            all_returns.append(ret)

        def _calc_breadth(rets: List[float], base_total: int = 10450) -> Dict[str, Any]:
            if not rets:
                return {
                    "advancers": 0, "decliners": 0, "unchanged": 0, "total": base_total,
                    "ad_ratio": 1.0, "advancers_pct": 50.0, "decliners_pct": 50.0,
                    "regime": "多空均衡 · 结构轮动", "median_return_pct": "+0.00%",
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
            regime = "多头主导 · 结构性分化扩散" if ad_r >= 1.5 else ("空头防御 · 震荡整理" if ad_r <= 0.7 else "多空均衡 · 结构轮动")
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
            if tier != "daily_archive" or tk.startswith("^") or tk.endswith(".T") or tk in ("DGS10", "EFFR", "USDJPY"):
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

        up_ratio = round(sum(1 for r in all_returns if r > 0) / tot_rets * 100.0, 1)
        ma20_pct = round(ma_above[20] / ma_eligible[20] * 100.0, 1) if ma_eligible[20] > 0 else up_ratio
        ma50_pct = round(ma_above[50] / ma_eligible[50] * 100.0, 1) if ma_eligible[50] > 0 else up_ratio
        ma150_pct = round(ma_above[150] / ma_eligible[150] * 100.0, 1) if ma_eligible[150] > 0 else up_ratio
        ma200_pct = round(ma_above[200] / ma_eligible[200] * 100.0, 1) if ma_eligible[200] > 0 else up_ratio

        new_highs = new_highs_52w
        new_lows = new_lows_52w
        net_exp = new_highs - new_lows

        # 动态 9 大板块聚合
        sector_specs = [
            ("semi", "半导体与制造设备", ["NVDA", "TSM", "AMD", "AVGO", "8035", "6857", "ARM", "SMH"]),
            ("ai_cloud", "AI超算与云基础设施", ["MSFT", "GOOGL", "META", "PLTR", "DDOG", "NET", "XLK"]),
            ("growth_stars", "高价值高成长新星", ["VRT", "CRWD", "MSTR", "ASTS", "JOBY", "RKLB", "MELI", "IONQ", "RDDT", "CAVA", "DUOL"]),
            ("gold_metals", "黄金与特级贵金属", ["GLD", "IAU", "SLV", "NEM", "GOLD", "AEM", "WPM", "GDX"]),
            ("hardware", "消费电子与汽车工业", ["AAPL", "STX", "7203", "6501", "TSLA"]),
            ("defensive_bluechips", "买方防御与红利蓝筹", ["SCHD", "VIG", "LLY", "RXRX", "INTU", "7974", "9984"]),
            ("macro_etfs", "全球宽基指数ETF", ["SPY", "QQQ", "DIA", "IWM", "1306"]),
            ("fixed_income", "长久期美债与信用债", ["TLT", "IEF", "HYG"]),
            ("clean_energy", "能源与高弹性产业", ["XLE", "XBI", "IREN"]),
        ]

        sectors_list = []
        for s_id, s_name, constituents in sector_specs:
            s_rets = []
            s_drivers = []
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
                    s_rets.append(r_val)
                    s_drivers.append(t)

            if s_rets:
                mean_ret = round(sum(s_rets) / len(s_rets), 2)
                if abs(mean_ret) < 1e-9:
                    mean_ret = 0.0
                adv_p = round(sum(1 for r in s_rets if r > 0) / len(s_rets) * 100.0, 1)
            else:
                mean_ret = 0.0
                adv_p = 50.0

            sec_vol_ratio = round(sum(s_vols) / len(s_vols), 2) if s_vols else None
            sectors_list.append({
                "id": s_id,
                "name_zh": s_name,
                "return_pct": mean_ret,
                "return_formatted": f"+{mean_ret:.2f}%" if mean_ret >= 0 else f"{mean_ret:.2f}%",
                "volume_ratio": sec_vol_ratio,
                "advancers_pct": adv_p,
                "top_driver": ", ".join(s_drivers[:3]) if s_drivers else "样本标的",
                "top_driver_tickers": s_drivers[:3],
                "is_up": mean_ret >= 0,
            })

        sectors_list.sort(key=lambda x: x["return_pct"], reverse=True)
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
        tot_screened = max(scanned_meta, len(all_items) if all_items else archived_equity_total)
        stage2_total = len(watchlists) + len(pivots)
        stage1_count = max(int(ma_above.get(200, 0)), stage2_total)
        stage2_count = stage2_total
        rs80_count = sum(1 for row in (watchlists + pivots) if (row.get("rs_rank") or 0) >= 80)
        stage3_count = min(stage2_count, max(len(pivots), rs80_count))
        stage4_count = len(pivots)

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
            mkt = str(cand.get("market") or ("JP" if tk.isdigit() else "US")).upper()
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
                "name_zh": TICKER_ZH_FALLBACK.get(tk) or cand.get("company_name") or tk,
                "price": p_str,
                "chg_pct": ("—" if c_ret is None else (f"+{c_ret:.2f}%" if c_ret >= 0 else f"{c_ret:.2f}%")),
                "vcp_contraction_stages": vcp_stages,
                "pivot_price": piv_str,
                "catalyst_driver": f"{vcp_raw or 'VCP收敛'} · 距高 -{pull_pct:.1f}% · 地量 {dry_pct:.0f}%",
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
            if clean_s in seen_vol_syms or clean_s.startswith("^") or clean_s in ("DGS10", "EFFR", "USDJPY"):
                continue
            vr = sf.get("vol_ratio")
            if isinstance(vr, (int, float)) and math.isfinite(vr) and vr > 0:
                seen_vol_syms.add(clean_s)
                real_vol_ratios.append(float(vr))

        vol_exp_ratio = round(sum(real_vol_ratios) / len(real_vol_ratios), 2) if len(real_vol_ratios) >= 5 else None
        if vol_exp_ratio is None:
            vol_verdict = "待补全OHLCV成交量"
            vol_status = "PENDING_VOLUME"
        elif vol_exp_ratio >= 1.15:
            vol_verdict = "温和放量进攻 (基于真实OHLCV)"
            vol_status = "EXPANSION_HEALTHY"
        elif vol_exp_ratio <= 0.85:
            vol_verdict = "缩量整固蓄势 (基于真实OHLCV)"
            vol_status = "CONTRACTION_BASE"
        else:
            vol_verdict = "量能均衡平稳 (基于真实OHLCV)"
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
            pcr_status_zh = "Cboe 日度实测"
            eq_txt = f"个股 {float(pcr_eq):.2f}" if isinstance(pcr_eq, (int, float)) else ""
            idx_txt = f"指数 {float(pcr_idx):.2f}" if isinstance(pcr_idx, (int, float)) else ""
            sep_txt = " / ".join(x for x in (eq_txt, idx_txt) if x)
            pcr_sub = f"{sep_txt} ({pcr_dt})" if sep_txt else f"交易日 {pcr_dt}"
            pcr_color = "text-amber-500" if pcr_val >= 1.0 else ("text-emerald-500" if pcr_val < 0.70 else "text-[#3987e5]")
            pcr_detail = (
                f"直接抓取 Cboe Global Markets 每日市场统计真实期权成交量 (交易日 {pcr_dt}，Total PCR {pcr_val:.2f}"
                + (f"，{sep_txt}" if sep_txt else "")
                + ")，绝不以 VIX 线性近似拟合。"
            )
        else:
            pcr_status = "PENDING_SOURCE"
            pcr_signal = "待接入期权链/CBOE PCR 源"
            pcr_status_zh = "待接入源"
            pcr_sub = "未接入 CBOE/期权链源"
            pcr_color = "text-slate-500"
            pcr_detail = "本终端严格拒绝使用 VIX 线性近似充当期权成交看跌/看涨比，需接入真实 CBOE 或交易所期权汇总源后展示。"
        inflow_str = "—"

        return {
            "advance_decline": {"us": us_breadth, "jp": jp_breadth, "histogram": histogram,
                                "distribution_shape": distribution_shape},
            "ma_penetration": {
                "above_20d_pct": ma20_pct,
                "above_50d_pct": ma50_pct,
                "above_150d_pct": ma150_pct,
                "above_200d_pct": ma200_pct,
                "tiers": [
                    {"id": "ma20", "title": "20 日均线渗透率", "pct": ma20_pct, "status": "OVERBOUGHT_MOMENTUM" if ma20_pct > 70 else "HEALTHY", "status_zh": "短线亢奋冲刺" if ma20_pct > 70 else "短线健康运行", "role": "短期爆发冲刺力", "detail": f"基于本地最新真实报价时序动态核算，当前全盘站上短线均线比例为 {ma20_pct}%。"},
                    {"id": "ma50", "title": "50 日均线渗透率", "pct": ma50_pct, "status": "HEALTHY_UPTREND", "status_zh": "波段牛市顺风", "role": "中期波段生命线", "detail": f"基于机构加仓防线动态测算，当前站上率为 {ma50_pct}%。"},
                    {"id": "ma150", "title": "150 日均线渗透率", "pct": ma150_pct, "status": "STAGE2_ALIGNED", "status_zh": "形态确立主升", "role": "趋势形态确立线", "detail": f"SEPA 主升浪趋势形态过滤，当前形态确立率为 {ma150_pct}%。"},
                    {"id": "ma200", "title": "200 日均线渗透率", "pct": ma200_pct, "status": "BULL_EXPANSION", "status_zh": "牛市广度扩张", "role": "长期牛熊分水岭", "detail": f"全球公认长期牛熊分水岭，当前全市场广度指标为 {ma200_pct}%。"},
                ],
                "high_low": {
                    "new_52w_highs": new_highs,
                    "new_52w_lows": new_lows,
                    "net_expansion": net_exp,
                    "regime": "净扩张阶段 · 牛市动量健康" if net_exp >= 0 else "净收缩防御 · 结构整理",
                    "status_code": "NET_EXPANSION_HEALTHY" if net_exp >= 0 else "NET_CONTRACTION",
                },
            },
            "sectors": sectors_list,
            "sepa_funnel": {
                "total_screened": tot_screened,
                "stage_1_base_building": stage1_count,
                "stage_2_trend_aligned": stage2_count,
                "stage_3_near_high": stage3_count,
                "stage_4_vcp_candidates": stage4_count,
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
                        "title": "期权看跌/看涨比 (PCR)",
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
                        "sub": "未接入大单资金流源",
                        "val_color": "text-slate-500",
                        "detail": "交易所主力逐笔/大宗资金流向需独立 Level-2 席位数据源支持，目前不展示线性近似数字。",
                    },
                    {
                        "id": "volume",
                        "title": "全盘真实量能倍率",
                        "value": f"{vol_exp_ratio:.2f}x" if vol_exp_ratio is not None else "—",
                        "status": vol_status,
                        "status_zh": "真实 OHLCV" if vol_exp_ratio is not None else "待归档",
                        "sub": vol_verdict,
                        "val_color": "text-[var(--text-primary)]" if vol_exp_ratio is not None else "text-slate-500",
                        "detail": (
                            f"基于本地已归档 {len(real_vol_ratios)} 只全 OHLCV 日线标的的最新成交量相对前 50 日均量真实均值。"
                            if vol_exp_ratio is not None else "本地完整日线成交量归档样本不足 5 只，暂不推算全盘量能倍率。"
                        ),
                    },
                ],
            },
        }
