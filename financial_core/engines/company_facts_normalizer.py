"""单一事实来源 (SSOT) 企业财务事实标准化归口引擎.

统一收口 SEC XBRL/20-F ADR 汇率与股本对齐、东证官方拆股校准、东证对称净资产与债务完整性识别，
确保 DCF 估值走廊、个股全息探针 (KMV / Reverse-DCF / 财务三表) 与 25 模型量化矩阵始终同源同口径。
严格处于四层架构底层 (`financial_core/`)，纯无状态输入驱动，零外层依赖。
"""
from __future__ import annotations

from dataclasses import dataclass, field
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from .adr_fx_normalizer import (
    compute_adr_normalization_details,
    lookup_adr_registry_entry,
    same_currency_adr_share_ratio,
)
from .filing_mapper import OfficialFilingMapper
from .reit_and_relative_valuation import enrich_jp_dossier_table
from .valuation_params import load_valuation_params

VERIFIED_CORPORATE_SPLITS: Dict[str, Tuple[float, float, str]] = {
    "6501": (5.0, 2_000_000_000.0, "2024-07-01 东证 5:1 官方拆股"),
    "6758": (5.0, 2_500_000_000.0, "2024-10-01 东证 5:1 官方拆股"),
    "6762": (5.0, 800_000_000.0, "2024-10-01 东证 5:1 官方拆股"),
}

def registered_us_split_terms(ticker: str) -> Optional[Tuple[float, str, float]]:
    """登记过的美股拆股条款 (比例, 生效日, 拆股前股数上限)；开关关闭、没登记或条款不全时 None。
    登记表在 config/valuation_params.json corporate_actions.us_splits，开关 corporate_actions.registered_splits；
    估值股数与每股股息的拆股换算共用这一份。"""
    cfg = load_valuation_params().get("corporate_actions") or {}
    if not bool(cfg.get("registered_splits", False)):
        return None
    entry = (cfg.get("us_splits") or {}).get(ticker)
    if not isinstance(entry, dict):
        return None
    try:
        ratio = float(entry["ratio"])
        effective = str(entry["effective"])
        max_pre = float(entry["max_pre_split_shares"])
    except (KeyError, TypeError, ValueError):
        return None
    return (ratio, effective, max_pre) if ratio > 0 else None


def registered_us_split(ticker: str, period_end: str, shares: float) -> Optional[Tuple[float, str]]:
    """登记过的美股拆股：最新财报期在生效日之前、股数仍是拆股前口径时返回 (比例, 说明)；否则 None。"""
    terms = registered_us_split_terms(ticker)
    if terms is None:
        return None
    ratio, effective, max_pre = terms
    if shares > max_pre:
        return None
    period_day = str(period_end or "")[:10]
    if len(period_day) == 10 and period_day[4] == "-" and period_day >= effective:
        return None  # 财报期已在拆股之后，股数本来就是拆股后口径
    after = shares * ratio
    return ratio, (f"{effective} 起 {ratio:g} 拆 1：最新财报股数 {shares / 1e6:,.1f} 百万股是拆股前口径，"
                   f"按拆股后 {after / 1e6:,.1f} 百万股计，与现价一致")


_PRIOR_MONETARY_KEYS = (
    "revenue_prior",
    "gross_profit_prior",
    "operating_income_prior",
    "net_income_prior",
    "total_assets_prior",
    "accounts_receivable_prior",
    "depreciation_prior",
    "sga_expense_prior",
    "current_assets_prior",
    "current_liabilities_prior",
    "ppe_net_prior",
    "total_debt_prior",
    "accounts_receivable",
    "current_assets",
    "current_liabilities",
    "working_capital",
    "retained_earnings",
    "ppe_net",
    "sga_expense",
    "real_estate_sale_gain",
    "real_estate_impairment",
    "parent_equity",
    "minority_interest",
    "preferred_equity",
    "preferred_dividends",
    "acquired_intangible_amortization",
    "goodwill",
)


