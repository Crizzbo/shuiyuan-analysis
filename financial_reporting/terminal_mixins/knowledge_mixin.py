# -*- coding: utf-8 -*-
"""投研知识库索引、原文安全读取与个股上下文联动 Mixin."""
from __future__ import annotations

import json
import os
from pathlib import Path
import time
from typing import Any, Dict, List, Optional, Tuple

from ._common import _safe_read_json, _utc_now_iso

_SHARED_KNOWLEDGE_INDEX_CACHE: Dict[str, Any] = {}


def _extract_md_title_and_summary(path: Path, default_title: str) -> Tuple[str, str]:
    """从 Markdown 文档中提取首个一级标题与首段摘要（仅本地文件）."""
    if not path.is_file():
        return default_title, ""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return default_title, ""
    title = default_title
    summary_lines: List[str] = []
    for raw in lines:
        s = raw.strip()
        if not s:
            if summary_lines:
                break
            continue
        if s.startswith("# ") and title == default_title:
            title = s[2:].strip()
            continue
        if s.startswith("#") or s.startswith("---") or s.startswith(">"):
            continue
        summary_lines.append(s)
        if len(" ".join(summary_lines)) >= 140:
            break
    summary = " ".join(summary_lines)[:180]
    return title, summary


def _extract_headings(text: str) -> List[str]:
    headings: List[str] = []
    for raw in text.splitlines():
        s = raw.strip()
        if s.startswith("## "):
            headings.append(s[3:].strip())
        elif s.startswith("### ") and len(headings) < 20:
            headings.append(s[4:].strip())
    return headings[:16]


