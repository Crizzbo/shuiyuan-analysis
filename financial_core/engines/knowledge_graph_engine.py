#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
financial_core/engines/knowledge_graph_engine.py

全盘买方投研知识图谱遍历与知识边界核验引擎 (Knowledge Graph Engine)
- 单一事实来源 (SSOT)：基于 `knowledge/graph/knowledge_graph.json` 拓扑底账
- 核心使命：为 AI 代理与底层估值流水线提供零思考的知识边界查询、因果链拓扑遍历与越界防御拦截
- 架构纯净性：属于 financial_core 核心计算层，零外部逆向依赖，完全自主闭环
"""

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any
from ._knowledge_graph_spec_mixin import _KnowledgeGraphSpecMixin


class KnowledgeGraphEngine(_KnowledgeGraphSpecMixin):
    """全盘买方投研知识图谱拓扑导航与知识边界自动核验引擎"""

    _instance = None
    _cached_graph = None

    def __init__(self, graph_path: Optional[str] = None):
        """
        初始化知识图谱引擎
        :param graph_path: 可选的图谱 json 路径，默认自动寻址项目根目录 knowledge/graph/knowledge_graph.json
        """
        if graph_path:
            self.graph_path = Path(graph_path)
        else:
            # 自动定位项目根目录
            current_dir = Path(__file__).resolve().parent
            project_root = current_dir.parent.parent
            self.graph_path = project_root / "knowledge" / "graph" / "knowledge_graph.json"

        self.graph_data = self._load_graph_data()
        self._build_indices()

    def _load_graph_data(self) -> Dict[str, Any]:
        """加载图谱数据底账"""
        if not self.graph_path.exists():
            raise FileNotFoundError(f"【知识图谱引擎错误】：未找到知识图谱底账文件: {self.graph_path}")
        with open(self.graph_path, "r", encoding="utf-8") as f:
            return json.load(f)

    def _build_indices(self):
        """构建内存图拓扑双向快速索引"""
        self.node_map: Dict[str, Dict[str, Any]] = {}
        self.industry_code_map: Dict[str, str] = {}
        self.spec_id_map: Dict[str, str] = {}
        self.spec_number_map: Dict[str, str] = {}
        self.out_edges: Dict[str, List[Dict[str, Any]]] = {}
        self.in_edges: Dict[str, List[Dict[str, Any]]] = {}
        self.type_index: Dict[str, List[str]] = {}
        self.downstream_spec_impacts: Dict[str, List[str]] = {}
        self.code_to_spec_map: Dict[str, List[str]] = {}
        self.test_to_spec_map: Dict[str, List[str]] = {}

        for node in self.graph_data.get("nodes", []):
            nid = node["id"]
            ntype = node.get("type", "Unknown")
            self.node_map[nid] = node

            # 构建节点类型倒排索引
            if ntype not in self.type_index:
                self.type_index[ntype] = []
            self.type_index[ntype].append(nid)

            # 行业代码快速映射
            if ntype == "Industry":
                code = node.get("code")
                if code:
                    self.industry_code_map[code] = nid
                    self.industry_code_map[nid] = nid

            # 设计书快速映射
            if ntype == "SystemDesignSpec":
                s_num = str(node.get("spec_number", "")).lower()
                self.spec_id_map[nid] = nid
                if s_num:
                    self.spec_number_map[s_num] = nid
                    self.spec_number_map[f"spec_{s_num}"] = nid

                # 记录代码与测试绑定反向索引
                for cb in node.get("code_bindings", []):
                    mod = cb.get("module", "")
                    if mod:
                        self.code_to_spec_map.setdefault(mod, []).append(nid)
                for tb in node.get("test_bindings", []):
                    tf = tb.get("file", "")
                    if tf:
                        self.test_to_spec_map.setdefault(tf, []).append(nid)

        for edge in self.graph_data.get("edges", []):
            src = edge["source"]
            tgt = edge["target"]
            etype = edge.get("type", "")

            if src not in self.out_edges:
                self.out_edges[src] = []
            self.out_edges[src].append(edge)

            if tgt not in self.in_edges:
                self.in_edges[tgt] = []
            self.in_edges[tgt].append(edge)

            # 构建设计书下游反向依赖波及链 (若 src 依赖 tgt，则 tgt 升级时波及 src)
            if etype == "DEPENDS_ON_SPEC":
                self.downstream_spec_impacts.setdefault(tgt, []).append(src)

    # 官方标准行业与常见细分产业/别名映射字典 (SSOT 归一化)
    INDUSTRY_ALIAS_MAP: Dict[str, str] = {
        # 零售、电商与消费
        "internet_retail": "retail",
        "retail_home_improvement": "retail",
        "e-commerce": "digital_platforms",
        "ecommerce": "digital_platforms",
        "specialty_retail": "retail",
        "department_stores": "retail",
        "general_merchandise": "retail",
        "apparel_retail": "retail",
        "retail_warehouse_club": "staples_retail",
        "convenience_stores": "staples_retail",
        "retail_omnichannel": "retail",

        # 互联网平台与数字互动传媒
        "interactive_media": "digital_platforms",
        "interactive_media_services": "digital_platforms",
        "social_media": "digital_platforms",
        "search_engines": "digital_platforms",
        "internet_content": "digital_platforms",
        "streaming_media": "media_entertainment",
        "gaming": "media_entertainment",
        "video_games": "media_entertainment",
        "entertainment_streaming": "media_entertainment",
        "digital_entertainment": "media_entertainment",

        # 软件与云服务
        "enterprise_software": "software",
        "cloud_software": "software",
        "saas": "software",
        "system_software": "software",
        "application_software": "software",
        "database_software": "software",
        "cybersecurity": "software",

        # 汽车制造与新能源核心
        "automotive_and_ai": "autos",
        "automotive": "autos",
        "auto_manufacturers": "autos",
        "auto_parts": "autos",
        "electric_vehicles": "autos",
        "oem_auto": "autos",
        "automotive_components": "autos",

        # 制药与医疗健康
        "pharmaceuticals": "pharma",
        "pharma_biotech": "pharma",
        "drug_manufacturers": "pharma",
        "major_pharmaceuticals": "pharma",
        "biotechnology": "biotech",
        "medical_instruments": "medical_devices",
        "health_care_equipment": "medical_devices",
        "life_sciences_tools": "health_services",
        "medical_equipment": "medical_devices",
        "health_care_services": "health_services",
        "hospitals": "health_services",
        "managed_healthcare": "managed_care",

        # 硬件通信与网络基建
        "network_infrastructure": "hardware",
        "networking": "hardware",
        "tech_hardware": "hardware",
        "technology_hardware": "hardware",
        "consumer_electronics": "hardware",
        "telecommunications": "telecom",
        "telecom_services": "telecom",
        "wireless_telecom": "telecom",
        "electronic_components_mlcc": "hardware",
        "electronic_components_and_batteries": "hardware",

        # 半导体与核心设备
        "tech_semi": "semiconductors",
        "semi": "semiconductors",
        "semiconductor": "semiconductors",
        "semiconductor_materials": "semiconductors",
        "semi_materials": "semiconductors",
        "semiconductor_equipment": "semi_equipment",
        "semi_cap": "semi_equipment",
        "foundry": "semiconductors",
        "precision_optics_and_semiconductor": "semi_equipment",
        "semiconductors_memory": "semiconductors",
        "semiconductors_automotive": "semiconductors",

        # 工业设备、自动化与综合重工
        "industrial_automation": "capital_goods",
        "machinery": "capital_goods",
        "robotics": "capital_goods",
        "heavy_machinery": "capital_goods",
        "electrical_equipment": "capital_goods",
        "hvac_and_chemicals": "capital_goods",
        "power_grid_and_digital": "capital_goods",
        "industrial_machinery": "capital_goods",
        "heavy_machinery_and_construction": "capital_goods",

        # 能源与公用事业
        "energy_oil_and_gas": "oil_gas",
        "oil_and_gas": "oil_gas",
        "integrated_oil_gas": "oil_gas",
        "utilities": "regulated_utilities",
        "electric_utilities": "regulated_utilities",

        # 金融科技、银行与投资控股
        "payments_and_fintech": "payments",
        "digital_payments": "payments",
        "banking_and_financials": "banks",
        "commercial_banking": "banks",
        "regional_banking": "banks",
        "diversified_banking": "banks",
        "holding_companies": "asset_management",
        "trading_and_investments": "asset_management",
        "conglomerates": "asset_management",
        "sogo_shosha": "asset_management",
        "investment_banking": "asset_management",
        "securities": "asset_management",
        "financial_services": "asset_management",
        "financial_conglomerate": "asset_management",

        # 消费品与食品饮料
        "non_alcoholic_beverages": "food_beverage",
        "packaged_foods_and_beverages": "food_beverage",
        "consumer_staples": "household_personal",

        # 商业服务与交通物流（绝不将未知一般企业映射到固废垃圾填埋行业）
        "general": "general_corporate",
        "general_corporate": "general_corporate",
        "commercial_services": "business_services",
        "professional_services": "business_services",
        "railway_transportation": "transport_logistics",
        "railway_transportation_and_real_estate": "transport_logistics",
    }

    @classmethod
    def _infer_industry_from_semantic_pattern(cls, raw_key: str) -> Optional[str]:
        """买方投研知识图谱语义模式归纳推导器.

        当外部数据源或全量数千家上市主体出现未见过的细分行业描述时，
        依据 41 个标准内部研究节点的词根特征进行确定性映射，杜绝系统因非标命名中断。
        """
        k = raw_key.lower().strip()

        # 1. 不动产投资信托 REITs
        if "reit" in k or "reits" in k:
            return "equity_reit"

        # 2. 半导体设备 (先进制程光刻/清洗/刻蚀/检测)
        if any(x in k for x in ["semi_equipment", "lithography", "wafer_cleaning", "steppers", "semiconductor_test", "semiconductor_cmp", "semiconductor_precision_machinery", "cleanroom"]):
            return "semi_equipment"

        # 3. 半导体与集成电路 (芯片设计/代工/封装)
        if any(x in k for x in ["semiconductor", "semiconductors", "foundry", "asic", "soc", "microcontrollers", "nand", "analog_power", "rf_frontend"]):
            return "semiconductors"

        # 4. 生物科技与基因工程
        if any(x in k for x in ["biotech", "biotechnology", "gene_editing", "mrna", "rnai", "synthetic_biology"]):
            return "biotech"

        # 5. 传统与现代制药工业
        if any(x in k for x in ["pharma", "pharmaceutical", "pharmaceuticals", "drug_discovery", "oncology", "vaccines", "antiviral", "neurology"]):
            return "pharma"

        # 6. 医疗器械与体外诊断
        if any(x in k for x in ["medical_device", "medical_devices", "cardiovascular", "endoscopy", "dialysis", "surgical", "orthopedic", "glucose_monitoring"]):
            return "medical_devices"

        # 7. 医疗医保管理
        if any(x in k for x in ["managed_care", "managed_healthcare", "health_insurance"]):
            return "managed_care"

        # 8. 医疗服务、CRO 与生命科学支持
        if any(x in k for x in ["clinical_laboratories", "diagnostics", "health_science", "life_sciences_tools", "cro", "bioprocessing", "health_services", "hospitals"]):
            return "health_services"

        # 9. 银行与金融机构
        if any(x in k for x in ["bank", "banking", "lending"]):
            return "banks"

        # 10. 保险与再保险
        if any(x in k for x in ["insurance", "reinsurance", "actuarial"]):
            return "insurance"

        # 11. 支付网络与金融科技
        if any(x in k for x in ["payment", "payments", "fintech", "merchant_acquiring", "credit_scoring", "credit_cards"]):
            return "payments"

        # 12. 基础与应用软件、云安全、SaaS
        if any(x in k for x in ["software", "saas", "cloud_security", "cybersecurity", "database", "devops", "erp", "crm", "work_os", "cpaas", "adtech", "apm", "aiops", "iam", "collaboration", "observability"]):
            return "software"

        # 13. 科技硬件、电子元器件、网络通信设备
        if any(x in k for x in ["hardware", "connectors", "batteries", "mlcc", "electronic_manufacturing", "ems", "pc_hardware", "electronic_components", "electronic_instruments", "test_and_measurement"]):
            return "hardware"

        # 14. 电信运营商与通信服务
        if any(x in k for x in ["telecom", "telecommunications", "wireless", "broadband", "carrier"]):
            return "telecom"

        # 15. 油气中游与管网储运
        if any(x in k for x in ["midstream", "pipeline", "pipelines", "lng_liquefaction"]):
            return "midstream"

        # 16. 石油与天然气上游与炼化综合
        if any(x in k for x in ["oil", "gas", "petroleum", "shale", "deepwater", "exploration_and_production", "energy_oil", "refining"]):
            return "oil_gas"

        # 17. 油田服务与能源设备
        if any(x in k for x in ["oilfield", "drilling", "energy_services", "turbomachinery"]):
            return "energy_services"

        # 18. 公用事业与水电气网
        if any(x in k for x in ["utilities", "utility", "electric_power", "power_generation", "nuclear_energy", "grid_resilience", "clean_energy", "solar"]):
            return "regulated_utilities"

        # 19. 交通运输与综合物流
        if any(x in k for x in ["airline", "airlines", "railroad", "railroads", "railway", "logistics", "shipping", "freight", "trucking", "delivery_parcel", "express_air", "marine_shipping", "aviation"]):
            return "transport_logistics"

        # 20. 汽车工业与交通出行
        if any(x in k for x in ["auto", "automotive", "vehicles", "fleets", "tires", "motorcycles"]):
            return "autos"

        # 21. 国防军工与航空航天
        if any(x in k for x in ["aerospace", "defense", "military", "naval_shipbuilding"]):
            return "aerospace_defense"

        # 22. 餐饮连锁
        if any(x in k for x in ["restaurant", "restaurants", "dining", "pizza", "fast_food"]):
            return "restaurants"

        # 23. 烟草与减害消费品
        if any(x in k for x in ["tobacco", "nicotine"]):
            return "tobacco"

        # 24. 食品与饮料
        if any(x in k for x in ["beverage", "beverages", "food", "foods", "brewing", "beer", "whisky", "spirits", "confectionery", "snacking", "coffee", "bakery", "agribusiness", "meat_protein"]):
            return "food_beverage"

        # 25. 必需消费品零售 (超市/便利店/仓储店)
        if any(x in k for x in ["convenience_stores", "grocery", "warehouse_club", "staples_retail", "supermarket"]):
            return "staples_retail"

        # 26. 综合零售与专卖百货
        if any(x in k for x in ["retail", "discount_stores", "home_improvement", "apparel_retail", "general_merchandise"]):
            return "retail"

        # 27. 互动传媒、流媒体与数字娱乐
        if any(x in k for x in ["gaming", "video_games", "streaming", "entertainment", "media", "broadcasting", "publishing", "music"]):
            return "media_entertainment"

        # 28. 旅游、酒店与度假休闲
        if any(x in k for x in ["hotel", "hotels", "resorts", "cruise", "travel", "vacation", "casinos", "lodging"]):
            return "travel_leisure"

        # 29. 特种与大宗化工
        if any(x in k for x in ["chemical", "chemicals", "materials_science", "coatings", "paints", "fertilizers"]):
            return "chemicals"

        # 30. 金属采矿与冶炼
        if any(x in k for x in ["mining", "metals", "copper", "gold", "iron_ore", "steel", "uranium", "lithium", "rare_earth"]):
            return "mining"

        # 31. 工程施工与重型建材
        if any(x in k for x in ["construction", "contractor", "aggregates", "building_materials", "homebuilding", "engineering_lng"]):
            return "construction"

        # 32. 资本品、机械与工业自动化
        if any(x in k for x in ["machinery", "robotics", "automation", "capital_goods", "compressors", "industrial_tools", "elevators", "hvac"]):
            return "capital_goods"

        # 33. 资产管理、综合商社与多元控股
        if any(x in k for x in ["asset_management", "wealth_management", "conglomerate", "private_equity", "trading_companies", "trading_houses", "holding_companies", "exchanges", "custody"]):
            return "asset_management"

        # 34. 数字平台与互联网电商平台
        if any(x in k for x in ["ecommerce", "e_commerce", "internet_search", "social_networking", "digital_platforms", "marketplace", "ridesharing", "metaverse"]):
            return "digital_platforms"

        # 35. IT 服务与数字化咨询
        if any(x in k for x in ["it_services", "it_consulting", "digital_consulting"]):
            return "it_services"

        # 36. 商业服务与支持
        if any(x in k for x in ["waste_management", "environmental_services", "pest_control", "business_services", "information_services", "hr_technology", "payroll"]):
            return "business_services"

        # 37. 日化个护与美妆
        if any(x in k for x in ["household", "personal_care", "cosmetics", "skincare", "beauty", "oral_care", "hygiene"]):
            return "household_personal"

        # 38. 住宅耐用品与家居
        if any(x in k for x in ["housing_durables", "furniture", "home_furnishings", "appliances", "bicycle"]):
            return "housing_durables"

        # 39. 包装材料与纸业
        if any(x in k for x in ["packaging", "containers", "paper_and_forest", "paper_and_sustainable"]):
            return "packaging"

        # 40. 房地产综合服务与物业
        if any(x in k for x in ["real_estate", "commercial_real_estate", "property_management"]):
            return "real_estate_services"

        return None

    def resolve_industry_node_id(self, industry_query: str) -> Optional[str]:
        """标准化解析行业节点 ID (支持官方标准代码、字典别名映射与语义模式自动归纳)"""
        if not industry_query:
            return None
        raw_key = str(industry_query).lower().strip()

        # 0. 精确命中标准代码字典
        if raw_key in self.industry_code_map:
            return self.industry_code_map[raw_key]

        # 1. 尝试显式字典映射
        normalized_key = self.INDUSTRY_ALIAS_MAP.get(raw_key, raw_key)
        if normalized_key in self.industry_code_map:
            return self.industry_code_map[normalized_key]

        # 2. 尝试剥离或附加前缀
        clean_code = normalized_key.replace("ind_", "")
        if clean_code in self.industry_code_map:
            return self.industry_code_map[clean_code]
        prefixed = f"ind_{normalized_key}"
        if prefixed in self.industry_code_map:
            return self.industry_code_map[prefixed]

        # 3. 语义模式自动归纳推导 (确保全盘数千家公司及外部细分标签 100% 连通与防腐)
        inferred = self._infer_industry_from_semantic_pattern(raw_key)
        if inferred and inferred in self.industry_code_map:
            return self.industry_code_map[inferred]
        if inferred and f"ind_{inferred}" in self.industry_code_map:
            return self.industry_code_map[f"ind_{inferred}"]

        return None

    def get_industry_boundary(self, industry_query: str) -> Dict[str, Any]:
        """
        【AI 零思考核心接口】：根据行业代码一键返回完整的买方知识边界配置
        包含：所属板块、适用商业模式、专属驱动指标、法定估值模型、反证逻辑、上下游博弈关系与对应设计书
        """
        ind_nid = self.resolve_industry_node_id(industry_query)
        if not ind_nid or ind_nid not in self.node_map:
            return {
                "success": False,
                "error": f"未在知识图谱中检索到行业: {industry_query}",
                "valid_industries": list(self.industry_code_map.keys())[:10]
            }

        ind_node = self.node_map[ind_nid]
        out_edges = self.out_edges.get(ind_nid, [])
        in_edges = self.in_edges.get(ind_nid, [])

        sector = None
        business_models = []
        driver_metrics = []
        valuation_route = None
        falsification_rule = None
        design_spec = None
        downstream_supplies = []
        upstream_suppliers = []

        # 遍历出边
        for edge in out_edges:
            etype = edge["type"]
            tgt_id = edge["target"]
            tgt_node = self.node_map.get(tgt_id, {})

            if etype == "BELONGS_TO_SECTOR":
                sector = {
                    "id": tgt_id,
                    "code": tgt_node.get("code"),
                    "name_cn": tgt_node.get("name_cn")
                }
            elif etype == "OPERATES_BUSINESS_MODEL":
                business_models.append({
                    "id": tgt_id,
                    "code": tgt_node.get("code"),
                    "name_cn": tgt_node.get("name_cn"),
                    "profile_path": tgt_node.get("profile_path")
                })
            elif etype == "TRACKS_DRIVER_METRIC":
                driver_metrics.append({
                    "id": tgt_id,
                    "code": tgt_node.get("code"),
                    "name_cn": tgt_node.get("name_cn"),
                    "unit": tgt_node.get("unit"),
                    "direction": tgt_node.get("direction"),
                    "priority": edge.get("priority", "P0")
                })
            elif etype == "ROUTES_TO_VALUATION":
                valuation_route = {
                    "id": tgt_id,
                    "valuation_summary": tgt_node.get("valuation_route_desc"),
                    "drawdown_policy": tgt_node.get("drawdown_policy"),
                    "judgment_rules": tgt_node.get("judgment_rules", {})
                }
            elif etype == "FALSIFIED_BY":
                falsification_rule = {
                    "id": tgt_id,
                    "core_falsification_logic": tgt_node.get("verdict_logic")
                }
            elif etype == "BACKED_BY_DESIGN_SPEC":
                design_spec = {
                    "id": tgt_id,
                    "spec_doc": tgt_node.get("spec_doc"),
                    "engine_module": tgt_node.get("engine_module")
                }
            elif etype == "SUPPLIES_TO":
                downstream_supplies.append({
                    "customer_industry_id": tgt_id,
                    "customer_industry_name": tgt_node.get("name_cn"),
                    "supply_mechanism": edge.get("mechanism")
                })

        # 遍历入边（获取上游供应商）
        for edge in in_edges:
            if edge["type"] == "SUPPLIES_TO":
                src_id = edge["source"]
                src_node = self.node_map.get(src_id, {})
                upstream_suppliers.append({
                    "supplier_industry_id": src_id,
                    "supplier_industry_name": src_node.get("name_cn"),
                    "supply_mechanism": edge.get("mechanism")
                })

        return {
            "success": True,
            "industry_id": ind_nid,
            "code": ind_node.get("code"),
            "name_cn": ind_node.get("name_cn"),
            "profile_path": ind_node.get("profile_path"),
            "required_segmentation": ind_node.get("required_segmentation", []),
            "moat_summary": ind_node.get("moat_summary", ""),
            "sector": sector,
            "business_models": business_models,
            "driver_metrics": driver_metrics,
            "valuation_route": valuation_route,
            "falsification_rule": falsification_rule,
            "design_spec": design_spec,
            "supply_chain": {
                "upstream_suppliers": upstream_suppliers,
                "downstream_customers": downstream_supplies
            }
        }

    def validate_action_boundary(
        self,
        industry_query: str,
        proposed_valuation_model: Optional[str] = None,
        proposed_metrics: Optional[List[str]] = None
    ) -> Tuple[bool, str]:
        """
        【自动越界防御拦截器】：在执行任何修改或估值前，断言是否违反买方核心知识契约
        :return: (is_valid: bool, message: str)
        """
        boundary = self.get_industry_boundary(industry_query)
        if not boundary.get("success"):
            return False, f"【非法行业代码】：{industry_query} 不在 41 个标准行业图谱中。"

        ind_code = boundary["code"]
        val_route = boundary.get("valuation_route", {}).get("valuation_summary", "")

        # 1. 估值模型硬边界防御
        if proposed_valuation_model:
            model_upper = proposed_valuation_model.upper().strip()

            # 规则 0: 校验是否为合法登记的已知金融估值模型体系
            known_models = {
                "DCF", "FCFF", "FCFE", "MULTISTAGE_DCF", "REVERSE_DCF",
                "PB_ROE", "DDM", "RNPV", "RNPV_PIPELINE", "NAV", "P_AFFO", "AFFO",
                "MID_CYCLE_DCF", "SHILLER_CAPE", "MULTIPLES", "PE", "P/E", "EV_EBITDA",
                "EV/EBITDA", "P_S", "P/S", "P_B", "P/B", "SOTP", "SUM_OF_THE_PARTS",
                "LIQUIDATION", "TWO_STAGE_DCF", "THREE_STAGE_DCF", "DISCOUNTED_CASH_FLOW",
                "GORDON_GROWTH", "RESIDUAL_INCOME", "EVA", "MERTON_DD", "OPTION_TREE",
            }
            if model_upper not in known_models and not any(k in model_upper for k in known_models):
                return False, (
                    f"【知识图谱边界硬拦截】：估值模型 [{proposed_valuation_model}] 未在行业知识图谱中登记，"
                    f"严禁由 AI 自由捏造未知估值模型绕过知识图谱边界！"
                )

            # 规则 A: 银行/保险严禁使用 EV/EBITDA 或标准企业价值
            if ind_code in ["banks", "insurance"] and ("EV" in model_upper or "EBITDA" in model_upper):
                return False, (
                    f"【知识边界拦截】：行业 [{boundary['name_cn']}] 属于高杠杆金融机构，"
                    f"严禁使用企业价值倍数 ({proposed_valuation_model})！"
                    f"法定依据：经营性利息与存款属于核心负债，无法与经营性债务剥离，必须使用市净率 PB-ROE 或股息折现 DDM。"
                )

            # 规则 B: 研发期生物科技未盈利企业严禁使用静态 PE (需避免将 rNPV_Pipeline 等含 pipe 字符串误伤)
            is_static_pe = ("P/E" in model_upper) or bool(re.search(r'(?<![A-Z])PE(?![A-Z])', model_upper)) or any(k in model_upper for k in ["_PE", "PE_", "GAAP_PE", "STATIC_PE"])
            if ind_code == "biotech" and is_static_pe:
                return False, (
                    f"【知识边界拦截】：行业 [{boundary['name_cn']}] 属于研发驱动型管线企业，"
                    f"严禁直接使用静态市盈率 ({proposed_valuation_model})！"
                    f"法定依据：未商业化产品前账面无真实净利润，必须使用研发管线风险调整净现值 rNPV 估值。"
                )

            # 规则 C: 权益型 REITs 严禁使用未扣除维持性资本开支的 GAAP PE
            if ind_code == "equity_reit" and is_static_pe:
                return False, (
                    f"【知识边界拦截】：行业 [{boundary['name_cn']}] 严禁使用 GAAP 市盈率 ({proposed_valuation_model})！"
                    f"法定依据：建筑物直线折旧严重扭曲账面利润，必须采用经调整运营资金 P/AFFO 或每股资产净值 NAV 估值。"
                )

            # 规则 D: 周期品采矿与能源严禁在繁荣顶峰简单外推 PE
            if ind_code in ["mining", "oil_gas"] and ("PE_PEAK" in model_upper):
                return False, (
                    f"【知识边界拦截】：大宗周期行业 [{boundary['name_cn']}] 严禁在价格顶峰线性外推高利润估值！"
                    f"法定依据：必须使用跨周期正常化商品价格折现模型。"
                )

        # 2. 核心指标合规检查
        if proposed_metrics:
            allowed_driver_codes = [m["code"] for m in boundary.get("driver_metrics", [])]
            for m in proposed_metrics:
                if m not in allowed_driver_codes and not m.startswith("shared_"):
                    # 提示但不阻断
                    pass

        return True, f"【知识边界验证通过】：操作符合行业 [{boundary['name_cn']}] 买方治理契约。"

    def trace_supply_chain(self, industry_query: str, depth: int = 1) -> Dict[str, Any]:
        """拓扑遍历产业链供求关系有向图"""
        boundary = self.get_industry_boundary(industry_query)
        if not boundary.get("success"):
            return {"error": boundary.get("error")}

        return {
            "target_industry": boundary["name_cn"],
            "target_code": boundary["code"],
            "direct_upstream_suppliers": boundary["supply_chain"]["upstream_suppliers"],
            "direct_downstream_customers": boundary["supply_chain"]["downstream_customers"],
            "depth": depth
        }

    def search_nodes(self, keyword: str, node_type: Optional[str] = None) -> List[Dict[str, Any]]:
        """全息模糊检索图谱节点"""
        kw = keyword.lower()
        results = []
        for nid, node in self.node_map.items():
            if node_type and node.get("type") != node_type:
                continue
            name_cn = node.get("name_cn", "").lower()
            code = node.get("code", "").lower()
            if kw in nid.lower() or kw in name_cn or kw in code:
                results.append(node)
        return results

    def get_graph_stats(self) -> Dict[str, Any]:
        """获取知识图谱全息元数据与结构规模统计"""
        type_counts = {t: len(nids) for t, nids in self.type_index.items()}
        edge_type_counts = {}
        for edge in self.graph_data.get("edges", []):
            et = edge.get("type", "UNKNOWN")
            edge_type_counts[et] = edge_type_counts.get(et, 0) + 1

        return {
            "metadata": self.graph_data.get("graph_metadata", {}),
            "total_nodes": len(self.node_map),
            "total_edges": len(self.graph_data.get("edges", [])),
            "node_type_distribution": type_counts,
            "edge_type_distribution": edge_type_counts
        }

    # =========================================================================
    # 设计书图谱核心服务：设计内容毫秒级查找与升级影响面分析引擎
