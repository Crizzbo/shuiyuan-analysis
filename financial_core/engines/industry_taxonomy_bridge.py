"""三层行业分类映射桥梁 (Three-Tier Industry Taxonomy Bridge).

物理架构定界 (Layer 1: financial_core):
- 纯净底层架构，纯相对导入，零外层依赖;
- 承担将个股代码/业务标签、全系统 41 个细分行业契约、以及 OECD ICIO 12 大宏观投入产出部门
  进行严格的双向映射与一致性断言;
- 为宏观列昂惕夫投入产出双对偶价格传导与微观企业增加值分配提供统一行业枢纽。
"""

import json
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple

from .industry_catalog_data import (
    GICS_EXACT_MAP,
    INDUSTRY_ALIAS_MAP,
    INDUSTRY_RECORDS,
    JPX_EXACT_MAP,
    IndustryMappingRecord,
)


class IndustryTaxonomyBridge:
    """三层行业分类映射桥梁中枢."""

    _RECORDS: Dict[str, IndustryMappingRecord] = INDUSTRY_RECORDS
    _ALIAS_MAP: Dict[str, str] = INDUSTRY_ALIAS_MAP
    _GICS_EXACT_MAP: Dict[str, str] = GICS_EXACT_MAP
    _JPX_EXACT_MAP: Dict[str, str] = JPX_EXACT_MAP

    _UNIVERSE_META_CACHE: Optional[Dict[str, Tuple[str, str, str]]] = None
    _SEC_SIC_CACHE: Optional[Dict[str, Dict[str, Any]]] = None
    _INDUSTRY_TICKERS_CACHE: Optional[Dict[str, List[str]]] = None
    _MANUAL_CACHE: Optional[Dict[str, str]] = None
    _JPX_REIT_CACHE: Optional[frozenset] = None

    # 高确定性核心标的代码特征优先兜底（公司页归类与行业成员名单共用）
    _EXPLICIT_TICKER_MAP: Dict[str, str] = {
        **{k: "semiconductors" for k in ("NVDA", "AMD", "INTC", "TSM", "ASML", "QCOM", "AVGO", "TXN", "MU", "ARM")},
        **{k: "semi_equipment" for k in ("AMAT", "LRCX", "KLAC", "8035", "6857", "6146")},
        **{k: "biotech" for k in ("RXRX", "MRNA", "BIIB", "VRTX", "REGN", "BNTX", "ILMN", "GILD", "AMGN")},
        **{k: "pharma" for k in ("PFE", "JNJ", "LLY", "ABBV", "NVO", "MRK", "VTRS", "BMY")},
        **{k: "food_beverage" for k in ("000858", "600519", "000568", "KO", "PEP", "BUD", "MDLZ")},
        **{k: "software" for k in ("MSFT", "ORCL", "CRM", "SAP", "ADBE", "SNOW", "PLTR", "PTC", "NOW", "INTU", "BRZE", "TOST")},
        # IONQ：SEC 登记为计算机系统集成（7373），主营销售量子计算机整机与算力，按科技硬件对比
        **{k: "hardware" for k in ("AAPL", "DELL", "HPQ", "STX", "WDC", "SONY", "6758", "IONQ")},
        **{k: "banks" for k in ("JPM", "BAC", "WFC", "C", "GS", "MS", "8306", "8316")},
        **{k: "autos" for k in ("TSLA", "TM", "F", "GM", "RACE", "7203", "7267")},
        # 金矿与贵金属：巴里克 2026-12 起用代码 B（SEC 登记名 BARRICK MINING CORP，底账无行业代码）
        **{k: "mining" for k in ("B", "NEM", "AEM", "WPM", "FNV")},
        # 软银集团：东证业种为信息通信业，实质为投资控股公司（与 GICS 综合控股的归法一致）
        "9984": "asset_management",
    }

    @staticmethod
    def gross_margin_not_applicable_reason(industry_id: str) -> Optional[str]:
        """该行业不比毛利率的原因（config/industry_peer_exclusions.json 的 gross_margin_not_applicable 节），否则 None."""
        path = Path(__file__).resolve().parents[2] / "config" / "industry_peer_exclusions.json"
        try:
            cfg = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return ((cfg.get("gross_margin_not_applicable") or {}).get("industries") or {}).get(industry_id) or None

    @classmethod
    def get_manual_classification(cls) -> Dict[str, str]:
        """手工行业归类（config/industry_manual_classification.json）：代码 → 行业；关闭时为空."""
        if cls._MANUAL_CACHE is None:
            path = Path(__file__).resolve().parents[2] / "config" / "industry_manual_classification.json"
            mapping: Dict[str, str] = {}
            try:
                cfg = json.loads(path.read_text(encoding="utf-8"))
                if cfg.get("enabled"):
                    for ind_id, tickers in (cfg.get("industries") or {}).items():
                        if ind_id in cls._RECORDS:
                            for t in tickers:
                                mapping[str(t).strip().upper()] = ind_id
            except (OSError, ValueError):
                mapping = {}
            cls._MANUAL_CACHE = mapping
        return cls._MANUAL_CACHE

    @classmethod
    def get_jpx_reit_codes(cls) -> frozenset:
        """东证 REIT 市场区分里的房地产投资信托代码（industry_manual_classification.json 的 jpx_reit_segment）；关闭时为空."""
        if cls._JPX_REIT_CACHE is None:
            codes = set()
            root = Path(__file__).resolve().parents[2]
            try:
                cfg = (json.loads((root / "config" / "industry_manual_classification.json").read_text(encoding="utf-8"))
                       .get("jpx_reit_segment") or {})
                if cfg.get("enabled"):
                    seg = str(cfg.get("segment") or "")
                    excl = [str(k) for k in (cfg.get("exclude_name_keywords") or [])]
                    for item in json.loads((root / "data" / "universe" / "jpx_company_tickers.json").read_text(encoding="utf-8")):
                        name = str(item.get("name") or "")
                        if seg and str(item.get("market_segment") or "") == seg and not any(k in name for k in excl):
                            code = str(item.get("code") or "").strip().upper()
                            if code:
                                codes.add(code)
            except (OSError, ValueError):
                codes = set()
            cls._JPX_REIT_CACHE = frozenset(codes)
        return cls._JPX_REIT_CACHE

    @staticmethod
    def _map_sec_sic_to_industry(sic_val: Any, combined_text: str = "") -> Optional[str]:
        """根据 SEC EDGAR 官方 4 位 SIC 行业代码确定性映射至标准 41 行业."""
        try:
            sic = int(str(sic_val).strip())
        except (TypeError, ValueError):
            return None
        if sic <= 0:
            return None
        low = combined_text.lower()
        if sic == 6798:
            return "equity_reit"
        if sic == 6324:
            return "managed_care"
        if sic == 3559:
            return "semi_equipment" if any(k in low for k in ("semi", "wafer", "chip", "lith", "etch", "ultra clean", "axcelis", "kulicke", "onto")) else "capital_goods"
        if sic == 3674:
            return "semiconductors"
        if sic == 4953 or sic == 4955 or 7340 <= sic <= 7349 or 7361 <= sic <= 7363 or 8731 <= sic <= 8748:
            return "business_services"
        if 8000 <= sic <= 8099:
            return "health_services"
        if sic == 5812:
            return "restaurants"
        if 7370 <= sic <= 7372:
            return "software"
        if 7373 <= sic <= 7374:
            return "it_services"
        if 7375 <= sic <= 7379:
            return "digital_platforms"
        if sic == 7389:
            if any(k in low for k in ("pay", "fin", "card", "clear", "transfer", "flywire")):
                return "payments"
            if any(k in low for k in ("soft", "cloud", "tech", "ai", "cyber")):
                return "software"
            return "business_services"
        if sic in (2833, 2834):
            return "pharma"
        if sic in (2835, 2836):
            return "biotech"
        if 2840 <= sic <= 2844:
            return "household_personal"
        if 2800 <= sic <= 2899:
            return "chemicals"
        if 3841 <= sic <= 3851 or sic == 3826:
            return "medical_devices"
        if 3812 <= sic <= 3812 or 3720 <= sic <= 3769:
            return "aerospace_defense"
        if 3711 <= sic <= 3716:
            return "autos"
        if 3570 <= sic <= 3579 or 3660 <= sic <= 3679 or 3820 <= sic <= 3829:
            return "hardware"
        if 3400 <= sic <= 3699:
            return "capital_goods"
        if sic in (1311, 1321):
            return "oil_gas"
        if 1381 <= sic <= 1389:
            return "energy_services"
        if sic == 2911 or 4610 <= sic <= 4699 or 4922 <= sic <= 4924:
            return "midstream"
        if 1000 <= sic <= 1499 or 3300 <= sic <= 3399:
            return "mining"
        if 1520 <= sic <= 1799:
            return "construction"
        if 2000 <= sic <= 2099:
            return "food_beverage"
        if 2100 <= sic <= 2199:
            return "tobacco"
        if 2600 <= sic <= 2679:
            return "packaging"
        if 2400 <= sic <= 2599 or 3200 <= sic <= 3299:
            return "housing_durables"
        if 4011 <= sic <= 4581 or 4700 <= sic <= 4789:
            return "transport_logistics"
        if sic == 4833 or 2711 <= sic <= 2799 or 7812 <= sic <= 7841:
            return "media_entertainment"
        if 4812 <= sic <= 4899:
            return "telecom"
        if 4911 <= sic <= 4941:
            return "regulated_utilities"
        if 5400 <= sic <= 5499 or sic == 5912:
            return "staples_retail"
        if 5200 <= sic <= 5999 or 2200 <= sic <= 2399 or 3100 <= sic <= 3199:
            return "retail"
        if 6021 <= sic <= 6036 or 6111 <= sic <= 6163:
            return "banks"
        if 6311 <= sic <= 6411:
            return "insurance"
        if 6199 <= sic <= 6282 or 6700 <= sic <= 6799:
            return "asset_management"
        if 6500 <= sic <= 6553:
            return "real_estate_services"
        if 7000 <= sic <= 7041 or 7900 <= sic <= 7999:
            return "travel_leisure"
        if sic == 5045:
            return "it_services"
        if sic == 5122:
            return "health_services"
        if 5140 <= sic <= 5149:
            return "staples_retail"
        if 5060 <= sic <= 5088:
            return "capital_goods"
        if 7350 <= sic <= 7359:
            return "retail" if any(k in low for k in ("rent", "lease", "upbound", "aaron", "furnish")) else "capital_goods"
        if 5000 <= sic <= 5199:
            return "business_services"
        return None

    def __init__(self):
        self.version = "1.0.0"

    @classmethod
    def get_sec_sic_info(cls, ticker: str) -> Optional[Dict[str, str]]:
        """获取标的已归档 SEC EDGAR 官方 SIC 行业代码与英文标准描述."""
        cls._get_universe_meta(ticker)
        clean_t = ticker.strip().upper().removeprefix("TYO:")
        row = (cls._SEC_SIC_CACHE or {}).get(clean_t)
        if row and row.get("sic") and row.get("sic") != "0000":
            return {"sic": str(row["sic"]), "sic_desc": str(row.get("sic_desc") or "")}
        return None

    @classmethod
    def _get_universe_meta(cls, ticker: str) -> Tuple[str, str, str]:
        """懒加载全市场 S&P 500 GICS / JPX 33 业种 / SEC SIC / SEC 名称元数据."""
        if cls._UNIVERSE_META_CACHE is None:
            cache: Dict[str, Tuple[str, str, str]] = {}
            univ_dir = Path(__file__).resolve().parents[2] / "data" / "universe"
            sic_map: Dict[str, Dict[str, Any]] = {}
            sic_path = univ_dir / "sec_sic_registry.json"
            if sic_path.is_file():
                try:
                    sic_map = dict(json.loads(sic_path.read_text(encoding="utf-8")).get("records", {}))
                except Exception:
                    sic_map = {}
            cls._SEC_SIC_CACHE = sic_map

            sp_path = univ_dir / "sp500_universe.json"
            if sp_path.is_file():
                try:
                    for item in json.loads(sp_path.read_text(encoding="utf-8")).get("constituents", []):
                        sym = str(item.get("symbol") or "").strip().upper()
                        if sym:
                            cache[sym] = (str(item.get("sector") or ""), str(item.get("industry") or ""), str(item.get("name") or ""))
                except Exception:
                    pass
            jpx_path = univ_dir / "jpx_company_tickers.json"
            if jpx_path.is_file():
                try:
                    for item in json.loads(jpx_path.read_text(encoding="utf-8")):
                        code = str(item.get("code") or "").strip().upper()
                        if code:
                            cache.setdefault(code, (str(item.get("industry_17") or ""), str(item.get("industry_33") or ""), str(item.get("name") or "")))
                except Exception:
                    pass
            sec_path = univ_dir / "sec_company_tickers.json"
            if sec_path.is_file():
                try:
                    raw_sec = json.loads(sec_path.read_text(encoding="utf-8"))
                    rows = raw_sec.values() if isinstance(raw_sec, dict) else raw_sec
                    for item in rows:
                        sym = str(item.get("ticker") or "").strip().upper()
                        if sym and sym not in cache:
                            sic_entry = sic_map.get(sym) or {}
                            sic_code = str(sic_entry.get("sic") or "").strip()
                            sic_desc = str(sic_entry.get("sic_desc") or "").strip()
                            ind_lbl = f"SIC:{sic_code}" if (sic_code and sic_code != "0000") else ""
                            cache[sym] = (sic_desc, ind_lbl, str(item.get("title") or ""))
                except Exception:
                    pass
            cls._UNIVERSE_META_CACHE = cache
        return cls._UNIVERSE_META_CACHE.get(ticker, ("", "", ""))

    def _map_structured_labels(self, sector: str, raw_industry: str, title: str = "") -> Optional[IndustryMappingRecord]:
        ind_low = (raw_industry or "").strip().lower()
        sec_low = (sector or "").strip().lower()
        if ind_low.startswith("sic:"):
            sic_id = self._map_sec_sic_to_industry(ind_low[4:], f"{sector} {title}")
            if sic_id and sic_id in self._RECORDS:
                return self._RECORDS[sic_id]
        if ind_low in self._JPX_EXACT_MAP:
            return self._RECORDS[self._JPX_EXACT_MAP[ind_low]]
        if raw_industry in self._JPX_EXACT_MAP:
            return self._RECORDS[self._JPX_EXACT_MAP[raw_industry]]
        if ind_low in self._GICS_EXACT_MAP:
            return self._RECORDS[self._GICS_EXACT_MAP[ind_low]]
        if "reit" in ind_low or "reit" in title.lower() or "real estate investment" in title.lower():
            return self._RECORDS["equity_reit"]
        combined = f"{raw_industry} {sector} {title}".lower()
        keyword_rules = [
            (["semiconductor", "semi_equipment", "wafer_fab"], "semiconductors"),
            (["biotech", "therapeutics", "bioscience", "genomics", "oncology", "biopharma"], "biotech"),
            (["pharma", "viatris", "drug"], "pharma"),
            (["surgery", "hospital", "ambulatory", "outpatient", "clinic"], "health_services"),
            (["medical", "baxter", "healthcare", "diagnostics"], "medical_devices"),
            (["surgical"], "medical_devices"),
            (["insurance", "allstate", "progressive", "reinsurance", "assurance"], "insurance"),
            (["bancorp", "bank ", "bank,", "savings", "financial group"], "banks"),
            (["restaurant", "dining", "darden", "brinker", "mcdonald"], "restaurants"),
            (["hotel", "resort", "hospitality", "lodging", "casino", "cruise"], "travel_leisure"),
            (["sony group", "electronics", "hardware", "devices"], "hardware"),
            (["software", "cloud", "saas", "cyber", "braze", "toast", "palantir"], "software"),
            (["logistics", "railroad", "railways", "csx", "freight", "shipping", "airlines"], "transport_logistics"),
            (["utility", "utilities", "electric", "power", "water"], "regulated_utilities"),
            (["household", "personal care", "colgate", "procter"], "household_personal"),
            (["building product", "homebuilding", "masco", "lennar", "dr horton"], "housing_durables"),
            (["consumer discretionary"], "retail"),
            (["consumer staples"], "food_beverage"),
            (["health care"], "health_services"),
            (["information technology"], "software"),
            (["financials"], "asset_management"),
            (["industrials"], "capital_goods"),
            (["materials"], "chemicals"),
            (["energy"], "oil_gas"),
            (["utilities"], "regulated_utilities"),
            (["real estate"], "real_estate_services"),
            (["communication services"], "media_entertainment"),
        ]
        for keys, target_id in keyword_rules:
            if any(k in combined for k in keys):
                return self._RECORDS[target_id]
        return None

    def get_record(self, industry_id: str) -> IndustryMappingRecord:
        """根据细分行业 ID 获取映射档案 (支持大小写与别名兼容)."""
        clean_id = industry_id.strip().lower()
        clean_id = self._ALIAS_MAP.get(clean_id, clean_id)

        if clean_id in self._RECORDS:
            return self._RECORDS[clean_id]

        # 若未完全匹配，尝试按前缀或子串搜索
        for k, v in self._RECORDS.items():
            if k in clean_id or clean_id in k:
                return v

        # 默认安全降级到商业与专业服务 (PROF_SERV)
        return IndustryMappingRecord(
            industry_id=clean_id,
            industry_name_zh="通用综合行业",
            sector_id="industrials",
            sector_name_zh="工业与综合",
            macro_sector_id="PROF_SERV",
            macro_sector_name_zh="专业科技研发、法律财税与企业综合服务",
            typical_cogs_ratio=0.60,
            typical_markup_ratio=1.10,
        )

    def resolve_industry_from_ticker_or_sector(
        self,
        ticker: str,
        sector: str,
        raw_industry: Optional[str] = None,
    ) -> IndustryMappingRecord:
        """从标的代码、板块、全市场底账 (GICS/JPX/SEC) 或原始行业标签解析三层归一映射."""
        if raw_industry:
            rec = self.get_record(raw_industry)
            if rec.industry_name_zh != "通用综合行业":
                return rec
        if sector:
            rec = self.get_record(sector)
            if rec.industry_name_zh != "通用综合行业":
                return rec

        t = ticker.strip().upper().removeprefix("TYO:")
        if t in self._EXPLICIT_TICKER_MAP:
            return self._RECORDS[self._EXPLICIT_TICKER_MAP[t]]
        # 底账没有官方行业代码的公司按手工归类（排在关键词猜测之前）
        manual_id = self.get_manual_classification().get(t)
        if manual_id:
            return self._RECORDS[manual_id]
        # 东证 J-REIT 没有 33 业种代码，按市场区分归房地产信托（基础设施基金除外）
        if t in self.get_jpx_reit_codes():
            return self._RECORDS["equity_reit"]

        # 查全市场 S&P 500 GICS / JPX 33 业种 / SEC 企业全名
        meta_sector, meta_ind, meta_title = self._get_universe_meta(t)
        eff_sector = sector or meta_sector
        eff_ind = raw_industry or meta_ind
        structured = self._map_structured_labels(eff_sector, eff_ind, meta_title)
        if structured is not None:
            return structured

        # 从原始行业和板块综合字符串中提取行业关键词特征
        combined_text = f"{eff_ind or ''} {eff_sector or ''}".lower()
        if any(k in combined_text for k in ["semi_equipment", "semiconductor_equipment", "wafer_fab"]):
            return self._RECORDS["semi_equipment"]
        if any(k in combined_text for k in ["semi", "chip", "wafer", "optics"]):
            return self._RECORDS["semiconductors"]
        if any(k in combined_text for k in ["hardware", "electronic_components", "mlcc"]):
            return self._RECORDS["hardware"]
        if any(k in combined_text for k in ["software", "cloud", "saas", "cyber"]):
            return self._RECORDS["software"]
        if any(k in combined_text for k in ["interactive_media", "streaming", "internet", "platform", "digital"]):
            return self._RECORDS["digital_platforms"]
        if any(k in combined_text for k in ["bank", "banking"]):
            return self._RECORDS["banks"]
        if any(k in combined_text for k in ["insurance"]):
            return self._RECORDS["insurance"]
        if any(k in combined_text for k in ["financial", "broker", "asset_mgmt", "holding", "invest"]):
            return self._RECORDS["asset_management"]
        if any(k in combined_text for k in ["oil", "gas", "energy", "petro"]):
            return self._RECORDS["oil_gas"]
        if any(k in combined_text for k in ["mining", "metals"]):
            return self._RECORDS["mining"]
        if any(k in combined_text for k in ["chemical", "materials"]):
            return self._RECORDS["chemicals"]
        if any(k in combined_text for k in ["biotech", "genom"]):
            return self._RECORDS["biotech"]
        if any(k in combined_text for k in ["pharma", "drug"]):
            return self._RECORDS["pharma"]
        if any(k in combined_text for k in ["medical", "health"]):
            return self._RECORDS["medical_devices"]
        if any(k in combined_text for k in ["auto", "motor", "vehicle"]):
            return self._RECORDS["autos"]
        if any(k in combined_text for k in ["aerospace", "defense"]):
            return self._RECORDS["aerospace_defense"]
        if any(k in combined_text for k in ["industrial", "automation", "machinery", "robot", "equipment"]):
            return self._RECORDS["capital_goods"]
        if any(k in combined_text for k in ["trade", "trading", "logistics", "shipping", "transport", "airline", "rail"]):
            return self._RECORDS["transport_logistics"]
        if any(k in combined_text for k in ["power", "utility", "grid", "water"]):
            return self._RECORDS["regulated_utilities"]
        if any(k in combined_text for k in ["reit"]):
            return self._RECORDS["equity_reit"]
        if any(k in combined_text for k in ["real_estate", "property", "construction"]):
            return self._RECORDS["construction"]
        if any(k in combined_text for k in ["food", "beverage", "drink", "tobacco", "agriculture"]):
            return self._RECORDS["food_beverage"]
        if any(k in combined_text for k in ["retail", "consumer", "apparel", "luxury"]):
            return self._RECORDS["retail"]
        if any(k in combined_text for k in ["household", "personal"]):
            return self._RECORDS["household_personal"]

        return self.get_record(sector or "general")

    def get_all_records(self) -> List[IndustryMappingRecord]:
        """获取全量 41 细分行业映射档案清单."""
        return list(self._RECORDS.values())

    def get_industries_by_macro_sector(self, macro_sector_id: str) -> List[IndustryMappingRecord]:
        """获取指定 OECD 宏观部门涵盖的所有细分行业."""
        m_id = macro_sector_id.strip().upper()
        return [r for r in self._RECORDS.values() if r.macro_sector_id == m_id]

    def get_representative_tickers(self, industry_id: str, limit: Optional[int] = 8) -> List[str]:
        """按细分行业 ID 反查全市场归档的标杆同业代码列表 (S&P 500 蓝筹与 JPX 优先)."""
        cls = type(self)
        if cls._INDUSTRY_TICKERS_CACHE is None:
            cls._get_universe_meta("NVDA")
            grouped_primary: Dict[str, List[str]] = {}
            grouped_secondary: Dict[str, List[str]] = {}
            for sym in sorted((cls._UNIVERSE_META_CACHE or {}).keys()):
                meta_s, meta_i, meta_t = (cls._UNIVERSE_META_CACHE or {})[sym]
                if not meta_s and not meta_i:
                    continue
                rec = self._map_structured_labels(meta_s, meta_i, meta_t)
                if rec and rec.industry_id in self._RECORDS:
                    # GICS / JPX 主板龙头优先于 SEC SIC 全量小盘，避免微小市值代码淹没行业蓝筹对照锚
                    if str(meta_i).startswith("SIC:"):
                        grouped_secondary.setdefault(rec.industry_id, []).append(sym)
                    else:
                        grouped_primary.setdefault(rec.industry_id, []).append(sym)
            # 底账没有任何行业标签、但代码已明确归类（固定名单或手工归类）的公司排在最后
            grouped = {s for rows in list(grouped_primary.values()) + list(grouped_secondary.values()) for s in rows}
            grouped_tertiary: Dict[str, List[str]] = {}
            for sym, ind_id in sorted({**cls._EXPLICIT_TICKER_MAP, **cls.get_manual_classification()}.items()):
                if sym not in grouped and ind_id in self._RECORDS and sym in (cls._UNIVERSE_META_CACHE or {}):
                    grouped_tertiary.setdefault(ind_id, []).append(sym)
            merged: Dict[str, List[str]] = {}
            for k in set(grouped_primary) | set(grouped_secondary) | set(grouped_tertiary):
                merged[k] = grouped_primary.get(k, []) + grouped_secondary.get(k, []) + grouped_tertiary.get(k, [])
            cls._INDUSTRY_TICKERS_CACHE = merged
        rows = list((cls._INDUSTRY_TICKERS_CACHE or {}).get(industry_id, []))
        return rows[:limit] if limit is not None else rows