def detect_foreign_reporting_currency(
    *,
    data_dir: Path,
    clean_ticker: str,
    expected_currency: str,
    source_filing: str,
    dossier: Optional[Dict[str, Any]] = None,
    raw_table: Optional[Dict[str, Any]] = None,
) -> Optional[str]:
    """检测原始财报币种是否与市场计价币种冲突。

    财报表自带币种时一律比对（加拿大公司常用 10-K、6-K 申报加元财报，不只 20-F/40-F）；
    表里没有币种时，只对 20-F/40-F 去原始财报里找。
    """
    rt = raw_table or {}
    filing_ccy = rt.get("reporting_currency") or rt.get("currency")
    if not filing_ccy and not any(tag in str(source_filing or "") for tag in ("20-F", "40-F")):
        return None
    if not filing_ccy:
        cik_raw = str(((dossier or {}).get("overview") or {}).get("cik") or "").strip()
        if not cik_raw:
            prog_p = data_dir / "pipeline_state" / "sec_collection_progress.json"
            if prog_p.is_file():
                try:
                    prog_data = json.loads(prog_p.read_text(encoding="utf-8"))
                    cik_raw = str(((prog_data.get("records") or {}).get(clean_ticker) or {}).get("cik") or "").strip()
                except Exception:
                    cik_raw = ""
        if cik_raw:
            cik_path = data_dir / "official_filings" / "sec" / f"CIK{cik_raw.zfill(10)}.json"
            if cik_path.is_file():
                try:
                    cd = json.loads(cik_path.read_text(encoding="utf-8"))
                    for tax in ("ifrs-full", "us-gaap"):
                        for tag, obj in (cd.get("facts", {}).get(tax, {}) or {}).items():
                            if "Revenue" in tag or "Assets" in tag or "CashAndCashEquivalents" in tag:
                                for u in (obj.get("units") or {}).keys():
                                    if u not in ("shares", "pure") and len(u) == 3 and u.isalpha():
                                        filing_ccy = u
                                        break
                            if filing_ccy:
                                break
                        if filing_ccy:
                            break
                except Exception:
                    pass
    if filing_ccy and str(filing_ccy).upper() != str(expected_currency).upper():
        return str(filing_ccy).upper()
    return None


@dataclass
class NormalizedCompanyFacts:
    """经单一口径边界归一化后的完整企业财务事实."""

    ticker: str
    market: str
    display_currency: str
    currency_symbol: str
    source_filing: str
    period_end: str
    has_audited_statement: bool
    revenue: Optional[float]
    cost_of_revenue: Optional[float]
    gross_profit: Optional[float]
    operating_income: Optional[float]
    net_income: Optional[float]
    operating_cash_flow: Optional[float]
    capex: Optional[float]
    free_cash_flow: Optional[float]
    total_assets: Optional[float]
    total_liabilities: Optional[float]
    stockholders_equity: Optional[float]
    cash: Optional[float]
    total_debt: Optional[float]
    net_debt: Optional[float]  # 有息负债 − 现金 − 短期投资（金融业不减短期投资）
    diluted_shares: Optional[float]
    short_term_debt: Optional[float] = None
    long_term_debt: Optional[float] = None
    inventory: Optional[float] = None
    depreciation: Optional[float] = None
    intangible_capex: Optional[float] = None
    stock_based_compensation: Optional[float] = None
    effective_tax_rate: Optional[float] = None
    interest_expense: Optional[float] = None
    revenue_cagr_3y: Optional[float] = None
    fcf_cagr_3y: Optional[float] = None
    extra_fields: Dict[str, Optional[float]] = field(default_factory=dict)
    is_balanced: Optional[bool] = None
    balance_diff: Optional[float] = None
    balance_rel_ratio: Optional[float] = None
    fx_multiplier: float = 1.0
    shares_ratio: float = 1.0
    adr_currency_blocked: Optional[str] = None
    # 申报 20-F/40-F 但换股比例未登记（valuation_params.adr.block_unregistered_foreign_filers）
    adr_ratio_unregistered: bool = False
    debt_unverified_equity_only: bool = False
    adr_fx_diag: Optional[str] = None
    jp_enrich_diag: Optional[str] = None
    short_term_investments: Optional[float] = None  # 可随时变现的短期投资；金融业为 None
    jp_split_diag: Optional[str] = None
    normalized_table: Dict[str, Any] = field(default_factory=dict)
    diagnostics: List[str] = field(default_factory=list)


