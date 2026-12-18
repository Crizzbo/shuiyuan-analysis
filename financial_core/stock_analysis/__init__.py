# -*- coding: utf-8 -*-
"""个股分析主干（纯计算，不读写文件、不联网）：事实包 → 行业方法与数学分析 → 结论。"""

from .contracts import (
    BalanceSnapshot, Bar, BarsFact, Conclusion, EventItem, EventsFact, FactPack, FactState, Identity, IndustryRef, InputUsed,
    QuoteFact, RateFact, Reading, ReadingState, ReportFiling, ReportsFact, StatementGrade, StatementsFact, StockAnalysis, ValuationFact, Verdict,
)
from .pipeline import analyze
from .rules import RuleBook, load_rules, parse_rules

__all__ = [
    "BalanceSnapshot", "Bar", "BarsFact", "Conclusion", "EventItem", "EventsFact", "FactPack", "FactState", "Identity", "IndustryRef",
    "InputUsed", "QuoteFact", "RateFact", "Reading", "ReadingState", "ReportFiling", "ReportsFact", "StatementGrade", "StatementsFact",
    "StockAnalysis", "ValuationFact", "Verdict", "analyze", "RuleBook", "load_rules", "parse_rules",
]
