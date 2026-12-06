"""将 AI 浏览器实际下载的公开原文归档到项目；不发请求、不读取凭据。"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from data_ingestion.browser_source import import_document, import_sec_companyfacts
from data_ingestion.core import Archive, project_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("download", help="本次浏览器返回的实际下载文件路径，不扫描目录")
    parser.add_argument("receipt", help="项目内浏览器来源核对登记 JSON")
    args = parser.parse_args()
    archive = Archive()
    try:
        receipt = json.loads(project_path(args.receipt).read_text(encoding="utf-8"))
        # format=json：SEC 官方 companyfacts 底账，导入后替换估值读取的 data/official_filings/sec/CIK##########.json
        importer = import_sec_companyfacts if receipt.get("format") == "json" else import_document
        print(json.dumps(importer(args.download, receipt, archive), ensure_ascii=False, indent=2))
    finally:
        archive.close()


if __name__ == "__main__":
    main()
