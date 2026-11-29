"""三层行业分类映射桥梁 (Three-Tier Industry Taxonomy Bridge).

物理架构定界 (Layer 1: financial_core):
- 纯净底层架构，纯相对导入，零外层依赖;
- 承担将个股代码/业务标签、全系统 41 个细分行业契约、以及 OECD ICIO 12 大宏观投入产出部门
  进行严格的双向映射与一致性断言;
- 为宏观列昂惕夫投入产出双对偶价格传导与微观企业增加值分配提供统一行业枢纽。
"""

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Dict, Any, List, Optional, Tuple


@dataclass(frozen=True)
class IndustryMappingRecord:
    """细分行业映射标准档案记录."""
    industry_id: str             # 内部 41 行业 ID (例如 semiconductors, biotech, food_beverage)
    industry_name_zh: str        # 行业中文名
    sector_id: str               # 所属板块 ID (例如 information_technology, health_care)
    sector_name_zh: str          # 板块中文名
    macro_sector_id: str         # OECD 12 宏观投入产出部门 ID (例如 TECH_SEMI, HEALTH_BIO)
    macro_sector_name_zh: str    # OECD 宏观部门中文名
    typical_cogs_ratio: float    # 典型营业成本占营收比重 (COGS / Revenue)
    typical_markup_ratio: float  # 典型霍尔微观加价率先验 (Hall Markup Ratio)


