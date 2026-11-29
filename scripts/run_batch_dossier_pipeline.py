"""统一批次深度全息档案渲染与云端流式同步调度管线 (Unified Batch Dossier Pipeline Runner).

彻底替代原先 scripts/ 目录下散落的 81 个复制粘贴脚本 (tackle_batch*.py)。
核心规范：
1. 参数化执行指定批次 (--batch N)、范围批次 (--range 1-10) 或全量批次 (--all);
2. 动态探测 Google Drive 工具路径 (零硬编码个人绝对路径);
3. 严禁假回执：上传失败或未提取到云端 ID 时严格记录为 FAILED，杜绝假 UPLOADED;
4. 严格校验 schemas/deep_dossier.schema.json;
5. 支持流式增量执行、断点跳过与本地/云端分离模式 (--skip-upload)。
"""

import argparse
from datetime import datetime, timezone
import importlib
import json
from hashlib import sha256
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from uuid import uuid4
from typing import Optional, List, Dict, Any

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from financial_reporting.deep_pdf_renderer import render_deep_dossier_pdf_html
from scripts.env_discovery import get_gdrive_executable, get_edge_executable
import jsonschema


FOLDER_US = ""
FOLDER_JP = ""


def resolve_cloud_id(upload_stdout: str) -> Optional[str]:
    """严谨解析上传输出中的 Google Drive 文件 ID."""
    m = re.search(r"\(ID:\s*([a-zA-Z0-9_-]+)\)", upload_stdout)
    if m:
        return m.group(1)
    m = re.search(r'"id":\s*"([a-zA-Z0-9_-]+)"', upload_stdout)
    if m:
        return m.group(1)
    return None


