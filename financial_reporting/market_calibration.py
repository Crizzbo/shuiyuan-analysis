"""每日市场校准：反推市场整体要求的回报率，并给出各行业贝塔收缩目标。

为什么需要：个股估值的“中性公允价”若沿用教科书式固定风险溢价，在高利率、高估值环境里
会把六七成股票都判成透支，失去选股区分度。改为每天从全市场价格反推“市场整体正在要求的回报”，
中性价就衡量“相对市场的贵贱”；保守底价仍用长期常规回报，两种视角同时保留。

存放：data/snapshots/market_calibration/<交易日>/<市场>__<生成时间>.json，只追加、不覆盖。
估值读取：取不晚于当前行情交易日、且在 max_age_days 天以内的最新一份；没有就明示改用长期常规回报。
"""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple
from statistics import median

from financial_core.engines.market_calibration_math import (
    BetaEstimate,
    BetaPrior,
    CapitalLeg,
    CashFlowStream,
    aggregate_value,
    build_beta_priors,
    enterprise_return_from_equity_return,
    equity_return_from_enterprise_return,
    solve_implied_return,
)
from financial_core.engines.valuation_params import load_valuation_params, valuation_params_version
from finance_tools.governance_and_pipeline.append_only_store import write_append_only
from financial_reporting.analysis_snapshot import quote_trading_date

# v2：反推出的整家公司回报先按市值与负债权重换成股东回报，再减无风险利率得到风险溢价。
# v1 直接拿整家公司回报减无风险利率，把债务的低成本摊进了股东溢价，溢价偏低、估值偏高；v1 文件不再提供溢价。
SCHEMA = "market_calibration.v2"


def calibration_root(data_dir: Path) -> Path:
    return Path(data_dir) / "snapshots" / "market_calibration"


