"""估值用“最近四个季度”财务数据（Layer 1: financial_core，纯计算，不联网、不读写文件）。

为什么需要：年报一年一次，NVDA 这类高增长公司到年底时年报已落后三个季度，按年报估值会系统性低估。
SEC 官方底账里同时存有季报（10-Q），本模块用同一份底账算出截至最新季报的近一年数据：

1. 利润表与现金流量表（流量科目）= 最近年报全年 + 本财年至今累计 − 上年同期累计；
   三个数取自同一个 XBRL 科目、同一币种，避免不同科目口径混算。
   季报里现金流量表只披露“年初至今累计”，所以不用单季相加。
2. 资产负债表、现金、有息负债与稀释股本取最新季报当日数据，且季报资产负债表须平账；
   现金、负债、股本优先沿用年报所用的同一科目，找不到同口径的就保留年报数并注明。
   季报股本再与同一份季报封面的流通股数核对：相差超过 share_cover_max_ratio 倍视为申报单位错误
   （例：WAT 2026 年季报把 9,820 万股申报成 982 亿股），改用封面流通股并注明。
3. 季报未拆的费用细项（营业成本、折旧摊销、股权激励、无形资产投入、销售管理费用）按营收比例折算年报数；
   利息费用缺季报数时沿用年报；所得税与税前利润都有季报数时重算实际税率，否则沿用年报税率。
4. 三年营收增速、上年对比科目（供财务造假筛查）仍为年报口径，不在这里改。

只有国内申报公司提交 10-Q；20-F/40-F 境外公司没有季报 XBRL，保持年报口径。
参数（时间窗口、日期容差、季报与年报营收口径一致性容差、平账容差）见 config/valuation_params.json 的 financial_basis 节。
"""

from datetime import date, timedelta
from typing import Any, Callable, Dict, Iterable, List, Optional, Tuple

from . import sec_xbrl_tags as _tags
from .sec_edgar_collector import effective_tax_rate


def _hygiene_flag(key: str) -> bool:
    from .data_hygiene import data_hygiene_flag

    return data_hygiene_flag(key)

QUARTERLY_FORMS = ("10-Q", "10-Q/A")
ANNUAL_FORMS = ("10-K", "10-K/A")
BASIS_TTM = "TTM"
BASIS_ANNUAL = "ANNUAL"

# 流量科目：(估值表字段, XBRL 科目组, 是否取绝对值)
_FLOWS: Tuple[Tuple[str, Tuple[str, ...], bool], ...] = (
    ("revenue", _tags.REVENUE_TAGS, False),
    ("operating_income", _tags.OP_INCOME_TAGS, False),
    ("net_income", _tags.NET_INCOME_TAGS, False),
    ("operating_cash_flow", _tags.CFO_TAGS, False),
    ("capex", _tags.CAPEX_TAGS, True),
    ("cost_of_revenue", _tags.COGS_TAGS, False),
    ("depreciation", _tags.DEPRECIATION_TAGS, False),
    ("stock_based_compensation", _tags.SBC_TAGS, False),
    ("intangible_capex", _tags.INTANGIBLE_CAPEX_TAGS, True),
    ("sga_expense", _tags.SGA_TAGS, False),
    ("interest_expense", _tags.INTEREST_EXPENSE_TAGS, True),
    ("income_tax_expense", _tags.TAX_EXPENSE_TAGS, False),
    ("pretax_income", _tags.PRETAX_INCOME_TAGS, False),
    ("real_estate_sale_gain", _tags.REAL_ESTATE_SALE_GAIN_TAGS, False),
    ("real_estate_impairment", _tags.REAL_ESTATE_IMPAIRMENT_TAGS, True),
    ("acquired_intangible_amortization", _tags.ACQUIRED_INTANGIBLE_AMORTIZATION_TAGS, True),
)
# 季报缺数时按营收比例折算年报数的费用细项
_SCALE_WITH_REVENUE = ("cost_of_revenue", "depreciation", "stock_based_compensation", "intangible_capex", "sga_expense",
                       "acquired_intangible_amortization")

Item = Dict[str, Any]


def _day(text: str) -> date:
    return date.fromisoformat(str(text)[:10])


