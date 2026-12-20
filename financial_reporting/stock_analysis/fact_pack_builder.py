# -*- coding: utf-8 -*-
"""事实包组装：把一只股票的身份、行情、日线、财报、消息、利率、估值读出来，交给主干。

本模块是新主干与现有取数代码之间唯一的衔接处，只读不写。取数仍调用终端服务现有的读取函数
（行情目录、日线归档、官方财报底账、事件库、官方利率归档、估值结果）；采集与存储重做后，
只需替换这里的读取调用，主干与页面不受影响。
格式清洗与量级核对在这里做一次，主干内部信任事实包，不再重复检查。
"""

from __future__ import annotations

import re
from dataclasses import replace
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

from financial_core.engines.company_facts_normalizer import (
    NormalizedCompanyFacts, build_normalized_company_facts, registered_us_split_terms,
)
from financial_core.engines.event_radar.source_registry import load_registry
from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
from financial_core.engines.knowledge_repository import KnowledgeRepository
from financial_core.engines.multi_asset_screening_engine import AssetClassClassifier
from financial_core.engines.quote_freshness_gateway import QuoteFreshnessGateway
from financial_core.engines.valuation_params import is_official_filing
from financial_core.stock_analysis import (
    BalanceSnapshot, Bar, BarsFact, DividendFact, EventItem, EventsFact, FactPack, FactState, Identity, IndustryRef, QuoteFact,
    RateFact, ReportFiling, ReportsFact, RuleBook, StatementGrade, StatementsFact, ValuationFact, calendar_fact, load_calendar,
    release_fact,
)
from financial_core.stock_analysis.readings import report_schedule
from finance_tools.governance_and_pipeline.company_names import company_identity
from financial_reporting.data_collection_gateway import UnifiedDataCollectionGateway
from financial_reporting.event_presentation import sec_display_title
from financial_reporting.quote_freshness_label import freshness_label, load_freshness_labels
from financial_reporting.terminal_mixins._common import _safe_read_json, resolve_verified_archive_quote_fallback, sec_ticker_cik
from financial_reporting.valuation_anchor import corridor_anchor

UNMAPPED_INDUSTRIES = ("general", "general_corporate")
TONE_STATES = {"live": FactState.AVAILABLE, "baseline": FactState.AVAILABLE, "stale": FactState.STALE}
# 财报科目：规则表键名 → 归一化财报对象上的字段名（其余科目在 extra_fields 里，键名相同）
STATEMENT_FIELDS = {
    "revenue": "revenue", "cost_of_revenue": "cost_of_revenue", "gross_profit": "gross_profit",
    "operating_income": "operating_income", "net_income": "net_income", "operating_cash_flow": "operating_cash_flow",
    "free_cash_flow": "free_cash_flow", "total_assets": "total_assets", "stockholders_equity": "stockholders_equity",
    "cash": "cash", "total_debt": "total_debt", "short_term_debt": "short_term_debt", "long_term_debt": "long_term_debt",
    "inventory": "inventory", "diluted_shares": "diluted_shares", "depreciation": "depreciation",
    "short_term_investments": "short_term_investments",
}


def _industry(ticker: str) -> IndustryRef:
    """公司 → 行业只查一张表（行业映射）；阈值与描述只取自行业档案。查不到档案即未归类。"""
    record = IndustryTaxonomyBridge().resolve_industry_from_ticker_or_sector(ticker, "")
    profile = KnowledgeRepository.get_instance().get_industry_knowledge(record.industry_id)
    if record.industry_id in UNMAPPED_INDUSTRIES or profile is None:
        return IndustryRef(mapped=False)
    return IndustryRef(
        mapped=True, industry_id=record.industry_id, name=record.industry_name_zh, sector_name=record.sector_name_zh,
        gross_margin_range=(float(profile.typical_gross_margin_range[0]), float(profile.typical_gross_margin_range[1])),
        gross_margin_not_applicable_reason=IndustryTaxonomyBridge.gross_margin_not_applicable_reason(record.industry_id),
        inventory_healthy_days=float(profile.dio_healthy_days), inventory_warning_days=float(profile.dio_warning_days),
        customer_concentration_redline=float(profile.top_customer_concentration_redline),
        rd_capitalization_max=float(profile.rd_capitalization_max_allowed),
        catalysts=tuple(profile.core_catalyst_dimensions), bull_triggers=tuple(profile.leading_bull_triggers),
        bear_triggers=tuple(profile.leading_bear_defenses), red_flags=tuple(profile.red_flag_rules),
        pricing_power=str(profile.pricing_power_verdict or ""),
    )