def build_market_calibration(svc: Any, market: str) -> Dict[str, Any]:
    """用该市场全部有效行情的成分股生成校准内容（不落盘）。"""
    from financial_reporting.terminal_mixins._common import resolve_empirical_risk_profile, sec_primary_listing

    params = load_valuation_params()
    mi = params["market_implied"]
    shrink = params["cost_of_capital"]["beta_shrinkage"]
    quotes_map, as_of_iso = svc._read_latest_raw_quotes()
    members = {t: q for t, q in quotes_map.items() if q.get("is_valid") and q.get("market") == market}
    # 同一家公司的优先股、票据、其他股份类别与场外重复挂牌共用母公司现金流，只按主交易代码计一次
    primary = sec_primary_listing(Path(svc.data_dir)) if market == "US" else {}
    secondary = sorted(t for t in members if primary.get(t, t) != t)
    for t in secondary:
        members.pop(t)

    streams: List[CashFlowStream] = []
    legs: List[CapitalLeg] = []
    betas: Dict[str, List[BetaEstimate]] = defaultdict(list)
    debt_to_equity: Dict[str, List[float]] = defaultdict(list)
    rates: List[float] = []
    trading_date = calibration_trading_date(members.values(), market)
    admitted = frozenset(mi["admitted_filing_provenances"])
    apply_cap = bool(mi.get("apply_terminal_reinvestment_cap"))
    unofficial = 0
    for ticker in sorted(members):
        code, env = svc.auto_calculate_company_valuation(ticker, quotes_map=quotes_map, as_of_iso=as_of_iso, skip_ledger_verify=True)
        if code != 200 or not env.get("ok"):
            continue
        data = env["data"]
        risk = resolve_empirical_risk_profile(svc, ticker, market)
        if risk.get("raw_beta") is not None:
            betas[str(data.get("industry_id") or "")].append(
                BetaEstimate(raw=risk["raw_beta"], standard_error=risk["raw_beta_se"], observations=risk["matched_days"])
            )
            facts = data.get("underlying_facts") or {}
            if facts.get("market_equity") and facts.get("market_equity") > 0 and facts.get("market_debt") is not None:
                debt_to_equity[str(data.get("industry_id") or "")].append(
                    max(0.0, float(facts["market_debt"])) / float(facts["market_equity"])
                )
        stream, reason = constituent_stream(data, admitted, apply_reinvestment_cap=apply_cap)
        if stream is None:
            if reason == "UNOFFICIAL_FILING":
                unofficial += 1
            continue
        leg = constituent_leg(data)
        if leg is None:
            continue
        streams.append(stream)
        legs.append(leg)
        rates.append(float(data["underlying_facts"]["risk_free_rate"]))

    priors, market_prior = build_beta_priors(
        betas, min_members=shrink["industry_min_members"], market_mean=shrink["market_mean"],
        min_variance=shrink["min_prior_variance"], debt_to_equity_by_group=debt_to_equity,
    )
    risk_free = median(rates) if rates else None
    implied = None
    implied_equity = None
    status = "INSUFFICIENT_CONSTITUENTS"
    if len(streams) >= mi["min_constituents"] and risk_free is not None:
        lo, hi = mi["solve_bounds"]
        # 下限必须高于所有成分股的永续增速，否则终值公式无意义
        lo = max(lo, max(s.terminal_growth for s in streams) + 0.001)
        implied = solve_implied_return(streams, lower=lo, upper=hi)
        status = "SOLVED" if implied is not None else "NO_SOLUTION"
    if implied is not None:
        # 反推的是整家公司（股东 + 债权人）的回报，换成股东回报后才是风险溢价的口径
        implied_equity = equity_return_from_enterprise_return(implied, legs)
        if implied_equity is None:
            status = "NO_SOLUTION"
    implied_erp = (implied_equity - risk_free) if implied_equity is not None else None
    if implied_erp is not None and not (mi["erp_bounds"][0] <= implied_erp <= mi["erp_bounds"][1]):
        status = "OUT_OF_BOUNDS"

    long_run_erp = params["cost_of_capital"]["equity_risk_premium"]["normal"]
    market_gap = None
    if streams and risk_free is not None:
        # 长期常规溢价是股东口径，折现整家公司的现金流前先换成同一组权重下的整体回报
        long_run_rate = enterprise_return_from_equity_return(risk_free + long_run_erp, legs) or (risk_free + long_run_erp)
        value_long_run = aggregate_value(streams, long_run_rate)
        market_gap = sum(s.enterprise_value for s in streams) / value_long_run - 1.0

    payload = {
        "schema": SCHEMA,
        "market": market,
        "trading_date": trading_date,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "valuation_params_version": valuation_params_version(),
        "status": status,
        "constituents": len(streams),
        "admitted_filing_provenances": sorted(admitted),
        # 估值可用、但三表不是官方底账而未计入反推的公司数
        "excluded_unofficial_filings": unofficial,
        # 同一家公司的非主交易代码（优先股、票据、其他股份类别、场外重复挂牌），未计入反推
        "excluded_secondary_listings": len(secondary),
        # 是否按个股估值同一规则给终值现金流设永续期再投资上限（参数 market_implied.apply_terminal_reinvestment_cap）
        "terminal_reinvestment_cap_applied": apply_cap,
        "constituents_with_reinvestment_cap": sum(1 for s in streams if s.final_year_nopat is not None),
        "risk_free_rate": risk_free,
        # implied_return：整家公司回报；implied_equity_return：换算后的股东回报；implied_erp 由后者减无风险利率
        "implied_return": implied,
        "implied_equity_return": implied_equity,
        "implied_erp": implied_erp,
        "aggregate_debt_weight": (
            round(sum(l.market_debt for l in legs) / sum(l.market_equity + l.market_debt for l in legs), 4) if legs else None
        ),
        "long_run_erp": long_run_erp,
        "market_premium_over_long_run_pct": round(market_gap * 100.0, 1) if market_gap is not None else None,
        "beta_priors": {
            "market": _prior_dict(market_prior),
            "industries": {k: _prior_dict(v) for k, v in sorted(priors.items())},
        },
    }
    return payload


