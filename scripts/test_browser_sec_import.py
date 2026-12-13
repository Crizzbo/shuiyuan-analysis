# -*- coding: utf-8 -*-
"""浏览器下载 SEC companyfacts 底账导入回归：
- 正常导入：原文归档、底账替换、旧底账留存可找回；
- 拒绝：CIK 不符、比本地旧、非 data.sec.gov 链接、非 JSON；
- 批次：生成合规来源登记，SEC 尚未收录最新报告时如实标出；
- 首次归档的巴里克（代码 B）：行业归金属与采矿，IFRS 借款科目计入有息负债。
全部在项目 .cache 下的临时目录进行，不读写 data/ 里的底账与登记。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.browser_source import import_sec_companyfacts, latest_filed  # noqa: E402
from data_ingestion.core import Archive, IngestionError, project_path  # noqa: E402
from scripts.import_browser_sec_batch import receipt_for, run_batch  # noqa: E402

CIK = "0000789019"


def _facts(filed: str, cik: int = 789019) -> dict:
    return {"cik": cik, "entityName": "FIXTURE", "facts": {"us-gaap": {"Assets": {"units": {"USD": [
        {"end": "2026-06-30", "val": 1.0, "form": "10-K", "filed": "2026-07-29"},
        {"end": "2026-09-30", "val": 2.0, "form": "10-Q", "filed": filed}]}}}}}


ITEM = {"ticker": "MSFT", "cik": CIK, "latest_form": "10-Q", "latest_report_date": "2026-09-30", "latest_filed": "2026-10-28"}


class TestSecCompanyfactsImport(unittest.TestCase):
    def setUp(self):
        (ROOT / ".cache").mkdir(exist_ok=True)
        self.temp = tempfile.TemporaryDirectory(dir=ROOT / ".cache")
        self.rel = Path(self.temp.name).relative_to(ROOT).as_posix()
        self.archive = Archive(f"{self.rel}/ingestion")
        self.paths = {"filings_dir": f"{self.rel}/sec", "receipts_dir": f"{self.rel}/receipts"}
        self.filings = project_path(self.paths["filings_dir"])
        self.filings.mkdir(parents=True)

    def tearDown(self):
        self.archive.close()
        self.temp.cleanup()

    def _download(self, payload, name="download.json") -> Path:
        path = Path(self.temp.name) / name
        path.write_bytes(payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8"))
        return path

    def test_install_keeps_old_copy(self):
        old = json.dumps(_facts("2026-08-01")).encode("utf-8")
        (self.filings / f"CIK{CIK}.json").write_bytes(old)
        out = import_sec_companyfacts(self._download(_facts("2026-10-28")), receipt_for({**ITEM, "download": ""}),
                                      self.archive, **self.paths)
        self.assertEqual((out["status"], out["latest_filed"], out["previous_latest_filed"]), ("installed", "2026-10-28", "2026-08-01"))
        installed = json.loads((self.filings / f"CIK{CIK}.json").read_bytes())
        self.assertEqual(latest_filed(installed), "2026-10-28")
        # 旧底账按内容哈希留存，可原样找回
        sha = hashlib.sha256(old).hexdigest()
        kept = Path(self.archive.base) / "objects" / sha[:2] / f"{sha}.raw"
        self.assertEqual(kept.read_bytes(), old)
        receipt = json.loads(project_path(out["receipt_path"]).read_bytes())
        self.assertEqual(receipt["superseded"]["quality_status"], "superseded")

    def test_rejections(self):
        (self.filings / f"CIK{CIK}.json").write_bytes(json.dumps(_facts("2026-10-28")).encode("utf-8"))
        receipt = receipt_for({**ITEM, "download": ""})
        cases = [
            (self._download(_facts("2026-11-01", cik=320193), "wrong.json"), receipt, "CIK 不符"),
            (self._download(_facts("2026-08-01"), "older.json"), receipt, "拒绝替换"),
            (self._download(b"<html>blocked</html>", "html.json"), receipt, "不是 JSON"),
            (self._download(_facts("2026-11-01"), "ok.json"),
             {**receipt, "document_url": "https://www.sec.gov/Archives/x.json"}, "companyfacts"),
        ]
        for path, rec, expected in cases:
            with self.assertRaises(ValueError) as ctx:
                import_sec_companyfacts(path, rec, self.archive, **self.paths)
            self.assertIn(expected, str(ctx.exception))
        with self.assertRaises(IngestionError):
            import_sec_companyfacts(self._download(_facts("2026-11-01"), "evil.json"),
                                    {**receipt, "page_url": "https://evil.invalid/x"}, self.archive, **self.paths)
        self.assertEqual(latest_filed(json.loads((self.filings / f"CIK{CIK}.json").read_bytes())), "2026-10-28")

    def test_batch_marks_missing_latest_report(self):
        good = self._download(_facts("2026-11-02"), "msft.json")
        lagging = self._download(_facts("2026-08-26", cik=1045810), "nvda.json")
        manifest = {"items": [
            {**ITEM, "download": str(good)},
            {"ticker": "NVDA", "cik": "0001045810", "latest_form": "10-Q", "latest_report_date": "2026-10-26",
             "latest_filed": "2026-11-19", "download": str(lagging)},
            {**ITEM, "ticker": "AAPL", "cik": "0000320193", "download": str(Path(self.temp.name) / "missing.json")},
        ]}
        results = {r["ticker"]: r for r in run_batch(manifest, self.archive, **self.paths)}
        self.assertTrue(results["MSFT"]["has_latest_report"])
        self.assertFalse(results["NVDA"]["has_latest_report"])
        self.assertEqual(results["AAPL"]["status"], "rejected")
        rec = receipt_for(manifest["items"][0])
        self.assertEqual(rec["document_url"], f"https://data.sec.gov/api/xbrl/companyfacts/CIK{CIK}.json")
        self.assertIn("2026-10-28", rec["verification_notes"])


class TestNewlyArchivedNames(unittest.TestCase):
    def test_barrick_industry_and_ifrs_borrowings(self):
        from financial_core.engines import sec_xbrl_tags as tags
        from financial_core.engines.industry_taxonomy_bridge import IndustryTaxonomyBridge
        self.assertEqual(IndustryTaxonomyBridge().resolve_industry_from_ticker_or_sector("B", "").industry_id, "mining")
        self.assertIn("LongtermBorrowings", tags.LONG_DEBT_NONCURRENT_TAGS)
        self.assertIn("CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings", tags.DEBT_CURRENT_ALL_TAGS)


if __name__ == "__main__":
    unittest.main()
