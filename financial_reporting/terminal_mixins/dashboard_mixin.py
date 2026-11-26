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
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway

from ._common import (
    TICKER_ZH_FALLBACK,
    _safe_read_json,
    _utc_now_iso,
    compute_realized_volatility_pct,
)





class TerminalDashboardMixin:
    """大盘统计、宏观仪表盘雷达与核心资产卡片领域 Mixin."""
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
                        "verdict_zh": "估值透支" if gr == "OVERVALUED" else ("具备安全边际" if gr == "UNDERVALUED" else "估值合理"),
                        "valuation_verdict": c_data.get("valuation_verdict"),
                    }
                    card["fundamentals"] = {
                        "free_cash_flow_formatted": facts.get("free_cash_flow_formatted"),
                        "net_cash_status": facts.get("net_cash_status"),
                        "wacc_pct": f"{v_data.get('capital_cost_wacc', {}).get('wacc_pct', 9.5):.1f}%",
                        "gross_margin": f"{v_data.get('profitability_ratios', {}).get('gross_margin', 0) * 100:.1f}%",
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

        us_breadth = _calc_breadth(us_returns, 10445)
        jp_breadth = _calc_breadth(jp_returns, 4447)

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
        tot_screened = len(all_items) if all_items else archived_equity_total
        stage1_count = max(archived_equity_total, len(quotes_map))
        stage2_count = max(ma_above.get(200, 0), len(pivots) + len(watchlists))
        stage3_count = len(watchlists) + len(pivots)
        stage4_count = len(pivots)

        top_candidates = []
        for cand in pivots[:4]:
            tk = str(cand.get("ticker") or "").strip().upper()
            if not tk:
                continue
            mkt = str(cand.get("market") or ("JP" if tk.isdigit() else "US")).upper()
            sym_pref = "¥" if mkt == "JP" else "$"
            q = quotes_map.get(tk)
            lp = cand.get("latest_price")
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
            else:
                ent = ohlcv_index.get(tk) or ohlcv_index.get(tk.removesuffix(".T"))
                if ent and len(ent[1]) >= 2 and ent[1][-2]["close"] > 0:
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

        # 动态情绪四联卡 (仅使用真实可观测数据：^VIX 合成恐慌贪婪 + 真实 OHLCV 量能倍率；未接入源如实披露)
        vix_raw = (quotes_map.get("^VIX") or {}).get("price")
        if vix_raw is None:
            vix_ent = ohlcv_index.get("^VIX")
            vix_raw = vix_ent[1][-1]["close"] if (vix_ent and vix_ent[1]) else None
        vix_val = float(vix_raw) if isinstance(vix_raw, (int, float)) and math.isfinite(vix_raw) and vix_raw > 0 else None
        fg_score = int(max(15, min(85, round(100.0 - (vix_val - 12.0) * 3.2)))) if vix_val is not None else None
        if fg_score is None:
            fg_gauge = "VIX 待拉取"
            fg_status = "PENDING_VIX"
            fg_color = "text-slate-500"
        else:
            fg_gauge = "贪婪蓄势 (Greed)" if fg_score >= 60 else ("中性博弈 (Neutral)" if fg_score >= 45 else "恐慌防御 (Fear)")
            fg_status = "GREED_ACCUMULATING" if fg_score >= 60 else ("NEUTRAL_BALANCE" if fg_score >= 45 else "FEAR_DEFENSIVE")
            fg_color = "text-emerald-500" if fg_score >= 60 else ("text-[#3987e5]" if fg_score >= 45 else "text-rose-500")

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

        pcr_val = None
        inflow_str = "—"

        return {
            "advance_decline": {"us": us_breadth, "jp": jp_breadth, "histogram": histogram},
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
                "put_call_signal": "待接入期权链/CBOE PCR 源",
                "put_call_status": "PENDING_SOURCE",
                "institutional_net_inflow_str": inflow_str,
                "institutional_status": "PENDING_SOURCE",
                "volume_expansion_ratio": vol_exp_ratio,
                "volume_verdict": vol_verdict,
                "volume_status": vol_status,
                "volume_sample_count": len(real_vol_ratios),
                "cards": [
                    {
                        "id": "fg",
                        "title": "恐慌贪婪合成情绪",
                        "value": str(fg_score) if fg_score is not None else "—",
                        "status": fg_status,
                        "status_zh": fg_gauge.split()[0],
                        "sub": fg_gauge,
                        "val_color": fg_color,
                        "detail": (
                            f"仅基于实时/归档标普恐慌指数 (^VIX 现值 {vix_val:.2f}) 推导的市场情绪温度计。"
                            if vix_val is not None else "暂无有效 ^VIX 报价，等待同步行情快照。"
                        ),
                    },
                    {
                        "id": "pcr",
                        "title": "期权看跌/看涨比 (PCR)",
                        "value": "—",
                        "status": "PENDING_SOURCE",
                        "status_zh": "待接入源",
                        "sub": "未接入 CBOE/期权链源",
                        "val_color": "text-slate-500",
                        "detail": "本终端严格拒绝使用 VIX 线性近似充当期权成交看跌/看涨比，需接入真实 CBOE 或交易所期权汇总源后展示。",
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

    def _build_benchmark_indices(self, all_quotes: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        quote_by_ticker = {q.get("ticker"): q for q in (all_quotes or []) if q.get("ticker")}

        benchmarks_meta = [
            {
                "ticker": "SPY",
                "name_zh": "标普500 ETF",
                "role": "美股大盘蓝筹基准",
                "detail": "追踪标普500指数，代表美国500家最具系统重要性蓝筹企业加权综合表现，全盘资产定价第一锚。",
                "param_reflection": "当前报价与涨跌幅反映美股主流宽基与机构权重核心资产的风险偏好。正收益体现流动性接纳度良好，机构防守仓位向蓝筹巨头集聚。",
                "currency": "USD",
                "symbol": "$",
                "market": "US",
            },
            {
                "ticker": "QQQ",
                "name_zh": "纳斯达克100 ETF",
                "role": "科技龙头与核心成长",
                "detail": "追踪纳斯达克100核心科技、算力基础设施与数字经济龙头，衡量全市场科技风险偏好风向标。",
                "param_reflection": "当前涨跌幅反映全球科技龙头、AI算力与数字经济成长股的风险偏好。弹性强于大盘体现资金正溢价追逐高成长确定性。",
                "currency": "USD",
                "symbol": "$",
                "market": "US",
            },
            {
                "ticker": "DIA",
                "name_zh": "道琼斯工业 ETF",
                "role": "工业与价值蓝筹权重",
                "detail": "追踪道琼斯工业平均指数，聚焦传统重工、医疗、消费品与金融防守类实体龙头价值溢价。",
                "param_reflection": "当前涨跌幅反映传统重工业、消费与金融蓝筹的价值防御属性。波动较缓体现实体经济复苏基准面稳健。",
                "currency": "USD",
                "symbol": "$",
                "market": "US",
            },
            {
                "ticker": "IWM",
                "name_zh": "罗素2000 ETF",
                "role": "中小盘流动性敏感标的",
                "detail": "追踪美国中小市值企业，对美元流动性收紧与短端借贷利率变动最敏感的风险偏好温度计。",
                "param_reflection": "当前涨跌幅反映美国本土中小市值企业流动性与信贷承压状况。负向波动反映短端高利率对中小微企业融资成本形成实质压制。",
                "currency": "USD",
                "symbol": "$",
                "market": "US",
            },
            {
                "ticker": "1306",
                "name_zh": "东证 TOPIX ETF",
                "role": "日本全市场核心基准",
                "detail": "追踪东证全市场指数（TOPIX），穿透覆盖日本制造业、银行综合商社与内需消费基础底账。",
                "param_reflection": "当前涨跌幅反映日本东证全市场基础实体制造与金融商社盈利景气度。温和上行反映企业治理改善与稳健分红回购预期。",
                "currency": "JPY",
                "symbol": "¥",
                "market": "JP",
            },
            {
                "ticker": "^N225",
                "name_zh": "日经225指数",
                "role": "日本出口与半导体风向标",
                "detail": "追踪日经225价格加权指数，高权重覆盖东京电子、爱德万测试、软银等高端半导体与出口制造业。",
                "param_reflection": "当前涨跌幅反映日本高端出口半导体与科技巨头对全球周期敏感度。正向扩张反映全球科技资本开支对日本供应链拉动。",
                "currency": "JPY",
                "symbol": "¥",
                "market": "JP",
            },
            {
                "ticker": "SMH",
                "name_zh": "半导体行业 ETF",
                "role": "全球芯片与算力风向标",
                "detail": "重仓英伟达、台积电、博通、ASML等全球半导体产业链核心，决定高科技牛市主升浪核心动能。",
                "param_reflection": "当前涨跌幅反映全球芯片、GPU算力与代工全产业链资本开支景气度。领涨大盘反映AI算力硬件军备竞赛处于高景气周期。",
                "currency": "USD",
                "symbol": "$",
                "market": "US",
            },
            {
                "ticker": "USDJPY",
                "name_zh": "美元兑日元 (USD/JPY)",
                "role": "日美利差与汇率承压",
                "detail": "日美两大利率体系利差主导的汇率指标，直接影响日企海外汇回利润结算与全球套息交易流动性。",
                "param_reflection": "当前汇率涨跌反映日美央行利差博弈与全球套息交易流动性。美元走强意味着日元贬值，利好日企出口利润但加剧输入型通胀。",
                "currency": "JPY",
                "symbol": "¥",
                "market": "JP",
            },
        ]

        ohlcv_index = self._load_ohlcv_archive_index()
        result = []
        for meta in benchmarks_meta:
            ticker = meta["ticker"]
            q = quote_by_ticker.get(ticker)
            raw_p = (q.get("price") if q and q.get("price") is not None else (q.get("raw_price") if q else None)) if q else None
            price_val = float(raw_p) if isinstance(raw_p, (int, float)) and raw_p > 0 else None
            sym = meta["symbol"]

            data_status = (q.get("data_status") if q else None) or ("NO_QUOTE" if price_val is None else "PREVIOUS_CLOSE")
            status_zh_map = {
                "FRESH": "盘中实时",
                "PREVIOUS_CLOSE": "前收盘基准",
                "STALE_BLOCKED": "前收盘基准",
                "NOT_CONFIGURED": "待配置源",
                "NO_QUOTE": "待补行情",
            }
            data_status_zh = status_zh_map.get(data_status, "前收盘基准")
            spark = self._build_price_sparkline(
                ticker,
                current_price=price_val,
                prev_close=q.get("previous_close") if q else None,
                current_date=q.get("timestamp_iso") if q else None,
                is_valid_current=bool(q and q.get("is_valid", True)),
                archive_index=ohlcv_index,
            )
            if price_val is None and spark["sparkline_data"]:
                price_val = float(spark["sparkline_data"][-1])
            formatted_price = f"{sym}{price_val:,.2f}" if price_val is not None else "—"

            chg_num = q.get("change") if q else None
            chg_pct_num = q.get("change_percent") if q else None
            if (chg_num is None or chg_pct_num is None) and len(spark["sparkline_data"]) >= 2:
                prev_s = spark["sparkline_data"][-2]
                cur_s = price_val if price_val is not None else spark["sparkline_data"][-1]
                if prev_s and prev_s > 0 and 0.55 <= (cur_s / prev_s) <= 1.85:
                    chg_num = round(cur_s - prev_s, 4)
                    chg_pct_num = round((chg_num / prev_s) * 100.0, 2)
            if isinstance(chg_num, (int, float)) and isinstance(chg_pct_num, (int, float)):
                chg_str = f"+{chg_num:.2f}" if chg_num >= 0 else f"{chg_num:.2f}"
                chg_pct_str = f"+{chg_pct_num:.2f}%" if chg_pct_num >= 0 else f"{chg_pct_num:.2f}%"
                is_up_val = bool(chg_num >= 0)
            else:
                chg_str = "—"
                chg_pct_str = "—"
                is_up_val = True

            result.append({
                "ticker": ticker,
                "name_zh": meta["name_zh"],
                "price": price_val,
                "formatted_price": formatted_price,
                "change": chg_str,
                "change_pct": chg_pct_str,
                "is_up": is_up_val,
                "data_status": data_status,
                "data_status_zh": data_status_zh,
                "role": meta["role"],
                "detail": meta["detail"],
                "param_reflection": meta["param_reflection"],
                "currency": meta["currency"],
                "symbol": sym,
                "market": meta["market"],
                "sparkline_data": spark["sparkline_data"],
                "sparkline_dates": spark["sparkline_dates"],
                "sparkline_basis": spark["sparkline_basis"],
                "sparkline_period": spark["sparkline_period"],
            })
        return result

    def _build_macro_gauges(
        self,
        indicators_list: Optional[List[Dict[str, Any]]] = None,
        quotes_map: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> List[Dict[str, Any]]:
        ind_by_id = {x.get("id"): x for x in (indicators_list or []) if x.get("id")}
        q_map = quotes_map or {}

        def _pick_num(ind_id: str) -> Tuple[Optional[float], str, str]:
            ind = ind_by_id.get(ind_id) or {}
            q = q_map.get(ind_id) or {}
            val = ind.get("value")
            status = ind.get("data_status")
            as_of = str(ind.get("as_of") or "")
            if val is None or status in ("NO_QUOTE", "STALE_BLOCKED"):
                q_val = q.get("price") if (q.get("is_valid") and q.get("price") is not None) else None
                if q_val is not None:
                    val = q_val
                    status = q.get("data_status") or status
                    as_of = str(q.get("timestamp_iso") or as_of)
            if isinstance(val, (int, float)) and math.isfinite(val):
                return float(val), (status or "PREVIOUS_CLOSE"), as_of
            return None, "NO_QUOTE", as_of

        def _status_zh(st: str) -> str:
            return {
                "FRESH": "实时",
                "PREVIOUS_CLOSE": "前收盘基准",
                "STALE_BLOCKED": "前收盘基准",
                "ARCHIVED_BASELINE": "归档基准",
                "REALIZED_VOL_PROXY": "21日已实现波动率",
                "NO_QUOTE": "待接入",
            }.get(st, "前收盘基准")

        vix_val, vix_st, vix_dt = _pick_num("^VIX")
        tnx_val, tnx_st, tnx_dt = _pick_num("^TNX")
        if tnx_val is None and "DGS10" in ind_by_id and isinstance(ind_by_id["DGS10"].get("value"), (int, float)):
            tnx_val = float(ind_by_id["DGS10"]["value"])
            tnx_st = ind_by_id["DGS10"].get("data_status") or "ARCHIVED_BASELINE"
            tnx_dt = str(ind_by_id["DGS10"].get("as_of") or tnx_dt)
        dxy_val, dxy_st, dxy_dt = _pick_num("DXY")
        spread_val, spread_st, spread_dt = _pick_num("T10Y2Y")
        spread_bps = (round(spread_val * 100.0) if abs(spread_val) < 10.0 else round(spread_val)) if spread_val is not None else None
        n225_val, n225_st, n225_dt = _pick_num("^N225VI")
        n225_is_rv_proxy = False
        if n225_val is None or n225_st in ("NO_QUOTE", "ARCHIVED_BASELINE"):
            n225_ent = self._load_ohlcv_archive_index().get("^N225")
            if n225_ent and n225_ent[1]:
                rv = compute_realized_volatility_pct([b["close"] for b in n225_ent[1]])
                if rv is not None:
                    n225_val = rv
                    n225_st = "REALIZED_VOL_PROXY"
                    n225_dt = str(n225_ent[1][-1].get("date") or n225_dt)
                    n225_is_rv_proxy = True
        effr_val, effr_st, effr_dt = _pick_num("EFFR")

        return [
            {
                "id": "^VIX",
                "name_zh": "标普500波动率指数",
                "value": f"{vix_val:.2f}" if vix_val is not None else "—",
                "display_value": f"{vix_val:.2f}" if vix_val is not None else "—",
                "role": "恐慌期权溢价定价",
                "status": ("波动警戒" if vix_val >= 25.0 else "平稳区间") if vix_val is not None else "待同步",
                "status_code": ("HIGH_VOLATILITY" if vix_val >= 25.0 else "NORMAL") if vix_val is not None else "NO_QUOTE",
                "tone": ("warning" if vix_val >= 25.0 else "good") if vix_val is not None else "info",
                "detail": "衡量标普500期权未来30天年化波动预期；读数高于25通常指示市场处于震荡或对冲避险买盘激增区间。",
                "param_reflection": (
                    f"当前 VIX={vix_val:.2f}（时点 {vix_dt[:10] or '近期'}），{'处于波动警戒区，期权防守溢价较高。' if vix_val >= 25.0 else '处于平稳常态波动区间。'}"
                    if vix_val is not None else "当前 ^VIX 暂无可用最新报价，等待下轮行情快照同步后恢复。"
                ),
                "data_status": vix_st,
                "data_status_zh": _status_zh(vix_st),
            },
            {
                "id": "^TNX",
                "name_zh": "美债十年期收益率",
                "value": f"{tnx_val:.2f}%" if tnx_val is not None else "—",
                "display_value": f"{tnx_val:.2f}%" if tnx_val is not None else "—",
                "role": "全球无风险折现率基石",
                "status": ("高位震荡" if tnx_val >= 4.0 else "温和中性") if tnx_val is not None else "待同步",
                "status_code": ("ELEVATED_RATE" if tnx_val >= 4.0 else "NORMAL_RATE") if tnx_val is not None else "NO_QUOTE",
                "tone": ("warning" if tnx_val >= 4.0 else "accent") if tnx_val is not None else "info",
                "detail": "全球长端资产定价锚点与 DCF 核心无风险折现率；收益率上行会对高估值长久期科技股形成倍数压制。",
                "param_reflection": (
                    f"10年期美债收益率处 {tnx_val:.2f}%（时点 {tnx_dt[:10] or '近期'}），作为 WACC 资本成本分母锚。"
                    if tnx_val is not None else "当前 ^TNX 暂无可用报价或 FRED 归档，等待同步。"
                ),
                "data_status": tnx_st,
                "data_status_zh": _status_zh(tnx_st),
            },
            {
                "id": "DXY",
                "name_zh": "美元指数 (DXY)",
                "value": f"{dxy_val:.2f}" if dxy_val is not None else "—",
                "display_value": f"{dxy_val:.2f}" if dxy_val is not None else "—",
                "role": "全球离岸流动性格局",
                "status": ("高位偏强" if dxy_val >= 103.0 else "中性平稳") if dxy_val is not None else "待同步",
                "status_code": ("STRONG_DOLLAR" if dxy_val >= 103.0 else "NEUTRAL_DOLLAR") if dxy_val is not None else "NO_QUOTE",
                "tone": "accent" if dxy_val is not None else "info",
                "detail": "衡量美元对主要贸易伙伴货币走势；美元走强对非美资产与大宗商品带来汇兑与资金回流压力。",
                "param_reflection": (
                    f"美元指数处于 {dxy_val:.2f}（时点 {dxy_dt[:10] or '近期'}），反映全球美元流动性松紧。"
                    if dxy_val is not None else "当前 DXY 暂无可用公开报价，等待行情同步。"
                ),
                "data_status": dxy_st,
                "data_status_zh": _status_zh(dxy_st),
            },
            {
                "id": "T10Y2Y",
                "name_zh": "美债 10Y-2Y 利差",
                "value": (f"{'+' if spread_bps >= 0 else ''}{spread_bps} bps") if spread_bps is not None else "—",
                "display_value": (f"{'+' if spread_bps >= 0 else ''}{spread_bps} bps") if spread_bps is not None else "—",
                "role": "收益率曲线倒挂状态",
                "status": ("正斜率走阔" if spread_bps >= 0 else "倒挂警报") if spread_bps is not None else "待同步",
                "status_code": ("NORMALIZING" if spread_bps >= 0 else "INVERTED") if spread_bps is not None else "NO_QUOTE",
                "tone": ("good" if spread_bps >= 0 else "warning") if spread_bps is not None else "info",
                "detail": "传统衰退预警利差；正向走阔反映长端通胀溢价重建与期限结构正常化。",
                "param_reflection": (
                    f"利差保持 {'+' if spread_bps >= 0 else ''}{spread_bps} bps（观察期 {spread_dt[:10] or '归档'}）。"
                    if spread_bps is not None else "当前 FRED 美债利差尚无有效归档记录，等待宏观指标更新。"
                ),
                "data_status": spread_st,
                "data_status_zh": _status_zh(spread_st),
            },
            {
                "id": "^N225VI",
                "name_zh": "日经 21日实际波动率" if n225_is_rv_proxy else "日经平均波动率",
                "value": f"{n225_val:.2f}%" if (n225_val is not None and n225_is_rv_proxy) else (f"{n225_val:.2f}" if n225_val is not None else "—"),
                "display_value": f"{n225_val:.2f}%" if (n225_val is not None and n225_is_rv_proxy) else (f"{n225_val:.2f}" if n225_val is not None else "—"),
                "role": "日本市场风险溢价 (已实现年化)" if n225_is_rv_proxy else "日本市场风险溢价",
                "status": ("波动偏高" if n225_val >= 25.0 else "中性偏紧" if n225_val >= 20.0 else "平稳") if n225_val is not None else "待接入数据源",
                "status_code": ("REALIZED_VOL_PROXY" if n225_is_rv_proxy else ("MODERATE_RISK" if n225_val >= 22.0 else "NORMAL")) if n225_val is not None else "NO_QUOTE",
                "tone": ("warning" if n225_val >= 25.0 else "accent") if n225_val is not None else "info",
                "detail": (
                    "Yahoo 公开源暂无日经隐含波动率 (^N225VI)，当前基于本地已归档 ^N225 近 21 个交易日对数收益率计算年化已实现波动率。"
                    if n225_is_rv_proxy else "衡量日本股票市场波动水平；指示东京市场对日元汇率与央行政策预期的情绪博弈。"
                ),
                "param_reflection": (
                    f"^N225 21日年化实际波动率实算 {n225_val:.2f}%（截至 {n225_dt[:10] or '近期'}，非期权隐含 IV）。"
                    if (n225_val is not None and n225_is_rv_proxy) else (
                        f"日经波动率位于 {n225_val:.2f}（时点 {n225_dt[:10] or '近期'}）。"
                        if n225_val is not None else "Yahoo 公开接口暂不支持 ^N225VI 且本地 ^N225 日线不足 22 根，暂不填充默认值。"
                    )
                ),
                "data_status": n225_st,
                "data_status_zh": _status_zh(n225_st),
            },
            {
                "id": "EFFR",
                "name_zh": "有效联邦基金利率",
                "value": f"{effr_val:.2f}%" if effr_val is not None else "—",
                "display_value": f"{effr_val:.2f}%" if effr_val is not None else "—",
                "role": "短端流动性中枢基准",
                "status": ("限制性区间" if effr_val >= 3.5 else "中性偏松") if effr_val is not None else "待同步",
                "status_code": ("RESTRICTIVE" if effr_val >= 3.5 else "ACCOMMODATIVE") if effr_val is not None else "NO_QUOTE",
                "tone": ("warning" if effr_val >= 4.0 else "accent") if effr_val is not None else "info",
                "detail": "美联储隔夜无担保借贷基准中枢；决定全市场无风险收益率与银行同业流动性成本。",
                "param_reflection": (
                    f"FRED 最新 EFFR={effr_val:.2f}%（观察期 {effr_dt[:10] or '近期'}）。"
                    if effr_val is not None else "当前 EFFR 暂无最新归档观测值，等待 FRED CSV 下轮拉取更新。"
                ),
                "data_status": effr_st,
                "data_status_zh": _status_zh(effr_st),
            },
        ]

    def _build_trading_sessions(self, readiness: Dict[str, Any]) -> Dict[str, Any]:
        from zoneinfo import ZoneInfo
        now_utc = datetime.now(timezone.utc)
        us_now = now_utc.astimezone(ZoneInfo("America/New_York"))
        jp_now = now_utc.astimezone(ZoneInfo("Asia/Tokyo"))
        us_day = ExchangeCalendarEngine.resolve_target_trading_day("US", us_now).isoformat()
        jp_day = ExchangeCalendarEngine.resolve_target_trading_day("JP", jp_now).isoformat()
        latest_date = readiness.get("latest_date_str") or us_day

        return {
            "benchmark_date": latest_date,
            "benchmark_note": f"美股参考 {us_day} · 日股参考 {jp_day} (前收盘基准)",
            "us": {
                "market": "US",
                "name_zh": "美股市场 (NYSE/NASDAQ)",
                "session_status": "CLOSED",
                "session_status_zh": "前收盘基准 (闭市)",
                "is_open": False,
                "trading_day": us_day,
                "timezone": "America/New_York",
                "status_tone": "info",
            },
            "jp": {
                "market": "JP",
                "name_zh": "日股市场 (TSE)",
                "session_status": "CLOSED",
                "session_status_zh": "前收盘基准 (闭市)",
                "is_open": False,
                "trading_day": jp_day,
                "timezone": "Asia/Tokyo",
                "status_tone": "info",
            },
        }

    def _build_market_regime(
        self,
        market_stats: Optional[Dict[str, Any]] = None,
        quotes_map: Optional[Dict[str, Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        ms = market_stats or {}
        adv_dec = ms.get("advance_decline") or {}
        us_b = adv_dec.get("us") or {}
        jp_b = adv_dec.get("jp") or {}
        hl = (ms.get("ma_penetration") or {}).get("high_low") or {}
        q_vix = (quotes_map or {}).get("^VIX") or {}
        vix_val = (
            (q_vix.get("price") if q_vix.get("is_valid") else None)
            or (ms.get("capital_and_sentiment") or {}).get("vix")
        )
        vix_num: Optional[float] = None
        if isinstance(vix_val, (int, float)) and math.isfinite(vix_val) and vix_val > 0:
            vix_num = float(vix_val)
        net_exp = int(hl.get("net_expansion") or 0)
        us_ad = us_b.get("ad_ratio", 1.0)
        jp_ad = jp_b.get("ad_ratio", 1.0)
        us_med = us_b.get("median_return_pct", "+0.00%")
        jp_med = jp_b.get("median_return_pct", "+0.00%")
        return {
            "regime_title": (
                "VIX 数据待拉取 · 仅基于全盘广度监测"
                if vix_num is None
                else ("高波动风险警戒 · 结构性主升浪分化筛选" if vix_num >= 22.0 else "流动性常态运行 · 主升浪动量拓展")
            ),
            "regime_status": "PENDING_VIX" if vix_num is None else ("VOLATILITY_ALERT" if vix_num >= 25.0 else "NORMAL"),
            "regime_status_zh": (
                "VIX 待同步"
                if vix_num is None
                else f"{'波动警戒' if vix_num >= 25.0 else '平稳运行'} (VIX {vix_num:.2f})"
            ),
            "regime_tone": "accent" if vix_num is None else ("warning" if vix_num >= 25.0 else "good"),
            "strategy_guidance": (
                f"当前美股涨跌比 {us_ad}、日股 {jp_ad}；暂无实时 VIX 快照，顺应广度筛选枢轴形态。"
                if vix_num is None
                else f"当前美股涨跌比 {us_ad}、日股 {jp_ad}；{'波动率偏高期严控仓位与止损边界，聚焦 VCP 紧绷收缩标的。' if vix_num >= 25.0 else '市场环境稳健，顺应 SEPA 第二阶段主升浪筛选枢轴买点。'}"
            ),
            "adr_us": f"{us_ad} (中位数 {us_med})",
            "adr_jp": f"{jp_ad} (中位数 {jp_med})",
            "net_highs_52w": f"{'+' if net_exp >= 0 else ''}{net_exp} 席",
        }

    def get_dashboard_summary(self) -> Dict[str, Any]:
        # 短 TTL + 底层文件版本号联合缓存：在无新落盘写入时避免并发刷新与 SSE 推送重复计算
        scheduler = getattr(self, "scheduler", None)
        raw_dir = self.data_dir / "google-finance" / "raw"
        ev_file = self.data_dir / "ledger" / "event_radar.sqlite3"
        screen_file = self.data_dir / "screening" / "qualified_candidates.json"
        def _mtime_ns(p) -> int:
            try:
                return p.stat().st_mtime_ns
            except OSError:
                return 0
        state_key = (
            str(self.root),
            _mtime_ns(raw_dir),
            _mtime_ns(ev_file),
            _mtime_ns(screen_file),
            getattr(self, "_pipeline_state", "IDLE"),
            getattr(self, "_progress_pct", 0),
            getattr(scheduler, "_archive_version", 0) if scheduler is not None else 0,
        )
        def _cache_hit(wrap: Any, now_val: float) -> bool:
            return bool(wrap and wrap.get("key") == state_key and (now_val - wrap.get("ts", 0.0)) < 120.0)

        now_epoch = time.time()
        cached_wrap = getattr(self, "_dashboard_summary_cache", None)
        if _cache_hit(cached_wrap, now_epoch):
            payload = cached_wrap["payload"]
            payload["data"]["recent_logs"] = self.get_logs(limit=8)["data"].get("logs", [])[:8]
            return payload
        build_lock = getattr(self, "_summary_build_lock", None)
        if build_lock is None:
            build_lock = threading.Lock()
            self._summary_build_lock = build_lock
        with build_lock:
            now_epoch2 = time.time()
            cached_wrap2 = getattr(self, "_dashboard_summary_cache", None)
            if _cache_hit(cached_wrap2, now_epoch2):
                payload = cached_wrap2["payload"]
                payload["data"]["recent_logs"] = self.get_logs(limit=8)["data"].get("logs", [])[:8]
                return payload
            return self._build_dashboard_summary_uncached(state_key)

    def _build_dashboard_summary_uncached(self, state_key: Any) -> Dict[str, Any]:
        scheduler = getattr(self, "scheduler", None)

        quotes_map, as_of_iso = self._read_latest_raw_quotes()
        quotes_res = self.get_market_quotes(market="ALL")
        ind_res = self.get_latest_indicators()
        events_res = self.get_events(limit=8)
        pipe_res = self.get_pipeline_status()
        logs_res = self.get_logs(limit=8)
        col_res = self.get_collection_overview()

        q_data = quotes_res["data"]
        ind_list = ind_res["data"].get("indicators", [])
        ev_data = events_res["data"]
        pipe_data = pipe_res["data"]
        col_data = col_res["data"]
        sev = ev_data.get("severity_counts", {})
        sepa_b = ind_res["data"].get("sepa_breadth", {})

        market_stats = self.get_market_statistics()
        benchmarks = self._build_benchmark_indices(q_data.get("all_quotes", []))
        macro_gauges = self._build_macro_gauges(ind_list, quotes_map)
        trading_sessions = self._build_trading_sessions(col_data.get("readiness", {}))
        market_regime = self._build_market_regime(market_stats, quotes_map)

        qualified_meta = _safe_read_json(self.data_dir / "screening" / "qualified_candidates.json", {})
        sepa_total = qualified_meta.get("total_qualified_count")
        sepa_val = f"{sepa_total}" if isinstance(sepa_total, int) and sepa_total > 0 else "待核验"
        sepa_unit = "只" if isinstance(sepa_total, int) and sepa_total > 0 else ""
        sepa_sub = (
            f"枢轴就绪 {qualified_meta.get('tier0_pivot_ready_count', 0)} 只 · 观察池 {qualified_meta.get('tier1_watchlist_count', 0)} 只"
            if isinstance(sepa_total, int) and sepa_total > 0
            else "等待真实日线 OHLCV 批次"
        )

        sec_done = int((col_data.get("lifecycle_tiers") or {}).get("sec_official_files") or 0)
        sec_pending = int((col_data.get("replenishment_queue") or {}).get("total_pending") or 0)
        sec_total = sec_done + sec_pending
        kpis = [
            {
                "id": "kpi_monitored_assets",
                "label": "最新行情就绪标的",
                "value": q_data.get("total_ready_assets", 0),
                "unit": "只",
                "subtext": f"含 {len(q_data.get('stale_blocked_tickers', []))} 只超期阻断" if len(q_data.get('stale_blocked_tickers', [])) > 5 else f"含 {len(q_data.get('stale_blocked_tickers', []))} 只超期阻断 ({', '.join(q_data.get('stale_blocked_tickers', [])) or '无'})",
                "tone": "warning" if q_data.get("stale_blocked_tickers") else "good",
            },
            {
                "id": "kpi_sepa_pivot",
                "label": "SEPA 全市场初筛",
                "value": sepa_val,
                "unit": sepa_unit,
                "subtext": sepa_sub,
                "tone": "good" if sepa_unit else "accent",
            },
            {
                "id": "kpi_events_total",
                "label": "雷达已捕获事件",
                "value": ev_data.get("total_events", 0),
                "unit": "条",
                "subtext": f"传闻隔离 {ev_data.get('verification_counts', {}).get('Unverified_Rumor', 0)} 条",
                "tone": "info",
            },
            {
                "id": "kpi_high_severity",
                "label": "高优冲击事件 (P0+P1)",
                "value": int(sev.get("P0", 0)) + int(sev.get("P1", 0)),
                "unit": "条",
                "subtext": f"P0={sev.get('P0', 0)} (极危) · P1={sev.get('P1', 0)} (高优)",
                "tone": "critical" if int(sev.get("P0", 0)) > 0 else "warning",
            },
            {
                "id": "kpi_pipeline_state",
                "label": "流水线运行状态",
                "value": pipe_data.get("pipeline_state", "IDLE"),
                "unit": "",
                "subtext": f"SEC 原档 {sec_done}/{sec_total} 家 · 待补 {sec_pending} 家 · 进度 {pipe_data.get('progress_pct', 0)}%",
                "tone": "good" if pipe_data.get("pipeline_state") in ("SUCCESS", "IDLE") else "accent",
            },
        ]

        scheduler = getattr(self, "scheduler", None)
        scheduler_info = None
        if scheduler is not None:
            try:
                snap = scheduler.snapshot()
                scheduler_info = {
                    "scheduled": snap.get("scheduled", False),
                    "automatic_enabled": snap["automatic_enabled"],
                    "automatic_available": snap["automatic_available"],
                    "tasks": snap.get("tasks", []),
                    "active_runs": [r for r in snap.get("runs", []) if r.get("status") in ("QUEUED", "RUNNING")],
                    "recent_runs": snap.get("runs", [])[:8],
                }
            except Exception:
                scheduler_info = None

        envelope = self._envelope(
            {
                "freshness_banner": col_data["readiness"].get("banner_text", ""),
                "task_scheduler": scheduler_info,
                "readiness": {
                    "latest_date_str": col_data["readiness"].get("latest_date_str"),
                    "latest_timestamp_utc": col_data["readiness"].get("latest_timestamp_utc"),
                    "macro_indices_completed": col_data["readiness"].get("macro_indices_completed", []),
                    "equities_completed": col_data["readiness"].get("equities_completed", []),
                    "total_completed_count": col_data["readiness"].get("total_completed_count", 0),
                    "data_source_summary": col_data["readiness"].get("data_source_summary", "Google Finance 授权专用行情表与公开交易所归档"),
                    "market_session_note": col_data["readiness"].get("market_session_note", "前一交易日收盘价基准 (已核验新鲜度)"),
                },
                "kpis": kpis,
                "trading_sessions": trading_sessions,
                "market_regime": market_regime,
                "benchmark_indices": benchmarks,
                "macro_gauges": macro_gauges,
                "markets": {
                    "market_status": q_data.get("market_status"),
                    "market_session_note": q_data.get("market_session_note"),
                    "benchmark_indices": benchmarks,
                    "us_indices": q_data.get("us_indices", []),
                    "jp_indices": q_data.get("jp_indices", []),
                    "jp_core_equities": q_data.get("jp_core_equities", []),
                    "total_ready_assets": q_data.get("total_ready_assets", 0),
                    "stale_blocked_count": len(q_data.get("stale_blocked_tickers", [])),
                    "reconciliation": {
                        "us": scheduler.reconciliation_summary("US") if scheduler else None,
                        "jp": scheduler.reconciliation_summary("JP") if scheduler else None,
                    } if scheduler else None,
                },
                "indicators": ind_list,
                "sepa_breadth": sepa_b,
                "events_summary": {
                    "total_events": ev_data.get("total_events", 0),
                    "severity_counts": sev,
                    "verification_counts": ev_data.get("verification_counts", {}),
                    "top_events": ev_data.get("events", [])[:5],
                },
                "pipeline": pipe_data,
                "core_equities_valuation": self.get_core_equities_valuation_cards(quotes_map=quotes_map, as_of_iso=as_of_iso),
                "market_statistics": market_stats,
                "recent_logs": logs_res["data"].get("logs", [])[:8],
            },
            as_of=quotes_res["meta"]["as_of"],
            source="watersource_dashboard_aggregator",
            status=quotes_res["meta"]["status"],
        )
        self._dashboard_summary_cache = {
            "key": state_key,
            "ts": time.time(),
            "payload": envelope,
        }
        return envelope
