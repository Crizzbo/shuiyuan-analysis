"""官方财报底账标准化转换映射器 (Official Filing Ingestion Mapper).

遵循 Google Python 编程风格指南与《SPEC-04 六步研究法与官方财报三表契约规范》:
1. 从官方 10-K/Q (SEC) 与决算短信 (JPX EDINET) 结构化事实底账自动对齐、量纲缩放与数据标准化；
2. 执行前置 Stage 1 资产负债表平账自检 ($Total Assets = Total Liabilities + Stockholders' Equity$)；
3. 输出强类型双向契约 (SystemicCompanyInput 与 FirmFinancialFact)，打通从监管事实到底层计算引擎。
"""

# 1. Python 标准库
import json
import math
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple, Union

# 2. 内部核心库 (纯相对导入，解耦外层)
from ..pipeline import SystemicCompanyInput
from .firm_value_added_bridge_engine import FirmFinancialFact

from ._filing_mapper_extractors_mixin import _FilingMapperExtractorsMixin


class BalanceSheetIdentityError(ValueError):
    """官方财报底账资产负债表刚性恒等式破损异常 (偏差超出 ±0.1% 容差)."""
    pass


class IncompleteFilingFactError(ValueError):
    """缺少官方权威财报底账异常 (关键三表科目缺失，严禁生成虚假补数)."""
    pass


