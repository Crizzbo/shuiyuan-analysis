# -*- coding: utf-8 -*-
"""事件日历：今后哪些日子可能让股价跳一下。

公司自己的事件（限售股解禁、指数调整生效）与全市场的日程（议息会议、通胀与就业数据、卖空余额公布）
登记在 config/event_calendar.json，只收浏览器核对过原文的日期，每项带原文地址；
月度期权到期日按规则推算（每月第三个星期五，遇休市提前到前一个交易日）；下次财报日沿用按往年申报日的推算。

本模块做三件事：
1. parse_calendar：把登记表校验成 CalendarBook，任何一处不合规都抛 ValueError；
2. calendar_fact：按股票挑出今天以后的事件，放进事实包；
3. event_calendar / events_before：整理成个股页的“事件日历”和期权核算里“到期前的事件”。
每类事件都对应一张“交易机制与事件”知识卡片，页面据此链接过去。
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Dict, List, Mapping, Optional, Sequence

from ..engines.exchange_calendar_engine import ExchangeCalendarEngine
from .contracts import CalendarEvent, CalendarFact, FactPack, FactState, ReleasesFact
from .readings import days_text

CALENDAR_PATH = Path(__file__).resolve().parents[2] / "config" / "event_calendar.json"
SCOPES = ("company", "market")
MARKETS = ("US", "JP")
RULES = ("third_friday",)
EARNINGS = "earnings"  # 财报日由申报记录推算，不在登记表里列日期
WEEKDAYS = "一二三四五六日"
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


@dataclass(frozen=True)
class CalendarBook:
    version: str
    checked_on: str
    covered_until: str
    market_days: int
    kinds: Mapping[str, Mapping[str, Any]]
    companies: Mapping[str, Mapping[str, Any]]


def _day(value: Any, where: str) -> str:
    if not isinstance(value, str) or not DATE.match(value):
        raise ValueError(f"{where} 的日期必须写成 YYYY-MM-DD：{value!r}")
    date.fromisoformat(value)
    return value


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{where} 缺少文字")
    return value


def _source(raw: Any, where: str) -> Dict[str, str]:
    """原文出处：发布方、标题、发布日期（年、年月或年月日）、https 地址。"""
    if not isinstance(raw, dict):
        raise ValueError(f"{where} 缺少原文出处 source")
    for key in ("name", "title", "date", "url"):
        _text(raw.get(key), f"{where}.source.{key}")
    if not re.match(r"^\d{4}(-\d{2}){0,2}$", raw["date"]):
        raise ValueError(f"{where}.source.date 必须是年、年月或年月日：{raw['date']!r}")
    if not raw["url"].startswith("https://"):
        raise ValueError(f"{where}.source.url 必须是 https 原文地址")
    return dict(raw)


def _releases(raw: Any, where: str, checked_on: str) -> None:
    """过往的例行业绩发布日：日期从旧到新、不重复、不晚于核对日；非例行发布（业绩预告、预期修正）另列，
    每项写明原因与原文地址，且不能和例行日期重复。"""
    if not isinstance(raw, dict):
        raise ValueError(f"{where} 必须是对象")
    _source(raw.get("source"), where)
    dates = raw.get("dates")
    if not isinstance(dates, list) or not dates:
        raise ValueError(f"{where}.dates 为空")
    for d in dates:
        _day(d, f"{where}.dates")
    if dates != sorted(set(dates)) or dates[-1] > checked_on:
        raise ValueError(f"{where}.dates 必须从旧到新、不重复，且不晚于 checked_on")
    for i, item in enumerate(raw.get("off_cycle") or ()):
        spot = f"{where}.off_cycle[{i}]"
        if _day(item.get("date"), spot) in dates:
            raise ValueError(f"{spot} 与例行发布日重复")
        _text(item.get("why"), f"{spot}.why")
        if not str(item.get("url", "")).startswith("https://"):
            raise ValueError(f"{spot}.url 必须是 https 原文地址")


def release_fact(book: CalendarBook, ticker: str) -> ReleasesFact:
    """一家公司登记过的例行业绩发布日；没登记时为 MISSING（统计改用定期报告申报日）。"""
    raw = (book.companies.get(ticker) or {}).get("releases")
    if not raw:
        return ReleasesFact(FactState.MISSING)
    src = raw["source"]
    return ReleasesFact(FactState.AVAILABLE, tuple(raw["dates"]), f"{src['name']}：{src['title']}", src["url"],
                        len(raw.get("off_cycle") or ()))


def parse_calendar(raw: Mapping[str, Any]) -> CalendarBook:
    """把登记表原文校验成 CalendarBook；任何一处不合规都抛 ValueError。"""
    version = _text(raw.get("version"), "事件日历 version")
    checked_on = _day(raw.get("checked_on"), "checked_on")
    covered_until = _day(raw.get("covered_until"), "covered_until")
    market_days = raw.get("market_days")
    if isinstance(market_days, bool) or not isinstance(market_days, int) or market_days <= 0:
        raise ValueError("market_days 必须是正整数")

    kinds = raw.get("kinds")
    if not isinstance(kinds, dict) or EARNINGS not in kinds:
        raise ValueError(f"kinds 为空或缺少 {EARNINGS}")
    for kid, kind in kinds.items():
        where = f"kinds.{kid}"
        for key in ("label", "knowledge", "hint"):
            _text(kind.get(key), f"{where}.{key}")
        if kind.get("scope") not in SCOPES:
            raise ValueError(f"{where}.scope 必须是 {SCOPES} 之一")
        if kind["scope"] == "company":
            continue
        if not kind.get("markets") or not set(kind["markets"]) <= set(MARKETS):
            raise ValueError(f"{where}.markets 必须是 {MARKETS} 的非空子集")
        _text(kind.get("when"), f"{where}.when")
        if "rule" in kind:
            if kind["rule"] not in RULES or "schedule" in kind:
                raise ValueError(f"{where} 的 rule 必须是 {RULES} 之一，且不能同时列 schedule")
            continue
        _source(kind.get("source"), where)
        days = [_day(item.get("date"), f"{where}.schedule") for item in kind.get("schedule") or ()]
        if not days or days != sorted(set(days)) or days[-1] > covered_until:
            raise ValueError(f"{where}.schedule 必须非空、按日期排好、不重复，且不晚于 covered_until")
        for item in kind["schedule"]:
            _text(item.get("title"), f"{where}.schedule.title")

    companies = raw.get("companies") or {}
    for ticker, company in companies.items():
        events = company.get("events") or []
        if not events and not company.get("releases"):
            raise ValueError(f"companies.{ticker} 既没有今后的事件，也没有过往的业绩发布日")
        if events:
            _text(company.get("note"), f"companies.{ticker}.note")
        if company.get("releases"):
            _releases(company["releases"], f"companies.{ticker}.releases", checked_on)
        for i, event in enumerate(events):
            where = f"companies.{ticker}.events[{i}]"
            kind = kinds.get(event.get("kind"))
            if kind is None or kind["scope"] != "company" or event["kind"] == EARNINGS:
                raise ValueError(f"{where}.kind 必须是登记过的公司事件类别（财报日不在这里登记）")
            _text(event.get("title"), f"{where}.title")
            if event.get("date") is None:
                _text(event.get("when"), f"{where}.when（日期未定时要写触发条件）")
            else:
                _day(event["date"], where)
            _source(event.get("source"), where)
    return CalendarBook(version=version, checked_on=checked_on, covered_until=covered_until, market_days=market_days,
                        kinds=dict(kinds), companies=dict(companies))


@lru_cache(maxsize=1)
def load_calendar() -> CalendarBook:
    """读取并校验事件日历登记表；进程内只读一次。"""
    return parse_calendar(json.loads(CALENDAR_PATH.read_text(encoding="utf-8")))


def monthly_expiries(start: date, end: date) -> List[date]:
    """美股月度期权到期日：每月第三个星期五，遇休市提前到前一个交易日；只取 start 到 end 之间的。"""
    days, year, month = [], start.year, start.month
    while date(year, month, 1) <= end:
        first = date(year, month, 1)
        friday = first + timedelta(days=(4 - first.weekday()) % 7 + 14)
        if not ExchangeCalendarEngine.is_trading_day("US", friday):
            friday = ExchangeCalendarEngine.get_previous_trading_day("US", friday)
        if start <= friday <= end:
            days.append(friday)
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)
    return days


def _event(kind_id: str, kind: Mapping[str, Any], *, title: str, day: Optional[str], company: bool,
           when: str = "", source: Optional[Mapping[str, str]] = None) -> CalendarEvent:
    src = source or {}
    return CalendarEvent(kind=kind_id, label=kind["label"], title=title, date=day, company=company,
                         when=when or kind.get("when", ""), hint=kind["hint"], knowledge_id=kind["knowledge"],
                         source_name=src.get("name", ""), source_title=src.get("title", ""),
                         source_url=src.get("url", ""), source_date=src.get("date", ""))


def calendar_fact(book: CalendarBook, ticker: str, market: str, today: date,
                  estimated_reports: Sequence[Mapping[str, str]] = ()) -> CalendarFact:
    """按股票挑出今天及以后的事件。estimated_reports：按往年申报日推算的下几期财报（date、label、basis）。"""
    start = today.isoformat()
    items: List[CalendarEvent] = []
    company = book.companies.get(ticker) or {}
    for e in company.get("events") or ():
        if e["date"] is None or e["date"] >= start:
            items.append(_event(e["kind"], book.kinds[e["kind"]], title=e["title"], day=e["date"], company=True,
                                when=e.get("when", ""), source=e["source"]))
    for r in estimated_reports:
        if r["date"] >= start:
            items.append(_event(EARNINGS, book.kinds[EARNINGS], title=r["label"], day=r["date"], company=True, when=r["basis"]))
    for kid, kind in book.kinds.items():
        if kind["scope"] != "market" or market not in kind["markets"]:
            continue
        if kind.get("rule") == "third_friday":
            for day in monthly_expiries(today, date.fromisoformat(book.covered_until)):
                items.append(_event(kid, kind, title=f"{day.month} 月合约", day=day.isoformat(), company=False))
            continue
        items += [_event(kid, kind, title=s["title"], day=s["date"], company=False, source=kind["source"])
                  for s in kind["schedule"] if s["date"] >= start]
    # 日期已定的按日期排（同一天公司自己的在前），日期未定的放最后、保持登记顺序
    items.sort(key=lambda e: (e.date is None, e.date or "", not e.company))
    return CalendarFact(FactState.AVAILABLE if items else FactState.MISSING, tuple(items), checked_on=book.checked_on,
                        covered_until=book.covered_until, market_days=book.market_days, note=company.get("note", ""))


# ---------------------------------------------------------------- 页面上的排法

def _source_row(e: CalendarEvent) -> Optional[Dict[str, str]]:
    return ({"name": e.source_name, "title": e.source_title, "date": e.source_date, "url": e.source_url}
            if e.source_url else None)


def _when(day: str, today: date) -> Dict[str, Any]:
    d = date.fromisoformat(day)
    days = (d - today).days
    return {"date": day, "weekday": f"周{WEEKDAYS[d.weekday()]}", "days": days, "days_text": days_text(days)}


def _row(e: CalendarEvent, today: date) -> Dict[str, Any]:
    timing = _when(e.date, today) if e.date else {"date": None, "weekday": "", "days": None, "days_text": "日期未定"}
    return {"kind": e.kind, "label": e.label, "title": e.title, **timing, "when": e.when, "hint": e.hint,
            "knowledge_id": e.knowledge_id, "source": _source_row(e)}


def _market_rows(events: Sequence[CalendarEvent], today: date) -> List[Dict[str, Any]]:
    """全市场的事件按类别合并成一行，日期依次列出，避免逐日重复的长表。"""
    rows: Dict[str, Dict[str, Any]] = {}
    for e in events:
        row = rows.setdefault(e.kind, {"kind": e.kind, "label": e.label, "when": e.when, "hint": e.hint,
                                       "knowledge_id": e.knowledge_id, "source": _source_row(e), "dates": []})
        row["dates"].append({**_when(e.date, today), "title": e.title})
    return list(rows.values())


def _lists(events: Sequence[CalendarEvent], undated: Sequence[CalendarEvent], today: date, note: str) -> Dict[str, Any]:
    return {"company": [_row(e, today) for e in events if e.company],
            "undated": [_row(e, today) for e in undated],
            "market": _market_rows([e for e in events if not e.company], today), "note": note}


def event_calendar(pack: FactPack) -> Dict[str, Any]:
    """个股页“事件日历”：这家公司自己的事件全部列出（含推算的财报日与日期未定的）；全市场的只列今后 market_days 天。"""
    fact, today = pack.calendar, date.fromisoformat(pack.generated_at[:10])
    until = (today + timedelta(days=fact.market_days)).isoformat()
    dated = [e for e in fact.items if e.date and (e.company or e.date <= until)]
    undated = [e for e in fact.items if not e.date]
    coverage = f"全市场日程录到 {fact.covered_until}，之后的未录入" if fact.covered_until and fact.covered_until < until else ""
    return {**_lists(dated, undated, today, coverage), "checked_on": fact.checked_on, "covered_until": fact.covered_until,
            "market_days": fact.market_days, "disclosure": fact.note,
            "empty_note": "" if any(e.company for e in fact.items) else "这家公司没有登记的解禁、指数调整等事件，也推算不出下次财报日"}


def events_before(pack: FactPack, expiry: str, skip: Sequence[str] = (EARNINGS, "options_expiry")) -> Dict[str, Any]:
    """期权核算里“到期前的事件”：今天到到期日（含）之间的；财报日另有验证点一栏，月度到期日就是合约本身，默认不重复列。"""
    fact, today = pack.calendar, date.fromisoformat(pack.generated_at[:10])
    dated = [e for e in fact.items if e.date and e.date <= expiry and e.kind not in skip]
    undated = [e for e in fact.items if not e.date]
    coverage = (f"全市场日程只录到 {fact.covered_until}，之后到到期日之间的未列出"
                if fact.covered_until and fact.covered_until < expiry else "")
    return _lists(dated, undated, today, coverage)
