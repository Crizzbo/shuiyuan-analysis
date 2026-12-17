# -*- coding: utf-8 -*-
"""刚上市公司的招股书财务摘要。

新上市公司在首份年报之前，SEC 标准化财务数据里没有财报科目，公司页原来只显示“待补数”。
这里读取人工核对过的招股书摘录（data/browser-search/sec-prospectus-reviewed-*.json）供公司页展示；
只作展示，不进入三表、估值和财务筛查。有了官方底账的公司不再调用。
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Dict, Optional


def load_prospectus_summary(data_dir: Path, ticker: str) -> Optional[Dict[str, Any]]:
    """该代码最新一份招股书摘录；没有返回 None。"""
    files = sorted((Path(data_dir) / "browser-search").glob("sec-prospectus-reviewed-*.json"), reverse=True)
    for path in files:
        summary = json.loads(path.read_text(encoding="utf-8"))["companies"].get(ticker)
        if summary:
            return summary
    return None