def _first_present(mapping: Dict[str, Any], *keys: str) -> Any:
    for k in keys:
        if mapping.get(k) is not None:
            return mapping.get(k)
    return None


def _parse_field(mapping: Dict[str, Any], target_key: str, *aliases: str) -> Optional[float]:
    raw = _first_present(mapping, target_key, *aliases)
    if raw is None or raw == "":
        return None
    return OfficialFilingMapper.parse_optional_financial_number(raw, target_key)


_CAPTIVE_FINANCE_FILE = Path(__file__).resolve().parents[2] / "config" / "captive_finance_debt.json"


def _captive_finance_debt(ticker: str, debt: float) -> Optional[Tuple[float, float, str]]:
    """旗下金融子公司（如 GM Financial）的借款是放贷、租车的经营负债，从合并有息负债里扣除。

    借款既按经营负债处理，金融资产的净投入（新放贷款、新购租赁车减回收）超过借款增加的部分
    也是经营投入，按登记的 finance_cash_flow_adjustment 从自由现金流里扣（返回值第二项，未登记为 0）。

    开关 valuation_params.capital_structure.exclude_captive_finance_debt；登记见 config/captive_finance_debt.json。
    合并有息负债须不低于登记的金融子公司借款与制造业务借款之和的 90%，否则视为口径不同，不扣。
    """
    cfg = load_valuation_params().get("capital_structure") or {}
    if not cfg.get("exclude_captive_finance_debt"):
        return None
    try:
        reg = json.loads(_CAPTIVE_FINANCE_FILE.read_text(encoding="utf-8")).get("companies") or {}
    except (OSError, ValueError):
        return None
    meta = reg.get(str(ticker or "").strip().upper())
    if not isinstance(meta, dict) or not str(meta.get("source") or "").strip():
        return None
    try:
        fin = float(meta.get("finance_debt") or 0)
        ind = float(meta.get("industrial_debt") or 0)
    except (TypeError, ValueError):
        return None
    if not (fin > 0 and debt >= (fin + ind) * 0.9):
        return None
    left = round(debt - fin, 0)
    try:
        cf_adj = float(meta.get("finance_cash_flow_adjustment") or 0.0)
    except (TypeError, ValueError):
        cf_adj = 0.0
    if not str(meta.get("cash_flow_source") or "").strip():
        cf_adj = 0.0
    return left, cf_adj, (
        f"金融子公司借款不计入净负债：{meta.get('segment')} 借款 ${fin / 1e9:,.1f}B（{meta.get('as_of')} 年报分部列示）用于车贷和租赁，"
        f"由对应应收款偿还；有息负债按扣除后的 ${left / 1e9:,.1f}B 计"
        + (f"；同一口径下，金融资产净投入超出借款增加的 ${-cf_adj / 1e9:,.2f}B 从自由现金流里扣除" if cf_adj < 0 else "")
    )