def _quote(svc: Any, ticker: str, market: str, currency: str, quotes_map: Dict[str, Any], rules: RuleBook) -> QuoteFact:
    info = quotes_map.get(ticker) or resolve_verified_archive_quote_fallback(svc, ticker, market, currency, quotes_map)
    if not info:
        return QuoteFact(state=FactState.MISSING, label="暂无行情")
    label = freshness_label(info.get("data_status"), info.get("timestamp_iso"), market, load_freshness_labels())
    price = info.get("price")
    usable = isinstance(price, (int, float)) and price > 0 and info.get("is_valid", True)
    state = TONE_STATES.get(label["tone"], FactState.MISSING) if usable else FactState.MISSING
    return QuoteFact(
        state=state, price=float(price) if usable else None, previous_close=info.get("previous_close"),
        change_percent=info.get("change_percent"), as_of=label["as_of_date"], label=label["text_zh"],
        source=rules.labels["quote_sources"].get(str(info.get("source") or ""), rules.labels["unknown_quote_source"]),
    )


def _bars(svc: Any, ticker: str, quote: QuoteFact, rules: RuleBook) -> BarsFact:
    entry = svc._load_single_ticker_ohlcv(ticker)
    rows = entry[1] if entry else []
    if not rows:
        return BarsFact(state=FactState.MISSING)
    bars = tuple(Bar(str(r["date"])[:10], float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
                     float(r.get("volume") or 0.0)) for r in rows)
    last = bars[-1]
    age = (datetime.now(timezone.utc).date() - date.fromisoformat(last.date)).days
    stale = age > rules.thresholds["bars_stale_after_days"]
    # 日线与行情的价格量级对不上（拆股未复权或单位不同）时停用日线，不拿两套量级混算
    if not stale and quote.price and last.close > 0:
        ratio = quote.price / last.close
        if not rules.thresholds["bars_quote_ratio_min"] <= ratio <= rules.thresholds["bars_quote_ratio_max"]:
            return BarsFact(state=FactState.MISSING, as_of=last.date, source="日线与行情价格量级不一致，已停用")
    split = registered_us_split_terms(ticker)
    return BarsFact(state=FactState.STALE if stale else FactState.AVAILABLE, bars=bars, as_of=last.date, source="日线归档",
                    splits=(split[1],) if split else ())


_HISTORY_DIRS = (("history", "dynamic_universe", "normalized"), ("history", "strategy_execution_inputs"))  # 多年日线归档的两个位置


def _history(data_dir: Path, ticker: str) -> BarsFact:
    """多年日线归档（公开历史行情的本地留存，收盘价已按拆股调整）里最长的一份；只用于统计历次财报前后的涨跌。
    归档里记录的拆股生效日一并带上，统计时跳过跨这些日子的涨跌。"""
    name = f"{ticker}_bars.json"
    fixed, runs = data_dir.joinpath(*_HISTORY_DIRS[0]) / name, data_dir.joinpath(*_HISTORY_DIRS[1])
    paths = [fixed] + (sorted(runs.glob(f"*/normalized/{name}")) if runs.is_dir() else [])
    best: Optional[Dict[str, Any]] = None
    for path in paths:
        payload = _safe_read_json(path, None) if path.is_file() else None
        rows = (payload or {}).get("bars") if isinstance(payload, dict) else None
        if rows and (best is None or len(rows) > len(best["bars"])):
            best = payload
    if best is None:
        return BarsFact(state=FactState.MISSING)
    bars = tuple(Bar(str(r["date"])[:10], float(r["open"]), float(r["high"]), float(r["low"]), float(r["close"]),
                     float(r.get("volume") or 0.0)) for r in best["bars"])
    splits = tuple(str(x["date"])[:10] for x in best.get("splits") or () if x.get("date"))
    return BarsFact(state=FactState.AVAILABLE, bars=bars, as_of=bars[-1].date, splits=splits,
                    source=f"多年日线归档（{bars[0].date} 至 {bars[-1].date}）")


