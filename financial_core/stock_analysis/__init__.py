# -*- coding: utf-8 -*-
"""个股分析主干（纯计算，不读写文件、不联网）：事实包 → 行业方法与数学分析 → 结论；另可核算用户填写的期权合约。"""

from .contracts import (
    BalanceSnapshot, Bar, BarsFact, Conclusion, DividendFact, EventItem, EventsFact, FactPack, FactState, Identity, IndustryRef,
    InputUsed, OptionContract, QuoteFact, RateFact, Reading, ReadingState, ReportFiling, ReportsFact, StatementGrade, StatementsFact,
    StockAnalysis, ValuationFact, Verdict,
)
from .option_check import OptionCheckError, check_option
from .pipeline import analyze
from .rules import RuleBook, load_rules, parse_rules

__all__ = [
    "BalanceSnapshot", "Bar", "BarsFact", "Conclusion", "DividendFact", "EventItem", "EventsFact", "FactPack", "FactState", "Identity", "IndustryRef",
    "InputUsed", "OptionCheckError", "OptionContract", "QuoteFact", "RateFact", "Reading", "ReadingState", "ReportFiling", "ReportsFact", "StatementGrade", "StatementsFact",
    "StockAnalysis", "ValuationFact", "Verdict", "analyze", "check_option", "RuleBook", "load_rules", "parse_rules",
]