def upload_report_pdf(executable: str, parent_id: str, pdf_path: Path) -> Optional[str]:
    """交付只采信实际上传回执。超时后的远端状态由操作方核对。"""
    try:
        result = subprocess.run(
            [executable, "mutate", "upload", "--parent", parent_id, "--json", str(pdf_path.resolve())],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    return resolve_cloud_id(result.stdout) if result.returncode == 0 else None


def load_batch_dossiers(batch_id: int | str) -> List[Dict[str, Any]]:
    """动态加载指定批次的数据底账."""
    if isinstance(batch_id, str) and "phase2" in batch_id:
        mod_name = f"data_sources.{batch_id}_data"
        var_name = f"{batch_id.upper()}_DOSSIERS"
    else:
        mod_name = f"data_sources.batch{batch_id}_verified_dossiers_data"
        var_name = f"BATCH{batch_id}_DOSSIERS"
    
    try:
        mod = importlib.import_module(mod_name)
    except ModuleNotFoundError as e:
        raise ValueError(f"未找到批次数据源模块: {mod_name}") from e

    if hasattr(mod, var_name):
        return getattr(mod, var_name)
    
    # 尝试寻找模块中的任意大写包含 DOSSIERS 的变量
    for k, v in mod.__dict__.items():
        if "DOSSIERS" in k and isinstance(v, list):
            return v
    
    raise ValueError(f"批次模块 {mod_name} 中未找到全息档案数据列表")


def process_single_batch(
    batch_label: str,
    dossiers: List[Dict[str, Any]],
    skip_upload: bool = False,
    validator: Optional[jsonschema.Draft7Validator] = None,
    edge_exe: str = "msedge.exe",
    gdrive_exe: Optional[str] = None,
    drive_folders: Optional[Dict[str, str]] = None,
) -> Dict[str, Any]:
    """处理单个批次的校验、渲染与上传."""
    if not re.fullmatch(r"[A-Za-z0-9_-]+", batch_label):
        raise ValueError("非法批次标签")
    print("=" * 70)
    print(f"[批次调度] 正在处理批次: {batch_label} (共 {len(dossiers)} 家企业)")
    print(f"时间: {datetime.now(timezone.utc).isoformat()}")
    print("=" * 70)

    work_dir = ROOT / "reports" / f"{batch_label}_generated"
    work_dir.mkdir(parents=True, exist_ok=True)
    dist_dir = ROOT / "reports" / "dossiers_dist"

    receipts = []
    receipt_dir = ROOT / "data" / "audits" / "unified_batch_receipts"
    receipt_dir.mkdir(parents=True, exist_ok=True)
    previous = {}
    for path in sorted(receipt_dir.glob(f"{batch_label}-*.json")):
        row = json.loads(path.read_text(encoding="utf-8"))
        if row.get("status") == "UPLOADED" and row.get("cloud_id"):
            previous[(row.get("market"), row.get("ticker"), row.get("input_sha256"), row.get("parent_id"))] = row

    for idx, item in enumerate(dossiers, 1):
        ticker = item["overview"]["ticker"]
        name_zh = item["overview"]["company_name"]
        market = item["overview"]["market"]
        fname = item.get("file_name", f"{market}_{ticker}_公司深度档案.pdf")
        if Path(fname).name != fname or "/" in fname or "\\" in fname or ":" in fname or not fname.endswith(".pdf"):
            raise ValueError("档案文件名必须为单个 PDF 文件名")
        fallback_folder = FOLDER_JP if market == "JP" else FOLDER_US
        parent_id = (drive_folders or {}).get(market, fallback_folder)
        input_hash = sha256(json.dumps(item, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()).hexdigest()

        # 1. Schema 契约校验
        if validator:
            errs = list(validator.iter_errors(item))
            if errs:
                raise ValueError(f"批次 {batch_label} 标的 {ticker} Schema 契约校验失败: {errs[0].message}")

        # 2. 渲染矢量 HTML
        html_content = render_deep_dossier_pdf_html(item)
        html_path = work_dir / f"{market}_{ticker}.html"
        html_path.write_text(html_content, encoding="utf-8")

        pdf_path = work_dir / fname
        market_dist = dist_dir / market
        published = market_dist / fname
        prior = previous.get((market, ticker, input_hash, parent_id))
        if (not skip_upload and prior and published.is_file()
                and sha256(published.read_bytes()).hexdigest() == prior.get("pdf_sha256")):
            receipts.append(prior)
            continue

        print(f"  [编译PDF] [{idx}/{len(dossiers)}] 正在编译矢量 PDF: {market}:{ticker} ({name_zh})...")
        # 每次使用唯一输出路径，失败时从不读取前次生成的 PDF。
        with TemporaryDirectory(dir=work_dir) as temp:
            scratch_pdf = Path(temp) / fname
            cmd_pdf = [
                edge_exe, "--headless=new", "--disable-gpu", "--no-pdf-header-footer",
                f"--print-to-pdf={scratch_pdf.resolve()}", str(html_path.resolve()),
            ]
            res_pdf = subprocess.run(cmd_pdf, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=90)
            if res_pdf.returncode != 0 or not scratch_pdf.is_file():
                raise RuntimeError(f"PDF 编译失败 ({ticker}): {res_pdf.stderr}")
            pdf_bytes = scratch_pdf.read_bytes()
            if not pdf_bytes.startswith(b"%PDF-"):
                raise RuntimeError(f"无效 PDF 编译产物 ({ticker})")
            scratch_pdf.replace(pdf_path)

        market_dist.mkdir(parents=True, exist_ok=True)
        dist_tmp = published.with_name(f".{uuid4().hex}.tmp")
        shutil.copy2(pdf_path, dist_tmp)
        dist_tmp.replace(published)

        # 4. 云端流式上传 (若启用)
        cloud_id = None
        status = "RENDERED_LOCAL"

        if not skip_upload:
            if not gdrive_exe or not parent_id:
                print("  [待同步] 缺少明确的 Drive 目标或工具，已保留本地成果。")
                status = "UPLOAD_PENDING"
            else:
                cid = upload_report_pdf(gdrive_exe, parent_id, pdf_path)
                if cid:
                    cloud_id = cid
                    status = "UPLOADED"
                    print(f"  [完成] 云端同步成功: (ID: {cloud_id})")
                else:
                    status = "UPLOAD_FAILED"
                    cloud_id = None
                    print("  [失败] Drive 上传缺少成功文件回执。")

        row = {
            "ticker": ticker,
            "company_name": name_zh,
            "market": market,
            "file_name": fname,
            "pdf_size_bytes": pdf_path.stat().st_size,
            "status": status,
            "cloud_id": cloud_id,
            "parent_id": parent_id,
            "input_sha256": input_hash,
            "pdf_sha256": sha256(pdf_bytes).hexdigest(),
            "processed_at": datetime.now(timezone.utc).isoformat(),
        }
        with (receipt_dir / f"{batch_label}-{uuid4().hex}.json").open("x", encoding="utf-8") as stream:
            json.dump(row, stream, ensure_ascii=False, indent=2)
        receipts.append(row)

    # 持久化审计收据
    receipt_dir = ROOT / "data" / "audits" / "unified_batch_receipts"
    receipt_dir.mkdir(parents=True, exist_ok=True)
    receipt_file = receipt_dir / f"{batch_label}_receipt.json"
    receipt_file.write_text(json.dumps({
        "batch_label": batch_label,
        "total_companies": len(dossiers),
        "executed_at": datetime.now(timezone.utc).isoformat(),
        "receipts": receipts,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"  [完成] 批次 {batch_label} 执行完毕，审计收据已落库: {receipt_file.relative_to(ROOT)}\n")
    return {
        "batch_label": batch_label,
        "count": len(dossiers),
        "success": bool(receipts) and all(
            row["status"] == ("RENDERED_LOCAL" if skip_upload else "UPLOADED") for row in receipts
        ),
    }


def main():
    parser = argparse.ArgumentParser(description="统一批次深度全息档案流水线 (替代 81 个冗余脚本)")
    parser.add_argument("--batch", type=int, help="执行指定批次编号 (1-78)")
    parser.add_argument("--range", type=str, help="执行指定批次范围 (如 1-5)")
    parser.add_argument("--phase2-batch", type=str, help="执行 Phase 2 特殊批次 (如 phase2_batch1_gold_metals)")
    parser.add_argument("--skip-upload", action="store_true", help="仅本地编译渲染 PDF，跳过云端上传")
    parser.add_argument("--us-drive-folder", help="美股档案的已授权 Drive 目录 ID")
    parser.add_argument("--jp-drive-folder", help="日股档案的已授权 Drive 目录 ID")
    args = parser.parse_args()

    schema_path = ROOT / "schemas" / "deep_dossier.schema.json"
    schema = json.loads(schema_path.read_text(encoding="utf-8"))
    validator = jsonschema.Draft7Validator(schema)

    edge_exe = get_edge_executable()
    drive_folders = {m: f for m, f in (("US", args.us_drive_folder), ("JP", args.jp_drive_folder)) if f}
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", folder) for folder in drive_folders.values()):
        parser.error("Drive 目录 ID 格式不合法")
    gdrive_exe = get_gdrive_executable() if drive_folders and not args.skip_upload else None

    if args.batch:
        dossiers = load_batch_dossiers(args.batch)
        return 0 if process_single_batch(f"batch{args.batch}", dossiers, args.skip_upload, validator, edge_exe, gdrive_exe, drive_folders)["success"] else 1
    elif args.phase2_batch:
        from scripts.sync_phase2_expansion import verify_phase1

        verify_phase1()
        dossiers = load_batch_dossiers(args.phase2_batch)
        return 0 if process_single_batch(args.phase2_batch, dossiers, args.skip_upload, validator, edge_exe, gdrive_exe, drive_folders)["success"] else 1
    elif args.range:
        parts = [int(p.strip()) for p in args.range.split("-")]
        start_b, end_b = parts[0], parts[1]
        failed = False
        for b in range(start_b, end_b + 1):
            try:
                dossiers = load_batch_dossiers(b)
                result = process_single_batch(f"batch{b}", dossiers, args.skip_upload, validator, edge_exe, gdrive_exe, drive_folders)
                failed |= not result["success"]
            except Exception as e:
                print(f"  [跳过] 批次 batch{b} 执行遇错跳过: {e}")
                failed = True
        return int(failed)
    else:
        parser.print_help()
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