_FILING_NUMBER = re.compile(r"\s*\(accn:\s*([^)]+)\)")  # 官方归档来源里的文件编号
_SEC_FORM = re.compile(r"SEC EDGAR\s+(10-K|10-Q|20-F|40-F|6-K)")  # 官方归档来源里的表格名
_SEC_FORM_ZH = {"10-K": "年报", "10-Q": "季报", "20-F": "年报", "40-F": "年报", "6-K": "临时报告"}


def _filing_source(raw: str) -> str:
    """官方归档来源的页面说法：美国证监会 + 表格名 + 中文类别，文件编号保留在括号里。"""
    text = _SEC_FORM.sub(lambda m: f"美国证监会 {m.group(1)} {_SEC_FORM_ZH[m.group(1)]}", raw or "")
    return _FILING_NUMBER.sub(r"（文件编号 \1）", text)
_RATE_ORIGIN = re.compile(r"^[\d.]+%（(.+?)(?: · [\d-]+)?）$")  # 利率来源文字里只留出处


def _statements(nf: NormalizedCompanyFacts, official: bool) -> StatementsFact:
    if nf.adr_currency_blocked:
        return StatementsFact(state=FactState.MISSING, note=f"财报币种为 {nf.adr_currency_blocked}，尚未换算成交易币种")
    if not nf.has_audited_statement:
        return StatementsFact(state=FactState.MISSING)
    extra = nf.extra_fields
    current = {key: getattr(nf, attr) for key, attr in STATEMENT_FIELDS.items()}
    current.update({key: extra.get(key) for key in ("accounts_receivable", "current_assets", "current_liabilities", "ppe_net", "sga_expense")})
    prior = {key[:-6]: value for key, value in extra.items() if key.endswith("_prior")}
    return StatementsFact(
        state=FactState.AVAILABLE, grade=StatementGrade.OFFICIAL if official else StatementGrade.UNVERIFIED,
        period_end=nf.period_end or None, source=_filing_source(nf.source_filing or ""),
        balanced=nf.is_balanced, current=current, prior=prior,
        debt_basis=str(nf.normalized_table.get("total_debt_basis") or ""),
        note="" if official else "人工整理稿，未与官方原件核对",
    )


def _latest_balance(ttm_table: Optional[Dict[str, Any]], normalize: Any) -> Optional[BalanceSnapshot]:
    """年报之后最近一个季度末的时点数。只收季报里确实取到的科目；按与年报相同的方式归一（币种、股数口径）。"""
    taken = set((ttm_table or {}).get("quarter_end_items") or ())
    if not taken:
        return None
    nf = normalize(ttm_table)
    if nf.adr_currency_blocked or not nf.period_end:
        return None
    picked = {"cash": nf.cash if "cash" in taken else None, "diluted_shares": nf.diluted_shares if "shares" in taken else None,
              "short_term_investments": nf.short_term_investments if "short_term_investments" in taken else None}
    if "total_debt" in taken:
        picked.update(total_debt=nf.total_debt, short_term_debt=nf.short_term_debt, long_term_debt=nf.long_term_debt)
    return BalanceSnapshot(
        period_end=nf.period_end, source=_filing_source(str(ttm_table.get("quarter_source") or "")),
        items={key: float(value) for key, value in picked.items() if value is not None},
        debt_basis=str(nf.normalized_table.get("total_debt_basis") or "") if "total_debt" in taken else "",
    )


