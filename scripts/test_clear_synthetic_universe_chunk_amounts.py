"""旧版万家分块的示例金额已清空（scripts/clear_synthetic_universe_chunk_amounts.py）."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.clear_synthetic_universe_chunk_amounts import CONTENT_STATUS, clear_chunk_file, clear_entry

SAMPLE = {
    "file_name": "NVDA_NVIDIA CORP.pdf",
    "current_cloud_id": "NONE",
    "overview": {
        "ticker": "NVDA", "company_name": "NVIDIA CORP (NVDA)", "market": "US",
        "industry_id": "consumer_retail_goods", "industry_name_zh": "大消费与品牌零售",
        "business_model": "纽交所挂牌上市公司。 官方登记代码: CIK-1045810。公司深耕主营核心业务。",
        "revenue_mix": "FY2024 全年营业规模约 $2,415M。",
    },
    "financial_statement_deep_dive": {"profitability_quality": "年度自由现金流约 $446M"},
    "moat_analysis": {"switching_costs": "客户转换成本"},
}


class ClearEntryTests(unittest.TestCase):
    def test_keeps_identity_and_drops_amounts(self):
        out = clear_entry(SAMPLE)
        self.assertEqual(out["overview"], {"ticker": "NVDA", "company_name": "NVIDIA CORP (NVDA)", "market": "US", "registry_code": "CIK-1045810"})
        self.assertEqual(out["content_status"], CONTENT_STATUS)
        text = json.dumps(out, ensure_ascii=False)
        for gone in ("$2,415M", "$446M", "consumer_retail_goods", "客户转换成本"):
            self.assertNotIn(gone, text)

    def test_idempotent(self):
        once = clear_entry(SAMPLE)
        self.assertIs(clear_entry(once), once)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "chunk_001.json"
            path.write_text(json.dumps([SAMPLE]), encoding="utf-8")
            self.assertEqual(clear_chunk_file(path), 1)
            self.assertEqual(clear_chunk_file(path), 0)


class RepoChunksTests(unittest.TestCase):
    def test_repo_chunks_hold_no_synthetic_amounts(self):
        files = sorted((ROOT / "data" / "universe" / "chunks").glob("chunk_*.json"))
        if not files:
            self.skipTest("本机没有分块文件")
        for path in files:
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("financial_statement_deep_dive", text, path.name)
            self.assertNotIn("营业规模约", text, path.name)
            for entry in json.loads(text):
                self.assertEqual(entry.get("content_status"), CONTENT_STATUS, path.name)

    def test_chunk_loader_still_reads_tickers(self):
        if not (ROOT / "data" / "universe" / "chunks" / "chunk_001.json").exists():
            self.skipTest("本机没有分块文件")
        from finance_tools.governance_and_pipeline._concurrent_sheets_stream_mixin import _ConcurrentSheetsStreamMixin

        universe = _ConcurrentSheetsStreamMixin.load_chunk_universe(object(), 1)
        self.assertIn("NVDA", universe)
        self.assertEqual(universe["NVDA"]["market"], "US")
        self.assertEqual(universe["NVDA"]["industry"], "")
        self.assertIsNone(universe["NVDA"]["price"])


if __name__ == "__main__":
    unittest.main()