def _items(namespaces: List[Dict[str, Any]], tag: str, unit: str) -> Iterable[Item]:
    for ns in namespaces:
        for it in ((ns.get(tag) or {}).get("units") or {}).get(unit) or []:
            if it.get("end") and isinstance(it.get("val"), (int, float)) and not isinstance(it.get("val"), bool):
                yield it


def _latest(namespaces: List[Dict[str, Any]], tag: str, unit: str, keep: Callable[[Item], bool]) -> Optional[Item]:
    """同一科目下满足条件的条目取最晚提交的一条（后续报告的重述数优先）。"""
    best: Optional[Item] = None
    for it in _items(namespaces, tag, unit):
        if keep(it) and (best is None or str(it.get("filed", "")) > str(best.get("filed", ""))):
            best = it
    return best


def _duration(it: Item) -> Optional[int]:
    return (_day(it["end"]) - _day(it["start"])).days if it.get("start") else None


def _instant(namespaces: List[Dict[str, Any]], tags: Tuple[str, ...], unit: str, end: date, forms: Tuple[str, ...]) -> Tuple[Optional[float], Optional[str]]:
    """按科目优先顺序取某日的时点数（资产负债表、股本）。"""
    for tag in tags:
        it = _latest(namespaces, tag, unit, lambda i: i.get("form") in forms and _day(i["end"]) == end and not i.get("start"))
        if it is not None:
            return float(it["val"]), tag
    return None, None


def _quarter_balance(namespaces: List[Dict[str, Any]], unit: str, end: date, tolerance: float) -> Optional[Dict[str, float]]:
    """季报资产负债表平账校验：总资产 = 负债 + 股东权益（含少数股东与夹层权益）；只缺一边时按另一边推算，与年报口径相同。"""
    get = lambda tags: _instant(namespaces, tags, unit, end, QUARTERLY_FORMS)[0]  # noqa: E731
    assets = get(_tags.ASSETS_TAGS)
    if assets is None or assets <= 0:
        return None
    liab = get(_tags.LIABILITIES_TAGS)
    equity = get(_tags.EQUITY_TOTAL_TAGS)
    if equity is None:
        equity = get(_tags.EQUITY_PARENT_TAGS)
    if equity is not None:
        equity += get(_tags.TEMP_EQUITY_TAGS) or 0.0
    if liab is None and equity is not None:
        total = get(_tags.LIABILITIES_AND_EQUITY_TAGS)
        if total is not None and abs(total - assets) / assets > tolerance:
            return None
        liab = assets - equity
    elif equity is None and liab is not None:
        equity = assets - liab
    if liab is None or equity is None or abs(assets - (liab + equity)) / assets > tolerance:
        return None
    return {"total_assets": assets, "total_liabilities": liab, "stockholders_equity": equity,
            "balance_sheet_abs_diff": abs(assets - (liab + equity)),
            "balance_sheet_rel_diff": abs(assets - (liab + equity)) / assets}


def _latest_quarter(namespaces: List[Dict[str, Any]], unit: str, annual_end: date,
                    rules: Dict[str, Any]) -> Tuple[Optional[Tuple[date, str, Dict[str, float]]], str]:
    """年报之后、同一财年内最新一份资产负债表平账的季报：((季末日, 报告编号, 平账三项), 找不到时的原因)。"""
    ends: Dict[date, Tuple[str, str]] = {}  # 季末日 -> (提交日, 报告编号)
    any_quarterly = False
    for tag in _tags.ASSETS_TAGS:
        for it in _items(namespaces, tag, unit):
            if it.get("form") not in QUARTERLY_FORMS:
                continue
            any_quarterly = True
            end = _day(it["end"])
            if rules["min_days_after_annual"] <= (end - annual_end).days <= rules["max_days_after_annual"]:
                if str(it.get("filed", "")) >= ends.get(end, ("", ""))[0]:
                    ends[end] = (str(it.get("filed", "")), str(it.get("accn", "")))
    if not any_quarterly:
        return None, "没有季报（境外申报公司只按年报披露），沿用年报"
    if not ends:
        return None, "年报之后暂无季报（新季报发布并归档后自动改用），沿用年报"
    for end in sorted(ends, reverse=True):
        sheet = _quarter_balance(namespaces, unit, end, rules["balance_tolerance"])
        if sheet is not None:
            return (end, ends[end][1], sheet), ""
    return None, "年报之后的季报资产负债表不平账，沿用年报"