class OfficialFilingMapper(_FilingMapperExtractorsMixin):
    """官方财报底账解析与标准输入组装器 (Google Python Style Guide 架构设计)."""

    BALANCE_SHEET_TOLERANCE_RATIO: float = 0.0010  # 刚性 0.1% (0.0010) 平账容差

    UNIT_MULTIPLIERS: Dict[str, float] = {
        "usd": 1.0,
        "cny": 1.0,
        "jpy": 1.0,
        "usd_thousand": 1_000.0,
        "cny_thousand": 1_000.0,
        "jpy_thousand": 1_000.0,
        "usd_million": 1_000_000.0,
        "cny_million": 1_000_000.0,
        "jpy_million": 1_000_000.0,
        "cny_hundred_million": 100_000_000.0,  # 亿元
        "jpy_hundred_million": 100_000_000.0,  # 億円
        "usd_billion": 1_000_000_000.0,
        "jpy_billion": 1_000_000_000.0,
    }

    @classmethod
    def verify_balance_sheet_identity(
        cls,
        total_assets: float,
        total_liabilities: float,
        stockholders_equity: float,
    ) -> Tuple[bool, float, float]:
        """执行 ±0.1% 资产负债表刚性恒等式自检 (Assets = Liabilities + Equity).

        Args:
            total_assets: 总资产标量数值.
            total_liabilities: 总负债标量数值.
            stockholders_equity: 股东权益 (归母净资产) 标量数值.

        Returns:
            Tuple[bool, float, float]: (是否平衡通过, 绝对差异额, 相对偏差比率).

        Raises:
            BalanceSheetIdentityError: 当相对误差超过 0.1% 且绝对误差大于 1.0 时抛出.
        """
        for val in (total_assets, total_liabilities, stockholders_equity):
            if not isinstance(val, (int, float)) or not math.isfinite(val):
                raise BalanceSheetIdentityError(f"会计科目存在非法非有限数值: {val}")
        if total_assets <= 0.0:
            return True, 0.0, 0.0
        diff = abs(total_assets - (total_liabilities + stockholders_equity))
        tolerance = max(1.0, total_assets * cls.BALANCE_SHEET_TOLERANCE_RATIO)
        rel_diff = diff / max(1.0, total_assets)
        if diff > tolerance:
            raise BalanceSheetIdentityError(
                f"官方财报底账资产负债表刚性恒等式严重破损: 总资产 ({total_assets:,.2f}) 与 "
                f"[负债 ({total_liabilities:,.2f}) + 股东权益 ({stockholders_equity:,.2f})] "
                f"差异达 {diff:,.2f} (相对偏差 {rel_diff * 100:.3f}%)，超出 0.1% 刚性容差限度!"
            )
        return True, diff, rel_diff

    @classmethod
    def load_from_file(cls, file_path: Union[str, Path]) -> SystemicCompanyInput:
        """从 JSON 底账文件中加载并解析为 SystemicCompanyInput.

        Args:
            file_path: 目标 JSON 文件物理路径.

        Returns:
            SystemicCompanyInput 结构化企业事实输入模型.

        Raises:
            FileNotFoundError: 当指定路径文件不存在时抛出.
            ValueError: 当传入绝对路径时抛出 (安全约束硬拦截).
        """
        path_obj = Path(file_path) if isinstance(file_path, (str, Path)) else Path(str(file_path))
        if path_obj.is_absolute():
            raise ValueError(f"安全约束硬拦截：财报入口严禁使用绝对路径: {file_path}")

        p = path_obj.resolve()
        if not p.exists():
            raise FileNotFoundError(f"官方财报底账文件不存在: {p}")

        data = json.loads(p.read_text(encoding="utf-8"))
        return cls.map_to_company_input(data)

    @classmethod
    def map_to_company_input(cls, raw: Dict[str, Any]) -> SystemicCompanyInput:
        """将原始结构化财报事实映射为标准 SystemicCompanyInput.

        Args:
            raw: 原始多源输入字典 (包含 facts、财务单位、量纲及附注).

        Returns:
            SystemicCompanyInput 标准化强类型契约.
        """
        # 1. 识别量纲乘数
        unit_str = str(raw.get("financial_unit", "usd")).lower().strip()
        scale = cls.UNIT_MULTIPLIERS.get(unit_str, 1.0)

        # 2. 提取或推断标的概况
        ticker = (
            raw.get("ticker", "UNKNOWN")
            .replace("NASDAQ:", "")
            .replace("NYSE:", "")
            .strip()
            .upper()
        )
        name = raw.get("company", raw.get("company_name", ticker))
        sector = raw.get("sector", "General")

        facts = raw.get("facts", raw)  # 兼容扁平结构与 facts 嵌套结构

        # 现价与对照基准价
        cur_p = cls.parse_optional_financial_number(
            facts.get("market_price", facts.get("current_price")), "market_price"
        )
        # 财报映射可独立于报价执行，未提供报价时保留空状态，由估值入口阻断。
        cur_p = cur_p if cur_p is not None else 0.0
        quote_ts = facts.get("quote_timestamp") or ""
        base_p = float(facts.get("baseline_reference_price", facts.get("high52", cur_p)))
        session = facts.get("market_session", "closed")

        # 3. 三表核心财务科目提取与单位缩放
        # 收入与利润
        rev = float(facts.get("revenue_2026", facts.get("reported_revenue", 0.0))) * scale
        op_inc = (
            float(facts.get("operating_income_2026", facts.get("reported_operating_income", 0.0)))
            * scale
        )
        net_inc = (
            float(facts.get("net_income_2026", facts.get("reported_net_income", 0.0)))
            * scale
        )

        # 现金流与资本开支
        cfo = float(facts.get("cfo_2026", facts.get("reported_operating_cash_flow", 0.0))) * scale
        capex = float(facts.get("capex_2026", facts.get("reported_capex", 0.0))) * scale
        sbc = float(facts.get("sbc_2026", facts.get("stock_based_compensation", 0.0))) * scale

        # 资产负债表三项与现金
        cash = float(facts.get("cash_2026", facts.get("reported_cash", 0.0))) * scale
        restricted_cash = float(facts.get("restricted_cash", 0.0)) * scale
        covenant_cash = float(facts.get("debt_covenant_min_cash", 0.0)) * scale

        # 负债
        cur_debt = float(facts.get("current_debt_2026", 0.0)) * scale
        long_debt = float(facts.get("long_debt_2026", 0.0)) * scale
        if "total_debt" in facts:
            total_debt = float(facts["total_debt"]) * scale
        else:
            total_debt = cur_debt + long_debt

        # 总资产、总负债与股东权益
        tot_assets = float(facts.get("total_assets_2026", facts.get("total_assets", 0.0))) * scale
        tot_liab = float(facts.get("total_liabilities_2026", facts.get("total_liabilities", 0.0))) * scale
        equity = (
            float(
                facts.get(
                    "stockholders_equity_2026",
                    facts.get("stockholders_equity", facts.get("equity", 0.0)),
                )
            )
            * scale
        )

        # 若提供了资产与权益但未提供负债，依会计恒等式补全
        if tot_assets > 0 and tot_liab == 0.0 and equity != 0.0:
            tot_liab = tot_assets - equity
        elif tot_assets == 0.0 and tot_liab > 0 and equity != 0.0:
            tot_assets = tot_liab + equity
        elif tot_assets > 0 and tot_liab > 0 and equity == 0.0:
            equity = tot_assets - tot_liab

        # 股本数量解析
        shares = cls._resolve_shares_outstanding(facts, unit_str)

        # 存货三级细分与附注提取 (原材料、在制品、产成品)
        raw_materials = (
            float(
                facts.get(
                    "raw_materials",
                    facts.get("InventoryRawMaterials", facts.get("原材料及び貯蔵品", 0.0)),
                )
            )
            * scale
        )
        work_in_process = (
            float(
                facts.get(
                    "work_in_process",
                    facts.get("InventoryWorkInProcess", facts.get("仕掛品", 0.0)),
                )
            )
            * scale
        )
        finished_goods = (
            float(
                facts.get(
                    "finished_goods",
                    facts.get(
                        "InventoryFinishedGoods",
                        facts.get("商品及び製品", facts.get("inventories_2026", 0.0)),
                    ),
                )
            )
            * scale
        )
        prior_finished = (
            float(facts.get("prior_finished_goods", facts.get("inventories_2025", finished_goods)))
            * scale
        )
        rev_growth = float(facts.get("revenue_growth_pct", 0.0))

        # 研发投入与资本化附注
        total_rd = (
            float(
                facts.get(
                    "total_rd_spent",
                    facts.get("ResearchAndDevelopmentExpense", facts.get("研究開発費", 0.0)),
                )
            )
            * scale
        )
        cap_rd = (
            float(
                facts.get(
                    "capitalized_rd_amount",
                    facts.get("CapitalizedComputerSoftwareGross", facts.get("開発費", 0.0)),
                )
            )
            * scale
        )

        # 客户集中度与商业微观变量
        top_cust = float(
            facts.get("top_customer_share", facts.get("largest_customer_revenue_share_2026", 0.10))
        )
        top_cust_risk = bool(facts.get("top_customer_risk_flag", False))
        factory_quote = float(facts.get("factory_quote", 0.0))
        wholesale_quote = float(
            facts.get("real_wholesale_quote", facts.get("wholesale_quote", 0.0))
        )
        liab_drain = float(facts.get("contract_liabilities_drain_pct", 0.0))
        cur_dio = float(facts.get("current_dio_days", facts.get("dio", 0.0)))
        prior_dio = float(facts.get("prior_dio_days", cur_dio))

        # 4. 资产负债表平账自检 (±0.1% 刚性容差)
        if tot_assets > 0:
            cls.verify_balance_sheet_identity(tot_assets, tot_liab, equity)

        return SystemicCompanyInput(
            ticker=ticker,
            company_name=name,
            sector=sector,
            quote_timestamp=quote_ts,
            market_session=session,
            current_price=cur_p,
            baseline_reference_price=base_p,
            reported_cash=cash,
            restricted_cash=restricted_cash,
            debt_covenant_min_cash=covenant_cash,
            total_debt=total_debt,
            total_assets=tot_assets,
            total_liabilities=tot_liab,
            stockholders_equity=equity,
            reported_operating_cash_flow=cfo,
            reported_capex=capex,
            maintenance_capex_ratio=float(facts.get("maintenance_capex_ratio", 0.70)),
            stock_based_compensation=sbc,
            reported_revenue=rev,
            reported_operating_income=op_inc,
            reported_net_income=net_inc,
            shares_outstanding=shares,
            raw_materials=raw_materials,
            work_in_process=work_in_process,
            finished_goods=finished_goods,
            prior_finished_goods=prior_finished,
            revenue_growth_pct=rev_growth,
            total_rd_spent=total_rd,
            capitalized_rd_amount=cap_rd,
            top_customer_share=top_cust,
            top_customer_risk_flag=top_cust_risk,
            factory_quote=factory_quote,
            real_wholesale_quote=wholesale_quote,
            contract_liabilities_drain_pct=liab_drain,
            current_dio_days=cur_dio,
            prior_dio_days=prior_dio,
            us_10y_yield=float(facts.get("us_10y_yield", 0.045)),
            usdjpy_rate=float(facts.get("usdjpy_rate", 150.0)),
            vix_index=float(facts.get("vix_index", 20.0)),
            company_beta=float(facts.get("company_beta", 1.2)),
            short_interest_shares=float(facts.get("short_interest_shares", 0.0)),
            free_float_shares=float(facts.get("free_float_shares", shares * 0.95)),
            cost_to_borrow_pct=float(facts.get("cost_to_borrow_pct", 1.0)),
            average_volume_30d=float(facts.get("average_volume_30d", 2_000_000.0)),
            option_target_strike=float(facts.get("option_target_strike", round(cur_p * 1.05, 0))),
            option_expiry_days=int(facts.get("option_expiry_days", 30)),
            option_implied_vol=float(facts.get("option_implied_vol", 0.35)),
        )

    @classmethod
    def parse_financial_number(cls, val: Any) -> float:
        """从各种格式的财务文本中提取标准浮点数值.

        支持典型案例:
        - "$750.0M (现金及国债...)" -> 750,000,000.0
        - "-$380.0M" -> -380,000,000.0
        - "($345.0M)" -> -345,000,000.0
        - "$1.2B" -> 1,200,000,000.0
        - "380.0M 股" -> 380,000,000.0
        - "5,600億円" -> 560,000,000,000.0
        - "890円" -> 890.0

        Args:
            val: 原始待解析对象 (字符串、整数、浮点数或 None).

        Returns:
            提取转换后的标准浮点数值 (解析失败时安全返回 0.0).
        """
        if val is None:
            return 0.0
        if isinstance(val, (int, float)):
            return float(val) if not math.isnan(val) else 0.0

        s = re.sub(r"(\d),(\d{2}\.\d)", r"\1\2", str(val).strip())
        if not s or s.upper() in ["N/A", "NONE", "NULL", "-"]:
            return 0.0

        is_negative = cls._check_negative_sign(s)

        match = re.search(
            r"[-+−–—△▲]?\s*[\$¥￥]?\s*[-+−–—△▲]?\s*"
            r"([0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)\s*"
            r"(BILLION|MILLION|THOUSAND|万亿|万億|千亿|千億|百亿|百億|十亿|十億|"
            r"百万円|百万美元|百万|亿美元|亿日元|亿元|億円|亿|億|万|万円|[BMKbmk])?(?![A-Za-z])",
            s,
            re.IGNORECASE,
        )
        if not match:
            return 0.0

        num_str = match.group(1).replace(",", "")
        num = float(num_str)
        unit = (match.group(2) or "").upper()
        mult = cls._resolve_unit_multiplier(unit)

        val_final = num * mult
        return -val_final if is_negative else val_final

    @classmethod
    def parse_optional_financial_number(
        cls, value: Any, field_name: str
    ) -> Optional[float]:
        """保留未披露科目，拒绝把非法格式、布尔值或非有限数写入事实底账。"""
        if value is None:
            return None
        if isinstance(value, str):
            text = value.strip()
            if text.upper() in {"", "N/A", "NONE", "NULL", "-", "—", "未披露", "缺失"}:
                return None
            if not re.search(r"[0-9]", text):
                raise IncompleteFilingFactError(f"财报科目 {field_name} 无法解析")
        if isinstance(value, bool) or not isinstance(value, (str, int, float)):
            raise IncompleteFilingFactError(f"财报科目 {field_name} 必须为数值或数值文本")
        # 纯数值文本允许科学计数法，带币种和单位的文本继续复用现有解析器。
        if isinstance(value, str):
            try:
                number = float(value.strip().replace(",", ""))
            except ValueError:
                number = cls.parse_financial_number(value)
        else:
            number = cls.parse_financial_number(value)
        if isinstance(value, (int, float)) and not math.isfinite(value):
            raise IncompleteFilingFactError(f"财报科目 {field_name} 必须为有限数")
        if not math.isfinite(number):
            raise IncompleteFilingFactError(f"财报科目 {field_name} 必须为有限数")
        return number

    @classmethod
    def map_dossier_to_company_input(cls, dossier: Dict[str, Any]) -> SystemicCompanyInput:
        """将全息深度档案字典转换为可运算的 SystemicCompanyInput.

        Args:
            dossier: 包含 overview、raw_financials_table、financial_statement_deep_dive 的档案字典.

        Returns:
            SystemicCompanyInput 标准化强类型契约.

        Raises:
            IncompleteFilingFactError: 当缺少官方权威三表关键底账时抛出.
        """
        overview = dossier.get("overview", {})
        ticker = overview.get("ticker", "UNKNOWN").strip().upper()
        company_name = overview.get("company_name", ticker)
        market = overview.get("market", "US").strip().upper()
        sector = overview.get("industry_id", "General")

        raw_fin = dossier.get("raw_financials_table", {})
        def _required_fact(name: str, *aliases: str) -> float:
            for key in (name, *aliases):
                number = cls.parse_optional_financial_number(raw_fin.get(key), key)
                if number is not None:
                    return number
            raise IncompleteFilingFactError(f"公司 {ticker} 档案缺少财报科目 {name}")

        rev = _required_fact("revenue")
        op_inc = _required_fact("operating_income")
        net_inc = _required_fact("net_income")
        tot_assets = _required_fact("total_assets")
        tot_liab = _required_fact("total_liabilities")
        equity = _required_fact("equity", "stockholders_equity", "total_equity")
        cash = _required_fact("cash_and_equivalents")
        total_debt = _required_fact("total_debt")
        shares = _required_fact("shares", "shares_outstanding")
        if shares <= 0:
            raise IncompleteFilingFactError("公司档案必须提供有限正数股数，单位为股")
        capex = abs(_required_fact("capex", "reported_capex"))
        cfo = cls.parse_optional_financial_number(raw_fin.get("operating_cash_flow"), "operating_cash_flow")
        fcf = cls.parse_optional_financial_number(raw_fin.get("free_cash_flow"), "free_cash_flow")
        # 只允许用已披露、同口径科目做现金流恒等变换。
        if cfo is None:
            if fcf is None:
                raise IncompleteFilingFactError("公司档案缺少经营现金流与自由现金流")
            cfo = fcf + capex
        if fcf is None:
            fcf = cfo - capex

        restricted_cash = cls.parse_financial_number(
            raw_fin.get("restricted_cash", raw_fin.get("restricted_deposits", 0.0))
        )
        covenant_cash = cls.parse_financial_number(raw_fin.get("debt_covenant_min_cash", 0.0))
        raw_materials = cls.parse_financial_number(raw_fin.get("raw_materials", 0.0))
        work_in_process = cls.parse_financial_number(raw_fin.get("work_in_process", 0.0))
        finished_goods = cls.parse_financial_number(
            raw_fin.get("finished_goods", raw_fin.get("inventories", 0.0))
        )
        total_rd = cls.parse_financial_number(
            raw_fin.get("total_rd_spent", raw_fin.get("rd_expense", 0.0))
        )
        cap_rd = cls.parse_financial_number(raw_fin.get("capitalized_rd_amount", 0.0))

        deep_dive = dossier.get("financial_statement_deep_dive", {})
        # 从财报深度解读与附注中解构细分科目
        (
            raw_materials,
            work_in_process,
            finished_goods,
            restricted_cash,
            covenant_cash,
            total_rd,
            cap_rd,
        ) = cls._penetrate_deep_dive_metrics(
            deep_dive,
            raw_materials,
            work_in_process,
            finished_goods,
            restricted_cash,
            covenant_cash,
            total_rd,
            cap_rd,
        )

        # 从估值走廊或文本中提取现价与基准对照价
        cur_p, base_p = cls._extract_price_and_baseline(dossier, overview)
        facts_dict = dossier.get("facts", {})
        now_ts = (
            facts_dict.get("quote_timestamp")
            or overview.get("quote_timestamp")
            or raw_fin.get("quote_timestamp")
        )
        if cur_p <= 0.0 or not now_ts:
            raise IncompleteFilingFactError("公司档案缺少有效观测价格或原始行情时间戳")

        # 严格质量门禁：缺少权威财报底账即刻阻断
        if rev <= 0.0 or tot_assets <= 0.0:
            raise IncompleteFilingFactError(
                f"企业 {ticker} 缺少官方权威财报底账（营业收入={rev}, 总资产={tot_assets}），"
                "严禁无中生有推算虚假财务报表。"
            )

        # 资产负债表刚性平账自检 (±0.1% 刚性容差)
        cls.verify_balance_sheet_identity(tot_assets, tot_liab, equity)

        prior_finished = cls.parse_financial_number(
            raw_fin.get("prior_finished_goods", finished_goods)
        )

        supply_chain = dossier.get("supply_chain_analysis", {})
        top_cust, top_cust_risk = cls._extract_supply_chain_metrics(
            supply_chain, raw_fin
        )

        factory_quote = cls.parse_financial_number(raw_fin.get("factory_quote", 0.0))
        wholesale_quote = cls.parse_financial_number(
            raw_fin.get("real_wholesale_quote", raw_fin.get("wholesale_quote", 0.0))
        )
        liab_drain = float(raw_fin.get("contract_liabilities_drain_pct", 0.0))

        return SystemicCompanyInput(
            ticker=ticker,
            company_name=company_name,
            sector=sector,
            quote_timestamp=now_ts,
            market_session="closed",
            current_price=cur_p,
            baseline_reference_price=base_p,
            reported_cash=cash,
            restricted_cash=restricted_cash,
            debt_covenant_min_cash=covenant_cash,
            total_debt=total_debt,
            total_assets=tot_assets,
            total_liabilities=tot_liab,
            stockholders_equity=equity,
            reported_operating_cash_flow=cfo,
            reported_capex=capex,
            maintenance_capex_ratio=0.75,
            stock_based_compensation=0.0,
            reported_revenue=rev,
            reported_operating_income=op_inc,
            reported_net_income=net_inc,
            shares_outstanding=shares,
            raw_materials=raw_materials,
            work_in_process=work_in_process,
            finished_goods=finished_goods,
            prior_finished_goods=prior_finished,
            revenue_growth_pct=0.0,
            total_rd_spent=total_rd,
            capitalized_rd_amount=cap_rd,
            top_customer_share=top_cust,
            top_customer_risk_flag=top_cust_risk,
            factory_quote=factory_quote,
            real_wholesale_quote=wholesale_quote,
            contract_liabilities_drain_pct=liab_drain,
            us_10y_yield=0.044,
            usdjpy_rate=152.0,
            vix_index=20.0,
            company_beta=1.1,
            short_interest_shares=0.0,
            free_float_shares=shares * 0.90,
            cost_to_borrow_pct=2.0,
            average_volume_30d=max(100_000.0, shares * 0.01),
            option_target_strike=round(cur_p, 1),
            option_expiry_days=30,
            option_implied_vol=0.35,
        )