class IndustryTaxonomyBridge:
    """三层行业分类映射桥梁中枢."""

    # 41 细分行业标准全息定义与映射底账
    _RECORDS: Dict[str, IndustryMappingRecord] = {
        # 1. 能源 (energy)
        "oil_gas": IndustryMappingRecord(
            industry_id="oil_gas",
            industry_name_zh="油气勘探与生产",
            sector_id="energy",
            sector_name_zh="能源",
            macro_sector_id="ENERGY_MIN",
            macro_sector_name_zh="能源采掘、矿产开采与大宗原材料",
            typical_cogs_ratio=0.55,
            typical_markup_ratio=1.18,
        ),
        "energy_services": IndustryMappingRecord(
            industry_id="energy_services",
            industry_name_zh="油服与能源设备",
            sector_id="energy",
            sector_name_zh="能源",
            macro_sector_id="ENERGY_MIN",
            macro_sector_name_zh="能源采掘、矿产开采与大宗原材料",
            typical_cogs_ratio=0.68,
            typical_markup_ratio=1.10,
        ),
        "midstream": IndustryMappingRecord(
            industry_id="midstream",
            industry_name_zh="能源运输与加工",
            sector_id="energy",
            sector_name_zh="能源",
            macro_sector_id="ENERGY_MIN",
            macro_sector_name_zh="能源采掘、矿产开采与大宗原材料",
            typical_cogs_ratio=0.62,
            typical_markup_ratio=1.15,
        ),

        # 2. 原材料 (materials)
        "mining": IndustryMappingRecord(
            industry_id="mining",
            industry_name_zh="金属与采矿",
            sector_id="materials",
            sector_name_zh="原材料",
            macro_sector_id="ENERGY_MIN",
            macro_sector_name_zh="能源采掘、矿产开采与大宗原材料",
            typical_cogs_ratio=0.60,
            typical_markup_ratio=1.20,
        ),
        "chemicals": IndustryMappingRecord(
            industry_id="chemicals",
            industry_name_zh="化工",
            sector_id="materials",
            sector_name_zh="原材料",
            macro_sector_id="ENERGY_MIN",
            macro_sector_name_zh="能源采掘、矿产开采与大宗原材料",
            typical_cogs_ratio=0.72,
            typical_markup_ratio=1.08,
        ),
        "packaging": IndustryMappingRecord(
            industry_id="packaging",
            industry_name_zh="包装与林纸",
            sector_id="materials",
            sector_name_zh="原材料",
            macro_sector_id="CONS_GOODS",
            macro_sector_name_zh="耐用消费品、纺织服饰与通用轻工业制造",
            typical_cogs_ratio=0.78,
            typical_markup_ratio=1.05,
        ),

        # 3. 工业 (industrials)
        "capital_goods": IndustryMappingRecord(
            industry_id="capital_goods",
            industry_name_zh="工业设备与自动化",
            sector_id="industrials",
            sector_name_zh="工业",
            macro_sector_id="CAP_GOODS",
            macro_sector_name_zh="工业母机、智能制造装备与汽车交通设备",
            typical_cogs_ratio=0.65,
            typical_markup_ratio=1.16,
        ),
        "aerospace_defense": IndustryMappingRecord(
            industry_id="aerospace_defense",
            industry_name_zh="航空航天与国防",
            sector_id="industrials",
            sector_name_zh="工业",
            macro_sector_id="CAP_GOODS",
            macro_sector_name_zh="工业母机、智能制造装备与汽车交通设备",
            typical_cogs_ratio=0.75,
            typical_markup_ratio=1.12,
        ),
        "transport_logistics": IndustryMappingRecord(
            industry_id="transport_logistics",
            industry_name_zh="运输与物流",
            sector_id="industrials",
            sector_name_zh="工业",
            macro_sector_id="TRADE_LOG",
            macro_sector_name_zh="全球物流航运、仓储分拨与批发零售贸易",
            typical_cogs_ratio=0.82,
            typical_markup_ratio=1.06,
        ),
        "business_services": IndustryMappingRecord(
            industry_id="business_services",
            industry_name_zh="商业与专业服务",
            sector_id="industrials",
            sector_name_zh="工业",
            macro_sector_id="PROF_SERV",
            macro_sector_name_zh="专业科技研发、法律财税与企业综合服务",
            typical_cogs_ratio=0.55,
            typical_markup_ratio=1.15,
        ),
        "construction": IndustryMappingRecord(
            industry_id="construction",
            industry_name_zh="建筑与工程",
            sector_id="industrials",
            sector_name_zh="工业",
            macro_sector_id="CONST_RE",
            macro_sector_name_zh="建筑工程、城市基础设施与不动产",
            typical_cogs_ratio=0.88,
            typical_markup_ratio=1.04,
        ),

        # 4. 可选消费 (consumer_discretionary)
        "autos": IndustryMappingRecord(
            industry_id="autos",
            industry_name_zh="汽车与零部件",
            sector_id="consumer_discretionary",
            sector_name_zh="可选消费",
            macro_sector_id="CAP_GOODS",
            macro_sector_name_zh="工业母机、智能制造装备与汽车交通设备",
            typical_cogs_ratio=0.80,
            typical_markup_ratio=1.08,
        ),
        "retail": IndustryMappingRecord(
            industry_id="retail",
            industry_name_zh="零售与电商",
            sector_id="consumer_discretionary",
            sector_name_zh="可选消费",
            macro_sector_id="TRADE_LOG",
            macro_sector_name_zh="全球物流航运、仓储分拨与批发零售贸易",
            typical_cogs_ratio=0.70,
            typical_markup_ratio=1.12,
        ),
        "restaurants": IndustryMappingRecord(
            industry_id="restaurants",
            industry_name_zh="餐饮",
            sector_id="consumer_discretionary",
            sector_name_zh="可选消费",
            macro_sector_id="CONS_GOODS",
            macro_sector_name_zh="耐用消费品、纺织服饰与通用轻工业制造",
            typical_cogs_ratio=0.62,
            typical_markup_ratio=1.18,
        ),
        "travel_leisure": IndustryMappingRecord(
            industry_id="travel_leisure",
            industry_name_zh="旅游酒店与休闲",
            sector_id="consumer_discretionary",
            sector_name_zh="可选消费",
            macro_sector_id="CONS_GOODS",
            macro_sector_name_zh="耐用消费品、纺织服饰与通用轻工业制造",
            typical_cogs_ratio=0.58,
            typical_markup_ratio=1.16,
        ),
        "housing_durables": IndustryMappingRecord(
            industry_id="housing_durables",
            industry_name_zh="住宅建设与耐用品",
            sector_id="consumer_discretionary",
            sector_name_zh="可选消费",
            macro_sector_id="CONS_GOODS",
            macro_sector_name_zh="耐用消费品、纺织服饰与通用轻工业制造",
            typical_cogs_ratio=0.76,
            typical_markup_ratio=1.07,
        ),

        # 5. 必需消费 (consumer_staples)
        "food_beverage": IndustryMappingRecord(
            industry_id="food_beverage",
            industry_name_zh="食品饮料",
            sector_id="consumer_staples",
            sector_name_zh="必需消费",
            macro_sector_id="AGR",
            macro_sector_name_zh="农业、食品加工与林业资源",
            typical_cogs_ratio=0.52,
            typical_markup_ratio=1.35,
        ),
        "household_personal": IndustryMappingRecord(
            industry_id="household_personal",
            industry_name_zh="家庭与个人用品",
            sector_id="consumer_staples",
            sector_name_zh="必需消费",
            macro_sector_id="CONS_GOODS",
            macro_sector_name_zh="耐用消费品、纺织服饰与通用轻工业制造",
            typical_cogs_ratio=0.50,
            typical_markup_ratio=1.28,
        ),
        "staples_retail": IndustryMappingRecord(
            industry_id="staples_retail",
            industry_name_zh="必需消费零售",
            sector_id="consumer_staples",
            sector_name_zh="必需消费",
            macro_sector_id="TRADE_LOG",
            macro_sector_name_zh="全球物流航运、仓储分拨与批发零售贸易",
            typical_cogs_ratio=0.75,
            typical_markup_ratio=1.06,
        ),
        "tobacco": IndustryMappingRecord(
            industry_id="tobacco",
            industry_name_zh="烟草",
            sector_id="consumer_staples",
            sector_name_zh="必需消费",
            macro_sector_id="AGR",
            macro_sector_name_zh="农业、食品加工与林业资源",
            typical_cogs_ratio=0.35,
            typical_markup_ratio=1.45,
        ),

        # 6. 医疗保健 (health_care)
        "pharma": IndustryMappingRecord(
            industry_id="pharma",
            industry_name_zh="成熟制药",
            sector_id="health_care",
            sector_name_zh="医疗保健",
            macro_sector_id="HEALTH_BIO",
            macro_sector_name_zh="医疗保健、专利创新药与生物技术服务",
            typical_cogs_ratio=0.32,
            typical_markup_ratio=1.32,
        ),
        "biotech": IndustryMappingRecord(
            industry_id="biotech",
            industry_name_zh="研发型生物科技",
            sector_id="health_care",
            sector_name_zh="医疗保健",
            macro_sector_id="HEALTH_BIO",
            macro_sector_name_zh="医疗保健、专利创新药与生物技术服务",
            typical_cogs_ratio=0.25,
            typical_markup_ratio=1.30,
        ),
        "medical_devices": IndustryMappingRecord(
            industry_id="medical_devices",
            industry_name_zh="医疗器械与生命科学工具",
            sector_id="health_care",
            sector_name_zh="医疗保健",
            macro_sector_id="HEALTH_BIO",
            macro_sector_name_zh="医疗保健、专利创新药与生物技术服务",
            typical_cogs_ratio=0.45,
            typical_markup_ratio=1.25,
        ),
        "health_services": IndustryMappingRecord(
            industry_id="health_services",
            industry_name_zh="医疗服务与分销",
            sector_id="health_care",
            sector_name_zh="医疗保健",
            macro_sector_id="HEALTH_BIO",
            macro_sector_name_zh="医疗保健、专利创新药与生物技术服务",
            typical_cogs_ratio=0.85,
            typical_markup_ratio=1.06,
        ),
        "managed_care": IndustryMappingRecord(
            industry_id="managed_care",
            industry_name_zh="医疗保险与管理式医疗",
            sector_id="health_care",
            sector_name_zh="医疗保健",
            macro_sector_id="HEALTH_BIO",
            macro_sector_name_zh="医疗保健、专利创新药与生物技术服务",
            typical_cogs_ratio=0.82,
            typical_markup_ratio=1.08,
        ),

        # 7. 金融 (financials)
        "banks": IndustryMappingRecord(
            industry_id="banks",
            industry_name_zh="银行",
            sector_id="financials",
            sector_name_zh="金融",
            macro_sector_id="FIN_INS",
            macro_sector_name_zh="金融中介服务、商业银行与证券保险",
            typical_cogs_ratio=0.40,
            typical_markup_ratio=1.18,
        ),
        "insurance": IndustryMappingRecord(
            industry_id="insurance",
            industry_name_zh="保险与再保险",
            sector_id="financials",
            sector_name_zh="金融",
            macro_sector_id="FIN_INS",
            macro_sector_name_zh="金融中介服务、商业银行与证券保险",
            typical_cogs_ratio=0.65,
            typical_markup_ratio=1.12,
        ),
        "asset_management": IndustryMappingRecord(
            industry_id="asset_management",
            industry_name_zh="资产管理与资本市场",
            sector_id="financials",
            sector_name_zh="金融",
            macro_sector_id="FIN_INS",
            macro_sector_name_zh="金融中介服务、商业银行与证券保险",
            typical_cogs_ratio=0.45,
            typical_markup_ratio=1.22,
        ),
        "payments": IndustryMappingRecord(
            industry_id="payments",
            industry_name_zh="支付与金融基础设施",
            sector_id="financials",
            sector_name_zh="金融",
            macro_sector_id="FIN_INS",
            macro_sector_name_zh="金融中介服务、商业银行与证券保险",
            typical_cogs_ratio=0.48,
            typical_markup_ratio=1.25,
        ),

        # 8. 信息技术 (information_technology)
        "software": IndustryMappingRecord(
            industry_id="software",
            industry_name_zh="软件与云服务",
            sector_id="information_technology",
            sector_name_zh="信息技术",
            macro_sector_id="INFO_SOFT",
            macro_sector_name_zh="企业级软件、超大规模云服务与数字通信网络",
            typical_cogs_ratio=0.25,
            typical_markup_ratio=1.38,
        ),
        "semiconductors": IndustryMappingRecord(
            industry_id="semiconductors",
            industry_name_zh="半导体设计与制造",
            sector_id="information_technology",
            sector_name_zh="信息技术",
            macro_sector_id="TECH_SEMI",
            macro_sector_name_zh="前沿半导体、AI算力集群与高端计算硬件",
            typical_cogs_ratio=0.45,
            typical_markup_ratio=1.35,
        ),
        "semi_equipment": IndustryMappingRecord(
            industry_id="semi_equipment",
            industry_name_zh="半导体设备",
            sector_id="information_technology",
            sector_name_zh="信息技术",
            macro_sector_id="TECH_SEMI",
            macro_sector_name_zh="前沿半导体、AI算力集群与高端计算硬件",
            typical_cogs_ratio=0.52,
            typical_markup_ratio=1.28,
        ),
        "hardware": IndustryMappingRecord(
            industry_id="hardware",
            industry_name_zh="硬件与通信设备",
            sector_id="information_technology",
            sector_name_zh="信息技术",
            macro_sector_id="TECH_SEMI",
            macro_sector_name_zh="前沿半导体、AI算力集群与高端计算硬件",
            typical_cogs_ratio=0.68,
            typical_markup_ratio=1.14,
        ),
        "it_services": IndustryMappingRecord(
            industry_id="it_services",
            industry_name_zh="IT 服务与咨询",
            sector_id="information_technology",
            sector_name_zh="信息技术",
            macro_sector_id="INFO_SOFT",
            macro_sector_name_zh="企业级软件、超大规模云服务与数字通信网络",
            typical_cogs_ratio=0.65,
            typical_markup_ratio=1.12,
        ),

        # 9. 通信服务 (communication_services)
        "telecom": IndustryMappingRecord(
            industry_id="telecom",
            industry_name_zh="电信",
            sector_id="communication_services",
            sector_name_zh="通信服务",
            macro_sector_id="INFO_SOFT",
            macro_sector_name_zh="企业级软件、超大规模云服务与数字通信网络",
            typical_cogs_ratio=0.50,
            typical_markup_ratio=1.15,
        ),
        "digital_platforms": IndustryMappingRecord(
            industry_id="digital_platforms",
            industry_name_zh="互联网平台",
            sector_id="communication_services",
            sector_name_zh="通信服务",
            macro_sector_id="INFO_SOFT",
            macro_sector_name_zh="企业级软件、超大规模云服务与数字通信网络",
            typical_cogs_ratio=0.35,
            typical_markup_ratio=1.32,
        ),
        "media_entertainment": IndustryMappingRecord(
            industry_id="media_entertainment",
            industry_name_zh="媒体游戏与娱乐",
            sector_id="communication_services",
            sector_name_zh="通信服务",
            macro_sector_id="INFO_SOFT",
            macro_sector_name_zh="企业级软件、超大规模云服务与数字通信网络",
            typical_cogs_ratio=0.58,
            typical_markup_ratio=1.18,
        ),

        # 10. 公用事业 (utilities)
        "regulated_utilities": IndustryMappingRecord(
            industry_id="regulated_utilities",
            industry_name_zh="受监管公用事业",
            sector_id="utilities",
            sector_name_zh="公用事业",
            macro_sector_id="INFRA_UTIL",
            macro_sector_name_zh="电网公用事业、清洁电力与能源基础设施",
            typical_cogs_ratio=0.65,
            typical_markup_ratio=1.10,
        ),
        "merchant_power": IndustryMappingRecord(
            industry_id="merchant_power",
            industry_name_zh="市场化发电",
            sector_id="utilities",
            sector_name_zh="公用事业",
            macro_sector_id="INFRA_UTIL",
            macro_sector_name_zh="电网公用事业、清洁电力与能源基础设施",
            typical_cogs_ratio=0.60,
            typical_markup_ratio=1.14,
        ),

        # 11. 房地产 (real_estate)
        "equity_reit": IndustryMappingRecord(
            industry_id="equity_reit",
            industry_name_zh="权益型 REIT",
            sector_id="real_estate",
            sector_name_zh="房地产",
            macro_sector_id="CONST_RE",
            macro_sector_name_zh="建筑工程、城市基础设施与不动产",
            typical_cogs_ratio=0.35,
            typical_markup_ratio=1.25,
        ),
        "real_estate_services": IndustryMappingRecord(
            industry_id="real_estate_services",
            industry_name_zh="房地产开发与服务",
            sector_id="real_estate",
            sector_name_zh="房地产",
            macro_sector_id="CONST_RE",
            macro_sector_name_zh="建筑工程、城市基础设施与不动产",
            typical_cogs_ratio=0.75,
            typical_markup_ratio=1.08,
        ),
    }

    # 常见别名映射字典 (容错解析常见输入)
    _ALIAS_MAP: Dict[str, str] = {
        # 英文与缩写别名
        "semi": "semiconductors",
        "semiconductor": "semiconductors",
        "chips": "semiconductors",
        "tech_hardware": "hardware",
        "techhardware": "hardware",
        "biotechnology": "biotech",
        "pharma_biotech": "biotech",
        "pharmaceuticals": "pharma",
        "liquor": "food_beverage",
        "liquorconsumer": "food_beverage",
        "beverage": "food_beverage",
        "consumer_staple": "food_beverage",
        "software_cloud": "software",
        "saas": "software",
        "cloud": "software",
        "banking": "banks",
        "auto": "autos",
        "automotive": "autos",
        "oil": "oil_gas",
        "gas": "oil_gas",
        "utility": "regulated_utilities",
        "reit": "equity_reit",
        # 中文别名
        "半导体": "semiconductors",
        "芯片": "semiconductors",
        "生物医药": "biotech",
        "生物科技": "biotech",
        "制药": "pharma",
        "白酒": "food_beverage",
        "食品": "food_beverage",
        "银行": "banks",
        "软件": "software",
        "汽车": "autos",
    }

    _UNIVERSE_META_CACHE: Optional[Dict[str, Tuple[str, str, str]]] = None
    _SEC_SIC_CACHE: Optional[Dict[str, Dict[str, Any]]] = None
    _INDUSTRY_TICKERS_CACHE: Optional[Dict[str, List[str]]] = None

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

    _GICS_EXACT_MAP: Dict[str, str] = {
        "integrated oil & gas": "oil_gas", "oil & gas exploration & production": "oil_gas",
        "oil & gas refining & marketing": "midstream", "oil & gas storage & transportation": "midstream",
        "oil & gas equipment & services": "energy_services",
        "copper": "mining", "gold": "mining", "steel": "mining", "construction materials": "mining",
        "commodity chemicals": "chemicals", "fertilizers & agricultural chemicals": "chemicals",
        "industrial gases": "chemicals", "specialty chemicals": "chemicals",
        "metal, glass & plastic containers": "packaging", "paper & plastic packaging products & materials": "packaging",
        "agricultural & farm machinery": "capital_goods", "construction machinery & heavy transportation equipment": "capital_goods",
        "electrical components & equipment": "capital_goods", "heavy electrical equipment": "capital_goods",
        "industrial conglomerates": "capital_goods", "industrial machinery & supplies & components": "capital_goods",
        "trading companies & distributors": "capital_goods",
        "aerospace & defense": "aerospace_defense",
        "air freight & logistics": "transport_logistics", "cargo ground transportation": "transport_logistics",
        "passenger airlines": "transport_logistics", "passenger ground transportation": "transport_logistics",
        "rail transportation": "transport_logistics",
        "data processing & outsourced services": "business_services", "diversified support services": "business_services",
        "environmental & facilities services": "business_services", "human resource & employment services": "business_services",
        "research & consulting services": "business_services",
        "building products": "housing_durables", "construction & engineering": "construction", "homebuilding": "housing_durables",
        "automobile manufacturers": "autos", "automotive parts & equipment": "autos",
        "apparel retail": "retail", "apparel, accessories & luxury goods": "retail",
        "automotive retail": "retail", "broadline retail": "retail", "computer & electronics retail": "retail",
        "distributors": "retail", "footwear": "retail", "home improvement retail": "retail",
        "homefurnishing retail": "retail", "other specialty retail": "retail", "specialized consumer services": "retail",
        "restaurants": "restaurants",
        "casinos & gaming": "travel_leisure", "hotels, resorts & cruise lines": "travel_leisure", "leisure products": "travel_leisure",
        "consumer electronics": "hardware", "technology hardware, storage & peripherals": "hardware",
        "communications equipment": "hardware", "electronic components": "hardware",
        "electronic equipment & instruments": "hardware", "electronic manufacturing services": "hardware",
        "technology distributors": "it_services", "it consulting & other services": "it_services",
        "application software": "software", "systems software": "software", "internet services & infrastructure": "software",
        "semiconductors": "semiconductors", "semiconductor materials & equipment": "semi_equipment",
        "agricultural products & services": "food_beverage", "distillers & vintners": "food_beverage",
        "food distributors": "food_beverage", "packaged foods & meats": "food_beverage", "soft drinks & non-alcoholic beverages": "food_beverage",
        "household products": "household_personal", "personal care products": "household_personal",
        "consumer staples merchandise retail": "staples_retail", "food retail": "staples_retail",
        "tobacco": "tobacco",
        "biotechnology": "biotech", "pharmaceuticals": "pharma",
        "health care equipment": "medical_devices", "health care supplies": "medical_devices",
        "life sciences tools & services": "medical_devices", "health care technology": "software",
        "health care distributors": "health_services", "health care facilities": "health_services", "health care services": "health_services",
        "managed health care": "managed_care",
        "diversified banks": "banks", "regional banks": "banks", "consumer finance": "banks",
        "insurance brokers": "insurance", "life & health insurance": "insurance", "multi-line insurance": "insurance",
        "property & casualty insurance": "insurance", "reinsurance": "insurance",
        "asset management & custody banks": "asset_management", "financial exchanges & data": "asset_management",
        "investment banking & brokerage": "asset_management", "multi-sector holdings": "asset_management",
        "transaction & payment processing services": "payments",
        "integrated telecommunication services": "telecom", "wireless telecommunication services": "telecom", "cable & satellite": "telecom",
        "interactive media & services": "digital_platforms", "advertising": "media_entertainment",
        "broadcasting": "media_entertainment", "interactive home entertainment": "media_entertainment",
        "movies & entertainment": "media_entertainment", "publishing": "media_entertainment",
        "electric utilities": "regulated_utilities", "gas utilities": "regulated_utilities",
        "multi-utilities": "regulated_utilities", "water utilities": "regulated_utilities",
        "independent power producers & energy traders": "merchant_power",
        "real estate services": "real_estate_services",
    }

    _JPX_EXACT_MAP: Dict[str, str] = {
        "水産・農林業": "food_beverage", "食料品": "food_beverage",
        "鉱業": "mining", "鉄鋼": "mining", "非鉄金属": "mining", "ガラス・土石製品": "construction",
        "石油・石炭製品": "oil_gas", "化学": "chemicals", "繊維製品": "retail", "パルプ・紙": "packaging",
        "医薬品": "pharma", "ゴム製品": "autos", "輸送用機器": "autos",
        "機械": "capital_goods", "金属製品": "capital_goods", "電気機器": "hardware", "精密機器": "medical_devices",
        "その他製品": "consumer_discretionary" if False else "media_entertainment",
        "建設業": "construction", "電気・ガス業": "regulated_utilities",
        "陸運業": "transport_logistics", "海運業": "transport_logistics",
        "空運業": "transport_logistics", "倉庫・運輸関連業": "transport_logistics",
        "情報・通信業": "software", "卸売業": "business_services", "小売業": "retail",
        "銀行業": "banks", "証券、商品先物取引業": "asset_management", "保険業": "insurance", "その他金融業": "asset_management",
        "不動産業": "real_estate_services", "サービス業": "business_services",
    }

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
        # 高确定性核心标的代码特征优先兜底
        explicit_ticker_map = {
            **{k: "semiconductors" for k in ("NVDA", "AMD", "INTC", "TSM", "ASML", "QCOM", "AVGO", "TXN", "MU", "ARM")},
            **{k: "semi_equipment" for k in ("AMAT", "LRCX", "KLAC", "8035", "6857", "6146")},
            **{k: "biotech" for k in ("RXRX", "MRNA", "BIIB", "VRTX", "REGN", "BNTX", "ILMN", "GILD", "AMGN")},
            **{k: "pharma" for k in ("PFE", "JNJ", "LLY", "ABBV", "NVO", "MRK", "VTRS", "BMY")},
            **{k: "food_beverage" for k in ("000858", "600519", "000568", "KO", "PEP", "BUD", "MDLZ")},
            **{k: "software" for k in ("MSFT", "ORCL", "CRM", "SAP", "ADBE", "SNOW", "PLTR", "PTC", "NOW", "INTU", "BRZE", "TOST")},
            **{k: "hardware" for k in ("AAPL", "DELL", "HPQ", "STX", "WDC", "SONY", "6758")},
            **{k: "banks" for k in ("JPM", "BAC", "WFC", "C", "GS", "MS", "8306", "8316")},
            **{k: "autos" for k in ("TSLA", "TM", "F", "GM", "RACE", "7203", "7267")},
        }
        if t in explicit_ticker_map:
            return self._RECORDS[explicit_ticker_map[t]]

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
            merged: Dict[str, List[str]] = {}
            for k in set(grouped_primary.keys()) | set(grouped_secondary.keys()):
                merged[k] = grouped_primary.get(k, []) + grouped_secondary.get(k, [])
            cls._INDUSTRY_TICKERS_CACHE = merged
        rows = list((cls._INDUSTRY_TICKERS_CACHE or {}).get(industry_id, []))
        return rows[:limit] if limit is not None else rows