def _events(svc: Any, ticker: str, name: str, rules: RuleBook) -> EventsFact:
    """与这家公司相关的消息。来源类别、能否当事实用、申报事项的看法都取自消息来源登记表。"""
    filing_items = load_registry().filing_items
    rows = svc.match_company_events(ticker, name)
    counts: Dict[str, int] = {}
    for e in rows:
        counts[e["source_kind_zh"]] = counts.get(e["source_kind_zh"], 0) + 1
    items = tuple(EventItem(
        event_id=str(e.get("event_id") or ""), title=sec_display_title(str(e.get("title") or "")), published_date=str(e.get("published_date") or ""),
        source_name=str(e["source_publisher"]), source_kind=str(e["source_kind_zh"]),
        importance=str(e.get("severity_zh") or ""), verification=str(e.get("verification_status_zh") or ""),
        url=str(e.get("url") or "") if str(e.get("url") or "").startswith(("https://", "http://")) else "",
        kind_id=str(e["source_kind"]), counts_as_fact=bool(e["counts_as_fact"]),
        own_filing=e["source_kind"] == "regulatory_filing" and bool(e["counts_as_fact"]) and e.get("subject_ticker") == ticker,
        filing_form=str(e.get("filing_form") or ""),
        disclosures=tuple((filing_items[n].name, filing_items[n].stance) for n in e.get("filing_items") or () if n in filing_items),
    ) for e in rows[: int(rules.thresholds["events_kept"])])
    latest = max((i.published_date for i in items if i.published_date), default=None)
    return EventsFact(state=FactState.AVAILABLE if rows else FactState.MISSING, total=len(rows), items=items, as_of=latest,
                      by_kind=tuple(sorted(counts.items(), key=lambda kv: -kv[1])))


def _valuation(svc: Any, ticker: str, market: str, quotes_map: Dict[str, Any], as_of_iso: str) -> ValuationFact:
    """读出估值模块的那一份结果（当日快照优先）。三种情景、隐含增速及其所用的口径、净负债、股数都取自同一份结果，不另算。"""
    valuation, issue, origin = svc.resolve_display_valuation(ticker, quotes_map=quotes_map, as_of_iso=as_of_iso, market=market)
    anchor = corridor_anchor(valuation)
    if anchor is None:
        return ValuationFact(state=FactState.MISSING, blocked_reason=issue or "这只股票没有可用的现金流折现估值")
    corridor, facts = valuation["valuation_corridor"], valuation.get("underlying_facts") or {}
    low, high = ((corridor.get(k) or {}).get("value_per_share") for k in ("conservative_floor", "optimistic_target"))
    implied = corridor.get("market_implied_growth") or {}
    solved = implied.get("cash_flow_growth_5y_pct")
    return ValuationFact(
        state=FactState.AVAILABLE, low=low, base=anchor["value_per_share"], high=high,
        discount_rate=anchor["discount_rate"], terminal_growth=anchor["terminal_growth"],
        implied_growth=float(solved) / 100.0 if isinstance(solved, (int, float)) else None,
        implied_growth_note=str(implied.get("text") or ""),
        as_of=str(valuation.get("quote_timestamp") or "")[:10] or None,
        source="当日收盘后分析快照" if origin.get("kind") == "SNAPSHOT" else "按当前数据实时试算",
        notes=tuple(str(n) for n in valuation.get("valuation_diagnostics") or ()),
        basis=str(facts.get("financial_basis_label") or ""), period_end=facts.get("period_end"),
        price=corridor.get("current_price"), free_cash_flow=facts.get("free_cash_flow"), net_debt=facts.get("net_debt"),
        shares=facts.get("diluted_shares"), enterprise_value=anchor["enterprise_value_m"], equity_value=anchor["equity_value_m"],
    )


PERIODIC_FORMS = ("10-Q", "10-K", "20-F", "40-F")  # 定期财报；修订版（/A）与临时报告不算
# 每股股息只读美国公司季报、年报（10-Q、10-K）里以美元计的记录；境外公司存托凭证的股息口径与股价不一定对得上，不读
DIVIDEND_FORMS = ("10-Q", "10-K")
DIVIDEND_CONCEPTS = ("CommonStockDividendsPerShareDeclared", "CommonStockDividendsPerShareCashPaid")  # 同一期间两者都有时取“宣派”
QUARTER_PERIOD_DAYS = (75, 120)  # 一个季度的期间长度（日历日；含 16 周的长季度）
ANNUAL_PERIOD_DAYS = (330, 380)  # 一个完整财年的期间长度（日历日）
_FILINGS_CACHE: Dict[Tuple[str, int], Tuple[ReportsFact, DividendFact]] = {}


