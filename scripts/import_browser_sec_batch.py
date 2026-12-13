"""按批导入 AI 浏览器下载的 SEC 官方 companyfacts 底账；不发请求、不扫描下载目录。

批次清单（项目内相对路径，只追加保存在 data/browser-search/sec_batches/）逐项写明：
代码、CIK、浏览器本次返回的下载文件确切路径、在 SEC 官方 submissions 页面核对到的最新定期报告（类型、报告期、提交日）。
每项生成一份来源登记，交给 data_ingestion.browser_source.import_sec_companyfacts 导入：
原文只追加归档，被替换的旧底账先归档留存；下载内容的 CIK 不符、比本地旧都拒绝。
导入后若底账仍未收录核对到的最新报告（SEC 有时晚一两天汇总），在结果里标“未收录最新报告”，不当作已更新。
"""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from data_ingestion.browser_source import import_sec_companyfacts  # noqa: E402
from data_ingestion.core import Archive, project_path  # noqa: E402


def receipt_for(item):
    """由清单一项生成来源登记（字段与 import_browser_source 的登记格式一致）。"""
    cik = str(item["cik"]).zfill(10)
    return {
        "id": f"sec-companyfacts-{cik}-{item['latest_filed']}",
        "entity_id": f"US:{item['ticker']}:CIK{int(cik)}",
        "search_url": f"https://www.sec.gov/cgi-bin/browse-edgar?action=getcompany&CIK={cik}",
        "page_url": f"https://data.sec.gov/submissions/CIK{cik}.json",
        "document_url": f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json",
        "format": "json",
        "published_date": item["latest_filed"],
        "publication_precision": "date",
        "verification_notes": (
            f"AI 浏览器在 SEC EDGAR 官方 submissions 页面核对到最新 {item['latest_form']}"
            f"（报告期 {item['latest_report_date']}，提交 {item['latest_filed']}），"
            "再从 data.sec.gov 下载该公司 companyfacts 原文；不是搜索摘要或 AI 生成内容。"),
    }


def run_batch(manifest, archive, **paths):
    results = []
    for item in manifest["items"]:
        try:
            out = import_sec_companyfacts(item["download"], receipt_for(item), archive, **paths)
            out["has_latest_report"] = out["latest_filed"] >= item["latest_filed"]
        except (ValueError, OSError) as exc:
            out = {"status": "rejected", "reason": str(exc)}
        results.append({"ticker": item["ticker"], **out})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="项目内批次清单 JSON 的相对路径")
    args = parser.parse_args()
    manifest = json.loads(project_path(args.manifest).read_text(encoding="utf-8"))
    archive = Archive()
    try:
        results = run_batch(manifest, archive)
    finally:
        archive.close()
    print(json.dumps(results, ensure_ascii=False, indent=2))
    return 0 if all(r["status"] == "installed" for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
