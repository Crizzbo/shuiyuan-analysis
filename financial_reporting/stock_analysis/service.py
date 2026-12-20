# -*- coding: utf-8 -*-
"""个股分析输出：组装事实包 → 调主干 → 整理成页面直接显示的结构。

页面只显示这里给出的文字与标签，不自带映射、不自行下判断；数值的小数位与千分位由前端统一格式化。
"""

from __future__ import annotations

import math
from dataclasses import asdict, replace
from datetime import date
from typing import Any, Dict, List, Mapping, Optional

from financial_core.stock_analysis import (
    FactPack, FactState, OptionCheckError, OptionContract, Reading, RuleBook, StatementGrade, StockAnalysis, analyze,
    check_option, event_calendar, load_rules,
)

from financial_reporting.prospectus_facts import load_prospectus_summary

from .fact_pack_builder import build_fact_pack


def _fact_rows(pack: FactPack, rules: RuleBook) -> List[Dict[str, Any]]:
    """数据就绪情况：行情、日线、财报、消息各一行，写明有没有、截至哪天、来自哪里。"""
    states, names = rules.labels["fact_states"], rules.labels["facts"]
    st = pack.statements
    if st.state is FactState.MISSING:
        statement_text, statement_label = st.note or "没有财报", states["MISSING"]
    elif st.grade is StatementGrade.OFFICIAL:
        statement_text, statement_label = f"官方财报，报告期 {st.period_end or '未注明'}", states["AVAILABLE"]
    else:
        statement_text, statement_label = f"人工整理稿，未与官方原件核对，报告期 {st.period_end or '未注明'}", "未核对"
    bars_text = (f"{len(pack.bars.bars)} 个交易日，截至 {pack.bars.as_of}" if pack.bars.bars
                 else pack.bars.source or "没有日线")
    events_text = (f"匹配到 {pack.events.total} 条，最近一条 {pack.events.as_of or '日期未注明'}"
                   if pack.events.total else "没有匹配到相关消息")
    rows = [
        ("quote", pack.quote.state, states[pack.quote.state.value], pack.quote.label, pack.quote.as_of, pack.quote.source),
        ("bars", pack.bars.state, states[pack.bars.state.value], bars_text, pack.bars.as_of, pack.bars.source),
        ("statements", st.state if st.grade is not StatementGrade.UNVERIFIED else FactState.STALE, statement_label,
         statement_text, st.period_end, st.source),
        ("events", pack.events.state, states[pack.events.state.value], events_text, pack.events.as_of, "事件库"),
    ]
    return [{"id": fid, "label": names[fid], "tone": state.value, "state_label": label, "text": text,
             "as_of": as_of, "source": source} for fid, state, label, text, as_of, source in rows]


def _reading(reading: Reading, rules: RuleBook) -> Dict[str, Any]:
    row = asdict(reading)
    row["state"], row["verdict"] = reading.state.value, reading.verdict.value
    row["state_label"] = rules.labels["reading_states"][reading.state.value]
    row["verdict_label"] = rules.labels["verdicts"][reading.verdict.value]
    return row