def _payment_platform_basis(ticker: str, revenue: Optional[float], period_end: str) -> Optional[Tuple[float, float, str]]:
    """支付平台（如美客多）：经营现金流混着用户存款，放贷支出又记在投资活动，改用公司自己披露的口径。

    返回 (自由现金流, 有息负债, 说明)。登记的是“公司披露的调整后自由现金流 ÷ 同期营收”，乘以当期营收；
    登记期内正好等于披露数，新季报出来而未重新登记时沿用旧比例并写明，不退回把用户存款算进来的旧口径。
    开关与登记文件同 _captive_finance_debt。
    """
    if not (load_valuation_params().get("capital_structure") or {}).get("exclude_captive_finance_debt"):
        return None
    try:
        reg = json.loads(_CAPTIVE_FINANCE_FILE.read_text(encoding="utf-8")).get("payment_platforms") or {}
    except (OSError, ValueError):
        return None
    meta = reg.get(str(ticker or "").strip().upper())
    if not isinstance(meta, dict) or not revenue or revenue <= 0:
        return None
    ratio = float(meta["adjusted_free_cash_flow"]) / float(meta["revenue"])
    fcf, debt, as_of = round(revenue * ratio, 2), float(meta["corporate_debt"]), str(meta["as_of"])
    stale = "" if str(period_end).startswith(as_of) else f"；尚未按 {period_end or '本期'} 财报重新登记，沿用 {as_of} 的比例与借款"
    return fcf, debt, (
        f"支付平台现金流按公司披露口径：{meta.get('segment')} 的经营现金流含用户存在平台的钱，放贷支出又记在投资活动；"
        f"改用公司披露的调整后自由现金流（截至 {as_of} 最近四个季度占营收 {ratio * 100:.1f}%），本期计 ${fcf / 1e9:,.2f}B；"
        f"有息负债扣除放贷专用借款后按 ${debt / 1e9:,.1f}B 计{stale}"
    )


def _add_registered_other_share_classes(
    ticker: str, shares: float, data_dir: Path
) -> Optional[Tuple[float, str]]:
    """登记表写明公司还有另一类同权股份（如 Petrobras 的优先股）时，把它加进股数。

    只在财报股数与登记的普通股数相差 5% 以内时才加，避免财报已含两类股时重复计入。
    """
    meta = lookup_adr_registry_entry(ticker, data_dir)
    if not meta:
        return None
    try:
        other = float(meta.get("other_share_class_shares") or 0)
        ordinary = float(meta.get("registered_ordinary_shares") or 0)
    except (TypeError, ValueError):
        return None
    if not (math.isfinite(other) and other > 0 and math.isfinite(ordinary) and ordinary > 0):
        return None
    if not str(meta.get("other_share_class_source") or "").strip():
        return None
    if abs(shares - ordinary) / ordinary > 0.05:
        return None
    total = round(shares + other, 0)
    return total, f"登记表注明另有 {other / 1e9:.2f}B 股同权股份，股数按合计 {total / 1e9:.2f}B 股计"