class TerminalKnowledgeMixin:
    """结构化投研知识图谱、行业框架、商业模式与指标字典服务."""

    def _resolve_existing_k_path(self, rel_hint: str) -> Optional[str]:
        """在 knowledge/ 目录边界内解析存在的相对文档路径."""
        k_root = (self.root / "knowledge").resolve()
        if not rel_hint:
            return None
        cand = Path(rel_hint)
        if cand.is_absolute() or ".." in cand.parts:
            return None
        candidates = [cand]
        # 兼容 knowledge/industries/{sector}/{id}.md 与扁平 knowledge/industries/{id}.md
        parts = cand.parts
        if len(parts) == 4 and parts[0] == "knowledge" and parts[1] == "industries":
            candidates.append(Path("knowledge") / "industries" / parts[3])
        for c in candidates:
            target = (self.root / c).resolve()
            try:
                if not target.is_relative_to(k_root):
                    continue
            except AttributeError:
                if not str(target).startswith(str(k_root)):
                    continue
            if target.is_file():
                return target.relative_to(self.root.resolve()).as_posix()
        return None

    def _build_knowledge_catalog_index(self) -> Dict[str, Any]:
        """加载并缓存全量 knowledge/ 结构化索引（零网络、秒级命中）."""
        root_str = str(self.root.resolve())
        k_dir = self.root / "knowledge"
        try:
            k_sig = k_dir.stat().st_mtime_ns if k_dir.exists() else 0
        except OSError:
            k_sig = 0
        now_m = time.monotonic()
        cached = _SHARED_KNOWLEDGE_INDEX_CACHE.get(root_str)
        if cached and cached.get("sig") == k_sig and (now_m - cached.get("ts", 0.0)) < 120.0:
            return cached["data"]

        items: List[Dict[str, Any]] = []

        # 1. 核心投研方法论总纲与框架文档
        core_docs = [
            ("philosophy", "knowledge/01-philosophy.md", "投资哲学与长期复利原则"),
            ("industry-framework", "knowledge/02-industry-framework.md", "行业分析四维研究框架"),
            ("market-psychology", "knowledge/03-market-psychology.md", "市场心理与逆向行为纪律"),
            ("research-method", "knowledge/04-research-method.md", "买方尽调与证据研究流程"),
            ("glossary", "knowledge/05-glossary.md", "金融投研核心术语与模型辞典"),
            ("examples", "knowledge/06-examples.md", "典型案例复盘与边界约束示例"),
            ("fw-common", "knowledge/framework/common.md", "共同研究规则与证据等级"),
            ("fw-cycles", "knowledge/framework/cycles.md", "产业周期与公司生命周期阶段"),
            ("fw-classification", "knowledge/framework/classification.md", "行业与业务分部归类规范"),
            ("fw-radar", "knowledge/framework/radar_causal_mechanisms.md", "突发事件物理因果传导机制"),
            ("macro-cycles", "knowledge/macro/macro_cycles.md", "宏观利率、信用周期与估值锚定"),
        ]
        for doc_id, rel_p, fallback_title in core_docs:
            actual_p = self._resolve_existing_k_path(rel_p)
            if not actual_p:
                continue
            title, summary = _extract_md_title_and_summary(self.root / actual_p, fallback_title)
            cat_key = "macro" if doc_id == "macro-cycles" else "methodology"
            cat_zh = "宏观传导框架" if cat_key == "macro" else "研究方法论总纲"
            items.append({
                "id": doc_id,
                "category": cat_key,
                "category_zh": cat_zh,
                "title": title,
                "subtitle": actual_p,
                "summary": summary or fallback_title,
                "doc_path": actual_p,
                "tags": ["方法论" if cat_key == "methodology" else "宏观周期", doc_id],
            })

        # 2. 行业图谱与研究档案 (sectors & industries)
        ind_tax = _safe_read_json(k_dir / "taxonomy" / "industries.json", {})
        nodes = ind_tax.get("nodes") or [] if isinstance(ind_tax, dict) else []
        sector_names = {
            str(n.get("id")): str(n.get("name") or n.get("id"))
            for n in nodes
            if isinstance(n, dict) and n.get("level") == "sector"
        }
        sectors_count = len(sector_names)
        industries_count = 0
        industries_by_id: Dict[str, Dict[str, Any]] = {}
        for n in nodes:
            if not isinstance(n, dict) or n.get("level") != "industry":
                continue
            industries_count += 1
            nid = str(n.get("id") or "")
            name = str(n.get("name") or nid)
            parent_zh = sector_names.get(str(n.get("parent_id") or ""), str(n.get("parent_id") or ""))
            actual_p = self._resolve_existing_k_path(str(n.get("profile_path") or f"knowledge/industries/{nid}.md"))
            title_md, summary_md = (
                _extract_md_title_and_summary(self.root / actual_p, name)
                if actual_p else (name, "")
            )
            bm_ids = list(n.get("business_model_ids") or [])
            ind_entry = {
                "id": f"ind:{nid}",
                "industry_id": nid,
                "category": "industry",
                "category_zh": "行业研究档案",
                "title": name,
                "subtitle": f"{parent_zh} · {nid}",
                "summary": summary_md or f"所属赛道: {parent_zh}；口径状态: {n.get('calibration_status', 'qualitative_adaptation_only')}",
                "doc_path": actual_p,
                "tags": [parent_zh, *bm_ids, str(n.get("calibration_status") or "")],
                "metadata": {
                    "sector_id": n.get("parent_id"),
                    "sector_name_zh": parent_zh,
                    "business_model_ids": bm_ids,
                    "calibration_status": n.get("calibration_status"),
                    "md_title": title_md,
                },
            }
            items.append(ind_entry)
            industries_by_id[nid] = ind_entry

        # 3. 16 大商业模式档案
        bm_tax = _safe_read_json(k_dir / "taxonomy" / "business_models.json", {})
        models = bm_tax.get("models") or [] if isinstance(bm_tax, dict) else []
        bm_by_id: Dict[str, Dict[str, Any]] = {}
        for bm in models:
            if not isinstance(bm, dict):
                continue
            bid = str(bm.get("id") or "")
            bname = str(bm.get("name") or bid)
            actual_p = self._resolve_existing_k_path(str(bm.get("profile_path") or f"knowledge/business_models/{bid}.md"))
            _, summary_md = (
                _extract_md_title_and_summary(self.root / actual_p, bname)
                if actual_p else (bname, "")
            )
            metric_ids = list(bm.get("metric_ids") or [])
            bm_entry = {
                "id": f"bm:{bid}",
                "bm_id": bid,
                "category": "business_model",
                "category_zh": "商业模式库",
                "title": bname,
                "subtitle": f"关键驱动指标: {', '.join(metric_ids[:4]) or bid}",
                "summary": summary_md or f"核心监控指标: {', '.join(metric_ids)}",
                "doc_path": actual_p,
                "tags": [bid, *metric_ids],
                "metadata": {"metric_ids": metric_ids, "status": bm.get("status")},
            }
            items.append(bm_entry)
            bm_by_id[bid] = bm_entry

        # 4. 146 项指标字典 (metrics/catalog.json)
        metrics_cat = _safe_read_json(k_dir / "metrics" / "catalog.json", {})
        raw_metrics = metrics_cat.get("metrics") or [] if isinstance(metrics_cat, dict) else []
        metrics_by_id: Dict[str, Dict[str, Any]] = {}
        for met in raw_metrics:
            if not isinstance(met, dict):
                continue
            mid = str(met.get("id") or "")
            mname = str(met.get("name") or mid)
            definition = str(met.get("definition") or "")
            comp_notes = str(met.get("comparability_notes") or "")
            cadence = str(met.get("cadence") or "quarterly")
            unit = str(met.get("unit") or "ratio")
            app_str = str(met.get("applicability") or "")
            met_entry = {
                "id": f"metric:{mid}",
                "metric_id": mid,
                "category": "metric",
                "category_zh": "核心指标辞典",
                "title": f"{mname} ({mid})",
                "subtitle": f"计算口径: {definition} · 单位: {unit} · 频率: {cadence}",
                "summary": f"{definition}{f'｜可比性约束: {comp_notes}' if comp_notes else ''}",
                "doc_path": "knowledge/metrics/catalog.json",
                "tags": [mid, cadence, unit, app_str],
                "metadata": {
                    "metric_id": mid,
                    "name": mname,
                    "definition": definition,
                    "unit": unit,
                    "cadence": cadence,
                    "comparability_notes": comp_notes,
                    "source_candidates": met.get("source_candidates"),
                    "applicability": app_str,
                },
            }
            items.append(met_entry)
            metrics_by_id[mid] = met_entry

        # 5. 公司深度证据档案索引 (knowledge/companies/companies.json)
        comp_idx = _safe_read_json(k_dir / "companies" / "companies.json", {})
        comp_list = comp_idx.get("companies") or [] if isinstance(comp_idx, dict) else []
        companies_by_ticker: Dict[str, Dict[str, Any]] = {}
        for comp in comp_list:
            if not isinstance(comp, dict):
                continue
            cid = str(comp.get("company_id") or "")
            raw_tk = str(comp.get("ticker") or "")
            clean_tk = raw_tk.split(":")[-1].strip().upper()
            actual_p = self._resolve_existing_k_path(str(comp.get("profile_path") or f"knowledge/companies/{cid}.md"))
            ev_p = self._resolve_existing_k_path(str(comp.get("evidence_path") or ""))
            title_md, summary_md = (
                _extract_md_title_and_summary(self.root / actual_p, cid)
                if actual_p else (cid, "")
            )
            entry = {
                "id": f"company:{cid}",
                "company_id": cid,
                "ticker": clean_tk,
                "market": comp.get("market", "US"),
                "category": "company_dossier",
                "category_zh": "企业证据档案",
                "title": f"{clean_tk} · {title_md}",
                "subtitle": f"{raw_tk} · 证据状态: {comp.get('research_status', 'evidence_partial')}",
                "summary": summary_md or f"归档研究路径: {actual_p or cid}",
                "doc_path": actual_p or ev_p,
                "tags": [clean_tk, str(comp.get("market") or ""), str(comp.get("research_status") or "")],
                "metadata": {
                    "company_id": cid,
                    "raw_ticker": raw_tk,
                    "research_status": comp.get("research_status"),
                    "evidence_path": ev_p,
                },
            }
            items.append(entry)
            if clean_tk:
                companies_by_ticker[clean_tk] = entry

        # 6. 宏观-微观因果传导矩阵与知识图谱统计
        trans_data = _safe_read_json(k_dir / "macro" / "transmission_matrix.json", {})
        transmissions = trans_data.get("transmissions") or [] if isinstance(trans_data, dict) else []
        kg_data = _safe_read_json(k_dir / "graph" / "knowledge_graph.json", {})
        kg_nodes_cnt = len(kg_data.get("nodes") or []) if isinstance(kg_data, dict) else 0
        kg_edges_cnt = len(kg_data.get("edges") or []) if isinstance(kg_data, dict) else 0

        data = {
            "summary": {
                "total_items": len(items),
                "methodology_count": sum(1 for x in items if x["category"] == "methodology"),
                "sectors_count": sectors_count,
                "industries_count": industries_count,
                "business_models_count": len(models),
                "metrics_count": len(raw_metrics),
                "company_dossiers_count": len(comp_list),
                "macro_transmissions_count": len(transmissions),
                "graph_nodes": kg_nodes_cnt,
                "graph_edges": kg_edges_cnt,
            },
            "items": items,
            "industries_by_id": industries_by_id,
            "bm_by_id": bm_by_id,
            "metrics_by_id": metrics_by_id,
            "companies_by_ticker": companies_by_ticker,
            "macro_transmissions": transmissions,
        }
        _SHARED_KNOWLEDGE_INDEX_CACHE[root_str] = {"sig": k_sig, "ts": now_m, "data": data}
        return data

    def get_knowledge_catalog(
        self, *, q: str = "", category: str = "ALL", limit: int = 80
    ) -> Dict[str, Any]:
        """检索并分页返回结构化投研知识库条目（方法论、行业图谱、商业模式、指标字典、企业档案）."""
        idx = self._build_knowledge_catalog_index()
        all_items: List[Dict[str, Any]] = idx["items"]
        cat_filter = (category or "ALL").strip().lower()
        kw = (q or "").strip().lower()

        filtered = all_items
        if cat_filter not in ("all", ""):
            filtered = [x for x in filtered if x["category"] == cat_filter]
        if kw:
            filtered = [
                x for x in filtered
                if kw in str(x.get("title") or "").lower()
                or kw in str(x.get("subtitle") or "").lower()
                or kw in str(x.get("summary") or "").lower()
                or any(kw in str(t).lower() for t in (x.get("tags") or []))
            ]

        cap = max(1, min(300, int(limit or 80)))
        cat_counts: Dict[str, int] = {}
        for it in all_items:
            c = it["category"]
            cat_counts[c] = cat_counts.get(c, 0) + 1

        categories_meta = [
            {"key": "ALL", "label": "全部知识条目", "count": len(all_items)},
            {"key": "methodology", "label": "研究方法论总纲", "count": cat_counts.get("methodology", 0)},
            {"key": "industry", "label": "行业图谱档案", "count": cat_counts.get("industry", 0)},
            {"key": "business_model", "label": "商业模式库", "count": cat_counts.get("business_model", 0)},
            {"key": "metric", "label": "指标公式字典", "count": cat_counts.get("metric", 0)},
            {"key": "company_dossier", "label": "公司证据档案", "count": cat_counts.get("company_dossier", 0)},
            {"key": "macro", "label": "宏观传导框架", "count": cat_counts.get("macro", 0)},
        ]

        return self._envelope(
            {
                "summary": idx["summary"],
                "categories": categories_meta,
                "total_matched": len(filtered),
                "items": filtered[:cap],
                "macro_transmissions": idx["macro_transmissions"],
            },
            as_of=_utc_now_iso(),
            source="knowledge/taxonomy + metrics/catalog + framework + knowledge_graph",
            status="FRESH",
        )

    def get_knowledge_document(self, doc_path: str) -> Tuple[int, Dict[str, Any]]:
        """安全读取 knowledge/ 目录内的单个知识档案或指标详情（防路径穿越）."""
        raw_p = str(doc_path or "").strip()
        if not raw_p:
            return self.error_envelope("MISSING_DOC_PATH", "请提供知识文档路径 (?path=...)", status_code=400)

        idx = self._build_knowledge_catalog_index()
        # 支持传入 item id（如 ind:semiconductors / bm:subscription / philosophy）或相对路径
        matched_item = next(
            (x for x in idx["items"] if x["id"] == raw_p or x.get("doc_path") == raw_p),
            None,
        )
        rel_resolved = self._resolve_existing_k_path(
            matched_item["doc_path"] if (matched_item and matched_item.get("doc_path")) else raw_p
        )
        if not rel_resolved:
            return self.error_envelope(
                "KNOWLEDGE_DOC_NOT_FOUND",
                f"未找到合法的项目内知识文档: {raw_p}",
                status_code=404,
            )

        target = self.root / rel_resolved
        suffix = target.suffix.lower()
        if suffix not in (".md", ".json", ".txt"):
            return self.error_envelope("UNSUPPORTED_DOC_TYPE", "仅支持读取 .md / .json / .txt 知识文档", status_code=400)

        content_raw = target.read_text(encoding="utf-8", errors="replace")
        # 防超大单一 JSON (例如 knowledge/metrics/catalog.json 含 146 项) 超载渲染，返回结构化摘要
        truncated = False
        if len(content_raw) > 48000:
            content_raw = content_raw[:48000] + "\n\n...（完整内容已按 48KB 视窗截断展示）"
            truncated = True

        title = matched_item["title"] if matched_item else target.stem
        headings = _extract_headings(content_raw) if suffix == ".md" else []
        related_metrics: List[Dict[str, Any]] = []
        if matched_item and matched_item.get("category") == "business_model":
            for mid in (matched_item.get("metadata") or {}).get("metric_ids", []):
                if mid in idx["metrics_by_id"]:
                    related_metrics.append(idx["metrics_by_id"][mid])
        elif matched_item and matched_item.get("category") == "industry":
            for bid in (matched_item.get("metadata") or {}).get("business_model_ids", []):
                bm_obj = idx["bm_by_id"].get(bid)
                if bm_obj:
                    for mid in (bm_obj.get("metadata") or {}).get("metric_ids", []):
                        if mid in idx["metrics_by_id"] and idx["metrics_by_id"][mid] not in related_metrics:
                            related_metrics.append(idx["metrics_by_id"][mid])

        return 200, self._envelope(
            {
                "doc_path": rel_resolved,
                "title": title,
                "category": matched_item["category"] if matched_item else "knowledge",
                "category_zh": matched_item["category_zh"] if matched_item else "知识档案",
                "format": suffix.lstrip("."),
                "headings": headings,
                "content": content_raw,
                "truncated": truncated,
                "metadata": (matched_item or {}).get("metadata") or {},
                "related_metrics": related_metrics[:10],
            },
            as_of=_utc_now_iso(),
            source=rel_resolved,
            status="FRESH",
        )

    def get_company_knowledge_context(
        self,
        ticker: str,
        industry_id: str = "",
        industry_name_zh: str = "",
        sector_name_zh: str = "",
        company_name: str = "",
    ) -> Dict[str, Any]:
        """为个股计算分析页装配关联行业档案、商业模式、核心指标定义与公司证据引用."""
        idx = self._build_knowledge_catalog_index()
        clean_tk = (ticker or "").strip().upper()
        ind_by_id = idx["industries_by_id"]
        bm_by_id = idx["bm_by_id"]
        met_by_id = idx["metrics_by_id"]

        matched_ind = ind_by_id.get(str(industry_id or "").strip().lower())
        if not matched_ind and industry_name_zh:
            for obj in ind_by_id.values():
                if obj["title"] in industry_name_zh or industry_name_zh in obj["title"]:
                    matched_ind = obj
                    break
        if not matched_ind:
            ticker_ind_hints = {
                "8035": "semi_equipment",
                "6857": "semi_equipment",
                "7735": "semi_equipment",
                "6920": "semi_equipment",
                "ASML": "semi_equipment",
                "AMAT": "semi_equipment",
                "LRCX": "semi_equipment",
                "KLAC": "semi_equipment",
                "NVDA": "semiconductors",
                "AMD": "semiconductors",
                "TSM": "semiconductors",
                "AVGO": "semiconductors",
                "6758": "media_entertainment",
                "7974": "media_entertainment",
                "7203": "autos",
                "7267": "autos",
                "6861": "capital_goods",
                "6501": "capital_goods",
                "4063": "chemicals",
                "8306": "banks",
                "8316": "banks",
                "9984": "digital_platforms",
            }
            hint_id = ticker_ind_hints.get(clean_tk)
            if hint_id:
                matched_ind = ind_by_id.get(hint_id)
        if not matched_ind:
            ind_kw_map = (
                ("半导体设备", "semi_equipment"),
                ("半导", "semiconductors"),
                ("芯片", "semiconductors"),
                ("软件", "software"),
                ("云", "software"),
                ("互联网", "digital_platforms"),
                ("硬件", "hardware"),
                ("消费电子", "hardware"),
                ("汽车", "autos"),
                ("银行", "banks"),
                ("保险", "insurance"),
                ("支付", "payments"),
                ("生物", "biotech"),
                ("制药", "pharma"),
                ("医药", "pharma"),
                ("医疗", "medical_devices"),
                ("油气", "oil_gas"),
                ("能源", "oil_gas"),
                ("采矿", "mining"),
                ("金属", "mining"),
                ("化工", "chemicals"),
                ("航空", "aerospace_defense"),
                ("国防", "aerospace_defense"),
                ("零售", "retail"),
                ("食品", "food_beverage"),
                ("工业", "capital_goods"),
            )
            probe_text = f"{industry_name_zh} {industry_id} {sector_name_zh} {company_name}"
            for kw, target_id in ind_kw_map:
                if kw in probe_text:
                    matched_ind = ind_by_id.get(target_id)
                    if matched_ind:
                        break

        linked_bms: List[Dict[str, Any]] = []
        linked_metrics: List[Dict[str, Any]] = []
        seen_mids: set[str] = set()
        if matched_ind:
            for bid in (matched_ind.get("metadata") or {}).get("business_model_ids", []):
                bm = bm_by_id.get(bid)
                if bm:
                    linked_bms.append({
                        "id": bm["id"],
                        "bm_id": bid,
                        "name": bm["title"],
                        "doc_path": bm.get("doc_path"),
                        "summary": bm.get("summary"),
                    })
                    for mid in (bm.get("metadata") or {}).get("metric_ids", []):
                        m = met_by_id.get(mid)
                        if m and mid not in seen_mids:
                            seen_mids.add(mid)
                            linked_metrics.append(m["metadata"])

        # 补充共享核心买方指标（ROE / FCF / 营业利润率 / 净债务 / DIO / 资本开支强度），确保个股分析始终有指标释义可点阅
        for fallback_mid in ("roe", "fcf", "operating_margin", "net_debt", "inventory_days", "capex_intensity"):
            if len(linked_metrics) >= 6:
                break
            m = met_by_id.get(fallback_mid)
            if m and fallback_mid not in seen_mids:
                seen_mids.add(fallback_mid)
                linked_metrics.append(m["metadata"])

        # 匹配受影响宏观传导路径
        ind_key = matched_ind.get("industry_id") if matched_ind else ""
        trans_hits = [
            {
                "macro_indicator_id": t.get("macro_indicator_id"),
                "channel_zh": t.get("transmission_channel_zh"),
                "direction": t.get("sensitivity_direction"),
                "step_gate": t.get("step_gate"),
            }
            for t in idx["macro_transmissions"]
            if not ind_key or ind_key in (t.get("affected_industries") or [])
        ][:4]

        comp_dossier = idx["companies_by_ticker"].get(clean_tk)
        return {
            "industry_doc": {
                "id": matched_ind["id"],
                "industry_id": matched_ind["industry_id"],
                "title": matched_ind["title"],
                "sector_name_zh": (matched_ind.get("metadata") or {}).get("sector_name_zh"),
                "doc_path": matched_ind.get("doc_path"),
                "calibration_status": (matched_ind.get("metadata") or {}).get("calibration_status"),
            } if matched_ind else None,
            "business_models": linked_bms,
            "key_metrics": linked_metrics[:6],
            "macro_transmissions": trans_hits,
            "company_dossier": {
                "company_id": comp_dossier.get("company_id"),
                "title": comp_dossier.get("title"),
                "doc_path": comp_dossier.get("doc_path"),
                "research_status": (comp_dossier.get("metadata") or {}).get("research_status"),
                "evidence_path": (comp_dossier.get("metadata") or {}).get("evidence_path"),
            } if comp_dossier else None,
        }