def _dividend_fact(gaap: Dict[str, Any], ticker: str, source: str) -> DividendFact:
    """最近一个季度与最近一个完整财年的每股股息。

    同一期间取最近一次申报的数字——公司拆股后，新财报会把往期数字改成拆股后口径；
    登记过的拆股（与估值股数共用一份登记表）在这次申报之后才生效的，按比例换成拆股后口径。
    """
    latest: Dict[Tuple[str, str], Tuple[str, float]] = {}
    for name in DIVIDEND_CONCEPTS:
        for r in ((gaap.get(name) or {}).get("units") or {}).get("USD/shares") or ():
            val = r.get("val")
            if r.get("form") not in DIVIDEND_FORMS or not (r.get("start") and r.get("end") and r.get("filed")) \
                    or isinstance(val, bool) or not isinstance(val, (int, float)):
                continue
            period = (r["start"], r["end"])
            if period not in latest or r["filed"] > latest[period][0]:
                latest[period] = (r["filed"], float(val))
    split = registered_us_split_terms(ticker)

    def newest(days: Tuple[int, int]) -> Tuple[Optional[str], Optional[float], str]:
        rows = [(end, filed, val) for (start, end), (filed, val) in latest.items()
                if days[0] <= (date.fromisoformat(end) - date.fromisoformat(start)).days <= days[1]]
        if not rows:
            return None, None, ""
        end, filed, val = max(rows)
        if split and filed < split[1]:
            return end, val / split[0], f"{split[1]} 起 {split[0]:g} 拆 1，拆股前申报的每股股息已按比例换成拆股后口径"
        return end, val, ""

    quarter_end, quarter, quarter_note = newest(QUARTER_PERIOD_DAYS)
    year_end, year, year_note = newest(ANNUAL_PERIOD_DAYS)
    if quarter is None and year is None:
        return DividendFact(FactState.MISSING, source=source)
    return DividendFact(FactState.AVAILABLE, quarter_per_share=quarter, quarter_end=quarter_end, year_per_share=year,
                        year_end=year_end, split_note=quarter_note or year_note, source=source)


def _filing_facts(data_dir: Path, ticker: str) -> Tuple[ReportsFact, DividendFact]:
    """官方财报底账里的两样东西：历次定期财报的申报日（各科目申报记录去重后的申报日、表格、财年期别），
    以及最近一季与最近一个完整财年的每股股息。按文件修改时间缓存。"""
    cik = sec_ticker_cik(data_dir).get(ticker)
    path = data_dir / "official_filings" / "sec" / f"CIK{cik:010d}.json" if cik is not None else None
    try:
        key = (str(path), path.stat().st_mtime_ns) if path else None
    except OSError:
        key = None
    if key is None:
        return ReportsFact(FactState.MISSING), DividendFact(FactState.MISSING)
    if key not in _FILINGS_CACHE:
        facts = (_safe_read_json(path, {}) or {}).get("facts") or {}
        seen = set()
        for namespace in facts.values():
            for concept in namespace.values():
                for rows in (concept.get("units") or {}).values():
                    seen.update((r["filed"], r["form"], r["fp"]) for r in rows
                                if r.get("form") in PERIODIC_FORMS and r.get("filed") and r.get("fp"))
        items = tuple(ReportFiling(filed, form, period) for filed, form, period in sorted(seen))
        source = f"美国证监会官方财报底账（CIK {cik}）"
        _FILINGS_CACHE[key] = (ReportsFact(FactState.AVAILABLE if items else FactState.MISSING, items, source),
                               _dividend_fact(facts.get("us-gaap") or {}, ticker, source))
    return _FILINGS_CACHE[key]


