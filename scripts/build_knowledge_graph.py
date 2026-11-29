#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
scripts/build_knowledge_graph.py

根据系统设计书、41个行业深度研报、商业模式字典与指标目录，
自动抽取构建强类型、图拓扑化、机器自验证的单一事实来源知识图谱底账：
`knowledge/graph/knowledge_graph.json`。
"""

import json
import os
import re
import sys
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT_DIR = Path(__file__).resolve().parent.parent

from scripts._knowledge_graph_topology_data import (
    SUPPLY_CHAIN_EDGES,
    ID_NORM_MAP,
    INDUSTRY_SPEC_MAPPINGS,
    SYSTEM_DESIGN_SPECS,
)

def extract_markdown_profile(md_path: Path):
    """从行业 Markdown 正式档案中提取结构化事实与段落"""
    if not md_path.exists():
        return {}
    text = md_path.read_text(encoding="utf-8")

    # 提取法定买方反证逻辑
    falsify_match = re.search(r"\*\*法定买方核心反证逻辑\*\*：\s*“?([^”\n]+)”?", text)
    falsify_text = falsify_match.group(1).strip() if falsify_match else ""

    # 提取估值适配
    val_match = re.search(r"### 4\. 估值适配\s*\n+([^\n#]+)", text)
    valuation_summary = val_match.group(1).strip() if val_match else ""

    # 提取深跌适配
    drawdown_match = re.search(r"### 5\. 深跌适配\s*\n+([^\n#]+)", text)
    drawdown_summary = drawdown_match.group(1).strip() if drawdown_match else ""

    # 提取核心护城河结构解剖
    moat_section_match = re.search(r"### 1\. 核心护城河结构解剖\s*\n+(.*?)(?=### 2\.|\n## )", text, re.DOTALL)
    moat_text = moat_section_match.group(1).strip() if moat_section_match else ""

    return {
        "falsification_logic": falsify_text,
        "valuation_summary": valuation_summary,
        "drawdown_summary": drawdown_summary,
        "moat_structure_summary": moat_text[:400] + ("..." if len(moat_text) > 400 else "")
    }

def build_knowledge_graph():
    print("[开始构建] 全盘买方投研知识与设计书双核图谱底账 (knowledge_graph.json)...")

    # 读取原始基础配置
    ind_tax_path = ROOT_DIR / "knowledge" / "taxonomy" / "industries.json"
    rules_tax_path = ROOT_DIR / "knowledge" / "taxonomy" / "industry_rules.json"
    bm_tax_path = ROOT_DIR / "knowledge" / "taxonomy" / "business_models.json"
    metrics_path = ROOT_DIR / "knowledge" / "metrics" / "catalog.json"

    ind_tax = json.loads(ind_tax_path.read_text(encoding="utf-8"))
    rules_tax = json.loads(rules_tax_path.read_text(encoding="utf-8"))
    bm_tax = json.loads(bm_tax_path.read_text(encoding="utf-8"))
    metrics_catalog = json.loads(metrics_path.read_text(encoding="utf-8"))

    rules_map = {r["industry_id"]: r for r in rules_tax["rules"]}
    metrics_map = {m["id"]: m for m in metrics_catalog.get("metrics", [])}

    nodes = []
    edges = []

    # 1. 构建板块节点 (Sectors)
    sector_nodes = [n for n in ind_tax["nodes"] if n["level"] == "sector"]
    for s in sector_nodes:
        nodes.append({
            "id": f"sec_{s['id']}",
            "type": "Sector",
            "code": s["id"],
            "name_cn": s["name"],
            "status": "active"
        })
    print(f"  [完成] 已注入 {len(sector_nodes)} 个标准经济板块节点")

    # 2. 构建商业模式节点 (Business Models)
    bm_nodes = bm_tax.get("models", [])
    for bm in bm_nodes:
        nodes.append({
            "id": f"bm_{bm['id']}",
            "type": "BusinessModel",
            "code": bm["id"],
            "name_cn": bm.get("name", bm["id"]),
            "profile_path": bm.get("profile_path", f"knowledge/business_models/{bm['id']}.md"),
            "revenue_mechanism": bm.get("revenue_mechanism", ""),
            "status": "active"
        })
    print(f"  [完成] 已注入 {len(bm_nodes)} 个标准商业模式节点")

    # 3. 构建指标节点 (DriverMetrics)
    for m_id, m in metrics_map.items():
        nodes.append({
            "id": f"metric_{m_id}",
            "type": "DriverMetric",
            "code": m_id,
            "name_cn": m.get("name", m_id),
            "unit": m.get("unit", ""),
            "direction": m.get("direction", "higher_is_better"),
            "category": m.get("category", "industry_driver"),
            "status": "active"
        })
    print(f"  [完成] 已注入 {len(metrics_map)} 个量化指标节点")

    # 4. 构建行业节点 (Industries) 及其关系与附属子节点
    industry_raw_nodes = [n for n in ind_tax["nodes"] if n["level"] == "industry"]
    for ind in industry_raw_nodes:
        ind_id = ind["id"]
        sec_id = ind["parent_id"]
        rule = rules_map.get(ind_id, {})
        md_file = ROOT_DIR / ind.get("profile_path", "")
        extracted_info = extract_markdown_profile(md_file)
        spec_info = INDUSTRY_SPEC_MAPPINGS.get(ind_id, {})

        # 行业主节点
        ind_node_id = f"ind_{ind_id}"
        nodes.append({
            "id": ind_node_id,
            "type": "Industry",
            "code": ind_id,
            "name_cn": ind["name"],
            "sector_code": sec_id,
            "profile_path": ind.get("profile_path", ""),
            "required_segmentation": rule.get("required_segmentation", []),
            "status": "adapted_v2",
            "moat_summary": extracted_info.get("moat_structure_summary", "")
        })

        # 边: 行业 -> 板块
        edges.append({
            "source": ind_node_id,
            "target": f"sec_{sec_id}",
            "type": "BELONGS_TO_SECTOR"
        })

        # 边: 行业 -> 商业模式
        for bm_id in ind.get("business_model_ids", []):
            edges.append({
                "source": ind_node_id,
                "target": f"bm_{bm_id}",
                "type": "OPERATES_BUSINESS_MODEL"
            })

        # 边: 行业 -> 指标
        for m_id in rule.get("metric_ids", []):
            edges.append({
                "source": ind_node_id,
                "target": f"metric_{m_id}",
                "type": "TRACKS_DRIVER_METRIC",
                "priority": "P0"
            })

        # 附属节点: 估值路由节点 (ValuationRoute)
        val_node_id = f"val_route_{ind_id}"
        val_desc = rule.get("valuation_route", extracted_info.get("valuation_summary", ""))
        nodes.append({
            "id": val_node_id,
            "type": "ValuationRoute",
            "industry_code": ind_id,
            "valuation_route_desc": val_desc,
            "drawdown_policy": rule.get("drawdown_policy", extracted_info.get("drawdown_summary", "")),
            "judgment_rules": rule.get("judgment", {})
        })
        edges.append({
            "source": ind_node_id,
            "target": val_node_id,
            "type": "ROUTES_TO_VALUATION"
        })

        # 附属节点: 反证逻辑节点 (FalsificationRule)
        falsify_node_id = f"falsify_rule_{ind_id}"
        falsify_desc = extracted_info.get("falsification_logic", rule.get("counterevidence", ""))
        nodes.append({
            "id": falsify_node_id,
            "type": "FalsificationRule",
            "industry_code": ind_id,
            "verdict_logic": falsify_desc
        })
        edges.append({
            "source": ind_node_id,
            "target": falsify_node_id,
            "type": "FALSIFIED_BY"
        })

        # 附属节点: 设计书与功能代码映射节点 (DesignSpec)
        if spec_info:
            spec_node_id = f"spec_map_{ind_id}"
            nodes.append({
                "id": spec_node_id,
                "type": "DesignSpec",
                "industry_code": ind_id,
                "spec_doc": spec_info.get("spec_doc", ""),
                "engine_module": spec_info.get("engine", "")
            })
            edges.append({
                "source": ind_node_id,
                "target": spec_node_id,
                "type": "BACKED_BY_DESIGN_SPEC"
            })

    print(f"  [完成] 已注入 {len(industry_raw_nodes)} 个正式行业实体及其估值、反证与设计书契约")

    # 5. 注入产业链上下游有向边
    for sc in SUPPLY_CHAIN_EDGES:
        raw_src = sc['source']
        raw_tgt = sc['target']
        norm_src = ID_NORM_MAP.get(raw_src, raw_src)
        norm_tgt = ID_NORM_MAP.get(raw_tgt, raw_tgt)
        src_node = f"ind_{norm_src}"
        tgt_node = f"ind_{norm_tgt}"
        edges.append({
            "source": src_node,
            "target": tgt_node,
            "type": "SUPPLIES_TO",
            "mechanism": sc["mechanism"]
        })
    print(f"  [完成] 已注入 {len(SUPPLY_CHAIN_EDGES)} 条核心产业链上下游博弈有向拓扑边")

    # 6. 【重磅注入】：全系统核心主设计书 (SystemDesignSpec)、代码与测试绑定及 DAG 依赖网
    print("  [装配中] 开始装配全系统主设计书图谱、代码实现绑定与升级影响拓扑链路...")
    spec_node_ids = set()
    code_module_ids = set()
    test_file_ids = set()

    for spec in SYSTEM_DESIGN_SPECS:
        s_id = spec["spec_id"]
        spec_node_ids.add(s_id)
        nodes.append({
            "id": s_id,
            "type": "SystemDesignSpec",
            "spec_number": spec["spec_number"],
            "title": spec["title"],
            "doc_path": spec["doc_path"],
            "subsystem": spec["subsystem"],
            "core_features": spec["core_features"],
            "key_algorithms": spec["key_algorithms"],
            "code_bindings": spec.get("code_bindings", []),
            "test_bindings": spec.get("test_bindings", []),
            "upstream_specs": spec.get("upstream_specs", []),
            "status": "active"
        })

        # 边: 设计书 -> 依赖的上游设计书 (DEPENDS_ON_SPEC)
        for up_id in spec.get("upstream_specs", []):
            edges.append({
                "source": s_id,
                "target": up_id,
                "type": "DEPENDS_ON_SPEC"
            })

        # 辅助节点与边: 代码模块 (CodeModule)
        for cb in spec.get("code_bindings", []):
            m_name = cb.get("module")
            if m_name:
                code_id = f"code_{m_name.replace('.', '_')}"
                if code_id not in code_module_ids:
                    code_module_ids.add(code_id)
                    nodes.append({
                        "id": code_id,
                        "type": "CodeModule",
                        "module_name": m_name,
                        "file_path": cb.get("file", ""),
                        "description": cb.get("description", "")
                    })
                edges.append({
                    "source": s_id,
                    "target": code_id,
                    "type": "IMPLEMENTED_BY_CODE"
                })

        # 辅助节点与边: 测试套件 (TestFile)
        for tb in spec.get("test_bindings", []):
            t_file = tb.get("file", "")
            if t_file and "*" not in t_file:
                test_id = f"test_{Path(t_file).stem}"
                if test_id not in test_file_ids:
                    test_file_ids.add(test_id)
                    nodes.append({
                        "id": test_id,
                        "type": "TestFile",
                        "file_path": t_file,
                        "test_class": tb.get("test_class", ""),
                        "tier": tb.get("tier", "UT")
                    })
                edges.append({
                    "source": s_id,
                    "target": test_id,
                    "type": "VERIFIED_BY_TEST"
                })

    print(f"  [完成] 已注入 {len(SYSTEM_DESIGN_SPECS)} 篇全工程核心主设计书、{len(code_module_ids)} 个代码模块与 {len(test_file_ids)} 个测试验证套件")

    # 组合输出图谱
    graph_data = {
        "graph_metadata": {
            "name": "ShuiyuanBuySideKnowledgeAndDesignGraph",
            "version": "3.0.0",
            "effective_date": "2026-10-18",
            "authoritative_source": "SSOT_BuySide_Design_And_Knowledge_Base",
            "total_nodes": len(nodes),
            "total_edges": len(edges)
        },
        "nodes": nodes,
        "edges": edges
    }

    out_dir = ROOT_DIR / "knowledge" / "graph"
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "knowledge_graph.json"
    out_file.write_text(json.dumps(graph_data, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"[构建成功] 知识与设计图谱底账输出至: {out_file.relative_to(ROOT_DIR)}")
    print(f"   总节点数: {len(nodes)} 个 | 总关系边数: {len(edges)} 条")
    return graph_data

if __name__ == "__main__":
    build_knowledge_graph()
