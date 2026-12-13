# -*- coding: utf-8 -*-
"""投研知识库：业务目录、单条阅读内容、个股页关联知识。

对外的业务字段（标题、所属、摘要、要点、正文、关联条目）只用业务说法；编号、状态码、
存放位置、内部版本等技术信息另起一组（technical_info / technical_sections），两者不混。
代号与文档的转换规则见 financial_reporting/knowledge_presentation.py 和
config/knowledge_display_rules.json。条目的 id 只用来接线（选中、取内容、跳转），页面不显示。
"""
from __future__ import annotations

from collections import Counter
from pathlib import Path
import time
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from .. import knowledge_presentation as kp
from ._common import _safe_read_json, _utc_now_iso

_SHARED_KNOWLEDGE_INDEX_CACHE: Dict[str, Any] = {}
_SOURCE = "knowledge/"
_METRIC_CATALOG = "knowledge/metrics/catalog.json"


def _records(document: Any, key: str) -> List[Dict[str, Any]]:
    """从知识库 JSON 里取出一组记录（文件缺失时得到空表）。"""
    rows = document.get(key) if isinstance(document, dict) else None
    return [row for row in rows or [] if isinstance(row, dict)]


def _name(names: Mapping[str, str], code: Any) -> str:
    """编号对应的名称；名录里查不到就报错，不拿编号顶替。"""
    if code not in names:
        raise kp.UnlabelledCode(f"知识库里的编号 {code!r} 在名录里查不到名称")
    return names[code]


def _entry(item_id: str, category: str, title: str, *, subtitle: str = "", summary: str = "",
           doc_path: Optional[str] = None, search: Iterable[Any] = (),
           technical: Sequence[Tuple[str, Any]] = (), **private: Any) -> Dict[str, Any]:
    """一个知识条目。下划线开头的键只在后端用（检索词、技术信息、关联关系），不下发。"""
    return {
        "id": item_id,
        "category": category,
        "category_zh": kp.category_label(category),
        "title": title,
        "subtitle": subtitle,
        "summary": summary,
        "_doc_path": doc_path,
        "_search": " ".join(str(x) for x in (title, subtitle, summary, item_id, *search) if x).lower(),
        "_technical": list(technical),
        **{f"_{key}": value for key, value in private.items()},
    }


def _public(entry: Mapping[str, Any]) -> Dict[str, Any]:
    return {key: value for key, value in entry.items() if not key.startswith("_")}


def _rows(pairs: Iterable[Tuple[str, Any]]) -> List[Dict[str, Any]]:
    """（名称, 内容）列表 → 页面逐行显示的结构；没有内容的行不出现。"""
    return [{"label": name, "value": str(value)} for name, value in pairs if value not in (None, "", [])]


def _refs(group: str, entries: Iterable[Optional[Mapping[str, Any]]]) -> Optional[Dict[str, Any]]:
    """一组关联条目（可点开）；一个都没有时不出现。"""
    items = [{"id": e["id"], "label": e["title"]} for e in entries if e]
    return {"group": group, "items": items} if items else None