def build_fact_pack(svc: Any, ticker: str, rules: RuleBook) -> FactPack:
    """读出一只股票的事实包。svc 为终端服务对象，只调用它的读取函数。"""
    clean = ticker.strip().upper()
    quotes_map, as_of_iso = svc._read_latest_raw_quotes()
    dossier = UnifiedDataCollectionGateway.load_verified_batch_dossier(clean)
    universe_entry = svc._get_universe_entry(clean)
    sec_progress = _safe_read_json(svc.data_dir / "pipeline_state" / "sec_collection_progress.json", {})
    sec_rec = (sec_progress.get("records", {}) if isinstance(sec_progress, dict) else {}).get(clean)
    quote_info = quotes_map.get(clean)

    market = ((quote_info or {}).get("market") or (universe_entry or {}).get("market")
              or ((dossier or {}).get("overview") or {}).get("market") or QuoteFreshnessGateway.market_of_ticker(clean))
    currency = "JPY" if market == "JP" else "USD"
    names = company_identity(clean, market)
    known = not (names["name_source"] == "TICKER" and not quote_info and universe_entry is None and dossier is None and sec_rec is None)
    classify_name = names["official_name"] or names["display_name"]
    asset_class = AssetClassClassifier.classify(clean, classify_name)
    is_company = not AssetClassClassifier.is_non_corporate_instrument(clean, classify_name)
    identity = Identity(ticker=clean, market=market, currency=currency, display_name=names["display_name"],
                        official_name=names["official_name"] or "", asset_class=asset_class.value,
                        is_company=is_company, known=known)

    industry = _industry(clean) if is_company and known else IndustryRef(mapped=False)
    quote = _quote(svc, clean, market, currency, quotes_map, rules)
    bars = _bars(svc, clean, quote, rules)

    raw_table = (dossier or {}).get("raw_financials_table") or {}
    official = is_official_filing(raw_table.get("provenance")) if raw_table else sec_rec is not None
    def normalize(table: Optional[Dict[str, Any]]) -> NormalizedCompanyFacts:
        return build_normalized_company_facts(
            ticker=clean, market=market, display_currency=currency, raw_table=table, dossier=dossier, sec_rec=sec_rec,
            cur_price=quote.price, quotes_map=quotes_map, data_dir=svc.data_dir,
            is_financial_industry=industry.industry_id in rules.financial_industries,
        )

    statements = _statements(normalize(raw_table), official) if is_company else StatementsFact(state=FactState.MISSING)
    if statements.grade is StatementGrade.OFFICIAL:
        statements = replace(statements, latest=_latest_balance((dossier or {}).get("trailing_twelve_months_table"), normalize))

    rate, rate_day, rate_source = svc._resolve_risk_free_baseline(market, quotes_map=quotes_map)
    risk_free = RateFact(value=rate, as_of=rate_day or None, source=_RATE_ORIGIN.sub(r"\1", rate_source or ""))

    # 估值只在有官方财报时调用：人工整理稿不进入估值，也省去一次无效计算
    if is_company and statements.grade is StatementGrade.OFFICIAL:
        valuation = _valuation(svc, clean, market, quotes_map, as_of_iso)
    else:
        valuation = ValuationFact(state=FactState.MISSING, blocked_reason="官方财报")

    official_statements = statements.grade is StatementGrade.OFFICIAL
    reports, dividend = (_filing_facts(svc.data_dir, clean) if official_statements
                         else (ReportsFact(FactState.MISSING), DividendFact(FactState.MISSING)))
    generated_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
    today = date.fromisoformat(generated_at[:10])
    estimated = [e for e in report_schedule(reports, today, rules.convergence) if e["status"] == "upcoming"]
    return FactPack(
        identity=identity, quote=quote, bars=bars, statements=statements,
        events=_events(svc, clean, names["display_name"], rules), risk_free=risk_free, valuation=valuation,
        industry=industry, generated_at=generated_at, reports=reports, dividend=dividend,
        calendar=calendar_fact(load_calendar(), clean, market, today, estimated),
        history=_history(svc.data_dir, clean) if is_company else BarsFact(state=FactState.MISSING),
        releases=release_fact(load_calendar(), clean),
    )