def build_normalized_company_facts(
    *,
    ticker: str,
    market: str,
    display_currency: str,
    raw_table: Optional[Dict[str, Any]],
    dossier: Optional[Dict[str, Any]],
    sec_rec: Optional[Dict[str, Any]] = None,
    cur_price: Optional[float] = None,
    quotes_map: Optional[Dict[str, Dict[str, Any]]] = None,
    data_dir: Optional[Path] = None,
    is_financial_industry: bool = False,
) -> NormalizedCompanyFacts:
    """将原始 SEC/东证档案统一归口为单一标准币种与拆股后财务事实对象."""
    clean_tk = ticker.strip().upper()
    mkt = market.upper()
    ccy = display_currency.upper()
    sym = "¥" if ccy == "JPY" else "$"
    tbl: Dict[str, Any] = dict(raw_table or {})
    ov = (dossier or {}).get("overview") or {}
    facts_blk = (dossier or {}).get("facts") or {}

    if not tbl and isinstance(sec_rec, dict):
        if sec_rec.get("revenue") is not None:
            tbl.setdefault("revenue", sec_rec.get("revenue"))
        if sec_rec.get("total_assets") is not None:
            tbl.setdefault("total_assets", sec_rec.get("total_assets"))

    source_filing = str(
        _first_present(tbl, "source", "source_filing")
        or ov.get("source_filing")
        or (dossier or {}).get("source_filing")
        or (sec_rec or {}).get("source_filing")
        or ((dossier or {}).get("file_name") if raw_table else "")
        or ""
    ).strip()
    period_end = str(
        _first_present(tbl, "period", "period_end")
        or ov.get("fiscal_period")
        or (dossier or {}).get("period")
        or (sec_rec or {}).get("fiscal_year_end")
        or ""
    ).strip()
    if raw_table and dossier and not period_end:
        import re as _re
        rev_mix_txt = str(ov.get("revenue_mix") or "")
        m_fy = _re.search(r"FY\s*20\d{2}", rev_mix_txt)
        period_end = m_fy.group(0).replace(" ", "") if m_fy else "FY_BATCH"
    has_stmt = bool((raw_table or sec_rec) and source_filing and period_end)

    diagnostics: List[str] = []
    fx_mult = 1.0
    shares_ratio = 1.0
    adr_blocked: Optional[str] = None
    adr_diag: Optional[str] = None
    adr_fx_applied = False
    adr_ratio_unregistered = False

    if has_stmt and data_dir is not None:
        mismatch_ccy = detect_foreign_reporting_currency(
            data_dir=data_dir,
            clean_ticker=clean_tk,
            expected_currency=ccy,
            source_filing=source_filing,
            dossier=dossier,
            raw_table=tbl,
        )
        if mismatch_ccy:
            details = (
                compute_adr_normalization_details(
                    ticker=clean_tk,
                    reporting_ccy=mismatch_ccy,
                    market_ccy=ccy,
                    raw_table=tbl,
                    cur_price=float(cur_price),
                    quotes_map=quotes_map or {},
                    data_dir=data_dir,
                )
                if (cur_price is not None and cur_price > 0)
                else None
            )
            if details is not None:
                tbl = details["normalized_table"]
                adr_diag = details["diagnostic"]
                fx_mult = float(details["fx_multiplier"])
                shares_ratio = float(details["shares_ratio"])
                adr_fx_applied = True
                diagnostics.append(adr_diag)
            else:
                adr_blocked = mismatch_ccy

    is_foreign_filer = any(tag in source_filing for tag in ("20-F", "40-F"))
    adr_cfg = (load_valuation_params().get("adr") or {}) if (has_stmt and data_dir is not None and is_foreign_filer) else {}
    if adr_cfg and adr_blocked is None and not adr_fx_applied:
        if lookup_adr_registry_entry(clean_tk, data_dir) is None:
            # 场外交易的 5 字母、F 结尾代码是普通股本身，1 份 = 1 股
            is_otc_ordinary = len(clean_tk) == 5 and clean_tk.endswith("F")
            if bool(adr_cfg.get("block_unregistered_foreign_filers", False)) and not is_otc_ordinary:
                adr_ratio_unregistered = True

    tbl, jp_diag, debt_unverified = enrich_jp_dossier_table(
        market=mkt,
        raw_table=tbl,
        dossier=dossier,
        is_financial_industry=is_financial_industry,
    )
    if jp_diag:
        diagnostics.append(jp_diag)

    cash = _parse_field(tbl, "cash_and_equivalents", "cash")
    if cash is not None and tbl.get("cash_and_equivalents") is None:
        tbl["cash_and_equivalents"] = cash

    shares = _parse_field(tbl, "shares", "shares_outstanding", "diluted_shares")
    if shares is None and facts_blk.get("shares_outstanding") is not None:
        shares = OfficialFilingMapper.parse_optional_financial_number(facts_blk.get("shares_outstanding"), "shares")

    jp_split_diag: Optional[str] = None
    if shares is not None and shares > 0 and clean_tk in VERIFIED_CORPORATE_SPLITS:
        sp_mult, sh_thresh, sp_label = VERIFIED_CORPORATE_SPLITS[clean_tk]
        if shares < sh_thresh:
            shares = round(shares * sp_mult, 0)
            tbl["shares"] = shares
            if tbl.get("shares_outstanding") is not None:
                tbl["shares_outstanding"] = shares
            if tbl.get("diluted_shares") is not None:
                tbl["diluted_shares"] = shares
            jp_split_diag = f"已按 {sp_label} 比例校准稀释股本至拆股后口径 ({shares / 1e9:.2f}B 股)"
    elif shares is not None and shares > 0 and mkt == "US":
        us_split = registered_us_split(clean_tk, period_end, shares)
        if us_split is not None:
            ratio, note = us_split
            shares = round(shares * ratio, 0)
            for key in ("shares", "shares_outstanding", "diluted_shares"):
                if tbl.get(key) is not None:
                    tbl[key] = shares
            jp_split_diag = note

    if (
        adr_cfg
        and bool(adr_cfg.get("add_registered_other_share_classes", False))
        and adr_blocked is None
        and not adr_fx_applied
        and shares is not None
        and shares > 0
    ):
        other_diag = _add_registered_other_share_classes(clean_tk, shares, data_dir)
        if other_diag is not None:
            shares, msg = other_diag
            for sk in ("shares", "shares_outstanding", "diluted_shares"):
                if tbl.get(sk) is not None:
                    tbl[sk] = shares
            diagnostics.append(msg)

    if (
        adr_cfg
        and bool(adr_cfg.get("apply_same_currency_ratio", False))
        and adr_blocked is None
        and not adr_fx_applied
        and shares is not None
        and shares > 0
    ):
        same_ratio = same_currency_adr_share_ratio(clean_tk, ccy, data_dir)
        if same_ratio is not None and abs(same_ratio - 1.0) > 1e-9:
            shares = round(shares / same_ratio, 0)
            for sk in ("shares", "shares_outstanding", "diluted_shares"):
                if tbl.get(sk) is not None:
                    tbl[sk] = shares
            shares_ratio = same_ratio
            adr_diag = f"在美上市证券 1 份 = {same_ratio:g} 股普通股，股数已折成约 {shares / 1e6:.1f}M 份"
            diagnostics.append(adr_diag)

    rev = _parse_field(tbl, "revenue", "operating_revenue")
    cogs = _parse_field(tbl, "cost_of_revenue")
    gp = _parse_field(tbl, "gross_profit")
    if cogs is None and gp == 0.0:  # 旧采集器在营业成本缺失时把毛利记成 0，按未披露处理
        gp = None
        tbl["gross_profit"] = None
    op_inc = _parse_field(tbl, "operating_income")
    net_inc = _parse_field(tbl, "net_income")
    ocf = _parse_field(tbl, "operating_cash_flow")
    capex = _parse_field(tbl, "capex")
    fcf = _parse_field(tbl, "free_cash_flow")
    if fcf is None and ocf is not None and capex is not None:
        fcf = ocf - abs(capex)

    assets = _parse_field(tbl, "total_assets")
    liab = _parse_field(tbl, "total_liabilities")
    eq = _parse_field(tbl, "stockholders_equity", "equity", "total_equity")
    debt = _parse_field(tbl, "total_debt")
    if debt is not None and debt > 0:
        captive = _captive_finance_debt(clean_tk, debt)
        if captive is not None:
            debt, cf_adj, captive_msg = captive
            tbl["total_debt"] = debt
            if fcf is not None and cf_adj:
                fcf = round(fcf + cf_adj, 2)
            diagnostics.append(captive_msg)
    platform = _payment_platform_basis(clean_tk, _parse_field(tbl, "revenue"), period_end)
    if platform is not None:
        fcf, debt, platform_msg = platform
        tbl["total_debt"] = debt
        diagnostics.append(platform_msg)
    # 可随时变现的短期投资与现金一起抵减有息负债；银行、保险的投资是经营资产，不抵减
    sti = None if is_financial_industry else _parse_field(tbl, "short_term_investments")
    liquid = (cash + (sti or 0.0)) if cash is not None else None
    net_debt = (debt - liquid) if (debt is not None and liquid is not None) else None

    is_bal: Optional[bool] = None
    b_diff: Optional[float] = None
    b_rel: Optional[float] = None
    if assets is not None and liab is not None and eq is not None and assets > 0:
        is_bal, b_diff, b_rel = OfficialFilingMapper.verify_balance_sheet_identity(
            total_assets=assets,
            total_liabilities=liab,
            stockholders_equity=eq,
        )
    elif sec_rec and sec_rec.get("is_balanced") is not None:
        is_bal = bool(sec_rec.get("is_balanced"))
        b_diff = float(sec_rec.get("balance_sheet_diff") or 0.0)

    extra: Dict[str, Optional[float]] = {}
    for k in _PRIOR_MONETARY_KEYS:
        v = _parse_field(tbl, k)
        if v is not None and fx_mult != 1.0:
            v = round(v * fx_mult, 2)
        extra[k] = v
    if extra.get("working_capital") is None and extra.get("current_assets") is not None and extra.get("current_liabilities") is not None:
        extra["working_capital"] = float(extra["current_assets"]) - float(extra["current_liabilities"])

    inv = _parse_field(tbl, "inventory")
    if inv is None and facts_blk.get("finished_goods") is not None:
        inv = OfficialFilingMapper.parse_optional_financial_number(facts_blk.get("finished_goods"), "inventory")
        if inv is not None and fx_mult != 1.0:
            inv = round(inv * fx_mult, 2)
    elif inv is not None and fx_mult != 1.0 and "inventory" not in (
        # ADR normalizer preserves inventory if already scaled vs raw; scale safely if omitted from _MONETARY_KEYS
        tbl.get("_scaled_keys") or ()
    ):
        # _MONETARY_KEYS did not include inventory yet; scale once when fx_mult != 1.0
        inv = round(inv * fx_mult, 2)

    tbl.update({
        "cash_and_equivalents": cash,
        "source_filing": source_filing,
        "period": period_end,
        "total_debt": debt,
    })
    if fcf is not None:
        tbl["free_cash_flow"] = fcf
    if shares is not None:
        tbl["shares"] = shares

    return NormalizedCompanyFacts(
        ticker=clean_tk,
        market=mkt,
        display_currency=ccy,
        currency_symbol=sym,
        source_filing=source_filing,
        period_end=period_end,
        has_audited_statement=has_stmt,
        revenue=rev,
        cost_of_revenue=cogs,
        gross_profit=gp,
        operating_income=op_inc,
        net_income=net_inc,
        operating_cash_flow=ocf,
        capex=capex,
        free_cash_flow=fcf,
        total_assets=assets,
        total_liabilities=liab,
        stockholders_equity=eq,
        cash=cash,
        total_debt=debt,
        net_debt=net_debt,
        short_term_investments=sti,
        diluted_shares=shares,
        short_term_debt=_parse_field(tbl, "short_term_debt"),
        long_term_debt=_parse_field(tbl, "long_term_debt"),
        inventory=inv,
        depreciation=_parse_field(tbl, "depreciation"),
        intangible_capex=_parse_field(tbl, "intangible_capex"),
        stock_based_compensation=_parse_field(tbl, "stock_based_compensation"),
        effective_tax_rate=_parse_field(tbl, "effective_tax_rate"),
        interest_expense=_parse_field(tbl, "interest_expense"),
        revenue_cagr_3y=_parse_field(tbl, "revenue_cagr_3y"),
        fcf_cagr_3y=_parse_field(tbl, "fcf_cagr_3y"),
        extra_fields=extra,
        is_balanced=is_bal,
        balance_diff=round(b_diff, 2) if b_diff is not None else None,
        balance_rel_ratio=b_rel,
        fx_multiplier=fx_mult,
        shares_ratio=shares_ratio,
        adr_currency_blocked=adr_blocked,
        adr_ratio_unregistered=adr_ratio_unregistered,
        debt_unverified_equity_only=debt_unverified,
        adr_fx_diag=adr_diag,
        jp_enrich_diag=jp_diag,
        jp_split_diag=jp_split_diag,
        normalized_table=tbl,
        diagnostics=diagnostics,
    )