def calibration_trading_date(quotes: Iterable[Dict[str, Any]], market: str) -> Optional[str]:
    """校准所属交易日：该市场多数有效行情所在的交易日（并列取较晚者）。

    取全部行情而非只取计入反推的公司，没有公司可计入时也能落一份“样本不足”的记录；
    取多数而非最晚，避免 24 小时交易的美元指数等个别行情把日期带到下一天。
    """
    counts = Counter(day for day in (quote_trading_date(q, market) for q in quotes) if day)
    return max(counts, key=lambda day: (counts[day], day)) if counts else None


def constituent_stream(
    data: Dict[str, Any], admitted: frozenset, *, apply_reinvestment_cap: bool = False,
) -> Tuple[Optional[CashFlowStream], Optional[str]]:
    """一家公司能否计入市场反推：须为现金流折现估值、有净负债、末年现金流为正，且三表来自官方底账。

    apply_reinvestment_cap 为 True 且该公司中性情景用了永续期再投资上限时，带上末年税后营业利润
    与现有投入资本回报率，反推时按每个试算折现率重算上限，与个股估值同一口径。
    返回 (现金流, None)，或 (None, 不计入原因)。
    """
    facts = data.get("underlying_facts") or {}
    base = (data.get("valuation_corridor") or {}).get("base_fair_value") or {}
    forecast = base.get("forecast") or []
    if data.get("valuation_model") != "MULTISTAGE_FCFF_DCF" or facts.get("net_debt") is None or not forecast:
        return None, "NOT_DCF"
    cash_flows = tuple(float(row["cash_flow"]) for row in forecast)
    if cash_flows[-1] <= 0:
        return None, "NEGATIVE_TERMINAL_CASH_FLOW"
    if facts.get("filing_provenance") not in admitted:
        return None, "UNOFFICIAL_FILING"
    nopat = roc = None
    reinvest = base.get("terminal_reinvestment") if apply_reinvestment_cap else None
    if reinvest and reinvest.get("final_year_nopat") is not None:
        nopat = float(reinvest["final_year_nopat"])
        if reinvest.get("existing_return_on_capital_pct") is not None:
            roc = float(reinvest["existing_return_on_capital_pct"]) / 100.0
    return CashFlowStream(
        cash_flows=cash_flows,
        terminal_growth=float(base["terminal_growth_pct"]) / 100.0,
        enterprise_value=float(facts["market_equity"]) + float(facts["net_debt"]),
        final_year_nopat=nopat,
        return_on_capital=roc,
    ), None


def constituent_leg(data: Dict[str, Any]) -> Optional[CapitalLeg]:
    """一家公司估值时资本成本用的市值、有息负债与税后债务成本；缺任何一项返回 None。"""
    facts = data.get("underlying_facts") or {}
    wacc = data.get("capital_cost_wacc") or {}
    equity, debt, kd_pct = facts.get("market_equity"), facts.get("market_debt"), wacc.get("after_tax_cost_of_debt_pct")
    if equity is None or debt is None or kd_pct is None or float(equity) <= 0:
        return None
    return CapitalLeg(market_equity=float(equity), market_debt=max(0.0, float(debt)), after_tax_cost_of_debt=float(kd_pct) / 100.0)


def _prior_dict(prior: BetaPrior) -> Dict[str, Any]:
    row = {"mean": round(prior.mean, 4), "variance": round(prior.variance, 5), "members": prior.members, "scope": prior.scope}
    if prior.debt_to_equity is not None:
        row["debt_to_equity"] = round(prior.debt_to_equity, 4)
    return row


def write_calibration(data_dir: Path, payload: Dict[str, Any]) -> Path:
    if not payload.get("trading_date"):
        raise ValueError(f"{payload['market']} 市场没有可用的当日行情，不生成市场校准")
    return write_append_only(calibration_root(data_dir), payload["trading_date"], payload["market"], payload)


