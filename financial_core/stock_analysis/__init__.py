# -*- coding: utf-8 -*-
"""个股分析主干（纯计算，只读规则表与事件日历登记表，不写文件、不联网）：事实包 → 行业方法与数学分析 → 结论；
另可核算用户填写的期权合约、整理今后的事件日历。"""

from .contracts import (
    BalanceSnapshot, Bar, BarsFact, CalendarEvent, CalendarFact, Conclusion, DividendFact, EventItem, EventsFact, FactPack, FactState, Identity, IndustryRef,
    InputUsed, OptionContract, QuoteFact, RateFact, Reading, ReadingState, ReleasesFact, ReportFiling, ReportsFact, StatementGrade,
    StatementsFact, StockAnalysis, ValuationFact, Verdict,
)
from .calendar import CalendarBook, calendar_fact, event_calendar, load_calendar, parse_calendar, release_fact
from .option_check import OptionCheckError, check_option
from .pipeline import analyze
from .rules import RuleBook, load_rules, parse_rules

__all__ = [
    "BalanceSnapshot", "Bar", "BarsFact", "CalendarBook", "CalendarEvent", "CalendarFact", "Conclusion", "DividendFact", "EventItem", "EventsFact", "FactPack", "FactState", "Identity", "IndustryRef",
    "InputUsed", "OptionCheckError", "OptionContract", "QuoteFact", "RateFact", "Reading", "ReadingState", "ReleasesFact", "ReportFiling", "ReportsFact", "StatementGrade", "StatementsFact",
    "StockAnalysis", "ValuationFact", "Verdict", "analyze", "calendar_fact", "check_option", "event_calendar", "load_calendar", "parse_calendar",
    "release_fact",
    "RuleBook", "load_rules", "parse_rules",
]