def scale_sec_history_and_quarter_for_adr(
    history: List[Dict[str, Any]],
    q_pulse: Optional[Dict[str, Any]],
    fx_multiplier: float,
    shares_ratio: float,
    display_currency: str,
) -> Tuple[List[Dict[str, Any]], Optional[Dict[str, Any]]]:
    """将 20-F/40-F ADR 的多年历史与单季脉搏按相同实盘汇率及股本比例对齐至交易币种."""
    if abs(fx_multiplier - 1.0) < 1e-9 and abs(shares_ratio - 1.0) < 1e-9:
        return history, q_pulse
    scaled_hist: List[Dict[str, Any]] = []
    for row in history:
        nr = dict(row)
        for mk in ("revenue", "net_income", "free_cash_flow", "intangible_capex", "cash", "total_debt"):
            v = nr.get(mk)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                nr[mk] = round(float(v) * fx_multiplier, 2)
        if shares_ratio > 0 and isinstance(nr.get("diluted_shares"), (int, float)):
            nr["diluted_shares"] = round(float(nr["diluted_shares"]) / shares_ratio, 0)
        nr["currency"] = display_currency
        scaled_hist.append(nr)

    scaled_q: Optional[Dict[str, Any]] = None
    if isinstance(q_pulse, dict):
        scaled_q = dict(q_pulse)
        for mk in ("revenue", "operating_income", "net_income"):
            v = scaled_q.get(mk)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v):
                scaled_q[mk] = round(float(v) * fx_multiplier, 2)
        scaled_q["currency"] = display_currency
    return scaled_hist, scaled_q