def to_payload(result: StockAnalysis, rules: RuleBook) -> Dict[str, Any]:
    pack, ident, ind = result.pack, result.pack.identity, result.pack.industry
    by_group: Dict[str, List[Dict[str, Any]]] = {}
    for reading in result.readings:
        by_group.setdefault(reading.group, []).append(_reading(reading, rules))
    return {
        "ticker": ident.ticker,
        "name": ident.display_name,
        "official_name": ident.official_name,
        "known": ident.known,
        "market": ident.market,
        "market_label": rules.labels["markets"].get(ident.market, ident.market),
        "currency": ident.currency,
        "asset_class_label": rules.asset_class_labels.get(ident.asset_class, ident.asset_class) if ident.known else "",
        "is_company": ident.is_company,
        "quote": {"price": pack.quote.price, "previous_close": pack.quote.previous_close,
                  "change_percent": pack.quote.change_percent, "label": pack.quote.label, "tone": pack.quote.state.value},
        "facts": _fact_rows(pack, rules),
        "industry": {
            "mapped": ind.mapped, "name": ind.name, "sector_name": ind.sector_name,
            # 行业通用描述：适用于整个行业，不是这家公司的专属结论
            "generic": {"pricing_power": ind.pricing_power, "catalysts": list(ind.catalysts),
                        "bull_triggers": list(ind.bull_triggers), "bear_triggers": list(ind.bear_triggers),
                        "red_flags": list(ind.red_flags)},
        },
        "groups": [{**group, "readings": by_group.get(group["id"], [])} for group in rules.groups],
        "events": {
            "total": pack.events.total,
            "by_kind": [{"label": label, "count": count} for label, count in pack.events.by_kind],
            "items": [asdict(item) for item in pack.events.items[: int(rules.thresholds["events_shown"])]],
        },
        "conclusion": asdict(result.conclusion),
        "rules_version": result.rules_version,
        "generated_at": pack.generated_at,
    }


def build_stock_analysis(svc: Any, ticker: str) -> Dict[str, Any]:
    """个股分析的唯一出口。svc 为终端服务对象（只读取，不写入）。"""
    rules = load_rules()
    pack = build_fact_pack(svc, ticker, rules)
    # 刚上市、还没有年报的公司附上招股书摘要；只展示，不参与任何读数
    prospectus = (load_prospectus_summary(svc.data_dir, pack.identity.ticker)
                  if pack.identity.is_company and pack.statements.state is FactState.MISSING else None)
    if prospectus:
        pack = replace(pack, statements=replace(pack.statements, note=f"还没有年报，只有{prospectus['source_label_zh']}"))
    return {**to_payload(analyze(pack, rules), rules), "prospectus": prospectus, "calendar": event_calendar(pack)}


# ---------------------------------------------------------------- 核算一张期权合约

OPTION_QUERY_KEYS = ("kind", "strike", "expiry", "premium", "spot")


def parse_option_contract(query: Mapping[str, Optional[str]]) -> OptionContract:
    """页面填写的合约条款在这里校验一次（取数边界）；不合规时抛 OptionCheckError，信息直接显示给用户。"""
    kind = (query.get("kind") or "").strip().lower()
    if kind not in ("call", "put"):
        raise OptionCheckError("请选择认购或认沽")

    def number(key: str, label: str, required: bool = True) -> Optional[float]:
        raw = (query.get(key) or "").strip().replace(",", "")
        if not raw:
            if required:
                raise OptionCheckError(f"请填写{label}")
            return None
        try:
            value = float(raw)
        except ValueError:
            raise OptionCheckError(f"{label}要填数字") from None
        if not math.isfinite(value) or value <= 0:
            raise OptionCheckError(f"{label}要大于 0")
        return value

    strike, premium = number("strike", "行权价"), number("premium", "每股权利金")
    spot = number("spot", "看到权利金时的股价", required=False)
    try:
        expiry = date.fromisoformat((query.get("expiry") or "").strip())
    except ValueError:
        raise OptionCheckError("到期日格式应为 年-月-日，例如 2027-03-19") from None
    if kind == "put" and premium >= strike:
        raise OptionCheckError("认沽合约的每股权利金要低于行权价")
    return OptionContract(kind=kind, strike=strike, expiry=expiry.isoformat(), premium=premium, spot=spot)


def build_option_check(svc: Any, ticker: str, query: Mapping[str, Optional[str]]) -> Dict[str, Any]:
    """核算一张期权合约的唯一出口：先校验条款，再读事实包交给主干。只读，不触发任何采集。"""
    contract = parse_option_contract(query)
    rules = load_rules()
    pack = build_fact_pack(svc, ticker, rules)
    if not pack.identity.known:
        raise OptionCheckError(f"名称表、登记名单、行情与财报里都查不到“{pack.identity.ticker}”，请核对代码")
    return {"ticker": pack.identity.ticker, "market": pack.identity.market, "generated_at": pack.generated_at,
            **check_option(pack, contract, rules)}