def _flow_ttm(namespaces: List[Dict[str, Any]], tags: Tuple[str, ...], unit: str, annual_end: date, q_end: date,
             tol: int) -> Tuple[Optional[float], Optional[float]]:
    """近一年 = 年报全年 + 本财年至今 − 上年同期；三个数取自同一科目，按科目优先顺序取第一个三者齐全的。
    返回 (近一年数, 所用科目的年报全年数)。"""
    ytd_start = annual_end + timedelta(days=1)
    for tag in tags:
        annual = _latest(namespaces, tag, unit, lambda i: i.get("form") in ANNUAL_FORMS and abs((_day(i["end"]) - annual_end).days) <= 3
                         and (_duration(i) or 0) >= 300)
        current = _latest(namespaces, tag, unit, lambda i: i.get("form") in QUARTERLY_FORMS and _day(i["end"]) == q_end
                          and i.get("start") and abs((_day(i["start"]) - ytd_start).days) <= tol)
        if annual is None or current is None:
            continue
        length = _duration(current) or 0
        prior = _latest(namespaces, tag, unit, lambda i: i.get("form") in QUARTERLY_FORMS and i.get("start")
                        and abs((_day(i["end"]) - (q_end - timedelta(days=364))).days) <= tol
                        and abs((_duration(i) or 0) - length) <= tol)
        if prior is not None:
            return float(annual["val"]) + float(current["val"]) - float(prior["val"]), float(annual["val"])
    return None, None


def _same_tag_instant(namespaces: List[Dict[str, Any]], tags: Tuple[str, ...], unit: str, annual_end: date,
                      annual_value: Optional[float], q_end: date) -> Optional[float]:
    """季末时点数，只用年报那个数所在的同一科目（避免年报取“现金”、季报取“现金及受限现金”这类口径跳变）。"""
    if annual_value is None:
        return None
    for tag in tags:
        at_annual = _latest(namespaces, tag, unit, lambda i: i.get("form") in ANNUAL_FORMS + QUARTERLY_FORMS
                            and _day(i["end"]) == annual_end and not i.get("start"))
        if at_annual is not None and abs(float(at_annual["val"]) - annual_value) <= max(1.0, abs(annual_value) * 1e-6):
            value, _ = _instant(namespaces, (tag,), unit, q_end, QUARTERLY_FORMS)
            return value
    return None


def _quarter_shares(namespaces: List[Dict[str, Any]], annual_end: date, annual_shares: Optional[float], q_end: date) -> Optional[float]:
    """最新季度的稀释加权股本（单季优先，没有单季用年初至今），且与年报股本同一科目。"""
    if not annual_shares:
        return None
    for tag in _tags.SHARES_TAGS:
        at_annual = _latest(namespaces, tag, "shares", lambda i: abs((_day(i["end"]) - annual_end).days) <= 3)
        if at_annual is None or abs(float(at_annual["val"]) - annual_shares) > annual_shares * 1e-6:
            continue
        quarter = _latest(namespaces, tag, "shares", lambda i: i.get("form") in QUARTERLY_FORMS and _day(i["end"]) == q_end
                          and 55 <= (_duration(i) or 0) <= 118)
        ytd = _latest(namespaces, tag, "shares", lambda i: i.get("form") in QUARTERLY_FORMS and _day(i["end"]) == q_end)
        chosen = quarter or ytd
        return float(chosen["val"]) if chosen is not None and float(chosen["val"]) > 0 else None
    return None


def annual_shares_after_corporate_action(companyfacts: Dict[str, Any], annual_table: Dict[str, Any],
                                         rules: Dict[str, Any]) -> Tuple[Optional[float], Optional[str]]:
    """沿用年报时核对股本：年报稀释股本与年报之后最新一份报告封面的流通股相差超过 share_cover_max_ratio 倍
    （拆股、合股或申报单位错误；例：BKNG 2026 年 1 拆 25，年报 3,264 万股、现价已是拆股后价格），
    返回 (最新封面流通股, 说明)；否则 (None, None)。报价按最新股数计，股本须与之一致。
    """
    shares = annual_table.get("shares")
    try:
        annual_end = _day(annual_table["period"])
    except (KeyError, ValueError):
        return None, None
    if not shares:
        return None, None
    dei = [(companyfacts.get("facts") or {}).get("dei") or {}]
    cover = _latest(dei, "EntityCommonStockSharesOutstanding", "shares",
                    lambda i: _day(i["end"]) > annual_end and float(i.get("val") or 0) > 0)
    if cover is None:
        return None, None
    latest = float(cover["val"])
    limit = rules["share_cover_max_ratio"]
    if 1 / limit <= latest / float(shares) <= limit:
        return None, None
    return latest, (f"年报稀释股本 {float(shares):,.0f} 与最新报告封面流通股 {latest:,.0f}（{cover['end']}）相差过大"
                    "（拆股、合股或申报单位错误），按封面流通股计")