def build_statement_metrics_dict(norm: NormalizedCompanyFacts) -> Dict[str, Any]:
    """构建标准统一的三表探针输出指标（杜绝混合币种与未换算附表科目）."""
    rev = norm.revenue
    gp = norm.gross_profit
    ebit = norm.operating_income
    ni = norm.net_income
    fcf = norm.free_cash_flow
    eq = norm.stockholders_equity
    debt = norm.total_debt
    cash = norm.cash
    return {
        "currency": norm.display_currency,
        "revenue": rev,
        "gross_profit": gp,
        "operating_income": ebit,
        "net_income": ni,
        "operating_cash_flow": norm.operating_cash_flow,
        "capex": norm.capex,
        "free_cash_flow": fcf,
        "total_assets": norm.total_assets,
        "total_liabilities": norm.total_liabilities,
        "stockholders_equity": eq,
        "total_debt": debt,
        "cash": cash,
        "shares": norm.diluted_shares,
        "short_term_investments": norm.short_term_investments,
        "net_cash": -norm.net_debt if norm.net_debt is not None else None,
        "gross_margin_pct": round((gp / rev) * 100.0, 2) if (gp is not None and rev and rev > 0) else None,
        "operating_margin_pct": round((ebit / rev) * 100.0, 2) if (ebit is not None and rev and rev > 0) else None,
        "fcf_conversion_pct": round((fcf / ni) * 100.0, 2) if (fcf is not None and ni and ni != 0) else None,
        "roe_pct": round((ni / eq) * 100.0, 2) if (ni is not None and eq and eq > 0) else None,
        "debt_to_equity_pct": round((debt / eq) * 100.0, 2) if (debt is not None and eq and eq > 0) else None,
        "raw_table": norm.normalized_table,
    }