def load_latest_calibration(data_dir: Path, market: str, as_of_day: Optional[str]) -> Optional[Dict[str, Any]]:
    """不晚于 as_of_day、且在有效天数内的最新一份校准；没有返回 None。"""
    import json

    root = calibration_root(data_dir)
    if not as_of_day or not root.is_dir():
        return None
    files = sorted(
        (p for p in root.glob(f"*/{market}__*.json") if p.parent.name <= as_of_day),
        key=lambda p: (p.parent.name, p.name),
    )
    if not files:
        return None
    max_age = load_valuation_params()["market_implied"]["max_age_days"]
    if (date.fromisoformat(as_of_day) - date.fromisoformat(files[-1].parent.name)).days > max_age:
        return None
    payload = json.loads(files[-1].read_text(encoding="utf-8"))
    payload["calibration_file"] = files[-1].relative_to(Path(data_dir).parent).as_posix()
    return payload


def beta_prior_for(calibration: Optional[Dict[str, Any]], industry_id: str) -> BetaPrior:
    """行业收缩目标：优先当日校准中的行业值，其次全市场值；都没有时用参数文件默认值。"""
    if calibration:
        priors = calibration.get("beta_priors") or {}
        row = (priors.get("industries") or {}).get(industry_id) or priors.get("market")
        if row:
            return BetaPrior(mean=row["mean"], variance=row["variance"], members=row["members"], scope=row["scope"],
                             debt_to_equity=row.get("debt_to_equity"))
    shrink = load_valuation_params()["cost_of_capital"]["beta_shrinkage"]
    return BetaPrior(mean=shrink["market_mean"], variance=shrink["default_prior_variance"], members=0, scope="DEFAULT")


def usable_implied_erp(calibration: Optional[Dict[str, Any]]) -> Optional[float]:
    """校准状态为 SOLVED 时返回市场隐含风险溢价，否则 None（调用方改用长期常规值并明示）。"""
    if (calibration and calibration.get("schema") == SCHEMA and calibration.get("status") == "SOLVED"
            and calibration.get("implied_erp") is not None):
        return float(calibration["implied_erp"])
    return None


def fear_index_reading(quotes_map: Dict[str, Any]) -> Optional[float]:
    """行情里的恐慌指数读数；没有时返回 None，由取值规则明示，不用常数顶替。"""
    quote = quotes_map.get("^VIX") or {}
    value = quote.get("price") or quote.get("raw_price")
    return float(value) if value else None


def usd_market_cap_for_size_tier(
    market_cap: float, market: str, quotes_map: Dict[str, Any],
) -> Tuple[float, Optional[str]]:
    """把市值折成美元，用于判断小盘流动性溢价档位。

    日股需要美元兑日元汇率；行情缺失或读数明显不合理时改用参数文件里的参考汇率，并返回一句说明供估值结果披露。
    """
    if market != "JP":
        return market_cap, None
    coc = load_valuation_params()["cost_of_capital"]
    quote = quotes_map.get("USDJPY") or {}
    try:
        live = float(quote.get("price") or quote.get("raw_price") or 0.0)
    except (TypeError, ValueError):
        live = 0.0
    if live > coc["usdjpy_sanity_min"]:
        return market_cap / live, None
    reference = coc["usdjpy_when_missing"]
    return market_cap / reference, (
        f"美元兑日元行情缺失：市值按参数文件里的参考汇率 {reference:.0f} 折算美元，仅用于判断小盘流动性溢价档位"
    )


@dataclass(frozen=True)
class CostOfCapitalChoice:
    """贝塔与风险溢价的取值及来源说明；估值与模型套件共用，保证两处资本成本一致。"""

    beta: float
    beta_basis: str
    beta_basis_zh: str
    base_erp: float  # 中性价：市场隐含（取不到时为长期常规），已含小盘溢价
    long_run_erp: float  # 保守价：长期常规，已含小盘溢价
    erp_basis: str  # MARKET_IMPLIED / LONG_RUN
    erp_basis_zh: str
    calibration: Optional[Dict[str, Any]]
    notices: List[str]
    # 永续阶段贝塔：有行业贝塔时取它向 1 回归后的值（有无日线同一口径），否则取市场整体贝塔按本公司负债换算后的值；
    # 没有负债与税率输入时为 None（调用方用参数文件 mature_beta）
    mature_beta: Optional[float] = None


