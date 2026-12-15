# -*- coding: utf-8 -*-
"""估值参数页上的说明与出处不出现文件路径、参数键名、开关原文和带序号的版本号。"""

from __future__ import annotations

from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.valuation_param_catalog import _plain_text, build_valuation_param_catalog  # noqa: E402

_RAW = re.compile(
    r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b"          # 参数键名
    r"|\.py\b|\.json\b|\bconfig/|\bscripts/|\bdata/"  # 文件路径
    r"|\b(?:true|false|default)\b"              # 开关原文
    r"|\d{4}-\d{2}-\d{2}\.\d"                   # 带序号的版本号
    r"|\b[A-Z]{2,}_[A-Z_]+\b"                    # 内部标记
)


def _visible_texts(catalog):
    for spec in catalog["industry_param_specs"] + catalog["common"]:
        yield spec["key"], spec.get("explanation") or ""
        yield spec["key"], spec.get("source") or ""
    for ind in catalog["industries"]:
        for item in ind["params"]:
            yield ind["industry_id"], item.get("source_detail") or ""
    ev = catalog["evidence"]
    yield "evidence", ev.get("source") or ""
    yield "evidence", ev.get("survivorship_note") or ""
    for value in (ev.get("method") or {}).values():
        yield "evidence", value or ""


class PlainTextTest(unittest.TestCase):
    def test_catalog_texts_are_plain(self) -> None:
        catalog = build_valuation_param_catalog()
        leftovers = [(key, _RAW.findall(text)) for key, text in _visible_texts(catalog) if _RAW.search(text)]
        self.assertEqual(leftovers, [])

    def test_version_label_is_date(self) -> None:
        catalog = build_valuation_param_catalog()
        self.assertRegex(catalog["version_label"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertTrue(catalog["version"].startswith(catalog["version_label"]))

    def test_helper(self) -> None:
        self.assertEqual(_plain_text("2026-12-14.28 起：设为 false 恢复旧做法"), "2026-12-14 起：关掉即恢复旧做法")
        self.assertEqual(_plain_text("见 config/valuation_base_rates.json"), "见 历史规律表")
        self.assertEqual(_plain_text("运行 tools/foo_bar.py --write 生成"), "运行 参数文件 生成")


if __name__ == "__main__":
    unittest.main()
