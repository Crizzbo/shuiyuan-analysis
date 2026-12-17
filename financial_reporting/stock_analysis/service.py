# -*- coding: utf-8 -*-
"""个股分析输出：组装事实包 → 调主干 → 整理成页面直接显示的结构。

页面只显示这里给出的文字与标签，不自带映射、不自行下判断；数值的小数位与千分位由前端统一格式化。
"""

from __future__ import annotations

from dataclasses import asdict, replace
from typing import Any, Dict, List

from financial_core.stock_analysis import (
    FactPack, FactState, Reading, RuleBook, StatementGrade, StockAnalysis, analyze, load_rules,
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
    return {**to_payload(analyze(pack, rules), rules), "prospectus": prospectus}
