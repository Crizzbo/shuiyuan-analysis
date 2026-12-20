# -*- coding: utf-8 -*-
"""每日研报输入自动生成：收盘后由程序写出当日日报输入，渲染与入账交给 scripts/cloud_daily_pipeline.py。

为什么需要：过去每天的价格、目标价与研判文字由人工写进一次性脚本，没人写日报就停、账本也断。
现在全部数字取自本地当日归档，文字按规则生成并标注“程序生成”；没有可靠免费来源的指标如实写明。

数据来源（全部为本地归档，不联网）：
- 推荐卡与入账估值：当日估值快照 data/snapshots/analysis/<交易日>/（价格出处为当日收盘汇总）；
- 宏观利率与期权情绪：统一读数入口 finance_tools/governance_and_pipeline/macro_snapshot.py（财政部、纽约联储、Cboe、
  日本财务省、日本央行的官方归档，每项带观察日）；报价归档中的 ^TNX、^VIX、DXY、USDJPY、指数基金；
- 全市场涨跌家数：当日收盘汇总 data/market_close/；
- 市场整体估值：当日市场校准 data/snapshots/market_calibration/；
- 要闻：事件雷达中已核实、且来自本市场官方机构的事件；趋势状态：全市场初筛结果。
规则参数见 config/daily_briefing_params.json。生成的输入文件同一交易日只写一次（data/ 只追加），
重跑时直接复用。旧版未写完的输入保留原位，恢复件只追加到同日的 .recovered 目录。
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
from typing import Any, Dict, Iterable, List, Optional, Tuple

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from financial_core.engines.debt_strain import STRAIN_LABEL_ZH  # noqa: E402
from financial_core.engines.forensics_and_trailing_exit_engine import ForensicsAndTrailingExitEngine  # noqa: E402
from financial_core.engines.valuation_params import is_official_filing  # noqa: E402
from finance_tools.governance_and_pipeline.macro_snapshot import MacroReading, load_macro_snapshot  # noqa: E402

PARAMS_PATH = PROJECT_ROOT / "config" / "daily_briefing_params.json"
MARKET_NAME = {"US": "美股市场 (US Equities)", "JP": "日股市场 (JP Equities)"}
SYMBOL = {"US": "$", "JP": "¥"}
INDEX_LINE = {"US": (("SPY", "标普 500 基金"), ("QQQ", "纳指 100 基金"), ("IWM", "罗素 2000 基金")),
              "JP": (("^N225", "日经 225"), ("1306", "东证指数基金"))}
NO_SOURCE = "暂无可靠来源（系统未接入该数据）"
PROGRAM_TAG = "【程序生成】"
# 财报不是官方来源（人工整理、来源不明）的估值不进推荐卡、也不入预测账本；
# 到期对账按此前缀识别此前已入账的同类记录，标为“财报未核实”并不计入成绩（scripts/settle_predictions.py）
UNVERIFIED_FILING_REASON = "财报不是官方年报来源"
SCREENING_TAG = "【初筛入选】"  # 入账卡片的战术说明以此开头，账本里可直接辨认来源


def load_params() -> Dict[str, Any]:
    params = json.loads(PARAMS_PATH.read_text(encoding="utf-8"))
    if not str(params.get("version") or "").strip():
        raise ValueError("日报规则参数缺少版本号 version")
    return params


def rating_for(price: float, safe_entry: float, optimistic: float, params: Dict[str, Any], *, debt_strained: bool = False) -> str:
    """按现价落在估值区间的哪一段评级：不高于安全买入价 / 不高于乐观价 / 高于乐观价；偿债吃紧的公司最高只给持有。"""
    rule = params["rating_by_corridor"]
    if price <= safe_entry and not debt_strained:
        return rule["at_or_below_safe_entry"]
    return rule["up_to_optimistic"] if price <= optimistic else rule["above_optimistic"]


def vix_level(vix: float, params: Dict[str, Any]) -> str:
    table = params["vix_levels"]
    return next((label for ceiling, label in table["tiers"] if vix < ceiling), table["otherwise"])


def money(value: float, market: str) -> str:
    """原样保留归档价格的精度（如 150.57、8536.0），以便日报流水线逐分核对与归档报价一致。"""
    return f"{SYMBOL[market]}{format(value, ',')}"


def price2(value: float, market: str) -> str:
    return f"{SYMBOL[market]}{value:,.2f}"


def big_money(value: Optional[float], market: str) -> str:
    if value is None:
        return "未披露"
    return f"{SYMBOL[market]}{value / 1e8:,.1f} 亿"


def gap(target: float, price: float) -> str:
    return f"{(target / price - 1.0) * 100:+.1f}%"


def _pct(change: Optional[float]) -> str:
    return "持平" if not change else f"{change:+.2f}%"


def reading_text(reading: Optional[MacroReading], day: str, unit: str = "%", digits: int = 2) -> str:
    """官方读数 + 来源与观察日；早于研报交易日的标“前值”。"""
    if reading is None:
        return NO_SOURCE
    stale = "，前值" if reading.observation_date < day else ""
    return f"{reading.value:.{digits}f}{unit}（{reading.source_zh} {reading.observation_date}{stale}）"


def macro_fields(market: str, day: str, macro: Dict[str, MacroReading], tnx: Optional[Dict[str, Any]]) -> Dict[str, str]:
    """宏观与流动性：美债与政策利率两市共用；日股另加日债与日本央行利率。"""
    us10, us2, effr = macro.get("us_10y"), macro.get("us_2y"), macro.get("effr")
    ten_year = reading_text(us10, day)
    if tnx and us10 and str(tnx.get("timestamp_iso") or "")[:10] > us10.observation_date:
        ten_year += f"；盘面 ^TNX {tnx['price']:.3f}%（较前日 {_pct(tnx.get('change_percent'))}，{tnx.get('timestamp_iso')}）"
    elif tnx and not us10:
        ten_year = f"{tnx['price']:.3f}%（盘面 ^TNX，较前日 {_pct(tnx.get('change_percent'))}，{tnx.get('timestamp_iso')}）"
    if us10 and us2 and us10.observation_date == us2.observation_date:
        diff = us10.value - us2.value
        spread = (f"{diff:+.2f} 个百分点（{'长端高于短端，曲线向上倾斜' if diff > 0 else '短端高于长端，曲线倒挂'}；"
                  f"{us10.source_zh} {us10.observation_date}）")
    else:
        spread = "无法计算（缺同一天的 2 年期与 10 年期官方收益率）"
    out = {"us_10y_yield": ten_year, "us_2y_yield": reading_text(us2, day), "yield_spread_10_2": spread}
    if effr:
        band = f"联储目标区间 {effr.extra['target_from']:.2f}%~{effr.extra['target_to']:.2f}%；" if "target_from" in effr.extra else ""
        stale = "，前值" if effr.observation_date < day else ""
        out["effr_policy_rate"] = f"{effr.value:.2f}%（{band}{effr.source_zh} {effr.observation_date}{stale}）"
    if market == "JP":
        out["jgb_10y_yield"] = reading_text(macro.get("jgb_10y"), day, digits=3)
        out["jgb_2y_yield"] = reading_text(macro.get("jgb_2y"), day, digits=3)
        out["boj_call_rate"] = reading_text(macro.get("boj_call_rate"), day, digits=3)
    return out


def options_fields(market: str, day: str, macro: Dict[str, MacroReading]) -> Dict[str, str]:
    """期权情绪：Cboe 官方日结（美国期权市场）；日股没有可靠来源时如实写明并给美国市场作参考。"""
    total = macro.get("pcr_total")
    if total is None:
        return {"put_call_ratio": NO_SOURCE, "options_market_dynamics": NO_SOURCE}
    parts = [f"全市场 {total.value:.2f}"] + [f"{label} {macro[key].value:.2f}" for key, label in
                                           (("pcr_equity", "个股"), ("pcr_index", "指数")) if key in macro]
    stale = "，前值" if total.observation_date < day else ""
    pcr = f"{'、'.join(parts)}（{total.source_zh} {total.observation_date}{stale}）"
    calls, puts = macro.get("option_call_volume"), macro.get("option_put_volume")
    flow = (f"Cboe 旗下交易所全部期权成交：看涨 {calls.value / 1e4:,.1f} 万张、看跌 {puts.value / 1e4:,.1f} 万张"
            f"（{total.source_zh} {total.observation_date}{stale}）；大单明细{NO_SOURCE}") if calls and puts else NO_SOURCE
    if market == "JP":
        return {"put_call_ratio": f"日本期权市场{NO_SOURCE}；美国期权市场参考：{pcr}", "options_market_dynamics": NO_SOURCE}
    return {"put_call_ratio": pcr, "options_market_dynamics": flow}


# ---------------------------------------------------------------------------
# 读取本地归档
# ---------------------------------------------------------------------------

def latest_files(root: Path, day: str, names: Iterable[str]) -> Dict[str, Path]:
    """该交易日每个名字（代码或市场）最新的一份只追加文件。"""
    out: Dict[str, Path] = {}
    for name in names:
        files = sorted((root / day).glob(f"{name}__*.json")) if (root / day).is_dir() else []
        if files:
            out[name] = files[-1]
    return out


def load_day_inputs(data_dir: Path, market: str, day: str, tickers: List[str]) -> Dict[str, Any]:
    """收集生成日报需要的当日本地文件内容。"""
    snap_files = latest_files(data_dir / "snapshots" / "analysis", day, tickers)
    cal_file = latest_files(data_dir / "snapshots" / "market_calibration", day, [market]).get(market)
    close_file = latest_files(data_dir / "market_close", day, [market]).get(market)
    screening_path = data_dir / "screening" / "qualified_candidates.json"
    return {
        "snapshots": [json.loads(p.read_text(encoding="utf-8")) for p in snap_files.values()],
        "calibration": json.loads(cal_file.read_text(encoding="utf-8")) if cal_file else None,
        "close": json.loads(close_file.read_text(encoding="utf-8")) if close_file else None,
        "screening": json.loads(screening_path.read_text(encoding="utf-8")) if screening_path.is_file() else {},
    }


def load_official_news(db_path: Path, now: datetime, news_params: Dict[str, Any], market: str) -> List[Dict[str, str]]:
    """事件库里本市场官方机构发布的公告：P0 > P1 > P2，同级按发布时间新到旧。

    来源类别与所属市场按消息来源登记表判定；库里判为传闻或已证伪的不取。
    """
    from financial_core.engines.event_radar.source_registry import load_registry
    from finance_tools.events_and_verification.event_distillation_engine import EventDistillationEngine

    kinds = frozenset(news_params["source_kinds"])
    lookback_hours, limit = news_params["lookback_hours"], news_params["max_items"]
    if not db_path.is_file():
        return []
    registry = load_registry()
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT title, raw_content, published_at, source_name, url, verification_status FROM radar_events"
        ).fetchall()
    since = now - timedelta(hours=lookback_hours)
    picked = []
    engine = EventDistillationEngine()
    for title, raw_content, published, source, url, stored_status in rows:
        origin = registry.resolve(str(source or ""))
        if (origin.kind.id not in kinds or origin.region != market
                or registry.verification(str(source or ""), str(stored_status or "")) != origin.kind.verification):
            continue
        # 摘要与重要性按原文重算（旧记录的入库摘要可能来自关键词模板，不采用）
        view = engine.distill_single_event(str(title or ""), str(raw_content or ""), str(source or ""))
        impact, severity = view["micro_physical_impact"], view["severity_level"]
        try:
            at = parsedate_to_datetime(published) if published and not published[:4].isdigit() else datetime.fromisoformat(str(published))
        except (TypeError, ValueError):
            continue
        at = at if at.tzinfo else at.replace(tzinfo=timezone.utc)
        if since <= at <= now:
            picked.append((str(severity or "P9"), -at.timestamp(), {"title": title, "impact": impact, "url": url, "at": at}))
    picked.sort(key=lambda x: (x[0], x[1]))
    return [p[2] for p in picked[:limit]]


def trend_status(screening: Dict[str, Any], market: str) -> Dict[str, str]:
    out = {}
    for key, label in (("watchlist_candidates", "初筛观察池（多头趋势、形态未收敛）"), ("pivot_ready_candidates", "初筛买点就绪（多头趋势、形态收敛）")):
        for row in screening.get(key) or []:
            if row.get("market") == market:
                out[str(row.get("ticker"))] = label
    return out


# ---------------------------------------------------------------------------
# 单只估值 → 卡片
# ---------------------------------------------------------------------------

def _drivers(scenario: Dict[str, Any]) -> str:
    rev = scenario.get("revenue_growth_pct")
    head = (f"未来 5 年营收年均增长约 {rev[0]:.1f}%" if rev else f"首年现金流增长约 {scenario['growth_rates_pct'][0]:.1f}%")
    return f"{head}，折现率 {scenario['discount_rate_pct']:.1f}%，永续增速 {scenario['terminal_growth_pct']:.1f}%"


def basis_label(facts: Dict[str, Any]) -> str:
    """估值用的财务口径：最近四个季度或最近财年（2026-12-06 前的旧快照没有此字段，按年报）。"""
    return facts.get("financial_basis_label") or "最近财年"


def growth_capex_note(facts: Dict[str, Any]) -> Optional[str]:
    """扩张期资本开支的提醒（估值参数 maintenance_capex）：资本开支远超折旧时估值只按折旧扣维持性开支；未触发返回 None。"""
    if not facts.get("growth_capex_added_back"):
        return None
    return (f"资本开支处于扩张期（为折旧摊销的 {facts['capex_to_depreciation']:.1f} 倍），估值只按折旧扣维持性开支，"
            "超出部分视为扩张投入；若扩张投入带不来相应增长，估值偏高")


CREDIT_GRADE_ZH = {"DISTRESSED_CCC": "财务困境级", "CRITICAL_DEFAULT_D": "濒临违约级"}


def _dimension_zh(item: str) -> str:
    """“应收账款增速异常远超营业收入(DSRI)” → 去掉括号里的指标代号，只留中文描述。"""
    return item.split("(")[0].strip()


def debt_strain(snap: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """估值快照里的偿债吃紧结论（financial_core/engines/debt_strain.py）；不吃紧、缺数或旧快照返回 None。"""
    return ((snap.get("valuation") or {}).get("underlying_facts") or {}).get("debt_strain")


def red_flags(snap: Dict[str, Any], params: Dict[str, Any]) -> Tuple[Optional[str], Optional[str]]:
    """风险红旗（日报参数 red_flags，方案 A）。返回 (拦截原因, 提示)；都为 None 表示未亮灯或快照里没有探针结果。

    - 拦截：违约距离落入财务困境级或濒临违约级（模型自身判级）；或财务造假筛查超过可疑线，
      且连续两年财报下亮了核心异常项（应收账款、利润与现金流背离、资产资本化）之一；
    - 拦截：偿债吃紧（估值结果 underlying_facts.debt_strain，与列表页同一份结论）；
    - 只提示：造假筛查超线但没有核心异常项（多为营收高增长推高分数），或只有单期财报。
    违约距离与造假筛查的阈值取公开文献标准，未经本项目历史样本校准。
    """
    strain = debt_strain(snap)
    strain_text = strain["note_zh"] if strain else None
    probes = snap.get("risk_probes") or {}
    if probes.get("status") != "RECORDED":
        return strain_text, None
    rule = params["red_flags"]
    blocks: List[str] = []
    notes: List[str] = []
    credit = probes.get("credit") or {}
    if credit.get("is_black_swan_alert") and credit.get("distance_to_default") is not None:
        grade = CREDIT_GRADE_ZH.get(credit.get("credit_health_status"), "违约风险偏高")
        blocks.append(f"违约距离 {credit['distance_to_default']:.2f}（{grade}，负债相对市值和股价波动偏重）")
    forensics = probes.get("forensics") or {}
    if forensics.get("is_manipulation_suspect") and forensics.get("m_score") is not None:
        line = ForensicsAndTrailingExitEngine.CRITICAL_M_THRESHOLD
        dims = forensics.get("flagged_dimensions") or []
        core = [_dimension_zh(d) for d in dims if any(f"({code})" in d for code in rule["core_dimensions"])]
        head = f"财务造假筛查分数 {forensics['m_score']:.2f} 超过可疑线 {line}"
        if core and forensics.get("status") == "COMPUTED_VERIFIED":
            blocks.append(f"{head}，且{'、'.join(core)}")
        else:
            detail = ("只有单期财报，无法核对同比变化" if forensics.get("status") != "COMPUTED_VERIFIED"
                      else ("亮灯项为" + "、".join(_dimension_zh(d) for d in dims) + "，不属于核心造假迹象") if dims
                      else "未见具体异常项（这类情况多由营收高增长推高分数）")
            notes.append(f"{head}，但{detail}，不拦截，留意即可")
    basis = rule["basis_zh"]
    flag_text = "风险红旗：" + "；".join(blocks) + f"（{basis}）" if blocks else None
    return ("。".join(t for t in (strain_text, flag_text) if t) or None,
            "风险提示：" + "；".join(notes) + f"（{basis}）" if notes else None)


def industry_deviation_note(snap: Dict[str, Any], params: Dict[str, Any]) -> Optional[str]:
    """行业偏离提示（日报参数 industry_deviation）：毛利率比行业常态下沿低 gross_margin_gap_points 个百分点以上，
    或库存周转天数超过行业警戒线。只提示、不拦截、不影响估值。周期行业毛利、矿山工艺库存与营业成本未披露的不提示
    （对比结果的状态字段已区分）。快照里没有行业对比（旧快照）返回 None。
    """
    bench = snap.get("industry_benchmark") or {}
    rule = params["industry_deviation"]
    name = bench.get("industry_name_zh") or "所属行业"
    items: List[str] = []
    floor = (bench.get("industry_gross_margin_range_pct") or [None])[0]
    gm = bench.get("actual_gross_margin_pct")
    if bench.get("gross_margin_status") == "BELOW" and gm is not None and floor is not None \
            and floor - gm >= rule["gross_margin_gap_points"]:
        items.append(f"毛利率 {gm:.1f}%，低于{name}常态下沿 {floor:.0f}%")
    if bench.get("dio_status") == "WARNING" and bench.get("actual_dio_days") is not None:
        items.append(f"库存周转 {bench['actual_dio_days']:.0f} 天，超过{name}警戒线 {bench['industry_dio_warning_days']:.0f} 天")
    if not items:
        return None
    return "行业对比：" + "；".join(items) + f"。需复核原因，不拦截（{rule['basis_zh']}）"


def dossier_basis_note(snap: Dict[str, Any]) -> Optional[str]:
    """公司深度档案文字停在较早财年时注明（档案改写需大模型，暂缓；先让读者知道档案文字未随最新年报更新）。"""
    basis = snap.get("dossier_basis") or {}
    if not basis.get("cited_fiscal_year") or not basis.get("latest_fiscal_year"):
        return None
    return (f"公司深度档案的业务与财务描述停在 FY{basis['cited_fiscal_year']}，最新已审计年报为 FY{basis['latest_fiscal_year']}；"
            "本卡估值与数字按最新官方财报，档案文字待更新")


def valuation_card(snap: Dict[str, Any], params: Dict[str, Any], trend: Optional[str]) -> Dict[str, Any]:
    """一只股票的估值快照 → 日报卡片字段（推荐卡与入账共用同一口径）。"""
    v = snap["valuation"]
    market, price = snap["market"], snap["quote"]["price"]
    corridor = v["valuation_corridor"]
    floor, base, target = (corridor[k] for k in ("conservative_floor", "base_fair_value", "optimistic_target"))
    # 安全买入价：中性公允价打折，但不低于悲观底价——价格跌到悲观情景价值时本身已足够安全，避免“安全价比悲观价还低”的倒挂
    discount_pct = round((1 - params["cards"]["safe_entry_margin"]) * 100)
    discounted = base["value_per_share"] * (1.0 - params["cards"]["safe_entry_margin"])
    safe = max(discounted, floor["value_per_share"])
    safe_basis = (f"中性公允价打 {discount_pct} 折" if safe == discounted
                  else f"悲观情景价值，已高于中性公允价打 {discount_pct} 折")
    mos = corridor["margin_of_safety_pct"]
    strain = debt_strain(snap)
    rating = rating_for(price, safe, target["value_per_share"], params, debt_strained=strain is not None)
    implied = (corridor.get("market_implied_growth") or {}).get("text")
    facts = v["underlying_facts"]
    capex_note = growth_capex_note(facts)
    margin = (facts["operating_income"] / facts["revenue"] * 100) if facts.get("revenue") and facts.get("operating_income") else None
    basis = "同类公司历史规律" if v["capital_cost_wacc"].get("growth_basis") == "OFFICIAL_BASE_RATES" else "公司自身历史增速"
    if strain:
        action = f"{strain['note_zh']}。"
    elif price <= safe:
        action = f"现价 {money(price, market)} 已低于安全买入价 {price2(safe, market)}，可分批建仓；跌破悲观底价 {price2(floor['value_per_share'], market)} 时复核估值假设。"
    else:
        action = f"现价高于安全买入价 {price2(safe, market)}（还差 {gap(safe, price)}），等待回落后再分批买入。"
    if trend:
        action += f"趋势面：{trend}。"
    flag_block, flag_note = red_flags(snap, params)
    flag_text = flag_block or flag_note
    industry_note = industry_deviation_note(snap, params)
    dossier_note = dossier_basis_note(snap)
    normalized = corridor.get("market_normalized_value") or {}
    risk_note = None
    if normalized.get("value_per_share") is not None and normalized["value_per_share"] < base["value_per_share"] * 0.995:
        risk_note = (f"市场估值回落参考：经营按中性情景不变，若整体市场估值回到长期常规水平（折现率 {normalized['discount_rate_pct']:.1f}%），"
                     f"中性价约为 {price2(normalized['value_per_share'], market)}（较现价 {gap(normalized['value_per_share'], price)}）。")
    return {
        "ticker": snap["ticker"],
        "company_name": v.get("company_name") or snap["ticker"],
        "current_price": f"{money(price, market)} [{snap['quote']['timestamp_iso']} 收盘基准]",
        "quote_source_path": snap["quote"]["source_file"],
        "margin_of_safety_trigger": (f"{price2(safe, market)} 仅供参考（{strain['label_zh']}，不设买入价）" if strain
                                     else f"{price2(safe, market)} 以下分批建仓（{safe_basis}）"),
        "rating": f"{RATING_ZH[rating]} ({rating})",
        "business_intro": (
            f"{v.get('industry_name_zh') or '行业未分类'}。{basis_label(facts)}营收 {big_money(facts.get('revenue'), market)}"
            + (f"，营业利润率 {margin:.1f}%" if margin is not None else "")
            + f"，{facts.get('net_cash_status') or ''}；财报出处：{facts.get('source_filing') or '未注明'}。"
            f"估值模型：{v.get('valuation_model_zh')}，安全边际 {mos:.1f}%。"
            + (f"{implied}" if implied else "")
            + (f"{capex_note}。" if capex_note else "")
        ),
        "pessimistic_deduction": {
            "trigger_event": f"按{basis}的悲观情景：{_drivers(floor)}。",
            "implied_price": price2(floor["value_per_share"], market),
            "downside_gap": gap(floor["value_per_share"], price),
        },
        "neutral_deduction": {
            "trigger_event": f"按{basis}的中性情景：{_drivers(base)}。",
            "implied_price": price2(base["value_per_share"], market),
            "upside_gap": gap(base["value_per_share"], price),
        },
        "optimistic_deduction": {
            "trigger_event": f"按{basis}的乐观情景：{_drivers(target)}。",
            "implied_price": price2(target["value_per_share"], market),
            "potential_gain": gap(target["value_per_share"], price),
        },
        "tactical_action": action,
        **({"market_risk_note": risk_note} if risk_note else {}),
        **({"risk_flag_note": flag_text} if flag_text else {}),
        **({"industry_note": industry_note} if industry_note else {}),
        **({"dossier_note": dossier_note} if dossier_note else {}),
        "_margin_of_safety_pct": mos,
        "_safe_entry": safe,
    }


RATING_ZH = {"STRONG_BUY": "强烈买入", "BUY": "买入", "HOLD": "持有", "REDUCE": "减持", "SELL": "卖出"}


def card_exclusion(snap: Dict[str, Any], card: Dict[str, Any], params: Dict[str, Any]) -> Optional[str]:
    """官方财报估值不进推荐卡的原因（仍入账）；None 表示可以进推荐卡（仍按安全边际排序截取）。"""
    v = snap["valuation"]
    facts = v["underlying_facts"]
    if v.get("valuation_mode") != "DCF":
        return "非现金流折现估值"
    blocked, _note = red_flags(snap, params)
    if blocked:
        return blocked
    if not facts.get("revenue") or not facts.get("operating_income") or facts["operating_income"] <= 0:
        return "财报底账缺营收或营业利润（估值可能失真，需人工复核）"
    if snap["quote"]["price"] > card["_safe_entry"] * (1.0 + params["cards"]["near_entry_tolerance"]):
        return "现价离安全买入价较远"
    if params["cards"]["exclude_declining_levered"] and (facts.get("revenue_cagr_3y") or 0) < 0 and (facts.get("net_debt") or 0) > 0:
        return "营收下滑且有净负债（估值模型对此类公司偏乐观）"
    return None


def screening_checkup_item(pick: Dict[str, Any], snap: Optional[Dict[str, Any]], market: str,
                           params: Dict[str, Any]) -> Dict[str, Any]:
    """初筛入选的一只公司：趋势说了什么、估值说了什么、两者是否一致（scripts/screening_intake.py 选出）。"""
    rule = params["screening_intake"]
    price, pivot, rs = pick.get("latest_price"), pick.get("pivot_price"), pick.get("rs_rank")
    trend = f"{pick['stage_zh']}：收盘 {money(price, market)}"
    if pivot:
        trend += f"，距突破价 {price2(pivot, market)} 还差 {gap(pivot, price)}" if price < pivot else f"，已站上突破价 {price2(pivot, market)}"
    if rs is not None:
        trend += f"，相对强度强于约 {min(round(rs), 99)}% 的股票"
    trend += "。"
    v = (snap or {}).get("valuation") or {}
    corridor = v.get("valuation_corridor") or {}
    rating, flags = None, []
    if snap is None:
        verdict_key, valuation = "NEEDS_FILING", "缺官方财报，暂不估值。"
    elif snap.get("status") != "VALUED":
        verdict_key = "NO_VALUATION"
        valuation = f"暂时无法估值：{(snap.get('blocked_reason') or {}).get('message') or '原因未注明'}。"
    elif corridor.get("base_fair_value"):
        card = valuation_card(snap, params, None)
        floor, base, target = (corridor[k]["value_per_share"] for k in ("conservative_floor", "base_fair_value", "optimistic_target"))
        strained = debt_strain(snap) is not None
        rating = rating_for(snap["quote"]["price"], card["_safe_entry"], target, params, debt_strained=strained)
        verdict_key = "DEBT_STRAINED" if strained and rating == "HOLD" else rating
        implied = (corridor.get("market_implied_growth") or {}).get("text") or ""
        valuation = (f"估值评级{RATING_ZH[rating]}：悲观 {price2(floor, market)} / 中性 {price2(base, market)} / 乐观 {price2(target, market)}，"
                     f"安全买入价 {price2(card['_safe_entry'], market)}。{implied}")
        facts = v.get("underlying_facts") or {}
        if v.get("valuation_mode") == "DCF" and facts.get("revenue") and facts.get("operating_income") is not None:
            margin = facts["operating_income"] / facts["revenue"] * 100
            if margin < rule["review_low_margin_pct"]:
                flags.append(f"{basis_label(facts)}营业利润率仅 {margin:.1f}%，可能含一次性减值或费用，现金流折现结果需人工复核")
        if growth_capex_note(facts):
            flags.append(growth_capex_note(facts))
    else:
        verdict_key = "RELATIVE"
        facts, ratios, mult = v.get("underlying_facts") or {}, v.get("profitability_ratios") or {}, v.get("valuation_multiples") or {}
        revenue = facts.get("revenue")
        valuation = "亏损或自由现金流为负，不做现金流折现：" + (
            f"{basis_label(facts)}营收 {big_money(revenue, market)}" if revenue else "尚无营收（研发阶段）")
        if ratios.get("operating_margin_pct") is not None:
            valuation += f"，营业利润率 {ratios['operating_margin_pct']:.1f}%"
        if mult.get("ev_to_sales") is not None:
            valuation += f"，企业价值约为营收的 {mult['ev_to_sales']:.1f} 倍"
        valuation += "。"
    if snap is not None:
        flags.extend(text for text in red_flags(snap, params) if text)
        if industry_deviation_note(snap, params):
            flags.append(industry_deviation_note(snap, params))
    if corridor.get("base_fair_value") and pick.get("sibling_tickers"):
        flags.append(f"同一家公司另有交易代码 {'、'.join(pick['sibling_tickers'])}，估值按全公司股本计算；"
                     "若为跟踪股或权益不同的股份类别，每股价值需人工复核")
    if v and not is_official_filing((v.get("underlying_facts") or {}).get("filing_provenance")):
        flags.append(UNVERIFIED_FILING_REASON)
    return {
        "ticker": pick["ticker"],
        "company_name": v.get("company_name") or pick["company_name"],
        "stage_zh": pick["stage_zh"],
        "trend": trend,
        "valuation": valuation,
        "verdict": rule["verdicts"][verdict_key],
        "verdict_code": verdict_key,
        "rating": rating,
        "review_flags": flags,
    }


def screening_checkup(intake: Dict[str, Any], snapshots: Dict[str, Dict[str, Any]], params: Dict[str, Any]) -> Dict[str, Any]:
    """日报“初筛入选·估值体检”一节：逐只说明趋势与估值是否一致，并如实列出未入选原因与待补财报。"""
    market = intake["market"]
    items = [screening_checkup_item(p, snapshots.get(p["ticker"]), market, params) for p in intake["selected"]]
    counts = Counter(i["verdict_code"] for i in items)
    parts = [f"{label} {counts[key]} 只" for key, label in (
        ("BUY", "趋势与估值一致"), ("HOLD", "估值不便宜"), ("REDUCE", "超出乐观情景"), ("DEBT_STRAINED", STRAIN_LABEL_ZH), ("RELATIVE", "亏损期无价格区间"),
        ("NO_VALUATION", "暂无估值"), ("NEEDS_FILING", "缺官方财报")) if counts[key]]
    skipped = intake.get("skipped") or {}
    return {
        "trading_date": intake["trading_date"],
        "summary": (f"{PROGRAM_TAG}当日初筛入选 {len(items)} 只：{'、'.join(parts) or '无'}。"
                    + (f"未入选：{'、'.join(f'{k} {v} 只' for k, v in skipped.items())}。" if skipped else "")
                    + "趋势判断只用价格与成交量，估值只用官方财报；两者结论不同时如实并列，不替你取舍。"),
        "items": items,
        "needs_filing": intake.get("needs_filing") or [],
        "skipped": skipped,
    }


# ---------------------------------------------------------------------------
# 组装日报输入
# ---------------------------------------------------------------------------

def _quote_text(quotes: Dict[str, Dict[str, Any]], code: str, unit: str = "", label: str = "") -> str:
    q = quotes.get(code)
    if not q or q.get("price") is None:
        return NO_SOURCE
    return f"{q['price']:,}{unit}（{_pct(q.get('change_percent'))}{'，' + label if label else ''}，{q.get('timestamp_iso')}）"


def breadth(close: Optional[Dict[str, Any]]) -> Optional[Tuple[int, int, int]]:
    if not close:
        return None
    up = down = flat = 0
    for row in close["closes"].values():
        prev = row.get("previous_close")
        if not prev:
            continue
        if row["close"] > prev:
            up += 1
        elif row["close"] < prev:
            down += 1
        else:
            flat += 1
    return up, down, flat


def build_briefing_input(
    market: str,
    day: str,
    *,
    inputs: Dict[str, Any],
    quotes: Dict[str, Dict[str, Any]],
    news: List[Dict[str, Any]],
    macro: Optional[Dict[str, MacroReading]] = None,
    params: Optional[Dict[str, Any]] = None,
    intake: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """按 schemas/daily_briefing.schema.json 生成一份日报输入；tracked_valuations 只入账、不渲染。

    intake（scripts/screening_intake.py 的当日入选名单）存在时，另出“初筛入选·估值体检”一节（screening_checkup），
    有三情景价格且财报来自官方的入选公司记入 screening_valuations，与推荐卡同口径入账、标为初筛入选。
    """
    params = params or load_params()
    trends = trend_status(inputs["screening"], market)
    intake_tickers = set((intake or {}).get("has_filing") or [])
    intake_snaps: Dict[str, Dict[str, Any]] = {}

    cards, tracked, excluded, unverified = [], [], {}, []
    for snap in inputs["snapshots"]:
        if snap.get("status") != "VALUED" or snap.get("trading_date") != day or not snap["quote"].get("source_file"):
            continue
        if snap["ticker"] in intake_tickers:
            intake_snaps[snap["ticker"]] = snap
            continue
        if not (snap["valuation"].get("valuation_corridor") or {}).get("base_fair_value"):
            excluded[snap["ticker"]] = f"估值方式 {snap['valuation'].get('valuation_model_zh') or snap['valuation'].get('valuation_mode')} 没有三情景价格，不入账"
            continue
        if not is_official_filing(snap["valuation"]["underlying_facts"].get("filing_provenance")):
            excluded[snap["ticker"]] = f"{UNVERIFIED_FILING_REASON}，估值不入账"
            unverified.append(snap["ticker"])
            continue
        card = valuation_card(snap, params, trends.get(snap["ticker"]))
        reason = card_exclusion(snap, card, params)
        (cards if reason is None else tracked).append(card)
        if reason:
            excluded[snap["ticker"]] = reason
    cards.sort(key=lambda c: -c["_margin_of_safety_pct"])
    tracked.extend(cards[params["cards"]["max_cards"]:])
    cards = cards[:params["cards"]["max_cards"]]
    tracked.sort(key=lambda c: c["ticker"])
    screening_cards = []
    for pick in (intake or {}).get("selected") or []:
        snap = intake_snaps.get(pick["ticker"])
        if (snap and (snap["valuation"].get("valuation_corridor") or {}).get("base_fair_value")
                and is_official_filing(snap["valuation"]["underlying_facts"].get("filing_provenance"))):
            card = valuation_card(snap, params, f"初筛{pick['stage_zh']}")
            card["tactical_action"] = SCREENING_TAG + card["tactical_action"]
            screening_cards.append(card)
    for card in cards + tracked + screening_cards:
        card.pop("_margin_of_safety_pct")
        card.pop("_safe_entry")

    vix = quotes.get("^VIX")
    tnx = quotes.get("^TNX")
    adv = breadth(inputs["close"])
    cal = inputs["calibration"]
    index_parts = [f"{label} {_pct((quotes.get(code) or {}).get('change_percent'))}" for code, label in INDEX_LINE[market] if quotes.get(code)]
    breadth_text = f"全市场 {adv[0]:,} 只上涨、{adv[1]:,} 只下跌、{adv[2]:,} 只平盘" if adv else "全市场涨跌家数暂缺"
    if cal and cal.get("status") == "SOLVED":
        valuation_text = (f"按 {cal['constituents']} 家官方财报公司反推，市场隐含风险溢价 {cal['implied_erp'] * 100:.2f}%，"
                          f"整体估值比长期常规水平高 {cal['market_premium_over_long_run_pct']:.1f}%")
    else:
        valuation_text = "官方财报样本不足，未反推市场整体估值，估值按长期常规风险溢价计算"
    vix_text = f"VIX {vix['price']}（{vix_level(vix['price'], params)}）" if vix else "VIX 暂缺"
    card_text = "、".join(f"{c['ticker']}" for c in cards) or "无（没有同时满足官方财报、接近安全买入价等条件的公司）"
    summary = (
        f"{PROGRAM_TAG}{MARKET_NAME[market]} {day} 收盘：{'，'.join(index_parts) or '指数行情暂缺'}；{breadth_text}；{vix_text}。"
        f"估值面：{valuation_text}。今日推荐 {len(cards)} 只：{card_text}；"
        f"另有 {len(tracked)} 只核心股票的估值一并记入预测账本，{params['settlement']['horizon_trading_days']} 个交易日后自动对账。"
        + (f"{len(unverified)} 只（{'、'.join(sorted(unverified))}）财报未经官方来源核实，估值不入账。" if unverified else "")
        + (f"当日初筛入选 {len(intake['selected'])} 只，其中 {len(screening_cards)} 只的估值记入账本并标为初筛入选，"
           "趋势与估值的对照见“初筛入选·估值体检”。" if intake else "")
        + "本段由程序按规则生成，未做主观判断；数字均来自本地当日归档。"
    )

    data = {
        "header": {"report_date": day, "market": market, "market_name_zh": MARKET_NAME[market]},
        "macro_and_liquidity": {
            **macro_fields(market, day, macro or {}, tnx),
            "dxy_index": _quote_text(quotes, "DXY"),
            "usd_jpy_rate": _quote_text(quotes, "USDJPY"),
        },
        "market_sentiment_and_options": {
            "vix_index": _quote_text(quotes, "^VIX", label=vix_level(vix["price"], params) if vix else ""),
            "fear_greed_gauge": NO_SOURCE,
            "capital_flow_summary": f"{PROGRAM_TAG}资金流向{NO_SOURCE}；以涨跌家数代替观察市场宽度：{breadth_text}。",
            **options_fields(market, day, macro or {}),
        },
        "market_moving_news": [
            {"headline": n["title"], "impact_analysis": f"{PROGRAM_TAG}{n['impact'] or ''}（已核实官方来源：{n['url']}；未逐条评估对个股的影响）"}
            for n in news
        ] or [{"headline": "当日无已核实的官方重大事件", "impact_analysis": f"{PROGRAM_TAG}事件雷达在统计窗口内没有已核实的官方事件。"}],
        "ai_executive_summary": summary,
        "recommended_stocks": cards,
        "tracked_valuations": tracked,
        **({"screening_checkup": screening_checkup(intake, intake_snaps, params),
            "screening_valuations": screening_cards} if intake else {}),
        "generation": {
            "generator": "scripts/daily_briefing_input.py",
            "params_version": params["version"],
            "card_exclusions": excluded,
            "calibration_status": cal.get("status") if cal else None,
        },
    }
    return data


def resolve_briefing_input_path(path: Path) -> Path:
    """有效原件固定沿用，旧版损坏原件由同日追加的恢复件接替。"""
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return path
    except (json.JSONDecodeError, UnicodeDecodeError):
        payload = None
    if isinstance(payload, dict):
        return path
    return path.parent / ".recovered" / path.name


def write_once(path: Path, payload: Dict[str, Any]) -> bool:
    """先写完并同步临时文件，再原子创建目标，保留并发写入者的第一份完整输入。"""
    if path.exists():
        return False
    serialized = json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8")
    path.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(prefix=".briefing-", dir=path.parent) as directory:
        staged = Path(directory) / path.name
        with staged.open("wb") as stream:
            stream.write(serialized)
            stream.flush()
            os.fsync(stream.fileno())
        try:
            # Windows 重命名拒绝已有目标；POSIX 以硬链接原子创建同一文件的新名称。
            if os.name == "nt":
                staged.rename(path)
            else:
                os.link(staged, path)
        except FileExistsError:
            return False
    return True


def publish_daily_briefing(
    market: str,
    day: str,
    *,
    svc: Any,
    data_dir: Path,
    now: Optional[datetime] = None,
    archive_db: Path = PROJECT_ROOT / ".cache" / "terminal" / "queue.sqlite3",
    run_pipeline: Any = None,
    intake: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """生成（或复用）当日日报输入，再交给日报流水线校验价格出处、记入预测账本并渲染。

    intake 为当日初筛入选名单（scripts/screening_intake.run_intake），入选公司的快照一并读入；同一交易日日报只生成一次。
    """
    from scripts.market_close_pipeline import snapshot_tickers

    if run_pipeline is None:
        from scripts.cloud_daily_pipeline import run_pipeline
    now = now or datetime.now(timezone.utc)
    params = load_params()
    path = resolve_briefing_input_path(Path(data_dir) / "briefings" / day / f"{market}_briefing_input.json")
    created = False
    if not path.is_file():
        quotes, _as_of = svc._read_latest_raw_quotes()
        payload = build_briefing_input(
            market, day,
            inputs=load_day_inputs(Path(data_dir), market, day, snapshot_tickers(market) + list((intake or {}).get("has_filing") or [])),
            quotes=quotes,
            news=load_official_news(Path(data_dir) / "ledger" / "event_radar.sqlite3", now, params["news"], market),
            macro=load_macro_snapshot(archive_db, as_of_day=day),
            params=params,
            intake=intake,
        )
        created = write_once(path, payload)
    payload = json.loads(path.read_text(encoding="utf-8"))
    receipt = run_pipeline(market, day, input_dir=path.parent, current_time_iso=now.isoformat())
    return {
        "input_file": path.relative_to(PROJECT_ROOT).as_posix() if path.is_relative_to(PROJECT_ROOT) else str(path),
        "input_created": created,
        "cards": [c["ticker"] for c in payload["recommended_stocks"]],
        "tracked": len(payload.get("tracked_valuations") or []),
        "screening_valuations": [c["ticker"] for c in payload.get("screening_valuations") or []],
        "ledger_entries": len(receipt.get("ledger_entries") or []),
        "status": receipt.get("status"),
        "artifacts": receipt.get("artifacts_generated"),
    }
