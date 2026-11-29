#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""知识图谱设计规范 (Design Spec) 边界检索与升级影响分析 Mixin."""

import json
import os
import re
from pathlib import Path
from typing import Dict, List, Optional, Tuple, Any



class _KnowledgeGraphSpecMixin:
    """知识图谱设计文档节点解析、升级影响拓扑评估与完整性校验 Mixin."""

    def resolve_spec_node_id(self, spec_query: str) -> Optional[str]:
        """
        标准化解析设计书节点 ID
        支持格式：'14', 'spec_14', 'docs/14-财报解析标准化与计算功能设计.md', 或标题模糊匹配
        """
        q = str(spec_query).strip().lower()
        if q in self.spec_id_map:
            return self.spec_id_map[q]
        if q in self.spec_number_map:
            return self.spec_number_map[q]

        # 尝试剥离 spec_ 前缀或路径前缀
        clean_num = q.replace("spec_", "").replace("docs/", "")
        if "-" in clean_num:
            clean_num = clean_num.split("-")[0]
        if clean_num in self.spec_number_map:
            return self.spec_number_map[clean_num]

        # 尝试按标题模糊匹配
        for nid, node in self.node_map.items():
            if node.get("type") == "SystemDesignSpec":
                title = node.get("title", "").lower()
                doc_path = node.get("doc_path", "").lower()
                if q in title or q in doc_path:
                    return nid
        return None

    def get_design_spec_boundary(self, spec_query: str) -> Dict[str, Any]:
        """
        【设计书边界核心接口】：一键获取设计书的完整技术规格、代码实现、测试套件及上下游 DAG
        """
        s_nid = self.resolve_spec_node_id(spec_query)
        if not s_nid or s_nid not in self.node_map:
            return {
                "success": False,
                "error": f"未在设计书图谱中检索到设计书: {spec_query}",
                "valid_specs": list(self.spec_number_map.keys())[:15]
            }

        node = self.node_map[s_nid]
        out_edges = self.out_edges.get(s_nid, [])

        upstream_specs = []
        code_modules = []
        test_files = []

        for edge in out_edges:
            etype = edge.get("type", "")
            tgt_id = edge.get("target", "")
            tgt_node = self.node_map.get(tgt_id, {})

            if etype == "DEPENDS_ON_SPEC":
                upstream_specs.append({
                    "spec_id": tgt_id,
                    "spec_number": tgt_node.get("spec_number"),
                    "title": tgt_node.get("title"),
                    "doc_path": tgt_node.get("doc_path")
                })
            elif etype == "IMPLEMENTED_BY_CODE":
                code_modules.append({
                    "code_id": tgt_id,
                    "module_name": tgt_node.get("module_name"),
                    "file_path": tgt_node.get("file_path"),
                    "description": tgt_node.get("description")
                })
            elif etype == "VERIFIED_BY_TEST":
                test_files.append({
                    "test_id": tgt_id,
                    "file_path": tgt_node.get("file_path"),
                    "test_class": tgt_node.get("test_class"),
                    "tier": tgt_node.get("tier")
                })

        # 获取下游直接依赖本设计书的模块
        downstream_ids = self.downstream_spec_impacts.get(s_nid, [])
        downstream_specs = []
        for d_id in downstream_ids:
            d_node = self.node_map.get(d_id, {})
            downstream_specs.append({
                "spec_id": d_id,
                "spec_number": d_node.get("spec_number"),
                "title": d_node.get("title"),
                "doc_path": d_node.get("doc_path")
            })

        return {
            "success": True,
            "spec_id": s_nid,
            "spec_number": node.get("spec_number"),
            "title": node.get("title"),
            "doc_path": node.get("doc_path"),
            "subsystem": node.get("subsystem"),
            "core_features": node.get("core_features", []),
            "key_algorithms": node.get("key_algorithms", []),
            "code_bindings": code_modules,
            "test_bindings": test_files,
            "upstream_dependencies": upstream_specs,
            "direct_downstream_impacts": downstream_specs
        }

    def find_design_content(self, query: str, search_type: Optional[str] = None) -> List[Dict[str, Any]]:
        """
        【设计内容多维秒级查找接口】：解决开发与改修过程中的定位难题
        支持按业务关键词、算法公式名称、代码类名、测试文件名或编号搜索设计书与功能点
        """
        q = str(query).strip().lower()
        results = []

        for nid in self.type_index.get("SystemDesignSpec", []):
            node = self.node_map.get(nid, {})
            title = node.get("title", "").lower()
            doc_path = node.get("doc_path", "").lower()
            spec_num = str(node.get("spec_number", "")).lower()
            subsystem = node.get("subsystem", "").lower()
            features = [f.lower() for f in node.get("core_features", [])]
            algorithms = [a.lower() for a in node.get("key_algorithms", [])]

            matched_fields = []
            relevance_score = 0
            if q == spec_num or q == f"spec_{spec_num}":
                matched_fields.append("spec_number")
                relevance_score += 100
            if q in title:
                matched_fields.append("title")
                relevance_score += 50
            if q in doc_path:
                matched_fields.append("doc_path")
                relevance_score += 20
            if q in subsystem:
                matched_fields.append("subsystem")
                relevance_score += 15
            if any(q in f for f in features):
                matched_fields.append("core_features")
                relevance_score += 30
            if any(q in a for a in algorithms):
                matched_fields.append("key_algorithms")
                relevance_score += 30

            # 匹配代码模块
            matched_code = []
            for cb in node.get("code_bindings", []):
                mod = cb.get("module", "").lower()
                c_file = cb.get("file", "").lower()
                desc = cb.get("description", "").lower()
                if q in mod or q in c_file or q in desc:
                    matched_code.append(cb)

            if matched_code:
                matched_fields.append("code_bindings")
                relevance_score += 10

            # 匹配测试文件
            matched_tests = []
            for tb in node.get("test_bindings", []):
                t_file = tb.get("file", "").lower()
                t_cls = tb.get("test_class", "").lower()
                if q in t_file or q in t_cls:
                    matched_tests.append(tb)

            if matched_tests:
                matched_fields.append("test_bindings")
                relevance_score += 5

            if matched_fields:
                results.append({
                    "spec_id": nid,
                    "spec_number": node.get("spec_number"),
                    "title": node.get("title"),
                    "doc_path": node.get("doc_path"),
                    "subsystem": node.get("subsystem"),
                    "relevance_score": relevance_score,
                    "matched_dimensions": matched_fields,
                    "core_features": node.get("core_features", []),
                    "key_algorithms": node.get("key_algorithms", []),
                    "code_bindings": node.get("code_bindings", []),
                    "test_bindings": node.get("test_bindings", []),
                    "upstream_specs": node.get("upstream_specs", []),
                    "downstream_impact_count": len(self.downstream_spec_impacts.get(nid, []))
                })

        # 按相关度分数从高到低排序
        results.sort(key=lambda x: x.get("relevance_score", 0), reverse=True)
        return results

    def analyze_upgrade_impact(self, spec_query: str) -> Dict[str, Any]:
        """
        【升级影响面拓扑分析引擎】：在升级设计书或功能前，精准推演下游波及半径
        返回：直接下游设计书、间接传递波及设计书、波及代码模块、必须回归的测试用例及风险评级
        """
        boundary = self.get_design_spec_boundary(spec_query)
        if not boundary.get("success"):
            return boundary

        target_id = boundary["spec_id"]

        # BFS 拓扑遍历获取全部下游传递依赖
        visited_specs = set()
        queue = [target_id]
        direct_downstream = []
        transitive_downstream = []

        while queue:
            curr = queue.pop(0)
            downstream_ids = self.downstream_spec_impacts.get(curr, [])
            for d_id in downstream_ids:
                if d_id not in visited_specs and d_id != target_id:
                    visited_specs.add(d_id)
                    d_node = self.node_map.get(d_id, {})
                    info = {
                        "spec_id": d_id,
                        "spec_number": d_node.get("spec_number"),
                        "title": d_node.get("title"),
                        "doc_path": d_node.get("doc_path"),
                        "subsystem": d_node.get("subsystem")
                    }
                    if curr == target_id:
                        direct_downstream.append(info)
                    else:
                        transitive_downstream.append(info)
                    queue.append(d_id)

        # 收集受波及的代码模块与测试用例
        all_affected_spec_ids = [target_id] + list(visited_specs)
        affected_code_modules = []
        mandatory_tests = []
        seen_files = set()
        seen_tests = set()

        for s_id in all_affected_spec_ids:
            s_node = self.node_map.get(s_id, {})
            for cb in s_node.get("code_bindings", []):
                c_file = cb.get("file")
                if c_file and c_file not in seen_files:
                    seen_files.add(c_file)
                    affected_code_modules.append(cb)
            for tb in s_node.get("test_bindings", []):
                t_file = tb.get("file")
                if t_file and t_file not in seen_tests:
                    seen_tests.add(t_file)
                    mandatory_tests.append(tb)

        # 风险评级判定
        target_num = boundary["spec_number"]
        if target_num in ["00", "01", "04", "09", "14"]:
            risk_level = "Critical"
            risk_desc = "底层核心基石或数据平账底座：改动将全局传导，严禁破坏单向无环解耦与平账等式！"
        elif target_num in ["23", "25", "26", "33"]:
            risk_level = "High"
            risk_desc = "核心算法或全量资产调度引擎：影响多资产分析与批量流水线，需严格回归。"
        elif target_num in ["21", "27", "31", "32"]:
            risk_level = "Medium"
            risk_desc = "研报合成与主看板呈现层：改动涉及工作簿与卡片渲染，需验证视觉Token一致性。"
        else:
            risk_level = "Low"
            risk_desc = "局部规范或独立说明：影响范围较小，执行局部单测回归即可。"

        return {
            "success": True,
            "target_spec": {
                "spec_id": target_id,
                "spec_number": boundary["spec_number"],
                "title": boundary["title"],
                "doc_path": boundary["doc_path"],
                "subsystem": boundary["subsystem"]
            },
            "risk_assessment": {
                "risk_level": risk_level,
                "risk_description": risk_desc
            },
            "impact_radius": {
                "direct_downstream_specs": direct_downstream,
                "transitive_downstream_specs": transitive_downstream,
                "total_affected_specs_count": len(all_affected_spec_ids)
            },
            "affected_code_modules": affected_code_modules,
            "mandatory_regression_tests": mandatory_tests,
            "safety_architectural_directives": [
                "1. 严格四层依赖单向性：底层核心 (financial_core) 严禁 import 外层模块；",
                "2. 资产负债平账自检：财报数据改修必须通过 Assets = Liabilities + Equity 刚性断言；",
                "3. 零绝对路径硬编码：工具环境与路径必须使用相对路径动态探测；",
                "4. 密码学账本防伪：所有预测与对账必须由 PredictionLedger SHA-256 验签；",
                "5. 100% 物理消除所有 Emoji 表情符号，采用纯自然中文商业语义。"
            ]
        }

    def generate_upgrade_checklist(self, spec_query: str, upgrade_summary: str = "功能升级与契约对齐") -> Dict[str, Any]:
        """
        【升级检查单生成器】：严格遵循 docs/36 规范，自动输出五步升级实施闭环清单
        """
        impact = self.analyze_upgrade_impact(spec_query)
        if not impact.get("success"):
            return impact

        target = impact["target_spec"]
        spec_num = target["spec_number"]
        spec_title = target["title"]
        doc_path = target["doc_path"]

        checklist_steps = [
            {
                "step": 1,
                "name": "设计文档修订与契约对齐 (Spec Amendment)",
                "action": f"编辑更新设计文档 [{doc_path}]",
                "checkpoints": [
                    f"在 [{doc_path}] 记录升级版本号与变更原因；",
                    "补充新增功能的架构设计、状态机枚举与字段契约；",
                    "若涉及数据结构变动，同步更新 docs/*-dictionary/ 对应的数据字典。"
                ]
            },
            {
                "step": 2,
                "name": "底层代码改造与向后兼容性 (Code Implementation)",
                "action": "根据设计书改造目标代码类与函数",
                "target_modules": [m.get("file_path") for m in impact.get("affected_code_modules", [])[:5]],
                "checkpoints": [
                    "遵循纯相对导入，严禁向外层反向引用；",
                    "数值与定价计算注入除零除负防御、极值有限责任下界；",
                    "保持公共接口参数签名向后兼容，不破坏已有下游调用。"
                ]
            },
            {
                "step": 3,
                "name": "单体与集成测试用例增补 (Unit & Integration Testing)",
                "action": "在对应测试文件中追加针对本次升级场景的断言",
                "checkpoints": [
                    "在测试方法中补充清晰的中文描述、正常边界与异常仿真场景；",
                    "断言新增边界与逻辑 100% 毫秒级 PASS。"
                ]
            },
            {
                "step": 4,
                "name": "下游关联模块与全链路回归 (Downstream Regression)",
                "action": "执行受波及下游模块的回归测试",
                "tests_to_run": [t.get("file_path") for t in impact.get("mandatory_regression_tests", [])[:8]],
                "checkpoints": [
                    f"重点核验直接波及的 {len(impact['impact_radius']['direct_downstream_specs'])} 个下游设计书功能是否完好；",
                    "确保受影响测试用例 100% 成功，用例数量只增不减。"
                ]
            },
            {
                "step": 5,
                "name": "四道硬门禁验收与原子规范提交 (Gate Verification & Commit)",
                "action": "按顺序执行项目四大硬门禁",
                "commands": [
                    "python scripts/verify_architecture_integrity.py",
                    "python -m unittest discover -s scripts -p 'test_*.py'",
                    "python scripts/test_data_store.py && python scripts/validate_knowledge_structure.py",
                    "git add -A && git commit -m 'feat/refactor(spec-" + str(spec_num) + "): " + upgrade_summary + "'"
                ],
                "checkpoints": [
                    "门禁 1: 架构完整性巡检零污染、零环路；",
                    "门禁 2: 全量单测 100% 零失败；",
                    "门禁 3: 四大治理回归全绿；",
                    "门禁 4: 密码学账本验签通过 (tampered == False)。"
                ]
            }
        ]

        return {
            "success": True,
            "target_spec_number": spec_num,
            "target_spec_title": spec_title,
            "upgrade_summary": upgrade_summary,
            "risk_level": impact["risk_assessment"]["risk_level"],
            "checklist_steps": checklist_steps
        }

    def verify_graph_disk_integrity(self) -> Dict[str, Any]:
        """
        【物理磁盘链路保真性自动核验】：
        断言图谱中登记的所有设计书 doc_path、代码 file_path、测试 file_path 在本地磁盘真实存在
        """
        current_dir = Path(__file__).resolve().parent
        project_root = current_dir.parent.parent

        checked_docs = []
        checked_codes = []
        checked_tests = []
        missing_items = []

        for nid in self.type_index.get("SystemDesignSpec", []):
            node = self.node_map.get(nid, {})
            # 检查设计书路径
            doc_path = node.get("doc_path", "")
            if doc_path:
                full_doc = project_root / doc_path
                exists = full_doc.exists()
                checked_docs.append({"path": doc_path, "exists": exists})
                if not exists:
                    missing_items.append({"type": "DesignSpecDoc", "path": doc_path, "from_spec": nid})

            # 检查代码物理路径
            for cb in node.get("code_bindings", []):
                c_file = cb.get("file", "")
                if c_file:
                    full_code = project_root / c_file
                    exists = full_code.exists()
                    checked_codes.append({"path": c_file, "exists": exists})
                    if not exists:
                        missing_items.append({"type": "CodeFile", "path": c_file, "from_spec": nid})

            # 检查测试物理路径
            for tb in node.get("test_bindings", []):
                t_file = tb.get("file", "")
                if t_file and "*" not in t_file:
                    full_test = project_root / t_file
                    exists = full_test.exists()
                    checked_tests.append({"path": t_file, "exists": exists})
                    if not exists:
                        missing_items.append({"type": "TestFile", "path": t_file, "from_spec": nid})

        total_checked = len(checked_docs) + len(checked_codes) + len(checked_tests)
        is_all_valid = len(missing_items) == 0

        return {
            "all_valid": is_all_valid,
            "total_checked": total_checked,
            "docs_checked": len(checked_docs),
            "code_files_checked": len(checked_codes),
            "test_files_checked": len(checked_tests),
            "missing_count": len(missing_items),
            "missing_items": missing_items
        }