def resolve_cost_of_capital_choice(
    svc: Any,
    *,
    ticker: str,
    market: str,
    industry_id: str,
    quote: Dict[str, Any],
    raw_vix: Optional[float],
    small_cap_add: float = 0.0,
    adj_beta: Optional[float] = None,
    preloaded_bars: Optional[List[Dict[str, Any]]] = None,
    debt_to_equity: Optional[float] = None,
    tax_rate: Optional[float] = None,
) -> CostOfCapitalChoice:
    """debt_to_equity（有息负债/市值）与 tax_rate 都给出时，收缩目标按本公司负债重新加杠杆
    （cost_of_capital.beta_shrinkage.relever）；实测回归贝塔本身已含本公司杠杆，不再调整。
    回归目标为 1（relever.relever_reversion_target 为 true 时按本公司负债放大）；行业有贝塔时，
    有无日线都向同一行业贝塔收缩，永续期贝塔取它向 1 回归后的值（industry_asset_beta.apply_to_measured）。"""
    from financial_core.engines.market_calibration_math import BetaPrior as _Prior, relever_beta, shrink_beta
    from financial_reporting.terminal_mixins._common import resolve_empirical_risk_profile

    coc = load_valuation_params()["cost_of_capital"]
    erp = coc["equity_risk_premium"]
    notices: List[str] = []
    if raw_vix is None:
        # 没有恐慌指数读数就无从判断是否处于高波动期：按常态档计，并在结果里明说
        long_run = erp["normal"]
        notices.append(
            f"恐慌指数行情缺失：长期常规风险溢价按常态档 {erp['normal'] * 100:.1f}% 计，未判断是否需要按高波动期上调"
        )
    else:
        long_run = erp["high_vix"] if raw_vix >= erp["high_vix_threshold"] else erp["normal"]
    calibration = load_latest_calibration(svc.data_dir, market, quote_trading_date(quote, market))
    implied = usable_implied_erp(calibration)
    if implied is not None:
        erp_basis_zh = f"市场隐含回报反推 {implied * 100:.2f}%（{calibration['trading_date']}，{calibration['constituents']} 家官方财报成分股）"
    elif calibration and calibration.get("schema") != SCHEMA:
        erp_basis_zh = (
            f"长期常规 {long_run * 100:.1f}%（{calibration.get('trading_date')} 的市场反推按旧算法生成，"
            f"把债务成本也算进了股东溢价，需重新生成一次市场校准后才采用）"
        )
    elif calibration and calibration.get("status") == "INSUFFICIENT_CONSTITUENTS":
        erp_basis_zh = (
            f"长期常规 {long_run * 100:.1f}%（{calibration['trading_date']} 市场反推样本不足："
            f"官方财报成分股 {calibration['constituents']} 家，需至少 {load_valuation_params()['market_implied']['min_constituents']} 家）"
        )
    else:
        erp_basis_zh = f"长期常规 {long_run * 100:.1f}%（当日未取得可用的市场隐含回报）"

    risk = resolve_empirical_risk_profile(svc, ticker, market, preloaded_bars=preloaded_bars)
    prior = beta_prior_for(calibration, industry_id)
    prior_zh = {"INDUSTRY": f"行业（{industry_id}，{prior.members} 家）", "MARKET": "全市场", "DEFAULT": "全市场默认"}[prior.scope]
    rel = coc["beta_shrinkage"]["relever"]
    # 银行、保险的负债是经营原料（存款、保单准备金），不是融资杠杆，不按负债换算贝塔
    relevered = (rel["enabled"] and debt_to_equity is not None and tax_rate is not None
                 and industry_id not in rel["exempt_industries"])
    # 全市场参考负债水平：优先用当日校准成分股的合计有息负债/合计市值（风险溢价就是按这个组合反推的，市场贝塔 1 对应它的杠杆），
    # 没有校准时用参数文件的参考值
    agg_w = (calibration or {}).get("aggregate_debt_weight")
    market_de = agg_w / (1.0 - agg_w) if isinstance(agg_w, (int, float)) and 0.0 <= agg_w < 1.0 else rel["market_debt_to_equity"][market]
    shrink_cfg = coc["beta_shrinkage"]
    asset_cfg = shrink_cfg["industry_asset_beta"]
    # 回归目标：2026-12-14.12 起按 1（Blume 的经验规律本身就是“股权贝塔向 1 靠拢”，与没有行情时的行业贝塔同一口径）；
    # relever.relever_reversion_target 为 true 时恢复旧口径（市场贝塔 1 按本公司负债放大，高负债公司会被拉向 1.6 以上）
    target = (
        relever_beta(1.0, from_debt_to_equity=market_de, to_debt_to_equity=debt_to_equity, tax_rate=tax_rate)
        if relevered and rel.get("relever_reversion_target", True) else shrink_cfg["market_mean"]
    )
    mature_beta = (
        relever_beta(coc["mature_beta"], from_debt_to_equity=market_de, to_debt_to_equity=debt_to_equity, tax_rate=tax_rate)
        if relevered else None
    )
    estimate = (
        BetaEstimate(raw=risk["raw_beta"], standard_error=risk["raw_beta_se"], observations=risk["matched_days"])
        if risk.get("raw_beta") is not None else None
    )
    # 没有自身日线回归贝塔时按行业平均（cost_of_capital.beta_shrinkage.industry_asset_beta）：
    # 全市场平均按本公司负债放大会把高负债低风险行业（公用事业、电信）抬到 1.6 以上。
    # 有实测贝塔时（industry_asset_beta.apply_to_measured），收缩目标与永续期贝塔也取这个行业贝塔
    industry_anchor = None
    if adj_beta is None and relevered and (estimate is None or asset_cfg.get("apply_to_measured", False)):
        asset_table = asset_cfg["by_industry"]
        if prior.scope == "INDUSTRY" and prior.debt_to_equity is not None:
            industry_anchor = (
                relever_beta(prior.mean, from_debt_to_equity=prior.debt_to_equity, to_debt_to_equity=debt_to_equity, tax_rate=tax_rate),
                "INDUSTRY_PRIOR",
                f"{prior_zh}实测平均 {prior.mean:.2f}",
            )
        elif industry_id in asset_table:
            unlevered = float(asset_table[industry_id])
            industry_anchor = (
                relever_beta(unlevered, from_debt_to_equity=0.0, to_debt_to_equity=debt_to_equity, tax_rate=tax_rate),
                "INDUSTRY_ASSET_PRIOR",
                f"行业（{industry_id}）去杠杆贝塔 {unlevered:.2f}（Damodaran 美国行业数据）",
            )
    lo, hi = shrink_cfg["final_bounds"]
    reversion = shrink_cfg["mean_reversion_weight"]
    anchor_pulled = None
    if industry_anchor is not None:
        # 与实测贝塔同样向 1 回归 mean_reversion_weight（三分之一）：低贝塔按公式算出的回报要求往往低于市场实际要求
        anchor_pulled = (1.0 - reversion) * industry_anchor[0] + reversion * shrink_cfg["market_mean"]
    if adj_beta is not None:
        beta, basis, basis_zh = adj_beta, "USER_CUSTOM_BETA", "用户自定义压力测试 Beta"
    elif industry_anchor is not None and estimate is None:
        anchor_beta, basis, source_zh = industry_anchor
        pulled = anchor_pulled
        beta = round(max(lo, min(hi, pulled)), 4)
        mature_beta = beta  # 没有自身数据时永续期也按同一贝塔
        basis_zh = (
            f"日线重合样本不足 30 日 · 采用{source_zh}，按本公司有息负债/市值 {debt_to_equity * 100:.0f}% 换算杠杆为 "
            f"{anchor_beta:.2f}，再向 1 回归 {reversion:.0%} 得 {pulled:.2f}"
        )
        if beta != round(pulled, 4):
            notices.append(f"贝塔合理区间保护：行业贝塔回归后 {pulled:.2f} 超出 {lo}~{hi}，按 {beta:.2f} 计")
    else:
        prior_used = prior
        prior_used_zh = f"{prior_zh}平均"
        prior_scope = prior.scope
        relever_zh = ""
        if industry_anchor is not None:
            # 收缩目标取行业贝塔（行业实测平均或行业去杠杆贝塔，已按本公司负债换算），
            # 永续期贝塔取没有行情时的同一行业贝塔（已向 1 回归），不再用全市场平均按本公司负债放大
            prior_used = _Prior(mean=industry_anchor[0], variance=prior.variance, members=prior.members,
                                scope=prior.scope, debt_to_equity=debt_to_equity)
            if industry_anchor[1] == "INDUSTRY_ASSET_PRIOR":
                prior_scope = "INDUSTRY_ASSET"
                prior_used_zh = f"行业（{industry_id}）贝塔"
            mature_beta = round(max(lo, min(hi, anchor_pulled)), 4)
            relever_zh = f"（按本公司有息负债/市值 {debt_to_equity * 100:.0f}% 换算杠杆；永续期按行业贝塔 {mature_beta:.2f}）"
        elif relevered:
            # 行业平均在行业负债中位数下测得；全市场与默认平均（=1）按全市场参考负债水平；旧校准缺行业负债时不换算行业平均
            prior_de = prior.debt_to_equity if prior.scope == "INDUSTRY" else market_de
            if prior_de is not None:
                prior_used = _Prior(
                    mean=relever_beta(prior.mean, from_debt_to_equity=prior_de, to_debt_to_equity=debt_to_equity, tax_rate=tax_rate),
                    variance=prior.variance, members=prior.members, scope=prior.scope, debt_to_equity=debt_to_equity,
                )
            relever_zh = f"（按本公司有息负债/市值 {debt_to_equity * 100:.0f}% 换算杠杆）"
        shrunk, weight = shrink_beta(
            estimate, prior_used, mean_reversion=coc["beta_shrinkage"]["mean_reversion_weight"], reversion_target=target,
        )
        lo, hi = coc["beta_shrinkage"]["final_bounds"]
        beta = round(max(lo, min(hi, shrunk)), 4)
        if estimate is not None:
            basis = f"SHRUNK_TO_{prior_scope}"
            basis_zh = (
                f"相对 {risk['benchmark_symbol']} 实测 {estimate.observations} 日回归 {estimate.raw:.2f}"
                f"（可信度权重 {weight:.0%}），向{prior_used_zh} {prior_used.mean:.2f} 收缩，再向 {target:.2f} 回归{relever_zh}"
            )
        else:
            basis = f"{prior_scope}_PRIOR"
            basis_zh = f"日线重合样本不足 30 日 · 采用{prior_used_zh}贝塔 {prior_used.mean:.2f}，再向 {target:.2f} 回归{relever_zh}"
        if beta != round(shrunk, 4):
            notices.append(f"贝塔合理区间保护：收缩后贝塔 {shrunk:.2f} 超出 {lo}~{hi}，按 {beta:.2f} 计")
    return CostOfCapitalChoice(
        beta=beta,
        beta_basis=basis,
        beta_basis_zh=basis_zh,
        base_erp=(implied if implied is not None else long_run) + small_cap_add,
        long_run_erp=long_run + small_cap_add,
        erp_basis="MARKET_IMPLIED" if implied is not None else "LONG_RUN",
        erp_basis_zh=erp_basis_zh,
        calibration=calibration,
        notices=notices,
        mature_beta=mature_beta,
    )