class TerminalKnowledgeMixin:
    """知识库目录、阅读内容与个股关联知识。"""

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
            if target.is_relative_to(k_root) and target.is_file():
                return target.relative_to(self.root.resolve()).as_posix()
        return None

    def _read_knowledge_document(self, doc_path: Optional[str]) -> kp.DocumentView:
        """读一份知识文档并拆成业务正文与技术信息；条目没有文档时得到空正文。"""
        if not doc_path:
            return kp.DocumentView(title="", body="")
        return kp.split_document((self.root / doc_path).read_text(encoding="utf-8", errors="replace"))

    def _build_knowledge_catalog_index(self) -> Dict[str, Any]:
        """加载并缓存知识库目录（只读本地文件；两分钟内重复访问直接用缓存）。"""
        root_str = str(self.root.resolve())
        k_dir = self.root / "knowledge"
        k_sig = k_dir.stat().st_mtime_ns if k_dir.exists() else 0
        now_m = time.monotonic()
        cached = _SHARED_KNOWLEDGE_INDEX_CACHE.get(root_str)
        if cached and cached["sig"] == k_sig and (now_m - cached["ts"]) < 120.0:
            return cached["data"]

        rules = kp.load_display_rules()
        nodes = _records(_safe_read_json(k_dir / "taxonomy" / "industries.json", {}), "nodes")
        models = _records(_safe_read_json(k_dir / "taxonomy" / "business_models.json", {}), "models")
        metrics = _records(_safe_read_json(k_dir / "metrics" / "catalog.json", {}), "metrics")
        indicators = _records(_safe_read_json(k_dir / "macro" / "catalog.json", {}), "indicators")
        transmissions = _records(_safe_read_json(k_dir / "macro" / "transmission_matrix.json", {}), "transmissions")
        companies = _records(_safe_read_json(k_dir / "companies" / "companies.json", {}), "companies")
        industries = [n for n in nodes if n.get("level") == "industry"]

        # 编号 → 名称：行业与板块、商业模式、指标、宏观指标、估值参数、消息核实状态
        names: Dict[str, str] = {str(row["id"]): str(row["name"]) for row in (*nodes, *models, *metrics)}
        names.update({str(row["id"]): str(row["name_zh"]) for row in indicators})
        names.update(rules["labels"]["valuation_input"])
        news_rules = _safe_read_json(self.root / "config" / "news_sources.json", {})
        verification = news_rules.get("verification_labels") if isinstance(news_rules, dict) else None
        names.update({code: str(spec["label"]) for code, spec in (verification or {}).items()})

        entries: List[Dict[str, Any]] = [
            *self._document_entries(rules["documents"], names),
            *(self._industry_entry(node, names) for node in industries),
            *(self._business_model_entry(model, names) for model in models),
            *(self._metric_entry(metric, names) for metric in metrics),
            *(self._company_entry(company, names) for company in companies),
        ]
        counts = Counter(entry["category"] for entry in entries)
        data = {
            "summary": {
                "total_items": len(entries),
                "methodology_count": counts["methodology"],
                "sectors_count": sum(1 for n in nodes if n.get("level") == "sector"),
                "industries_count": len(industries),
                "business_models_count": len(models),
                "metrics_count": len(metrics),
                "company_dossiers_count": len(companies),
                "macro_transmissions_count": len(transmissions),
            },
            "entries": entries,
            "by_id": {entry["id"]: entry for entry in entries},
            "names": names,
            "item_by_path": {entry["_doc_path"]: entry["id"] for entry in entries if entry["_doc_path"]},
            "macro_links": [self._macro_link(t, names) for t in transmissions],
            "companies_by_ticker": {e["_ticker"]: e for e in entries if e.get("_ticker")},
        }
        _SHARED_KNOWLEDGE_INDEX_CACHE[root_str] = {"sig": k_sig, "ts": now_m, "data": data}
        return data

    # ── 各类条目 ──────────────────────────────────────────────────────────

    def _document_entries(self, documents: Sequence[Mapping[str, Any]], names: Mapping[str, str]) -> List[Dict[str, Any]]:
        """研究方法、宏观框架、数据规范：资料清单在规则文件里，新增资料只加一行。"""
        entries = []
        for doc in documents:
            path = self._resolve_existing_k_path(doc["path"])
            if not path:
                continue
            view = self._read_knowledge_document(path)
            entries.append(_entry(
                doc["id"], doc["category"], view.title or doc["fallback_title"],
                summary=kp.first_paragraph(kp.business_text(view.body, names)),
                doc_path=path, search=(path,),
            ))
        return entries

    def _industry_entry(self, node: Mapping[str, Any], names: Mapping[str, str]) -> Dict[str, Any]:
        code = str(node["id"])
        sector_code = str(node.get("parent_id") or "")
        sector = names.get(sector_code, "")
        path = self._resolve_existing_k_path(str(node.get("profile_path") or f"knowledge/industries/{code}.md"))
        profile = _safe_read_json(self.root / "data" / "industry_knowledge" / f"{code}.json", {})
        described = str((profile.get("meta") or {}).get("description_zh") or "") if isinstance(profile, dict) else ""
        model_codes = [str(x) for x in node.get("business_model_ids") or []]
        return _entry(
            f"ind:{code}", "industry", str(node["name"]),
            subtitle=sector,
            summary=described or kp.first_paragraph(kp.business_text(self._read_knowledge_document(path).body, names)),
            doc_path=path,
            search=(code, sector_code, *model_codes, *(node.get("aliases") or [])),
            technical=(("行业编号", code), ("板块编号", sector_code), ("商业模式编号", "、".join(model_codes)),
                       ("校准状态码", node.get("calibration_status"))),
            code=code, sector=sector, model_codes=model_codes, calibration=node.get("calibration_status"),
        )

    def _business_model_entry(self, model: Mapping[str, Any], names: Mapping[str, str]) -> Dict[str, Any]:
        code = str(model["id"])
        path = self._resolve_existing_k_path(str(model.get("profile_path") or f"knowledge/business_models/{code}.md"))
        metric_codes = [str(x) for x in model.get("metric_ids") or []]
        watch = "、".join(_name(names, m) for m in metric_codes[:4])
        return _entry(
            f"bm:{code}", "business_model", str(model["name"]),
            subtitle=f"重点看：{watch}" if watch else "",
            summary=kp.first_paragraph(kp.business_text(self._read_knowledge_document(path).body, names)),
            doc_path=path,
            search=(code, *metric_codes),
            technical=(("商业模式编号", code), ("指标编号", "、".join(metric_codes)), ("登记状态码", model.get("status"))),
            code=code, metric_codes=metric_codes,
        )

    def _metric_entry(self, metric: Mapping[str, Any], names: Mapping[str, str]) -> Dict[str, Any]:
        code = str(metric["id"])
        scope_code = str(metric.get("applicability") or "")
        # 行业专属指标的适用范围登记的是行业编号；通用指标登记的是一句中文
        own_industry = scope_code if metric.get("industry_specific") and scope_code in names else ""
        scope = f"{names[own_industry]}（行业专属）" if own_industry else kp.name_codes(scope_code, names)
        definition = kp.name_codes(str(metric.get("definition") or ""), names)
        notes = kp.name_codes(str(metric.get("comparability_notes") or ""), names)
        sources = metric.get("source_candidates") or ""
        sources = "、".join(sources) if isinstance(sources, list) else str(sources)
        facts: List[Dict[str, Any]] = _rows((
            ("怎么算", definition),
            ("适用范围", scope),
            ("计量方式", kp.label("unit", metric["unit"])),
            ("更新频率", kp.label("cadence", metric["cadence"])),
            ("比较时要注意", notes),
            ("数据从哪来", kp.name_codes(sources, names)),
        ))
        if definition:
            facts[0]["emphasis"] = True      # 页面把“怎么算”放大显示
        return _entry(
            f"metric:{code}", "metric", str(metric["name"]),
            subtitle=f"适用于：{scope}" if scope else "",
            summary=f"怎么算：{definition}" if definition else "",
            search=(code, scope_code, metric["unit"], metric["cadence"]),
            technical=(("指标编号", code), ("存放位置", _METRIC_CATALOG), ("单位代号", metric["unit"]),
                       ("频率代号", metric["cadence"]), ("登记状态码", metric["validation_status"]),
                       ("适用范围代号", own_industry)),
            code=code, own_industry=own_industry, definition=definition, notes=notes,
            status=kp.label("metric_status", metric["validation_status"]), facts=facts,
        )

    def _company_entry(self, company: Mapping[str, Any], names: Mapping[str, str]) -> Dict[str, Any]:
        code = str(company["company_id"])
        raw_ticker = str(company.get("ticker") or "")
        ticker = raw_ticker.split(":")[-1].strip().upper()
        path = (self._resolve_existing_k_path(str(company.get("profile_path") or f"knowledge/companies/{code}.md"))
                or self._resolve_existing_k_path(str(company.get("evidence_path") or "")))
        view = self._read_knowledge_document(path if path and path.endswith(".md") else None)
        return _entry(
            f"company:{code}", "company_dossier", " · ".join(x for x in (ticker, view.title) if x) or code,
            subtitle=kp.label("research_status", company["research_status"]),
            summary=kp.first_paragraph(kp.business_text(view.body, names)),
            doc_path=path if path and path.endswith(".md") else None,
            search=(code, raw_ticker, company.get("market")),
            technical=(("公司编号", code), ("登记代码", raw_ticker), ("证据状态码", company["research_status"]),
                       ("证据存放位置", company.get("evidence_path"))),
            ticker=ticker,
        )

    def _macro_link(self, transmission: Mapping[str, Any], names: Mapping[str, str]) -> Dict[str, Any]:
        """一条宏观传导关系的业务说法：哪个宏观指标，影响什么，往哪个方向，研究时在哪一步用。"""
        kind = transmission["target_type"]
        target = transmission["target_id"]
        return {
            "indicator": _name(names, transmission["macro_indicator_id"]),
            "affects": kp.label("valuation_input", target) if kind == "valuation_parameter" else _name(names, target),
            "affects_kind": kp.label("impact_target_kind", kind),
            "direction": kp.label("impact_direction", transmission["sensitivity_direction"]),
            "used_in": kp.label("research_step", transmission["step_gate"]),
            "explanation": kp.name_codes(str(transmission["transmission_channel_zh"]), names),
            "industries": [{"id": f"ind:{code}", "label": _name(names, code)}
                           for code in transmission.get("affected_industries") or []],
        }

    # ── 对外接口 ──────────────────────────────────────────────────────────

    def get_knowledge_catalog(
        self, *, q: str = "", category: str = "ALL", limit: int = 80
    ) -> Dict[str, Any]:
        """知识库目录：按分类和关键词筛选。关键词既能搜业务说法，也能搜编号。

        “全部”只含业务资料；技术资料分类（规则文件里标了 technical）要点开该分类才出现。
        """
        idx = self._build_knowledge_catalog_index()
        rules = kp.load_display_rules()
        entries: List[Dict[str, Any]] = idx["entries"]
        technical = {c["key"] for c in rules["categories"] if c.get("technical")}
        wanted = (category or "ALL").strip().lower()
        keyword = (q or "").strip().lower()
        in_scope = (lambda e: e["category"] not in technical) if wanted in ("all", "") else (lambda e: e["category"] == wanted)
        matched = [e for e in entries if in_scope(e) and (not keyword or keyword in e["_search"])]
        counts = Counter(e["category"] for e in entries)
        categories = [
            {"key": "ALL", "label": rules["all_label"], "count": sum(n for k, n in counts.items() if k not in technical)},
            *({"key": c["key"], "label": c["label"], "count": counts[c["key"]], "technical": bool(c.get("technical"))}
              for c in rules["categories"] if counts[c["key"]]),
        ]
        return self._envelope(
            {
                "summary": idx["summary"],
                "categories": categories,
                "total_matched": len(matched),
                "items": [_public(e) for e in matched[: max(1, min(300, int(limit or 80)))]],
            },
            as_of=_utc_now_iso(),
            source=_SOURCE,
            status="FRESH",
        )

    def get_knowledge_document(self, item_id: str) -> Tuple[int, Dict[str, Any]]:
        """一个知识条目的阅读内容。只接受目录里的条目，不按文件路径读任意文件。"""
        wanted = str(item_id or "").strip()
        if not wanted:
            return self.error_envelope("MISSING_KNOWLEDGE_ITEM", "请指明要看的知识条目", status_code=400)
        idx = self._build_knowledge_catalog_index()
        entry = idx["by_id"].get(wanted)
        if not entry:
            return self.error_envelope("KNOWLEDGE_ITEM_NOT_FOUND", "知识库里没有这个条目", status_code=404)

        view = self._read_knowledge_document(entry["_doc_path"])
        body = kp.business_text(view.body, idx["names"], entry["_doc_path"] or "", idx["item_by_path"])
        is_metric = entry["category"] == "metric"
        if is_metric:
            status, facts = entry["_status"], entry["_facts"]
        else:
            # 资料状态只说一句：行业档案登记了更具体的校准状态就用它，其余文档用文档自身的整理状态
            calibration = entry.get("_calibration")
            status = kp.label("calibration", calibration) if calibration else (
                kp.label("document_status", view.status_code) if view.status_code else ""
            )
            facts = _rows((("所属板块", entry.get("_sector")), ("资料日期", view.effective_date)))
        return 200, self._envelope(
            {
                **_public(entry),
                "kind": "metric" if is_metric else "document",
                "status": status,
                "facts": facts,
                "headings": kp.section_headings(body),
                "content": body,
                "related": self._related_groups(entry, idx),
                "macro_links": self._macro_links_for(entry, idx),
                "technical_info": _rows((
                    ("条目编号", entry["id"]),
                    *entry["_technical"],
                    ("存放位置", entry["_doc_path"]),
                    ("内部版本", view.version),
                    ("状态码", view.status_code),
                    *(("系统说明", note) for note in view.system_notes),
                )),
                "technical_sections": [{"title": t, "content": c} for t, c in view.technical_sections],
            },
            as_of=_utc_now_iso(),
            source=_SOURCE,
            status="FRESH",
        )

    def _related_groups(self, entry: Mapping[str, Any], idx: Mapping[str, Any]) -> List[Dict[str, Any]]:
        """与这个条目相关、可以点开的其他条目。"""
        by_id, entries = idx["by_id"], idx["entries"]
        code = entry.get("_code")

        def metrics_of(model_codes: Iterable[str]) -> List[Optional[Dict[str, Any]]]:
            """若干商业模式关注的指标（去重、保持登记顺序）。"""
            watched = (m for b in model_codes for m in (by_id.get(f"bm:{b}") or {}).get("_metric_codes", []))
            return [by_id.get(f"metric:{m}") for m in dict.fromkeys(watched)]

        if entry["category"] == "industry":
            groups = [
                _refs("对应的商业模式", (by_id.get(f"bm:{b}") for b in entry["_model_codes"])),
                _refs("行业专属指标", (e for e in entries if e.get("_own_industry") == code)),
                _refs("通用指标", metrics_of(entry["_model_codes"])),
            ]
        elif entry["category"] == "business_model":
            groups = [
                _refs("重点指标", metrics_of([code])),
                _refs("采用这种模式的行业", (e for e in entries if code in e.get("_model_codes", []))),
            ]
        elif entry["category"] == "metric":
            groups = [
                _refs("所属行业", [by_id.get(f"ind:{entry['_own_industry']}")] if entry["_own_industry"] else []),
                _refs("关注这项指标的商业模式", (e for e in entries if code in e.get("_metric_codes", []))),
            ]
        else:
            groups = []
        return [g for g in groups if g]

    @staticmethod
    def _macro_links_for(entry: Mapping[str, Any], idx: Mapping[str, Any]) -> List[Dict[str, Any]]:
        """宏观分类下给出全部传导关系；行业档案下只给影响这个行业的那几条。"""
        if entry["category"] == "macro":
            return idx["macro_links"]
        if entry["category"] == "industry":
            return [link for link in idx["macro_links"] if any(i["id"] == entry["id"] for i in link["industries"])]
        return []

    def get_company_knowledge_context(
        self,
        ticker: str,
        industry_id: str = "",
        industry_name_zh: str = "",
        sector_name_zh: str = "",
        company_name: str = "",
    ) -> Dict[str, Any]:
        """个股页的关联知识：所属行业档案、商业模式、几项关键指标、相关宏观传导、公司档案。"""
        idx = self._build_knowledge_catalog_index()
        by_id = idx["by_id"]
        clean_tk = (ticker or "").strip().upper()
        ind_by_id = {e["_code"]: e for e in idx["entries"] if e["category"] == "industry"}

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

        models = [by_id[f"bm:{b}"] for b in (matched_ind or {}).get("_model_codes", []) if f"bm:{b}" in by_id]
        # 先取所属商业模式关注的指标，不足时用规则文件里登记的通用指标补齐，保证个股页总有指标释义可看
        metric_codes = list(dict.fromkeys(
            [m for bm in models for m in bm["_metric_codes"]] + kp.load_display_rules()["company_default_metrics"]
        ))
        key_metrics = [by_id[f"metric:{m}"] for m in metric_codes if f"metric:{m}" in by_id][:6]
        dossier = idx["companies_by_ticker"].get(clean_tk)
        return {
            "industry_doc": {
                "id": matched_ind["id"],
                "title": matched_ind["title"],
                "sector_name_zh": matched_ind["_sector"],
            } if matched_ind else None,
            "business_models": [{"id": bm["id"], "name": bm["title"], "summary": bm["summary"]} for bm in models],
            "key_metrics": [
                {"id": m["id"], "name": m["title"], "definition": m["_definition"], "comparability_notes": m["_notes"]}
                for m in key_metrics
            ],
            "macro_links": self._macro_links_for(matched_ind, idx)[:4] if matched_ind else [],
            "company_dossier": {"id": dossier["id"], "title": dossier["title"]} if dossier else None,
        }