def build_trailing_twelve_months(companyfacts: Dict[str, Any], annual_table: Dict[str, Any],
                                 rules: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
    """在年报估值表基础上生成“最近四个季度”估值表。

    返回 (估值表, 说明)。估值表为 None 时说明里写明原因，调用方继续用年报。
    annual_table 是 OfficialSecEdgarCollector.convert_to_dossier_patch 产出的 raw_financials_table。
    """
    facts = companyfacts.get("facts") or {}
    namespaces = [facts.get("us-gaap") or {}, facts.get("ifrs-full") or {}]
    unit = str(annual_table.get("currency") or "USD").upper()
    try:
        annual_end = _day(annual_table["period"])
    except (KeyError, ValueError):
        return None, "年报截止日不明，沿用年报"
    found, reason = _latest_quarter(namespaces, unit, annual_end, rules)
    if found is None:
        return None, reason
    q_end, accn, sheet = found
    tol = int(rules["date_tolerance_days"])

    # 营业成本：同一份年报申报多个成本科目时取总额那个（见 order_cost_tags_for_company）
    flows = tuple((key, _tags.order_cost_tags_for_company(tags, namespaces) if key == "cost_of_revenue" else tags, take_abs)
                  for key, tags, take_abs in _FLOWS)
    if rules.get("depreciation_tag_sanity_check"):
        dep_tags = _tags.order_depreciation_tags_for_company(
            _tags.depreciation_tags(rules), namespaces, float(rules["depreciation_min_share_of_largest"]))
        flows = tuple((key, dep_tags if key == "depreciation" else tags, take_abs) for key, tags, take_abs in flows)
    pairs = {key: _flow_ttm(namespaces, tags, unit, annual_end, q_end, tol) for key, tags, _abs in flows}
    ttm = {key: pair[0] for key, pair in pairs.items()}
    # 年报资本开支取自补充科目时，季报按同样的科目逐个合计（任一科目对不上就当没取到）
    if annual_table.get("capex_basis"):
        parts = [_flow_ttm(namespaces, (tag,), unit, annual_end, q_end, tol)[0] for tag in str(annual_table["capex_basis"]).split("+")]
        ttm["capex"] = sum(abs(p) for p in parts) if parts and all(p is not None for p in parts) else None
    for key, _, take_abs in _FLOWS:
        if take_abs and ttm[key] is not None:
            ttm[key] = abs(ttm[key])
    if annual_table.get("net_income_basis") == _tags.NET_INCOME_BASIS_COMMON_FALLBACK and ttm["net_income"] is None:
        # 年报净利润取自“归属普通股股东净利润”：近一年也按同一科目
        ttm["net_income"] = _flow_ttm(namespaces, _tags.NET_INCOME_COMMON_FALLBACK_TAGS, unit, annual_end, q_end, tol)[0]
    if annual_table.get("net_income_basis") == _tags.NET_INCOME_BASIS_MINUS_MINORITY and ttm["net_income"] is not None:
        # 年报净利润是合并数减少数股东损益：近一年也同样减去，少数股东损益季报对不上时沿用年报
        minority_ttm, _ = _flow_ttm(namespaces, _tags.MINORITY_NET_INCOME_TAGS, unit, annual_end, q_end, tol)
        ttm["net_income"] = ttm["net_income"] - minority_ttm if minority_ttm is not None else None
    if annual_table.get("operating_income_basis") == "PRETAX_PLUS_INTEREST":
        interest = ttm["interest_expense"] if ttm["interest_expense"] is not None else annual_table.get("interest_expense")
        ttm["operating_income"] = None if ttm["pretax_income"] is None else ttm["pretax_income"] + float(interest or 0.0)
    required = ["revenue", "operating_income", "net_income", "operating_cash_flow"]
    if float(annual_table.get("capex") or 0.0) > 0:
        required.append("capex")
    missing = [k for k in required if ttm[k] is None]
    if missing:
        return None, f"季报缺少可对齐的 {'、'.join(missing)}，沿用年报"
    # 季报营收所用科目的年报全年数须与年报估值表营收一致，否则两者不是同一口径（如年报取总营收、季报只有部分营收）
    annual_rev = float(annual_table.get("revenue") or 0.0)
    same_tag_annual = pairs["revenue"][1]
    if annual_rev <= 0 or abs(same_tag_annual - annual_rev) > annual_rev * rules["annual_match_tolerance"]:
        return None, "季报营收科目与年报营收口径不一致，沿用年报"
    ratio = ttm["revenue"] / annual_rev

    notes: List[str] = []
    table = dict(annual_table)
    table.update({k: ttm[k] for k in required})
    if "capex" not in required:
        table["capex"] = ttm["capex"] if ttm["capex"] is not None else annual_table.get("capex")
    scaled = []
    for key in _SCALE_WITH_REVENUE:
        if ttm[key] is not None:
            table[key] = ttm[key]
        elif annual_table.get(key) is not None:
            table[key] = float(annual_table[key]) * ratio
            scaled.append(key)
    if scaled:
        notes.append(f"{len(scaled)} 项费用细项季报未单列，按营收比例折算年报数")
    if ttm["interest_expense"] is not None:
        table["interest_expense"] = ttm["interest_expense"]
    # 出售房产收益、房产减值是一次性的，不按营收折算：季报能对齐就用最近四个季度，否则沿用年报数并注明
    annual_only = []
    for key in ("real_estate_sale_gain", "real_estate_impairment"):
        if ttm[key] is not None:
            table[key] = ttm[key]
        elif annual_table.get(key) is not None:
            annual_only.append(key)
    if annual_only:
        notes.append("出售房产收益或房产减值季报未单列，沿用年报数")
    rate = effective_tax_rate(ttm["income_tax_expense"], ttm["pretax_income"])
    if rate is not None:
        table.update(income_tax_expense=ttm["income_tax_expense"], pretax_income=ttm["pretax_income"], effective_tax_rate=rate)
    cogs = table.get("cost_of_revenue")
    table["gross_profit"] = (table["revenue"] - cogs) if cogs else float(annual_table.get("gross_profit") or 0.0) * ratio
    # 资本开支未披露时自由现金流同样未披露，不把整笔经营现金流当成自由现金流
    capex_now = table.get("capex")
    table["free_cash_flow"] = table["operating_cash_flow"] - float(capex_now) if capex_now is not None else None

    table.update(sheet, balance_sheet_balanced=True)
    cash = _same_tag_instant(namespaces, _tags.CASH_TAGS, unit, annual_end, annual_table.get("cash"), q_end)
    at_quarter_end: List[str] = []  # 确实取自季度末的时点科目；其余沿用年报日期的数
    if cash is not None and 0.0 <= cash <= sheet["total_assets"] * 1.05:
        table["cash"] = cash
        at_quarter_end.append("cash")
    else:
        notes.append("季报现金无同口径科目，沿用年报")
    if annual_table.get("short_term_investments") is not None:
        sti = _same_tag_instant(namespaces, _tags.SHORT_TERM_INVESTMENT_TAGS, unit, annual_end,
                                annual_table.get("short_term_investments"), q_end)
        if sti is not None and 0.0 <= sti <= sheet["total_assets"]:
            table["short_term_investments"] = sti
            at_quarter_end.append("short_term_investments")
        else:
            notes.append("季报短期投资无同口径科目，沿用年报")
    elif _hygiene_flag("quarter_short_term_investments_when_annual_missing"):
        # 年报没取到短期投资（如英伟达 2026 财年年报的有价证券用公司自定义科目），季报用标准科目列示时按季末数计；
        # 现金科目本身就是“现金及短期投资”合计时不另加
        sti, _ = _instant(namespaces, _tags.SHORT_TERM_INVESTMENT_TAGS, unit, q_end, QUARTERLY_FORMS)
        cash_incl, _ = _instant(namespaces, _tags.CASH_INCLUDING_SHORT_TERM_TAGS, unit, q_end, QUARTERLY_FORMS)
        same_as_cash = cash_incl is not None and table.get("cash") is not None and abs(cash_incl - float(table["cash"])) < 1.0
        if sti is not None and 0.0 < sti <= sheet["total_assets"] and not same_as_cash:
            table["short_term_investments"] = sti
            at_quarter_end.append("short_term_investments")
    # 有息负债：季末各组科目按与年报相同的方式得出合计。季末合计完整、或得出方式与年报相同时采用；
    # 季报列示得比年报少（合计可能偏低）时沿用年报，不混口径
    debt = _tags.compose_debt(lambda tag_group: _instant(namespaces, tag_group, unit, q_end, QUARTERLY_FORMS)[0])
    if debt.total is not None and (debt.basis in _tags.DEBT_COMPLETE_BASES or debt.basis == annual_table.get("total_debt_basis")):
        table.update(total_debt=debt.total, total_debt_basis=debt.basis)
        at_quarter_end.append("total_debt")
        for key, value in (("short_term_debt", debt.short_term), ("long_term_debt", debt.long_term)):
            if value is not None:
                table[key] = value
            else:
                table.pop(key, None)
    elif float(annual_table.get("total_debt") or 0.0) > 0:
        notes.append("季报列示的有息负债科目不全，沿用年报")
    # 母公司股东权益、少数股东权益、优先股：与年报同一科目取季末数，取不到沿用年报
    claims_annual_only = []
    for key, tags in (("parent_equity", _tags.PARENT_EQUITY_TAGS), ("minority_interest", _tags.MINORITY_INTEREST_TAGS),
                      ("preferred_equity", _tags.PREFERRED_EQUITY_TAGS)):
        if annual_table.get(key) is None:
            continue
        value = _same_tag_instant(namespaces, tags, unit, annual_end, annual_table.get(key), q_end)
        if value is not None and 0.0 <= value <= sheet["total_assets"]:
            table[key] = value
        elif key == "parent_equity":
            # 母公司股东权益要与季末总股东权益同一时点才能相减，取不到季末数就不用
            table.pop(key, None)
        else:
            claims_annual_only.append(key)
    if claims_annual_only:
        notes.append("季报少数股东权益或优先股无同口径科目，沿用年报")
    # 商誉：与年报同一科目取季末数，取不到沿用年报（只用于永续期新增投资回报率，不另加说明）
    if annual_table.get("goodwill") is not None:
        goodwill = _same_tag_instant(namespaces, _tags.GOODWILL_TAGS, unit, annual_end, annual_table.get("goodwill"), q_end)
        if goodwill is not None and 0.0 <= goodwill <= sheet["total_assets"]:
            table["goodwill"] = goodwill
    shares = _quarter_shares(namespaces, annual_end, annual_table.get("shares"), q_end)
    cover = _latest([facts.get("dei") or {}], "EntityCommonStockSharesOutstanding", "shares",
                    lambda i: i.get("accn") == accn and float(i.get("val") or 0) > 0)
    limit = rules["share_cover_max_ratio"]
    if shares is not None and cover is not None and not (1 / limit <= shares / float(cover["val"]) <= limit):
        notes.append(f"季报稀释股本 {shares:,.0f} 与同一份季报封面流通股 {float(cover['val']):,.0f} 相差过大"
                     "（疑似申报单位错误），改用封面流通股")
        shares = float(cover["val"])
    if shares is not None:
        table["shares"] = shares
        at_quarter_end.append("shares")
    else:
        notes.append("季报稀释股本无同口径科目，沿用年报")

    table.update({
        "period": q_end.isoformat(),
        "source": f"SEC EDGAR 10-Q (accn: {accn}) 最近四个季度合计；年报 {annual_table.get('source') or ''}".strip(),
        "financial_basis": BASIS_TTM,
        "annual_period": annual_table.get("period"),
        "annual_source": annual_table.get("source"),
        "financial_basis_notes": notes,
        "quarter_end_items": at_quarter_end,
        "quarter_source": f"SEC EDGAR 10-Q (accn: {accn}) 季度末资产负债表",
    })
    summary = f"估值用最近四个季度（截至 {q_end.isoformat()}）：年报全年 + 本财年至今 − 上年同期"
    return table, summary + ("；" + "；".join(notes) if notes else "")
